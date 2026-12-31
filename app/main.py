import codecs
import mimetypes
import os
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.catalog import (
    get_file,
    get_file_info,
    list_files as get_files,
    resolve_content_path,
)
from app.media import AUDIO_EXTENSIONS, IMAGE_EXTENSIONS, VIDEO_EXTENSIONS

app = FastAPI()
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
app.mount(
    "/static",
    StaticFiles(directory=Path(__file__).parent / "static"),
    name="static",
)
THUMBNAIL_DIR = Path(os.environ.get("THUMBNAIL_DIR", "/app/data/thumbnails"))
TEXT_APPLICATION_TYPES = {
    "application/javascript",
    "application/json",
    "application/sql",
    "application/toml",
    "application/typescript",
    "application/xml",
    "application/x-httpd-php",
    "application/x-javascript",
    "application/x-sh",
    "application/x-yaml",
    "application/yaml",
}


def format_file_size(size_bytes: int) -> str:
    if size_bytes >= 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.2f} MiB"
    return f"{size_bytes / 1024:.2f} KiB"


def format_timestamp(timestamp_ns: int | None) -> str | None:
    if timestamp_ns is None:
        return None
    timestamp = datetime.fromtimestamp(timestamp_ns // 1_000_000_000).astimezone()
    return timestamp.strftime("%Y/%m/%d %H:%M")


def preview_type(relative_path: str) -> str:
    mime_type, encoding = mimetypes.guess_type(relative_path)
    if encoding is not None:
        return "other"
    extension = Path(relative_path).suffix.lower()
    if extension in IMAGE_EXTENSIONS or (mime_type and mime_type.startswith("image/")):
        return "image"
    if extension in VIDEO_EXTENSIONS or (mime_type and mime_type.startswith("video/")):
        return "video"
    if extension in AUDIO_EXTENSIONS or (mime_type and mime_type.startswith("audio/")):
        return "audio"
    if mime_type is None or mime_type == "application/octet-stream":
        path = resolve_content_path(relative_path)
        if path is None:
            raise HTTPException(status_code=404, detail="File not found")
        with path.open("rb") as file:
            sample = file.read(8192)
        if b"\x00" in sample:
            return "other"
        try:
            codecs.getincrementaldecoder("utf-8")().decode(sample, final=False)
        except UnicodeDecodeError:
            return "other"
        if any(byte < 32 and byte not in (9, 10, 12, 13) for byte in sample):
            return "other"
        return "text"
    if mime_type.startswith("text/") or mime_type in TEXT_APPLICATION_TYPES:
        return "text"
    return "other"


def file_category(relative_path: str) -> str:
    mime_type, encoding = mimetypes.guess_type(relative_path)
    if encoding is not None:
        return "other"
    extension = Path(relative_path).suffix.lower()
    if extension in IMAGE_EXTENSIONS or (mime_type and mime_type.startswith("image/")):
        return "image"
    if extension in VIDEO_EXTENSIONS or (mime_type and mime_type.startswith("video/")):
        return "video"
    if extension in AUDIO_EXTENSIONS or (mime_type and mime_type.startswith("audio/")):
        return "audio"
    return "other"


def playable_files() -> list[dict[str, int | str]]:
    files = []
    for file in get_files():
        relative_path = file["relative_path"]
        category = file_category(relative_path)
        if category not in {"audio", "video"}:
            continue
        if resolve_content_path(relative_path) is None:
            continue
        files.append(
            {
                "id": file["id"],
                "relative_path": relative_path,
                "filename": Path(relative_path).name,
                "category": category,
            }
        )
    return files


def existing_file(file_id: int) -> str:
    relative_path = get_file(file_id)
    if relative_path is None or resolve_content_path(relative_path) is None:
        raise HTTPException(status_code=404, detail="File not found")
    return relative_path


@app.get("/", response_class=HTMLResponse)
def list_files(request: Request):
    files = []
    for file in get_files():
        relative_path = file["relative_path"]
        thumbnail_path = f"{relative_path}.jpg"
        files.append(
            {
                "id": file["id"],
                "relative_path": relative_path,
                "size_display": format_file_size(file["size_bytes"]),
                "category": file_category(relative_path),
                "has_thumbnail": resolve_content_path(thumbnail_path, THUMBNAIL_DIR)
                is not None,
            }
        )
    return templates.TemplateResponse(
        request=request, name="index.html", context={"files": files}
    )


@app.get("/files/{file_id:int}/view", response_class=HTMLResponse)
def view_file(request: Request, file_id: int):
    file = get_file_info(file_id)
    if file is None or resolve_content_path(file["relative_path"]) is None:
        raise HTTPException(status_code=404, detail="File not found")
    relative_path = file["relative_path"]
    kind = preview_type(relative_path)
    media_files = playable_files() if kind in {"audio", "video"} else []
    parent_path = str(Path(relative_path).parent)
    if parent_path == ".":
        parent_path = ""
    folder_media = [
        media_file
        for media_file in media_files
        if str(Path(str(media_file["relative_path"])).parent) == parent_path
    ]
    return templates.TemplateResponse(
        request=request,
        name="view.html",
        context={
            "file_id": file_id,
            "relative_path": relative_path,
            "kind": kind,
            "size_display": format_file_size(file["size_bytes"]),
            "first_seen": format_timestamp(file["first_seen_ns"]),
            "modified_at": format_timestamp(file["modified_ns"]),
            "media_files": media_files,
            "folder_media": folder_media,
        },
    )


@app.get("/files/{file_id:int}/thumbnail")
def thumbnail_file(file_id: int):
    relative_path = existing_file(file_id)
    thumbnail_path = f"{relative_path}.jpg"
    if resolve_content_path(thumbnail_path, THUMBNAIL_DIR) is None:
        raise HTTPException(status_code=404, detail="Thumbnail not found")
    return Response(
        headers={"X-Accel-Redirect": f"/_thumbnails/{quote(thumbnail_path, safe='/')}"}
    )


@app.get("/files/{file_id:int}")
def download_file(file_id: int, download: bool = False):
    # 認証・認可を行う場合は、ここで判定する
    relative_path = existing_file(file_id)
    headers = {"X-Accel-Redirect": f"/_protected/{quote(relative_path, safe='/')}"}
    if download:
        filename = quote(Path(relative_path).name, safe="")
        headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{filename}"
    return Response(headers=headers)

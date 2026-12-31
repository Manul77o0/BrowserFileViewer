import codecs
import mimetypes
import os
from datetime import datetime
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.catalog import (
    FileInfo,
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


def preview_type(relative_path: str, source: str = "content") -> str:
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
        path = resolve_content_path(relative_path, source=source)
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
        if resolve_content_path(relative_path, source=file["source"]) is None:
            continue
        files.append(
            {
                "id": file["id"],
                "source": file["source"],
                "relative_path": relative_path,
                "filename": Path(relative_path).name,
                "category": category,
            }
        )
    return files


def existing_file(file_id: int) -> FileInfo:
    file = get_file_info(file_id)
    if file is None or resolve_content_path(
        file["relative_path"], source=file["source"]
    ) is None:
        raise HTTPException(status_code=404, detail="File not found")
    return file


@app.get("/", response_class=HTMLResponse)
def list_files(request: Request):
    return templates.TemplateResponse(request=request, name="index.html", context={})


@app.get("/api/files")
def list_files_api(
    query: str = Query(default="", max_length=200),
    category: Literal["all", "image", "video", "audio", "other"] = "all",
    source: Literal["all", "content", "content2", "content3", "content4"] = "all",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    normalized_query = query.casefold()
    start = (page - 1) * page_size
    end = start + page_size
    items = []
    total = 0
    for file in get_files():
        relative_path = file["relative_path"]
        file_source = file["source"]
        file_category_value = file_category(relative_path)
        if source != "all" and file_source != source:
            continue
        if category != "all" and file_category_value != category:
            continue
        if normalized_query not in relative_path.casefold():
            continue
        if start <= total < end:
            thumbnail_path = f"{relative_path}.jpg"
            if file_source != "content":
                thumbnail_path = f"{file_source}/{thumbnail_path}"
            items.append(
                {
                    "id": file["id"],
                    "source": file_source,
                    "relative_path": relative_path,
                    "size_display": format_file_size(file["size_bytes"]),
                    "category": file_category_value,
                    "has_thumbnail": resolve_content_path(
                        thumbnail_path, THUMBNAIL_DIR
                    )
                    is not None,
                }
            )
        total += 1
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@app.get("/api/files/playlist")
def playlist_files_api(ids: list[int] = Query(default=[])):
    requested_ids = set(ids)
    return {
        "items": [file for file in playable_files() if file["id"] in requested_ids]
    }


@app.get("/files/{file_id:int}/view", response_class=HTMLResponse)
def view_file(request: Request, file_id: int):
    file = get_file_info(file_id)
    if file is None or resolve_content_path(
        file["relative_path"], source=file["source"]
    ) is None:
        raise HTTPException(status_code=404, detail="File not found")
    relative_path = file["relative_path"]
    source = file["source"]
    kind = preview_type(relative_path, source)
    media_files = playable_files() if kind in {"audio", "video"} else []
    parent_path = str(Path(relative_path).parent)
    if parent_path == ".":
        parent_path = ""
    folder_media = [
        media_file
        for media_file in media_files
        if media_file["source"] == source
        and str(Path(str(media_file["relative_path"])).parent) == parent_path
    ]
    return templates.TemplateResponse(
        request=request,
        name="view.html",
        context={
            "file_id": file_id,
            "source": source,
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
    file = existing_file(file_id)
    relative_path = str(file["relative_path"])
    thumbnail_path = f"{relative_path}.jpg"
    if file["source"] != "content":
        thumbnail_path = f"{file['source']}/{thumbnail_path}"
    if resolve_content_path(thumbnail_path, THUMBNAIL_DIR) is None:
        raise HTTPException(status_code=404, detail="Thumbnail not found")
    return Response(
        headers={"X-Accel-Redirect": f"/_thumbnails/{quote(thumbnail_path, safe='/')}"}
    )


@app.get("/files/{file_id:int}")
def download_file(file_id: int, download: bool = False):
    # 認証・認可を行う場合は、ここで判定する
    file = existing_file(file_id)
    relative_path = str(file["relative_path"])
    source_prefix = f"{file['source']}/" if file["source"] != "content" else ""
    headers = {
        "X-Accel-Redirect": (
            f"/_protected/{source_prefix}{quote(relative_path, safe='/')}"
        )
    }
    if download:
        filename = quote(Path(relative_path).name, safe="")
        headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{filename}"
    return Response(headers=headers)

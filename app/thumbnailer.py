import argparse
import json
import logging
import os
import subprocess
import tempfile
import time
from datetime import datetime, time as datetime_time, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from app.catalog import (
    CONTENT_DIR,
    CONTENT_DIR2,
    CONTENT_DIR3,
    CONTENT_DIR4,
    scan_content_files,
)
from app.media import IMAGE_EXTENSIONS, VIDEO_EXTENSIONS

THUMBNAIL_DIR = Path(os.environ.get("THUMBNAIL_DIR", "/app/data/thumbnails"))
THUMBNAIL_SIZE = (320, 320)
VIDEO_THUMBNAIL_SECONDS = 20

# Set umask to ensure generated files have readable permissions (644)
os.umask(0o022)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _has_video_stream(source: Path) -> bool:
    """Check if a file has at least one video stream using ffprobe."""
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_type",
                "-of",
                "json",
                str(source),
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            return False
        
        data = json.loads(result.stdout)
        streams = data.get("streams", [])
        return len(streams) > 0 and streams[0].get("codec_type") == "video"
    except (subprocess.TimeoutExpired, json.JSONDecodeError, FileNotFoundError):
        return False


def _has_audio_stream(source: Path) -> bool:
    """Check if a file has at least one audio stream using ffprobe."""
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=codec_type",
                "-of",
                "json",
                str(source),
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            return False
        
        data = json.loads(result.stdout)
        streams = data.get("streams", [])
        return len(streams) > 0 and streams[0].get("codec_type") == "audio"
    except (subprocess.TimeoutExpired, json.JSONDecodeError, FileNotFoundError):
        return False


def _create_audio_placeholder() -> Image.Image:
    """Create a speaker icon placeholder image for audio-only files."""
    img = Image.new("RGB", THUMBNAIL_SIZE, color=(40, 40, 40))
    draw = ImageDraw.Draw(img)
    
    # Draw a simple speaker icon
    # Speaker body (rectangle)
    draw.rectangle([80, 100, 120, 220], fill=(150, 150, 150), outline=(200, 200, 200), width=2)
    # Speaker cone (triangle)
    draw.polygon([(130, 110), (200, 60), (200, 260)], fill=(180, 180, 180), outline=(220, 220, 220))
    
    return img


def _create_thumbnail(source: Path, destination: Path, is_video: bool) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    
    with tempfile.NamedTemporaryFile(
        dir=destination.parent, suffix=".jpg", delete=False
    ) as temporary_file:
        temporary_path = Path(temporary_file.name)

    try:
        if is_video:
            # Check if video file actually has a video stream
            if not _has_video_stream(source):
                # If no video stream but has audio, create an audio placeholder
                if _has_audio_stream(source):
                    img = _create_audio_placeholder()
                    img.save(temporary_path, format="JPEG", quality=85)
                else:
                    raise OSError(f"No video or audio stream found in {source}")
            else:
                for seek_seconds in (VIDEO_THUMBNAIL_SECONDS, 0):
                    temporary_path.write_bytes(b"")
                    try:
                        subprocess.run(
                            [
                                "ffmpeg",
                                "-hide_banner",
                                "-loglevel",
                                "error",
                                "-y",
                                "-ss",
                                str(seek_seconds),
                                "-i",
                                str(source),
                                "-frames:v",
                                "1",
                                "-vf",
                                "scale=320:320:force_original_aspect_ratio=decrease:force_divisible_by=2",
                                "-q:v",
                                "2",
                                str(temporary_path),
                            ],
                            check=True,
                        )
                    except subprocess.CalledProcessError:
                        if seek_seconds == 0:
                            raise
                        continue
                    if temporary_path.stat().st_size > 0:
                        break
                else:
                    raise OSError(f"No video frame was extracted from {source}")
        else:
            with Image.open(source) as source_image:
                image = ImageOps.exif_transpose(source_image)
                image.thumbnail(THUMBNAIL_SIZE, Image.Resampling.LANCZOS)
                image.convert("RGB").save(temporary_path, format="JPEG", quality=85)

        # Ensure file has readable permissions (644)
        os.chmod(temporary_path, 0o644)
        os.replace(temporary_path, destination)
    finally:
        temporary_path.unlink(missing_ok=True)


def generate_thumbnails(
    content_dir: Path = CONTENT_DIR,
    thumbnail_dir: Path = THUMBNAIL_DIR,
    content_dir2: Path | None = CONTENT_DIR2,
    content_dir3: Path | None = CONTENT_DIR3,
    content_dir4: Path | None = CONTENT_DIR4,
) -> int:
    generated = 0
    failed = 0

    for source_name, directory in (
        ("content", content_dir),
        ("content2", content_dir2),
        ("content3", content_dir3),
        ("content4", content_dir4),
    ):
        if directory is None:
            continue
        for relative_path, _, _ in scan_content_files(directory):
            extension = Path(relative_path).suffix.lower()
            is_image = extension in IMAGE_EXTENSIONS
            is_video = extension in VIDEO_EXTENSIONS
            if not is_image and not is_video:
                continue

            source = directory / relative_path
            destination = thumbnail_dir / f"{relative_path}.jpg"
            if source_name != "content":
                destination = thumbnail_dir / source_name / f"{relative_path}.jpg"
            try:
                _create_thumbnail(source, destination, is_video)
                generated += 1
            except (OSError, subprocess.CalledProcessError):
                failed += 1
                logger.exception("Failed to generate thumbnail for %s", relative_path)

    logger.info(
        "Thumbnail generation completed: %s generated, %s failed",
        generated,
        failed,
    )
    return generated


def run_daily() -> None:
    while True:
        try:
            generate_thumbnails()
        except OSError:
            logger.exception("Daily thumbnail generation failed")

        now = datetime.now().astimezone()
        next_run = datetime.combine(
            now.date() + timedelta(days=1), datetime_time.min, tzinfo=now.tzinfo
        )
        time.sleep(max(0, (next_run - now).total_seconds()))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate thumbnails for images and videos under the content directory."
    )
    parser.add_argument(
        "--daily",
        action="store_true",
        help="run at startup and then every day at midnight",
    )
    args = parser.parse_args()

    if args.daily:
        run_daily()
    else:
        generate_thumbnails()


if __name__ == "__main__":
    main()

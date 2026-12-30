import argparse
import logging
import os
import subprocess
import tempfile
import time
from datetime import datetime, time as datetime_time, timedelta
from pathlib import Path

from PIL import Image, ImageOps

from app.catalog import CONTENT_DIR, scan_content_files
from app.media import IMAGE_EXTENSIONS, VIDEO_EXTENSIONS

THUMBNAIL_DIR = Path(os.environ.get("THUMBNAIL_DIR", "/app/data/thumbnails"))
THUMBNAIL_SIZE = (320, 320)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _create_thumbnail(source: Path, destination: Path, is_video: bool) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=destination.parent, suffix=".jpg", delete=False
    ) as temporary_file:
        temporary_path = Path(temporary_file.name)

    try:
        if is_video:
            subprocess.run(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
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
            if temporary_path.stat().st_size == 0:
                raise OSError(f"No video frame was extracted from {source}")
        else:
            with Image.open(source) as source_image:
                image = ImageOps.exif_transpose(source_image)
                image.thumbnail(THUMBNAIL_SIZE, Image.Resampling.LANCZOS)
                image.convert("RGB").save(temporary_path, format="JPEG", quality=85)

        os.replace(temporary_path, destination)
    finally:
        temporary_path.unlink(missing_ok=True)


def generate_thumbnails(
    content_dir: Path = CONTENT_DIR, thumbnail_dir: Path = THUMBNAIL_DIR
) -> int:
    generated = 0
    failed = 0

    for relative_path, _, _ in scan_content_files(content_dir):
        extension = Path(relative_path).suffix.lower()
        is_image = extension in IMAGE_EXTENSIONS
        is_video = extension in VIDEO_EXTENSIONS
        if not is_image and not is_video:
            continue

        source = content_dir / relative_path
        destination = thumbnail_dir / f"{relative_path}.jpg"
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

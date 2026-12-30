import argparse
import logging
import sqlite3
import time
from datetime import datetime, time as datetime_time, timedelta

from app.catalog import sync_content

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def run_batch() -> None:
    count = sync_content()
    logger.info("Content catalog synchronized: %s files", count)


def run_daily() -> None:
    while True:
        try:
            run_batch()
        except (OSError, sqlite3.Error):
            logger.exception("Daily content catalog synchronization failed")

        now = datetime.now().astimezone()
        next_run = datetime.combine(
            now.date() + timedelta(days=1), datetime_time.min, tzinfo=now.tzinfo
        )
        time.sleep(max(0, (next_run - now).total_seconds()))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Index files under the content directory."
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
        run_batch()


if __name__ == "__main__":
    main()

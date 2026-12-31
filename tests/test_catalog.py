import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.catalog import (
    get_file_info,
    initialize_database,
    list_files,
    resolve_content_path,
    sync_content,
)


class CatalogTests(unittest.TestCase):
    def test_sync_keeps_same_relative_path_from_all_sources(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            base = Path(temporary_directory)
            content_dirs = [base / f"content{index}" for index in range(1, 5)]
            sources = ["content", "content2", "content3", "content4"]
            for index, directory in enumerate(content_dirs, start=1):
                directory.mkdir()
                (directory / "same.txt").write_text(str(index))
            database_path = base / "content.db"

            self.assertEqual(
                sync_content(
                    content_dirs[0],
                    database_path,
                    content_dirs[1],
                    content_dirs[2],
                    content_dirs[3],
                ),
                4,
            )

            files = list_files(database_path)
            self.assertEqual(
                {(file["source"], file["relative_path"]) for file in files},
                {
                    (source, "same.txt") for source in sources
                },
            )
            secondary = next(file for file in files if file["source"] == "content2")
            info = get_file_info(secondary["id"], database_path)
            self.assertIsNotNone(info)
            self.assertEqual(info["source"], "content2")
            with patch.dict(
                "app.catalog.CONTENT_SOURCE_DIRS",
                dict(zip(sources, content_dirs, strict=True)),
            ):
                self.assertEqual(
                    resolve_content_path(
                        "same.txt", content_dir=content_dirs[0], source="content"
                    ),
                    (content_dirs[0] / "same.txt").resolve(),
                )
                for source, directory in zip(sources[1:], content_dirs[1:], strict=True):
                    self.assertEqual(
                        resolve_content_path("same.txt", source=source),
                        (directory / "same.txt").resolve(),
                    )

    def test_migrates_existing_catalog_rows_to_primary_source(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = Path(temporary_directory) / "content.db"
            with sqlite3.connect(database_path) as connection:
                connection.execute(
                    """
                    CREATE TABLE files (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        relative_path TEXT NOT NULL UNIQUE,
                        size_bytes INTEGER NOT NULL,
                        modified_ns INTEGER NOT NULL,
                        first_seen_ns INTEGER,
                        is_present INTEGER NOT NULL DEFAULT 1
                    )
                    """
                )
                connection.execute(
                    """
                    INSERT INTO files (
                        id, relative_path, size_bytes, modified_ns, first_seen_ns
                    ) VALUES (7, 'existing.txt', 12, 34, 56)
                    """
                )

            initialize_database(database_path)
            info = get_file_info(7, database_path)
            self.assertIsNotNone(info)
            self.assertEqual(info["source"], "content")
            self.assertEqual(info["relative_path"], "existing.txt")


if __name__ == "__main__":
    unittest.main()

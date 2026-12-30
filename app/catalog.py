import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path, PurePosixPath
from typing import TypedDict

CONTENT_DIR = Path(os.environ.get("CONTENT_DIR", "/srv/content"))
DATABASE_PATH = Path(os.environ.get("DATABASE_PATH", "data/content.db"))


class FileInfo(TypedDict):
    relative_path: str
    size_bytes: int
    modified_ns: int
    first_seen_ns: int | None


def initialize_database(database_path: Path = DATABASE_PATH) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database_path)) as connection:
        with connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    relative_path TEXT NOT NULL UNIQUE,
                    size_bytes INTEGER NOT NULL,
                    modified_ns INTEGER NOT NULL,
                    first_seen_ns INTEGER,
                    is_present INTEGER NOT NULL DEFAULT 1
                )
                """
            )
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(files)")
            }
            if "first_seen_ns" not in columns:
                connection.execute("ALTER TABLE files ADD COLUMN first_seen_ns INTEGER")


def scan_content_files(content_dir: Path) -> list[tuple[str, int, int]]:
    if not content_dir.is_dir():
        raise FileNotFoundError(f"Content directory does not exist: {content_dir}")

    files = []

    def raise_walk_error(error: OSError) -> None:
        raise error

    for current, directories, filenames in os.walk(
        content_dir, followlinks=False, onerror=raise_walk_error
    ):
        current_path = Path(current)
        directories[:] = [
            name
            for name in directories
            if not name.startswith(".") and not (current_path / name).is_symlink()
        ]

        for name in filenames:
            path = current_path / name
            if name.startswith(".") or path.is_symlink() or not path.is_file():
                continue
            stat = path.stat()
            relative_path = path.relative_to(content_dir).as_posix()
            files.append((relative_path, stat.st_size, stat.st_mtime_ns))

    return files


def sync_content(
    content_dir: Path = CONTENT_DIR, database_path: Path = DATABASE_PATH
) -> int:
    files = scan_content_files(content_dir)
    initialize_database(database_path)
    first_seen_ns = time.time_ns()

    with closing(sqlite3.connect(database_path)) as connection:
        with connection:
            connection.execute("UPDATE files SET is_present = 0")
            connection.executemany(
                """
                INSERT INTO files (
                    relative_path, size_bytes, modified_ns, first_seen_ns, is_present
                )
                VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(relative_path) DO UPDATE SET
                    size_bytes = excluded.size_bytes,
                    modified_ns = excluded.modified_ns,
                    is_present = 1
                """,
                [(*file, first_seen_ns) for file in files],
            )

    return len(files)


def list_files(database_path: Path = DATABASE_PATH) -> list[sqlite3.Row]:
    initialize_database(database_path)
    with closing(sqlite3.connect(database_path)) as connection:
        connection.row_factory = sqlite3.Row
        return connection.execute(
            """
            SELECT id, relative_path, size_bytes
            FROM files
            WHERE is_present = 1
            ORDER BY relative_path
            """
        ).fetchall()


def get_file(file_id: int, database_path: Path = DATABASE_PATH) -> str | None:
    initialize_database(database_path)
    with closing(sqlite3.connect(database_path)) as connection:
        row = connection.execute(
            "SELECT relative_path FROM files WHERE id = ? AND is_present = 1",
            (file_id,),
        ).fetchone()
    return row[0] if row else None


def get_file_info(
    file_id: int, database_path: Path = DATABASE_PATH
) -> FileInfo | None:
    initialize_database(database_path)
    with closing(sqlite3.connect(database_path)) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            """
            SELECT relative_path, size_bytes, modified_ns, first_seen_ns
            FROM files
            WHERE id = ? AND is_present = 1
            """,
            (file_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "relative_path": row["relative_path"],
        "size_bytes": row["size_bytes"],
        "modified_ns": row["modified_ns"],
        "first_seen_ns": row["first_seen_ns"],
    }


def resolve_content_path(relative_path: str, content_dir: Path = CONTENT_DIR) -> Path | None:
    relative = PurePosixPath(relative_path)
    if relative.is_absolute() or ".." in relative.parts:
        return None

    root = content_dir.resolve()
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            return None

    try:
        resolved = path.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError):
        return None

    return resolved if resolved.is_file() else None

import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path, PurePosixPath
from typing import Callable, TypedDict

CONTENT_DIR = Path(os.environ.get("CONTENT_DIR", "/srv/content"))
CONTENT_DIR2 = (
    Path(os.environ["CONTENT_DIR2"]) if os.environ.get("CONTENT_DIR2") else None
)
CONTENT_DIR3 = (
    Path(os.environ["CONTENT_DIR3"]) if os.environ.get("CONTENT_DIR3") else None
)
CONTENT_DIR4 = (
    Path(os.environ["CONTENT_DIR4"]) if os.environ.get("CONTENT_DIR4") else None
)
CONTENT_SOURCE_DIRS = {
    "content": CONTENT_DIR,
    "content2": CONTENT_DIR2,
    "content3": CONTENT_DIR3,
    "content4": CONTENT_DIR4,
}
DATABASE_PATH = Path(os.environ.get("DATABASE_PATH", "data/content.db"))


class FileInfo(TypedDict):
    source: str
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
                    source TEXT NOT NULL DEFAULT 'content',
                    relative_path TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    modified_ns INTEGER NOT NULL,
                    first_seen_ns INTEGER,
                    is_present INTEGER NOT NULL DEFAULT 1,
                    UNIQUE(source, relative_path)
                )
                """
            )
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(files)")
            }
            if "first_seen_ns" not in columns:
                connection.execute("ALTER TABLE files ADD COLUMN first_seen_ns INTEGER")
            if "source" not in columns:
                connection.execute("ALTER TABLE files RENAME TO files_legacy")
                connection.execute(
                    """
                    CREATE TABLE files (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        source TEXT NOT NULL DEFAULT 'content',
                        relative_path TEXT NOT NULL,
                        size_bytes INTEGER NOT NULL,
                        modified_ns INTEGER NOT NULL,
                        first_seen_ns INTEGER,
                        is_present INTEGER NOT NULL DEFAULT 1,
                        UNIQUE(source, relative_path)
                    )
                    """
                )
                connection.execute(
                    """
                    INSERT INTO files (
                        id, source, relative_path, size_bytes, modified_ns,
                        first_seen_ns, is_present
                    )
                    SELECT id, 'content', relative_path, size_bytes, modified_ns,
                           first_seen_ns, is_present
                    FROM files_legacy
                    """
                )
                connection.execute("DROP TABLE files_legacy")
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_files_present_source_path
                ON files (is_present, source, relative_path)
                """
            )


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
    content_dir: Path = CONTENT_DIR,
    database_path: Path = DATABASE_PATH,
    content_dir2: Path | None = CONTENT_DIR2,
    content_dir3: Path | None = CONTENT_DIR3,
    content_dir4: Path | None = CONTENT_DIR4,
) -> int:
    files = [
        (source, relative_path, size, modified_ns)
        for source, directory in (
            ("content", content_dir),
            ("content2", content_dir2),
            ("content3", content_dir3),
            ("content4", content_dir4),
        )
        if directory is not None
        for relative_path, size, modified_ns in scan_content_files(directory)
    ]
    initialize_database(database_path)
    first_seen_ns = time.time_ns()

    with closing(sqlite3.connect(database_path)) as connection:
        with connection:
            connection.execute("UPDATE files SET is_present = 0")
            connection.executemany(
                """
                INSERT INTO files (
                    source, relative_path, size_bytes, modified_ns, first_seen_ns,
                    is_present
                )
                VALUES (?, ?, ?, ?, ?, 1)
                ON CONFLICT(source, relative_path) DO UPDATE SET
                    size_bytes = excluded.size_bytes,
                    modified_ns = excluded.modified_ns,
                    is_present = 1
                """,
                [
                    (source, relative_path, size, modified_ns, first_seen_ns)
                    for source, relative_path, size, modified_ns in files
                ],
            )

    return len(files)


def list_files(database_path: Path = DATABASE_PATH) -> list[sqlite3.Row]:
    initialize_database(database_path)
    with closing(sqlite3.connect(database_path)) as connection:
        connection.row_factory = sqlite3.Row
        return connection.execute(
            """
            SELECT id, source, relative_path, size_bytes
            FROM files
            WHERE is_present = 1
            ORDER BY source, relative_path
            """
        ).fetchall()


def list_files_page(
    query: str,
    source: str,
    category: str,
    page: int,
    page_size: int,
    category_resolver: Callable[[str], str],
    database_path: Path = DATABASE_PATH,
) -> tuple[list[sqlite3.Row], int]:
    initialize_database(database_path)
    escaped_query = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    offset = (page - 1) * page_size
    with closing(sqlite3.connect(database_path)) as connection:
        connection.row_factory = sqlite3.Row
        conditions = ["is_present = 1"]
        parameters: list[object] = []
        if source != "all":
            conditions.append("source = ?")
            parameters.append(source)
        if query:
            connection.create_function("casefold", 1, str.casefold, deterministic=True)
            conditions.append(
                "casefold(relative_path) LIKE '%' || casefold(?) || '%' ESCAPE '\\'"
            )
            parameters.append(escaped_query)
        if category != "all":
            connection.create_function("file_category", 1, category_resolver)
            conditions.append("file_category(relative_path) = ?")
            parameters.append(category)
        filters = f"WHERE {' AND '.join(conditions)}"
        total = connection.execute(
            f"SELECT COUNT(*) FROM files {filters}", tuple(parameters)
        ).fetchone()[0]
        rows = connection.execute(
            f"""
            SELECT id, source, relative_path, size_bytes
            FROM files
            {filters}
            ORDER BY source, relative_path
            LIMIT ? OFFSET ?
            """,
            (*parameters, page_size, offset),
        ).fetchall()
    return rows, total


def list_files_by_ids(
    file_ids: set[int], database_path: Path = DATABASE_PATH
) -> list[sqlite3.Row]:
    if not file_ids:
        return []
    initialize_database(database_path)
    placeholders = ",".join("?" for _ in file_ids)
    with closing(sqlite3.connect(database_path)) as connection:
        connection.row_factory = sqlite3.Row
        return connection.execute(
            f"""
            SELECT id, source, relative_path, size_bytes
            FROM files
            WHERE is_present = 1 AND id IN ({placeholders})
            ORDER BY source, relative_path
            """,
            tuple(file_ids),
        ).fetchall()


def list_files_in_folder(
    source: str, parent_path: str, database_path: Path = DATABASE_PATH
) -> list[sqlite3.Row]:
    initialize_database(database_path)
    with closing(sqlite3.connect(database_path)) as connection:
        connection.row_factory = sqlite3.Row
        if parent_path:
            prefix = f"{parent_path}/"
            rows = connection.execute(
                """
                SELECT id, source, relative_path, size_bytes
                FROM files
                WHERE is_present = 1
                  AND source = ?
                  AND substr(relative_path, 1, ?) = ?
                  AND instr(substr(relative_path, ?), '/') = 0
                ORDER BY relative_path
                """,
                (source, len(prefix), prefix, len(prefix) + 1),
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT id, source, relative_path, size_bytes
                FROM files
                WHERE is_present = 1
                  AND source = ?
                  AND instr(relative_path, '/') = 0
                ORDER BY relative_path
                """,
                (source,),
            ).fetchall()
    return rows


def get_file_info(
    file_id: int, database_path: Path = DATABASE_PATH
) -> FileInfo | None:
    initialize_database(database_path)
    with closing(sqlite3.connect(database_path)) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            """
            SELECT source, relative_path, size_bytes, modified_ns, first_seen_ns
            FROM files
            WHERE id = ? AND is_present = 1
            """,
            (file_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "source": row["source"],
        "relative_path": row["relative_path"],
        "size_bytes": row["size_bytes"],
        "modified_ns": row["modified_ns"],
        "first_seen_ns": row["first_seen_ns"],
    }


def resolve_content_path(
    relative_path: str,
    content_dir: Path = CONTENT_DIR,
    source: str = "content",
) -> Path | None:
    relative = PurePosixPath(relative_path)
    if relative.is_absolute() or ".." in relative.parts:
        return None

    if source not in CONTENT_SOURCE_DIRS:
        return None
    if source != "content":
        content_dir = CONTENT_SOURCE_DIRS[source]
        if content_dir is None:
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

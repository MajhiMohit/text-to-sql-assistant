"""Read-only, validated access to the local Olist SQLite database."""

from __future__ import annotations

import gzip
import os
import shutil
import sqlite3
import tempfile
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .validator import ALLOWED_FUNCTIONS, ALLOWED_TABLES, validate_sql


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATABASE = PROJECT_ROOT / "data" / "olist.db"
DEFAULT_COMPRESSED_DATABASE = PROJECT_ROOT / "data" / "olist.db.gz"
MAX_RESULT_ROWS = 500
QUERY_TIMEOUT_SECONDS = 10.0
EXPECTED_SALES_COLUMNS = (
    "order_id",
    "order_date",
    "category_english",
    "customer_state",
    "seller_state",
    "price",
    "freight_value",
    "order_status",
)


@dataclass(frozen=True)
class QueryResult:
    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]
    truncated: bool


class QueryTimeoutError(TimeoutError):
    """Raised when a query exceeds the ten-second execution limit."""


def _read_only_uri(database_path: Path) -> str:
    return f"{database_path.resolve().as_uri()}?mode=ro"


def _validate_database_file(database_path: Path) -> None:
    with closing(
        sqlite3.connect(
            _read_only_uri(database_path), uri=True, timeout=QUERY_TIMEOUT_SECONDS
        )
    ) as connection:
        objects = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%'"
            )
        }
        if objects != ALLOWED_TABLES:
            missing = sorted(ALLOWED_TABLES - objects)
            extra = sorted(objects - ALLOWED_TABLES)
            raise ValueError(
                f"Compressed database has the wrong schema; missing={missing}, extra={extra}"
            )
        if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Compressed database failed SQLite integrity_check.")
        if connection.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Compressed database has foreign-key violations.")
        columns = tuple(
            row[1] for row in connection.execute("PRAGMA table_info(sales)")
        )
        if columns != EXPECTED_SALES_COLUMNS:
            raise ValueError(f"Compressed database has unexpected sales columns: {columns}")


def ensure_database(
    database_path: Path = DEFAULT_DATABASE,
    compressed_path: Path = DEFAULT_COMPRESSED_DATABASE,
) -> Path:
    """Restore the gzip copy only when the active database file is missing."""
    database_path = Path(database_path).resolve()
    compressed_path = Path(compressed_path).resolve()
    if database_path.is_file():
        return database_path
    if not compressed_path.is_file():
        raise FileNotFoundError(
            f"Database not found at {database_path}, and compressed backup "
            f"not found at {compressed_path}."
        )

    database_path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary_name = tempfile.mkstemp(
        prefix=f".{database_path.name}.restore.", suffix=".tmp",
        dir=database_path.parent,
    )
    os.close(handle)
    temporary_path = Path(temporary_name)
    try:
        with gzip.open(compressed_path, "rb") as compressed, temporary_path.open(
            "wb"
        ) as restored:
            shutil.copyfileobj(compressed, restored, length=1024 * 1024)
            restored.flush()
            os.fsync(restored.fileno())

        _validate_database_file(temporary_path)
        try:
            os.link(temporary_path, database_path)
        except FileExistsError:
            _validate_database_file(database_path)
        return database_path
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _sqlite_authorizer(
    action: int,
    argument_one: str | None,
    argument_two: str | None,
    database_name: str | None,
    trigger_name: str | None,
) -> int:
    if action == sqlite3.SQLITE_READ:
        if argument_one and argument_one.casefold() in ALLOWED_TABLES:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    if action == sqlite3.SQLITE_FUNCTION:
        function_name = (argument_two or argument_one or "").casefold()
        if function_name in ALLOWED_FUNCTIONS:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    allowed_actions = {sqlite3.SQLITE_SELECT}
    recursive_action = getattr(sqlite3, "SQLITE_RECURSIVE", None)
    if recursive_action is not None:
        allowed_actions.add(recursive_action)
    return (
        sqlite3.SQLITE_OK if action in allowed_actions else sqlite3.SQLITE_DENY
    )


def execute_query(
    sql: str,
    database_path: Path = DEFAULT_DATABASE,
    compressed_path: Path = DEFAULT_COMPRESSED_DATABASE,
) -> QueryResult:
    """Run one validated read-only query, returning at most 500 rows."""
    normalized_sql = validate_sql(sql)
    database_path = ensure_database(database_path, compressed_path)
    deadline = time.monotonic() + QUERY_TIMEOUT_SECONDS
    connection = sqlite3.connect(
        _read_only_uri(database_path),
        uri=True,
        timeout=QUERY_TIMEOUT_SECONDS,
    )
    cursor: sqlite3.Cursor | None = None
    try:
        connection.execute("PRAGMA query_only = ON")
        connection.set_authorizer(_sqlite_authorizer)
        connection.set_progress_handler(
            lambda: int(time.monotonic() >= deadline), 1000
        )
        cursor = connection.execute(normalized_sql)
        columns = tuple(description[0] for description in cursor.description or ())
        fetched = cursor.fetchmany(MAX_RESULT_ROWS + 1)
        truncated = len(fetched) > MAX_RESULT_ROWS
        return QueryResult(
            columns=columns,
            rows=tuple(tuple(row) for row in fetched[:MAX_RESULT_ROWS]),
            truncated=truncated,
        )
    except sqlite3.OperationalError as error:
        if (
            time.monotonic() >= deadline
            and "interrupted" in str(error).casefold()
        ):
            raise QueryTimeoutError(
                f"Query exceeded {QUERY_TIMEOUT_SECONDS:g} seconds."
            ) from error
        raise
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()

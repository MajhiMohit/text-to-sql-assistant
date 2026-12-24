"""Isolated temporary SQLite databases for per-session CSV uploads."""

from __future__ import annotations

import csv
import io
import os
import secrets
import sqlite3
import tempfile
import threading
import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from .csv_upload import CSVInspection, CSVUploadError, csv_field_limit, inspect_csv
from .db import QueryResult
from .validator import ALLOWED_FUNCTIONS, SQLValidationError, validate_sql


SQLiteValue = int | float | str | None


MAX_ACTIVE_UPLOADS = 10
UPLOAD_IDLE_TTL_SECONDS = 60 * 60
UPLOAD_ABSOLUTE_TTL_SECONDS = 4 * 60 * 60
UPLOAD_QUERY_TIMEOUT_SECONDS = 10.0
UPLOAD_RESULT_LIMIT = 500
UPLOAD_TABLES = frozenset({"uploaded_data"})


class UploadSessionError(RuntimeError):
    """Raised when an upload session is missing, expired, or busy."""


class UploadCapacityError(RuntimeError):
    """Raised when the app has reached its active-upload database limit."""


@dataclass
class _UploadLease:
    created_at: float
    last_activity: float
    database_path: Path | None = None
    pending: bool = False


def _upload_authorizer(
    action: int,
    argument_one: str | None,
    argument_two: str | None,
    database_name: str | None,
    trigger_name: str | None,
) -> int:
    if action == sqlite3.SQLITE_READ:
        return (
            sqlite3.SQLITE_OK
            if argument_one and argument_one.casefold() in UPLOAD_TABLES
            else sqlite3.SQLITE_DENY
        )
    if action == sqlite3.SQLITE_FUNCTION:
        function_name = (argument_two or argument_one or "").casefold()
        return (
            sqlite3.SQLITE_OK
            if function_name in ALLOWED_FUNCTIONS
            else sqlite3.SQLITE_DENY
        )
    allowed_actions = {sqlite3.SQLITE_SELECT}
    recursive_action = getattr(sqlite3, "SQLITE_RECURSIVE", None)
    if recursive_action is not None:
        allowed_actions.add(recursive_action)
    return sqlite3.SQLITE_OK if action in allowed_actions else sqlite3.SQLITE_DENY


def _quoted_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _row_value(value: str, sqlite_type: str) -> SQLiteValue:
    if value == "":
        return None
    trimmed = value.strip()
    if sqlite_type == "INTEGER":
        return int(trimmed)
    if sqlite_type == "REAL":
        return float(trimmed)
    return value


def _build_database(content: bytes, inspection: CSVInspection, path: Path) -> None:
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".upload-", suffix=".tmp", dir=path.parent
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    columns_sql = ", ".join(
        f"{_quoted_identifier(column.name)} {column.sqlite_type}"
        for column in inspection.columns
    )
    insert_sql = (
        f"INSERT INTO uploaded_data VALUES "
        f"({', '.join('?' for _ in inspection.columns)})"
    )
    try:
        connection = sqlite3.connect(temporary_path)
        try:
            connection.execute(
                f"CREATE TABLE uploaded_data ({columns_sql})"
            )
            with csv_field_limit():
                text = content.decode("utf-8-sig", errors="strict")
                rows = csv.reader(
                    io.StringIO(text, newline=""),
                    delimiter=inspection.delimiter,
                    strict=True,
                )
                next(rows)
                batch: list[tuple[SQLiteValue, ...]] = []
                for row in rows:
                    batch.append(
                        tuple(
                            _row_value(value, column.sqlite_type)
                            for value, column in zip(row, inspection.columns)
                        )
                    )
                    if len(batch) >= 1000:
                        connection.executemany(insert_sql, batch)
                        batch.clear()
                if batch:
                    connection.executemany(insert_sql, batch)
            connection.commit()
        finally:
            connection.close()

        with closing(sqlite3.connect(temporary_path)) as check:
            if check.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise CSVUploadError("The uploaded CSV could not be verified.")
        os.replace(temporary_path, path)
    except (csv.Error, OSError, UnicodeError, ValueError, sqlite3.Error) as error:
        if isinstance(error, CSVUploadError):
            raise
        raise CSVUploadError(
            "The CSV passed inspection but could not be loaded into temporary storage."
        ) from error
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


class UploadSessionManager:
    """Own session capabilities, temporary databases, expiry, and safe queries."""

    def __init__(
        self,
        root: Path,
        *,
        max_active_uploads: int = MAX_ACTIVE_UPLOADS,
        idle_ttl_seconds: float = UPLOAD_IDLE_TTL_SECONDS,
        absolute_ttl_seconds: float = UPLOAD_ABSOLUTE_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_active_uploads < 1:
            raise ValueError("max_active_uploads must be at least one.")
        if idle_ttl_seconds <= 0 or absolute_ttl_seconds <= 0:
            raise ValueError("Upload session lifetimes must be positive.")
        self._root = Path(root).resolve()
        self._root.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            self._root.chmod(0o700)
        self._max_active_uploads = max_active_uploads
        self._idle_ttl_seconds = idle_ttl_seconds
        self._absolute_ttl_seconds = absolute_ttl_seconds
        self._clock = clock
        self._lock = threading.RLock()
        self._leases: dict[str, _UploadLease] = {}
        self.cleanup_expired_files()

    def create_session(self) -> str:
        capability = secrets.token_urlsafe(32)
        now = self._clock()
        with self._lock:
            self._leases[capability] = _UploadLease(now, now)
        return capability

    def session_is_active(self, capability: str) -> bool:
        with self._lock:
            try:
                self._get_lease(capability, self._clock())
            except UploadSessionError:
                return False
            return True

    def session_has_upload(self, capability: str) -> bool:
        with self._lock:
            try:
                lease = self._get_lease(capability, self._clock())
            except UploadSessionError:
                return False
            return lease.database_path is not None

    def _active_database_count(self) -> int:
        return sum(
            lease.database_path is not None or lease.pending
            for lease in self._leases.values()
        )

    def _get_lease(self, capability: str, now: float) -> _UploadLease:
        lease = self._leases.get(capability)
        if lease is None:
            raise UploadSessionError("This upload session is missing or expired.")
        if (
            now - lease.last_activity >= self._idle_ttl_seconds
            or now - lease.created_at >= self._absolute_ttl_seconds
        ):
            self._remove_lease(capability, lease)
            raise UploadSessionError("This upload session has expired.")
        return lease

    def _remove_lease(self, capability: str, lease: _UploadLease) -> None:
        self._leases.pop(capability, None)
        if lease.database_path is not None:
            lease.database_path.unlink(missing_ok=True)

    def upload_csv(
        self, capability: str, content: bytes, *, filename: str
    ) -> CSVInspection:
        with self._lock:
            self._get_lease(capability, self._clock())
        inspection = inspect_csv(content, filename=filename)
        now = self._clock()
        with self._lock:
            lease = self._get_lease(capability, now)
            if lease.pending:
                raise UploadSessionError("An upload is already in progress.")
            if (
                lease.database_path is None
                and self._active_database_count() >= self._max_active_uploads
            ):
                raise UploadCapacityError(
                    "All upload slots are in use. Please try again later."
                )
            lease.pending = True

        candidate = self._root / f"upload-{secrets.token_hex(24)}.sqlite3"
        try:
            _build_database(content, inspection, candidate)
            with self._lock:
                lease = self._get_lease(capability, self._clock())
                old_path = lease.database_path
                if old_path is None:
                    final_path = candidate
                else:
                    final_path = old_path
                    os.replace(candidate, final_path)
                if old_path is None:
                    lease.database_path = final_path
                lease.last_activity = self._clock()
                lease.pending = False
            return inspection
        finally:
            with self._lock:
                active_lease = self._leases.get(capability)
                if active_lease is not None:
                    active_lease.pending = False
                active_path = (
                    active_lease.database_path if active_lease is not None else None
                )
            if candidate.exists() and candidate != active_path:
                candidate.unlink(missing_ok=True)

    def execute_query(self, capability: str, sql: str) -> QueryResult:
        normalized_sql = validate_sql(sql, allowed_tables=UPLOAD_TABLES)
        with self._lock:
            lease = self._get_lease(capability, self._clock())
            if lease.database_path is None:
                raise UploadSessionError("Upload a CSV before querying this session.")
            lease.last_activity = self._clock()
            deadline = self._clock() + UPLOAD_QUERY_TIMEOUT_SECONDS
            uri = f"{lease.database_path.resolve().as_uri()}?mode=ro"
            connection = sqlite3.connect(
                uri, uri=True, timeout=UPLOAD_QUERY_TIMEOUT_SECONDS
            )
            cursor: sqlite3.Cursor | None = None
            try:
                connection.execute("PRAGMA query_only = ON")
                connection.set_authorizer(_upload_authorizer)
                connection.set_progress_handler(
                    lambda: int(self._clock() >= deadline), 1000
                )
                cursor = connection.execute(normalized_sql)
                columns = tuple(
                    description[0] for description in cursor.description or ()
                )
                fetched = cursor.fetchmany(UPLOAD_RESULT_LIMIT + 1)
                return QueryResult(
                    columns=columns,
                    rows=tuple(
                        tuple(row) for row in fetched[:UPLOAD_RESULT_LIMIT]
                    ),
                    truncated=len(fetched) > UPLOAD_RESULT_LIMIT,
                )
            except sqlite3.OperationalError as error:
                if (
                    self._clock() >= deadline
                    and "interrupted" in str(error).casefold()
                ):
                    raise TimeoutError(
                        "The upload query exceeded 10 seconds."
                    ) from error
                raise
            finally:
                if cursor is not None:
                    cursor.close()
                connection.close()

    def cleanup_expired(self) -> int:
        now = self._clock()
        removed = 0
        with self._lock:
            for capability, lease in tuple(self._leases.items()):
                if (
                    now - lease.last_activity >= self._idle_ttl_seconds
                    or now - lease.created_at >= self._absolute_ttl_seconds
                ):
                    self._remove_lease(capability, lease)
                    removed += int(lease.database_path is not None)
        self.cleanup_expired_files()
        return removed

    def cleanup_expired_files(self) -> int:
        """Remove only stale upload-owned SQLite files and staging files."""
        cutoff = time.time() - self._absolute_ttl_seconds
        removed = 0
        for pattern in ("upload-*.sqlite3", ".upload-*.tmp"):
            for path in self._root.glob(pattern):
                try:
                    if path.stat().st_mtime < cutoff:
                        path.unlink()
                        removed += 1
                except FileNotFoundError:
                    continue
        return removed

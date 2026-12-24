"""Strict, bounded inspection of user-supplied CSV files."""

from __future__ import annotations

import csv
import io
import math
import re
import threading
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator, Literal


MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_ROWS = 100_000
MAX_COLUMNS = 50
PREVIEW_ROWS = 10
_DELIMITERS = (",", ";", "\t", "|")
_INTEGER = re.compile(r"[+-]?(?:0|[1-9][0-9]*)\Z")
_LEADING_ZERO_NUMBER = re.compile(r"[+-]?0[0-9]+(?:[.]|[eE]|\Z)")
_CSV_FIELD_LIMIT_LOCK = threading.RLock()


@contextmanager
def csv_field_limit() -> Iterator[None]:
    """Temporarily allow one CSV field up to the upload's byte limit."""
    with _CSV_FIELD_LIMIT_LOCK:
        previous_limit = csv.field_size_limit()
        csv.field_size_limit(MAX_UPLOAD_BYTES)
        try:
            yield
        finally:
            csv.field_size_limit(previous_limit)


class CSVUploadError(ValueError):
    """Raised when an uploaded CSV cannot be safely inspected or loaded."""


@dataclass(frozen=True)
class CSVColumn:
    original_name: str
    name: str
    sqlite_type: Literal["INTEGER", "REAL", "TEXT"]


@dataclass(frozen=True)
class CSVInspection:
    columns: tuple[CSVColumn, ...]
    row_count: int
    delimiter: str
    preview_rows: tuple[tuple[str, ...], ...]


def _read_sample(text: str, delimiter: str) -> list[list[str]] | None:
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    sample: list[list[str]] = []
    try:
        for row in reader:
            if not row:
                return None
            sample.append(row)
            if len(sample) >= 25:
                break
    except csv.Error:
        return None
    return sample


def _detect_delimiter(text: str) -> str:
    candidates: list[tuple[str, int]] = []
    for delimiter in _DELIMITERS:
        sample = _read_sample(text, delimiter)
        if sample is None or not sample:
            continue
        width = len(sample[0])
        if width and all(len(row) == width for row in sample):
            candidates.append((delimiter, width))

    multi_column = [
        delimiter for delimiter, width in candidates if width > 1
    ]
    if len(multi_column) > 1:
        raise CSVUploadError(
            "The CSV delimiter is ambiguous. Use one consistent comma, semicolon, tab, or pipe delimiter."
        )
    if multi_column:
        return multi_column[0]
    if any(width == 1 for _, width in candidates):
        return ","
    raise CSVUploadError(
        "The CSV appears malformed or its delimiter could not be detected. "
        "Use comma, semicolon, tab, or pipe."
    )


def _normalize_header(header: str) -> str:
    normalized = unicodedata.normalize("NFKD", header)
    ascii_name = normalized.encode("ascii", errors="ignore").decode("ascii").casefold()
    name = re.sub(r"[^a-z0-9]+", "_", ascii_name).strip("_")
    if not name or name[0].isdigit():
        name = f"column_{name}" if name else "column"
    return name


def _infer_value_type(value: str) -> Literal["INTEGER", "REAL", "TEXT"] | None:
    if value == "":
        return None
    if _LEADING_ZERO_NUMBER.match(value):
        return "TEXT"
    if _INTEGER.fullmatch(value):
        return "INTEGER"
    try:
        number = float(value)
    except ValueError:
        return "TEXT"
    if math.isfinite(number) and any(mark in value for mark in ".eE"):
        return "REAL"
    return "TEXT"


def _merge_types(
    current: Literal["INTEGER", "REAL", "TEXT"] | None,
    incoming: Literal["INTEGER", "REAL", "TEXT"] | None,
) -> Literal["INTEGER", "REAL", "TEXT"] | None:
    if incoming is None:
        return current
    if current is None or current == "TEXT":
        return incoming if current is None else current
    if incoming == "TEXT":
        return "TEXT"
    if current == "REAL" or incoming == "REAL":
        return "REAL"
    return "INTEGER"


def _inspect_csv(content: bytes, *, filename: str) -> CSVInspection:
    if not isinstance(content, bytes) or not content:
        raise CSVUploadError("The CSV file is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise CSVUploadError("The CSV file exceeds the 10 MB upload limit.")
    if not filename.casefold().endswith(".csv"):
        raise CSVUploadError("Upload a file with the .csv extension.")

    try:
        text = content.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as error:
        raise CSVUploadError(
            "The CSV must use UTF-8 encoding. UTF-8 files with a BOM are supported."
        ) from error
    if not text.strip():
        raise CSVUploadError("The CSV file is empty.")

    delimiter = _detect_delimiter(text)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    try:
        raw_headers = next(reader)
    except (StopIteration, csv.Error) as error:
        raise CSVUploadError("The CSV header is missing or malformed.") from error

    headers = [header.strip() for header in raw_headers]
    if not headers or any(not header for header in headers):
        raise CSVUploadError("CSV headers must not be blank.")
    if len(headers) > MAX_COLUMNS:
        raise CSVUploadError("The CSV exceeds the limit of 50 columns.")
    if len({header.casefold() for header in headers}) != len(headers):
        raise CSVUploadError(
            "CSV headers must be unique; duplicate headers are not allowed."
        )

    safe_names = [_normalize_header(header) for header in headers]
    if len(set(safe_names)) != len(safe_names):
        raise CSVUploadError(
            "CSV headers must normalize to unique SQL column names."
        )

    inferred: list[Literal["INTEGER", "REAL", "TEXT"] | None] = [None] * len(headers)
    preview: list[tuple[str, ...]] = []
    row_count = 0
    try:
        for row in reader:
            if not row or len(row) != len(headers):
                raise CSVUploadError(
                    "Every CSV row must contain the same number of columns as the header."
                )
            row_count += 1
            if row_count > MAX_ROWS:
                raise CSVUploadError("The CSV exceeds the limit of 100,000 rows.")
            if len(preview) < PREVIEW_ROWS:
                preview.append(tuple(row))
            for index, value in enumerate(row):
                inferred[index] = _merge_types(
                    inferred[index], _infer_value_type(value.strip())
                )
    except csv.Error as error:
        raise CSVUploadError("The CSV contains malformed quoting or rows.") from error

    if not row_count:
        raise CSVUploadError("The CSV has headers but no data rows.")

    return CSVInspection(
        columns=tuple(
            CSVColumn(original_name=header, name=name, sqlite_type=sqlite_type)
            for header, name, sqlite_type in zip(
                headers, safe_names, (value or "TEXT" for value in inferred)
            )
        ),
        row_count=row_count,
        delimiter=delimiter,
        preview_rows=tuple(preview),
    )


def inspect_csv(content: bytes, *, filename: str) -> CSVInspection:
    """Validate a CSV and return schema plus a small preview without retaining its rows."""
    with csv_field_limit():
        return _inspect_csv(content, filename=filename)

"""CSV serialization that neutralizes spreadsheet formulas in text cells."""

from __future__ import annotations

import csv
import io
import re


_FORMULA_PREFIX = re.compile(r"^[\s\x00-\x1f]*[=+\-@]")


def _safe_cell(value: object) -> object:
    if isinstance(value, str) and _FORMULA_PREFIX.match(value):
        return "'" + value
    return value


def build_safe_csv(
    columns: tuple[str, ...], rows: tuple[tuple[object, ...], ...]
) -> bytes:
    """Return UTF-8 CSV with formula-like text neutralized in headers and cells."""
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(_safe_cell(column) for column in columns)
    writer.writerows(
        tuple(_safe_cell(value) for value in row) for row in rows
    )
    return output.getvalue().encode("utf-8")

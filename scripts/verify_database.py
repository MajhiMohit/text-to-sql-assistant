"""Read-only checks for the local Olist SQLite database."""

from __future__ import annotations

import argparse
import csv
import sqlite3
from collections import Counter
from pathlib import Path

if __package__:
    from .load_olist import CSV_FILES, DEFAULT_DATABASE, DEFAULT_RAW_DIR
else:
    from load_olist import CSV_FILES, DEFAULT_DATABASE, DEFAULT_RAW_DIR


EXPECTED_VIEW_COLUMNS = (
    "order_id",
    "order_date",
    "category_english",
    "customer_state",
    "seller_state",
    "price",
    "freight_value",
    "order_status",
)


def _csv_row_count(path: Path) -> int:
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        return max(sum(1 for _ in csv.reader(source)) - 1, 0)


def _csv_distinct_count(path: Path, column: str) -> int:
    values: set[str] = set()
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            values.add(row[column])
    return len(values)


def _source_order_summary(path: Path) -> tuple[str | None, str | None, dict[str, int]]:
    latest_order: str | None = None
    latest_delivered: str | None = None
    delivered_months = Counter()
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            timestamp = row["order_purchase_timestamp"]
            if timestamp and (latest_order is None or timestamp > latest_order):
                latest_order = timestamp
            if row["order_status"] == "delivered":
                if timestamp and (
                    latest_delivered is None or timestamp > latest_delivered
                ):
                    latest_delivered = timestamp
                if timestamp.startswith("2018-"):
                    delivered_months[timestamp[:7]] += 1
    all_months = {
        f"2018-{month:02d}": delivered_months[f"2018-{month:02d}"]
        for month in range(1, 13)
    }
    return (
        latest_order,
        latest_delivered[:10] if latest_delivered else None,
        all_months,
    )


def verify_database(
    database_path: Path = DEFAULT_DATABASE, raw_dir: Path = DEFAULT_RAW_DIR
) -> dict[str, object]:
    """Check integrity, source row counts, foreign keys, the sales view, and dates."""
    database_path = Path(database_path).resolve()
    raw_dir = Path(raw_dir).resolve()
    if not database_path.is_file():
        raise FileNotFoundError(f"Database not found: {database_path}")

    uri = f"{database_path.as_uri()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as connection:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"SQLite integrity check failed: {integrity}")

        counts: dict[str, int] = {}
        for table, filename in CSV_FILES.items():
            actual = connection.execute(
                f'SELECT COUNT(*) FROM "{table}"'
            ).fetchone()[0]
            source_path = raw_dir / filename
            if table == "geolocation":
                expected = _csv_distinct_count(
                    source_path, "geolocation_zip_code_prefix"
                )
            else:
                expected = _csv_row_count(source_path)
            if actual != expected:
                raise RuntimeError(
                    f"Row count mismatch for {table}: database has {actual}, CSV has {expected}"
                )
            counts[table] = actual
        geo_key_mismatch = connection.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT geolocation_zip_code_prefix
                FROM geolocation
                GROUP BY geolocation_zip_code_prefix
                HAVING COUNT(*) != 1
            )
            """
        ).fetchone()[0]
        if geo_key_mismatch:
            raise RuntimeError(
                f"Geolocation has {geo_key_mismatch} prefixes with more than one row"
            )

        foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
        if foreign_key_errors:
            raise RuntimeError(
                f"Foreign key check failed: {foreign_key_errors[:5]}"
            )

        columns = tuple(
            row[1] for row in connection.execute("PRAGMA table_info(sales)")
        )
        if columns != EXPECTED_VIEW_COLUMNS:
            raise RuntimeError(f"Unexpected sales columns: {columns}")

        sales_count = connection.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
        if sales_count != counts["order_items"]:
            raise RuntimeError(
                f"sales has {sales_count} rows for {counts['order_items']} order items"
            )

        database_latest = connection.execute(
            "SELECT MAX(order_purchase_timestamp) FROM orders"
        ).fetchone()[0]
        database_as_of_date = connection.execute(
            """
            SELECT date(MAX(order_purchase_timestamp))
            FROM orders
            WHERE order_status = 'delivered'
            """
        ).fetchone()[0]
        delivered_months = {f"2018-{month:02d}": 0 for month in range(1, 13)}
        delivered_months.update(
            connection.execute(
                """
                SELECT substr(order_purchase_timestamp, 1, 7), COUNT(*)
                FROM orders
                WHERE order_status = 'delivered'
                  AND order_purchase_timestamp >= '2018-01-01'
                  AND order_purchase_timestamp < '2019-01-01'
                GROUP BY substr(order_purchase_timestamp, 1, 7)
                """
            ).fetchall()
        )
        source_latest, source_as_of_date, source_delivered_months = (
            _source_order_summary(raw_dir / CSV_FILES["orders"])
        )
        if database_latest != source_latest:
            raise RuntimeError(
                f"Latest order date mismatch: database has {database_latest}, "
                f"source CSV has {source_latest}"
            )
        if database_as_of_date != source_as_of_date:
            raise RuntimeError(
                f"Delivered as-of date mismatch: database has {database_as_of_date}, "
                f"source CSV has {source_as_of_date}"
            )
        if delivered_months != source_delivered_months:
            raise RuntimeError("Delivered-order monthly counts do not match the CSV")

    return {
        "database": str(database_path),
        "database_size_bytes": database_path.stat().st_size,
        "row_counts": counts,
        "foreign_key_errors": 0,
        "sales_columns": columns,
        "sales_rows": sales_count,
        "latest_order_date": database_latest,
        "as_of_date": database_as_of_date,
        "delivered_orders_2018_by_month": delivered_months,
        "read_only": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    args = parser.parse_args()
    report = verify_database(args.database, args.raw_dir)

    print(f"PASS: SQLite database is valid and read-only checks succeeded.")
    print(f"Database: {report['database']}")
    print(
        "Size: "
        f"{report['database_size_bytes']:,} bytes "
        f"({report['database_size_bytes'] / (1024 * 1024):.2f} MiB)"
    )
    print(f"Sales rows: {report['sales_rows']:,}")
    print(f"Latest order date: {report['latest_order_date']}")
    print(f"Delivered-order as-of date: {report['as_of_date']}")
    print("2018 delivered orders by month:")
    for month, count in report["delivered_orders_2018_by_month"].items():
        print(f"  {month}: {count:,}")
    for table, count in report["row_counts"].items():
        print(f"  {table}: {count:,} rows")


if __name__ == "__main__":
    main()

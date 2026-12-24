import csv
import sqlite3
from pathlib import Path

import pytest

from scripts.load_olist import (
    CSV_FILES,
    DEFAULT_DATABASE,
    DEFAULT_RAW_DIR,
    EXPECTED_HEADERS,
    _insert_geolocation,
    build_database,
)
from scripts.verify_database import EXPECTED_VIEW_COLUMNS, verify_database


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATABASE_PATH = PROJECT_ROOT / "data" / "olist.db"
RAW_DIR = PROJECT_ROOT / "data" / "raw"

EXPECTED_COUNTS = {
    "customers": 99_441,
    "geolocation": 19_015,
    "orders": 99_441,
    "order_items": 112_650,
    "order_payments": 103_886,
    "order_reviews": 99_224,
    "products": 32_951,
    "sellers": 3_095,
    "category_translation": 71,
}


@pytest.fixture(scope="module")
def report() -> dict[str, object]:
    return verify_database(DATABASE_PATH, RAW_DIR)


def test_source_and_database_row_counts_match(report: dict[str, object]) -> None:
    assert report["row_counts"] == EXPECTED_COUNTS


def test_database_has_no_foreign_key_violations() -> None:
    with sqlite3.connect(f"{DATABASE_PATH.as_uri()}?mode=ro", uri=True) as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_geolocation_has_exactly_one_row_per_prefix() -> None:
    with sqlite3.connect(f"{DATABASE_PATH.as_uri()}?mode=ro", uri=True) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM geolocation"
        ).fetchone()[0] == 19_015
        assert connection.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT geolocation_zip_code_prefix
                FROM geolocation
                GROUP BY geolocation_zip_code_prefix
                HAVING COUNT(*) != 1
            )
            """
        ).fetchone()[0] == 0


def test_tables_use_without_rowid_storage() -> None:
    with sqlite3.connect(f"{DATABASE_PATH.as_uri()}?mode=ro", uri=True) as connection:
        table_list = {
            row[1]: row[4] for row in connection.execute("PRAGMA table_list")
        }
    assert all(
        table_list[table] == 1
        for table in (
            "customers",
            "geolocation",
            "orders",
            "order_items",
            "order_payments",
            "order_reviews",
            "products",
            "sellers",
            "category_translation",
        )
    )


def test_geolocation_aggregation_uses_average_and_deterministic_place(
    tmp_path: Path,
) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    filename = CSV_FILES["geolocation"]
    with (raw_dir / filename).open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(EXPECTED_HEADERS["geolocation"])
        writer.writerows(
            [
                ("zip-1", "10", "20", "Beta", "SP"),
                ("zip-1", "10", "20", "Beta", "SP"),
                ("zip-1", "20", "40", "Alpha", "SP"),
                ("zip-2", "0", "0", "Zulu", "RJ"),
                ("zip-2", "2", "4", "Alpha", "MG"),
            ]
        )

    with sqlite3.connect(":memory:") as connection:
        connection.execute(
            """
            CREATE TABLE geolocation (
                geolocation_zip_code_prefix TEXT PRIMARY KEY,
                geolocation_lat REAL NOT NULL,
                geolocation_lng REAL NOT NULL,
                geolocation_city TEXT NOT NULL,
                geolocation_state TEXT NOT NULL
            )
            """
        )
        assert _insert_geolocation(connection, raw_dir, chunk_size=2) == 5
        actual = {
            row[0]: row[1:]
            for row in connection.execute(
                "SELECT * FROM geolocation ORDER BY geolocation_zip_code_prefix"
            )
        }

    assert actual["zip-1"][:2] == pytest.approx((40 / 3, 80 / 3))
    assert actual["zip-1"][2:] == ("Beta", "SP")
    assert actual["zip-2"][:2] == pytest.approx((1, 2))
    assert actual["zip-2"][2:] == ("Alpha", "MG")


def test_sales_view_has_exact_columns_and_one_row_per_item(
    report: dict[str, object],
) -> None:
    assert report["sales_columns"] == EXPECTED_VIEW_COLUMNS
    assert report["sales_rows"] == EXPECTED_COUNTS["order_items"]


def test_database_opens_read_only_and_rejects_writes() -> None:
    with sqlite3.connect(f"{DATABASE_PATH.as_uri()}?mode=ro", uri=True) as connection:
        assert connection.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 112_650
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            connection.execute("CREATE TABLE must_not_be_created (value INTEGER)")


def test_latest_order_date_matches_the_source(report: dict[str, object]) -> None:
    assert report["latest_order_date"] == "2018-10-17 17:30:18"


def test_delivered_as_of_date_and_2018_monthly_counts(
    report: dict[str, object],
) -> None:
    assert report["as_of_date"] == "2018-08-29"
    assert report["delivered_orders_2018_by_month"] == {
        "2018-01": 7069,
        "2018-02": 6555,
        "2018-03": 7003,
        "2018-04": 6798,
        "2018-05": 6749,
        "2018-06": 6099,
        "2018-07": 6159,
        "2018-08": 6351,
        "2018-09": 0,
        "2018-10": 0,
        "2018-11": 0,
        "2018-12": 0,
    }


def test_defaults_point_to_the_existing_project_data() -> None:
    assert DEFAULT_DATABASE == DATABASE_PATH
    assert DEFAULT_RAW_DIR == RAW_DIR


def test_failed_build_does_not_replace_existing_target(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    for table, filename in CSV_FILES.items():
        with (raw_dir / filename).open("w", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(EXPECTED_HEADERS[table])
            if table == "customers":
                writer.writerow(("duplicate-id", "unique-1", "12345", "city", "ST"))
                writer.writerow(("duplicate-id", "unique-2", "12345", "city", "ST"))

    target = tmp_path / "existing.db"
    target.write_bytes(b"keep this existing file")
    with pytest.raises(sqlite3.IntegrityError):
        build_database(raw_dir, target, chunk_size=2)

    assert target.read_bytes() == b"keep this existing file"
    assert list(tmp_path.glob(".existing.db.*.tmp")) == []

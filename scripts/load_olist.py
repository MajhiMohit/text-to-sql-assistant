"""Load the supplied Olist CSV files into a local SQLite database."""

from __future__ import annotations

import argparse
import math
import os
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW_DIR = PROJECT_ROOT / "data" / "raw"
DEFAULT_DATABASE = PROJECT_ROOT / "data" / "olist.db"

CSV_FILES = {
    "customers": "olist_customers_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}

LOAD_ORDER = (
    "customers",
    "geolocation",
    "products",
    "sellers",
    "category_translation",
    "orders",
    "order_items",
    "order_payments",
    "order_reviews",
)

EXPECTED_HEADERS = {
    "customers": (
        "customer_id",
        "customer_unique_id",
        "customer_zip_code_prefix",
        "customer_city",
        "customer_state",
    ),
    "geolocation": (
        "geolocation_zip_code_prefix",
        "geolocation_lat",
        "geolocation_lng",
        "geolocation_city",
        "geolocation_state",
    ),
    "orders": (
        "order_id",
        "customer_id",
        "order_status",
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ),
    "order_items": (
        "order_id",
        "order_item_id",
        "product_id",
        "seller_id",
        "shipping_limit_date",
        "price",
        "freight_value",
    ),
    "order_payments": (
        "order_id",
        "payment_sequential",
        "payment_type",
        "payment_installments",
        "payment_value",
    ),
    "order_reviews": (
        "review_id",
        "order_id",
        "review_score",
        "review_comment_title",
        "review_comment_message",
        "review_creation_date",
        "review_answer_timestamp",
    ),
    "products": (
        "product_id",
        "product_category_name",
        "product_name_lenght",
        "product_description_lenght",
        "product_photos_qty",
        "product_weight_g",
        "product_length_cm",
        "product_height_cm",
        "product_width_cm",
    ),
    "sellers": (
        "seller_id",
        "seller_zip_code_prefix",
        "seller_city",
        "seller_state",
    ),
    "category_translation": (
        "product_category_name",
        "product_category_name_english",
    ),
}

INTEGER_COLUMNS = {
    "order_item_id",
    "payment_sequential",
    "payment_installments",
    "review_score",
    "product_name_lenght",
    "product_description_lenght",
    "product_photos_qty",
    "product_weight_g",
    "product_length_cm",
    "product_height_cm",
    "product_width_cm",
}
REAL_COLUMNS = {
    "geolocation_lat",
    "geolocation_lng",
    "price",
    "freight_value",
    "payment_value",
}
TIMESTAMP_COLUMNS = {
    "order_purchase_timestamp",
    "order_approved_at",
    "order_delivered_carrier_date",
    "order_delivered_customer_date",
    "order_estimated_delivery_date",
    "shipping_limit_date",
    "review_creation_date",
    "review_answer_timestamp",
}

TABLE_SQL = (
    """
    CREATE TABLE customers (
        customer_id TEXT PRIMARY KEY NOT NULL,
        customer_unique_id TEXT NOT NULL,
        customer_zip_code_prefix TEXT NOT NULL,
        customer_city TEXT NOT NULL,
        customer_state TEXT NOT NULL
    ) WITHOUT ROWID
    """,
    """
    CREATE TABLE geolocation (
        geolocation_zip_code_prefix TEXT PRIMARY KEY NOT NULL,
        geolocation_lat REAL NOT NULL,
        geolocation_lng REAL NOT NULL,
        geolocation_city TEXT NOT NULL,
        geolocation_state TEXT NOT NULL
    ) WITHOUT ROWID
    """,
    """
    CREATE TABLE orders (
        order_id TEXT PRIMARY KEY NOT NULL,
        customer_id TEXT NOT NULL REFERENCES customers(customer_id),
        order_status TEXT NOT NULL,
        order_purchase_timestamp TEXT NOT NULL,
        order_approved_at TEXT,
        order_delivered_carrier_date TEXT,
        order_delivered_customer_date TEXT,
        order_estimated_delivery_date TEXT NOT NULL
    ) WITHOUT ROWID
    """,
    """
    CREATE TABLE order_items (
        order_id TEXT NOT NULL REFERENCES orders(order_id),
        order_item_id INTEGER NOT NULL CHECK (order_item_id > 0),
        product_id TEXT NOT NULL REFERENCES products(product_id),
        seller_id TEXT NOT NULL REFERENCES sellers(seller_id),
        shipping_limit_date TEXT NOT NULL,
        price REAL NOT NULL CHECK (price >= 0),
        freight_value REAL NOT NULL CHECK (freight_value >= 0),
        PRIMARY KEY (order_id, order_item_id)
    ) WITHOUT ROWID
    """,
    """
    CREATE TABLE order_payments (
        order_id TEXT NOT NULL REFERENCES orders(order_id),
        payment_sequential INTEGER NOT NULL CHECK (payment_sequential > 0),
        payment_type TEXT NOT NULL,
        payment_installments INTEGER NOT NULL CHECK (payment_installments >= 0),
        payment_value REAL NOT NULL CHECK (payment_value >= 0),
        PRIMARY KEY (order_id, payment_sequential)
    ) WITHOUT ROWID
    """,
    """
    CREATE TABLE order_reviews (
        review_id TEXT NOT NULL,
        order_id TEXT NOT NULL REFERENCES orders(order_id),
        review_score INTEGER NOT NULL CHECK (review_score BETWEEN 1 AND 5),
        review_comment_title TEXT,
        review_comment_message TEXT,
        review_creation_date TEXT NOT NULL,
        review_answer_timestamp TEXT NOT NULL,
        PRIMARY KEY (review_id, order_id)
    ) WITHOUT ROWID
    """,
    """
    CREATE TABLE products (
        product_id TEXT PRIMARY KEY NOT NULL,
        product_category_name TEXT,
        product_name_lenght INTEGER,
        product_description_lenght INTEGER,
        product_photos_qty INTEGER,
        product_weight_g INTEGER,
        product_length_cm INTEGER,
        product_height_cm INTEGER,
        product_width_cm INTEGER
    ) WITHOUT ROWID
    """,
    """
    CREATE TABLE sellers (
        seller_id TEXT PRIMARY KEY NOT NULL,
        seller_zip_code_prefix TEXT NOT NULL,
        seller_city TEXT NOT NULL,
        seller_state TEXT NOT NULL
    ) WITHOUT ROWID
    """,
    """
    CREATE TABLE category_translation (
        product_category_name TEXT PRIMARY KEY NOT NULL,
        product_category_name_english TEXT NOT NULL
    ) WITHOUT ROWID
    """,
)

INDEX_SQL = (
    "CREATE INDEX idx_customers_zip ON customers(customer_zip_code_prefix)",
    "CREATE INDEX idx_orders_customer ON orders(customer_id)",
    "CREATE INDEX idx_order_items_product ON order_items(product_id)",
    "CREATE INDEX idx_order_items_seller ON order_items(seller_id)",
    "CREATE INDEX idx_order_reviews_order ON order_reviews(order_id)",
    "CREATE INDEX idx_products_category ON products(product_category_name)",
    "CREATE INDEX idx_sellers_zip ON sellers(seller_zip_code_prefix)",
)

SALES_VIEW_SQL = """
    CREATE VIEW sales AS
    SELECT
        items.order_id AS order_id,
        orders.order_purchase_timestamp AS order_date,
        COALESCE(
            translation.product_category_name_english,
            products.product_category_name
        ) AS category_english,
        customers.customer_state AS customer_state,
        sellers.seller_state AS seller_state,
        items.price AS price,
        items.freight_value AS freight_value,
        orders.order_status AS order_status
    FROM order_items AS items
    JOIN orders ON orders.order_id = items.order_id
    JOIN customers ON customers.customer_id = orders.customer_id
    JOIN products ON products.product_id = items.product_id
    JOIN sellers ON sellers.seller_id = items.seller_id
    LEFT JOIN category_translation AS translation
        ON translation.product_category_name = products.product_category_name
"""


def _validate_raw_files(raw_dir: Path) -> None:
    missing: list[str] = []
    zipped: list[str] = []
    for filename in CSV_FILES.values():
        csv_path = raw_dir / filename
        if not csv_path.is_file():
            missing.append(filename)
            if (raw_dir / f"{filename}.zip").is_file() or (
                raw_dir / f"{Path(filename).stem}.zip"
            ).is_file():
                zipped.append(filename)
    if missing:
        details = f"Missing required CSV file(s) in {raw_dir}: {', '.join(missing)}."
        if zipped:
            details += f" Still zipped: {', '.join(zipped)}."
        raise FileNotFoundError(details + " Extract the supplied files and retry.")


def _convert_value(table: str, column: str, value: Any, row_number: int) -> Any:
    if value is None or pd.isna(value):
        return None
    text = str(value)
    if text == "":
        return None
    try:
        if column in INTEGER_COLUMNS:
            return int(text)
        if column in REAL_COLUMNS:
            number = float(text)
            if not math.isfinite(number):
                raise ValueError("number is not finite")
            return number
        if column in TIMESTAMP_COLUMNS:
            datetime.fromisoformat(text.replace("Z", "+00:00"))
        return text
    except (ValueError, OverflowError) as error:
        raise ValueError(
            f"Invalid {column} value in {table} source row {row_number}: {text!r}"
        ) from error


def _insert_csv(
    connection: sqlite3.Connection, table: str, raw_dir: Path, chunk_size: int
) -> int:
    filename = CSV_FILES[table]
    csv_path = raw_dir / filename
    expected = EXPECTED_HEADERS[table]
    insert_columns = ", ".join(f'"{column}"' for column in expected)
    placeholders = ", ".join("?" for _ in expected)
    sql = f'INSERT INTO "{table}" ({insert_columns}) VALUES ({placeholders})'
    inserted = 0

    for chunk in pd.read_csv(
        csv_path,
        dtype=str,
        keep_default_na=False,
        encoding="utf-8-sig",
        chunksize=chunk_size,
    ):
        actual = tuple(chunk.columns)
        if actual != expected:
            raise ValueError(
                f"Unexpected CSV headers in {filename}: expected {expected}, got {actual}"
            )
        values = (
            tuple(
                _convert_value(table, column, value, inserted + offset + 1)
                for column, value in zip(expected, row)
            )
            for offset, row in enumerate(chunk.itertuples(index=False, name=None))
        )
        connection.executemany(sql, values)
        inserted += len(chunk)
    return inserted


def _insert_geolocation(
    connection: sqlite3.Connection, raw_dir: Path, chunk_size: int
) -> int:
    filename = CSV_FILES["geolocation"]
    expected = EXPECTED_HEADERS["geolocation"]
    connection.execute(
        """
        CREATE TEMP TABLE geolocation_source (
            geolocation_zip_code_prefix TEXT NOT NULL,
            geolocation_lat REAL NOT NULL,
            geolocation_lng REAL NOT NULL,
            geolocation_city TEXT NOT NULL,
            geolocation_state TEXT NOT NULL
        )
        """
    )
    sql = "INSERT INTO geolocation_source VALUES (?, ?, ?, ?, ?)"
    source_rows = 0

    for chunk in pd.read_csv(
        raw_dir / filename,
        dtype=str,
        keep_default_na=False,
        encoding="utf-8-sig",
        chunksize=chunk_size,
    ):
        actual = tuple(chunk.columns)
        if actual != expected:
            raise ValueError(
                f"Unexpected CSV headers in {filename}: expected {expected}, got {actual}"
            )
        values = (
            tuple(
                _convert_value("geolocation", column, value, source_rows + offset + 1)
                for column, value in zip(expected, row)
            )
            for offset, row in enumerate(chunk.itertuples(index=False, name=None))
        )
        connection.executemany(sql, values)
        source_rows += len(chunk)

    connection.execute(
        """
        WITH coordinate_averages AS (
            SELECT
                geolocation_zip_code_prefix,
                AVG(geolocation_lat) AS latitude,
                AVG(geolocation_lng) AS longitude
            FROM geolocation_source
            GROUP BY geolocation_zip_code_prefix
        ),
        place_frequencies AS (
            SELECT
                geolocation_zip_code_prefix,
                geolocation_city,
                geolocation_state,
                ROW_NUMBER() OVER (
                    PARTITION BY geolocation_zip_code_prefix
                    ORDER BY
                        COUNT(*) DESC,
                        geolocation_city COLLATE BINARY,
                        geolocation_state COLLATE BINARY
                ) AS frequency_rank
            FROM geolocation_source
            GROUP BY
                geolocation_zip_code_prefix,
                geolocation_city,
                geolocation_state
        )
        INSERT INTO geolocation (
            geolocation_zip_code_prefix,
            geolocation_lat,
            geolocation_lng,
            geolocation_city,
            geolocation_state
        )
        SELECT
            averages.geolocation_zip_code_prefix,
            averages.latitude,
            averages.longitude,
            places.geolocation_city,
            places.geolocation_state
        FROM coordinate_averages AS averages
        JOIN place_frequencies AS places
            ON places.geolocation_zip_code_prefix =
                averages.geolocation_zip_code_prefix
        WHERE places.frequency_rank = 1
        """
    )
    expected_prefixes = connection.execute(
        "SELECT COUNT(DISTINCT geolocation_zip_code_prefix) FROM geolocation_source"
    ).fetchone()[0]
    stored_prefixes = connection.execute(
        "SELECT COUNT(*) FROM geolocation"
    ).fetchone()[0]
    if stored_prefixes != expected_prefixes:
        raise RuntimeError(
            "Geolocation aggregation count mismatch: "
            f"expected {expected_prefixes} prefixes, stored {stored_prefixes}"
        )
    connection.execute("DROP TABLE geolocation_source")
    return source_rows


def build_database(
    raw_dir: Path = DEFAULT_RAW_DIR,
    database_path: Path = DEFAULT_DATABASE,
    chunk_size: int = 50_000,
) -> dict[str, int]:
    """Build a validated temporary database, then replace the target atomically."""
    raw_dir = Path(raw_dir).resolve()
    database_path = Path(database_path).resolve()
    if chunk_size < 1:
        raise ValueError("chunk_size must be greater than zero")
    _validate_raw_files(raw_dir)
    database_path.parent.mkdir(parents=True, exist_ok=True)

    handle, temporary_name = tempfile.mkstemp(
        prefix=f".{database_path.name}.", suffix=".tmp", dir=database_path.parent
    )
    os.close(handle)
    temporary_path = Path(temporary_name)
    connection: sqlite3.Connection | None = None
    counts: dict[str, int] = {}
    try:
        connection = sqlite3.connect(temporary_path)
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = DELETE")
        for statement in TABLE_SQL:
            connection.execute(statement)

        for table in LOAD_ORDER:
            if table == "geolocation":
                _insert_geolocation(connection, raw_dir, chunk_size)
            else:
                counts[table] = _insert_csv(connection, table, raw_dir, chunk_size)
            if table == "geolocation":
                counts[table] = connection.execute(
                    "SELECT COUNT(*) FROM geolocation"
                ).fetchone()[0]
            stored = connection.execute(
                f'SELECT COUNT(*) FROM "{table}"'
            ).fetchone()[0]
            if stored != counts[table]:
                raise RuntimeError(
                    f"Row count mismatch for {table}: read {counts[table]}, stored {stored}"
                )

        for statement in INDEX_SQL:
            connection.execute(statement)
        connection.execute(SALES_VIEW_SQL)
        connection.execute("PRAGMA user_version = 1")
        connection.commit()

        foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
        if foreign_key_errors:
            raise RuntimeError(f"Foreign key check failed: {foreign_key_errors[:5]}")
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"SQLite integrity check failed: {integrity}")
        view_columns = tuple(
            row[1] for row in connection.execute("PRAGMA table_info(sales)")
        )
        expected_view_columns = (
            "order_id",
            "order_date",
            "category_english",
            "customer_state",
            "seller_state",
            "price",
            "freight_value",
            "order_status",
        )
        if view_columns != expected_view_columns:
            raise RuntimeError(
                f"sales view has unexpected columns: {view_columns}"
            )
        view_count = connection.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
        if view_count != counts["order_items"]:
            raise RuntimeError(
                f"sales has {view_count} rows for {counts['order_items']} order items"
            )
        connection.close()
        connection = None

        os.replace(temporary_path, database_path)
        return counts
    finally:
        if connection is not None:
            connection.close()
        if temporary_path.exists():
            temporary_path.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--chunk-size", type=int, default=50_000)
    args = parser.parse_args()

    counts = build_database(args.raw_dir, args.database, args.chunk_size)
    size = args.database.stat().st_size
    print(f"Database built successfully: {args.database.resolve()}")
    print(f"Database size: {size:,} bytes ({size / (1024 * 1024):.2f} MiB)")
    for table, count in counts.items():
        print(f"  {table}: {count:,} rows")


if __name__ == "__main__":
    main()

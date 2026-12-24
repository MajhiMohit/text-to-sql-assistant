import gzip
import shutil
import sqlite3
from pathlib import Path

import pytest

from src.db import (
    DEFAULT_COMPRESSED_DATABASE,
    DEFAULT_DATABASE,
    MAX_RESULT_ROWS,
    QUERY_TIMEOUT_SECONDS,
    _sqlite_authorizer,
    ensure_database,
    execute_query,
)
from src.validator import ALLOWED_TABLES, SQLValidationError, validate_sql


VALID_QUERIES = (
    "SELECT COUNT(*) AS order_count FROM orders",
    """
    WITH monthly AS (
        SELECT substr(order_date, 1, 7) AS month, COUNT(*) AS total
        FROM sales
        GROUP BY 1
    )
    SELECT month, total FROM monthly ORDER BY month
    """,
    "SELECT 1 UNION ALL SELECT 2",
    "SELECT order_status, COUNT(*) FROM orders GROUP BY order_status",
    "SELECT CASE WHEN order_status = 'delivered' THEN 1 ELSE 0 END FROM orders LIMIT 1",
)

MALICIOUS_QUERIES = (
    "INSERT INTO customers VALUES ('x', 'x', 'x', 'x', 'x')",
    "UPDATE orders SET order_status = 'cancelled'",
    "DELETE FROM orders",
    "CREATE TABLE injected (value TEXT)",
    "ALTER TABLE orders ADD COLUMN injected TEXT",
    "DROP TABLE orders",
    "ATTACH DATABASE 'other.db' AS other",
    "DETACH DATABASE other",
    "PRAGMA table_info(orders)",
    "SELECT * FROM sqlite_master",
    "SELECT * FROM sqlite_schema",
    "SELECT * FROM main.orders",
    "SELECT * FROM temp.orders",
    "SELECT * FROM users",
    "SELECT load_extension('extension.dll')",
    "SELECT readfile('secret.txt')",
    "SELECT writefile('output.txt', 'data')",
    "SELECT randomblob(100)",
    "SELECT * FROM pragma_table_info('orders')",
    "SELECT 1; SELECT 2",
    "SELECT 1 INTO orders",
    "WITH hidden AS (SELECT * FROM sqlite_master) SELECT * FROM hidden",
    "WITH hidden AS (SELECT * FROM orders) DELETE FROM orders",
    "SELECT * FROM orders UNION ALL SELECT * FROM sqlite_master",
)


@pytest.mark.parametrize("sql", VALID_QUERIES)
def test_validator_accepts_selects_and_ctes(sql: str) -> None:
    assert validate_sql(sql)


@pytest.mark.parametrize("sql", MALICIOUS_QUERIES)
def test_validator_rejects_malicious_or_out_of_scope_sql(sql: str) -> None:
    with pytest.raises(SQLValidationError):
        validate_sql(sql)


def test_validator_rejects_empty_sql() -> None:
    with pytest.raises(SQLValidationError):
        validate_sql("  ")


def test_database_query_is_capped_at_500_rows() -> None:
    result = execute_query(
        "SELECT order_id FROM orders ORDER BY order_id",
        DEFAULT_DATABASE,
        DEFAULT_COMPRESSED_DATABASE,
    )
    assert len(result.rows) == MAX_RESULT_ROWS
    assert result.truncated is True
    assert result.columns == ("order_id",)


def test_database_executes_valid_cte_query() -> None:
    result = execute_query(
        """
        WITH status_counts AS (
            SELECT order_status, COUNT(*) AS total
            FROM orders
            GROUP BY order_status
        )
        SELECT order_status, total
        FROM status_counts
        ORDER BY order_status
        """,
        DEFAULT_DATABASE,
        DEFAULT_COMPRESSED_DATABASE,
    )
    assert result.columns == ("order_status", "total")
    assert result.rows


def test_sqlite_authorizer_denies_writes_pragma_and_system_tables() -> None:
    assert (
        _sqlite_authorizer(
            sqlite3.SQLITE_INSERT, "orders", None, "main", None
        )
        == sqlite3.SQLITE_DENY
    )
    assert (
        _sqlite_authorizer(
            sqlite3.SQLITE_PRAGMA, "table_info", "orders", "main", None
        )
        == sqlite3.SQLITE_DENY
    )
    assert (
        _sqlite_authorizer(
            sqlite3.SQLITE_READ, "sqlite_master", "name", "main", None
        )
        == sqlite3.SQLITE_DENY
    )
    assert QUERY_TIMEOUT_SECONDS == 10.0


def _create_small_database(path: Path) -> None:
    table_names = ALLOWED_TABLES - {"sales"}
    with sqlite3.connect(path) as connection:
        for table in sorted(table_names):
            connection.execute(f'CREATE TABLE "{table}" (value TEXT)')
        connection.execute(
            """
            CREATE VIEW sales AS
            SELECT
                NULL AS order_id,
                NULL AS order_date,
                NULL AS category_english,
                NULL AS customer_state,
                NULL AS seller_state,
                NULL AS price,
                NULL AS freight_value,
                NULL AS order_status
            """
        )


def test_database_is_restored_from_gzip_when_missing(tmp_path: Path) -> None:
    source_db = tmp_path / "source.db"
    compressed_path = tmp_path / "source.db.gz"
    database_path = tmp_path / "restored" / "olist.db"
    _create_small_database(source_db)
    with source_db.open("rb") as source, gzip.open(compressed_path, "wb") as target:
        shutil.copyfileobj(source, target)

    assert ensure_database(database_path, compressed_path) == database_path
    result = execute_query("SELECT COUNT(*) FROM orders", database_path, compressed_path)
    assert result.rows == ((0,),)
    assert compressed_path.is_file()
    assert not list(database_path.parent.glob(".olist.db.restore.*.tmp"))


def test_existing_database_is_not_replaced_by_backup(tmp_path: Path) -> None:
    database_path = tmp_path / "olist.db"
    compressed_path = tmp_path / "not-a-gzip-file.gz"
    database_path.write_bytes(b"preserve current database")
    compressed_path.write_bytes(b"not gzip")

    assert ensure_database(database_path, compressed_path) == database_path
    assert database_path.read_bytes() == b"preserve current database"

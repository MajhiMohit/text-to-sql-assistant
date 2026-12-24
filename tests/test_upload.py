from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest


def _csv_bytes(headers: list[str], rows: list[list[str]], delimiter: str = ",") -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter=delimiter, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


def test_inspect_csv_detects_semicolon_and_preserves_leading_zero_ids() -> None:
    from src.csv_upload import inspect_csv

    inspection = inspect_csv(
        _csv_bytes(
            ["postal_code", "amount", "description"],
            [["00123", "12.5", "first"], ["00456", "20", "second"]],
            delimiter=";",
        ),
        filename="sample.csv",
    )

    assert inspection.delimiter == ";"
    assert inspection.row_count == 2
    columns = {column.original_name: column for column in inspection.columns}
    assert columns["postal_code"].sqlite_type == "TEXT"
    assert columns["amount"].sqlite_type == "REAL"
    assert columns["description"].sqlite_type == "TEXT"
    assert inspection.preview_rows[0] == ("00123", "12.5", "first")


@pytest.mark.parametrize("delimiter", ["\t", "|"])
def test_inspect_csv_detects_tab_and_pipe_delimiters(delimiter: str) -> None:
    from src.csv_upload import inspect_csv

    inspection = inspect_csv(
        _csv_bytes(["name", "count"], [["alpha", "2"]], delimiter=delimiter),
        filename="separated.csv",
    )

    assert inspection.delimiter == delimiter
    assert inspection.row_count == 1


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "empty"),
        (b"\xff\xfe\x00", "UTF-8"),
        (b"name,value\none,1\ntwo\n", "same number of columns"),
        (b",value\nx,1\n", "header"),
        (b"name,NAME\nx,y\n", "duplicate"),
        (b"name,value\n\"unterminated,1\n", "malformed"),
        (b"name,value\n", "no data rows"),
    ],
)
def test_inspect_csv_rejects_malformed_files(content: bytes, message: str) -> None:
    from src.csv_upload import CSVUploadError, inspect_csv

    with pytest.raises(CSVUploadError, match=message):
        inspect_csv(content, filename="bad.csv")


def test_inspect_csv_rejects_ambiguous_delimiter() -> None:
    from src.csv_upload import CSVUploadError, inspect_csv

    with pytest.raises(CSVUploadError, match="delimiter"):
        inspect_csv(b"a,b;c\n1,2;3\n", filename="ambiguous.csv")


def test_inspect_csv_enforces_file_size_before_decoding() -> None:
    from src.csv_upload import CSVUploadError, MAX_UPLOAD_BYTES, inspect_csv

    with pytest.raises(CSVUploadError, match="10 MB"):
        inspect_csv(b"x" * (MAX_UPLOAD_BYTES + 1), filename="large.csv")


def test_inspect_csv_accepts_fields_within_the_file_size_limit() -> None:
    from src.csv_upload import inspect_csv

    content = b"notes\n" + (b"x" * 150_000) + b"\n"
    inspection = inspect_csv(content, filename="long-field.csv")

    assert inspection.row_count == 1
    assert len(inspection.preview_rows[0][0]) == 150_000


def test_inspect_csv_enforces_row_and_column_limits() -> None:
    from src.csv_upload import CSVUploadError, MAX_COLUMNS, MAX_ROWS, inspect_csv

    too_many_rows = _csv_bytes(["id"], [[str(index)] for index in range(MAX_ROWS + 1)])
    with pytest.raises(CSVUploadError, match="100,000"):
        inspect_csv(too_many_rows, filename="too-many-rows.csv")

    too_many_columns = _csv_bytes([f"column_{i}" for i in range(MAX_COLUMNS + 1)], [])
    with pytest.raises(CSVUploadError, match="50 columns"):
        inspect_csv(too_many_columns, filename="too-many-columns.csv")


def test_inspect_csv_accepts_utf8_bom_and_normalizes_headers() -> None:
    from src.csv_upload import inspect_csv

    inspection = inspect_csv(
        b"\xef\xbb\xbfPostal Code,Net Amount\n00123,14.25\n",
        filename="bom.csv",
    )

    assert [column.name for column in inspection.columns] == [
        "postal_code",
        "net_amount",
    ]
    assert inspection.columns[0].sqlite_type == "TEXT"


def test_inspect_csv_preserves_leading_zero_numbers_and_empty_columns() -> None:
    from src.csv_upload import inspect_csv

    inspection = inspect_csv(
        b"account_code,unknown_value\n00123,\n00456,\n",
        filename="types.csv",
    )

    assert [column.sqlite_type for column in inspection.columns] == ["TEXT", "TEXT"]


def test_inspect_csv_rejects_colliding_normalized_headers() -> None:
    from src.csv_upload import CSVUploadError, inspect_csv

    with pytest.raises(CSVUploadError, match="unique"):
        inspect_csv(b"Order ID,order-id\n1,2\n", filename="colliding.csv")


def test_inspect_csv_does_not_include_rows_in_schema_metadata() -> None:
    from src.csv_upload import inspect_csv

    inspection = inspect_csv(
        b"customer_id,email\n00123,private@example.invalid\n",
        filename="private.csv",
    )

    assert inspection.row_count == 1
    assert "private@example.invalid" not in repr(inspection.columns)
    assert all(
        column.original_name not in {"00123", "private@example.invalid"}
        for column in inspection.columns
    )


def test_upload_sessions_have_separate_databases(tmp_path: Path) -> None:
    from src.upload_db import UploadSessionManager

    manager = UploadSessionManager(tmp_path)
    first_session = manager.create_session()
    second_session = manager.create_session()
    manager.upload_csv(first_session, b"record\nfirst-user\n", filename="first.csv")
    manager.upload_csv(second_session, b"record\nsecond-user\n", filename="second.csv")

    first_result = manager.execute_query(
        first_session, "SELECT record FROM uploaded_data"
    )
    second_result = manager.execute_query(
        second_session, "SELECT record FROM uploaded_data"
    )

    assert first_result.rows == (("first-user",),)
    assert second_result.rows == (("second-user",),)


def test_upload_capacity_counts_active_databases(tmp_path: Path) -> None:
    from src.upload_db import UploadCapacityError, UploadSessionManager

    manager = UploadSessionManager(tmp_path, max_active_uploads=1)
    first_session = manager.create_session()
    second_session = manager.create_session()
    manager.upload_csv(first_session, b"id\n1\n", filename="first.csv")

    with pytest.raises(UploadCapacityError, match="try again"):
        manager.upload_csv(second_session, b"id\n2\n", filename="second.csv")


def test_replacing_upload_keeps_previous_database_on_invalid_csv(
    tmp_path: Path,
) -> None:
    from src.csv_upload import CSVUploadError
    from src.upload_db import UploadSessionManager

    manager = UploadSessionManager(tmp_path)
    session = manager.create_session()
    manager.upload_csv(session, b"record\nprevious-data\n", filename="old.csv")

    with pytest.raises(CSVUploadError):
        manager.upload_csv(
            session, b"record\nnew-data,extra\n", filename="invalid.csv"
        )

    result = manager.execute_query(session, "SELECT record FROM uploaded_data")
    assert result.rows == (("previous-data",),)


def test_expired_upload_is_denied_and_removed(tmp_path: Path) -> None:
    from src.upload_db import UploadSessionError, UploadSessionManager

    current_time = [100.0]
    manager = UploadSessionManager(
        tmp_path,
        idle_ttl_seconds=60,
        absolute_ttl_seconds=300,
        clock=lambda: current_time[0],
    )
    session = manager.create_session()
    manager.upload_csv(session, b"id\n1\n", filename="data.csv")

    current_time[0] += 61
    removed = manager.cleanup_expired()

    assert removed == 1
    with pytest.raises(UploadSessionError, match="expired"):
        manager.execute_query(session, "SELECT id FROM uploaded_data")


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM customers",
        "SELECT * FROM orders",
        "SELECT * FROM sqlite_master",
        "SELECT * FROM sqlite_schema",
        "SELECT * FROM main.uploaded_data",
        "SELECT * FROM temp.uploaded_data",
        "SELECT load_extension('extension.dll')",
        "SELECT readfile('secret.txt')",
        "SELECT writefile('output.txt', 'data')",
        "SELECT * FROM pragma_table_info('uploaded_data')",
        "UPDATE uploaded_data SET id = 'changed'",
        "DELETE FROM uploaded_data",
        "DROP TABLE uploaded_data",
        "ATTACH DATABASE 'other.db' AS other",
        "PRAGMA table_info(uploaded_data)",
        "SELECT 1; SELECT 2",
    ],
)
def test_upload_executor_rejects_malicious_sql(
    tmp_path: Path, sql: str
) -> None:
    from src.upload_db import UploadSessionManager
    from src.validator import SQLValidationError

    manager = UploadSessionManager(tmp_path)
    session = manager.create_session()
    manager.upload_csv(session, b"id\n1\n", filename="data.csv")

    with pytest.raises(SQLValidationError):
        manager.execute_query(session, sql)


def test_upload_query_returns_at_most_500_rows(tmp_path: Path) -> None:
    from src.upload_db import UploadSessionManager

    content = _csv_bytes(["id"], [[str(index)] for index in range(501)])
    manager = UploadSessionManager(tmp_path)
    session = manager.create_session()
    manager.upload_csv(session, content, filename="rows.csv")

    result = manager.execute_query(session, "SELECT id FROM uploaded_data ORDER BY id")

    assert len(result.rows) == 500
    assert result.truncated is True


def test_upload_query_is_interrupted_after_its_deadline(tmp_path: Path) -> None:
    from src.upload_db import UploadSessionManager

    calls = [0]

    def clock() -> float:
        calls[0] += 1
        return 20.0 if calls[0] >= 9 else 0.0

    manager = UploadSessionManager(tmp_path, clock=clock)
    session = manager.create_session()
    manager.upload_csv(session, b"id\n1\n", filename="data.csv")

    with pytest.raises(TimeoutError, match="10 seconds"):
        manager.execute_query(
            session,
            "WITH RECURSIVE seq(x) AS "
            "(SELECT 1 UNION ALL SELECT x + 1 FROM seq) "
            "SELECT sum(x) FROM seq",
        )


def test_result_csv_escapes_formula_cells_without_reformatting_numbers() -> None:
    from src.csv_export import build_safe_csv

    content = build_safe_csv(
        ("label", "=header"),
        (
            ("=1+1", 12),
            ("\t@SUM(A1:A2)", -3.5),
            ("ordinary text", 0),
        ),
    ).decode("utf-8")

    assert "'=header" in content
    assert "'=1+1" in content
    assert "'\t@SUM(A1:A2)" in content
    assert "12" in content
    assert "-3.5" in content


def test_startup_cleanup_removes_only_stale_upload_files(tmp_path: Path) -> None:
    import os
    import time

    from src.upload_db import UploadSessionManager

    stale_upload = tmp_path / "upload-orphan.sqlite3"
    unrelated = tmp_path / "keep.db"
    stale_upload.write_bytes(b"stale upload")
    unrelated.write_bytes(b"unrelated file")
    old_time = time.time() - 10
    os.utime(stale_upload, (old_time, old_time))
    os.utime(unrelated, (old_time, old_time))

    UploadSessionManager(tmp_path, absolute_ttl_seconds=1)

    assert not stale_upload.exists()
    assert unrelated.exists()

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from src.csv_upload import inspect_csv
from src.db import QueryResult
from src.prompt import QueryResponse
from src.upload_db import UploadSessionManager
from src.upload_service import run_upload_analysis


class FakeLLM:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> QueryResponse:
        self.prompts.append(prompt)
        return QueryResponse(
            sql="SELECT COUNT(*) AS rows FROM uploaded_data",
            explanation="Counts the uploaded records.",
            chart_type="none",
            x=None,
            y="rows",
            needs_clarification=False,
            clarification=None,
        )


def test_upload_questions_consume_quota_without_logging_question_or_sql(
    tmp_path: Path,
) -> None:
    log_path = tmp_path / "log.db"
    manager = UploadSessionManager(tmp_path / "uploads")
    capability = manager.create_session()
    inspection = inspect_csv(
        b"customer_email\nprivate@example.invalid\n",
        filename="private.csv",
    )
    manager.upload_csv(
        capability,
        b"customer_email\nprivate@example.invalid\n",
        filename="private.csv",
    )
    llm = FakeLLM()
    reserved_counts: list[int] = []

    run = run_upload_analysis(
        "Count my rows",
        schema=inspection.columns,
        capability=capability,
        manager=manager,
        session_questions_used=0,
        llm=llm,
        log_path=log_path,
        on_quota_reserved=reserved_counts.append,
    )

    assert run.session_questions_used == 1
    assert reserved_counts == [1]
    assert run.result.query_result == QueryResult(("rows",), ((1,),), False)
    assert "private@example.invalid" not in "\n".join(llm.prompts)
    with sqlite3.connect(log_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM query_log").fetchone()[0] == 0
        assert connection.execute(
            "SELECT question_count FROM app_question_usage"
        ).fetchone()[0] == 1


def test_failed_upload_question_still_consumes_reserved_quota(
    tmp_path: Path,
) -> None:
    class FailingLLM:
        def generate(self, prompt: str) -> QueryResponse:
            raise RuntimeError("provider unavailable")

    log_path = tmp_path / "log.db"
    manager = UploadSessionManager(tmp_path / "uploads")
    capability = manager.create_session()
    inspection = inspect_csv(b"value\n1\n", filename="data.csv")
    manager.upload_csv(capability, b"value\n1\n", filename="data.csv")
    reserved_counts: list[int] = []

    with pytest.raises(RuntimeError, match="provider unavailable"):
        run_upload_analysis(
            "Count rows",
            schema=inspection.columns,
            capability=capability,
            manager=manager,
            session_questions_used=0,
            llm=FailingLLM(),
            log_path=log_path,
            on_quota_reserved=reserved_counts.append,
        )

    assert reserved_counts == [1]
    with sqlite3.connect(log_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM query_log").fetchone()[0] == 0
        assert connection.execute(
            "SELECT question_count FROM app_question_usage"
        ).fetchone()[0] == 1

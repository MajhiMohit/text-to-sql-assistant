from __future__ import annotations

import sqlite3

import pytest

from src.csv_upload import inspect_csv
from src.db import QueryResult
from src.prompt import QueryResponse
from src.upload_pipeline import UploadPipelineError, run_upload_question


class FakeLLM:
    def __init__(self, responses: list[QueryResponse]) -> None:
        self.responses = responses
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> QueryResponse:
        self.prompts.append(prompt)
        return self.responses.pop(0)


def _response(sql: str, *, clarify: bool = False) -> QueryResponse:
    return QueryResponse(
        sql=sql,
        explanation="A brief explanation.",
        chart_type="none",
        x=None,
        y=None,
        needs_clarification=clarify,
        clarification="Please clarify." if clarify else None,
    )


def _schema():
    return inspect_csv(
        b"account_id,amount\n00123,20.5\n",
        filename="private.csv",
    )


def test_upload_prompt_contains_schema_and_question_but_no_csv_rows() -> None:
    llm = FakeLLM([_response("SELECT COUNT(*) AS total FROM uploaded_data")])
    result = run_upload_question(
        "How many rows are uploaded?",
        schema=_schema().columns,
        llm=llm,
        query_runner=lambda sql: QueryResult(("total",), ((1,),), False),
    )

    assert result.query_result is not None
    assert len(llm.prompts) == 1
    prompt = llm.prompts[0]
    assert "How many rows are uploaded?" in prompt
    assert "account_id" in prompt
    assert "TEXT" in prompt
    assert "REAL" in prompt
    assert "00123" not in prompt
    assert "20.5" not in prompt
    assert "Olist" not in prompt


def test_upload_retries_do_not_send_sql_or_error_details_to_llm() -> None:
    private_value = "private@example.invalid"
    llm = FakeLLM(
        [
            _response("SELECT account_id FROM uploaded_data"),
            _response("SELECT COUNT(*) AS total FROM uploaded_data"),
        ]
    )
    calls = 0

    def failing_once(sql: str) -> QueryResult:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise sqlite3.OperationalError(private_value)
        return QueryResult(("total",), ((1,),), False)

    result = run_upload_question(
        "Count my rows",
        schema=_schema().columns,
        llm=llm,
        query_runner=failing_once,
    )

    assert result.retries_used == 1
    assert private_value not in "\n".join(llm.prompts)
    assert "SELECT account_id" not in llm.prompts[1]
    assert result.query_result is not None


def test_upload_pipeline_validates_each_retry_and_caps_attempts() -> None:
    llm = FakeLLM(
        [
            _response("SELECT * FROM customers"),
            _response("SELECT COUNT(*) AS total FROM uploaded_data"),
        ]
    )
    executed: list[str] = []

    result = run_upload_question(
        "Count rows",
        schema=_schema().columns,
        llm=llm,
        query_runner=lambda sql: (
            executed.append(sql) or QueryResult(("total",), ((1,),), False)
        ),
    )

    assert result.retries_used == 1
    assert len(llm.prompts) == 2
    assert len(executed) == 1
    assert "uploaded_data" in executed[0]


def test_upload_pipeline_fails_after_two_safe_retries() -> None:
    llm = FakeLLM(
        [
            _response("SELECT * FROM customers"),
            _response("SELECT * FROM orders"),
            _response("SELECT * FROM products"),
        ]
    )

    with pytest.raises(UploadPipelineError, match="after 3 attempts"):
        run_upload_question(
            "Count rows",
            schema=_schema().columns,
            llm=llm,
            query_runner=lambda sql: QueryResult((), (), False),
        )
    assert len(llm.prompts) == 3


def test_upload_final_error_does_not_expose_database_error_text() -> None:
    private_value = "private@example.invalid"
    llm = FakeLLM(
        [
            _response("SELECT COUNT(*) FROM uploaded_data"),
            _response("SELECT COUNT(*) FROM uploaded_data"),
        ]
    )

    def fail_query(sql: str) -> QueryResult:
        raise sqlite3.OperationalError(private_value)

    with pytest.raises(UploadPipelineError) as error:
        run_upload_question(
            "Count rows",
            schema=_schema().columns,
            llm=llm,
            query_runner=fail_query,
            max_retries=1,
        )

    assert private_value not in str(error.value)


def test_upload_clarification_does_not_execute_sql() -> None:
    llm = FakeLLM([_response("", clarify=True)])
    executed: list[str] = []

    result = run_upload_question(
        "Analyze it",
        schema=_schema().columns,
        llm=llm,
        query_runner=lambda sql: (
            executed.append(sql) or QueryResult((), (), False)
        ),
    )

    assert result.query_result is None
    assert not executed

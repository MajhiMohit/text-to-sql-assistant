"""Question-to-SQL pipeline with validation and bounded repair retries."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Protocol

from .config import load_config
from .db import QueryResult, execute_query
from .llm import GeminiLLM
from .prompt import QueryResponse, build_prompt
from .validator import SQLValidationError, validate_sql


MAX_QUERY_RETRIES = 2
AS_OF_DATE_SQL = (
    "SELECT date(MAX(order_purchase_timestamp)) AS as_of_date "
    "FROM orders WHERE order_status = 'delivered'"
)


class ResponseGenerator(Protocol):
    def generate(self, prompt: str) -> QueryResponse: ...


class QueryRunner(Protocol):
    def __call__(self, sql: str) -> QueryResult: ...


@dataclass(frozen=True)
class PipelineResult:
    response: QueryResponse
    query_result: QueryResult | None
    retries_used: int


class QueryPipelineError(RuntimeError):
    """Raised when a generated query cannot be safely executed after retries."""


def _read_as_of_date(query_runner: QueryRunner) -> str:
    result = query_runner(AS_OF_DATE_SQL)
    if not result.rows or result.rows[0][0] is None:
        raise QueryPipelineError("No delivered-order as-of date is available.")
    return str(result.rows[0][0])


def run_question(
    question: str,
    *,
    llm: ResponseGenerator | None = None,
    query_runner: QueryRunner = execute_query,
    as_of_date: str | None = None,
    max_retries: int = MAX_QUERY_RETRIES,
) -> PipelineResult:
    """Generate, validate, and run a question, retrying failed SQL at most twice."""
    if max_retries < 0 or max_retries > MAX_QUERY_RETRIES:
        raise ValueError(f"max_retries must be between 0 and {MAX_QUERY_RETRIES}.")
    if not question.strip():
        raise ValueError("Question must not be empty.")

    if llm is None:
        llm = GeminiLLM(load_config())
    active_as_of_date = as_of_date or _read_as_of_date(query_runner)
    query_feedback: str | None = None

    for attempt in range(max_retries + 1):
        response = QueryResponse.model_validate(
            llm.generate(build_prompt(question, active_as_of_date, query_feedback))
        )
        if response.needs_clarification:
            return PipelineResult(response, None, attempt)

        try:
            validated_sql = validate_sql(response.sql)
            result = query_runner(validated_sql)
        except (SQLValidationError, sqlite3.Error, TimeoutError) as error:
            if attempt == max_retries:
                raise QueryPipelineError(
                    f"Query failed after {attempt + 1} attempt(s): "
                    f"{type(error).__name__}: {error}"
                ) from error
            query_feedback = (
                f"Previous SQL:\n```sql\n{response.sql[:4000]}\n```\n"
                f"Failure: {type(error).__name__}: {str(error)[:1000]}"
            )
            continue

        return PipelineResult(response, result, attempt)

    raise QueryPipelineError("Query pipeline ended without a result.")

"""Schema-only question-to-SQL pipeline for isolated CSV uploads."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Protocol

from .csv_upload import CSVColumn
from .db import QueryResult
from .prompt import QueryResponse
from .validator import SQLValidationError, validate_sql


MAX_UPLOAD_QUERY_RETRIES = 2


class UploadResponseGenerator(Protocol):
    def generate(self, prompt: str) -> QueryResponse: ...


class UploadQueryRunner(Protocol):
    def __call__(self, sql: str) -> QueryResult: ...


class UploadPipelineError(RuntimeError):
    """Raised when a safe query cannot be produced or executed."""


@dataclass(frozen=True)
class UploadPipelineResult:
    response: QueryResponse
    query_result: QueryResult | None
    retries_used: int


def build_upload_prompt(
    question: str,
    schema: tuple[CSVColumn, ...],
    *,
    retry: bool = False,
) -> str:
    """Build a prompt containing the question and column names/types, never row values."""
    if not question.strip():
        raise ValueError("Question must not be empty.")
    schema_lines = "\n".join(
        f"- {column.name}: {column.sqlite_type}" for column in schema
    )
    retry_note = (
        "\nA previous query was invalid or could not run. Generate a different query."
        if retry
        else ""
    )
    return (
        "You translate a user's question about one uploaded CSV into SQL.\n"
        "The only available table is uploaded_data. Its columns and SQLite types are:\n"
        f"{schema_lines}\n"
        "Return the required structured JSON response. Put one read-only SQLite "
        "SELECT query in sql, use only uploaded_data and the listed columns, and "
        "quote column identifiers with double quotes. Use only standard allowlisted "
        "SQLite functions. If the question is unclear, "
        "set needs_clarification and do not invent columns or business rules. "
        "Do not assume any other dataset or domain rules. No CSV data rows are "
        f"provided; do not infer values that were not supplied.{retry_note}\n"
        f"Question: {question.strip()}"
    )


def run_upload_question(
    question: str,
    *,
    schema: tuple[CSVColumn, ...],
    llm: UploadResponseGenerator,
    query_runner: UploadQueryRunner,
    max_retries: int = MAX_UPLOAD_QUERY_RETRIES,
) -> UploadPipelineResult:
    """Generate and validate every query, retrying failures with generic feedback only."""
    if max_retries < 0 or max_retries > MAX_UPLOAD_QUERY_RETRIES:
        raise ValueError(
            f"max_retries must be between 0 and {MAX_UPLOAD_QUERY_RETRIES}."
        )
    if not question.strip():
        raise ValueError("Question must not be empty.")

    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        response = QueryResponse.model_validate(
            llm.generate(build_upload_prompt(question, schema, retry=attempt > 0))
        )
        if response.needs_clarification:
            return UploadPipelineResult(response, None, attempt)

        try:
            validated_sql = validate_sql(
                response.sql, allowed_tables=frozenset({"uploaded_data"})
            )
            result = query_runner(validated_sql)
        except (SQLValidationError, sqlite3.Error, TimeoutError) as error:
            last_error = error
            if attempt == max_retries:
                raise UploadPipelineError(
                    f"Query failed after {attempt + 1} attempts: "
                    f"{type(error).__name__}."
                ) from error
            continue

        return UploadPipelineResult(response, result, attempt)

    error_name = type(last_error).__name__ if last_error else "UnknownError"
    raise UploadPipelineError(f"Query could not be completed: {error_name}.")

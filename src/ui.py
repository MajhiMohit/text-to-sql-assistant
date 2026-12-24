"""UI-facing helpers for safe query execution, history, and local feedback logging."""

from __future__ import annotations

import logging
import os
import re
import sqlite3
import time
import traceback
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timezone
from numbers import Integral, Number
from pathlib import Path
from typing import Protocol

from streamlit.errors import StreamlitSecretNotFoundError

from .config import ConfigError, Settings, load_config
from .db import QueryResult, execute_query
from .llm import GeminiLLM, GeminiRequestError, GeminiResponseError
from .pipeline import PipelineResult, QueryPipelineError, QueryRunner, run_question
from .prompt import QueryResponse
from .validator import SQLValidationError


PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOG_DATABASE = PROJECT_ROOT / "data" / "log.db"
SESSION_QUESTION_LIMIT = 10
DAILY_APP_QUESTION_LIMIT = 30

_LOGGER = logging.getLogger(__name__)
_GEMINI_KEY_PATTERN = re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")
_SECRET_ASSIGNMENT_PATTERN = re.compile(
    r"(?i)(\b(?:api[_-]?key|x-goog-api-key|token|secret|key)\b\s*[=:]\s*)([^\s&,;]+)"
)

_CATCHABLE_ERRORS = (
    ConfigError,
    GeminiRequestError,
    GeminiResponseError,
    QueryPipelineError,
    SQLValidationError,
    sqlite3.Error,
    TimeoutError,
    OSError,
    ValueError,
)


class ResponseGenerator(Protocol):
    def generate(self, prompt: str) -> QueryResponse: ...


@dataclass(frozen=True)
class QueryHistoryEntry:
    log_id: int
    question: str
    sql: str
    result: PipelineResult | None
    success: bool
    error: str | None
    friendly_error: str | None
    latency_ms: int
    retries_used: int


@dataclass(frozen=True)
class ChartPlan:
    kind: str
    x_column: str | None
    y_column: str


class DailyQuestionLimitError(RuntimeError):
    def __init__(self, limit: int, used: int) -> None:
        self.limit = limit
        self.used = used
        super().__init__(
            f"The app-wide daily limit of {limit} questions has been reached."
        )


class SessionQuestionLimitError(RuntimeError):
    def __init__(self, limit: int) -> None:
        self.limit = limit
        super().__init__(f"The session limit of {limit} questions has been reached.")


_TEMPORAL_COLUMN_PARTS = ("date", "day", "month", "year", "week", "period", "time")
_ISO_DATE_PATTERN = re.compile(r"\d{4}(?:-\d{2}){0,2}(?:[ T].*)?")
_INSIGHT_LABELS = {
    "average_score": "average review score",
    "avg_review_score": "average review score",
    "category": "category",
    "category_english": "category",
    "customer_state": "customer state",
    "delivered_orders": "delivered order count",
    "order_count": "order count",
    "order_date": "purchase date",
    "order_status": "order status",
    "payment_value": "payment value",
    "product_category_name": "category",
    "revenue": "revenue",
    "review_score": "review score",
    "seller_state": "seller state",
}


class _ResponseCapture:
    def __init__(self, generator: ResponseGenerator) -> None:
        self._generator = generator
        self.calls = 0
        self.latest_sql = ""

    def generate(self, prompt: str) -> QueryResponse:
        self.calls += 1
        response = self._generator.generate(prompt)
        self.latest_sql = response.sql
        return response


def _redact(value: str, api_key: str) -> str:
    return value.replace(api_key, "[REDACTED]") if api_key else value


def _redact_sensitive_text(value: str, api_key: str) -> str:
    if api_key:
        value = value.replace(api_key, "[REDACTED]")
    value = _GEMINI_KEY_PATTERN.sub("[REDACTED_API_KEY]", value)
    return _SECRET_ASSIGNMENT_PATTERN.sub(r"\1[REDACTED]", value)


def log_exception_details(error: Exception, *, api_key: str | None = None) -> None:
    """Write a sanitized full traceback to the terminal log."""
    secret = api_key if api_key is not None else os.environ.get("LLM_API_KEY", "")
    details = "".join(traceback.format_exception(error))
    _LOGGER.error(
        "Question processing failed:\n%s",
        _redact_sensitive_text(details, secret),
    )


def friendly_error_message(error: Exception) -> str:
    if isinstance(error, ConfigError):
        return (
            "Gemini is not configured yet. Add your Google AI Studio API key "
            "to the local .env file or Streamlit app secrets, and keep it private."
        )
    if isinstance(error, StreamlitSecretNotFoundError):
        return (
            "Gemini settings could not be loaded from Streamlit secrets. "
            "Configure Streamlit secrets or a local .env file."
        )
    if isinstance(error, GeminiRequestError):
        cause = error.__cause__
        code = getattr(cause, "code", None)
        if str(code) == "429" or (
            cause is not None and "RESOURCE_EXHAUSTED" in str(cause).upper()
        ):
            return (
                "Gemini's API limit has been reached. Wait and try again, "
                "or check your Google AI Studio quota."
            )
        return (
            "Gemini could not complete this request. Check the model, "
            "network connection, and service status."
        )
    if isinstance(error, GeminiResponseError):
        return (
            "Gemini returned an answer that could not be checked. "
            "Try asking the question more simply."
        )
    if isinstance(error, (QueryPipelineError, SQLValidationError, sqlite3.Error, TimeoutError)):
        return (
            "I could not safely run that query. Try making the date range "
            "or requested measure more specific."
        )
    if isinstance(error, OSError):
        return (
            "The local database or query history could not be opened. "
            "Check that the project data files are available."
        )
    return "I could not process that question. Please try rephrasing it."


def _initialize_log_database(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS query_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            question TEXT NOT NULL,
            sql TEXT NOT NULL,
            success INTEGER NOT NULL CHECK (success IN (0, 1)),
            error TEXT,
            latency_ms INTEGER NOT NULL CHECK (latency_ms >= 0),
            retries INTEGER NOT NULL CHECK (retries >= 0),
            feedback INTEGER CHECK (feedback IS NULL OR feedback IN (-1, 1))
        )
        """
    )


def reserve_daily_question(
    *,
    log_path: Path = LOG_DATABASE,
    limit: int = DAILY_APP_QUESTION_LIMIT,
    usage_date: date | None = None,
) -> int:
    """Atomically reserve one shared app-wide question slot for a UTC date."""
    if limit < 1:
        raise ValueError("limit must be at least one.")
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    day = (usage_date or datetime.now(timezone.utc).date()).isoformat()

    with closing(sqlite3.connect(log_path, timeout=5.0)) as connection, connection:
        _initialize_log_database(connection)
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS app_question_usage (
                usage_date TEXT PRIMARY KEY,
                question_count INTEGER NOT NULL CHECK (question_count >= 0)
            ) WITHOUT ROWID
            """
        )
        connection.commit()
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT question_count FROM app_question_usage WHERE usage_date = ?",
            (day,),
        ).fetchone()
        used = int(row[0]) if row is not None else 0
        if used >= limit:
            raise DailyQuestionLimitError(limit, used)
        next_used = used + 1
        connection.execute(
            """
            INSERT INTO app_question_usage (usage_date, question_count)
            VALUES (?, ?)
            ON CONFLICT(usage_date) DO UPDATE SET question_count = excluded.question_count
            """,
            (day, next_used),
        )
        connection.commit()
    return next_used


def reserve_question_slot(
    session_questions_used: int,
    *,
    log_path: Path = LOG_DATABASE,
    usage_date: date | None = None,
) -> tuple[int, int]:
    """Reserve session and app-wide quota before sending a question to Gemini."""
    if session_questions_used >= SESSION_QUESTION_LIMIT:
        raise SessionQuestionLimitError(SESSION_QUESTION_LIMIT)
    daily_questions_used = reserve_daily_question(
        log_path=log_path,
        usage_date=usage_date,
    )
    return session_questions_used + 1, daily_questions_used


def run_and_log_question(
    question: str,
    *,
    llm: ResponseGenerator | None = None,
    query_runner: QueryRunner = execute_query,
    log_path: Path = LOG_DATABASE,
) -> QueryHistoryEntry:
    """Run through the shared validator/database pipeline and persist safe metadata."""
    started_at = time.perf_counter()
    settings: Settings | None = None
    capture: _ResponseCapture | None = None
    result: PipelineResult | None = None
    error: Exception | None = None

    try:
        active_llm = llm
        if active_llm is None:
            settings = load_config()
            active_llm = GeminiLLM(settings)
        capture = _ResponseCapture(active_llm)
        api_key = settings.llm_api_key if settings else ""
        pipeline_question = _redact(question, api_key)
        result = run_question(
            pipeline_question,
            llm=capture,
            query_runner=query_runner,
        )
    except _CATCHABLE_ERRORS as caught:
        error = caught
        api_key = (
            settings.llm_api_key
            if settings
            else os.environ.get("LLM_API_KEY", "")
        )
        log_exception_details(caught, api_key=api_key)

    api_key = (
        settings.llm_api_key if settings else os.environ.get("LLM_API_KEY", "")
    )
    sql = _redact(capture.latest_sql if capture else "", api_key)
    safe_question = _redact(question, api_key)
    error_detail = (
        _redact_sensitive_text(f"{type(error).__name__}: {error}", api_key) if error else None
    )
    friendly_error = friendly_error_message(error) if error else None
    latency_ms = max(0, int((time.perf_counter() - started_at) * 1000))
    retries_used = max(0, capture.calls - 1) if capture else 0

    if result is not None and result.response.sql != sql:
        safe_response = result.response.model_copy(update={"sql": sql})
        result = PipelineResult(
            response=safe_response,
            query_result=result.query_result,
            retries_used=result.retries_used,
        )

    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(log_path, timeout=5.0)) as connection, connection:
        _initialize_log_database(connection)
        cursor = connection.execute(
            """
            INSERT INTO query_log
                (question, sql, success, error, latency_ms, retries)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                safe_question,
                sql,
                int(result is not None),
                error_detail,
                latency_ms,
                retries_used,
            ),
        )
        if cursor.lastrowid is None:
            raise sqlite3.DatabaseError("Could not identify the saved query log entry.")
        log_id = cursor.lastrowid

    return QueryHistoryEntry(
        log_id=log_id,
        question=safe_question,
        sql=sql,
        result=result,
        success=result is not None,
        error=error_detail,
        friendly_error=friendly_error,
        latency_ms=latency_ms,
        retries_used=retries_used,
    )


def save_feedback(
    log_id: int,
    feedback: int | None,
    *,
    log_path: Path = LOG_DATABASE,
) -> None:
    """Persist thumbs feedback as 1 (up), -1 (down), or NULL (cleared)."""
    if feedback not in (None, -1, 1):
        raise ValueError("feedback must be -1, 1, or None.")
    with closing(sqlite3.connect(log_path, timeout=5.0)) as connection, connection:
        cursor = connection.execute(
            "UPDATE query_log SET feedback = ? WHERE id = ?",
            (feedback, log_id),
        )
        if cursor.rowcount != 1:
            raise ValueError(f"No query history entry exists for id {log_id}.")


def choose_chart(
    response: QueryResponse,
    columns: tuple[str, ...],
    rows: tuple[tuple[object, ...], ...],
) -> ChartPlan | None:
    """Choose a simple chart only when returned rows contain usable dimensions."""
    if not rows:
        return None
    numeric_columns = [
        columns[index]
        for index in range(len(columns))
        if any(
            isinstance(row[index], Number) and not isinstance(row[index], bool)
            for row in rows
        )
    ]
    preferred_y = response.y if response.y in numeric_columns else None

    if len(rows) == 1 and (preferred_y or len(numeric_columns) == 1):
        return ChartPlan("metric", None, preferred_y or numeric_columns[0])

    y_column = preferred_y or (numeric_columns[0] if numeric_columns else None)
    if y_column is None:
        return None
    x_column = response.x if response.x in columns and response.x != y_column else None
    if x_column is None:
        x_column = next(
            (
                column
                for index, column in enumerate(columns)
                if column != y_column
                and any(
                    row[index] is not None
                    and not isinstance(row[index], Number)
                    for row in rows
                )
            ),
            None,
        )
    if x_column is None:
        return None
    x_values = [
        row[columns.index(x_column)]
        for row in rows
        if row[columns.index(x_column)] is not None
    ]
    temporal_name = any(part in x_column.casefold() for part in _TEMPORAL_COLUMN_PARTS)
    temporal_values = bool(x_values) and all(
        isinstance(value, str) and _ISO_DATE_PATTERN.fullmatch(value.strip())
        for value in x_values
    )
    kind = (
        "line"
        if response.chart_type == "line" or temporal_name or temporal_values
        else "bar"
    )
    return ChartPlan(kind, x_column, y_column)


def is_money_column(column: str) -> bool:
    name = column.casefold()
    return any(token in name for token in ("revenue", "price", "freight", "payment_value"))


def _insight_column_label(column: str) -> str:
    normalized = column.casefold()
    return _INSIGHT_LABELS.get(normalized, normalized.replace("_", " "))


def _insight_value_label(value: object) -> str:
    if not isinstance(value, str):
        return str(value)
    readable = value.strip().replace("_", " ")
    if len(readable) <= 3 and readable.isupper():
        return readable
    return readable[:1].upper() + readable[1:].lower()


def _insight_number(value: int | float, column: str) -> str:
    if is_money_column(column):
        return f"R$ {value:,.2f}"
    if isinstance(value, Integral):
        return f"{int(value):,}"
    if float(value).is_integer():
        return f"{value:,.0f}"
    return f"{value:,.2f}"


def _insight_subject(
    columns: tuple[str, ...],
    row: tuple[object, ...],
    value_index: int,
) -> str | None:
    dimensions = [
        (column, value)
        for index, (column, value) in enumerate(zip(columns, row))
        if index != value_index and value is not None
    ]
    if not dimensions:
        return None

    category_index = next(
        (
            index
            for index, (column, _) in enumerate(dimensions)
            if column.casefold() in {"category", "category_english", "product_category_name"}
        ),
        0,
    )
    primary_column, primary_value = dimensions.pop(category_index)
    subject = _insight_value_label(primary_value)
    qualifiers = [
        f"{_insight_column_label(column)} {_insight_value_label(value)}"
        for column, value in dimensions
    ]
    if qualifiers:
        subject += f" ({', '.join(qualifiers)})"
    elif primary_column.casefold() not in {
        "category",
        "category_english",
        "product_category_name",
    } and len(columns) > 2:
        subject = f"{_insight_column_label(primary_column)} {subject}"
    return subject


def build_insight(
    columns: tuple[str, ...],
    rows: tuple[tuple[object, ...], ...],
    preferred_value_column: str | None = None,
) -> str:
    """Create exactly two factual sentences using only the returned rows."""
    if not rows:
        return (
            "The query returned no rows. "
            "Try a broader date range or a less restrictive question."
        )

    numeric_columns = [
        columns[index]
        for index in range(len(columns))
        if any(
            isinstance(row[index], Number) and not isinstance(row[index], bool)
            for row in rows
        )
    ]
    value_column = (
        preferred_value_column
        if preferred_value_column in numeric_columns
        else numeric_columns[0] if numeric_columns else None
    )
    if value_column is None:
        first_row = ", ".join(
            f"{_insight_column_label(column)} {_insight_value_label(value)}"
            for column, value in zip(columns, rows[0])
        )
        return (
            f"The query returned {len(rows)} results, and the first was "
            f"{first_row}. This summary uses only the returned rows."
        )

    value_index = columns.index(value_column)
    numeric_rows: list[tuple[object, ...]] = []
    numeric_values: list[int | float] = []
    for row in rows:
        value = row[value_index]
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            numeric_rows.append(row)
            numeric_values.append(value)
    highest_value = max(numeric_values)
    leading_rows = [
        row
        for row, value in zip(numeric_rows, numeric_values)
        if value == highest_value
    ]
    formatted_value = _insight_number(highest_value, value_column)
    result_count = f"the {len(rows)} result" + ("s" if len(rows) != 1 else "")
    metric = _insight_column_label(value_column)
    subjects = list(
        dict.fromkeys(
            subject
            for row in leading_rows
            if (subject := _insight_subject(columns, row, value_index)) is not None
        )
    )
    if len(subjects) > 1:
        first_sentence = (
            f"{', '.join(subjects[:-1])} and {subjects[-1]} tied for the highest "
            f"{metric}, {formatted_value}, among {result_count}."
        )
    elif subjects:
        first_sentence = (
            f"{subjects[0]} had the highest {metric}, {formatted_value}, "
            f"among {result_count}."
        )
    else:
        first_sentence = (
            f"The highest {metric} was {formatted_value} among {result_count}."
        )
    return (
        f"{first_sentence} This summary uses only the returned rows."
    )

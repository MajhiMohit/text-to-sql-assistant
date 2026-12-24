"""Streamlit interface for privacy-conscious CSV upload analysis."""

from __future__ import annotations

import secrets
import sqlite3
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from .config import ConfigError
from .csv_export import build_safe_csv
from .csv_upload import CSVInspection, CSVUploadError
from .llm import GeminiLLM, GeminiRequestError, GeminiResponseError
from .ui import (
    DAILY_APP_QUESTION_LIMIT,
    SESSION_QUESTION_LIMIT,
    DailyQuestionLimitError,
    SessionQuestionLimitError,
    build_insight,
    friendly_error_message,
)
from .upload_db import (
    MAX_ACTIVE_UPLOADS,
    UploadCapacityError,
    UploadSessionError,
    UploadSessionManager,
)
from .upload_pipeline import UploadPipelineError, UploadPipelineResult
from .upload_service import run_upload_analysis


@dataclass(frozen=True)
class _DisplayedAnswer:
    question: str
    result: UploadPipelineResult | None
    error: str | None
    latency_ms: int


@st.cache_resource
def _upload_manager() -> UploadSessionManager:
    root = Path(tempfile.gettempdir()) / "text_to_sql_assistant_uploads"
    return UploadSessionManager(root)


def _clear_upload_state() -> None:
    st.session_state.pop("csv_inspection", None)
    st.session_state.pop("csv_answer", None)


def _render_preview(inspection: CSVInspection) -> None:
    st.success(
        f"Loaded {inspection.row_count:,} rows and {len(inspection.columns)} columns."
    )
    st.caption("Column names shown as received and as safe SQL identifiers.")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Original header": column.original_name,
                    "SQL column": column.name,
                    "Detected type": column.sqlite_type,
                }
                for column in inspection.columns
            ]
        ),
        hide_index=True,
        width="stretch",
    )
    with st.expander("Preview first 10 rows", expanded=True):
        st.dataframe(
            pd.DataFrame(
                inspection.preview_rows,
                columns=pd.Index(
                    [column.original_name for column in inspection.columns]
                ),
            ),
            hide_index=True,
            width="stretch",
        )


def _render_answer(answer: _DisplayedAnswer) -> None:
    st.subheader("Your CSV analysis")
    if answer.error:
        st.error(answer.error)
        return
    if answer.result is None:
        st.info("No answer is available yet.")
        return
    pipeline_result = answer.result
    st.caption(
        f"{answer.latency_ms:,} ms · {pipeline_result.retries_used} SQL retries"
    )
    response = pipeline_result.response
    if response.needs_clarification:
        st.info(response.clarification or "Please clarify your question.")
        return

    query_result = pipeline_result.query_result
    if query_result is None:
        st.info("The question completed without a result table.")
        return

    with st.container(border=True):
        st.markdown("**Insight**")
        st.text(
            build_insight(query_result.columns, query_result.rows, response.y)
        )
        if not query_result.rows:
            st.info("No rows matched. Try a broader question or a different measure.")
        else:
            st.dataframe(
                pd.DataFrame(
                    query_result.rows, columns=pd.Index(query_result.columns)
                ),
                hide_index=True,
                width="stretch",
            )
            st.download_button(
                "Download results as CSV",
                data=build_safe_csv(query_result.columns, query_result.rows),
                file_name="uploaded-query-results.csv",
                mime="text/csv",
                key="upload-result-download",
            )
        if query_result.truncated:
            st.caption("Only the first 500 rows are shown.")
        with st.expander("Generated SQL"):
            st.code(response.sql, language="sql")


def render_upload_mode() -> None:
    """Render the CSV workflow without using or modifying Olist query history."""
    manager = _upload_manager()
    manager.cleanup_expired()
    capability = st.session_state.get("csv_upload_capability")
    if not isinstance(capability, str) or not manager.session_is_active(capability):
        capability = manager.create_session()
        st.session_state["csv_upload_capability"] = capability
        st.session_state["csv_upload_widget_id"] = secrets.token_hex(8)
        _clear_upload_state()
    widget_id = st.session_state.get("csv_upload_widget_id")
    if not isinstance(widget_id, str):
        widget_id = secrets.token_hex(8)
        st.session_state["csv_upload_widget_id"] = widget_id
    if not manager.session_has_upload(capability):
        st.session_state.pop("csv_inspection", None)

    st.title("Analyze your CSV")
    st.caption("Ask natural-language questions about one uploaded file.")
    st.warning(
        "Privacy: CSV rows stay in a temporary, isolated database on this app "
        "instance and are never sent to Gemini or saved in query logs. Your "
        "question and normalized column names/types are sent to Gemini. Upload "
        "data is removed after 60 minutes idle or 4 hours total; cleanup happens "
        "when the app is active and stale files are also removed on startup. "
        "Session isolation is not account authentication. This public demo is "
        "not suitable for highly confidential or regulated data."
    )
    st.caption(
        f"Limits: 10 MB · 100,000 rows · 50 columns · "
        f"{MAX_ACTIVE_UPLOADS} active uploads across this app instance."
    )

    with st.form("csv-upload-form", clear_on_submit=False):
        uploaded_file = st.file_uploader(
            "Choose one UTF-8 CSV file",
            type=["csv"],
            max_upload_size=10,
            key=f"csv_upload_file-{widget_id}",
        )
        upload_submitted = st.form_submit_button("Validate and load CSV")

    if upload_submitted:
        if uploaded_file is None:
            st.warning("Choose a CSV file first.")
        else:
            try:
                inspection = manager.upload_csv(
                    capability,
                    uploaded_file.getvalue(),
                    filename=uploaded_file.name,
                )
            except (CSVUploadError, UploadCapacityError, UploadSessionError) as error:
                st.error(str(error))
                if manager.session_has_upload(capability):
                    st.caption("The previous valid upload is still available.")
            else:
                st.session_state["csv_inspection"] = inspection
                st.session_state.pop("csv_answer", None)
                st.session_state["csv_upload_widget_id"] = secrets.token_hex(8)
                st.rerun()

    inspection = st.session_state.get("csv_inspection")
    if not isinstance(inspection, CSVInspection) or not manager.session_has_upload(
        capability
    ):
        st.info("Upload a CSV to inspect its columns and preview its first rows.")
        return

    _render_preview(inspection)
    st.subheader("Ask about the uploaded data")
    with st.form("csv-question-form"):
        question = st.text_area(
            "Question",
            key="csv_question",
            placeholder="For example: Show the count of rows by category",
            height=96,
        )
        question_submitted = st.form_submit_button("Run analysis", type="primary")

    if question_submitted:
        if not question.strip():
            st.warning("Type a question about the uploaded file.")
        else:
            started_at = time.perf_counter()
            try:
                run = run_upload_analysis(
                    question,
                    schema=inspection.columns,
                    capability=capability,
                    manager=manager,
                    session_questions_used=int(
                        st.session_state.get("session_questions_used", 0)
                    ),
                    on_quota_reserved=lambda count: st.session_state.__setitem__(
                        "session_questions_used", count
                    ),
                )
            except SessionQuestionLimitError:
                st.warning(
                    f"This session has reached its limit of "
                    f"{SESSION_QUESTION_LIMIT} questions."
                )
            except DailyQuestionLimitError:
                st.warning(
                    f"The app-wide limit of {DAILY_APP_QUESTION_LIMIT} questions "
                    "has been reached for today (UTC)."
                )
            except (
                ConfigError,
                StreamlitSecretNotFoundError,
                GeminiRequestError,
                GeminiResponseError,
                UploadPipelineError,
                UploadSessionError,
                sqlite3.Error,
                TimeoutError,
                OSError,
                ValueError,
            ) as error:
                message = (
                    friendly_error_message(error)
                    if not isinstance(error, UploadPipelineError)
                    else "I could not safely query this CSV. Try rephrasing the question."
                )
                st.session_state["csv_answer"] = _DisplayedAnswer(
                    question,
                    None,
                    message,
                    max(0, int((time.perf_counter() - started_at) * 1000)),
                )
            else:
                st.session_state["session_questions_used"] = (
                    run.session_questions_used
                )
                st.session_state["csv_answer"] = _DisplayedAnswer(
                    question,
                    run.result,
                    None,
                    max(0, int((time.perf_counter() - started_at) * 1000)),
                )

    answer = st.session_state.get("csv_answer")
    if isinstance(answer, _DisplayedAnswer):
        _render_answer(answer)

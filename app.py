"""Streamlit interface for the local Olist text-to-SQL assistant."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import streamlit as st

from src.db import QueryResult, execute_query
from src.pipeline import AS_OF_DATE_SQL
from src.ui import (
    DAILY_APP_QUESTION_LIMIT,
    LOG_DATABASE,
    SESSION_QUESTION_LIMIT,
    DailyQuestionLimitError,
    QueryHistoryEntry,
    SessionQuestionLimitError,
    build_insight,
    choose_chart,
    reserve_question_slot,
    run_and_log_question,
    save_feedback,
)


SAMPLE_QUESTIONS = (
    "Top 5 categories by revenue last month",
    "What was delivered revenue by category in July 2018?",
    "How many delivered orders were purchased in each month of 2018?",
    "What is the average item price for each seller state?",
    "What was the average review score by purchase month?",
)


@st.cache_data(ttl="1h")
def get_delivered_as_of_date() -> str:
    result = execute_query(AS_OF_DATE_SQL)
    if not result.rows or result.rows[0][0] is None:
        raise ValueError("No delivered-order as-of date is available.")
    return str(result.rows[0][0])


def select_sample(question: str) -> None:
    st.session_state["question_input"] = question


def persist_feedback(log_id: int, key: str) -> None:
    selected = st.session_state.get(key)
    value = None if selected is None else 1 if selected == 1 else -1
    save_feedback(log_id, value)


def render_chart(result: QueryResult, entry: QueryHistoryEntry) -> None:
    if entry.result is None or not result.rows:
        return
    plan = choose_chart(
        entry.result.response,
        result.columns,
        result.rows,
    )
    if plan is None:
        return

    if plan.kind == "metric":
        value = result.rows[0][result.columns.index(plan.y_column)]
        label = plan.y_column.replace("_", " ").capitalize()
        st.metric(label, value, format="localized", border=True)
        return

    frame = pd.DataFrame(result.rows, columns=pd.Index(result.columns))
    source = frame[[plan.x_column, plan.y_column]]
    leading = result.rows[0]
    x_value = leading[result.columns.index(plan.x_column)]
    alt = (
        f"{plan.y_column.replace('_', ' ').capitalize()} across "
        f"{len(result.rows)} returned groups, led by {x_value}."
    )
    axis_type = "category"
    spec = {
        "dataset": {"source": source},
        "tooltip": {"trigger": "axis"},
        "xAxis": {"type": axis_type},
        "yAxis": {"type": "value"},
        "series": [
            {
                "type": plan.kind,
                "showSymbol": False,
                "encode": {"x": plan.x_column, "y": plan.y_column},
            }
        ],
    }
    st.echarts_chart(spec, alt=alt, height=360)


def render_history_entry(entry: QueryHistoryEntry) -> None:
    st.subheader(entry.question)
    st.caption(
        f"{'Completed' if entry.success else 'Not completed'} · "
        f"{entry.latency_ms} ms · {entry.retries_used} SQL retries"
    )

    if entry.result is None:
        st.error(entry.friendly_error or "The question could not be completed.")
    elif entry.result.response.needs_clarification:
        st.info(
            entry.result.response.clarification
            or "Please clarify the metric or time period."
        )
    else:
        result = entry.result.query_result
        if result is None:
            st.info("The question completed without a result table.")
        else:
            st.text(
                build_insight(
                    result.columns,
                    result.rows,
                    entry.result.response.y,
                )
            )
            if not result.rows:
                st.info(
                    "No rows matched this question. Try broadening the date range "
                    "or changing the requested measure."
                )
            frame = pd.DataFrame(result.rows, columns=pd.Index(result.columns))
            st.dataframe(
                frame,
                hide_index=True,
                alt="Rows returned by the analytics question",
            )
            if result.truncated:
                st.caption("The display is limited to the first 500 rows.")
            render_chart(result, entry)
            st.download_button(
                "Download results as CSV",
                data=frame.to_csv(index=False).encode("utf-8"),
                file_name=f"olist-query-{entry.log_id}.csv",
                mime="text/csv",
                icon=":material/download:",
                key=f"download-{entry.log_id}",
            )

    if entry.sql:
        with st.expander("Generated SQL", icon=":material/data_object:"):
            st.code(entry.sql, language="sql")

    feedback_key = f"feedback-{entry.log_id}"
    st.feedback(
        "thumbs",
        key=feedback_key,
        on_change=persist_feedback,
        args=(entry.log_id, feedback_key),
    )


st.set_page_config(
    page_title="Olist analytics assistant",
    page_icon=":material/query_stats:",
    layout="wide",
)

st.session_state.setdefault("query_history", [])
st.session_state.setdefault("selected_query_id", None)
st.session_state.setdefault("session_questions_used", 0)

st.title("Olist analytics assistant", icon=":material/query_stats:")
try:
    as_of_date = get_delivered_as_of_date()
except (sqlite3.Error, OSError, TimeoutError, ValueError):
    st.error(
        "The Olist database could not be opened or restored. Make sure "
        "`data/olist.db.gz` is included and available.",
        title="Database unavailable",
    )
    st.stop()

st.caption(
    f"Delivered-order as-of date: **{as_of_date}**. "
    "This is historical Olist data, not live sales activity."
)
st.markdown(
    "Ask a question about orders, products, sellers, payments, or reviews. "
    "Generated SQL is validated and runs through the local read-only database."
)

with st.sidebar:
    st.header("Session history", icon=":material/history:")
    history: list[QueryHistoryEntry] = st.session_state["query_history"]
    if not history:
        st.caption("Questions you ask in this browser session will appear here.")
    for previous in reversed(history):
        label = previous.question
        if len(label) > 54:
            label = label[:51] + "..."
        if st.button(
            label,
            key=f"history-{previous.log_id}",
            width="stretch",
            wrap=True,
        ):
            st.session_state["selected_query_id"] = previous.log_id
            st.rerun()
    st.caption("Questions and feedback are stored locally in data/log.db.")
    st.caption(
        f"Question limit: {st.session_state['session_questions_used']}/"
        f"{SESSION_QUESTION_LIMIT} this session; {DAILY_APP_QUESTION_LIMIT} "
        "shared per UTC day. Failed attempts count."
    )

st.subheader("Ask a question")
st.caption("Choose an example or type your own question.")
with st.grid(2, gap="small"):
    for index, sample in enumerate(SAMPLE_QUESTIONS):
        st.button(
            sample,
            key=f"sample-{index}",
            icon=":material/lightbulb:",
            width="stretch",
            wrap=True,
            on_click=select_sample,
            args=(sample,),
        )

with st.form("question-form", border=False):
    st.text_area(
        "Question",
        placeholder="For example: Top 5 categories by revenue last month",
        key="question_input",
        height=96,
    )
    submitted = st.form_submit_button(
        "Run analysis",
        type="primary",
        icon=":material/arrow_forward:",
    )

if submitted:
    question = st.session_state["question_input"].strip()
    if not question:
        st.warning("Type a question or choose one of the sample questions.")
    else:
        try:
            session_usage, _ = reserve_question_slot(
                st.session_state["session_questions_used"],
            )
        except SessionQuestionLimitError:
            st.warning(
                f"This session has reached its limit of {SESSION_QUESTION_LIMIT} "
                "questions. Start a new browser session to continue."
            )
        except DailyQuestionLimitError:
            st.warning(
                f"The app-wide limit of {DAILY_APP_QUESTION_LIMIT} questions "
                "has been reached for today (UTC). Try again after midnight UTC."
            )
        except (sqlite3.Error, OSError):
            st.error(
                "The shared question limit could not be checked. No request was "
                "sent to Gemini. Check that data/log.db is writable.",
                title="Question limit unavailable",
            )
        else:
            st.session_state["session_questions_used"] = session_usage
            try:
                with st.spinner(
                    "Checking the question and querying the local database..."
                ):
                    entry = run_and_log_question(question)
            except (sqlite3.Error, OSError):
                st.error(
                    "The local query history could not be saved. "
                    "Check that the data folder is writable.",
                    title="Could not save this question",
                )
            else:
                history = st.session_state["query_history"]
                history.append(entry)
                st.session_state["query_history"] = history
                st.session_state["selected_query_id"] = entry.log_id

selected_id = st.session_state["selected_query_id"]
history = st.session_state["query_history"]
selected_entry = next(
    (item for item in history if item.log_id == selected_id),
    history[-1] if history else None,
)
if selected_entry is not None:
    st.header("Answer", icon=":material/insights:")
    render_history_entry(selected_entry)
else:
    st.info("Start with a sample question above, or type your own.")

"""Streamlit interface for the local Olist text-to-SQL assistant."""

from __future__ import annotations

import sqlite3
from numbers import Integral, Real
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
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
    is_money_column,
    log_exception_details,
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

COLORS = {
    "background": "#0B0F17",
    "card": "#141A26",
    "border": "#232B3D",
    "text": "#E8EDF5",
    "muted": "#98A5B8",
    "teal": "#2DD4BF",
    "purple": "#A78BFA",
}

UI_CSS = """
<style>
:root {
  --app-bg: #0B0F17;
  --app-card: #141A26;
  --app-border: #232B3D;
  --app-text: #E8EDF5;
  --app-muted: #98A5B8;
  --app-teal: #2DD4BF;
  --app-purple: #A78BFA;
}

.stApp, .stApp button, .stApp input, .stApp textarea {
  font-family: Inter, Poppins, ui-sans-serif, system-ui, -apple-system,
    BlinkMacSystemFont, "Segoe UI", sans-serif;
}

.stApp {
  background:
    radial-gradient(ellipse at 82% 0%, rgba(167, 139, 250, 0.10), transparent 34rem),
    radial-gradient(ellipse at 6% 12%, rgba(45, 212, 191, 0.08), transparent 30rem),
    var(--app-bg);
  color: var(--app-text);
}

header[data-testid="stHeader"] { background: transparent; }
#MainMenu, div[data-testid="stAppDeployButton"] { display: none; }

.st-key-hero { margin: 0.5rem 0 2rem; }
.hero-title {
  margin: 0;
  color: var(--app-text);
  font-size: clamp(2.35rem, 5vw, 4rem);
  font-weight: 800;
  letter-spacing: -0.055em;
  line-height: 1.08;
}
.hero-gradient {
  background: linear-gradient(100deg, var(--app-teal) 8%, #77dbc9 40%, var(--app-purple) 92%);
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}
.hero-subtitle {
  max-width: 720px;
  margin: 0.9rem 0 1.15rem;
  color: #A8B3C5;
  font-size: 1.04rem;
  line-height: 1.7;
}
.hero-pills { display: flex; flex-wrap: wrap; gap: 0.55rem; }
.hero-pill {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  padding: 0.35rem 0.72rem;
  border: 1px solid rgba(45, 212, 191, 0.24);
  border-radius: 999px;
  background: rgba(20, 26, 38, 0.75);
  color: #C8D2E1;
  font-size: 0.78rem;
  font-weight: 600;
}
.hero-pill-accent { color: #79E5D4; }

.metric-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.9rem;
  margin: 0.5rem 0 0;
}
.metric-card {
  min-width: 0;
  min-height: 124px;
  padding: 1.1rem 1.2rem;
  border: 1px solid var(--app-border);
  border-radius: 18px;
  background: linear-gradient(145deg, rgba(20, 26, 38, 0.98), rgba(17, 23, 35, 0.94));
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.16);
  transition: border-color 160ms ease, transform 160ms ease;
}
.metric-card:hover {
  border-color: rgba(45, 212, 191, 0.48);
  transform: translateY(-2px);
}
.metric-label {
  margin: 0 0 0.75rem;
  color: var(--app-muted);
  font-size: 0.86rem;
  font-weight: 600;
}
.metric-value {
  margin: 0;
  color: var(--app-text);
  font-size: clamp(1rem, 2vw, 1.65rem);
  font-weight: 750;
  letter-spacing: -0.04em;
  line-height: 1.25;
  overflow-wrap: anywhere;
}
.section-heading {
  margin: 1.9rem 0 0.75rem;
  color: var(--app-text);
  font-size: 1.22rem;
  font-weight: 700;
  letter-spacing: -0.025em;
}
.st-key-question_card {
  padding: clamp(1rem, 2.5vw, 1.6rem);
  border: 1px solid var(--app-border);
  border-radius: 22px;
  background: linear-gradient(145deg, rgba(20, 26, 38, 0.98), rgba(16, 22, 34, 0.96));
  box-shadow: 0 18px 50px rgba(0, 0, 0, 0.22);
}
.st-key-question_card textarea {
  min-height: 104px;
  border: 1px solid #303A4F;
  border-radius: 14px;
  background: #0E1420;
  color: var(--app-text);
  font-size: 1rem;
  line-height: 1.55;
  transition: border-color 160ms ease, box-shadow 160ms ease;
}
.st-key-question_card textarea:focus {
  border-color: var(--app-teal);
  box-shadow: 0 0 0 3px rgba(45, 212, 191, 0.14);
}
.st-key-question_card label {
  color: #C8D2E1;
  font-weight: 600;
}
.st-key-sample-0 button, .st-key-sample-1 button, .st-key-sample-2 button,
.st-key-sample-3 button, .st-key-sample-4 button {
  min-height: 2rem;
  padding: 0.28rem 0.72rem;
  border: 1px solid #303A4F;
  border-radius: 999px;
  background: #101725;
  color: #C5D0E0;
  font-size: 0.78rem;
  transition: border-color 160ms ease, color 160ms ease, background 160ms ease,
    transform 160ms ease;
}
.st-key-sample-0 button:hover, .st-key-sample-1 button:hover,
.st-key-sample-2 button:hover, .st-key-sample-3 button:hover,
.st-key-sample-4 button:hover {
  border-color: var(--app-teal);
  background: rgba(45, 212, 191, 0.10);
  color: #8AE9DA;
  transform: translateY(-1px);
}
.st-key-run_analysis button {
  min-height: 3rem;
  border: 0;
  border-radius: 12px;
  background: linear-gradient(100deg, #18B9A7 0%, #4FC8C1 48%, #9274EF 100%);
  box-shadow: 0 8px 26px rgba(45, 212, 191, 0.18);
  color: #07131A;
  font-weight: 750;
  transition: filter 160ms ease, transform 160ms ease, box-shadow 160ms ease;
}
.st-key-run_analysis button:hover {
  filter: brightness(1.08);
  box-shadow: 0 11px 30px rgba(167, 139, 250, 0.22);
  transform: translateY(-1px);
}
.st-key-run_analysis button:focus-visible,
.st-key-sample-0 button:focus-visible, .st-key-sample-1 button:focus-visible,
.st-key-sample-2 button:focus-visible, .st-key-sample-3 button:focus-visible,
.st-key-sample-4 button:focus-visible {
  outline: 2px solid #FFFFFF;
  outline-offset: 3px;
}

.st-key-answer_card {
  padding: clamp(1rem, 2.6vw, 1.65rem);
  border: 1px solid var(--app-border);
  border-radius: 22px;
  background: linear-gradient(150deg, rgba(20, 26, 38, 0.98), rgba(16, 22, 34, 0.98));
  box-shadow: 0 20px 55px rgba(0, 0, 0, 0.22);
}
.st-key-answer_insight {
  margin: 0.4rem 0 1rem;
  padding: 0.25rem 0.9rem;
  border-left: 3px solid var(--app-teal);
  border-radius: 0 12px 12px 0;
  background: linear-gradient(90deg, rgba(45, 212, 191, 0.09), rgba(167, 139, 250, 0.04));
}
.st-key-answer_card [role="tablist"] {
  border-bottom: 1px solid var(--app-border);
}
.st-key-answer_card [role="tab"][aria-selected="true"] {
  color: var(--app-teal);
}
.st-key-answer_card button {
  border: 1px solid rgba(45, 212, 191, 0.35);
  border-radius: 10px;
  background: rgba(45, 212, 191, 0.08);
  color: #83E8D9;
}

.st-key-sidebar_brand {
  padding: 0.9rem 0.85rem;
  border: 1px solid var(--app-border);
  border-radius: 15px;
  background: linear-gradient(145deg, rgba(45, 212, 191, 0.08), rgba(167, 139, 250, 0.08));
}
.st-key-sidebar_history button {
  justify-content: flex-start;
  border: 1px solid transparent;
  border-radius: 10px;
  background: rgba(20, 26, 38, 0.56);
  color: #C5D0E0;
  text-align: left;
}
.st-key-sidebar_history button:hover {
  border-color: var(--app-border);
  background: #171F2E;
}

@media (max-width: 640px) {
  .st-key-hero { margin-bottom: 1.25rem; }
  .hero-title { font-size: clamp(2rem, 11vw, 2.8rem); }
  .hero-subtitle { font-size: 0.94rem; }
  .metric-grid {
    grid-template-columns: 1fr;
    gap: 0.6rem;
  }
  .metric-card {
    min-height: 0;
    padding: 0.9rem 1rem;
  }
  .metric-label {
    margin-bottom: 0.35rem;
  }
  .metric-value {
    font-size: 1.35rem;
  }
  .st-key-question_card, .st-key-answer_card { border-radius: 16px; }
}
</style>
"""


@st.cache_data(ttl="1h")
def get_dashboard_stats() -> tuple[int, float, str]:
    delivered_orders = execute_query(
        "SELECT COUNT(*) AS delivered_orders FROM orders "
        "WHERE order_status = 'delivered'"
    )
    delivered_revenue = execute_query(
        "SELECT SUM(price) AS delivered_revenue FROM sales "
        "WHERE order_status = 'delivered'"
    )
    latest_date = execute_query(AS_OF_DATE_SQL)
    if (
        not delivered_orders.rows
        or not delivered_revenue.rows
        or not latest_date.rows
        or latest_date.rows[0][0] is None
    ):
        raise ValueError("Delivered-order metrics are not available.")
    return (
        int(delivered_orders.rows[0][0]),
        float(delivered_revenue.rows[0][0]),
        str(latest_date.rows[0][0]),
    )


def select_sample(question: str) -> None:
    st.session_state["question_input"] = question


def persist_feedback(log_id: int, key: str) -> None:
    selected = st.session_state.get(key)
    value = None if selected is None else 1 if selected == 1 else -1
    save_feedback(log_id, value)


def _column_label(column: str) -> str:
    labels = {
        "category_english": "Category",
        "customer_state": "Customer state",
        "seller_state": "Seller state",
        "order_date": "Purchase date",
        "order_status": "Order status",
        "review_score": "Review score",
        "month": "Month",
        "period": "Period",
        "revenue": "Revenue (R$)",
        "price": "Item price (R$)",
        "freight_value": "Freight value (R$)",
        "payment_value": "Payment value (R$)",
        "delivered_orders": "Delivered orders",
        "order_count": "Orders",
        "orders": "Orders",
        "average_score": "Average review score",
        "avg_review_score": "Average review score",
    }
    return labels.get(column.casefold(), column.replace("_", " ").strip().title())


def _formatted_number(value: object, *, money: bool = False) -> str:
    if not isinstance(value, Real) or isinstance(value, bool):
        return str(value)
    if money:
        return f"R$ {value:,.2f}"
    if isinstance(value, Integral):
        return f"{int(value):,}"
    if float(value).is_integer():
        return f"{value:,.0f}"
    return f"{value:,.2f}"


def _format_frame(frame: pd.DataFrame):
    formats: dict[str, Any] = {}
    for column in frame.columns:
        if pd.api.types.is_numeric_dtype(frame[column]):
            money = is_money_column(str(column))
            formats[column] = lambda value, money=money: _formatted_number(
                value, money=money
            )
    return frame.style.format(formats)


def _build_plot(result: QueryResult, entry: QueryHistoryEntry) -> go.Figure | None:
    if entry.result is None or not result.rows:
        return None
    plan = choose_chart(entry.result.response, result.columns, result.rows)
    if plan is None:
        return None

    y_label = _column_label(plan.y_column)
    is_money = is_money_column(plan.y_column)
    if plan.kind == "metric":
        value = result.rows[0][result.columns.index(plan.y_column)]
        if not isinstance(value, (int, float)):
            return None
        number: dict[str, Any] = {"valueformat": ",.2f" if is_money else ",.0f"}
        if is_money:
            number["prefix"] = "R$ "
        figure = go.Figure(
            go.Indicator(
                mode="number",
                value=float(value),
                number={**number, "font": {"size": 46, "color": COLORS["teal"]}},
                title={"text": y_label, "font": {"size": 15, "color": COLORS["muted"]}},
            )
        )
        figure.update_layout(height=190)
    else:
        frame = pd.DataFrame(result.rows, columns=pd.Index(result.columns))
        x_label = _column_label(plan.x_column or "")
        if plan.kind == "line":
            figure = px.line(
                frame,
                x=plan.x_column,
                y=plan.y_column,
                labels={plan.x_column: x_label, plan.y_column: y_label},
                markers=True,
            )
            figure.update_traces(
                line={"color": COLORS["teal"], "width": 3},
                marker={"color": COLORS["purple"], "size": 7},
                hovertemplate=(
                    f"%{{x}}<br>{y_label}: R$ %{{y:,.2f}}<extra></extra>"
                    if is_money
                    else f"%{{x}}<br>{y_label}: %{{y:,.0f}}<extra></extra>"
                ),
            )
        else:
            ordered = frame.sort_values(plan.y_column, ascending=True)
            figure = px.bar(
                ordered,
                x=plan.y_column,
                y=plan.x_column,
                orientation="h",
                labels={plan.x_column: x_label, plan.y_column: y_label},
                color_discrete_sequence=[COLORS["teal"]],
            )
            figure.update_traces(
                marker={
                    "color": COLORS["teal"],
                    "line": {"color": COLORS["purple"], "width": 1},
                },
                hovertemplate=f"{x_label}: %{{y}}<br>{y_label}: %{{x:,.2f}}<extra></extra>"
                if is_money
                else f"{x_label}: %{{y}}<br>{y_label}: %{{x:,.0f}}<extra></extra>",
            )
            figure.update_layout(height=max(300, min(620, 86 + 42 * len(ordered))))

    if plan.kind == "bar":
        x_axis_title = y_label
        y_axis_title = _column_label(plan.x_column or "")
    elif plan.kind == "line":
        x_axis_title = _column_label(plan.x_column or "")
        y_axis_title = y_label
    else:
        x_axis_title = None
        y_axis_title = None

    figure.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"family": "Inter, Poppins, sans-serif", "color": COLORS["text"]},
        margin={"l": 8, "r": 18, "t": 28, "b": 12},
        hoverlabel={
            "bgcolor": COLORS["card"],
            "bordercolor": COLORS["border"],
            "font": {"color": COLORS["text"], "family": "Inter, sans-serif"},
        },
        xaxis={
            "gridcolor": "rgba(152,165,184,0.12)",
            "zerolinecolor": "rgba(152,165,184,0.18)",
            "title": {"text": x_axis_title},
            "tickprefix": "R$ " if is_money and plan.kind == "bar" else None,
            "tickformat": ",.0f" if plan.kind == "bar" else None,
        },
        yaxis={
            "gridcolor": "rgba(152,165,184,0.10)",
            "zerolinecolor": "rgba(152,165,184,0.18)",
            "title": {"text": y_axis_title},
            "tickprefix": "R$ " if is_money and plan.kind == "line" else None,
            "tickformat": ",.0f" if plan.kind == "line" else None,
        },
    )
    return figure


def _render_history_entry(entry: QueryHistoryEntry) -> None:
    st.subheader(entry.question)
    st.caption(
        f"{'Completed' if entry.success else 'Not completed'} · "
        f"{entry.latency_ms:,} ms · {entry.retries_used} SQL retries"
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
            with st.container(key="answer_card", border=True):
                with st.container(key="answer_insight"):
                    st.markdown("**Insight**")
                    st.text(
                        build_insight(
                            result.columns,
                            result.rows,
                            entry.result.response.y,
                        )
                    )

                chart_tab, table_tab, sql_tab = st.tabs(
                    [
                        ":material/insights: Chart",
                        ":material/table_chart: Table",
                        ":material/code: SQL",
                    ]
                )
                with chart_tab:
                    if not result.rows:
                        st.info(
                            "No rows matched this question. Try broadening the "
                            "date range or changing the requested measure."
                        )
                    else:
                        figure = _build_plot(result, entry)
                        if figure is None:
                            st.info(
                                "There is not enough numeric and category data "
                                "in these rows to draw a chart."
                            )
                        else:
                            st.plotly_chart(
                                figure,
                                width="stretch",
                                config={"displayModeBar": False, "responsive": True},
                                alt=(
                                    f"{_column_label(entry.result.response.y or 'result')} "
                                    "for the returned data"
                                ),
                                key=f"result-chart-{entry.log_id}",
                            )
                with table_tab:
                    if not result.rows:
                        st.info(
                            "No rows matched this question. Try a broader date "
                            "range or a less restrictive question."
                        )
                    else:
                        frame = pd.DataFrame(result.rows, columns=pd.Index(result.columns))
                        display_frame = frame.rename(
                            columns={column: _column_label(column) for column in frame.columns}
                        )
                        st.dataframe(
                            _format_frame(display_frame),
                            hide_index=True,
                            width="stretch",
                            alt="Query results with readable labels and formatted values",
                        )
                        if result.truncated:
                            st.caption("The display is limited to the first 500 rows.")
                        st.download_button(
                            "Download results as CSV",
                            data=frame.to_csv(index=False).encode("utf-8"),
                            file_name=f"olist-query-{entry.log_id}.csv",
                            mime="text/csv",
                            icon=":material/download:",
                            key=f"download-{entry.log_id}",
                            width="content",
                        )
                with sql_tab:
                    if entry.sql:
                        st.code(entry.sql, language="sql")
                    else:
                        st.caption("No SQL was generated for this question.")

    feedback_key = f"feedback-{entry.log_id}"
    st.feedback(
        "thumbs",
        key=feedback_key,
        on_change=persist_feedback,
        args=(entry.log_id, feedback_key),
    )


st.set_page_config(
    page_title="Text-to-SQL Analytics Assistant",
    page_icon=":material/query_stats:",
    layout="wide",
)

st.html(UI_CSS)
st.session_state.setdefault("query_history", [])
st.session_state.setdefault("selected_query_id", None)
st.session_state.setdefault("session_questions_used", 0)

historical_badge = (
    '<span class="hero-pill hero-pill-accent">● Historical dataset</span>'
    if st.session_state.get("data_source", "Olist demo") == "Olist demo"
    else ""
)
with st.container(key="hero"):
    st.html(
        f"""
        <section>
          <div class="hero-title">Text-to-SQL <span class="hero-gradient">Analytics Assistant</span></div>
          <p class="hero-subtitle">Ask questions in plain English about the demo data or your own CSV, and see the SQL behind every answer.</p>
          <div class="hero-pills">
            {historical_badge}
            <span class="hero-pill">✓ Read-only SQL</span>
            <span class="hero-pill">✓ Validated queries</span>
          </div>
        </section>
        """
    )

data_source = st.radio(
    "Data source",
    ("Olist demo", "Upload a CSV"),
    horizontal=True,
    key="data_source",
)
if data_source == "Upload a CSV":
    from src.upload_ui import render_upload_mode

    render_upload_mode()
    st.stop()

try:
    delivered_orders_count, delivered_revenue_total, as_of_date = get_dashboard_stats()
except (sqlite3.Error, OSError, TimeoutError, ValueError) as error:
    log_exception_details(error)
    st.error(
        "The Olist database could not be opened or restored. Make sure "
        "`data/olist.db.gz` is included and available.",
        title="Database unavailable",
    )
    st.stop()

st.html(
    f"""
    <section class="metric-grid" aria-label="Delivered order statistics">
      <article class="metric-card">
        <p class="metric-label">Delivered orders</p>
        <p class="metric-value">{delivered_orders_count:,}</p>
      </article>
      <article class="metric-card">
        <p class="metric-label">Delivered revenue</p>
        <p class="metric-value">R$ {delivered_revenue_total:,.2f}</p>
      </article>
      <article class="metric-card">
        <p class="metric-label">Latest delivered date</p>
        <p class="metric-value">{as_of_date}</p>
      </article>
    </section>
    """
)
st.caption("Historical Olist data · Purchase date of the latest delivered order")

with st.sidebar:
    with st.container(key="sidebar_brand"):
        st.markdown("### :material/query_stats: Olist analytics")
        st.caption("Ask, explore, understand.")
    st.space("small")
    st.subheader("Session history", icon=":material/history:")
    history: list[QueryHistoryEntry] = st.session_state["query_history"]
    if not history:
        st.caption("Your questions in this browser session will appear here.")
    with st.container(key="sidebar_history"):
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
    st.caption("History and feedback are saved locally.")
    st.caption(
        f"Usage · {st.session_state['session_questions_used']}/"
        f"{SESSION_QUESTION_LIMIT} this session · {DAILY_APP_QUESTION_LIMIT} "
        "per UTC day"
    )

st.subheader("Ask your data")
with st.container(key="question_card", border=True):
    st.caption("Try a suggestion or write a question in your own words.")
    with st.container(key="sample_questions", horizontal=True):
        for index, sample in enumerate(SAMPLE_QUESTIONS):
            st.button(
                sample,
                key=f"sample-{index}",
                width="content",
                size="small",
                on_click=select_sample,
                args=(sample,),
            )

    with st.form("question-form", border=False):
        st.text_area(
            "Question",
            placeholder="For example: Top 5 categories by revenue last month",
            key="question_input",
            height=104,
        )
        submitted = st.form_submit_button(
            "Run analysis",
            type="primary",
            icon=":material/arrow_forward:",
            key="run_analysis",
            width="stretch",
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
        except (sqlite3.Error, OSError) as error:
            log_exception_details(error)
            st.error(
                "The shared question limit could not be checked. No request was "
                "sent to Gemini. Check that data/log.db is writable.",
                title="Question limit unavailable",
            )
        else:
            st.session_state["session_questions_used"] = session_usage
            try:
                with st.spinner("Generating a safe query and exploring your data..."):
                    entry = run_and_log_question(question)
            except (sqlite3.Error, OSError) as error:
                log_exception_details(error)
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
    st.subheader("Your analysis")
    _render_history_entry(selected_entry)
else:
    with st.container(key="empty_state", border=True):
        st.markdown("### :material/auto_awesome: Your next insight starts here")
        st.caption(
            "Ask about sales, products, delivery, or reviews. Your results will "
            "include the checked SQL, a chart, and a downloadable table."
        )

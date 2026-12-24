import json
import logging
import sqlite3
from datetime import date
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src.config import ConfigError
from src.db import QueryResult
from src.llm import GeminiRequestError
from src.pipeline import AS_OF_DATE_SQL, PipelineResult
from src.prompt import ChartType, QueryResponse
from src.ui import (
    DAILY_APP_QUESTION_LIMIT,
    SESSION_QUESTION_LIMIT,
    DailyQuestionLimitError,
    SessionQuestionLimitError,
    build_insight,
    choose_chart,
    friendly_error_message,
    reserve_daily_question,
    reserve_question_slot,
    run_and_log_question,
    save_feedback,
    QueryHistoryEntry,
)


class FakeLLM:
    def __init__(self, responses: list[QueryResponse]) -> None:
        self.responses = responses
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> QueryResponse:
        self.prompts.append(prompt)
        return self.responses.pop(0)


class RateLimitCause(Exception):
    code = 429


def _response(
    sql: str,
    *,
    chart_type: ChartType = "bar",
    x: str | None = "category_english",
    y: str | None = "revenue",
    needs_clarification: bool = False,
    clarification: str | None = None,
) -> QueryResponse:
    return QueryResponse(
        sql=sql,
        explanation="Revenue is the sum of delivered item prices.",
        chart_type=chart_type,
        x=x,
        y=y,
        needs_clarification=needs_clarification,
        clarification=clarification,
    )


def _query_runner(sql: str) -> QueryResult:
    if sql == AS_OF_DATE_SQL:
        return QueryResult(("as_of_date",), (("2018-08-29",),), False)
    return QueryResult(
        ("category_english", "revenue"),
        (("health_beauty", 103524.22), ("watches_gifts", 95164.79)),
        False,
    )


def test_fake_llm_query_is_validated_run_and_logged_with_feedback(
    tmp_path: Path,
) -> None:
    sql = (
        "SELECT category_english, SUM(price) AS revenue FROM sales "
        "GROUP BY category_english ORDER BY revenue DESC LIMIT 2"
    )
    fake = FakeLLM([_response(sql)])
    log_path = tmp_path / "log.db"

    entry = run_and_log_question(
        "Top categories by revenue",
        llm=fake,
        query_runner=_query_runner,
        log_path=log_path,
    )

    assert entry.success
    assert entry.sql == sql
    assert entry.result is not None
    assert entry.result.query_result is not None
    assert entry.retries_used == 0
    assert entry.latency_ms >= 0
    assert "Delivered-order as-of date: 2018-08-29" in fake.prompts[0]

    save_feedback(entry.log_id, 1, log_path=log_path)
    with sqlite3.connect(log_path) as connection:
        row = connection.execute(
            "SELECT question, sql, success, error, latency_ms, retries, feedback "
            "FROM query_log WHERE id = ?",
            (entry.log_id,),
        ).fetchone()
    assert row is not None
    assert row[0] == "Top categories by revenue"
    assert row[1] == sql
    assert row[2:] == (1, None, entry.latency_ms, 0, 1)


def test_fake_llm_retry_records_latest_valid_sql(tmp_path: Path) -> None:
    valid_sql = "SELECT order_status FROM orders LIMIT 2"
    fake = FakeLLM(
        [
            _response("SELECT * FROM sqlite_master"),
            _response(valid_sql, x=None, y=None),
        ]
    )

    entry = run_and_log_question(
        "Show order status",
        llm=fake,
        query_runner=_query_runner,
        log_path=tmp_path / "log.db",
    )

    assert entry.success
    assert entry.retries_used == 1
    assert entry.sql == valid_sql
    assert "Failure: SQLValidationError" in fake.prompts[1]


def test_failed_fake_query_logs_error_and_two_retry_limit(tmp_path: Path) -> None:
    invalid_sql = "SELECT * FROM sqlite_master"
    fake = FakeLLM(
        [
            _response(invalid_sql),
            _response(invalid_sql),
            _response(invalid_sql),
        ]
    )
    log_path = tmp_path / "log.db"

    entry = run_and_log_question(
        "Show internal tables",
        llm=fake,
        query_runner=_query_runner,
        log_path=log_path,
    )

    assert not entry.success
    assert entry.retries_used == 2
    assert entry.sql == invalid_sql
    assert entry.error is not None
    assert entry.friendly_error is not None
    with sqlite3.connect(log_path) as connection:
        row = connection.execute(
            "SELECT success, error, latency_ms, retries, feedback "
            "FROM query_log WHERE id = ?",
            (entry.log_id,),
        ).fetchone()
    assert row is not None
    assert row[0] == 0
    assert "QueryPipelineError" in row[1]
    assert row[2] == entry.latency_ms
    assert row[3:] == (2, None)


def test_query_failure_logs_sanitized_traceback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_key = "synthetic-test-api-key"
    monkeypatch.setenv("LLM_API_KEY", fake_key)

    def fail_config() -> None:
        raise OSError(f"Could not load config with api_key={fake_key}")

    monkeypatch.setattr("src.ui.load_config", fail_config)
    with caplog.at_level(logging.ERROR, logger="src.ui"):
        entry = run_and_log_question(
            f"Safe test question {fake_key}",
            log_path=tmp_path / "log.db",
        )

    assert not entry.success
    assert entry.error is not None
    assert fake_key not in entry.question
    assert "[REDACTED]" in entry.question
    assert "OSError" in caplog.text
    assert "Traceback" in caplog.text
    assert "[REDACTED]" in caplog.text
    assert fake_key not in caplog.text
    assert fake_key not in entry.error


def test_app_wide_daily_quota_is_shared_and_resets_by_utc_date(
    tmp_path: Path,
) -> None:
    log_path = tmp_path / "log.db"
    first_day = date(2026, 12, 24)

    assert reserve_daily_question(
        log_path=log_path,
        limit=2,
        usage_date=first_day,
    ) == 1
    assert reserve_daily_question(
        log_path=log_path,
        limit=2,
        usage_date=first_day,
    ) == 2
    with pytest.raises(DailyQuestionLimitError) as error:
        reserve_daily_question(
            log_path=log_path,
            limit=2,
            usage_date=first_day,
        )
    assert (error.value.limit, error.value.used) == (2, 2)

    assert reserve_daily_question(
        log_path=log_path,
        limit=2,
        usage_date=date(2026, 12, 25),
    ) == 1


def test_session_quota_blocks_before_reserving_the_app_wide_slot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_if_reserved(**kwargs: object) -> int:
        raise AssertionError("A daily slot must not be reserved after the session cap.")

    monkeypatch.setattr("src.ui.reserve_daily_question", fail_if_reserved)

    with pytest.raises(SessionQuestionLimitError) as error:
        reserve_question_slot(
            SESSION_QUESTION_LIMIT,
            log_path=tmp_path / "log.db",
        )

    assert error.value.limit == SESSION_QUESTION_LIMIT
    assert DAILY_APP_QUESTION_LIMIT == 30


def test_question_slot_reserves_before_attempt_execution(tmp_path: Path) -> None:
    next_session_count, daily_count = reserve_question_slot(
        SESSION_QUESTION_LIMIT - 1,
        log_path=tmp_path / "log.db",
        usage_date=date(2026, 12, 24),
    )

    assert next_session_count == SESSION_QUESTION_LIMIT
    assert daily_count == 1


def test_empty_result_insight_has_two_sentences_and_chart_is_omitted() -> None:
    response = _response("SELECT category_english FROM sales LIMIT 1")
    insight = build_insight(("category_english",), ())

    assert insight == (
        "The query returned no rows. "
        "Try a broader date range or a less restrictive question."
    )
    assert choose_chart(response, ("category_english",), ()) is None


def test_insight_summarizes_only_returned_rows() -> None:
    insight = build_insight(
        ("category_english", "revenue"),
        (
            ("health_beauty", 103524.22),
            ("watches_gifts", 95164.79),
            ("bed_bath_table", 89000.0),
            ("sports_leisure", 82000.0),
            ("computers_accessories", 75000.0),
        ),
        "revenue",
    )

    assert insight == (
        "Health beauty had the highest revenue, R$ 103,524.22, "
        "among the 5 results. "
        "This summary uses only the returned rows."
    )


def test_insight_formats_non_money_metrics_without_currency() -> None:
    insight = build_insight(
        ("customer_state", "delivered_orders"),
        (("SP", 1234), ("RJ", 980)),
        "delivered_orders",
    )

    assert insight == (
        "SP had the highest delivered order count, 1,234, among the 2 results. "
        "This summary uses only the returned rows."
    )
    assert "R$" not in insight


def test_chart_selection_uses_metric_for_single_numeric_row() -> None:
    response = _response("SELECT COUNT(*) AS order_count FROM orders", x=None, y="order_count")

    plan = choose_chart(response, ("order_count",), ((123,),))

    assert plan is not None
    assert plan.kind == "metric"
    assert plan.y_column == "order_count"


@pytest.mark.parametrize(
    ("columns", "rows", "x"),
    [
        (("month", "revenue"), (("2018-01", 100), ("2018-02", 120)), "month"),
        (("period", "revenue"), (("2018-01", 100), ("2018-02", 120)), "period"),
        (("label", "revenue"), (("2018-01-01", 100), ("2018-02-01", 120)), "label"),
    ],
)
def test_temporal_results_use_line_chart_even_when_model_requests_bar(
    columns: tuple[str, ...],
    rows: tuple[tuple[object, ...], ...],
    x: str,
) -> None:
    response = _response("SELECT 1", chart_type="bar", x=x, y="revenue")

    plan = choose_chart(response, columns, rows)

    assert plan is not None
    assert plan.kind == "line"


def test_friendly_messages_cover_missing_key_and_api_limit() -> None:
    missing_key = friendly_error_message(
        ConfigError("Set LLM_API_KEY in .env.")
    )
    api_limit_error = GeminiRequestError("Request failed.")
    api_limit_error.__cause__ = RateLimitCause("quota exceeded")

    assert "API key" in missing_key
    assert "private" in missing_key
    assert "limit" in friendly_error_message(api_limit_error)


def test_streamlit_page_shows_date_and_sample_questions() -> None:
    project_root = Path(__file__).resolve().parents[1]
    app_test = AppTest.from_file(str(project_root / "app.py")).run(timeout=20)

    assert not app_test.exception
    assert len(
        [
            button
            for button in app_test.button
            if (button.key or "").startswith("sample-")
        ]
    ) == 5
    assert any("2018-08-29" in element.value for element in app_test.html)
    assert any("0/10 this session" in caption.value for caption in app_test.caption)

    sample_button = app_test.button(key="sample-0")
    sample_button.click().run()
    assert app_test.text_area(key="question_input").value == (
        "Top 5 categories by revenue last month"
    )
    assert not app_test.exception


def test_streamlit_renders_fake_answer_table_chart_and_sql() -> None:
    project_root = Path(__file__).resolve().parents[1]
    query_result = QueryResult(
        ("category_english", "revenue"),
        (("health_beauty", 103524.22), ("watches_gifts", 95164.79)),
        False,
    )
    pipeline_result = PipelineResult(
        _response(
            "SELECT category_english, SUM(price) AS revenue FROM sales "
            "GROUP BY category_english ORDER BY revenue DESC LIMIT 2"
        ),
        query_result,
        0,
    )
    entry = QueryHistoryEntry(
        log_id=1,
        question="Top categories by revenue",
        sql=pipeline_result.response.sql,
        result=pipeline_result,
        success=True,
        error=None,
        friendly_error=None,
        latency_ms=35,
        retries_used=0,
    )
    app_test = AppTest.from_file(str(project_root / "app.py"))
    app_test.session_state["query_history"] = [entry]
    app_test.session_state["selected_query_id"] = 1
    app_test.run(timeout=20)

    assert not app_test.exception
    assert any(
        "Health beauty had the highest revenue, R$ 103,524.22, among the 2 results."
        in element.value
        for element in app_test.text
    )
    assert len(app_test.dataframe) == 1
    assert len(app_test.get("plotly_chart")) == 1
    chart_spec = json.loads(app_test.get("plotly_chart")[0].proto.spec)
    assert chart_spec["data"][0]["marker"]["color"] == "#2DD4BF"
    assert chart_spec["layout"]["paper_bgcolor"] == "rgba(0,0,0,0)"
    assert chart_spec["layout"]["xaxis"]["title"]["text"] == "Revenue (R$)"
    assert chart_spec["layout"]["yaxis"]["title"]["text"] == "Category"
    assert [tab.label for tab in app_test.tabs] == [
        ":material/insights: Chart",
        ":material/table_chart: Table",
        ":material/code: SQL",
    ]
    assert len(app_test.download_button) == 1
    assert len(app_test.code) == 1


def test_streamlit_page_shows_database_derived_stat_cards() -> None:
    project_root = Path(__file__).resolve().parents[1]
    app_test = AppTest.from_file(str(project_root / "app.py")).run(timeout=20)

    assert not app_test.exception
    html_content = "\n".join(element.value for element in app_test.html)
    assert "Text-to-SQL" in html_content
    assert "Historical dataset" in html_content
    assert "Delivered orders" in html_content
    assert "96,478" in html_content
    assert "Delivered revenue" in html_content
    assert "R$ 13,221,498.11" in html_content
    assert "Latest delivered date" in html_content
    assert "2018-08-29" in html_content


def test_streamlit_can_open_csv_mode_with_privacy_notice() -> None:
    project_root = Path(__file__).resolve().parents[1]
    app_test = AppTest.from_file(str(project_root / "app.py")).run(timeout=20)

    mode_switches = [
        radio for radio in app_test.radio if radio.label == "Data source"
    ]
    assert len(mode_switches) == 1
    mode_switches[0].set_value("Upload a CSV").run(timeout=20)

    assert not app_test.exception
    assert any("never sent to Gemini" in item.value for item in app_test.warning)
    assert len(app_test.get("file_uploader")) == 1
    html_content = "\n".join(element.value for element in app_test.html)
    assert "Text-to-SQL" in html_content
    assert (
        "Ask questions in plain English about the demo data or your own CSV, "
        "and see the SQL behind every answer."
    ) in html_content
    assert "Historical dataset" not in html_content
    assert not any("Olist analytics" in item.value for item in app_test.markdown)
    assert "Delivered orders" not in html_content


def test_data_source_selector_appears_after_the_shared_hero() -> None:
    project_root = Path(__file__).resolve().parents[1]
    app_test = AppTest.from_file(str(project_root / "app.py")).run(timeout=20)

    children = list(app_test.main.children.values())
    selector_index = next(
        index for index, element in enumerate(children) if element.type == "radio"
    )
    hero_index = next(
        index
        for index, element in enumerate(children)
        if element.type == "flex_container"
        and any(child.type == "html" for child in element.children.values())
    )

    assert hero_index < selector_index

import sqlite3
from pathlib import Path

import pytest
from streamlit.errors import StreamlitSecretNotFoundError

from src.config import ConfigError, Settings, load_config
from src.db import QueryResult
from src.llm import GeminiLLM, GeminiResponseError
from src.pipeline import (
    AS_OF_DATE_SQL,
    QueryPipelineError,
    run_question,
)
from src.prompt import EXAMPLE_PAIRS, QueryResponse, build_prompt
from src.validator import SQLValidationError


TOP_CATEGORIES_SQL = (
    "SELECT category_english, SUM(price) AS revenue FROM sales "
    "WHERE order_status = 'delivered' "
    "AND order_date >= '2018-07-01' AND order_date < '2018-08-01' "
    "GROUP BY category_english ORDER BY revenue DESC LIMIT 5"
)


def _response(
    sql: str,
    *,
    needs_clarification: bool = False,
    clarification: str | None = None,
) -> QueryResponse:
    return QueryResponse(
        sql=sql,
        explanation="Revenue is the sum of delivered item prices.",
        chart_type="bar",
        x="category_english",
        y="revenue",
        needs_clarification=needs_clarification,
        clarification=clarification,
    )


class FakeLLM:
    def __init__(self, responses: list[QueryResponse]) -> None:
        self.responses = responses
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> QueryResponse:
        self.prompts.append(prompt)
        return self.responses.pop(0)


def test_prompt_has_schema_business_rules_date_and_eight_examples() -> None:
    prompt = build_prompt("Top categories", "2018-08-29")

    assert len(EXAMPLE_PAIRS) == 8
    assert "Delivered-order as-of date: 2018-08-29" in prompt
    assert "2018-07-01 inclusive through 2018-08-01 exclusive" in prompt
    assert "order_items.order_id -> orders.order_id" in prompt
    assert "order_payments" in prompt
    assert prompt.count("Question:") == 8


def test_response_model_requires_clarification_or_sql() -> None:
    expected_fields = {
        "sql",
        "explanation",
        "chart_type",
        "x",
        "y",
        "needs_clarification",
        "clarification",
    }
    response_schema = QueryResponse.model_json_schema()
    assert set(response_schema["properties"]) == expected_fields
    assert set(response_schema["required"]) == expected_fields

    with pytest.raises(ValueError, match="must include a question"):
        _response("", needs_clarification=True)
    with pytest.raises(ValueError, match="must include SQL"):
        _response("")


def test_fake_llm_runs_real_question_through_database_pipeline() -> None:
    fake_llm = FakeLLM([_response(TOP_CATEGORIES_SQL)])

    result = run_question(
        "Top 5 categories by revenue last month",
        llm=fake_llm,
    )

    assert result.query_result is not None
    assert result.query_result.columns == ("category_english", "revenue")
    assert len(result.query_result.rows) == 5
    assert result.retries_used == 0
    assert "Delivered-order as-of date: 2018-08-29" in fake_llm.prompts[0]


def test_pipeline_retries_invalid_sql_and_validates_replacement() -> None:
    fake_llm = FakeLLM(
        [
            _response("SELECT * FROM sqlite_master"),
            _response("SELECT order_status FROM orders LIMIT 1"),
        ]
    )
    executions: list[str] = []

    def query_runner(sql: str) -> QueryResult:
        executions.append(sql)
        return QueryResult(("order_status",), (("delivered",),), False)

    result = run_question(
        "Order status",
        llm=fake_llm,
        query_runner=query_runner,
        as_of_date="2018-08-29",
    )

    assert result.retries_used == 1
    assert len(fake_llm.prompts) == 2
    assert len(executions) == 1
    assert "Failure: SQLValidationError" in fake_llm.prompts[1]


def test_pipeline_retries_database_error_at_most_twice() -> None:
    fake_llm = FakeLLM(
        [
            _response("SELECT order_status FROM orders LIMIT 1"),
            _response("SELECT order_status FROM orders LIMIT 1"),
            _response("SELECT order_status FROM orders LIMIT 1"),
        ]
    )
    attempts = 0

    def query_runner(sql: str) -> QueryResult:
        nonlocal attempts
        attempts += 1
        raise sqlite3.OperationalError("temporary query failure")

    with pytest.raises(QueryPipelineError, match="after 3 attempt"):
        run_question(
            "Order status",
            llm=fake_llm,
            query_runner=query_runner,
            as_of_date="2018-08-29",
        )

    assert len(fake_llm.prompts) == 3
    assert attempts == 3


def test_pipeline_passes_as_of_lookup_through_query_runner() -> None:
    fake_llm = FakeLLM([_response("SELECT order_status FROM orders LIMIT 1")])
    queries: list[str] = []

    def query_runner(sql: str) -> QueryResult:
        queries.append(sql)
        if sql == AS_OF_DATE_SQL:
            return QueryResult(("as_of_date",), (("2018-08-29",),), False)
        return QueryResult(("order_status",), (("delivered",),), False)

    run_question("Order status", llm=fake_llm, query_runner=query_runner)

    assert queries == [
        AS_OF_DATE_SQL,
        "SELECT order_status FROM orders LIMIT 1",
    ]
    assert "Delivered-order as-of date: 2018-08-29" in fake_llm.prompts[0]


def test_clarification_does_not_execute_generated_sql() -> None:
    fake_llm = FakeLLM(
        [_response("", needs_clarification=True, clarification="Which date range?")]
    )
    ran_queries = False

    def query_runner(sql: str) -> QueryResult:
        nonlocal ran_queries
        ran_queries = True
        return QueryResult(("as_of_date",), (("2018-08-29",),), False)

    result = run_question(
        "Show me a useful metric",
        llm=fake_llm,
        query_runner=query_runner,
        as_of_date="2018-08-29",
    )

    assert result.query_result is None
    assert result.response.clarification == "Which date range?"
    assert not ran_queries


def test_pipeline_never_allows_more_than_two_retries() -> None:
    with pytest.raises(ValueError, match="between 0 and 2"):
        run_question("Any question", llm=FakeLLM([]), max_retries=3)


def test_config_reads_project_style_env_without_exposing_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LLM_PROVIDER=gemini\n"
        "LLM_MODEL=gemini-3.8-flash\n"
        "LLM_API_KEY=test-secret-value\n",
        encoding="utf-8",
    )
    for name in ("LLM_PROVIDER", "LLM_MODEL", "LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("src.config._load_streamlit_secrets", lambda: None)

    settings = load_config(env_file)

    assert settings.llm_provider == "gemini"
    assert settings.llm_model == "gemini-3.8-flash"
    assert "test-secret-value" not in repr(settings)


def test_config_prefers_streamlit_secrets_without_exposing_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "wrong")
    monkeypatch.setenv("LLM_MODEL", "environment-model")
    monkeypatch.setenv("LLM_API_KEY", "environment-secret")
    monkeypatch.setattr(
        "src.config._load_streamlit_secrets",
        lambda: {
            "LLM_PROVIDER": "gemini",
            "LLM_MODEL": "cloud-model",
            "LLM_API_KEY": "cloud-secret",
        },
    )

    settings = load_config(tmp_path / "missing.env")

    assert settings.llm_provider == "gemini"
    assert settings.llm_model == "cloud-model"
    assert "cloud-secret" not in repr(settings)


def test_config_falls_back_to_env_when_secrets_mapping_is_lazy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class MissingSecrets:
        def get(self, name: str) -> None:
            raise StreamlitSecretNotFoundError(
                "No secrets found. Valid paths for a secrets.toml file."
            )

    monkeypatch.setattr("src.config._load_streamlit_secrets", lambda: MissingSecrets())
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_API_KEY", "test-only-key")

    settings = load_config(tmp_path / "missing.env")

    assert settings.llm_provider == "gemini"
    assert settings.llm_model == "test-model"
    assert "test-only-key" not in repr(settings)


def test_config_rejects_non_string_streamlit_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "src.config._load_streamlit_secrets",
        lambda: {
            "LLM_PROVIDER": "gemini",
            "LLM_MODEL": "cloud-model",
            "LLM_API_KEY": 123,
        },
    )

    with pytest.raises(ConfigError, match="must be a string"):
        load_config(tmp_path / "missing.env")


class _FakeResponse:
    def __init__(self, output_text: str) -> None:
        self.output_text = output_text


class _FakeInteractions:
    def __init__(self, output_text: str) -> None:
        self.output_text = output_text
        self.request: dict[str, object] | None = None

    def create(
        self,
        *,
        model: str,
        input: str,
        response_format: dict[str, object],
    ) -> _FakeResponse:
        self.request = {
            "model": model,
            "input": input,
            "response_format": response_format,
        }
        return _FakeResponse(self.output_text)


class _FakeGeminiClient:
    def __init__(self, output_text: str) -> None:
        self.interactions = _FakeInteractions(output_text)


def test_gemini_client_uses_pydantic_structured_output_without_network() -> None:
    output = _response("SELECT order_status FROM orders LIMIT 1").model_dump_json()
    interactions = _FakeGeminiClient(output)
    settings = Settings(
        llm_provider="gemini",
        llm_model="gemini-3.8-flash",
        llm_api_key="test-secret-value",
    )
    llm = GeminiLLM(settings=settings, client=interactions)

    response = llm.generate("Return a test query.")

    assert response.sql == "SELECT order_status FROM orders LIMIT 1"
    assert interactions.interactions.request is not None
    assert interactions.interactions.request["model"] == "gemini-3.8-flash"
    response_format = interactions.interactions.request["response_format"]
    assert isinstance(response_format, dict)
    assert response_format["mime_type"] == "application/json"


def test_gemini_rejects_malformed_structured_output_without_echoing_it() -> None:
    interactions = _FakeGeminiClient('{"sql":"bad"}')
    settings = Settings("gemini", "gemini-3.8-flash", "test-secret-value")
    llm = GeminiLLM(settings=settings, client=interactions)

    with pytest.raises(GeminiResponseError, match="did not match"):
        llm.generate("Return a test query.")

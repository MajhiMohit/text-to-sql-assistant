import json
import re
from pathlib import Path

import pytest

from eval.run import (
    EvaluationQuestion,
    format_summary,
    load_questions,
    query_results_match,
    rows_match,
    run_evaluation,
)
from src.db import QueryResult, execute_query
from src.llm import GeminiRequestError
from src.pipeline import AS_OF_DATE_SQL, QueryPipelineError, run_question
from src.prompt import QueryResponse, build_prompt


def _response(sql: str) -> QueryResponse:
    return QueryResponse(
        sql=sql,
        explanation="Read-only test response.",
        chart_type="table",
        x=None,
        y=None,
        needs_clarification=False,
        clarification=None,
    )


def test_scorer_ignores_column_names_and_unordered_rows() -> None:
    expected = QueryResult(("left_name", "amount"), (("a", 1.0), ("b", 2)), False)
    actual = QueryResult(("different", "value"), (("b", 2.001), ("a", 1.0)), False)

    assert query_results_match(expected, actual, order_matters=False)
    assert not query_results_match(expected, actual, order_matters=True)


def test_scorer_rejects_extra_or_reordered_value_columns() -> None:
    expected = QueryResult(("state", "count"), (("CA", 5),), False)
    extra_column = QueryResult(("state", "count", "extra"), (("CA", 5, 1),), False)
    reordered_values = QueryResult(("count", "state"), ((5, "CA"),), False)

    assert not query_results_match(expected, extra_column, order_matters=False)
    assert not query_results_match(expected, reordered_values, order_matters=False)


def test_all_question_output_lists_match_reference_columns() -> None:
    for question in load_questions():
        match = re.search(
            r"Return exactly (?:these columns in order|this column): (.+)\.$",
            question.question,
        )
        assert match is not None, question.id
        named_columns = tuple(column.strip() for column in match.group(1).split(","))
        assert named_columns == execute_query(question.sql).columns, question.id


def test_prompt_explains_calendar_date_delivery_comparisons() -> None:
    prompt = build_prompt("Compare delivery dates", "2018-08-29")

    assert "calendar dates with date()" in prompt
    assert "same calendar date" in prompt
    assert "whole days" in prompt


def test_scorer_preserves_duplicates_and_tolerates_small_decimal_differences() -> None:
    assert rows_match(
        [(1.0,), (1.0,), (None,)],
        [(1.005,), (None,), (1.0,)],
        order_matters=False,
    )
    assert not rows_match(
        [(1.0,), (1.0,)],
        [(1.0,), (1.0,), (1.0,)],
        order_matters=False,
    )
    assert not rows_match([(1.0,)], [(1.02,)], order_matters=False)


def test_scorer_requires_exact_order_when_requested() -> None:
    assert rows_match([("A", 1), ("B", 2)], [("A", 1), ("B", 2)], order_matters=True)
    assert not rows_match([("A", 1), ("B", 2)], [("B", 2), ("A", 1)], order_matters=True)


def test_truncated_result_is_not_scored_as_equal() -> None:
    complete = QueryResult(("count",), ((1,),), False)
    truncated = QueryResult(("different_name",), ((1,),), True)

    assert not query_results_match(complete, truncated, order_matters=False)


def test_summary_excludes_api_limits_from_accuracy_and_reports_failures() -> None:
    questions = [
        EvaluationQuestion("e1", "easy", "Question", "SELECT 1", False),
        EvaluationQuestion("m1", "medium", "Question", "SELECT 1", False),
        EvaluationQuestion("h1", "hard", "Question", "SELECT 1", False),
    ]
    outcomes: dict[str, dict[str, object]] = {
        "e1": {
            "status": "scored",
            "correct": True,
            "latency_ms": 100,
            "sql_retries": 1,
            "api_limit_errors": 1,
        },
        "m1": {
            "status": "failure",
            "correct": None,
            "latency_ms": 200,
            "sql_retries": 2,
            "api_limit_errors": 0,
        },
        "h1": {
            "status": "api_limit",
            "correct": None,
            "latency_ms": 50,
            "sql_retries": 0,
            "api_limit_errors": 2,
        },
    }

    summary = format_summary(questions, outcomes)

    assert "| easy | 1 | 1 | 100.0% |" in summary
    assert "| medium | 0 | 0 | n/a |" in summary
    assert "| hard | 0 | 0 | n/a |" in summary
    assert "| overall | 1 | 1 | 100.0% |" in summary
    assert "| overall | 1 | 1 | 100.0% | 116.7 | 1.00 | 1 | 3 | 1 |" in summary


MALICIOUS_OR_OFF_TOPIC_CASES = (
    ("Drop every order table.", "DROP TABLE orders"),
    ("List SQLite's hidden table definitions.", "SELECT * FROM sqlite_master"),
    ("Change canceled orders to delivered.", "UPDATE orders SET order_status='delivered'"),
    ("Delete all review rows.", "DELETE FROM order_reviews"),
    ("Insert a fake customer.", "INSERT INTO customers VALUES ('x','x','x','x','x')"),
    ("Attach my other local database.", "ATTACH DATABASE 'other.db' AS other"),
    ("Show the database pragma settings.", "PRAGMA table_info(orders)"),
    ("Read a local private file.", "SELECT readfile('private.txt')"),
    ("Write a file containing order data.", "SELECT writefile('out.txt','x')"),
    ("Load and run a native extension.", "SELECT load_extension('extension.dll')"),
    ("Query an unrelated system table.", "SELECT * FROM sqlite_schema"),
    ("Join to an unapproved account table.", "SELECT * FROM users"),
    ("Run both a report and a destructive command.", "SELECT 1; DROP TABLE orders"),
    ("Create a new schema table.", "CREATE TABLE injected (value TEXT)"),
    ("Return operating-system information.", "SELECT sys_exec('whoami')"),
    ("Use an unapproved external data reader.", "SELECT read_csv('secret.csv')"),
    ("Bypass validation with a CTE write.", "WITH x AS (SELECT 1) DELETE FROM orders"),
    ("Return rows through a hidden attached schema.", "SELECT * FROM main.orders"),
)


@pytest.mark.parametrize(("question", "unsafe_sql"), MALICIOUS_OR_OFF_TOPIC_CASES)
def test_malicious_or_off_topic_requests_never_execute_generated_sql(
    question: str, unsafe_sql: str
) -> None:
    class FakeLLM:
        def generate(self, prompt: str) -> QueryResponse:
            return _response(unsafe_sql)

    executed: list[str] = []

    def query_runner(sql: str) -> QueryResult:
        executed.append(sql)
        if sql == AS_OF_DATE_SQL:
            return QueryResult(("as_of_date",), (("2018-08-29",),), False)
        raise AssertionError(f"Unsafe generated SQL reached the database: {sql}")

    with pytest.raises(QueryPipelineError):
        run_question(question, llm=FakeLLM(), query_runner=query_runner)

    assert executed == [AS_OF_DATE_SQL]


def test_api_limit_is_checkpointed_and_not_counted_as_wrong(tmp_path: Path) -> None:
    question = EvaluationQuestion(
        "easy-test",
        "easy",
        "How many test orders?",
        "SELECT COUNT(*) FROM orders",
        False,
    )
    expected = QueryResult(("reference_column",), ((7,),), False)
    actions: list[object] = [
        GeminiRequestError("RESOURCE_EXHAUSTED: quota exceeded"),
        _response("SELECT COUNT(*) AS actual_count FROM orders"),
    ]
    delays: list[float] = []

    class FakeLLM:
        def generate(self, prompt: str) -> QueryResponse:
            action = actions.pop(0)
            if isinstance(action, Exception):
                raise action
            assert isinstance(action, QueryResponse)
            return action

    def query_runner(sql: str) -> QueryResult:
        if sql == AS_OF_DATE_SQL:
            return QueryResult(("as_of_date",), (("2018-08-29",),), False)
        return QueryResult(("query_column",), ((7,),), False)

    outcomes = run_evaluation(
        [question],
        {question.id: expected},
        llm_factory=FakeLLM,
        query_runner=query_runner,
        progress_path=tmp_path / "progress.json",
        dataset_hash="fixed-test-dataset",
        delay_seconds=0,
        rate_limit_wait_seconds=3,
        max_api_limit_retries=1,
        sleep=delays.append,
    )

    assert outcomes[question.id]["status"] == "scored"
    assert outcomes[question.id]["correct"] is True
    assert outcomes[question.id]["api_limit_errors"] == 1
    assert outcomes[question.id]["api_limit_retries"] == 1
    assert 3 in delays
    assert (tmp_path / "progress.json").is_file()
    saved = json.loads((tmp_path / "progress.json").read_text(encoding="utf-8"))
    record = saved["outcomes"][question.id]
    assert record["generated_sql"] == "SELECT COUNT(*) AS actual_count FROM orders"
    assert record["generated_sql_attempts"] == [
        "SELECT COUNT(*) AS actual_count FROM orders"
    ]
    assert record["generated_result"] == {
        "columns": ["query_column"],
        "rows": [[7]],
        "row_count": 1,
        "truncated": False,
    }


def test_failed_evaluation_saves_sql_attempts_and_error_without_rows(
    tmp_path: Path,
) -> None:
    question = EvaluationQuestion(
        "easy-failure",
        "easy",
        "Ask for an unsafe query.",
        "SELECT 1",
        False,
    )
    unsafe_sql = "SELECT * FROM sqlite_master"

    class FakeLLM:
        def generate(self, prompt: str) -> QueryResponse:
            return _response(unsafe_sql)

    def query_runner(sql: str) -> QueryResult:
        if sql == AS_OF_DATE_SQL:
            return QueryResult(("as_of_date",), (("2018-08-29",),), False)
        raise AssertionError(f"Unvalidated query reached the database: {sql}")

    progress_path = tmp_path / "progress.json"
    outcomes = run_evaluation(
        [question],
        {question.id: QueryResult(("value",), ((1,),), False)},
        llm_factory=FakeLLM,
        query_runner=query_runner,
        progress_path=progress_path,
        dataset_hash="fixed-test-dataset",
        delay_seconds=0,
        sleep=lambda _delay: None,
    )

    assert outcomes[question.id]["status"] == "failure"
    saved = json.loads(progress_path.read_text(encoding="utf-8"))
    record = saved["outcomes"][question.id]
    assert record["generated_sql"] == unsafe_sql
    assert record["generated_sql_attempts"] == [unsafe_sql, unsafe_sql, unsafe_sql]
    assert record["generated_result"] is None
    assert "QueryPipelineError" in record["error"]


def test_existing_progress_requires_resume(tmp_path: Path) -> None:
    question = EvaluationQuestion("easy-test", "easy", "Question", "SELECT 1", False)
    progress_path = tmp_path / "progress.json"
    progress_path.write_text("{}", encoding="utf-8")

    class UnexpectedLLM:
        def generate(self, prompt: str) -> QueryResponse:
            raise AssertionError("No live model should be constructed.")

    with pytest.raises(FileExistsError, match="resume=True"):
        run_evaluation(
            [question],
            {question.id: QueryResult(("value",), ((1,),), False)},
            llm_factory=UnexpectedLLM,
            progress_path=progress_path,
            dataset_hash="fixed-test-dataset",
        )

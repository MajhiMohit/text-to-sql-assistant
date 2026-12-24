"""Offline reference review and opt-in live evaluation."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol, Sequence

import yaml

from src.config import load_config
from src.db import QueryResult, execute_query
from src.llm import GeminiLLM, GeminiRequestError
from src.pipeline import QueryPipelineError, run_question
from src.prompt import QueryResponse


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_QUESTIONS_FILE = PROJECT_ROOT / "eval" / "questions.yaml"
DEFAULT_REVIEW_FILE = PROJECT_ROOT / "eval" / "review.md"
DEFAULT_PROGRESS_FILE = PROJECT_ROOT / "data" / "eval-progress.json"
DEFAULT_RESULTS_FILE = PROJECT_ROOT / "eval" / "results.md"
EXPECTED_COUNTS = {"easy": 15, "medium": 20, "hard": 15}
NUMERIC_REL_TOLERANCE = 0.0001
NUMERIC_ABS_TOLERANCE = 0.01


class ResponseGenerator(Protocol):
    def generate(self, prompt: str) -> QueryResponse: ...


@dataclass(frozen=True)
class EvaluationQuestion:
    id: str
    difficulty: str
    question: str
    sql: str
    order_matters: bool


class _CountingLLM:
    def __init__(self, generator: ResponseGenerator) -> None:
        self.generator = generator
        self.calls = 0
        self.responses: list[QueryResponse] = []

    def generate(self, prompt: str) -> QueryResponse:
        self.calls += 1
        response = self.generator.generate(prompt)
        self.responses.append(response)
        return response

    @property
    def latest_sql(self) -> str:
        return self.responses[-1].sql if self.responses else ""


def load_questions(path: Path = DEFAULT_QUESTIONS_FILE) -> list[EvaluationQuestion]:
    """Load and validate the fixed evaluation dataset and its difficulty balance."""
    with Path(path).open("r", encoding="utf-8") as file:
        document = yaml.safe_load(file)
    if not isinstance(document, dict) or not isinstance(document.get("questions"), list):
        raise ValueError("Evaluation YAML must contain a 'questions' list.")

    questions: list[EvaluationQuestion] = []
    seen_ids: set[str] = set()
    for item in document["questions"]:
        if not isinstance(item, dict):
            raise ValueError("Each evaluation question must be a mapping.")
        question = EvaluationQuestion(
            id=item.get("id", ""),
            difficulty=item.get("difficulty", ""),
            question=item.get("question", ""),
            sql=item.get("sql", ""),
            order_matters=item.get("order_matters"),
        )
        if not all(
            isinstance(value, str) and value.strip()
            for value in (
                question.id,
                question.difficulty,
                question.question,
                question.sql,
            )
        ):
            raise ValueError("Each question needs non-empty id, difficulty, question, and sql.")
        if question.difficulty not in EXPECTED_COUNTS:
            raise ValueError(f"Unsupported difficulty for question {question.id}.")
        if type(question.order_matters) is not bool:
            raise ValueError(f"Question {question.id} needs a boolean order_matters value.")
        if question.id in seen_ids:
            raise ValueError(f"Duplicate evaluation question id: {question.id}.")
        seen_ids.add(question.id)
        questions.append(question)

    actual_counts = {
        level: sum(question.difficulty == level for question in questions)
        for level in EXPECTED_COUNTS
    }
    if actual_counts != EXPECTED_COUNTS:
        raise ValueError(
            f"Expected difficulty counts {EXPECTED_COUNTS}, got {actual_counts}."
        )
    return questions


def _cell_matches(expected: object, actual: object) -> bool:
    if expected is None or actual is None:
        return expected is actual
    if (
        isinstance(expected, (int, float))
        and not isinstance(expected, bool)
        and isinstance(actual, (int, float))
        and not isinstance(actual, bool)
    ):
        return math.isclose(
            float(expected),
            float(actual),
            rel_tol=NUMERIC_REL_TOLERANCE,
            abs_tol=NUMERIC_ABS_TOLERANCE,
        )
    return type(expected) is type(actual) and expected == actual


def _rows_match(expected: tuple[object, ...], actual: tuple[object, ...]) -> bool:
    return len(expected) == len(actual) and all(
        _cell_matches(expected_cell, actual_cell)
        for expected_cell, actual_cell in zip(expected, actual)
    )


def rows_match(
    expected: Sequence[tuple[object, ...]],
    actual: Sequence[tuple[object, ...]],
    *,
    order_matters: bool,
) -> bool:
    """Compare result values, not column names, with optional row-order sensitivity."""
    if len(expected) != len(actual):
        return False
    if order_matters:
        return all(_rows_match(left, right) for left, right in zip(expected, actual))

    matches_for_actual = [
        [
            expected_index
            for expected_index, expected_row in enumerate(expected)
            if _rows_match(expected_row, actual_row)
        ]
        for actual_row in actual
    ]
    matched_actual_for_expected = [-1] * len(expected)

    def assign(actual_index: int, seen_expected: set[int]) -> bool:
        for expected_index in matches_for_actual[actual_index]:
            if expected_index in seen_expected:
                continue
            seen_expected.add(expected_index)
            previous_actual = matched_actual_for_expected[expected_index]
            if previous_actual == -1 or assign(previous_actual, seen_expected):
                matched_actual_for_expected[expected_index] = actual_index
                return True
        return False

    return all(assign(actual_index, set()) for actual_index in range(len(actual)))


def query_results_match(
    expected: QueryResult,
    actual: QueryResult,
    *,
    order_matters: bool,
) -> bool:
    if expected.truncated or actual.truncated:
        return False
    return rows_match(expected.rows, actual.rows, order_matters=order_matters)


def _markdown_cell(value: object) -> str:
    if value is None:
        text = "NULL"
    else:
        text = str(value)
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _markdown_table(result: QueryResult, preview_rows: int = 5) -> str:
    if not result.rows:
        return "_No rows returned._"
    columns = [_markdown_cell(column) for column in result.columns]
    lines = [
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    for row in result.rows[:preview_rows]:
        lines.append("| " + " | ".join(_markdown_cell(value) for value in row) + " |")
    if len(result.rows) > preview_rows:
        lines.append(f"\n_Preview: first {preview_rows} of {len(result.rows)} returned rows._")
    if result.truncated:
        lines.append("\n_The database result was truncated at its 500-row safety limit._")
    return "\n".join(lines)


def build_review(
    questions: Sequence[EvaluationQuestion],
    *,
    query_runner: Callable[[str], QueryResult] = execute_query,
    output_path: Path = DEFAULT_REVIEW_FILE,
) -> dict[str, QueryResult]:
    """Run every reference query safely, then write a reviewable Markdown report."""
    reference_results: dict[str, QueryResult] = {}
    for question in questions:
        try:
            reference_results[question.id] = query_runner(question.sql)
        except Exception as error:
            raise RuntimeError(
                f"Reference query {question.id} failed "
                f"({type(error).__name__}): {error}"
            ) from error

    sections = [
        "# Evaluation question review",
        "",
        "All reference SQL below was executed through the validated read-only database path.",
        "Each preview shows at most the first five rows. This is the question set for review; "
        "no live LLM evaluation has been run.",
        "",
    ]
    for question in questions:
        result = reference_results[question.id]
        sections.extend(
            [
                f"## {question.id} ({question.difficulty})",
                "",
                f"**Question:** {question.question}",
                "",
                f"**Row order matters:** {'yes' if question.order_matters else 'no'}",
                "",
                "**Reference SQL:**",
                "",
                "```sql",
                question.sql.strip(),
                "```",
                "",
                f"**First rows ({len(result.rows)} returned):**",
                "",
                _markdown_table(result),
                "",
            ]
        )

    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n".join(sections), encoding="utf-8")
    return reference_results


def is_api_limit_error(error: BaseException) -> bool:
    """Recognize Gemini quota/rate-limit errors without treating them as wrong answers."""
    current: BaseException | None = error
    while current is not None:
        code = getattr(current, "code", None)
        if str(code) in {"429", "RESOURCE_EXHAUSTED"}:
            return True
        message = str(current).casefold()
        if any(
            marker in message
            for marker in ("resource_exhausted", "rate limit", "quota exceeded", "429")
        ):
            return True
        current = current.__cause__
    return False


def _safe_error(error: BaseException, secret_to_redact: str) -> str:
    detail = f"{type(error).__name__}: {error}"
    if secret_to_redact:
        detail = detail.replace(secret_to_redact, "[REDACTED]")
    return detail[:1000]


def _progress_int(record: dict[str, object], key: str) -> int:
    value = record.get(key)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return 0


def _serialize_query_result(
    result: QueryResult | None,
) -> dict[str, object] | None:
    if result is None:
        return None
    return {
        "columns": list(result.columns),
        "rows": [list(row) for row in result.rows],
        "row_count": len(result.rows),
        "truncated": result.truncated,
    }


def _save_progress(
    path: Path,
    *,
    dataset_hash: str,
    outcomes: dict[str, dict[str, object]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            json.dump(
                {"dataset_sha256": dataset_hash, "outcomes": outcomes},
                file,
                ensure_ascii=True,
                indent=2,
            )
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _load_progress(path: Path, dataset_hash: str) -> dict[str, dict[str, object]]:
    with path.open("r", encoding="utf-8") as file:
        progress = json.load(file)
    if progress.get("dataset_sha256") != dataset_hash:
        raise ValueError("Progress belongs to a different question dataset.")
    outcomes = progress.get("outcomes")
    if not isinstance(outcomes, dict):
        raise ValueError("Evaluation progress has an invalid outcomes section.")
    return outcomes


def run_evaluation(
    questions: Sequence[EvaluationQuestion],
    reference_results: dict[str, QueryResult],
    *,
    llm_factory: Callable[[], ResponseGenerator],
    query_runner: Callable[[str], QueryResult] = execute_query,
    progress_path: Path = DEFAULT_PROGRESS_FILE,
    dataset_hash: str,
    resume: bool = False,
    delay_seconds: float = 10.0,
    rate_limit_wait_seconds: float = 60.0,
    max_api_limit_retries: int = 2,
    sleep: Callable[[float], None] = time.sleep,
    secret_to_redact: str = "",
) -> dict[str, dict[str, object]]:
    """Run explicit opt-in live evaluation and checkpoint after every outcome."""
    progress_path = Path(progress_path)
    outcomes: dict[str, dict[str, object]]
    if resume:
        if not progress_path.is_file():
            raise FileNotFoundError(f"Cannot resume; no progress file at {progress_path}.")
        outcomes = _load_progress(progress_path, dataset_hash)
    else:
        if progress_path.exists():
            raise FileExistsError(
                f"Progress already exists at {progress_path}; pass resume=True to continue."
            )
        outcomes = {}

    request_made_this_run = False
    for question in questions:
        previous = outcomes.get(question.id, {})
        if previous.get("status") in {"scored", "failure"}:
            continue
        previous_latency = _progress_int(previous, "latency_ms")
        previous_limit_errors = _progress_int(previous, "api_limit_errors")
        previous_limit_retries = _progress_int(previous, "api_limit_retries")
        local_limit_retries = 0

        while True:
            if request_made_this_run:
                sleep(delay_seconds)
            request_made_this_run = True
            started_at = time.perf_counter()
            capture = _CountingLLM(llm_factory())
            try:
                result = run_question(
                    question.question,
                    llm=capture,
                    query_runner=lambda sql: query_runner(sql),
                )
                latency_ms = previous_latency + max(
                    0, int((time.perf_counter() - started_at) * 1000)
                )
                if result.query_result is None:
                    outcomes[question.id] = {
                        "status": "failure",
                        "correct": None,
                        "latency_ms": latency_ms,
                        "sql_retries": result.retries_used,
                        "api_limit_errors": previous_limit_errors,
                        "api_limit_retries": previous_limit_retries
                        + local_limit_retries,
                        "error": "The model requested clarification for a fixed evaluation question.",
                        "generated_sql": capture.latest_sql,
                        "generated_sql_attempts": [
                            response.sql for response in capture.responses
                        ],
                        "generated_result": None,
                        "clarification": result.response.clarification,
                    }
                else:
                    expected = reference_results[question.id]
                    outcomes[question.id] = {
                        "status": "scored",
                        "correct": query_results_match(
                            expected,
                            result.query_result,
                            order_matters=question.order_matters,
                        ),
                        "latency_ms": latency_ms,
                        "sql_retries": result.retries_used,
                        "api_limit_errors": previous_limit_errors,
                        "api_limit_retries": previous_limit_retries
                        + local_limit_retries,
                        "error": None,
                        "generated_sql": result.response.sql,
                        "generated_sql_attempts": [
                            response.sql for response in capture.responses
                        ],
                        "generated_result": _serialize_query_result(
                            result.query_result
                        ),
                        "clarification": None,
                    }
                _save_progress(
                    progress_path, dataset_hash=dataset_hash, outcomes=outcomes
                )
                break
            except GeminiRequestError as error:
                elapsed_ms = max(
                    0, int((time.perf_counter() - started_at) * 1000)
                )
                if is_api_limit_error(error):
                    previous_latency += elapsed_ms
                    previous_limit_errors += 1
                    if local_limit_retries >= max_api_limit_retries:
                        outcomes[question.id] = {
                            "status": "api_limit",
                            "correct": None,
                            "latency_ms": previous_latency,
                            "sql_retries": max(0, capture.calls - 1),
                            "api_limit_errors": previous_limit_errors,
                            "api_limit_retries": previous_limit_retries
                            + local_limit_retries,
                            "error": _safe_error(error, secret_to_redact),
                            "generated_sql": capture.latest_sql,
                            "generated_sql_attempts": [
                                response.sql for response in capture.responses
                            ],
                            "generated_result": None,
                        }
                        _save_progress(
                            progress_path,
                            dataset_hash=dataset_hash,
                            outcomes=outcomes,
                        )
                        return outcomes
                    local_limit_retries += 1
                    outcomes[question.id] = {
                        "status": "api_limit",
                        "correct": None,
                        "latency_ms": previous_latency,
                        "sql_retries": max(0, capture.calls - 1),
                        "api_limit_errors": previous_limit_errors,
                        "api_limit_retries": previous_limit_retries
                        + local_limit_retries,
                        "error": _safe_error(error, secret_to_redact),
                        "generated_sql": capture.latest_sql,
                        "generated_sql_attempts": [
                            response.sql for response in capture.responses
                        ],
                        "generated_result": None,
                    }
                    _save_progress(
                        progress_path, dataset_hash=dataset_hash, outcomes=outcomes
                    )
                    sleep(rate_limit_wait_seconds * (2 ** (local_limit_retries - 1)))
                    continue
                outcomes[question.id] = {
                    "status": "failure",
                    "correct": None,
                    "latency_ms": previous_latency + elapsed_ms,
                    "sql_retries": max(0, capture.calls - 1),
                    "api_limit_errors": previous_limit_errors,
                    "api_limit_retries": previous_limit_retries
                    + local_limit_retries,
                    "error": _safe_error(error, secret_to_redact),
                    "generated_sql": capture.latest_sql,
                    "generated_sql_attempts": [
                        response.sql for response in capture.responses
                    ],
                    "generated_result": None,
                }
                _save_progress(
                    progress_path, dataset_hash=dataset_hash, outcomes=outcomes
                )
                break
            except Exception as error:
                outcomes[question.id] = {
                    "status": "failure",
                    "correct": None,
                    "latency_ms": previous_latency
                    + max(0, int((time.perf_counter() - started_at) * 1000)),
                    "sql_retries": max(0, capture.calls - 1),
                    "api_limit_errors": previous_limit_errors,
                    "api_limit_retries": previous_limit_retries
                    + local_limit_retries,
                    "error": _safe_error(error, secret_to_redact),
                    "generated_sql": capture.latest_sql,
                    "generated_sql_attempts": [
                        response.sql for response in capture.responses
                    ],
                    "generated_result": None,
                }
                _save_progress(
                    progress_path, dataset_hash=dataset_hash, outcomes=outcomes
                )
                break

    return outcomes


def format_summary(
    questions: Sequence[EvaluationQuestion],
    outcomes: dict[str, dict[str, object]],
) -> str:
    """Render accuracy and operational metrics by difficulty and overall."""
    lines = [
        "| Difficulty | Scored | Correct | Accuracy | Avg latency (ms) | Avg SQL retries | Failures | API-limit errors | Pending |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for difficulty in ("easy", "medium", "hard", "overall"):
        selected = [
            question
            for question in questions
            if difficulty == "overall" or question.difficulty == difficulty
        ]
        records = [outcomes[question.id] for question in selected if question.id in outcomes]
        scored = [record for record in records if record.get("status") == "scored"]
        correct = sum(record.get("correct") is True for record in scored)
        latency_records = [
            _progress_int(record, "latency_ms")
            for record in records
            if isinstance(record.get("latency_ms"), int)
        ]
        retry_records = [
            _progress_int(record, "sql_retries")
            for record in records
            if record.get("status") in {"scored", "failure", "api_limit"}
            and isinstance(record.get("sql_retries"), int)
        ]
        failures = sum(record.get("status") == "failure" for record in records)
        api_limit_errors = sum(
            _progress_int(record, "api_limit_errors") for record in records
        )
        pending = len(selected) - len(
            [record for record in records if record.get("status") in {"scored", "failure"}]
        )
        accuracy = f"{(100.0 * correct / len(scored)):.1f}%" if scored else "n/a"
        average_latency = (
            f"{sum(latency_records) / len(latency_records):.1f}"
            if latency_records
            else "n/a"
        )
        average_retries = (
            f"{sum(retry_records) / len(retry_records):.2f}"
            if retry_records
            else "n/a"
        )
        lines.append(
            f"| {difficulty} | {len(scored)} | {correct} | {accuracy} | "
            f"{average_latency} | {average_retries} | {failures} | "
            f"{api_limit_errors} | {pending} |"
        )
    return "\n".join(lines)


def _dataset_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--build-review",
        action="store_true",
        help="Run all reference SQL and write eval/review.md; makes no LLM calls.",
    )
    mode.add_argument(
        "--run",
        action="store_true",
        help="Run the live Gemini evaluation; requires an explicit opt-in.",
    )
    parser.add_argument("--resume", action="store_true", help="Resume a saved live run.")
    parser.add_argument(
        "--questions", type=Path, default=DEFAULT_QUESTIONS_FILE
    )
    parser.add_argument("--review-output", type=Path, default=DEFAULT_REVIEW_FILE)
    parser.add_argument("--progress", type=Path, default=DEFAULT_PROGRESS_FILE)
    parser.add_argument("--results-output", type=Path, default=DEFAULT_RESULTS_FILE)
    parser.add_argument("--delay-seconds", type=float, default=10.0)
    parser.add_argument("--rate-limit-wait-seconds", type=float, default=60.0)
    parser.add_argument("--max-api-limit-retries", type=int, default=2)
    args = parser.parse_args()
    if args.resume and not args.run:
        parser.error("--resume is only valid with --run.")
    if args.delay_seconds < 0 or args.rate_limit_wait_seconds < 0:
        parser.error("Request delays cannot be negative.")
    if args.max_api_limit_retries < 0:
        parser.error("--max-api-limit-retries cannot be negative.")
    return args


def main() -> int:
    args = _parse_args()
    questions = load_questions(args.questions)
    if args.build_review:
        reference_results = build_review(
            questions, output_path=args.review_output
        )
        counts = {
            difficulty: sum(
                question.difficulty == difficulty for question in questions
            )
            for difficulty in EXPECTED_COUNTS
        }
        print(
            f"Reference review written to {args.review_output}. "
            f"Executed {len(reference_results)} queries: {counts}."
        )
        print("No live LLM requests were made.")
        return 0

    reference_results: dict[str, QueryResult] = {}
    for question in questions:
        try:
            reference_results[question.id] = execute_query(question.sql)
        except Exception as error:
            raise RuntimeError(
                f"Reference query {question.id} failed "
                f"({type(error).__name__}): {error}"
            ) from error

    settings = load_config()
    outcomes = run_evaluation(
        questions,
        reference_results,
        llm_factory=lambda: GeminiLLM(settings),
        progress_path=args.progress,
        dataset_hash=_dataset_hash(args.questions),
        resume=args.resume,
        delay_seconds=args.delay_seconds,
        rate_limit_wait_seconds=args.rate_limit_wait_seconds,
        max_api_limit_retries=args.max_api_limit_retries,
        secret_to_redact=settings.llm_api_key,
    )
    summary = format_summary(questions, outcomes)
    print(summary)
    args.results_output.parent.mkdir(parents=True, exist_ok=True)
    args.results_output.write_text(
        "# Text-to-SQL evaluation results\n\n"
        "API-limit events are reported separately and are not scored as wrong answers.\n\n"
        + summary
        + "\n",
        encoding="utf-8",
    )
    print(f"Results written to {args.results_output}.")
    if any(record.get("status") == "api_limit" for record in outcomes.values()):
        print("The run paused at a Gemini API limit. Continue later with --run --resume.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

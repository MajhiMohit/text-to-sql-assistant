"""Ask one question against the local Olist database."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys

from src.config import ConfigError
from src.llm import GeminiRequestError, GeminiResponseError
from src.pipeline import QueryPipelineError, run_question
from src.validator import SQLValidationError


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="+", help="A plain-language analytics question")
    args = parser.parse_args()
    question = " ".join(args.question)

    try:
        result = run_question(question)
    except (
        ConfigError,
        GeminiRequestError,
        GeminiResponseError,
        QueryPipelineError,
        SQLValidationError,
        sqlite3.Error,
        TimeoutError,
        ValueError,
    ) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    if result.response.needs_clarification:
        print(f"Clarification needed: {result.response.clarification}")
        return 0

    print(result.response.explanation)
    print(f"Chart suggestion: {result.response.chart_type}")
    if result.query_result is not None:
        print(
            json.dumps(
                {
                    "columns": result.query_result.columns,
                    "rows": result.query_result.rows,
                    "truncated": result.query_result.truncated,
                },
                ensure_ascii=False,
                default=str,
                indent=2,
            )
        )
    if result.retries_used:
        print(f"SQL correction retries used: {result.retries_used}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

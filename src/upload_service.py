"""Quota-aware CSV analysis without persisting uploaded question content."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from .config import load_config
from .csv_upload import CSVColumn
from .llm import GeminiLLM
from .ui import LOG_DATABASE, reserve_question_slot
from .upload_db import UploadSessionManager
from .upload_pipeline import UploadPipelineResult, UploadResponseGenerator, run_upload_question


@dataclass(frozen=True)
class UploadAnalysisRun:
    session_questions_used: int
    result: UploadPipelineResult


def run_upload_analysis(
    question: str,
    *,
    schema: tuple[CSVColumn, ...],
    capability: str,
    manager: UploadSessionManager,
    session_questions_used: int,
    llm: UploadResponseGenerator | None = None,
    log_path: Path = LOG_DATABASE,
    on_quota_reserved: Callable[[int], None] | None = None,
) -> UploadAnalysisRun:
    """Reserve shared quota and query the caller's isolated upload without logging content."""
    next_session_count, _ = reserve_question_slot(
        session_questions_used,
        log_path=log_path,
    )
    if on_quota_reserved is not None:
        on_quota_reserved(next_session_count)
    active_llm = llm or GeminiLLM(load_config())
    result = run_upload_question(
        question,
        schema=schema,
        llm=active_llm,
        query_runner=partial(manager.execute_query, capability),
    )
    return UploadAnalysisRun(next_session_count, result)

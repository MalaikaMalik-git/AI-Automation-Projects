"""
Day 3 / Session 1 — Batch Orchestration + Failure Isolation.

Decision gate (per docs/day3_plan.md): BatchResult freezes here. Sessions
2-3 (Airtable, Slack) consume it as-is.

Design:
- The JD is parsed exactly once per batch (extract_jd_with_llm, Session R1 —
  previously parse_jd_text), not once per CV — the sprint plan calls this out
  explicitly, and there's no reason to repeat work that doesn't depend on the
  candidate.
- Each CV is screened independently via `_screen_one_cv`, which is the same
  parse -> classify -> score pipeline as Session 4's /screen-one endpoint
  (src/api.py), just operating on in-memory bytes instead of an upload.
- Concurrency across CVs is bounded by an asyncio.Semaphore so a large batch
  can't fire off unlimited concurrent LLM calls and blow through rate
  limits. Each CV's pipeline is itself synchronous (pdf parsing, the LLM
  client's .complete(), scoring), so it runs inside asyncio.to_thread —
  that's what actually lets the semaphore bound real concurrency rather
  than just serializing everything on one event loop thread.
- Failure isolation: any exception raised while screening one CV (unreadable
  PDF, parse failure, an LLM/validation error the classifier itself didn't
  already catch) is caught here and turned into a BatchItemResult with
  status="error" instead of aborting the batch. One bad file must not cancel
  the rest — this is the Day 3 pass/fail bar stated in the plan.
"""
from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from src.evidence_classifier import classify_evidence
from src.jd_parser import extract_jd_with_llm
from src.llm_client import LLMClient
from src.resume_parser import parse_resume
from src.schemas import BatchItemResult, BatchResult, JDParseResult, ScreeningResponse
from src.scorer import score_candidate

# Bounds how many CVs are actively mid-pipeline (mid-LLM-call) at once.
# Kept modest and overridable per-call rather than hardcoded deep in the
# call stack, since the right value depends on the LLM provider's actual
# rate limit, not on anything about this codebase.
DEFAULT_MAX_CONCURRENCY = 3


def _screen_one_cv(jd: JDParseResult, filename: str, cv_bytes: bytes, llm_client: LLMClient) -> ScreeningResponse:
    """
    Synchronous single-CV pipeline: bytes -> CandidateFacts -> evidence ->
    score -> ScreeningResponse. Mirrors src/api.py's screen_one endpoint
    body exactly, so /screen-one and /screen-batch never drift into two
    different scoring paths for what should be identical logic.

    Raises on failure (FileNotFoundError, ValueError, or anything else) —
    the caller (`_screen_one_cv_isolated`) is responsible for catching and
    converting that into a BatchItemResult, not this function.
    """
    with tempfile.TemporaryDirectory() as tmp_dir:
        cv_path = Path(tmp_dir) / filename
        cv_path.write_bytes(cv_bytes)
        candidate = parse_resume(cv_path)

    classification = classify_evidence(jd, candidate, llm_client)
    score_result = score_candidate(classification)

    processing_status = (
        "manual_review_required"
        if classification.used_manual_review_fallback or candidate.parse_warnings
        else "completed"
    )

    return ScreeningResponse(
        candidate_name=candidate.name,
        role_title=jd.role_title,
        score_result=score_result,
        evidence=classification.matches,
        processing_status=processing_status,
        retry_count=classification.retry_count,
        used_manual_review_fallback=classification.used_manual_review_fallback,
        parse_warnings=candidate.parse_warnings,
    )


async def _screen_one_cv_isolated(
    jd: JDParseResult,
    filename: str,
    cv_bytes: bytes,
    llm_client: LLMClient,
    semaphore: asyncio.Semaphore,
) -> BatchItemResult:
    """
    Runs _screen_one_cv for one file under the shared semaphore, catching
    any exception so it becomes a BatchItemResult(status="error") instead
    of propagating and cancelling the rest of the batch.
    """
    async with semaphore:
        try:
            screening = await asyncio.to_thread(_screen_one_cv, jd, filename, cv_bytes, llm_client)
        except Exception as exc:  # noqa: BLE001 — intentionally broad: any failure isolates to this one CV
            return BatchItemResult(
                source_file=filename,
                status="error",
                screening=None,
                error=f"{type(exc).__name__}: {exc}",
            )

        return BatchItemResult(
            source_file=filename,
            status=screening.processing_status,
            screening=screening,
            error=None,
        )


async def screen_batch(
    jd_text: str,
    cv_files: list[tuple[str, bytes]],
    llm_client: LLMClient,
    max_concurrency: int = DEFAULT_MAX_CONCURRENCY,
) -> BatchResult:
    """
    Screen a batch of CVs against one JD.

    jd_text is parsed exactly once (per the Session 1 spec). Each entry in
    cv_files is (filename, raw_bytes); each is screened independently and
    concurrently (bounded by max_concurrency), with per-file failures
    isolated rather than aborting the batch.
    """
    if not cv_files:
        raise ValueError("cv_files must contain at least one CV.")

    # Session R1: real-world JDs (no headers, prose, pasted from LinkedIn) don't
    # match parse_jd_text's rigid format, so the real pipeline defaults to LLM
    # extraction — still parsed exactly once per batch, shared across every CV.
    jd = extract_jd_with_llm(jd_text, llm_client)

    semaphore = asyncio.Semaphore(max_concurrency)
    tasks = [
        _screen_one_cv_isolated(jd, filename, cv_bytes, llm_client, semaphore)
        for filename, cv_bytes in cv_files
    ]
    items = await asyncio.gather(*tasks)

    completed_count = sum(1 for i in items if i.status == "completed")
    manual_review_count = sum(1 for i in items if i.status == "manual_review_required")
    error_count = sum(1 for i in items if i.status == "error")

    return BatchResult(
        role_title=jd.role_title,
        total=len(items),
        completed_count=completed_count,
        manual_review_count=manual_review_count,
        error_count=error_count,
        items=list(items),
    )

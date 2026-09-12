"""
Day 2 / Session 4 — One-CV FastAPI endpoint.
Day 3 / Session 3 — full /screen-batch wiring: orchestrator -> Airtable -> Slack.

Wires together everything built in Sessions 1-4: JD text -> JDParseResult,
CV upload -> CandidateFacts, evidence classification (LLM, validated),
deterministic scoring (plain code). Returns one structured ScreeningResponse.

Decision gate (per docs/day2_plan.md): this response schema is frozen here,
before Day 3 introduces multi-CV batching. Day 3 should not need to change
ScreeningResponse's shape — only orchestrate calling this per CV.

/screen-batch's own decision gate (per Day 3 Session 1): BatchResult itself
is never reshaped. Session 3 returns ScreenBatchResult, a strict superset
(subclass) of BatchResult that adds Airtable/Slack outcome fields —
BatchResult's own fields are untouched at the same top-level keys.
"""
from __future__ import annotations

import asyncio
import json
import logging
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from src.airtable_service import (
    AirtableClient,
    RealAirtableClient,
    build_airtable_base_url,
    upload_batch_result,
)
from src.batch_orchestrator import DEFAULT_MAX_CONCURRENCY, screen_batch
from src.evidence_classifier import classify_evidence
from src.jd_parser import JDExtractionError, extract_jd_with_llm
from src.llm_client import LLMClient, get_default_llm_client
from src.n8n_client import N8nClient, N8nDeliveryError, RealN8nClient, build_n8n_payload
from src.resume_parser import parse_resume
from src.schemas import ScreenBatchResult, ScreeningResponse, SlackNotifyResult
from src.scorer import score_candidate
from src.slack_service import RealSlackClient, SlackClient, notify_batch

app = FastAPI(title="AI Recruiting OS", version="0.1.0")

logger = logging.getLogger("api")


def _log_event(level: int, event: str, **fields) -> None:
    """Structured (JSON-line) logging, matching airtable_service.py / slack_service.py / n8n_client.py's convention."""
    logger.log(level, json.dumps({"event": event, **fields}, default=str))


# Day 4 / Session 3 (frontend check) — the React dev server (localhost:5173)
# and this API (localhost:8000) are different origins, so without CORS the
# browser blocks /screen-batch outright before the request even reaches
# this app. Restricted to the known local dev ports rather than "*", since
# this app also accepts multipart CV uploads.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


def get_llm_client() -> LLMClient:
    """
    Default LLM client dependency. Overridden in tests/checks via
    app.dependency_overrides[get_llm_client] so the endpoint can be
    exercised end-to-end with a scripted client, no API key required.

    Delegates to get_default_llm_client(), which picks OpenAI or
    Anthropic based on whichever API key is actually set (Day 4 / Session
    3) — this endpoint doesn't hardcode a provider.
    """
    return get_default_llm_client()


def get_airtable_client() -> Optional[AirtableClient]:
    """
    Default Airtable client dependency, overridden in tests/checks with a
    fake client. Unlike the LLM client (whose absence should fail the
    request — no LLM means no screening happened), a missing/misconfigured
    Airtable is NOT allowed to lose the screening results this request just
    produced: if RealAirtableClient can't be constructed (env vars not
    set), this returns None and the endpoint records that as
    `airtable_error` instead of failing the whole batch.
    """
    try:
        return RealAirtableClient()
    except RuntimeError:
        return None


def get_slack_client() -> Optional[SlackClient]:
    """
    Default Slack client dependency, overridden in tests/checks with a
    fake client. Same reasoning as get_airtable_client: a missing
    SLACK_WEBHOOK_URL should not lose already-computed screening/Airtable
    results, so this returns None and the endpoint records that as a
    "skipped" SlackNotifyResult instead of failing the whole batch.
    """
    try:
        return RealSlackClient()
    except RuntimeError:
        return None


def get_n8n_client() -> Optional[N8nClient]:
    """
    Default n8n client dependency, overridden in tests/checks with a fake
    client. Same reasoning as get_airtable_client/get_slack_client: a
    missing N8N_WEBHOOK_URL is not an error — it just means n8n isn't
    configured for this run, so the endpoint falls back to calling
    Airtable/Slack directly instead of attempting n8n delivery at all.
    """
    try:
        return RealN8nClient()
    except RuntimeError:
        return None


def should_send_strong_fit_alerts() -> bool:
    """
    Per-candidate strong-fit alerts are the plan's explicit "add only if
    time remains" extra — off by default, opt in via env var so they're
    never load-bearing for Day 3 to pass.
    """
    import os

    return os.environ.get("SLACK_SEND_STRONG_FIT_ALERTS", "").strip().lower() in {"1", "true", "yes"}


@app.post("/screen-one", response_model=ScreeningResponse)
async def screen_one(
    jd_text: str = Form(..., description="Full job description text, pasted by the recruiter."),
    cv_file: UploadFile = File(..., description="One candidate's resume, as a PDF."),
    llm_client: LLMClient = Depends(get_llm_client),
) -> ScreeningResponse:
    if not cv_file.filename or not cv_file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=422, detail="cv_file must be a PDF.")

    try:
        jd = extract_jd_with_llm(jd_text, llm_client)
    except JDExtractionError as exc:
        raise HTTPException(status_code=422, detail=f"Could not parse job description: {exc}") from exc

    with tempfile.TemporaryDirectory() as tmp_dir:
        cv_path = Path(tmp_dir) / cv_file.filename
        cv_path.write_bytes(await cv_file.read())
        try:
            candidate = parse_resume(cv_path)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=f"Could not parse resume: {exc}") from exc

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


async def _deliver_directly(
    batch,
    airtable_client: Optional[AirtableClient],
    slack_client: Optional[SlackClient],
    airtable_base_url: Optional[str],
    send_strong_fit_alerts: bool,
) -> tuple[list, Optional[str], SlackNotifyResult]:
    """
    The pre-R4 delivery path, unchanged: upload to Airtable, then notify
    Slack, each isolated from the other and from screening. Session R4
    calls this when n8n isn't configured (`delivery_path="not_configured"`)
    or when n8n delivery itself failed (`delivery_path="direct_fallback"`)
    — same code either way, so this session adds a route to this logic
    rather than duplicating or reshaping it.
    """
    airtable_error: Optional[str] = None
    if airtable_client is None:
        airtable_results = []
        airtable_error = "Airtable client not configured for this run (missing AIRTABLE_* env vars)."
    else:
        # upload_batch_result is blocking (sync httpx calls) — run off the
        # event loop so one slow/retrying row doesn't stall other requests.
        airtable_results = await asyncio.to_thread(upload_batch_result, batch, airtable_client)

    if slack_client is None:
        slack_result = SlackNotifyResult(status="skipped", error="Slack client not configured for this run (missing SLACK_WEBHOOK_URL).")
    else:
        slack_result = await asyncio.to_thread(
            notify_batch, batch, slack_client, airtable_base_url, send_strong_fit_alerts
        )

    return airtable_results, airtable_error, slack_result


@app.post("/screen-batch", response_model=ScreenBatchResult)
async def screen_batch_endpoint(
    jd_text: str = Form(..., description="Full job description text, pasted by the recruiter, parsed once for the whole batch."),
    cv_files: list[UploadFile] = File(..., description="One or more candidate resumes, as PDFs."),
    llm_client: LLMClient = Depends(get_llm_client),
    airtable_client: Optional[AirtableClient] = Depends(get_airtable_client),
    slack_client: Optional[SlackClient] = Depends(get_slack_client),
    n8n_client: Optional[N8nClient] = Depends(get_n8n_client),
) -> ScreenBatchResult:
    """
    Day 3 / Session 1 — multi-CV screening in one request.
    Day 3 / Session 3 — fully wired: orchestrator -> Airtable -> Slack.
    Session R4 — n8n added as the primary orchestrator in front of that
    existing Airtable/Slack logic: this endpoint now tries n8n first, and
    only calls Airtable/Slack directly (the exact same code path Session 3
    already built and tested) if n8n isn't configured or its delivery fails
    after retries. Which path actually ran is reported in the response as
    `delivery_path` and logged as a structured event either way.

    Unlike /screen-one, a bad individual CV here does not fail the request:
    per-file problems (non-PDF, unreadable, parse failure) are isolated into
    that file's BatchItemResult(status="error") and the rest of the batch
    still completes. The only whole-request failures are input-level: no JD
    text, or no CV files at all.

    Once screening itself succeeds, delivery (n8n or its Airtable/Slack
    fallback) is isolated in turn: a missing/misconfigured n8n, Airtable, or
    Slack, or a failure partway through, is recorded in the response
    (delivery_path / airtable_error / slack.status="error") rather than
    discarding the screening results that were already produced.
    """
    if not cv_files:
        raise HTTPException(status_code=422, detail="At least one cv_file is required.")

    try:
        parsed = []
        for f in cv_files:
            parsed.append((f.filename or "unknown.pdf", await f.read()))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"Could not read uploaded files: {exc}") from exc

    try:
        batch = await screen_batch(jd_text, parsed, llm_client, max_concurrency=DEFAULT_MAX_CONCURRENCY)
    except (ValueError, JDExtractionError) as exc:
        # Only reachable for whole-batch input problems (e.g. empty jd_text,
        # or extract_jd_with_llm failing validation after its retry) —
        # per-CV failures are isolated inside screen_batch and never raise
        # up to here.
        raise HTTPException(status_code=422, detail=f"Could not process batch: {exc}") from exc

    airtable_base_url = build_airtable_base_url()
    send_alerts = should_send_strong_fit_alerts()

    # --- Session R4: try n8n first (the original Day 1 scope), fall back
    # to the existing, already-tested direct Airtable/Slack path if n8n
    # isn't configured or its delivery fails after retries. ---
    delivery_path: str
    delivery_note: Optional[str] = None

    if n8n_client is not None:
        try:
            n8n_payload = build_n8n_payload(batch, airtable_base_url, send_alerts)
            await asyncio.to_thread(n8n_client.send_batch, n8n_payload)
            delivery_path = "n8n"
            _log_event(logging.INFO, "delivery_path_used", path="n8n")
            # n8n's own workflow is responsible for creating the Airtable
            # rows and posting to Slack (per the plan's architecture) — this
            # endpoint doesn't parse a delivery receipt back into
            # airtable_results/slack, since the receipt's shape is defined
            # by whatever "Respond to Webhook" node the user built, not by
            # this codebase. Verification for the n8n path is manual (n8n's
            # own Executions tab, then the real Airtable base and Slack
            # channel it produced), exactly as the plan's checklist says.
            airtable_results = []
            airtable_error = None
            slack_result = SlackNotifyResult(
                status="sent",
                summary_sent=True,
                alerts_attempted=0,
                alerts_sent=0,
            )
        except Exception as exc:  # noqa: BLE001 — any n8n failure falls back, never crashes the request
            delivery_path = "direct_fallback"
            delivery_note = f"n8n delivery failed, fell back to direct Airtable/Slack: {exc}"
            _log_event(logging.WARNING, "delivery_path_used", path="direct_fallback", reason=str(exc))
            airtable_results, airtable_error, slack_result = await _deliver_directly(
                batch, airtable_client, slack_client, airtable_base_url, send_alerts
            )
    else:
        delivery_path = "not_configured"
        _log_event(logging.INFO, "delivery_path_used", path="not_configured")
        airtable_results, airtable_error, slack_result = await _deliver_directly(
            batch, airtable_client, slack_client, airtable_base_url, send_alerts
        )

    return ScreenBatchResult(
        **batch.model_dump(),
        airtable_results=airtable_results,
        airtable_base_url=airtable_base_url,
        airtable_error=airtable_error,
        slack=slack_result,
        delivery_path=delivery_path,
        delivery_note=delivery_note,
    )

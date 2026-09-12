"""
Day 3 / Session 2 — Airtable Integration.

Same DI pattern as Day 2 Session 3's LLMClient (src/llm_client.py):
`upload_batch_result` depends only on the AirtableClient Protocol below,
not on any concrete HTTP implementation. That keeps the field-mapping and
per-row failure-isolation logic — the actual deliverable — testable with a
scripted/fake client and no Airtable account, while RealAirtableClient
provides the real path for actual use.

Column contract (per the sprint plan's front-page requirement that "the
recruiter retains final hiring authority"): `build_record_fields` writes
the AI's output to "AI Recommendation" and always writes "Recruiter
Decision" as an empty string. The AI never populates Recruiter Decision —
that field is the recruiter's alone to fill in later, in Airtable itself,
not through this pipeline.

Reliability (per the sprint plan's "logs, timeouts, retries, backoff,
secrets" cross-cutting bullet):
- Secrets (AIRTABLE_API_KEY / AIRTABLE_BASE_ID / AIRTABLE_TABLE_NAME) are
  read from the environment only, never hardcoded. A local .env is
  supported via python-dotenv if installed (see .env.example) but is
  entirely optional — plain exported env vars work the same way.
- Every Airtable HTTP call has an explicit timeout.
- Transient failures (connection errors, timeouts, 429, 5xx) are retried
  with exponential backoff up to a bounded number of attempts. Non-transient
  failures (4xx other than 429 — bad request, bad auth, unknown field) are
  not retried, since retrying won't fix a malformed request.
- Every attempt, retry, success, and failure is logged as a structured
  (JSON-line) event via the `airtable_service` logger, so failures are
  diagnosable without needing to reproduce them.
- Failure isolation at the batch level: if one candidate's row fails to
  upload even after retries, `upload_batch_result` records that as one
  AirtableUploadResult(status="error") and continues with the rest of the
  batch — one bad row must not lose the rest of the batch's results.
"""
from __future__ import annotations

import json
import logging
import os
import time
import urllib.parse
from typing import Optional, Protocol

from src.schemas import AirtableUploadResult, BatchItemResult, BatchResult

try:  # Optional: .env support, same "don't require the package" spirit as
    # AnthropicLLMClient's deferred `import anthropic` in llm_client.py.
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

logger = logging.getLogger("airtable_service")

# Airtable's own limits: 429 on rate limiting, 5xx on transient server
# trouble. Both are worth retrying; other 4xx (bad request, bad auth,
# unknown field name) are not — the request itself is wrong and retrying
# would just repeat the same failure.
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def _log_event(level: int, event: str, **fields) -> None:
    """Structured (JSON-line) logging so log output is parseable, not just human-readable prose."""
    logger.log(level, json.dumps({"event": event, **fields}, default=str))


class AirtableAPIError(Exception):
    """Raised when an Airtable request fails and isn't going to succeed on retry."""


class AirtableClient(Protocol):
    def create_record(self, fields: dict) -> dict:
        """Create one row. Returns Airtable's record dict, e.g. {'id': 'recXXXX', 'fields': {...}}."""
        ...


class RealAirtableClient:
    """
    Real Airtable client backed by the Airtable REST API via httpx.

    Requires AIRTABLE_API_KEY, AIRTABLE_BASE_ID, and AIRTABLE_TABLE_NAME to
    be set (environment or .env) — raises RuntimeError immediately if any
    are missing, the same fail-fast contract as AnthropicLLMClient. The
    `httpx` import is deferred to __init__ so importing this module doesn't
    require the package unless this class is actually used.

    `transport` is exposed purely for testing: pass an httpx.MockTransport
    to exercise the real retry/backoff/logging code path against a fake
    HTTP layer instead of the network (see scripts/check_day3_session2.py).
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_id: Optional[str] = None,
        table_name: Optional[str] = None,
        timeout: float = 10.0,
        max_retries: int = 3,
        backoff_base_seconds: float = 0.5,
        transport=None,
    ) -> None:
        self._api_key = api_key or os.environ.get("AIRTABLE_API_KEY")
        self._base_id = base_id or os.environ.get("AIRTABLE_BASE_ID")
        self._table_name = table_name or os.environ.get("AIRTABLE_TABLE_NAME")

        missing = [
            name
            for name, value in [
                ("AIRTABLE_API_KEY", self._api_key),
                ("AIRTABLE_BASE_ID", self._base_id),
                ("AIRTABLE_TABLE_NAME", self._table_name),
            ]
            if not value
        ]
        if missing:
            raise RuntimeError(
                f"Missing required Airtable environment variable(s): {', '.join(missing)}. "
                "Set them in your environment or a .env file (see .env.example) before using RealAirtableClient."
            )

        try:
            import httpx
        except ImportError as exc:
            raise RuntimeError(
                "The 'httpx' package is required for RealAirtableClient. Install it with: pip install httpx"
            ) from exc

        self._max_retries = max_retries
        self._backoff_base_seconds = backoff_base_seconds
        self._url = f"https://api.airtable.com/v0/{self._base_id}/{urllib.parse.quote(self._table_name)}"
        self._client = httpx.Client(timeout=timeout, transport=transport)
        self._httpx = httpx

    def _sleep_backoff(self, attempt: int) -> None:
        time.sleep(self._backoff_base_seconds * (2**attempt))

    def create_record(self, fields: dict) -> dict:
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        body = {"fields": fields}

        last_error: str = "unknown error"
        for attempt in range(self._max_retries + 1):
            start = time.monotonic()
            try:
                response = self._client.post(self._url, headers=headers, json=body)
            except self._httpx.TimeoutException as exc:
                last_error = f"timeout: {exc}"
                _log_event(logging.WARNING, "airtable_request_timeout", attempt=attempt, error=str(exc))
                if attempt < self._max_retries:
                    self._sleep_backoff(attempt)
                continue
            except self._httpx.TransportError as exc:
                last_error = f"transport error: {exc}"
                _log_event(logging.WARNING, "airtable_transport_error", attempt=attempt, error=str(exc))
                if attempt < self._max_retries:
                    self._sleep_backoff(attempt)
                continue

            elapsed_ms = round((time.monotonic() - start) * 1000, 1)

            if response.status_code in _RETRYABLE_STATUS_CODES:
                last_error = f"HTTP {response.status_code}: {response.text}"
                _log_event(
                    logging.WARNING,
                    "airtable_transient_http_error",
                    attempt=attempt,
                    status_code=response.status_code,
                    elapsed_ms=elapsed_ms,
                )
                if attempt < self._max_retries:
                    self._sleep_backoff(attempt)
                continue

            if response.status_code >= 400:
                # Not retryable: the request itself is wrong (bad auth, bad
                # field, malformed body). Retrying would just repeat this.
                _log_event(
                    logging.ERROR,
                    "airtable_request_rejected",
                    status_code=response.status_code,
                    elapsed_ms=elapsed_ms,
                    body=response.text,
                )
                raise AirtableAPIError(f"Airtable rejected the request ({response.status_code}): {response.text}")

            _log_event(
                logging.INFO,
                "airtable_record_created",
                attempt=attempt,
                status_code=response.status_code,
                elapsed_ms=elapsed_ms,
            )
            return response.json()

        _log_event(logging.ERROR, "airtable_request_exhausted_retries", attempts=self._max_retries + 1, error=last_error)
        raise AirtableAPIError(f"Airtable request failed after {self._max_retries + 1} attempts: {last_error}")


def build_airtable_base_url() -> Optional[str]:
    """
    Best-effort link to the Airtable base, for inclusion in the Slack
    summary message (src/slack_service.py). Returns None if AIRTABLE_BASE_ID
    isn't configured for this run — the caller treats that as "no link
    available", not an error.
    """
    base_id = os.environ.get("AIRTABLE_BASE_ID")
    return f"https://airtable.com/{base_id}" if base_id else None


def build_record_fields(item: BatchItemResult) -> dict:
    """
    Map one BatchItemResult to an Airtable row.

    "AI Recommendation" is the AI's own output (or blank if this CV errored
    before producing one). "Recruiter Decision" is ALWAYS written as an
    empty string here — this pipeline never sets it, by design, so the
    recruiter's own field in Airtable starts empty and is filled in by a
    human, not the model.
    """
    screening = item.screening
    score_result = screening.score_result if screening else None

    return {
        "Candidate Name": screening.candidate_name if screening else item.source_file,
        "Source File": item.source_file,
        "Role Title": screening.role_title if screening else "",
        "Pipeline Status": item.status,
        "Score": score_result.score if score_result else None,
        "AI Recommendation": score_result.recommendation if score_result else "",
        "Recruiter Decision": "",  # Always empty — recruiter fills this in in Airtable, not the AI.
        "Critical Requirement Unmet": score_result.critical_unmet if score_result else None,
        "Has Uncertain Evidence": score_result.has_uncertain if score_result else None,
        "Used Manual Review Fallback": screening.used_manual_review_fallback if screening else None,
        "Retry Count": screening.retry_count if screening else None,
        "Error": item.error or "",
    }


def upload_batch_result(batch: BatchResult, client: AirtableClient) -> list[AirtableUploadResult]:
    """
    Upload one Airtable row per candidate in a batch. Each row's upload is
    isolated: a failure on one row (even after RealAirtableClient's own
    retries are exhausted) is recorded as that row's AirtableUploadResult
    and does not stop the remaining rows from being uploaded.
    """
    results: list[AirtableUploadResult] = []

    for item in batch.items:
        fields = build_record_fields(item)
        try:
            record = client.create_record(fields)
        except Exception as exc:  # noqa: BLE001 — intentionally broad: isolate to this one row
            _log_event(logging.ERROR, "airtable_upload_failed", source_file=item.source_file, error=str(exc))
            results.append(
                AirtableUploadResult(source_file=item.source_file, status="error", airtable_record_id=None, error=str(exc))
            )
            continue

        record_id = record.get("id") if isinstance(record, dict) else None
        _log_event(logging.INFO, "airtable_upload_succeeded", source_file=item.source_file, record_id=record_id)
        results.append(
            AirtableUploadResult(source_file=item.source_file, status="uploaded", airtable_record_id=record_id, error=None)
        )

    return results

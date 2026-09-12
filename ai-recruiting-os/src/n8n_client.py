"""
Session R4 — n8n Orchestration.

Matches the original Day 1 scope literally: FastAPI hands the scored batch
off to n8n, and n8n — not FastAPI — is the thing that talks to Airtable and
Slack. Same DI pattern as AirtableClient/SlackClient (src/airtable_service.py,
src/slack_service.py): `send_batch_to_n8n` (in src/api.py) depends only on
the N8nClient Protocol below, not on any concrete HTTP implementation, so
the failover logic is testable with a scripted/fake client and no real n8n
instance running.

Design decision (per the integration plan): src/airtable_service.py and
src/slack_service.py are NOT deleted or bypassed. They become the fallback
path — if the n8n webhook is unreachable, misconfigured, or n8n itself
isn't running, the endpoint falls back to calling Airtable/Slack directly
(the exact code path that already existed before this session), so a demo
never silently loses a result just because n8n is down. n8n is added as the
primary orchestrator in front of that existing, already-tested logic — this
file does not touch or reimplement any of it.

Reliability (same treatment as Airtable/Slack):
- N8N_WEBHOOK_URL is read from the environment only, never hardcoded.
- Every n8n HTTP call has an explicit timeout.
- Transient failures (connection errors, timeouts, 429, 5xx) are retried
  with exponential backoff up to a bounded number of attempts;
  non-transient 4xx (bad webhook URL, workflow not active, malformed
  payload) are not retried.
- Every attempt, retry, success, and failure is logged as a structured
  (JSON-line) event via the `n8n_client` logger — including, at the
  api.py call site, which path (n8n vs. direct fallback) actually ran for
  a given request, so that's diagnosable after the fact, not just from a
  live demo.
"""
from __future__ import annotations

import json
import logging
import os
import time
from typing import Optional, Protocol

from src.airtable_service import build_record_fields
from src.schemas import BatchResult
from src.slack_service import build_batch_summary_message, build_strong_fit_alert

try:  # Optional: .env support, same spirit as airtable_service.py / slack_service.py.
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

logger = logging.getLogger("n8n_client")

# Same retryable-status philosophy as Airtable/Slack.
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def _log_event(level: int, event: str, **fields) -> None:
    """Structured (JSON-line) logging, matching airtable_service.py / slack_service.py's convention."""
    logger.log(level, json.dumps({"event": event, **fields}, default=str))


class N8nDeliveryError(Exception):
    """Raised when the n8n webhook request fails and isn't going to succeed on retry."""


class N8nClient(Protocol):
    def send_batch(self, payload: dict) -> dict:
        """POST one scored batch payload to n8n. Returns n8n's delivery-receipt JSON."""
        ...


class RealN8nClient:
    """
    Real n8n client: POSTs to an n8n Webhook-trigger node via httpx.

    Requires N8N_WEBHOOK_URL to be set (environment or .env) — raises
    RuntimeError immediately if missing, the same fail-fast contract as
    RealAirtableClient/RealSlackClient. The `httpx` import is deferred to
    __init__ so importing this module doesn't require the package unless
    this class is actually used.

    `transport` is exposed purely for testing: pass an httpx.MockTransport
    to exercise the real retry/backoff/logging code path against a fake
    HTTP layer instead of a real n8n instance.
    """

    def __init__(
        self,
        webhook_url: Optional[str] = None,
        timeout: float = 15.0,
        max_retries: int = 2,
        backoff_base_seconds: float = 0.5,
        transport=None,
    ) -> None:
        self._webhook_url = webhook_url or os.environ.get("N8N_WEBHOOK_URL")
        if not self._webhook_url:
            raise RuntimeError(
                "Missing required n8n environment variable: N8N_WEBHOOK_URL. "
                "Set it in your environment or a .env file (see .env.example) before using RealN8nClient."
            )

        try:
            import httpx
        except ImportError as exc:
            raise RuntimeError(
                "The 'httpx' package is required for RealN8nClient. Install it with: pip install httpx"
            ) from exc

        self._max_retries = max_retries
        self._backoff_base_seconds = backoff_base_seconds
        self._client = httpx.Client(timeout=timeout, transport=transport)
        self._httpx = httpx

    def _sleep_backoff(self, attempt: int) -> None:
        time.sleep(self._backoff_base_seconds * (2**attempt))

    def send_batch(self, payload: dict) -> dict:
        last_error: str = "unknown error"
        for attempt in range(self._max_retries + 1):
            start = time.monotonic()
            try:
                response = self._client.post(self._webhook_url, json=payload)
            except self._httpx.TimeoutException as exc:
                last_error = f"timeout: {exc}"
                _log_event(logging.WARNING, "n8n_request_timeout", attempt=attempt, error=str(exc))
                if attempt < self._max_retries:
                    self._sleep_backoff(attempt)
                continue
            except self._httpx.TransportError as exc:
                # Covers connection refused (n8n not running) — the plan's
                # own fallback scenario ("Stop n8n, run another batch").
                last_error = f"transport error: {exc}"
                _log_event(logging.WARNING, "n8n_transport_error", attempt=attempt, error=str(exc))
                if attempt < self._max_retries:
                    self._sleep_backoff(attempt)
                continue

            elapsed_ms = round((time.monotonic() - start) * 1000, 1)

            if response.status_code in _RETRYABLE_STATUS_CODES:
                last_error = f"HTTP {response.status_code}: {response.text}"
                _log_event(
                    logging.WARNING,
                    "n8n_transient_http_error",
                    attempt=attempt,
                    status_code=response.status_code,
                    elapsed_ms=elapsed_ms,
                )
                if attempt < self._max_retries:
                    self._sleep_backoff(attempt)
                continue

            if response.status_code >= 400:
                # Not retryable: bad webhook URL, inactive workflow, malformed payload.
                _log_event(
                    logging.ERROR,
                    "n8n_request_rejected",
                    status_code=response.status_code,
                    elapsed_ms=elapsed_ms,
                    body=response.text,
                )
                raise N8nDeliveryError(f"n8n rejected the request ({response.status_code}): {response.text}")

            _log_event(logging.INFO, "n8n_batch_delivered", attempt=attempt, status_code=response.status_code, elapsed_ms=elapsed_ms)
            try:
                return response.json()
            except ValueError:
                # A "Respond to Webhook" node returning no/non-JSON body is still a
                # successful delivery — the batch reached n8n and n8n accepted it.
                return {"raw_response": response.text}

        _log_event(logging.ERROR, "n8n_request_exhausted_retries", attempts=self._max_retries + 1, error=last_error)
        raise N8nDeliveryError(f"n8n request failed after {self._max_retries + 1} attempts: {last_error}")


def build_n8n_payload(
    batch: BatchResult,
    airtable_base_url: Optional[str],
    send_strong_fit_alerts: bool,
) -> dict:
    """
    Build the one payload FastAPI hands to n8n's Webhook trigger node.

    Reuses the exact same field-mapping and message-building logic n8n is
    replacing the *direct calling* of, not reimplementing it: each
    candidate's `airtable_fields` come from airtable_service.py's own
    build_record_fields() (the frozen Session 2 column contract), and the
    Slack text comes from slack_service.py's own build_batch_summary_message()
    / build_strong_fit_alert(). This means the n8n workflow's Airtable node
    can write `airtable_fields` directly as a row, and its Slack node can
    post `slack_summary_message` / each candidate's `slack_strong_fit_alert`
    directly as message text, with zero logic duplicated or re-derived
    inside the n8n workflow itself.
    """
    candidates = []
    for item in batch.items:
        candidates.append(
            {
                "source_file": item.source_file,
                "status": item.status,
                "airtable_fields": build_record_fields(item),
                "slack_strong_fit_alert": build_strong_fit_alert(item) if send_strong_fit_alerts else None,
            }
        )

    return {
        "role_title": batch.role_title,
        "total": batch.total,
        "completed_count": batch.completed_count,
        "manual_review_count": batch.manual_review_count,
        "error_count": batch.error_count,
        "airtable_base_url": airtable_base_url,
        "send_strong_fit_alerts": send_strong_fit_alerts,
        "slack_summary_message": build_batch_summary_message(batch, airtable_base_url),
        "candidates": candidates,
    }

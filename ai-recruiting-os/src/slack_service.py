"""
Day 3 / Session 3 — Slack Integration + Full Batch Wiring.

Same DI pattern as Session 2's AirtableClient (src/airtable_service.py):
`notify_batch` depends only on the SlackClient Protocol below, not on any
concrete HTTP implementation. That keeps the message-building and
failure-isolation logic testable with a scripted/fake client and no real
Slack workspace, while RealSlackClient provides the real path (a Slack
Incoming Webhook) for actual use.

Two message types, per the plan:
1. One final summary message per batch — stats + the Airtable reference
   link. This is the load-bearing deliverable: Day 3 does not pass without
   it working.
2. Per-candidate "Strong Fit" alerts — explicitly flagged in the plan as
   "add only if time remains". Built here, but kept toggleable
   (`send_strong_fit_alerts`, default off) and never allowed to block or
   fail the summary message — one alert failing is isolated exactly like
   one bad CV or one bad Airtable row is isolated elsewhere in Day 3.

Reliability (same treatment as Session 2's Airtable calls):
- SLACK_WEBHOOK_URL is read from the environment only, never hardcoded.
- Every Slack HTTP call has an explicit timeout.
- Transient failures (connection errors, timeouts, 429, 5xx) are retried
  with exponential backoff up to a bounded number of attempts;
  non-transient 4xx (bad webhook URL, malformed payload) are not retried.
- Every attempt, retry, success, and failure is logged as a structured
  (JSON-line) event via the `slack_service` logger.
"""
from __future__ import annotations

import json
import logging
import os
import time
from typing import Optional, Protocol

from src.schemas import BatchItemResult, BatchResult, SlackNotifyResult

try:  # Optional: .env support, same spirit as airtable_service.py.
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

logger = logging.getLogger("slack_service")

# Same retryable-status philosophy as Airtable: rate limiting and transient
# server trouble are worth retrying; other 4xx (bad webhook URL, malformed
# payload) are not — retrying won't fix a request that's wrong.
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def _log_event(level: int, event: str, **fields) -> None:
    """Structured (JSON-line) logging, matching airtable_service.py's convention."""
    logger.log(level, json.dumps({"event": event, **fields}, default=str))


class SlackAPIError(Exception):
    """Raised when a Slack request fails and isn't going to succeed on retry."""


class SlackClient(Protocol):
    def post_message(self, text: str) -> None:
        """Post one message to the configured Slack channel/webhook."""
        ...


class RealSlackClient:
    """
    Real Slack client backed by a Slack Incoming Webhook via httpx.

    Requires SLACK_WEBHOOK_URL to be set (environment or .env) — raises
    RuntimeError immediately if missing, the same fail-fast contract as
    RealAirtableClient. The `httpx` import is deferred to __init__ so
    importing this module doesn't require the package unless this class is
    actually used.

    `transport` is exposed purely for testing: pass an httpx.MockTransport
    to exercise the real retry/backoff/logging code path against a fake
    HTTP layer instead of the network (see scripts/check_day3_session3.py).
    """

    def __init__(
        self,
        webhook_url: Optional[str] = None,
        timeout: float = 10.0,
        max_retries: int = 3,
        backoff_base_seconds: float = 0.5,
        transport=None,
    ) -> None:
        self._webhook_url = webhook_url or os.environ.get("SLACK_WEBHOOK_URL")
        if not self._webhook_url:
            raise RuntimeError(
                "Missing required Slack environment variable: SLACK_WEBHOOK_URL. "
                "Set it in your environment or a .env file (see .env.example) before using RealSlackClient."
            )

        try:
            import httpx
        except ImportError as exc:
            raise RuntimeError(
                "The 'httpx' package is required for RealSlackClient. Install it with: pip install httpx"
            ) from exc

        self._max_retries = max_retries
        self._backoff_base_seconds = backoff_base_seconds
        self._client = httpx.Client(timeout=timeout, transport=transport)
        self._httpx = httpx

    def _sleep_backoff(self, attempt: int) -> None:
        time.sleep(self._backoff_base_seconds * (2**attempt))

    def post_message(self, text: str) -> None:
        body = {"text": text}

        last_error: str = "unknown error"
        for attempt in range(self._max_retries + 1):
            start = time.monotonic()
            try:
                response = self._client.post(self._webhook_url, json=body)
            except self._httpx.TimeoutException as exc:
                last_error = f"timeout: {exc}"
                _log_event(logging.WARNING, "slack_request_timeout", attempt=attempt, error=str(exc))
                if attempt < self._max_retries:
                    self._sleep_backoff(attempt)
                continue
            except self._httpx.TransportError as exc:
                last_error = f"transport error: {exc}"
                _log_event(logging.WARNING, "slack_transport_error", attempt=attempt, error=str(exc))
                if attempt < self._max_retries:
                    self._sleep_backoff(attempt)
                continue

            elapsed_ms = round((time.monotonic() - start) * 1000, 1)

            if response.status_code in _RETRYABLE_STATUS_CODES:
                last_error = f"HTTP {response.status_code}: {response.text}"
                _log_event(
                    logging.WARNING,
                    "slack_transient_http_error",
                    attempt=attempt,
                    status_code=response.status_code,
                    elapsed_ms=elapsed_ms,
                )
                if attempt < self._max_retries:
                    self._sleep_backoff(attempt)
                continue

            if response.status_code >= 400:
                # Not retryable: bad webhook URL, malformed payload, etc.
                _log_event(
                    logging.ERROR,
                    "slack_request_rejected",
                    status_code=response.status_code,
                    elapsed_ms=elapsed_ms,
                    body=response.text,
                )
                raise SlackAPIError(f"Slack rejected the request ({response.status_code}): {response.text}")

            _log_event(logging.INFO, "slack_message_sent", attempt=attempt, status_code=response.status_code, elapsed_ms=elapsed_ms)
            return

        _log_event(logging.ERROR, "slack_request_exhausted_retries", attempts=self._max_retries + 1, error=last_error)
        raise SlackAPIError(f"Slack request failed after {self._max_retries + 1} attempts: {last_error}")


def build_batch_summary_message(batch: BatchResult, airtable_base_url: Optional[str] = None) -> str:
    """
    Build the one final summary message for a batch: role, totals, and the
    Airtable reference link (when configured for this run).
    """
    lines = [
        f"*AI Recruiting OS — screening batch complete for {batch.role_title}*",
        f"Total CVs: {batch.total}  |  Completed: {batch.completed_count}  |  "
        f"Manual review: {batch.manual_review_count}  |  Errors: {batch.error_count}",
    ]
    if airtable_base_url:
        lines.append(f"Full results in Airtable: {airtable_base_url}")
    return "\n".join(lines)


def build_strong_fit_alert(item: BatchItemResult) -> Optional[str]:
    """
    Build a per-candidate alert for a completed "Strong Fit" item, or
    return None for anything else (manual review, error, or any other
    recommendation). Optional extra per the plan — callers decide whether
    to send these at all.
    """
    if item.status != "completed" or item.screening is None:
        return None
    if item.screening.score_result.recommendation != "Strong Fit":
        return None
    return (
        f"⭐ Strong Fit: *{item.screening.candidate_name}* for {item.screening.role_title} "
        f"(score {item.screening.score_result.score:.0f}, file: {item.source_file})"
    )


def notify_batch(
    batch: BatchResult,
    client: SlackClient,
    airtable_base_url: Optional[str] = None,
    send_strong_fit_alerts: bool = False,
) -> SlackNotifyResult:
    """
    Send the batch's Slack notification(s): always the summary message,
    optionally the per-candidate strong-fit alerts.

    The summary message is load-bearing — if it fails, status is "error".
    Each strong-fit alert is sent and isolated independently: one alert
    failing to send neither blocks the others nor downgrades a successful
    summary below "partial".
    """
    summary_text = build_batch_summary_message(batch, airtable_base_url)
    try:
        client.post_message(summary_text)
    except Exception as exc:  # noqa: BLE001 — isolate: a Slack outage must not fail the whole request
        _log_event(logging.ERROR, "slack_summary_failed", error=str(exc))
        return SlackNotifyResult(status="error", summary_sent=False, error=str(exc))

    if not send_strong_fit_alerts:
        return SlackNotifyResult(status="sent", summary_sent=True)

    attempted = 0
    sent = 0
    for item in batch.items:
        alert_text = build_strong_fit_alert(item)
        if alert_text is None:
            continue
        attempted += 1
        try:
            client.post_message(alert_text)
            sent += 1
        except Exception as exc:  # noqa: BLE001 — one alert failing must not affect the others
            _log_event(logging.WARNING, "slack_alert_failed", source_file=item.source_file, error=str(exc))

    status: str = "sent" if attempted == sent else "partial"
    return SlackNotifyResult(status=status, summary_sent=True, alerts_attempted=attempted, alerts_sent=sent)

import json
from dataclasses import dataclass

from app.knowledge.catalog import SERVICES, SEVERITIES
from app.llm.client import ChatMessage, client_for

SYSTEM = f"""You are the triage step for one alarm.
Choose the single service that owns it, and the severity.
Reply with one JSON object and no other text, in this shape:
{{"service":"...","severity":"..."}}

service must be one of: {", ".join(sorted(SERVICES))}
severity must be one of: {", ".join(sorted(SEVERITIES))}

sev1: customers cannot finish the action, the process is down, or almost every request fails.
sev2: the service is up, but many users are slowed or some requests fail.
sev3: a small delay or a warning, and most customers are fine.

When the alarm names several services, choose the one that failed first.
"""


class TriageError(Exception):
    """The model reply was not a catalog service and severity."""


@dataclass(frozen=True)
class Triage:
    """The service that failed first, its severity, and every catalog service the alarm names."""

    service: str
    severity: str
    primary_service: str = ""
    affected_services: tuple[str, ...] = ()


def affected_services(alarm: str, primary: str) -> list[str]:
    """Catalog names written in the alarm. The service that failed first is always first."""
    text = alarm.lower()
    found = [(text.index(name), name) for name in SERVICES if name in text]
    found.sort()
    names = [name for _, name in found]
    if primary in names:
        names.remove(primary)
    return [primary, *names]


def parse_triage(raw: str) -> Triage:
    """Pull one JSON object out of the reply and reject anything outside the catalog."""
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end < start:
        raise TriageError("reply was not JSON")
    try:
        data = json.loads(raw[start : end + 1])
    except json.JSONDecodeError as exc:
        raise TriageError("reply was not JSON") from exc
    service = str(data.get("service", "")).strip().lower()
    severity = str(data.get("severity", "")).strip().lower()
    if service not in SERVICES:
        raise TriageError(f"service {service!r} is not in the catalog")
    if severity not in SEVERITIES:
        raise TriageError(f"severity {severity!r} is not in the catalog")
    return Triage(service=service, severity=severity)


def triage_alarm(alarm: str) -> Triage:
    """Ask the triage model. One bad reply is sent back once. The second bad reply fails."""
    if not alarm.strip():
        raise TriageError("alarm is empty")
    client = client_for("triage")
    correction = ""
    last_error = "reply was not JSON"
    for _ in range(2):
        user = alarm.strip()
        if correction:
            user = f"{user}\n\nYour previous reply was rejected: {correction}\nReply again with only the JSON object."
        raw = client.complete(
            [ChatMessage("system", SYSTEM), ChatMessage("user", user)],
            max_tokens=80,
        )
        try:
            parsed = parse_triage(raw)
        except TriageError as exc:
            last_error = str(exc)
            correction = last_error
            continue
        names = affected_services(alarm, parsed.service)
        return Triage(
            service=parsed.service,
            severity=parsed.severity,
            primary_service=parsed.service,
            affected_services=tuple(names),
        )
    raise TriageError(last_error)
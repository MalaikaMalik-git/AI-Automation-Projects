import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.knowledge.catalog import SERVICES
from app.llm.client import ChatMessage, client_for

SYSTEM = """You write one customer message for an incident.
Reply with one JSON object and no other text, in this shape:
{"message":"..."}

Mention every affected service.
Do not name a company. A greeting is added later, once per company.
"""


class CustomerImpactError(Exception):
    """The message left out a service, or it named a company."""


def company_names(rows: list[tuple[str, str]], affected: list[str]) -> list[str]:
    """Company names mapped to any affected service. One name once, in row order."""
    wanted = set(affected)
    names: list[str] = []
    for company_name, service_name in rows:
        if service_name in wanted and company_name not in names:
            names.append(company_name)
    return names


def load_company_rows(db: Session) -> list[tuple[str, str]]:
    """The HubSpot map: company name, then the service that company depends on."""
    from app.models.company_service import CompanyService

    rows = db.scalars(select(CompanyService).order_by(CompanyService.id)).all()
    return [(row.company_name, row.service_name) for row in rows]


def emails_for(message: str, companies: list[str]) -> list[tuple[str, str]]:
    """One email per company. The other companies are not in that email."""
    body = message.strip()
    return [(company, f"Dear {company},\n\n{body}") for company in companies]


def _message(raw: str, affected: list[str], companies: list[str]) -> str:
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end < start:
        raise CustomerImpactError("reply was not JSON")
    try:
        data = json.loads(raw[start : end + 1])
    except json.JSONDecodeError as exc:
        raise CustomerImpactError("reply was not JSON") from exc
    message = str(data.get("message", "")).strip()
    if not message:
        raise CustomerImpactError("message is required")
    missing = [name for name in affected if name not in message]
    if missing:
        raise CustomerImpactError("missing " + ", ".join(missing))
    extra_services = [name for name in SERVICES if name in message and name not in affected]
    named = [name for name in companies if name in message]
    rejected = extra_services + named
    if rejected:
        raise CustomerImpactError("message names " + ", ".join(rejected))
    return message


def draft_message(alarm: str, primary: str, affected: list[str], companies: list[str]) -> str:
    """Ask for one message. Company names are not in the prompt."""
    model = client_for("customer_impact")
    correction = ""
    last_error = "reply was not JSON"
    for _ in range(2):
        user = (
            f"Alarm:\n{alarm.strip()}\n\n"
            f"Primary service: {primary}\n"
            f"Affected services: {', '.join(affected)}"
        )
        if correction:
            user = (
                f"{user}\n\nYour previous reply was rejected: {correction}\n"
                "Reply again with only the JSON object."
            )
        raw = model.complete(
            [ChatMessage("system", SYSTEM), ChatMessage("user", user)],
            max_tokens=400,
        )
        try:
            return _message(raw, affected, companies)
        except CustomerImpactError as exc:
            last_error = str(exc)
            correction = last_error
    raise CustomerImpactError(last_error)


def customer_emails(
    alarm: str,
    primary: str,
    affected: list[str],
    companies: list[str],
) -> list[tuple[str, str]]:
    """No companies means no email and no model call. Otherwise one email each."""
    if not companies:
        return []
    return emails_for(draft_message(alarm, primary, affected, companies), companies)
from dataclasses import dataclass

from app.agents.infra import InfraClient, client
from app.knowledge.chunk import chunk_document
from app.knowledge.loader import load_documents
from app.llm.client import ChatMessage, client_for

_ALLOWED = ("restart", "scale", "rollback")


@dataclass(frozen=True)
class Remediation:
    """What the allow-list decided. executed is true only after the mock ran."""

    status: str
    action: str
    risk: str
    executed: bool


def parse_action(reply: str) -> str | None:
    """One allow-listed word. none, a prohibition, or any other text is no action."""
    words = reply.strip().lower().split()
    if not words:
        return None
    word = words[0].strip(".,:;\"'")
    if word in _ALLOWED:
        return word
    return None


def parse_risk(reply: str) -> str | None:
    """One word, high or low. Anything else is not a risk."""
    words = reply.strip().lower().split()
    if not words:
        return None
    word = words[0].strip(".,:;\"'")
    if word in ("high", "low"):
        return word
    return None


def scale_risk(fix: str) -> str:
    """The model reads the Fix section and says whether this scale needs a person."""
    model = client_for("remediation")
    system = (
        "You are the remediation step. The action is scale. Read only the Fix section. "
        "Reply with one word and no other text: high or low. "
        "high means this scale needs a person, or the section describes it as high risk. "
        "low means the section calls this scale low risk, or says it can run without approval."
    )
    correction = ""
    for _ in range(2):
        user = f"Fix section:\n{fix}"
        if correction:
            user = f"{user}\n\nYour previous reply was rejected: {correction}\nReply with one word: high or low."
        reply = model.complete(
            [ChatMessage("system", system), ChatMessage("user", user)],
            max_tokens=8,
        )
        risk = parse_risk(reply)
        if risk is not None:
            return risk
        correction = f"{reply.strip()!r} is not high or low"
    return "high"


def risk_for(action: str, fix: str) -> str:
    """Restart is low. Rollback is high. Only scale asks the model."""
    if action == "rollback":
        return "high"
    if action == "restart":
        return "low"
    return scale_risk(fix)


def fix_text(document_id: str) -> str:
    """The Fix section of that one document. Other sections do not choose the action."""
    for document in load_documents():
        if document.id != document_id:
            continue
        for chunk in chunk_document(document):
            if chunk.section == "Fix":
                return chunk.text
        return ""
    return ""


def choose_action(fix: str) -> str | None:
    """Ask the remediation model for one word. The allow-list rejects anything else."""
    model = client_for("remediation")
    system = (
        "You are the remediation step. Read only the Fix section. "
        "Reply with one word and no other text: restart, scale, rollback, or none. "
        "Choose an action only when the section tells the reader to do it. "
        "A prohibition, such as do not restart, is not an action. "
        "If several actions are written, choose the first instruction that is restart, scale, or rollback. Skip an instruction that is not one of those three. "
        "Do not invent an action that is not written there."
    )
    correction = ""
    for _ in range(2):
        user = f"Fix section:\n{fix}"
        if correction:
            user = f"{user}\n\nYour previous reply was rejected: {correction}\nReply with one word: restart, scale, rollback, or none."
        reply = model.complete(
            [ChatMessage("system", system), ChatMessage("user", user)],
            max_tokens=16,
        )
        action = parse_action(reply)
        if action is not None or reply.strip().lower().startswith("none"):
            return action
        correction = f"{reply.strip()!r} is not restart, scale, rollback, or none"
    return None


def remediate(
    matched: bool,
    citation: str,
    service: str,
    infra: InfraClient = client,
) -> Remediation:
    """Ask for one Fix-section action, then run it only when it is low risk and allow-listed."""
    if not matched or " # " not in citation:
        return Remediation("Needs Manual Investigation", "", "", False)
    fix = fix_text(citation.split(" # ", 1)[0])
    action = choose_action(fix) if fix else None
    if action is None:
        return Remediation("Needs Manual Investigation", "", "", False)
    risk = risk_for(action, fix)
    if risk == "high":
        return Remediation("Needs Approval", action, risk, False)
    infra.execute(action, service)
    return Remediation("Executed", action, risk, True)
import json
from dataclasses import dataclass
from pathlib import Path

from app.llm.client import ChatMessage, client_for

SYSTEM = """You write the narrative of one postmortem.
Reply with one JSON object and no other text, in this shape:
{"timeline":["..."],"root_cause":"...","actions":["..."]}

Use only the facts you are given.
timeline is two to four short lines.
root_cause is one sentence. Copy the Citation value into that sentence character for character, including the spaces around #.
actions may mention only the action in the facts. If that action is empty, use an empty list.
Do not invent a runbook, a company, or an action.
"""

_ACTIONS = ("restart", "scale", "rollback")


class PostmortemError(Exception):
    """The model reply was not a usable timeline, root cause, and actions."""


@dataclass(frozen=True)
class Postmortem:
    service: str
    affected: tuple[str, ...]
    timeline: tuple[str, ...]
    root_cause: str
    actions: tuple[str, ...]


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap(text: str, width: int = 90) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        if len(current) + 1 + len(word) <= width:
            current = f"{current} {word}"
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def pdf_bytes(lines: list[str]) -> bytes:
    """One uncompressed page so the section titles stay readable in the file."""
    commands = ["BT", "/F1 11 Tf", "14 TL", "50 760 Td"]
    first = True
    for line in lines:
        shown = _escape(line.encode("latin-1", errors="replace").decode("latin-1"))
        if first:
            commands.append(f"({shown}) Tj")
            first = False
        else:
            commands.append(f"T* ({shown}) Tj")
    commands.append("ET")
    stream = "\n".join(commands).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{number} 0 obj\n".encode("ascii"))
        out.extend(body)
        out.extend(b"\nendobj\n")
    xref = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        out.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def document_lines(alarm: str, status: str, action: str, record: Postmortem, citation: str) -> list[str]:
    """The three sections, plus the facts code already knows."""
    source = citation if citation else "No reliable runbook."
    lines = [
        "Postmortem",
        f"Service: {record.service}",
        "Affected: " + ", ".join(record.affected),
        f"Alarm: {alarm}",
        f"Status: {status}" + (f" {action}" if action else ""),
        f"Source: {source}",
        "",
        "Timeline",
    ]
    lines.extend(f"- {line}" for line in record.timeline)
    lines.extend(["", "Root cause", record.root_cause, "", "Actions"])
    if record.actions:
        lines.extend(f"- {line}" for line in record.actions)
    else:
        lines.append("- none")
    wrapped: list[str] = []
    for line in lines:
        wrapped.extend(_wrap(line))
    return wrapped


def write_pdf(path: str | Path, lines: list[str]) -> None:
    Path(path).write_bytes(pdf_bytes(lines))


def _parse(raw: str, citation: str, action: str) -> tuple[tuple[str, ...], str, tuple[str, ...]]:
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end < start:
        raise PostmortemError("reply was not JSON")
    try:
        data = json.loads(raw[start : end + 1])
    except json.JSONDecodeError as exc:
        raise PostmortemError("reply was not JSON") from exc
    timeline = data.get("timeline")
    actions = data.get("actions")
    root_cause = str(data.get("root_cause", "")).strip()
    if not isinstance(timeline, list) or not isinstance(actions, list) or not root_cause:
        raise PostmortemError("timeline, root_cause, and actions are required")
    timeline_lines = tuple(str(line).strip() for line in timeline if str(line).strip())
    action_lines = tuple(str(line).strip() for line in actions if str(line).strip())
    if not timeline_lines:
        raise PostmortemError("timeline is empty")
    if citation not in root_cause:
        raise PostmortemError(f"root_cause must contain this text exactly: {citation}")
    kept: list[str] = []
    for line in action_lines:
        lowered = line.lower()
        if not action and any(word in lowered for word in _ACTIONS):
            raise PostmortemError("actions invent an action")
        if action and any(word in lowered for word in _ACTIONS if word != action):
            raise PostmortemError("actions name a different action")
        kept.append(line)
    if action and not any(action in line.lower() for line in kept):
        kept.insert(0, action)
    return timeline_lines, root_cause, tuple(kept)


def _ask(alarm: str, service: str, affected: list[str], citation: str, status: str, action: str) -> tuple[tuple[str, ...], str, tuple[str, ...]]:
    model = client_for("postmortem")
    correction = ""
    last_error = "reply was not JSON"
    for _ in range(2):
        user = (
            f"Alarm:\n{alarm.strip()}\n\n"
            f"Service: {service}\n"
            f"Affected: {', '.join(affected)}\n"
            f"Status: {status}\n"
            f"Action: {action or '(none)'}\n"
            f"Citation: {citation}"
        )
        if correction:
            user = f"{user}\n\nYour previous reply was rejected: {correction}\nReply again with only the JSON object."
        raw = model.complete(
            [ChatMessage("system", SYSTEM), ChatMessage("user", user)],
            max_tokens=400,
        )
        try:
            return _parse(raw, citation, action)
        except PostmortemError as exc:
            last_error = str(exc)
            correction = last_error
    raise PostmortemError(last_error)


def build_postmortem(
    alarm: str,
    service: str,
    affected: list[str],
    matched: bool,
    citation: str,
    status: str,
    action: str,
) -> Postmortem:
    """No matched runbook skips the model. The PDF is a record, not a library file."""
    if not matched or " # " not in citation:
        return Postmortem(service, tuple(affected), (alarm.strip(),), "No reliable runbook.", ())
    timeline, root_cause, actions = _ask(alarm, service, affected, citation, status, action)
    return Postmortem(service, tuple(affected), timeline, root_cause, actions)
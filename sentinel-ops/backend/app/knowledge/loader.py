from dataclasses import dataclass
from pathlib import Path

from app.knowledge.catalog import INCIDENT_TYPES, KINDS, SERVICES, SEVERITIES

KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge_base"
REQUIRED_FIELDS = ("id", "kind", "title", "service", "incident_type", "severity")
ALLOWED_VALUES = {
    "kind": KINDS,
    "service": SERVICES,
    "incident_type": INCIDENT_TYPES,
    "severity": SEVERITIES,
}


class KnowledgeError(Exception):
    """A document is missing a field, uses a value outside the catalog, or clashes with another."""


@dataclass(frozen=True)
class Document:
    id: str
    kind: str
    title: str
    service: str
    incident_type: str
    severity: str
    body: str
    path: Path


def _split_front_matter(text: str, path: Path) -> tuple[dict[str, str], str]:
    """Split the --- block of key: value lines from the markdown body under it."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise KnowledgeError(f"{path.name}: must start with a --- line")
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        raise KnowledgeError(f"{path.name}: front matter has no closing --- line")

    fields: dict[str, str] = {}
    for number, line in enumerate(lines[1:end], start=2):
        if not line.strip():
            continue
        key, sep, value = line.partition(":")
        if not sep:
            raise KnowledgeError(f"{path.name} line {number}: expected key: value")
        fields[key.strip()] = value.strip()

    body = "\n".join(lines[end + 1 :]).strip()
    return fields, body


def parse_document(path: Path) -> Document:
    fields, body = _split_front_matter(path.read_text(encoding="utf-8"), path)

    missing = [name for name in REQUIRED_FIELDS if not fields.get(name)]
    if missing:
        raise KnowledgeError(f"{path.name}: missing {', '.join(missing)}")
    if fields["id"] != path.stem:
        raise KnowledgeError(f"{path.name}: id {fields['id']!r} must match the file name")
    for name, allowed in ALLOWED_VALUES.items():
        if fields[name] not in allowed:
            raise KnowledgeError(
                f"{path.name}: {name} {fields[name]!r} is not one of {', '.join(sorted(allowed))}"
            )
    if not body:
        raise KnowledgeError(f"{path.name}: has metadata but no text")

    return Document(
        id=fields["id"],
        kind=fields["kind"],
        title=fields["title"],
        service=fields["service"],
        incident_type=fields["incident_type"],
        severity=fields["severity"],
        body=body,
        path=path,
    )


def load_documents(folder: Path = KNOWLEDGE_DIR) -> list[Document]:
    """Read every runbooks/*.md and postmortems/*.md. One bad file stops the whole load."""
    paths = sorted(folder.glob("*/*.md"))
    if not paths:
        raise KnowledgeError(f"No documents found under {folder}")

    documents: list[Document] = []
    seen: dict[str, Path] = {}
    for path in paths:
        document = parse_document(path)
        if path.parent.name != f"{document.kind}s":
            raise KnowledgeError(f"{path.name}: kind {document.kind} belongs in {document.kind}s/")
        if document.id in seen:
            raise KnowledgeError(f"{path.name}: id {document.id} already used by {seen[document.id].name}")
        seen[document.id] = path
        documents.append(document)
    return documents
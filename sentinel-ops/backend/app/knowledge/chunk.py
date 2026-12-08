from dataclasses import dataclass

from app.knowledge.loader import Document, KnowledgeError

MAX_CHARS = 2000


@dataclass(frozen=True)
class Chunk:
    """One section of a document, carrying the document's labels with it."""

    document_id: str
    kind: str
    title: str
    service: str
    incident_type: str
    severity: str
    section: str
    text: str


def chunk_document(document: Document) -> list[Chunk]:
    """Split on ## headings. Text before the first heading, or an empty section, is an error."""
    sections: list[tuple[str, list[str]]] = []
    name: str | None = None
    lines: list[str] = []
    preamble: list[str] = []

    for line in document.body.splitlines():
        if line.startswith("## "):
            if name is not None:
                sections.append((name, lines))
            name = line[3:].strip()
            lines = []
            continue
        if name is None:
            if line.strip():
                preamble.append(line)
            continue
        lines.append(line)

    if name is not None:
        sections.append((name, lines))
    if preamble:
        raise KnowledgeError(f"{document.id}: text before the first ## heading")
    if not sections:
        raise KnowledgeError(f"{document.id}: no ## sections")

    chunks: list[Chunk] = []
    for section, content in sections:
        text = "\n".join(content).strip()
        if not section:
            raise KnowledgeError(f"{document.id}: a ## heading is empty")
        if not text:
            raise KnowledgeError(f"{document.id}: section {section!r} is empty")
        if len(text) > MAX_CHARS:
            raise KnowledgeError(
                f"{document.id}: section {section!r} is {len(text)} characters, limit is {MAX_CHARS}"
            )
        chunks.append(
            Chunk(
                document_id=document.id,
                kind=document.kind,
                title=document.title,
                service=document.service,
                incident_type=document.incident_type,
                severity=document.severity,
                section=section,
                text=text,
            )
        )
    return chunks


def chunk_documents(documents: list[Document]) -> list[Chunk]:
    chunks: list[Chunk] = []
    for document in documents:
        chunks.extend(chunk_document(document))
    return chunks
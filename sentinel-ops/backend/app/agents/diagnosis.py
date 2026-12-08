from dataclasses import dataclass

from app.knowledge.chunk import Chunk
from app.knowledge.index import Hit, SearchIndex
from app.llm.client import ChatMessage, client_for

MIN_SCORE = 0.72

_index: SearchIndex | None = None


class DiagnosisError(Exception):
    """The diagnosis reply did not cite the chunk it was given."""


@dataclass(frozen=True)
class Diagnosis:
    """The search decision and the one sentence that cites it."""

    matched: bool
    citation: str
    summary: str
    score: float


def citation_for(hit: Hit) -> str:
    """The document id and the section, so a later step can point at the exact chunk."""
    return f"{hit.chunk.document_id} # {hit.chunk.section}"


def choose_hit(hits: list[Hit]) -> Hit | None:
    """The nearest chunk is a match only when its cosine score clears the minimum."""
    if not hits:
        return None
    best = hits[0]
    if best.score < MIN_SCORE:
        return None
    return best


def _get_index() -> SearchIndex:
    global _index
    if _index is None:
        _index = SearchIndex.build()
    return _index


def diagnose(alarm: str, service: str) -> Diagnosis:
    """Search that one service. Below the score, cite nothing and do not call the model."""
    hits = _get_index().search(alarm, service=service, limit=3)
    best_score = float(hits[0].score) if hits else 0.0
    hit = choose_hit(hits)
    if hit is None:
        return Diagnosis(False, "", "No reliable runbook.", best_score)
    citation = citation_for(hit)
    summary = _summarize(alarm, citation, hit.chunk)
    return Diagnosis(True, citation, summary, float(hit.score))


def _summarize(alarm: str, citation: str, chunk: Chunk) -> str:
    client = client_for("diagnosis")
    system = (
        "You are the diagnosis step. Use only the runbook section below. "
        "Write one sentence. Include the citation exactly as given. "
        "Do not add a fix that is not written in the section."
    )
    correction = ""
    last = ""
    for _ in range(2):
        user = f"Alarm: {alarm}\nCitation: {citation}\nSection:\n{chunk.text}"
        if correction:
            user = f"{user}\n\nYour previous reply was rejected: {correction}\nInclude the citation exactly."
        last = client.complete(
            [ChatMessage("system", system), ChatMessage("user", user)],
            max_tokens=120,
        ).strip()
        if citation in last:
            return last
        correction = f"the citation {citation} was missing"
    raise DiagnosisError(f"reply did not cite {citation}: {last}")
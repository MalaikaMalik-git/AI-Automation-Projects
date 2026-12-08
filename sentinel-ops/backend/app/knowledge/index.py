from dataclasses import dataclass

import faiss
import numpy as np
from fastembed import TextEmbedding

from app.knowledge.chunk import Chunk, chunk_documents
from app.knowledge.loader import load_documents

MODEL_NAME = "BAAI/bge-small-en-v1.5"


@dataclass(frozen=True)
class Hit:
    """One search result. The score is cosine similarity, from -1 to 1."""

    score: float
    chunk: Chunk


class SearchIndex:
    """Every chunk is one vector. The service filter is applied after the nearest-neighbour search."""

    def __init__(self, chunks: list[Chunk], vectors: np.ndarray, model: TextEmbedding) -> None:
        self.chunks = chunks
        self.model = model
        self.index = faiss.IndexFlatIP(vectors.shape[1])
        self.index.add(vectors)

    @classmethod
    def build(cls) -> "SearchIndex":
        chunks = chunk_documents(load_documents())
        model = TextEmbedding(model_name=MODEL_NAME)
        vectors = np.vstack(list(model.embed([_embed_text(chunk) for chunk in chunks]))).astype("float32")
        faiss.normalize_L2(vectors)
        return cls(chunks, vectors, model)

    def search(self, query: str, *, service: str | None = None, limit: int = 3) -> list[Hit]:
        query_vector = np.vstack(list(self.model.embed([query]))).astype("float32")
        faiss.normalize_L2(query_vector)
        scores, positions = self.index.search(query_vector, len(self.chunks))
        hits: list[Hit] = []
        for score, position in zip(scores[0], positions[0]):
            if position < 0:
                continue
            chunk = self.chunks[int(position)]
            if service is not None and chunk.service != service:
                continue
            hits.append(Hit(score=float(score), chunk=chunk))
            if len(hits) == limit:
                break
        return hits


def _embed_text(chunk: Chunk) -> str:
    """The labels are part of the vector, so a search can match the service and the section as well as the words."""
    return f"{chunk.service} {chunk.incident_type} {chunk.section}\n{chunk.title}\n{chunk.text}"
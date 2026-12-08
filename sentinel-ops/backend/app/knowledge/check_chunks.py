import sys
from collections import Counter

from app.knowledge.chunk import MAX_CHARS, chunk_documents
from app.knowledge.loader import KnowledgeError, load_documents

REQUIRED = ("document_id", "kind", "title", "service", "incident_type", "severity", "section", "text")


def main() -> int:
    try:
        documents = load_documents()
        chunks = chunk_documents(documents)
    except KnowledgeError as exc:
        print(f"FAIL  {exc}")
        return 1

    per_document = Counter(chunk.document_id for chunk in chunks)
    lengths = [len(chunk.text) for chunk in chunks]
    missing = [
        f"{chunk.document_id}#{chunk.section} missing {name}"
        for chunk in chunks
        for name in REQUIRED
        if not getattr(chunk, name)
    ]

    print(f"documents {len(documents)}")
    print(f"chunks    {len(chunks)}")
    print(f"shortest  {min(lengths)} characters")
    print(f"longest   {max(lengths)} characters (limit {MAX_CHARS})")
    print("per doc   " + ", ".join(f"{doc_id}={per_document[doc_id]}" for doc_id in sorted(per_document)))

    problems: list[str] = []
    if len(chunks) < len(documents):
        problems.append("a document produced no chunks")
    problems.extend(missing)
    for problem in problems:
        print(f"FAIL  {problem}")
    if problems:
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
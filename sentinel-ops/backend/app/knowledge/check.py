import sys
from collections import Counter

from app.knowledge.catalog import INCIDENT_TYPES, SERVICES
from app.knowledge.loader import KNOWLEDGE_DIR, KnowledgeError, load_documents

MIN_DOCUMENTS = 15
MAX_DOCUMENTS = 20


def main() -> int:
    try:
        documents = load_documents()
    except KnowledgeError as exc:
        print(f"FAIL  {exc}")
        return 1

    kinds = Counter(document.kind for document in documents)
    services = Counter(document.service for document in documents)
    types = Counter(document.incident_type for document in documents)

    print(f"folder    {KNOWLEDGE_DIR}")
    print(f"total     {len(documents)}  (runbooks {kinds['runbook']}, postmortems {kinds['postmortem']})")
    print("services  " + ", ".join(f"{name}={services[name]}" for name in sorted(SERVICES)))
    print("types     " + ", ".join(f"{name}={types[name]}" for name in sorted(INCIDENT_TYPES)))

    problems: list[str] = []
    if not MIN_DOCUMENTS <= len(documents) <= MAX_DOCUMENTS:
        problems.append(f"expected {MIN_DOCUMENTS}-{MAX_DOCUMENTS} documents, found {len(documents)}")
    if not kinds["postmortem"]:
        problems.append("no postmortems")
    problems += [f"no document for service {name}" for name in sorted(SERVICES) if not services[name]]
    problems += [f"no document for incident type {name}" for name in sorted(INCIDENT_TYPES) if not types[name]]

    for problem in problems:
        print(f"FAIL  {problem}")
    if problems:
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
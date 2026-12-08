import sys

from app.knowledge.index import SearchIndex

CASES = (
    {
        "service": "checkout-api",
        "query": "checkout p95 latency is above 2 seconds and the Place order button is slow",
        "expect": "rb-checkout-api-latency",
    },
    {
        "service": "orders-db",
        "query": "orders database reports too many clients already and remaining connection slots are reserved",
        "expect": "rb-orders-db-exhaustion",
    },
    {
        "service": "payments-worker",
        "query": "payments provider errors caused a retry storm and checkout and orders became slow",
        "expect": "rb-payments-worker-cascade",
    },
    {
        "service": "auth-service",
        "query": "login returns HTTP 503 and auth-service health checks are failing",
        "expect": "rb-auth-service-crash",
    },
)


def main() -> int:
    index = SearchIndex.build()
    print(f"chunks   {len(index.chunks)}")
    failed = False
    for case in CASES:
        hits = index.search(case["query"], service=case["service"], limit=3)
        found = [hit.chunk.document_id for hit in hits]
        ok = case["expect"] in found
        failed = failed or not ok
        print(("PASS  " if ok else "FAIL  ") + case["expect"])
        for rank, hit in enumerate(hits, start=1):
            print(f"        {rank}. {hit.score:.3f}  {hit.chunk.document_id}  {hit.chunk.section}")
        if not hits:
            print("        no hits for that service")
    if failed:
        print("FAIL")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
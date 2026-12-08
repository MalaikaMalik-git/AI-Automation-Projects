import sys

from app.agents.graph import build_graph
from app.agents.triage import TriageError, parse_triage

CASES = (
    {
        "alarm": "checkout-api returns HTTP 500 on every Place order request. No customer can pay.",
        "service": "checkout-api",
        "severity": {"sev1"},
    },
    {
        "alarm": "search-api p95 is 800ms. Results still come back. A few shoppers notice the delay and most do not.",
        "service": "search-api",
        "severity": {"sev2", "sev3"},
    },
    {
        "alarm": "payments-worker pods are crash-looping and the payment queue is not draining. Customers stay on Payment pending.",
        "service": "payments-worker",
        "severity": {"sev1"},
    },
)


def main() -> int:
    failed = False
    for raw, label in (
        ('{"service":"billing-api","severity":"sev1"}', "service billing-api"),
        ('{"service":"checkout-api","severity":"low"}', "severity low"),
    ):
        try:
            parse_triage(raw)
        except TriageError as exc:
            print(f"PASS  rejected {label}: {exc}")
        else:
            print(f"FAIL  accepted {label}")
            failed = True

    graph = build_graph()
    for case in CASES:
        try:
            state = graph.invoke({"alarm": case["alarm"], "service": "", "severity": ""})
        except TriageError as exc:
            print(f"FAIL  {case['service']}: {exc}")
            failed = True
            continue
        service_ok = state["service"] == case["service"]
        severity_ok = state["severity"] in case["severity"]
        ok = service_ok and severity_ok
        failed = failed or not ok
        print(("PASS  " if ok else "FAIL  ") + f"{state['service']} {state['severity']}")
        if not service_ok:
            print(f"        expected service {case['service']}")
        if not severity_ok:
            print(f"        expected severity one of {', '.join(sorted(case['severity']))}")
    if failed:
        print("FAIL")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
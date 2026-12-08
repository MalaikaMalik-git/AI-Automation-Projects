import sys

from app.agents.diagnosis import MIN_SCORE, choose_hit, citation_for
from app.agents.graph import build_graph
from app.knowledge.chunk import Chunk
from app.knowledge.index import Hit

CASES = (
    {
        "alarm": "checkout-api pods restart repeatedly and Kubernetes shows CrashLoopBackOff. Customers cannot place orders.",
        "document": "rb-checkout-api-crash",
        "matched": True,
    },
    {
        "alarm": "payments-worker pods are crash-looping and the payment queue is not draining. Customers stay on Payment pending.",
        "document": "rb-payments-worker-crash",
        "matched": True,
    },
    {
        "alarm": "notification-worker the kettle boiled over in the staff kitchen and the fridge light is flickering.",
        "document": "",
        "matched": False,
    },
)


def _hit(score: float) -> Hit:
    chunk = Chunk(
        document_id="rb-example",
        kind="runbook",
        title="Example",
        service="checkout-api",
        incident_type="crash",
        severity="sev1",
        section="Fix",
        text="Restart the service.",
    )
    return Hit(score=score, chunk=chunk)


def main() -> int:
    failed = False
    weak = choose_hit([_hit(MIN_SCORE - 0.01)])
    strong = choose_hit([_hit(MIN_SCORE)])
    if weak is not None:
        print(f"FAIL  score {MIN_SCORE - 0.01:.2f} was accepted")
        failed = True
    else:
        print(f"PASS  score below {MIN_SCORE:.2f} is not a match")
    if strong is None or citation_for(strong) != "rb-example # Fix":
        print(f"FAIL  score {MIN_SCORE:.2f} was rejected")
        failed = True
    else:
        print(f"PASS  score {MIN_SCORE:.2f} cites rb-example # Fix")

    graph = build_graph()
    blank = {
        "alarm": "",
        "service": "",
        "severity": "",
        "matched": False,
        "citation": "",
        "summary": "",
        "score": 0.0,
    }
    for case in CASES:
        state = graph.invoke({**blank, "alarm": case["alarm"]})
        if case["matched"]:
            ok = state["matched"] is True and state["citation"].startswith(case["document"] + " #")
            ok = ok and case["document"] in state["summary"]
        else:
            ok = state["matched"] is False and state["citation"] == ""
        failed = failed or not ok
        label = "MATCH" if state["matched"] else "NO MATCH"
        print(("PASS  " if ok else "FAIL  ") + f"{label}  {state['score']:.3f}  {state['citation']}")
        if state["summary"]:
            print(f"        {state['summary']}")
        if not ok and case["matched"]:
            print(f"        expected citation starting {case['document']} #")
    if failed:
        print("FAIL")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
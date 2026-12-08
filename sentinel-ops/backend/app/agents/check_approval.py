import sys

from langgraph.checkpoint.memory import InMemorySaver

from app.agents.graph import build_graph
from app.agents.slack import poster

BLANK = {
    "alarm": "",
    "service": "",
    "severity": "",
    "matched": False,
    "citation": "",
    "summary": "",
    "score": 0.0,
    "status": "",
    "action": "",
    "risk": "",
    "executed": False,
}

CASES = (
    {
        "thread": "rollback",
        "status": "Needs Approval",
        "service": "checkout-api",
        "action": "rollback",
        "risk": "high",
        "executed": False,
        "pauses": True,
        "label": "rollback pauses for approval",
    },
    {
        "thread": "scale",
        "status": "Needs Approval",
        "service": "payments-worker",
        "action": "scale",
        "risk": "high",
        "executed": False,
        "pauses": True,
        "label": "scale pauses for approval",
    },
    {
        "thread": "restart",
        "status": "Executed",
        "service": "checkout-api",
        "action": "restart",
        "risk": "low",
        "executed": True,
        "pauses": False,
        "label": "restart does not pause",
    },
    {
        "thread": "manual",
        "status": "Needs Manual Investigation",
        "service": "notification-worker",
        "action": "",
        "risk": "",
        "executed": False,
        "pauses": False,
        "label": "manual investigation does not pause",
    },
)


def expect(ok: bool, label: str) -> bool:
    print(("PASS  " if ok else "FAIL  ") + label)
    return not ok


def continue_after_remediation(thread_id: str, state: dict) -> tuple:
    """Start from the state remediation already wrote, then run the new nodes."""
    graph = build_graph(InMemorySaver())
    config = {"configurable": {"thread_id": thread_id}}
    graph.update_state(config, state, as_node="remediation")
    result = graph.invoke(None, config)
    return graph, config, result


def main() -> int:
    failed = False
    poster.calls.clear()
    poster.post_approval("checkout-api", "rollback", "high")
    failed = expect(
        poster.calls
        == [
            {
                "text": "checkout-api needs approval to rollback. Risk is high.",
                "buttons": ("Approve", "Reject"),
            }
        ],
        "approval message has Approve and Reject",
    ) or failed

    for case in CASES:
        poster.calls.clear()
        state = {
            **BLANK,
            "service": case["service"],
            "status": case["status"],
            "action": case["action"],
            "risk": case["risk"],
            "executed": case["executed"],
        }
        graph, config, result = continue_after_remediation(case["thread"], state)
        paused = result.get("__interrupt__") or []
        if case["pauses"]:
            ok = (
                graph.get_state(config).next == ("wait_approval",)
                and len(paused) == 1
                and paused[0].value
                == {
                    "service": case["service"],
                    "action": case["action"],
                    "risk": case["risk"],
                }
                and poster.calls
                == [
                    {
                        "text": (
                            f"{case['service']} needs approval to {case['action']}. "
                            f"Risk is {case['risk']}."
                        ),
                        "buttons": ("Approve", "Reject"),
                    }
                ]
                and result["status"] == "Needs Approval"
                and result["executed"] is False
            )
        else:
            ok = (
                graph.get_state(config).next == ()
                and result.get("__interrupt__") is None
                and poster.calls == []
                and result["status"] == case["status"]
                and result["executed"] is case["executed"]
            )
        failed = expect(ok, case["label"]) or failed
        if not ok:
            print(f"        next {graph.get_state(config).next}")
            print(f"        calls {poster.calls}")
    if failed:
        print("FAIL")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
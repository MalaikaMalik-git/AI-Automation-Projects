import sys

from app.agents.graph import build_graph
from app.agents.infra import InfraError, client
from app.agents.remediation import parse_action, remediate

CASES = (
    {
        "alarm": "checkout-api pods restart repeatedly and Kubernetes shows CrashLoopBackOff. Customers cannot place orders.",
        "status": "Executed",
        "action": "restart",
        "risk": "low",
        "executed": True,
        "call": ("restart", "checkout-api"),
    },
    {
        "alarm": "notification-worker the kettle boiled over in the staff kitchen and the fridge light is flickering.",
        "status": "Needs Manual Investigation",
        "action": "",
        "risk": "",
        "executed": False,
        "call": None,
    },
)


def expect(ok: bool, label: str) -> bool:
    print(("PASS  " if ok else "FAIL  ") + label)
    return not ok


def main() -> int:
    failed = False
    failed = expect(parse_action("delete the queue") is None, "delete is not an action") or failed
    failed = expect(parse_action("none") is None, "none is not an action") or failed
    failed = expect(parse_action("Restart.") == "restart", "restart is allow-listed") or failed
    try:
        client.execute("delete", "checkout-api")
    except InfraError as exc:
        failed = expect(True, f"rejected delete: {exc}") or failed
    else:
        failed = expect(False, "accepted delete") or failed
    client.calls.clear()

    manual = remediate(False, "", "checkout-api")
    failed = expect(
        manual.status == "Needs Manual Investigation" and client.calls == [],
        "no match does not call the model or the allow-list",
    ) or failed

    client.calls.clear()
    crash = remediate(True, "rb-checkout-api-crash # Symptoms", "checkout-api")
    failed = expect(
        crash.status == "Executed"
        and crash.action == "restart"
        and crash.risk == "low"
        and client.calls == [("restart", "checkout-api")],
        f"checkout crash restarts checkout-api ({crash.action or 'none'})",
    ) or failed

    client.calls.clear()
    deploy = remediate(True, "rb-checkout-api-bad-deploy # Symptoms", "checkout-api")
    failed = expect(
        deploy.status == "Needs Approval"
        and deploy.action == "rollback"
        and deploy.risk == "high"
        and deploy.executed is False
        and client.calls == [],
        f"rollback waits ({deploy.action or 'none'})",
    ) or failed

    client.calls.clear()
    cascade = remediate(True, "rb-payments-worker-cascade # Fix", "payments-worker")
    failed = expect(
        cascade.status == "Needs Approval"
        and cascade.action == "scale"
        and cascade.risk == "high"
        and client.calls == [],
        f"cascade scale waits ({cascade.action or 'none'})",
    ) or failed

    client.calls.clear()
    false_positive = remediate(
        True,
        "rb-notification-worker-false-positive # Fix",
        "notification-worker",
    )
    failed = expect(
        false_positive.status == "Needs Manual Investigation" and client.calls == [],
        f"false positive runs nothing ({false_positive.action or 'none'})",
    ) or failed

    graph = build_graph()
    blank = {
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
    for case in CASES:
        client.calls.clear()
        state = graph.invoke({**blank, "alarm": case["alarm"]})
        ok = (
            state["status"] == case["status"]
            and state["action"] == case["action"]
            and state["risk"] == case["risk"]
            and state["executed"] is case["executed"]
        )
        if case["call"] is None:
            ok = ok and client.calls == []
        else:
            ok = ok and client.calls == [case["call"]]
        failed = expect(ok, f"{state['status']} {state['action']} {state['risk']}".rstrip()) or failed
        if not ok:
            print(f"        calls {client.calls}")
    if failed:
        print("FAIL")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
import sys

from fastapi.testclient import TestClient

from app.agents.approval import approval_graph
from app.agents.infra import client
from app.agents.slack import poster
from app.main import app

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

ROLLBACK = {
    **BLANK,
    "alarm": "checkout-api error rate rose after the last deploy.",
    "service": "checkout-api",
    "severity": "sev1",
    "matched": True,
    "citation": "rb-checkout-api-bad-deploy # Fix",
    "summary": "Roll back the deploy.",
    "score": 0.84,
    "status": "Needs Approval",
    "action": "rollback",
    "risk": "high",
    "executed": False,
}

SCALE = {
    **BLANK,
    "alarm": "payments-worker retries are piling onto orders-db.",
    "service": "payments-worker",
    "severity": "sev1",
    "matched": True,
    "citation": "rb-payments-worker-cascade # Fix",
    "summary": "Scale the worker down.",
    "score": 0.81,
    "status": "Needs Approval",
    "action": "scale",
    "risk": "high",
    "executed": False,
}


def expect(ok: bool, label: str) -> bool:
    print(("PASS  " if ok else "FAIL  ") + label)
    return not ok


def pause(thread_id: str, state: dict) -> dict:
    """Stop on wait_approval with the remediation state already saved."""
    config = {"configurable": {"thread_id": thread_id}}
    approval_graph.update_state(config, state, as_node="remediation")
    approval_graph.invoke(None, config)
    return config


def kept(config: dict, seed: dict, status: str, executed: bool) -> bool:
    """The click may change status and executed. The earlier fields stay."""
    values = approval_graph.get_state(config).values
    return (
        approval_graph.get_state(config).next == ()
        and values["alarm"] == seed["alarm"]
        and values["citation"] == seed["citation"]
        and values["service"] == seed["service"]
        and values["action"] == seed["action"]
        and values["risk"] == seed["risk"]
        and values["status"] == status
        and values["executed"] is executed
    )


def main() -> int:
    failed = False
    poster.calls.clear()
    client.calls.clear()
    rollback_config = pause("rollback-click", ROLLBACK)
    scale_config = pause("scale-click", SCALE)
    http = TestClient(app)

    refused = http.post("/approvals/rollback-click", json={"decision": "delete"})
    failed = expect(
        refused.status_code == 400
        and approval_graph.get_state(rollback_config).next == ("wait_approval",)
        and client.calls == [],
        "delete does not resume the pause",
    ) or failed

    approved = http.post("/approvals/rollback-click", json={"decision": "approve"})
    body = approved.json()
    failed = expect(
        approved.status_code == 200
        and kept(rollback_config, ROLLBACK, "Executed", True)
        and client.calls == [("rollback", "checkout-api")]
        and body["alarm"] == ROLLBACK["alarm"]
        and body["citation"] == ROLLBACK["citation"]
        and body["status"] == "Executed",
        "approve keeps the alarm and runs the mock",
    ) or failed

    rejected = http.post("/approvals/scale-click", json={"decision": "reject"})
    body = rejected.json()
    failed = expect(
        rejected.status_code == 200
        and kept(scale_config, SCALE, "Rejected", False)
        and client.calls == [("rollback", "checkout-api")]
        and body["alarm"] == SCALE["alarm"]
        and body["citation"] == SCALE["citation"]
        and body["status"] == "Rejected",
        "reject keeps the alarm and does not run the mock",
    ) or failed

    again = http.post("/approvals/rollback-click", json={"decision": "approve"})
    missing = http.post("/approvals/missing-thread", json={"decision": "approve"})
    failed = expect(
        again.status_code == 409
        and missing.status_code == 409
        and client.calls == [("rollback", "checkout-api")]
        and len(poster.calls) == 2,
        "a finished thread is not waiting",
    ) or failed

    if failed:
        print("FAIL")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
import sys

from fastapi.testclient import TestClient

from app.agents import graph as graph_module
from app.agents.approval import approval_graph
from app.agents.infra import client
from app.agents.slack import poster
from app.main import app

KITCHEN = "notification-worker the kettle boiled over in the staff kitchen and the fridge light is flickering."
CASCADE = "checkout-api latency and orders-db connections rose after payments-worker failed first."
CITATION = "rb-payments-worker-cascade # Fix"
AFFECTED = ["payments-worker", "checkout-api", "orders-db"]
ROWS = (
    ("Acme Freight", "checkout-api"),
    ("Acme Freight", "orders-db"),
    ("Beta Retail", "search-api"),
    ("Cascade Co", "payments-worker"),
)


def expect(ok: bool, label: str) -> bool:
    print(("PASS  " if ok else "FAIL  ") + label)
    return not ok


def seed(thread_id: str, state: dict) -> dict:
    """Start from the state remediation already wrote."""
    config = {"configurable": {"thread_id": thread_id}}
    approval_graph.update_state(config, state, as_node="remediation")
    approval_graph.invoke(None, config)
    return config


def main() -> int:
    failed = False
    graph_module.load_company_rows = lambda db: list(ROWS)
    poster.calls.clear()
    client.calls.clear()

    manual_config = seed(
        "path-manual",
        {
            "alarm": KITCHEN,
            "service": "notification-worker",
            "primary_service": "notification-worker",
            "affected_services": ["notification-worker"],
            "severity": "sev3",
            "matched": False,
            "citation": "",
            "summary": "",
            "score": 0.0,
            "status": "Needs Manual Investigation",
            "action": "",
            "risk": "",
            "executed": False,
        },
    )
    manual = approval_graph.get_state(manual_config)
    manual_pdf = manual.values.get("postmortem_pdf", "")
    failed = expect(
        manual.next == ()
        and manual.values["status"] == "Needs Manual Investigation"
        and manual.values["executed"] is False
        and manual.values["emails"] == []
        and manual_pdf.startswith("%PDF")
        and "No reliable runbook." in manual_pdf
        and "Timeline" in manual_pdf
        and "restart" not in manual_pdf
        and poster.calls == []
        and client.calls == [],
        "manual investigation stores a record and does not pause",
    ) or failed

    poster.calls.clear()
    scale_config = seed(
        "path-scale",
        {
            "alarm": CASCADE,
            "service": "payments-worker",
            "primary_service": "payments-worker",
            "affected_services": list(AFFECTED),
            "severity": "sev1",
            "matched": True,
            "citation": CITATION,
            "summary": "Scale the worker down.",
            "score": 0.81,
            "status": "Needs Approval",
            "action": "scale",
            "risk": "high",
            "executed": False,
        },
    )
    paused = approval_graph.get_state(scale_config)
    failed = expect(
        paused.next == ("wait_approval",)
        and not paused.values.get("postmortem_pdf")
        and len(poster.calls) == 1
        and client.calls == [],
        "scale pauses before the emails and the PDF",
    ) or failed

    http = TestClient(app)
    approved = http.post("/approvals/path-scale", json={"decision": "approve"})
    if approved.status_code != 200:
        failed = expect(False, f"approve continues the same thread: {approved.status_code} {approved.text}") or failed
    else:
        finished = approval_graph.get_state(scale_config)
        values = finished.values
        emails = values.get("emails") or []
        pdf = values.get("postmortem_pdf") or ""
        bodies_ok = len(emails) == 2 and [item["company"] for item in emails] == ["Acme Freight", "Cascade Co"]
        for item in emails:
            body = item["body"]
            others = [company for company in ("Acme Freight", "Cascade Co") if company != item["company"]]
            if not all(name in body for name in AFFECTED) or any(other in body for other in others):
                bodies_ok = False
        failed = expect(
            finished.next == ()
            and approved.json()["status"] == "Executed"
            and values["status"] == "Executed"
            and values["executed"] is True
            and client.calls == [("scale", "payments-worker")]
            and values["alarm"] == CASCADE
            and values["citation"] == CITATION
            and bodies_ok,
            "approve stores one email per company",
        ) or failed
        if not bodies_ok:
            print(f"        {emails}")
        pdf_ok = (
            pdf.startswith("%PDF")
            and "Timeline" in pdf
            and "Root cause" in pdf
            and "Actions" in pdf
            and CITATION in pdf
            and "Executed" in pdf
            and "payments-worker" in pdf
        )
        failed = expect(pdf_ok, "approve stores the postmortem for the final status") or failed
        if not pdf_ok:
            print(pdf[:500])

    if failed:
        print("FAIL")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
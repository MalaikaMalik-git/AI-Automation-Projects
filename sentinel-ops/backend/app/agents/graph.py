from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents.customers import company_names, customer_emails, load_company_rows
from app.agents.diagnosis import diagnose
from app.agents.infra import client
from app.agents.postmortem import build_postmortem, document_lines, pdf_bytes
from app.agents.remediation import remediate
from app.agents.slack import poster
from app.agents.triage import triage_alarm


class AgentState(TypedDict):
    """What the graph remembers. Triage fills service, primary_service, and affected_services."""

    alarm: str
    service: str
    primary_service: str
    affected_services: list[str]
    severity: str
    matched: bool
    citation: str
    summary: str
    score: float
    status: str
    action: str
    risk: str
    executed: bool
    emails: list[dict]
    postmortem_pdf: str


def triage_node(state: AgentState) -> dict:
    """Read the alarm. service and primary_service are the one that failed first."""
    result = triage_alarm(state["alarm"])
    return {
        "service": result.service,
        "severity": result.severity,
        "primary_service": result.primary_service,
        "affected_services": list(result.affected_services),
    }


def diagnosis_node(state: AgentState) -> dict:
    """Search the primary service only, then cite the chunk or record that nothing matched."""
    result = diagnose(state["alarm"], state["service"])
    return {
        "matched": result.matched,
        "citation": result.citation,
        "summary": result.summary,
        "score": result.score,
    }


def remediation_node(state: AgentState) -> dict:
    """Call the allow-list only for a low-risk action from the matched Fix section."""
    result = remediate(state["matched"], state["citation"], state["service"])
    return {
        "status": result.status,
        "action": result.action,
        "risk": result.risk,
        "executed": result.executed,
    }


def after_remediation(state: AgentState) -> str:
    """Needs Approval pauses. Every other status goes on to the record."""
    if state["status"] == "Needs Approval":
        return "slack_approval"
    return "customer_impact"


def slack_approval_node(state: AgentState) -> dict:
    """Record Approve and Reject. Sending the message to Slack is Day 8."""
    if state["status"] != "Needs Approval":
        return {}
    poster.post_approval(state["service"], state["action"], state["risk"])
    return {}


def wait_approval_node(state: AgentState) -> dict:
    """Pause until the callback sends approve or reject. Approve runs the mock."""
    if state["status"] != "Needs Approval":
        return {}
    decision = interrupt(
        {
            "service": state["service"],
            "action": state["action"],
            "risk": state["risk"],
        }
    )
    if decision == "approve":
        client.execute(state["action"], state["service"])
        return {"status": "Executed", "executed": True}
    if decision == "reject":
        return {"status": "Rejected", "executed": False}
    return {}


def customer_impact_node(state: AgentState) -> dict:
    """Store one email per mapped company. Nothing is sent."""
    if state.get("affected_services") is None:
        return {}
    from app.db import SessionLocal

    affected = list(state["affected_services"])
    primary = state.get("primary_service") or state["service"]
    with SessionLocal() as db:
        rows = load_company_rows(db)
    companies = company_names(rows, affected)
    pairs = customer_emails(state["alarm"], primary, affected, companies)
    return {"emails": [{"company": company, "body": body} for company, body in pairs]}


def postmortem_node(state: AgentState) -> dict:
    """Write the PDF from the final status. It is a record, not a library file."""
    if state.get("affected_services") is None:
        return {}
    affected = list(state["affected_services"])
    service = state.get("primary_service") or state["service"]
    record = build_postmortem(
        state["alarm"],
        service,
        affected,
        state["matched"],
        state["citation"],
        state["status"],
        state["action"],
    )
    lines = document_lines(state["alarm"], state["status"], state["action"], record, state["citation"])
    return {"postmortem_pdf": pdf_bytes(lines).decode("latin-1")}


def build_graph(checkpointer=None):
    """Five agents. High risk pauses, then the same thread writes the emails and the PDF."""
    graph = StateGraph(AgentState)
    graph.add_node("triage", triage_node)
    graph.add_node("diagnosis", diagnosis_node)
    graph.add_node("remediation", remediation_node)
    graph.add_node("slack_approval", slack_approval_node)
    graph.add_node("wait_approval", wait_approval_node)
    graph.add_node("customer_impact", customer_impact_node)
    graph.add_node("postmortem", postmortem_node)
    graph.add_edge(START, "triage")
    graph.add_edge("triage", "diagnosis")
    graph.add_edge("diagnosis", "remediation")
    graph.add_conditional_edges(
        "remediation",
        after_remediation,
        {"slack_approval": "slack_approval", "customer_impact": "customer_impact"},
    )
    graph.add_edge("slack_approval", "wait_approval")
    graph.add_edge("wait_approval", "customer_impact")
    graph.add_edge("customer_impact", "postmortem")
    graph.add_edge("postmortem", END)
    return graph.compile(checkpointer=checkpointer)


graph = build_graph()
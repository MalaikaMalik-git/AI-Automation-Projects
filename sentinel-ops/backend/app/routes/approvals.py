from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.agents.approval import DecisionError, NotWaiting, resume

router = APIRouter()


class Decision(BaseModel):
    decision: str


@router.post("/approvals/{thread_id}")
def post_decision(thread_id: str, body: Decision) -> dict:
    """The click. Same thread, same saved state."""
    try:
        state = resume(thread_id, body.decision)
    except DecisionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except NotWaiting:
        raise HTTPException(status_code=409, detail="this thread is not waiting for approval") from None
    return {
        "status": state["status"],
        "service": state["service"],
        "action": state["action"],
        "risk": state["risk"],
        "executed": state["executed"],
        "alarm": state["alarm"],
        "citation": state["citation"],
    }
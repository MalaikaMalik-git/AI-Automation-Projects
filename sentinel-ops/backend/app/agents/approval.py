from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app.agents.graph import build_graph


class DecisionError(Exception):
    """The click was not approve or reject."""


class NotWaiting(Exception):
    """This thread is not paused for approval."""


memory = InMemorySaver()
approval_graph = build_graph(memory)


def resume(thread_id: str, decision: str) -> dict:
    """Continue one paused thread. approve runs the mock. reject does not."""
    if decision not in ("approve", "reject"):
        raise DecisionError(f"{decision} is not approve or reject")
    config = {"configurable": {"thread_id": thread_id}}
    if approval_graph.get_state(config).next != ("wait_approval",):
        raise NotWaiting(thread_id)
    return approval_graph.invoke(Command(resume=decision), config)
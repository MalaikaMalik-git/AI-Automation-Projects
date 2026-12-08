import sys

from app.llm.client import LLMError, ChatMessage, client_for, configured_providers


def main() -> int:
    try:
        client_for("not-an-agent")
    except LLMError as exc:
        print(f"unknown agent rejected: {exc}")
    else:
        print("FAIL  unknown agent was accepted")
        return 1

    print("providers " + " ".join(f"{agent}={provider}" for agent, provider in configured_providers()))
    print("agent     triage")
    try:
        reply = client_for("triage").complete(
            [
                ChatMessage("system", "You answer with one word and nothing else."),
                ChatMessage("user", "Reply with the single word pong."),
            ],
            max_tokens=64,
        )
    except LLMError as exc:
        print(f"FAIL  {exc}")
        return 1
    print(f"reply     {reply!r}")
    if "pong" not in reply.lower():
        print("FAIL  reply did not contain pong")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
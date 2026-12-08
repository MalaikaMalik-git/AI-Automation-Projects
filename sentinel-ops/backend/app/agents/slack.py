class SlackClient:
    """Records the Approve / Reject message. It does not call Slack yet."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def post_approval(self, service: str, action: str, risk: str) -> None:
        """Record one approval request for one service."""
        self.calls.append(
            {
                "text": f"{service} needs approval to {action}. Risk is {risk}.",
                "buttons": ("Approve", "Reject"),
            }
        )


poster = SlackClient()
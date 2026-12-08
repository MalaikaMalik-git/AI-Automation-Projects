class InfraError(Exception):
    """The action is not one of restart, scale, or rollback."""


class InfraClient:
    """A stand-in for the cluster. It records the call and changes nothing real."""

    ALLOWED = ("restart", "scale", "rollback")

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def execute(self, action: str, service: str) -> None:
        """Record one allow-listed action for one service."""
        if action not in self.ALLOWED:
            raise InfraError(f"{action} is not on the allow-list")
        self.calls.append((action, service))


client = InfraClient()
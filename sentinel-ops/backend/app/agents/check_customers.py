import sys

from app.agents.customers import company_names, customer_emails, emails_for
from app.agents.graph import triage_node
from app.agents.triage import Triage, TriageError, affected_services, parse_triage

CASCADE = (
    "checkout-api latency and orders-db connections rose after payments-worker failed first."
)
ROWS = (
    ("Acme Freight", "checkout-api"),
    ("Acme Freight", "orders-db"),
    ("Beta Retail", "search-api"),
    ("Cascade Co", "payments-worker"),
)


def expect(ok: bool, label: str) -> bool:
    print(("PASS  " if ok else "FAIL  ") + label)
    return not ok


def main() -> int:
    failed = False
    for raw, label in (
        ('{"service":"billing-api","severity":"sev1"}', "service billing-api"),
        ('{"service":"checkout-api","severity":"low"}', "severity low"),
    ):
        try:
            parse_triage(raw)
        except TriageError as exc:
            failed = expect(True, f"rejected {label}: {exc}") or failed
        else:
            failed = expect(False, f"accepted {label}") or failed

    names = affected_services(CASCADE, "payments-worker")
    failed = expect(
        names == ["payments-worker", "checkout-api", "orders-db"],
        f"cascade lists the primary first ({', '.join(names)})",
    ) or failed

    inserted = affected_services("checkout-api is slow", "payments-worker")
    failed = expect(
        inserted == ["payments-worker", "checkout-api"],
        "primary is kept when the alarm does not name it",
    ) or failed

    ignored = affected_services(
        "billing-api and checkout-api checkout-api failed",
        "checkout-api",
    )
    failed = expect(
        ignored == ["checkout-api"],
        "a name outside the catalog is ignored",
    ) or failed

    customers = company_names(list(ROWS), ["payments-worker", "checkout-api", "orders-db"])
    failed = expect(
        customers == ["Acme Freight", "Cascade Co"],
        f"customers follow the affected services ({', '.join(customers)})",
    ) or failed

    from app.agents import graph as graph_module

    graph_module.triage_alarm = lambda alarm: Triage(
        service="payments-worker",
        severity="sev1",
        primary_service="payments-worker",
        affected_services=("payments-worker", "checkout-api", "orders-db"),
    )
    stored = triage_node({"alarm": CASCADE})
    failed = expect(
        stored["service"] == "payments-worker"
        and stored["primary_service"] == "payments-worker"
        and stored["affected_services"] == ["payments-worker", "checkout-api", "orders-db"],
        "triage node stores the primary and the array",
    ) or failed

    split = emails_for("The payments-worker failed.", ["Acme Freight", "Cascade Co"])
    failed = expect(
        len(split) == 2
        and split[0][0] == "Acme Freight"
        and split[0][1].startswith("Dear Acme Freight,\n\n")
        and "Cascade Co" not in split[0][1]
        and split[1][0] == "Cascade Co"
        and "Acme Freight" not in split[1][1]
        and emails_for("The payments-worker failed.", []) == [],
        "each company gets its own email",
    ) or failed

    affected = ["payments-worker", "checkout-api", "orders-db"]
    try:
        sent = customer_emails(CASCADE, "payments-worker", affected, customers)
    except Exception as exc:
        failed = expect(False, f"one message becomes one email per company: {exc}") or failed
    else:
        ok = (
            len(sent) == 2
            and sent[0][0] == "Acme Freight"
            and sent[1][0] == "Cascade Co"
            and all(name in sent[0][1] and name in sent[1][1] for name in affected)
            and "Cascade Co" not in sent[0][1]
            and "Acme Freight" not in sent[1][1]
        )
        failed = expect(ok, "one message becomes one email per company") or failed
        if not ok:
            print(f"        {sent}")

    empty = customer_emails("checkout-api is slow", "checkout-api", ["checkout-api"], [])
    failed = expect(empty == [], "empty map produces no email") or failed

    if failed:
        print("FAIL")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
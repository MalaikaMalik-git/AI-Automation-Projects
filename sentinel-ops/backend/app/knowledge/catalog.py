"""The only values a runbook or postmortem may use in its metadata.

Service names must match company_services.service_name, so a diagnosis can be
traced to the HubSpot companies that depend on that service.
"""

KINDS = frozenset({"runbook", "postmortem"})

SERVICES = frozenset(
    {
        "checkout-api",
        "payments-worker",
        "orders-db",
        "auth-service",
        "search-api",
        "notification-worker",
    }
)

INCIDENT_TYPES = frozenset(
    {
        "crash",
        "latency",
        "bad_deploy",
        "db_exhaustion",
        "false_positive",
        "cascade",
    }
)

SEVERITIES = frozenset({"sev1", "sev2", "sev3"})
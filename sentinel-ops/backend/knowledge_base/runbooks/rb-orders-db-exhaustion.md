---
id: rb-orders-db-exhaustion
kind: runbook
title: Orders database out of connections
service: orders-db
incident_type: db_exhaustion
severity: sev1
---

## Symptoms

Applications log `remaining connection slots are reserved` or `too many clients already`. The orders-db connection count sits at the `max_connections` limit. checkout-api and payments-worker both start failing at once.

## Checks

1. Compare the connection count with `max_connections`. At or near the limit confirms exhaustion.
2. List connections by application and state. Many `idle in transaction` connections point at a leak in one service.
3. Look for one long-running query holding locks while other connections queue behind it.

## Fix

- Restart the service that holds the most idle connections. This releases its pool and is low risk.
- Cancel the single long-running query if one is blocking everything.
- Lower that service's pool size so one service cannot take every slot.

Do not raise `max_connections` during the incident. It needs a database restart and makes memory pressure worse.

## Escalate

Page the database on-call engineer if connections climb back to the limit within 10 minutes of the restart.

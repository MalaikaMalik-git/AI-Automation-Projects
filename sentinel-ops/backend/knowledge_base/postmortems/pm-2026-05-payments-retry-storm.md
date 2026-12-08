---
id: pm-2026-05-payments-retry-storm
kind: postmortem
title: Payments provider outage turned into a retry storm
service: payments-worker
incident_type: cascade
severity: sev1
---

## Summary

On 7 May 2026, the payments provider returned errors for 20 minutes. Our payments-worker retried every failed call immediately with no backoff. The retries tripled the load on orders-db and slowed checkout for 55 minutes, long after the provider had recovered.

## Timeline

- 09:10 Provider starts returning HTTP 503.
- 09:12 payments-worker error alarm fires.
- 09:18 checkout-api latency alarm fires. Treated as a separate incident at first.
- 09:24 orders-db connection count alarm fires. A third incident is opened.
- 09:30 Provider recovers. Our retry backlog keeps the load high.
- 10:05 Workers scaled down and the backlog drained slowly. All alarms clear.

## Root cause

Retries had no backoff and no limit. Three alarms were handled as three incidents, so nobody saw the chain until 09:40.

## Actions

- Exponential backoff with jitter and at most 5 retries per payment.
- A circuit breaker on the provider client.
- Group alarms that fire within 10 minutes on related services into one incident.

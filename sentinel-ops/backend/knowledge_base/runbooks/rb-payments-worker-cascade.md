---
id: rb-payments-worker-cascade
kind: runbook
title: Payments retry storm spreading to checkout and orders
service: payments-worker
incident_type: cascade
severity: sev1
---

## Symptoms

Several alarms fire within minutes of each other: payments-worker errors, then checkout-api latency, then orders-db connection count. The payments provider is returning errors, and every worker retries immediately, multiplying the load on everything behind it.

## Checks

1. Find the first alarm in the timeline. The earliest one is usually the cause, and the rest are side effects.
2. Check the outbound error rate to the payments provider. A provider outage is the usual trigger.
3. Check the retry rate. More retries per second than original requests means a retry storm.

## Fix

1. Turn on the payments circuit breaker so workers stop calling the failing provider.
2. Scale payments-worker down to 2 replicas to cut the retry pressure on orders-db.
3. Once the provider recovers, close the circuit breaker and scale back up slowly.

Scaling down is high risk because payments slow further, so it needs approval.

## Escalate

Treat this as one incident, not three. Link the checkout and orders alarms to this incident instead of opening new ones.
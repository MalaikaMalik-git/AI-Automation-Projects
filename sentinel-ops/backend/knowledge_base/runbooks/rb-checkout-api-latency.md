---
id: rb-checkout-api-latency
kind: runbook
title: Checkout API p95 latency above 2 seconds
service: checkout-api
incident_type: latency
severity: sev2
---

## Symptoms

CloudWatch alarm `api-latency-high` fires when checkout p95 latency stays above 2 seconds for 5 minutes. Customers see a slow "Place order" button, but orders still complete. Error rate is usually normal.

## Checks

1. Open the checkout-api dashboard and compare p95 latency with request count. A traffic spike with flat CPU points at a slow dependency, not the API itself.
2. Check orders-db query latency. If database reads are slow too, switch to the orders-db latency runbook.
3. Check the payments provider response time in the outbound call metrics. A slow provider makes every checkout wait.
4. Look at pod CPU. Sustained CPU above 80 percent means the API needs more replicas.

## Fix

- If CPU is high: scale checkout-api from 4 to 8 replicas. This is low risk and can run without approval.
- If the payments provider is slow: enable the queued payment mode so checkout returns while payment confirms in the background.
- If orders-db is slow: follow rb-orders-db-latency.

## Escalate

Escalate to sev1 if the error rate rises above 5 percent or latency passes 10 seconds, because orders start failing.
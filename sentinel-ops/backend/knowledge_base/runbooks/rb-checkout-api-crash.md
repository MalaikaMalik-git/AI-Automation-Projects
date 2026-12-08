---
id: rb-checkout-api-crash
kind: runbook
title: Checkout API pods crash-looping
service: checkout-api
incident_type: crash
severity: sev1
---

## Symptoms

checkout-api pods restart repeatedly and Kubernetes shows `CrashLoopBackOff`. The load balancer returns HTTP 502 or 503. Customers cannot place orders at all.

## Checks

1. Read the last 50 log lines of a crashing pod. Look for `OutOfMemoryError`, a missing environment variable, or a failed database connection at startup.
2. Check whether a deploy happened in the last hour. A crash right after a deploy is a bad deploy, not a random crash.
3. Check memory usage before each restart. Memory climbing to the limit means the container is being OOM-killed.

## Fix

- OOM-killed: restart the deployment once to clear stuck state, then raise the memory limit from 512Mi to 1Gi.
- Crash after a deploy: follow rb-checkout-api-bad-deploy and roll back.
- Missing configuration: restore the secret or environment variable, then restart.

Restarting the service is low risk. Raising limits or rolling back needs approval.

## Escalate

Page the checkout on-call engineer immediately. Every minute of this incident is lost revenue.
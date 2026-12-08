---
id: rb-auth-service-crash
kind: runbook
title: Auth service down, nobody can sign in
service: auth-service
incident_type: crash
severity: sev1
---

## Symptoms

Login requests fail with HTTP 503. Existing sessions keep working until their tokens expire, then those users are logged out too. auth-service health checks fail.

## Checks

1. Check that auth-service pods are running and passing readiness checks.
2. Read the logs for a failure to load the signing key. A rotated or missing key stops the service at startup.
3. Check the session store in Redis. If Redis is unreachable, every login fails.

## Fix

- Restart auth-service. This is low risk.
- If the signing key is missing: restore it from the secrets manager, then restart.
- If Redis is down: restore Redis first. Restarting auth-service will not help until it can reach Redis.

## Escalate

Page the identity on-call engineer at once. Sign-in failures block every customer, including support staff.

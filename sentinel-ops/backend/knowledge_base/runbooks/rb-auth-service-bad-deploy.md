---
id: rb-auth-service-bad-deploy
kind: runbook
title: Auth service rejecting valid tokens after a release
service: auth-service
incident_type: bad_deploy
severity: sev2
---

## Symptoms

After an auth-service release, a share of users get HTTP 401 on requests that worked before. Logs show `invalid token audience` or `signature verification failed`. Only some users are affected because old pods still accept the tokens.

## Checks

1. Line up the release time with the first spike in 401 responses.
2. Compare the token audience and issuer settings between the old and new configuration.
3. Check whether the release changed the signing algorithm or key id.

## Fix

Roll back auth-service to the previous release. Rollback needs approval in Slack. Do not rotate keys during the incident, because that logs out every user.

## Escalate

If the configuration change was required for a security fix, involve the security team before rolling back.

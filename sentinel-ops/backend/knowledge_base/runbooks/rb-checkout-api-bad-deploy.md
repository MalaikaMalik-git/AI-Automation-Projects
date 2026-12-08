---
id: rb-checkout-api-bad-deploy
kind: runbook
title: Checkout API errors right after a deploy
service: checkout-api
incident_type: bad_deploy
severity: sev2
---

## Symptoms

HTTP 5xx errors on checkout-api jump within 15 minutes of a new release. The previous version was healthy. Some requests still succeed because old and new pods run side by side during the rollout.

## Checks

1. Compare the deploy timestamp with the first error spike. If they line up within 15 minutes, treat it as a bad deploy.
2. Compare error rates between pods on the new image tag and pods on the old tag.
3. Check the release notes for database migrations. A rollback after a migration may need the migration reversed first.

## Fix

Roll back checkout-api to the previous image tag. Rollback is high risk because it changes running code, so it needs a human to approve it in Slack. Pause the rollout first so no more pods move to the bad version.

## Escalate

If the release included a database migration, involve the owning engineer before rolling back.
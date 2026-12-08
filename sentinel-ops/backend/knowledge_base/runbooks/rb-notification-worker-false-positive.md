---
id: rb-notification-worker-false-positive
kind: runbook
title: Notification worker queue alarm that is not a real problem
service: notification-worker
incident_type: false_positive
severity: sev3
---

## Symptoms

The `notification-queue-depth` alarm fires, but emails and push notifications are still being delivered on time. This happens most often at the top of the hour when scheduled marketing emails are queued in bulk.

## Checks

1. Check delivery latency, not only queue depth. If messages are delivered within 2 minutes, customers are not affected.
2. Check whether a scheduled campaign started in the last 15 minutes.
3. Check that the queue is draining. A deep queue that is shrinking is healthy.

## Fix

No action on the service. Mark the incident as a false positive and close it. If this repeats, change the alarm to fire on oldest message age above 10 minutes instead of raw queue depth.

## Escalate

Escalate only if the queue stops draining or delivery latency passes 10 minutes. Then treat it as a crash.

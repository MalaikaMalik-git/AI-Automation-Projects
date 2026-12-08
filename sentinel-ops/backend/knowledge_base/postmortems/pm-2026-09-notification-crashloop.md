---
id: pm-2026-09-notification-crashloop
kind: postmortem
title: Notification worker crash loop from one malformed message
service: notification-worker
incident_type: crash
severity: sev2
---

## Summary

On 15 September 2026, one push notification with an emoji in the title crashed the notification-worker. Each restart picked up the same message and crashed again. Order confirmation emails were delayed by 70 minutes.

## Timeline

- 11:30 Malformed message enters the queue.
- 11:31 notification-worker starts crash-looping.
- 11:50 Queue depth alarm fires. It was first assumed to be a false positive from a campaign.
- 12:30 Logs show the same message id in every crash.
- 12:40 Message moved to the dead-letter queue. Worker recovers and drains the backlog.

## Root cause

The worker did not catch encoding errors, and the queue redelivered the failing message forever with no retry limit.

## Actions

- Move a message to the dead-letter queue after 3 failed attempts.
- Catch and log encoding errors per message instead of crashing the worker.
- Check delivery latency before closing a queue-depth alarm as a false positive.

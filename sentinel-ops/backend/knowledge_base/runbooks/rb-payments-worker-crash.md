---
id: rb-payments-worker-crash
kind: runbook
title: Payments worker stopped processing the queue
service: payments-worker
incident_type: crash
severity: sev1
---

## Symptoms

The payment queue depth keeps rising and no messages are being acknowledged. Customers see "Payment pending" for longer than 10 minutes. The payments-worker process has exited or is stuck.

## Checks

1. Check that payments-worker pods are running. Zero running pods means a crash.
2. Read the logs for a poison message: the same message id failing over and over before the crash.
3. Check the queue's oldest message age. Above 10 minutes means customers are already affected.

## Fix

- Restart payments-worker. This is low risk and can run automatically.
- If one poison message crashes every worker, move it to the dead-letter queue, then restart.
- Never delete messages from the payment queue. Each one is a customer payment.

## Escalate

Page the payments on-call engineer if the queue does not start draining within 5 minutes of the restart.
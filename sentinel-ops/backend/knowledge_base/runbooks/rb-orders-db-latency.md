---
id: rb-orders-db-latency
kind: runbook
title: Orders database queries slow
service: orders-db
incident_type: latency
severity: sev2
---

## Symptoms

Average query time on orders-db rises above 200 milliseconds. Connection count is normal, so this is slowness, not exhaustion. Services that read orders become slow together.

## Checks

1. Check database CPU and disk read IOPS. High disk reads usually mean a query lost its index.
2. Find the slowest queries in the last 15 minutes. A new slow query often arrived with a recent deploy.
3. Check whether autovacuum is running on the orders table. Heavy table bloat slows every read.

## Fix

- If one new query is slow: roll back the service that introduced it, or add the missing index after approval.
- If CPU is saturated from read traffic: move read-only reporting queries to the read replica.
- If table bloat is high: schedule a vacuum in a quiet period, not during the incident.

## Escalate

If query time passes 2 seconds, connections start piling up. Switch to rb-orders-db-exhaustion.

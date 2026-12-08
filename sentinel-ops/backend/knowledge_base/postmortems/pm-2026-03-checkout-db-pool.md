---
id: pm-2026-03-checkout-db-pool
kind: postmortem
title: Checkout outage from a leaked database connection pool
service: checkout-api
incident_type: db_exhaustion
severity: sev1
---

## Summary

On 12 March 2026, checkout failed for 38 minutes. A new discount feature opened a database transaction and never closed it when a coupon was invalid. Each failed coupon left one connection stuck, until orders-db ran out of connections.

## Timeline

- 14:02 Release with the discount feature goes live.
- 14:41 First `too many clients already` errors in checkout-api logs.
- 14:46 Orders-db connection alarm fires. Checkout error rate passes 40 percent.
- 15:05 On-call restarts checkout-api. Connections drop, then climb again.
- 15:19 Release rolled back. Connections stay normal.

## Root cause

An early return in the coupon check skipped the code that closed the transaction. The connections stayed `idle in transaction` forever.

## What helped

Listing connections by application showed that checkout-api held 180 of the 200 slots.

## Actions

- Wrap every transaction in a context manager so it closes on every path.
- Set `idle_in_transaction_session_timeout` to 60 seconds on orders-db.
- Cap the checkout-api pool at 40 connections.

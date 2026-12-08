---
id: rb-search-api-latency
kind: runbook
title: Product search slow
service: search-api
incident_type: latency
severity: sev3
---

## Symptoms

Search results take more than 1.5 seconds to load. Checkout and payments are unaffected, so customers can still buy. This is an annoyance, not an outage.

## Checks

1. Check the search cluster heap usage. Above 85 percent causes long garbage-collection pauses.
2. Check whether a full reindex is running. Reindexing during business hours slows every query.
3. Check the cache hit rate for popular searches.

## Fix

- If a reindex is running: pause it and reschedule it for the night.
- If heap is high: scale search-api up by 2 replicas. This is low risk.
- If the cache was flushed: let it warm up. Latency normally recovers within 15 minutes.

## Escalate

Raise to sev2 only if search starts returning errors instead of slow results.

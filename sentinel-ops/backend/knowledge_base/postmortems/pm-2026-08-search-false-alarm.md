---
id: pm-2026-08-search-false-alarm
kind: postmortem
title: Search latency alarm during the nightly reindex
service: search-api
incident_type: false_positive
severity: sev3
---

## Summary

On 3 August 2026, the search latency alarm paged the on-call engineer at 02:10. Search was slower than usual because the nightly reindex was running, but traffic was almost zero and no customer was affected. The engineer spent 40 minutes confirming that nothing was wrong.

## Timeline

- 02:00 Nightly reindex starts.
- 02:10 Search latency alarm fires and pages on-call.
- 02:50 Engineer confirms the reindex is the cause and closes the incident.

## Root cause

The alarm did not know about the reindex window, and it fired on latency alone, even with fewer than 10 requests per minute.

## Actions

- Mute the search latency alarm during the reindex window.
- Require at least 100 requests per minute before the latency alarm can fire.

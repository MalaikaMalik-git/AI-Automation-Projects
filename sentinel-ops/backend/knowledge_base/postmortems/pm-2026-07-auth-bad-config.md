---
id: pm-2026-07-auth-bad-config
kind: postmortem
title: Auth release with the wrong token audience
service: auth-service
incident_type: bad_deploy
severity: sev2
---

## Summary

On 22 July 2026, an auth-service release changed the expected token audience from `sentinel-web` to `sentinel-app`. Tokens issued before the release were rejected. About 30 percent of signed-in users were logged out over 25 minutes.

## Timeline

- 16:00 Release starts rolling out.
- 16:06 HTTP 401 rate on the API gateway jumps from 0.5 percent to 12 percent.
- 16:14 Support reports customers being logged out.
- 16:20 Release rolled back after approval in Slack.
- 16:25 401 rate back to normal.

## Root cause

The audience value was renamed in configuration without a transition period that accepted both values.

## Actions

- Accept both the old and the new audience for one full token lifetime before removing the old one.
- Alert on the 401 rate per release, not only on 5xx errors.

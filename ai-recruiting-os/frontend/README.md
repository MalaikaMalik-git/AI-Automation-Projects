# AI Recruiting OS — frontend

Day 3 / Session 4 deliverable: the one screen a recruiter uses to run a
screening batch. Paste a job description, add CV PDFs, click **Start
screening**, get results back — no command line, no API client needed.

## Setup

```bash
npm install
cp .env.example .env.local   # point VITE_API_BASE_URL at your API if not localhost:8000
npm run dev                  # http://localhost:5173, expects the API at src/api.py running separately
```

## What it does

- Job title: labels the run for the recruiter's own reference. Not sent to
  the API — the backend reads the actual role title from the job
  description text itself (`src/jd_parser.py`).
- Job description: pasted as plain text, sent as `jd_text`.
- CV picker: drag-and-drop or browse, PDF only, any number of files, sent
  as `cv_files`.
- Start screening: submits one `POST /screen-batch` request. The backend
  screens the whole batch before responding — there's no per-CV streaming
  endpoint yet, so this screen shows a single "screening in progress" state
  for the whole request, not a fake per-file progress bar.
- Results: per-CV outcome (Strong Fit / Manual Review / Low Match / Error)
  with the parsed candidate name, score, and any error message, plus
  whether the batch was logged to Airtable and posted to Slack.

## Testing

`npm run build` (production build) and `npm test` (Vitest + React Testing
Library component smoke test — no live browser, no real API; `fetch` is
mocked) are both run by `scripts/check_day3_session4.py` from the project
root.

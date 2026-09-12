# AI Recruiting OS

A human-in-the-loop prototype for screening a batch of PDF resumes against a job description. It extracts evidence, scores candidates, and returns a reviewable recommendation. Optional integrations write results to Airtable and send notifications to Slack, either directly or through an n8n webhook.

**This is decision support, not an automated hiring decision.** A recruiter should inspect the underlying evidence and make the final call.

## What the project does

- Accepts pasted job-description text and one or more PDF resumes in a React interface.
- Extracts job requirements and resume text, classifies supporting evidence with an OpenAI or Anthropic model, and applies application-defined scoring rules.
- Returns Strong Fit, Manual Review, or Low Match recommendations, with individual file errors isolated from the rest of the batch.
- Optionally sends candidate records to Airtable and a batch summary to Slack. When `N8N_WEBHOOK_URL` is configured, the API first attempts n8n delivery and can fall back to direct integration calls if n8n is unavailable.

## Repository contents

| Path | Contents |
| --- | --- |
| `src/` | FastAPI endpoints, PDF/JD parsing, evidence classification, scoring, batch orchestration, and integrations |
| `frontend/` | React/Vite interface, frontend tests, and a frontend-specific README |
| `prompts/` | Model instructions for job-description extraction and evidence classification |
| `evaluation/` | Manual baseline, regression results, and comparison notes |
| `data/cvs/`, `data/jds/` | Sample PDFs and development data |
| `requirements.txt` | Python dependencies |

This snapshot does **not** contain a `scripts/` directory, a `docs/` directory, a root `.env.example`, or an exported n8n workflow.

## Run locally

From the project directory (the one containing `src/` and `requirements.txt`), install the Python dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Provide **one** LLM key. For example, create a local `.env` in this directory with `OPENAI_API_KEY=your_key_here` *or* `ANTHROPIC_API_KEY=your_key_here`. You can also export the key in your shell. The API needs a real provider key to screen resumes; the other integrations are optional.

To enable direct Airtable and Slack delivery, add these settings to `.env` as applicable:

```dotenv
AIRTABLE_API_KEY=your_airtable_personal_access_token
AIRTABLE_BASE_ID=your_base_id
AIRTABLE_TABLE_NAME=your_table_name
SLACK_WEBHOOK_URL=your_slack_incoming_webhook_url
```

For n8n-first delivery, also set `N8N_WEBHOOK_URL` to the **production webhook URL** of your active n8n workflow. The n8n workflow must be configured separately: it is not exported in this repository. Never commit `.env`, API keys, webhook URLs, or real applicant information.

Start the API:

```bash
uvicorn src.api:app --reload
```

In a second terminal, from the same project directory, start the frontend:

```bash
cd frontend
npm ci
cp .env.example .env.local
npm run dev
```

The frontend opens at `http://localhost:5173` and uses `http://localhost:8000` as its default API base URL. Change `VITE_API_BASE_URL` in `frontend/.env.local` if your API runs elsewhere. Restart the servers after changing environment settings.

## Try a screening run

1. Check the API at `http://localhost:8000/health`; it should return `{"status":"ok"}`.
2. Open the frontend, paste a job description, select PDF resumes, and start screening.
3. Inspect each candidate's evidence, score, recommendation, and any per-file error in the results.
4. If integrations are configured, check the response's delivery information **and** verify the resulting Airtable records and Slack messages. n8n receiving a webhook alone does not prove downstream delivery.

The API also exposes `POST /screen-one` (multipart fields `jd_text`, `cv_file`) and `POST /screen-batch` (multipart fields `jd_text`, `cv_files`). Interactive endpoint documentation is available at `http://localhost:8000/docs`.

To check the frontend independently:

```bash
cd frontend
npm test
npm run build
```

These commands do not verify the live LLM, Airtable, Slack, or n8n integrations. Repeating a live batch can create duplicate records and notifications.

## Evaluation and safeguards

The included [manual baseline](evaluation/manual_baseline.csv) and [comparison report](evaluation/day4_final_comparison.md) document a development evaluation using one role and eight labeled resumes. The report records a 9.71-minute manual baseline for eight CVs and discusses threshold experiments and evidence-quality failures. This small development set is **not** a measure of real-world hiring accuracy, fairness, or generalization.

PDF extraction does not provide OCR for scanned documents, and job-description/resume formatting affects extraction quality. Model evidence can be inaccurate or invented; scores and recommendations need human verification. Before pushing this project publicly, review the sample files, remove any personal data you lack permission to share, and make sure local secrets and generated dependencies are excluded from Git.

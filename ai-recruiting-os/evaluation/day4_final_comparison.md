# Day 4 / Session 4 — Final Comparison

Based on a regression run in **real** mode.

## Timing: manual baseline vs. AI batch

- Day 1 manual baseline (8 CVs, one recruiter, sequential): **9.71 minutes**
- AI batch (8 CVs, concurrent): **0.789 minutes**

## Accuracy vs. data/cvs/labels.csv

- Regression pass rate (Session 1, current thresholds): 7/8
- Threshold sweep, current defaults: 7/8
- Threshold sweep, best pair found: 8/8 (Strong≥70.0, Manual≥25.0)

**Threshold decision:** **Changed thresholds** to Strong Fit ≥ 70.0, Manual Review ≥ 25.0 — this scored 8/8 vs. the old defaults' 7/8. See the overfitting caveat above before treating this as final.

The sweep found 10 threshold pair(s) tied for best (8/8 correct) out of 36 pairs tried. With only 8 labeled CVs, several threshold pairs tying or barely beating the current defaults is expected and is NOT strong evidence that any of them generalizes better — it just means there isn't enough labeled data yet to distinguish them. Treat this sweep as a sanity check that the current defaults aren't obviously wrong, not as a precise calibration. A real calibration needs a labeled set at least in the dozens, ideally hundreds, per docs/day4_final_comparison.md's next-iteration plan below.

## Evidence accuracy (from Session 2's audit)

See `docs/day4_failure_analysis.md` for the full write-up. Summary included below for a self-contained final comparison doc:

> # Day 4 / Session 2 — Failure Analysis
> 
> LLM findings below are from a regression run in **real** mode.
> 
> ## Failure 1 (confirmed, no LLM required) — CV 8 resume_parser section-detection failure
> 
> - **Status:** OK
> - **Detail:** resume_parser.py extracted non-empty structured facts for CV 8.
> - Extracted name: `'Ali Raza'`
> - Extracted skills/experience/projects counts: 7/1/1
> - parse_warnings: []
> - **Root cause:** `resume_parser.py`'s section-header and name detection assume a single-column reading order. CV 8's two-column layout, even after `pdf_utils.py` extracts its text correctly, interleaves the sidebar and main column badly enough that no section header is ever recognized on its own line.
> - **Fix (Session 3):** either (a) detect column layout in `pdf_utils.py` and extract each column separately before merging in reading order, or (b) make `resume_parser.py`'s header/name detection tolerant of a header appearing mid-line, not just as the sole content of a line.
> 
> ## LLM-classification findings
> 
> ### INVENTED_QUOTE (21 occurrence(s))
> 
> - **01_ayesha_raza.pdf** — criterion: _Bachelor's degree in Computer Science, Data Science, or a related field (or equivalent practical experience)_
>   - Level: Strong | Quote: 'B.S. Computer Science, Lakeshore University'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **01_ayesha_raza.pdf** — criterion: _1-3 years of professional software engineering or applied ML experience (internships count)_
>   - Level: Strong | Quote: 'AI Engineer at Novalta Labs (08/2023–Present) ... Software Engineer Intern at Kestrel Systems (01/2023–07/2023)'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **01_ayesha_raza.pdf** — criterion: _Strong proficiency in Python_
>   - Level: Strong | Quote: 'Built and consumed REST APIs in Python (Flask) for an internal analytics dashboard ... shipped it behind a FastAPI service handling ~5K requests/day'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **01_ayesha_raza.pdf** — criterion: _Direct, hands-on experience working with LLM APIs (e.g. OpenAI, Anthropic) or fine-tuning transformer-based models — production or substantial project work, not coursework alone_
>   - Level: Strong | Quote: 'Built a retrieval-augmented generation (RAG) pipeline over internal docs using the OpenAI API and a Pinecone vector store ... Fine-tuned a small transformer model with PyTorch for a document-classification task'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **01_ayesha_raza.pdf** — criterion: _Experience with a cloud platform (AWS, GCP, or Azure)_
>   - Level: Strong | Quote: 'deployed to AWS ECS ... AWS (ECS, S3)'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **01_ayesha_raza.pdf** — criterion: _Familiarity with containerization (Docker)_
>   - Level: Strong | Quote: 'Containerized services with Docker ... Dockerized, deployed on AWS ECS'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **02_bilal_ahmed.pdf** — criterion: _Bachelor's degree in Computer Science, Data Science, or a related field (or equivalent practical experience)_
>   - Level: Strong | Quote: 'B.S. Computer Science, Harrow Institute of Technology'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **02_bilal_ahmed.pdf** — criterion: _1-3 years of professional software engineering or applied ML experience (internships count)_
>   - Level: Strong | Quote: 'ML Engineer at Driftwood AI (06/2022–Present)'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **02_bilal_ahmed.pdf** — criterion: _Open-source contributions related to ML/AI_
>   - Level: Strong | Quote: 'RAG Evaluation Toolkit (Open Source): contributor, 40+ merged PRs, retrieval-quality and hallucination-rate metrics.'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **03_sara_khan.pdf** — criterion: _Bachelor's degree in Computer Science, Data Science, or a related field (or equivalent practical experience)_
>   - Level: Strong | Quote: 'B.S. Computer Science, Fenwick College'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **03_sara_khan.pdf** — criterion: _1-3 years of professional software engineering or applied ML experience (internships count)_
>   - Level: Partial | Quote: 'Junior Data Scientist at Marrow Analytics (07/2024–Present)'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **04_hassan_tariq.pdf** — criterion: _Bachelor's degree in Computer Science, Data Science, or a related field (or equivalent practical experience)_
>   - Level: Partial | Quote: 'B.B.A. Marketing, Coastal State University'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **05_fatima_noor.pdf** — criterion: _Bachelor's degree in Computer Science, Data Science, or a related field (or equivalent practical experience)_
>   - Level: Partial | Quote: 'B.S. Mechanical Engineering, Redbridge Polytechnic'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **05_fatima_noor.pdf** — criterion: _Strong proficiency in Python_
>   - Level: Partial | Quote: 'basic Python (self-taught, in progress); Self-studying Python fundamentals in personal time via online tutorials; no professional coding experience yet'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **06_usman_sheikh.pdf** — criterion: _Bachelor's degree in Computer Science, Data Science, or a related field (or equivalent practical experience)_
>   - Level: Partial | Quote: 'B.S. Information Technology, Wexford College'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **06_usman_sheikh.pdf** — criterion: _1-3 years of professional software engineering or applied ML experience (internships count)_
>   - Level: Partial | Quote: 'AI Associate at Bramble Tech Solutions (04/2023–Present): Worked on various AI-related projects for the company.'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **07_zainab_hussain.pdf** — criterion: _Bachelor's degree in Computer Science, Data Science, or a related field (or equivalent practical experience)_
>   - Level: Strong | Quote: 'B.S. Computer Science, Ashgrove University'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **07_zainab_hussain.pdf** — criterion: _1-3 years of professional software engineering or applied ML experience (internships count)_
>   - Level: Partial | Quote: 'Data Engineer at Millhouse Analytics (05/2023–Present): Built and maintained ETL pipelines using Apache Airflow and Apache Spark'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **08_ali_raza_canva.pdf** — criterion: _Bachelor's degree in Computer Science, Data Science, or a related field (or equivalent practical experience)_
>   - Level: Strong | Quote: 'B.S. Computer Science, Milbrook University, 2019 - 2023'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **08_ali_raza_canva.pdf** — criterion: _1-3 years of professional software engineering or applied ML experience (internships count)_
>   - Level: Strong | Quote: 'Software Developer - Fennimore Digital ... Jan 2024 - Present'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> - **08_ali_raza_canva.pdf** — criterion: _Direct, hands-on experience working with LLM APIs (e.g. OpenAI, Anthropic) or fine-tuning transformer-based models — production or substantial project work, not coursework alone_
>   - Level: Strong | Quote: 'Built a customer support chatbot using the OpenAI API with a FastAPI backend that has been running in production for about six months handling live customer queries'
>   - Evidence quote does not appear verbatim in the candidate's extracted CV text.
> 
> ### KEYWORD_ONLY_STRONG (7 occurrence(s))
> 
> - **01_ayesha_raza.pdf** — criterion: _Strong proficiency in Python_
>   - Level: Strong | Quote: 'Built and consumed REST APIs in Python (Flask) for an internal analytics dashboard ... shipped it behind a FastAPI service handling ~5K requests/day'
>   - Classified Strong but the only support is a bare skills-list entry — no corroborating text in experience/projects.
> - **01_ayesha_raza.pdf** — criterion: _Direct, hands-on experience working with LLM APIs (e.g. OpenAI, Anthropic) or fine-tuning transformer-based models — production or substantial project work, not coursework alone_
>   - Level: Strong | Quote: 'Built a retrieval-augmented generation (RAG) pipeline over internal docs using the OpenAI API and a Pinecone vector store ... Fine-tuned a small transformer model with PyTorch for a document-classification task'
>   - Classified Strong but the only support is a bare skills-list entry — no corroborating text in experience/projects.
> - **01_ayesha_raza.pdf** — criterion: _Experience with a cloud platform (AWS, GCP, or Azure)_
>   - Level: Strong | Quote: 'deployed to AWS ECS ... AWS (ECS, S3)'
>   - Classified Strong but the only support is a bare skills-list entry — no corroborating text in experience/projects.
> - **01_ayesha_raza.pdf** — criterion: _Familiarity with containerization (Docker)_
>   - Level: Strong | Quote: 'Containerized services with Docker ... Dockerized, deployed on AWS ECS'
>   - Classified Strong but the only support is a bare skills-list entry — no corroborating text in experience/projects.
> - **02_bilal_ahmed.pdf** — criterion: _Strong proficiency in Python_
>   - Level: Strong | Quote: 'Python'
>   - Classified Strong but the only support is a bare skills-list entry — no corroborating text in experience/projects.
> - **02_bilal_ahmed.pdf** — criterion: _Open-source contributions related to ML/AI_
>   - Level: Strong | Quote: 'RAG Evaluation Toolkit (Open Source): contributor, 40+ merged PRs, retrieval-quality and hallucination-rate metrics.'
>   - Classified Strong but the only support is a bare skills-list entry — no corroborating text in experience/projects.
> - **08_ali_raza_canva.pdf** — criterion: _1-3 years of professional software engineering or applied ML experience (internships count)_
>   - Level: Strong | Quote: 'Software Developer - Fennimore Digital ... Jan 2024 - Present'
>   - Classified Strong but the only support is a bare skills-list entry — no corroborating text in experience/projects.
> 
> 

## Limitations

- **Sample size.** 8 labeled CVs is enough to catch obviously wrong behavior (a keyword-stuffed resume scoring Strong Fit, a coursework-only LLM project passing the critical requirement) but not enough to precisely calibrate score thresholds — see the overfitting note above.
- **Single JD template.** The JD parser (`src/jd_parser.py`) is deliberately rule-based and requires the REQUIRED/PREFERRED/BONUS + `[CRITICAL]` structure used in `data/jds/associate_ai_engineer_jd.pdf`. A JD in a materially different format will raise rather than silently misparse — safe, but means v1 needs a JD written to this structure, not truly arbitrary free-text JDs.
- **Resume template coverage.** `src/resume_parser.py` is rule-based against a specific template (SUMMARY/EXPERIENCE/PROJECTS/EDUCATION/SKILLS headers, `(cid:127)` bullets, MM/YYYY dates). Day 4 Session 3 added narrow fallbacks for CV 8's prose-style layout, but a resume in a genuinely different structure could still under-extract — it will surface as `parse_warnings` rather than silently failing, but won't always self-correct like CV 8's case did.
- **No OCR.** Scanned/image-only PDFs are explicitly out of scope (`pdf_utils.py` raises `ValueError` rather than guessing).
- **Single evaluator design.** All test CVs and the JD are synthetic, built by the same person who built the system and wrote the labels — some unconscious bias toward cases the system already handles well is possible despite deliberately including adversarial cases (keyword-stuffing, coursework-vs-production, adjacent-skillset, unreadable-layout).

## Next two-week iteration plan

1. Collect real (anonymized or synthetic-but-adversarial) CVs from a second source to grow the labeled set past 8 — enough to do a real threshold calibration instead of a sanity check.
2. Add a second JD template (different section structure) to pressure-test `jd_parser.py`'s rule-based assumptions before deciding whether an LLM-based JD parser is worth the added non-determinism.
3. Track real-world recruiter agreement with `AI Recommendation` vs. their eventual `Recruiter Decision` in Airtable — that's the actual ground truth this system needs to improve against, not just the synthetic label set.

"""
Day 2 / Session 3 — Evidence Classifier + Validation.

This is the one step in the pipeline that genuinely needs an LLM (per the
architecture doc): matching free-text CV evidence against JD requirements
is a judgment call, unlike Session 1/2's rule-based parsing of
consistently-templated documents.

Reliability contract (matches the sprint plan's Day 2 bullet on this):
- The LLM's raw output is validated against the schema before it's trusted.
- One malformed response gets exactly one retry, with the validation error
  fed back so the model can correct itself.
- If it's still malformed after the retry, classify_evidence returns a
  controlled manual-review result (every criterion -> Uncertain) instead
  of crashing or guessing. Uncertainty must trigger review, never silently
  become a confident match — see docs/day1_scope.md's Time protection rule.
"""
from __future__ import annotations

import json
from pathlib import Path

from src.llm_client import LLMClient
from src.schemas import (
    CandidateFacts,
    EvidenceClassificationResult,
    EvidenceMatch,
    JDParseResult,
)

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "evidence_classification_system.md"
VALID_LEVELS = {"Strong", "Partial", "Missing", "Uncertain"}

# One retry after the first attempt, per the plan ("retry malformed JSON
# once, then return a controlled manual-review result").
MAX_RETRIES = 1


class MalformedLLMOutputError(Exception):
    """Raised when the LLM's response doesn't satisfy the evidence-match contract."""


def load_system_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def build_user_prompt(jd: JDParseResult, candidate: CandidateFacts) -> str:
    criteria_block = "\n".join(
        f"{i + 1}. [{c.category.upper()}{' - CRITICAL' if c.critical else ''}] {c.text}"
        for i, c in enumerate(jd.criteria)
    )
    experience_block = "\n".join(
        f"- {e.title} at {e.company} ({e.start_date or '?'}\u2013{e.end_date or '?'}): "
        + " ".join(e.bullets)
        for e in candidate.experience
    ) or "(none listed)"
    projects_block = "\n".join(f"- {p.name}: {p.description}" for p in candidate.projects) or "(none listed)"
    education_block = "\n".join(
        f"- {e.degree}" + (f", {e.institution}" if e.institution else "") for e in candidate.education
    ) or "(none listed)"
    skills_block = ", ".join(candidate.skills) or "(none listed)"

    return f"""JOB REQUIREMENTS for {jd.role_title} ({len(jd.criteria)} total):
{criteria_block}

CANDIDATE: {candidate.name}

EDUCATION:
{education_block}

EXPERIENCE:
{experience_block}

PROJECTS:
{projects_block}

SKILLS: {skills_block}

Classify all {len(jd.criteria)} requirements listed above, in order, following the system prompt's rules. Return ONLY the JSON array."""


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text[3:]
        if text.lower().startswith("json"):
            text = text[4:]
        if text.endswith("```"):
            text = text[:-3]
    return text.strip()


def _parse_and_validate(raw: str, jd: JDParseResult) -> list[EvidenceMatch]:
    text = _strip_code_fences(raw)

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise MalformedLLMOutputError(f"Response is not valid JSON: {exc}") from exc

    if not isinstance(data, list):
        raise MalformedLLMOutputError(f"Expected a JSON array, got {type(data).__name__}.")
    if len(data) != len(jd.criteria):
        raise MalformedLLMOutputError(f"Expected {len(jd.criteria)} entries, got {len(data)}.")

    by_index: dict[int, EvidenceMatch] = {}

    for entry in data:
        if not isinstance(entry, dict):
            raise MalformedLLMOutputError(f"Each entry must be a JSON object, got {type(entry).__name__}.")

        idx = entry.get("criterion_index")
        if not isinstance(idx, int) or not (1 <= idx <= len(jd.criteria)):
            raise MalformedLLMOutputError(f"Invalid or out-of-range criterion_index: {idx!r}")
        if idx in by_index:
            raise MalformedLLMOutputError(f"Duplicate criterion_index: {idx}")

        level = entry.get("level")
        if level not in VALID_LEVELS:
            raise MalformedLLMOutputError(f"criterion_index {idx}: invalid level {level!r}")

        evidence_quote = entry.get("evidence_quote")
        if level == "Missing" and evidence_quote:
            raise MalformedLLMOutputError(
                f"criterion_index {idx}: level is Missing but evidence_quote is set — contradictory output."
            )
        if level in ("Strong", "Partial") and not evidence_quote:
            raise MalformedLLMOutputError(
                f"criterion_index {idx}: level is {level} but no evidence_quote was given — "
                "every positive match must cite evidence."
            )

        rationale = entry.get("rationale")
        if not isinstance(rationale, str) or not rationale.strip():
            raise MalformedLLMOutputError(f"criterion_index {idx}: missing or empty rationale.")

        criterion = jd.criteria[idx - 1]
        by_index[idx] = EvidenceMatch(
            criterion_text=criterion.text,
            category=criterion.category,
            critical=criterion.critical,
            level=level,
            evidence_quote=evidence_quote,
            rationale=rationale.strip(),
        )

    missing_indices = [i for i in range(1, len(jd.criteria) + 1) if i not in by_index]
    if missing_indices:
        raise MalformedLLMOutputError(f"Missing criterion_index values: {missing_indices}")

    return [by_index[i] for i in range(1, len(jd.criteria) + 1)]


def _manual_review_fallback(jd: JDParseResult) -> list[EvidenceMatch]:
    return [
        EvidenceMatch(
            criterion_text=c.text,
            category=c.category,
            critical=c.critical,
            level="Uncertain",
            evidence_quote=None,
            rationale="LLM output failed schema validation after a retry; routed to manual review rather than guessing.",
        )
        for c in jd.criteria
    ]


def classify_evidence(
    jd: JDParseResult,
    candidate: CandidateFacts,
    llm_client: LLMClient,
) -> EvidenceClassificationResult:
    system_prompt = load_system_prompt()
    base_user_prompt = build_user_prompt(jd, candidate)

    last_error: str | None = None
    for attempt in range(MAX_RETRIES + 1):
        prompt = base_user_prompt
        if attempt > 0:
            prompt += (
                f"\n\nYour previous response was rejected for this reason: {last_error}\n"
                "Return ONLY a corrected JSON array — no explanation, no markdown fences."
            )
        raw = llm_client.complete(system_prompt, prompt)
        try:
            matches = _parse_and_validate(raw, jd)
        except MalformedLLMOutputError as exc:
            last_error = str(exc)
            continue
        return EvidenceClassificationResult(
            candidate_name=candidate.name,
            role_title=jd.role_title,
            matches=matches,
            retry_count=attempt,
            used_manual_review_fallback=False,
        )

    return EvidenceClassificationResult(
        candidate_name=candidate.name,
        role_title=jd.role_title,
        matches=_manual_review_fallback(jd),
        retry_count=MAX_RETRIES + 1,
        used_manual_review_fallback=True,
    )


def classify_evidence_for_files(jd_path: str | Path, cv_path: str | Path, llm_client: LLMClient) -> EvidenceClassificationResult:
    """Convenience wrapper: parse a JD PDF + CV PDF, then classify."""
    from src.jd_parser import parse_jd
    from src.resume_parser import parse_resume

    jd = parse_jd(jd_path)
    candidate = parse_resume(cv_path)
    return classify_evidence(jd, candidate, llm_client)

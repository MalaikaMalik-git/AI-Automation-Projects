"""
Day 2 / Session 1 — JD Parser.

Design note (documented deliberately, not hidden): the architecture doc
says AI handles structured JD/CV extraction. For Session 1 specifically,
this parser is rule-based rather than an LLM call. The JD format here
(REQUIRED / PREFERRED / BONUS headers, bulleted lines, an explicit
[CRITICAL] tag) is structured enough that a deterministic parser is more
reliable and reproducible than an LLM for this one document type, and it
means the Session 1 check script can run offline with no API key. The
LLM is reserved for Session 3 (evidence classification), where free-text
CV content genuinely requires it. If a future JD arrives in a format this
parser can't confidently split into sections, `parse_jd` raises rather
than guessing — silent misparsing of requirements is worse than a loud
failure here.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from src.llm_client import LLMClient
from src.pdf_utils import extract_text_from_pdf
from src.schemas import CATEGORY_WEIGHTS, CriterionCategory, JDCriterion, JDParseResult

_VALID_CATEGORIES = {"required", "preferred", "bonus"}
_LLM_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "jd_extraction_system.md"

# Same "one retry on malformed output, then fail loudly" contract as
# evidence_classifier.py's MAX_RETRIES — a JD gets parsed once per batch,
# not once per CV, so unlike evidence classification there's no safe
# "route to manual review" fallback: if extraction can't be trusted after
# one retry, the caller needs to know outright rather than silently
# proceeding with zero or wrong criteria for the whole batch.
_LLM_MAX_RETRIES = 1

_SECTION_HEADERS: dict[str, CriterionCategory] = {
    "required qualifications": "required",
    "required": "required",
    "preferred qualifications": "preferred",
    "preferred": "preferred",
    "bonus": "bonus",
    "bonus qualifications": "bonus",
}

_BULLET_PREFIX_RE = re.compile(r"^(?:[•\-\*]|\(cid:\d+\))\s*")
_CRITICAL_TAG_RE = re.compile(r"\[CRITICAL\]\s*", re.IGNORECASE)


def _is_section_header(line: str) -> CriterionCategory | None:
    normalized = line.strip().lower().rstrip(":")
    return _SECTION_HEADERS.get(normalized)


def _is_bullet_line(line: str) -> bool:
    return bool(_BULLET_PREFIX_RE.match(line.strip()))


def _clean_bullet_text(line: str) -> str:
    return _BULLET_PREFIX_RE.sub("", line.strip()).strip()


def parse_jd_text(text: str, source_file: str | None = None) -> JDParseResult:
    """Parse already-extracted JD text into a JDParseResult."""
    lines = [ln for ln in text.splitlines()]

    # Role title: first non-empty line that isn't a section header or bullet.
    role_title = ""
    for line in lines:
        stripped = line.strip()
        if stripped and not _is_section_header(stripped) and not _is_bullet_line(stripped):
            role_title = stripped
            break
    if not role_title:
        raise ValueError("Could not find a role title in the JD text (expected on or near the first line).")

    criteria: list[JDCriterion] = []
    current_category: CriterionCategory | None = None
    buffer_text: str | None = None
    buffer_category: CriterionCategory | None = None

    def flush_buffer() -> None:
        nonlocal buffer_text, buffer_category
        if buffer_text is None or buffer_category is None:
            return
        critical = bool(_CRITICAL_TAG_RE.search(buffer_text))
        clean_text = _CRITICAL_TAG_RE.sub("", buffer_text).strip()
        if clean_text:
            criteria.append(
                JDCriterion(
                    text=clean_text,
                    category=buffer_category,
                    weight=CATEGORY_WEIGHTS[buffer_category],
                    critical=critical,
                )
            )
        buffer_text, buffer_category = None, None

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        header_category = _is_section_header(stripped)
        if header_category is not None:
            flush_buffer()
            current_category = header_category
            continue

        if current_category is None:
            continue

        if _is_bullet_line(stripped):
            flush_buffer()
            buffer_text = _clean_bullet_text(stripped)
            buffer_category = current_category
        elif buffer_text is not None and not buffer_text.rstrip().endswith((".", ":", ";")):
            # Wrapped continuation of the previous bullet (PDF line-wrap
            # mid-sentence) — append rather than drop or split. If the
            # buffered bullet already ended with sentence punctuation, this
            # line is a new, unrelated block (e.g. a trailing disclaimer),
            # not a continuation, so it's dropped instead of merged.
            buffer_text = f"{buffer_text} {stripped}"

    flush_buffer()

    if not criteria:
        raise ValueError(
            "No criteria extracted — expected bulleted lines under REQUIRED/PREFERRED/BONUS "
            "headers. Check the JD's section headers match the expected format."
        )

    return JDParseResult(role_title=role_title, source_file=source_file, criteria=criteria)


def parse_jd(path: str | Path) -> JDParseResult:
    """Extract text from a JD PDF and parse it into a JDParseResult."""
    path = Path(path)
    text = extract_text_from_pdf(path)
    return parse_jd_text(text, source_file=str(path))


# ---------------------------------------------------------------------------
# Session R1 — LLM-based extraction, for real-world JDs that don't follow
# parse_jd_text's REQUIRED/PREFERRED/BONUS + bullet format (a JD pasted from
# LinkedIn, exported from Word, or written as prose paragraphs). Reuses the
# same LLMClient Protocol / OpenAILLMClient DI pattern already built for
# evidence classification (src/evidence_classifier.py, src/llm_client.py) —
# no new HTTP/timeout/retry machinery is built here, only JD-specific prompt
# building and output validation.
#
# parse_jd_text() above is kept as-is and untouched: it remains the fast,
# offline, deterministic path used by scripts/check_day2_session1.py and
# friends. This function is the new default for the real pipeline
# (src/api.py, src/batch_orchestrator.py) and for any real-world JD that
# doesn't match parse_jd_text's rigid format.
# ---------------------------------------------------------------------------


class JDExtractionError(Exception):
    """Raised when the LLM's JD extraction output doesn't satisfy the JDParseResult contract."""


def load_jd_extraction_system_prompt() -> str:
    return _LLM_PROMPT_PATH.read_text(encoding="utf-8")


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text[3:]
        if text.lower().startswith("json"):
            text = text[4:]
        if text.endswith("```"):
            text = text[:-3]
    return text.strip()


def _parse_and_validate_llm_jd(raw: str, source_file: str | None) -> JDParseResult:
    text = _strip_code_fences(raw)

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise JDExtractionError(f"Response is not valid JSON: {exc}") from exc

    if not isinstance(data, dict):
        raise JDExtractionError(f"Expected a JSON object, got {type(data).__name__}.")

    role_title = data.get("role_title")
    if not isinstance(role_title, str) or not role_title.strip():
        raise JDExtractionError("Missing or empty 'role_title'.")

    raw_criteria = data.get("criteria")
    if not isinstance(raw_criteria, list):
        raise JDExtractionError(f"Expected 'criteria' to be a JSON array, got {type(raw_criteria).__name__}.")
    if not raw_criteria:
        raise JDExtractionError(
            "'criteria' is empty — expected at least one extracted requirement. "
            "If the JD text genuinely has none, this is unexpected input, not a valid result."
        )

    criteria: list[JDCriterion] = []
    for i, entry in enumerate(raw_criteria):
        if not isinstance(entry, dict):
            raise JDExtractionError(f"criteria[{i}]: expected a JSON object, got {type(entry).__name__}.")

        entry_text = entry.get("text")
        if not isinstance(entry_text, str) or not entry_text.strip():
            raise JDExtractionError(f"criteria[{i}]: missing or empty 'text'.")

        category = entry.get("category")
        if category not in _VALID_CATEGORIES:
            raise JDExtractionError(f"criteria[{i}]: invalid category {category!r}, expected one of {_VALID_CATEGORIES}.")

        critical = entry.get("critical", False)
        if not isinstance(critical, bool):
            raise JDExtractionError(f"criteria[{i}]: 'critical' must be a boolean, got {type(critical).__name__}.")

        criteria.append(
            JDCriterion(
                text=entry_text.strip(),
                category=category,
                weight=CATEGORY_WEIGHTS[category],
                critical=critical,
            )
        )

    return JDParseResult(role_title=role_title.strip(), source_file=source_file, criteria=criteria)


def extract_jd_with_llm(text: str, llm_client: LLMClient, source_file: str | None = None) -> JDParseResult:
    """
    Extract a JDParseResult from free-form JD text using an LLM, for
    real-world JDs that don't match parse_jd_text's rigid
    REQUIRED/PREFERRED/BONUS + bullet format.

    Same reliability contract as classify_evidence(): the model's raw JSON
    output is validated against the JDParseResult/JDCriterion schema before
    it's trusted. One malformed response gets exactly one retry, with the
    validation error fed back so the model can correct itself. If it's
    still malformed after the retry, this raises JDExtractionError rather
    than guessing or silently returning an empty/wrong result — a JD is
    parsed once per batch and everything downstream depends on it, so a
    quiet wrong answer here would be worse than a loud failure.
    """
    system_prompt = load_jd_extraction_system_prompt()
    base_user_prompt = (
        "Extract the role title and every hiring requirement from this job description. "
        "Return ONLY the JSON object described in the system prompt.\n\n"
        f"JOB DESCRIPTION TEXT:\n{text}"
    )

    last_error: str | None = None
    for attempt in range(_LLM_MAX_RETRIES + 1):
        prompt = base_user_prompt
        if attempt > 0:
            prompt += (
                f"\n\nYour previous response was rejected for this reason: {last_error}\n"
                "Return ONLY a corrected JSON object — no explanation, no markdown fences."
            )
        raw = llm_client.complete(system_prompt, prompt)
        try:
            return _parse_and_validate_llm_jd(raw, source_file)
        except JDExtractionError as exc:
            last_error = str(exc)
            continue

    raise JDExtractionError(
        f"LLM JD extraction failed validation after {_LLM_MAX_RETRIES + 1} attempt(s). "
        f"Last error: {last_error}"
    )


def extract_jd_from_pdf_with_llm(path: str | Path, llm_client: LLMClient) -> JDParseResult:
    """Convenience wrapper: extract text from a JD PDF, then run LLM extraction on it."""
    path = Path(path)
    text = extract_text_from_pdf(path)
    return extract_jd_with_llm(text, llm_client, source_file=str(path))

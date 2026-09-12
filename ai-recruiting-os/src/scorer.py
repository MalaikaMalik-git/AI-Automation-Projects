"""
Day 2 / Session 4 — Deterministic Scorer.

Per the architecture doc: "The LLM never invents the numeric score." This
module is the only place a number gets computed, and it's computed from
EvidenceMatch.level alone (Strong/Partial/Missing/Uncertain) — plain
arithmetic, no LLM call, fully reproducible for the same evidence input.

Guardrail (per the sprint plan, "a critical missing skill cannot receive
Strong Fit", and docs/day1_scope.md's Time protection rule that
uncertainty must trigger review, never silently become a full match):
a candidate can only reach "Strong Fit" if every [CRITICAL] requirement
is Strong AND no requirement is Uncertain — regardless of how high the
weighted score is otherwise.
"""
from __future__ import annotations

from src.schemas import CATEGORY_WEIGHTS, EvidenceClassificationResult, EvidenceMatch, ScoreResult

LEVEL_CREDIT: dict[str, float] = {
    "Strong": 1.0,
    "Partial": 0.5,
    "Missing": 0.0,
    # Uncertain earns no credit — the same as Missing, not a compromise
    # between Strong and Missing. Confidence is tracked separately via
    # has_uncertain, which independently blocks Strong Fit below.
    "Uncertain": 0.0,
}

# First-pass thresholds. Day 4 ("Evaluate, Harden, and Tune" in the sprint
# plan) explicitly reruns the full 8-CV labeled set and tunes these —
# they are a documented starting point, not a final calibration.
STRONG_FIT_THRESHOLD = 75.0
MANUAL_REVIEW_THRESHOLD = 40.0


def _credit(match: EvidenceMatch) -> float:
    return LEVEL_CREDIT[match.level] * CATEGORY_WEIGHTS[match.category]


def score_candidate(result: EvidenceClassificationResult) -> ScoreResult:
    """Compute a ScoreResult from an EvidenceClassificationResult's matches."""
    matches = result.matches
    if not matches:
        raise ValueError("Cannot score an EvidenceClassificationResult with no matches.")

    total_weight = sum(CATEGORY_WEIGHTS[m.category] for m in matches)
    earned_weight = sum(_credit(m) for m in matches)
    score = round(100.0 * earned_weight / total_weight, 1) if total_weight else 0.0

    strong_count = sum(1 for m in matches if m.level == "Strong")
    partial_count = sum(1 for m in matches if m.level == "Partial")
    missing_count = sum(1 for m in matches if m.level == "Missing")
    uncertain_count = sum(1 for m in matches if m.level == "Uncertain")

    critical_unmet = result.critical_unmet
    has_uncertain = uncertain_count > 0

    if critical_unmet or has_uncertain:
        # Cannot reach Strong Fit no matter the score. Still distinguish
        # Manual Review from Low Match by score, so a candidate who's
        # otherwise excellent but has one uncertain/critical gap isn't
        # auto-rejected the same as someone with almost nothing relevant.
        recommendation = "Manual Review" if score >= MANUAL_REVIEW_THRESHOLD else "Low Match"
    elif score >= STRONG_FIT_THRESHOLD:
        recommendation = "Strong Fit"
    elif score >= MANUAL_REVIEW_THRESHOLD:
        recommendation = "Manual Review"
    else:
        recommendation = "Low Match"

    return ScoreResult(
        score=score,
        strong_count=strong_count,
        partial_count=partial_count,
        missing_count=missing_count,
        uncertain_count=uncertain_count,
        critical_unmet=critical_unmet,
        has_uncertain=has_uncertain,
        recommendation=recommendation,
    )

"""
Pydantic schemas shared across the AI Recruiting OS pipeline.

Day 2 / Session 1 introduces JDCriterion and JDParseResult only. Later
sessions (resume extraction, evidence classification, scoring) will add
their own schemas to this module rather than starting a new file per
session, so the whole pipeline's data contracts live in one place.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

CriterionCategory = Literal["required", "preferred", "bonus"]

# Deterministic, explicit per-category weights. These are frozen here in
# Session 1 so the Day 2 Session 4 scorer has no ambiguity to resolve later.
# Required criteria weigh more than preferred, which weigh more than bonus.
# The [CRITICAL] flag is tracked separately from weight: a critical
# requirement scored Missing/Uncertain must be able to veto a Strong Fit
# outcome regardless of how the weighted total nets out (enforced in the
# Session 4 scorer, not here).
CATEGORY_WEIGHTS: dict[CriterionCategory, float] = {
    "required": 3.0,
    "preferred": 1.5,
    "bonus": 0.5,
}


class JDCriterion(BaseModel):
    """A single requirement extracted from a job description."""

    text: str = Field(..., description="The requirement as stated in the JD, with any [CRITICAL] tag stripped.")
    category: CriterionCategory
    weight: float = Field(..., description="Deterministic weight from CATEGORY_WEIGHTS, set by category.")
    critical: bool = Field(
        default=False,
        description="True if the JD explicitly flagged this requirement as [CRITICAL]. "
        "A critical requirement that isn't Strong can never let the overall result reach Strong Fit.",
    )


class JDParseResult(BaseModel):
    """The full structured output of parsing one job description."""

    role_title: str = Field(..., description="Job title as stated at the top of the JD.")
    source_file: Optional[str] = Field(default=None, description="Path to the source JD file, if parsed from a file.")
    criteria: list[JDCriterion] = Field(default_factory=list)

    @property
    def required(self) -> list[JDCriterion]:
        return [c for c in self.criteria if c.category == "required"]

    @property
    def preferred(self) -> list[JDCriterion]:
        return [c for c in self.criteria if c.category == "preferred"]

    @property
    def bonus(self) -> list[JDCriterion]:
        return [c for c in self.criteria if c.category == "bonus"]

    @property
    def critical_criteria(self) -> list[JDCriterion]:
        return [c for c in self.criteria if c.critical]


# ---------------------------------------------------------------------------
# Day 2 / Session 2 — Resume extraction
# ---------------------------------------------------------------------------
# These schemas describe what the rule-based resume parser (src/resume_parser.py)
# pulls out of one candidate's CV text. They're intentionally close to the CV's
# natural structure (a job has a title/company/dates/bullets; a project has a
# name/description) so Session 3's evidence classifier can quote directly from
# fields here rather than re-deriving structure from raw text.


class ExperienceEntry(BaseModel):
    """One job/role listed under the CV's EXPERIENCE section."""

    title: str
    company: str
    start_date: Optional[str] = Field(default=None, description="As written in the CV, e.g. '08/2023'.")
    end_date: Optional[str] = Field(default=None, description="As written in the CV, e.g. 'Present' or '07/2023'.")
    location: Optional[str] = None
    bullets: list[str] = Field(default_factory=list, description="Achievement/responsibility lines, wrapped lines rejoined.")


class ProjectEntry(BaseModel):
    """One entry under KEY PROJECTS / PROJECTS."""

    name: str
    description: str = Field(default="", description="Wrapped lines rejoined into one description.")


class EducationEntry(BaseModel):
    """One entry under EDUCATION."""

    degree: str
    institution: Optional[str] = None
    dates: Optional[str] = None


class CandidateFacts(BaseModel):
    """
    The full structured output of parsing one candidate's resume.

    This is deliberately a *facts* schema, not a judgment schema: it records
    what the CV says, not whether it's a good fit. Session 3's evidence
    classifier is what compares this against JDParseResult and makes Strong/
    Partial/Missing/Uncertain calls.
    """

    name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    source_file: Optional[str] = Field(default=None, description="Path to the source CV file, if parsed from a file.")

    skills: list[str] = Field(default_factory=list)
    experience: list[ExperienceEntry] = Field(default_factory=list)
    projects: list[ProjectEntry] = Field(default_factory=list)
    education: list[EducationEntry] = Field(default_factory=list)

    parse_warnings: list[str] = Field(
        default_factory=list,
        description="Non-fatal extraction issues (e.g. no email found, no EXPERIENCE section detected). "
        "Session 3/4 can use a non-empty list here as one signal toward routing a candidate to manual review, "
        "since low-confidence extraction shouldn't silently produce a confident score.",
    )


# ---------------------------------------------------------------------------
# Day 2 / Session 3 — Evidence classification
# ---------------------------------------------------------------------------
# The LLM's only job here is a categorical judgment call per requirement,
# grounded in a quote from the candidate's own facts. Note there is no
# numeric field anywhere below: "the LLM never invents the numeric score"
# (architecture doc) is enforced structurally, not just by prompt wording —
# the Session 4 scorer computes the number in plain code from `level` alone.

EvidenceLevel = Literal["Strong", "Partial", "Missing", "Uncertain"]


class EvidenceMatch(BaseModel):
    """One JD criterion classified against one candidate's facts."""

    criterion_text: str = Field(..., description="Copied verbatim from the matching JDCriterion.")
    category: CriterionCategory
    critical: bool
    level: EvidenceLevel
    evidence_quote: Optional[str] = Field(
        default=None,
        description="A quote drawn from the candidate's facts supporting this level. "
        "Required for Strong/Partial. Must be None for Missing (a quote there would be self-contradictory). "
        "Optional for Uncertain.",
    )
    rationale: str = Field(..., description="One-sentence explanation of why this level was chosen.")


class EvidenceClassificationResult(BaseModel):
    """Full output of classifying one candidate against one JD's criteria."""

    candidate_name: str
    role_title: str
    matches: list[EvidenceMatch] = Field(default_factory=list)
    retry_count: int = Field(
        default=0, description="How many additional LLM calls were needed after the first attempt."
    )
    used_manual_review_fallback: bool = Field(
        default=False,
        description="True if the LLM's output never validated after retrying, so every criterion was routed "
        "to Uncertain/manual-review instead of guessing — see docs/day1_scope.md's Time protection rule: "
        "uncertainty must trigger review, never silently become a full match.",
    )

    @property
    def critical_unmet(self) -> bool:
        """True if any critical criterion is not Strong — used by Session 4 to veto Strong Fit outcomes."""
        return any(m.critical and m.level != "Strong" for m in self.matches)


# ---------------------------------------------------------------------------
# Day 2 / Session 4 — Deterministic scoring + one-CV endpoint
# ---------------------------------------------------------------------------
# The score is computed here in plain code from EvidenceMatch.level alone —
# never by asking the LLM for a number. See src/scorer.py.

Recommendation = Literal["Strong Fit", "Manual Review", "Low Match"]


class ScoreResult(BaseModel):
    """Deterministic scoring output — computed in code, never by the LLM."""

    score: float = Field(..., ge=0.0, le=100.0, description="Weighted percentage of criteria met, 0-100.")
    strong_count: int
    partial_count: int
    missing_count: int
    uncertain_count: int
    critical_unmet: bool = Field(
        ..., description="True if a [CRITICAL] requirement is not Strong. Vetoes Strong Fit regardless of score."
    )
    has_uncertain: bool = Field(
        ..., description="True if any requirement is Uncertain. Also vetoes Strong Fit — never silently a full match."
    )
    recommendation: Recommendation


class ScreeningResponse(BaseModel):
    """The full response of the /screen-one endpoint."""

    candidate_name: str
    role_title: str
    score_result: ScoreResult
    evidence: list[EvidenceMatch] = Field(default_factory=list)
    processing_status: Literal["completed", "manual_review_required"] = Field(
        ...,
        description="'manual_review_required' means the PIPELINE itself couldn't produce a confident result "
        "(evidence classification fell back after failed validation, or resume extraction raised warnings) — "
        "distinct from `recommendation`, which is the score-driven business outcome of a pipeline that worked fine.",
    )
    retry_count: int = 0
    used_manual_review_fallback: bool = False
    parse_warnings: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Day 3 / Session 1 — Batch orchestration
# ---------------------------------------------------------------------------
# Decision gate (per docs/day3_plan.md): this schema pair freezes here.
# Sessions 2-3 (Airtable, Slack) consume BatchResult as-is — they don't
# reshape it. Each item wraps the existing ScreeningResponse unchanged
# rather than inventing a new per-candidate shape, per the plan's explicit
# instruction to reuse Session 4's schema, not reshape it.

BatchItemStatus = Literal["completed", "manual_review_required", "error"]


class BatchItemResult(BaseModel):
    """
    One CV's outcome within a batch. Wraps ScreeningResponse for anything
    that made it through the pipeline; on a per-file failure (unreadable
    PDF, parse failure, unexpected exception), `screening` is None and
    `error` carries the reason instead — the batch keeps going regardless.
    """

    source_file: str = Field(..., description="Original uploaded filename for this CV.")
    status: BatchItemStatus
    screening: Optional[ScreeningResponse] = Field(
        default=None, description="Present when status is 'completed' or 'manual_review_required'."
    )
    error: Optional[str] = Field(
        default=None, description="Present when status is 'error' — why this one CV couldn't be screened."
    )


class BatchResult(BaseModel):
    """The full response of the /screen-batch endpoint."""

    role_title: str
    total: int
    completed_count: int
    manual_review_count: int
    error_count: int
    items: list[BatchItemResult] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Day 3 / Session 2 — Airtable integration
# ---------------------------------------------------------------------------
# One row per candidate. `ai_recommendation` and `recruiter_decision` are
# kept as clearly separate concerns at the field-mapping level (see
# src/airtable_service.py's build_record_fields): the AI's output populates
# the former; the latter is always written empty and is the recruiter's own
# field to fill in later, per the sprint plan's front-page requirement that
# the recruiter retains final hiring authority.

AirtableUploadStatus = Literal["uploaded", "error"]


class AirtableUploadResult(BaseModel):
    """The outcome of uploading one batch item's row to Airtable."""

    source_file: str
    status: AirtableUploadStatus
    airtable_record_id: Optional[str] = Field(default=None, description="Present when status is 'uploaded'.")
    error: Optional[str] = Field(default=None, description="Present when status is 'error'.")


# ---------------------------------------------------------------------------
# Day 3 / Session 3 — Slack integration + full batch wiring
# ---------------------------------------------------------------------------
# The final summary message is the load-bearing deliverable (Day 3 passes
# without it never happening); per-candidate strong-fit alerts are the
# plan's explicit "add only if time remains" extra, so `SlackNotifyResult`
# tracks them as a count, not a hard pass/fail condition. Note this does
# NOT touch `BatchResult` — the Session 1 decision gate holds. This wraps
# `BatchResult` in a new envelope instead of reshaping it.

SlackNotifyStatus = Literal["sent", "partial", "skipped", "error"]

# Session R4 — which route actually delivered a batch's results to
# Airtable/Slack. See ScreenBatchResult.delivery_path for the full meaning
# of each value.
DeliveryPath = Literal["n8n", "direct_fallback", "not_configured"]


class SlackNotifyResult(BaseModel):
    """
    The outcome of notifying Slack about one batch run.

    - "sent": the summary message went through (and every attempted
      strong-fit alert, if any, also went through).
    - "partial": the summary message went through but at least one
      strong-fit alert failed to send — the alerts are the optional extra,
      so a partial alert failure doesn't downgrade this to "error".
    - "skipped": Slack notification wasn't attempted (e.g. no client
      configured for this run).
    - "error": the summary message itself failed to send.
    """

    status: SlackNotifyStatus
    summary_sent: bool = False
    alerts_attempted: int = 0
    alerts_sent: int = 0
    error: Optional[str] = Field(default=None, description="Present when status is 'error' — why the summary failed.")


class ScreenBatchResult(BatchResult):
    """
    The full response of the fully-wired /screen-batch endpoint:
    orchestrator -> Airtable -> Slack, in one response.

    Subclasses BatchResult rather than wrapping it, so the Session 1
    decision gate holds literally: every field BatchResult already had
    (role_title, total, completed_count, manual_review_count, error_count,
    items) is still present, unchanged, at the same top-level keys —
    `BatchResult.model_validate(a_ScreenBatchResult_payload)` still passes,
    which is exactly what scripts/check_day3_session1.py's Part 4 already
    asserts against the live endpoint. Airtable and Slack outcomes are
    additive fields, not a reshape.
    """

    airtable_results: list[AirtableUploadResult] = Field(default_factory=list)
    airtable_base_url: Optional[str] = Field(
        default=None, description="Link to the Airtable base, included in the Slack summary when configured."
    )
    airtable_error: Optional[str] = Field(
        default=None, description="Present if the Airtable client itself could not be constructed/used for this run."
    )
    slack: SlackNotifyResult
    delivery_path: DeliveryPath = Field(
        default="not_configured",
        description=(
            "Session R4 — which route actually delivered this batch's results: "
            "'n8n' (the primary orchestrator succeeded), 'direct_fallback' (n8n was "
            "configured but failed, so FastAPI called Airtable/Slack directly as a "
            "fallback), or 'not_configured' (N8N_WEBHOOK_URL isn't set for this run, "
            "so the direct path was used without ever attempting n8n)."
        ),
    )
    delivery_note: Optional[str] = Field(
        default=None,
        description="Present when delivery_path is 'direct_fallback' — the reason n8n delivery failed.",
    )

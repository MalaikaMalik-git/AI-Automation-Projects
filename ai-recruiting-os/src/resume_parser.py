"""
Day 2 / Session 2 — Resume Extraction.

Design note (same rationale as src/jd_parser.py): this is a rule-based
parser, not an LLM call. The CVs in data/cvs/ were built to a consistent
template (NAME / TITLE line, contact line, SUMMARY / EXPERIENCE / KEY
PROJECTS / EDUCATION / SKILLS headers, "(cid:127)"-bulleted achievements),
so a deterministic parser is more reproducible than an LLM here — and it
means this session's check script runs offline with no API key, same as
Session 1. The LLM is still reserved for Session 3, where the real
judgment work (matching free-text evidence against JD requirements) needs
it.

This parser is tuned against 01_ayesha_raza.pdf (this session's target)
and cross-checked against 02_bilal_ahmed.pdf and 06_usman_sheikh.pdf,
which share the same template. 08_ali_raza_canva.pdf uses a genuinely
scrambled two-column layout where even word-position-sorted extraction
produces interleaved section content (contact info mid-sentence, etc.) —
that CV is explicitly Day 3/4 hardening territory (see labels.csv), not a
Session 2 target. Rather than silently mis-extracting a name or company
from a badly scrambled input, low-confidence extractions are recorded in
CandidateFacts.parse_warnings instead of failing outright, so a resume
that doesn't fit the template still produces a (flagged) result rather
than crashing the batch — the batching/failure-isolation behavior this
sets up matters more from Day 3 onward, but starting the pattern here
means nothing downstream has to special-case "no warnings field existed
yet."
"""
from __future__ import annotations

import re
from pathlib import Path

from src.pdf_utils import extract_text_from_pdf
from src.schemas import CandidateFacts, EducationEntry, ExperienceEntry, ProjectEntry

_SECTION_HEADERS = {
    "summary",
    "experience",
    "key projects",
    "projects",
    "education",
    "skills",
    "writing",
}

_BULLET_PREFIX_RE = re.compile(r"^(?:[•\-\*]|\(cid:\d+\))\s*")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# Requires a leading '+' so this doesn't accidentally match date ranges
# like "08/2023" or ID-looking numbers elsewhere on the page.
_PHONE_RE = re.compile(r"\+\d{1,3}[\s-]?\d{2,4}[\s-]?\d{6,8}")
_DATE_LINE_RE = re.compile(
    r"^(?P<start>\d{1,2}/\d{4})\s*[–-]\s*(?P<end>Present|\d{1,2}/\d{4})"
    r"(?:\s*[·•]\s*(?P<location>.*))?$"
)
_DASH_SPLIT_RE = re.compile(r"\s+[—–]\s+")
_SENTENCE_END = (".", ":", ";")
_SKILL_CATEGORY_PREFIXES = ("AI / ML & LLMs", "Vector Databases", "Backend & Cloud")


def _is_header(line: str) -> str | None:
    normalized = line.strip().lower().rstrip(":")
    return normalized if normalized in _SECTION_HEADERS else None


def _is_bullet_line(line: str) -> bool:
    return bool(_BULLET_PREFIX_RE.match(line.strip()))


def _clean_bullet(line: str) -> str:
    return _BULLET_PREFIX_RE.sub("", line.strip()).strip()


def _split_sections(lines: list[str]) -> dict[str, list[str]]:
    """Group non-empty lines under whichever known header precedes them."""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            continue
        header = _is_header(stripped)
        if header is not None:
            current = header
            sections.setdefault(current, [])
            continue
        if current is not None:
            sections[current].append(stripped)
    return sections


def _split_respecting_parens(text: str) -> list[str]:
    """Comma-split that won't break apart 'AWS (ECS, S3)' into two pieces."""
    parts: list[str] = []
    depth = 0
    buf = ""
    for ch in text:
        if ch == "(":
            depth += 1
            buf += ch
        elif ch == ")":
            depth = max(0, depth - 1)
            buf += ch
        elif ch == "," and depth == 0:
            parts.append(buf)
            buf = ""
        else:
            buf += ch
    if buf.strip():
        parts.append(buf)
    return parts


def _parse_skills(lines: list[str]) -> list[str]:
    skills: list[str] = []
    for raw in lines:
        line = _clean_bullet(raw)
        if not line:
            continue
        for prefix in _SKILL_CATEGORY_PREFIXES:
            if line.startswith(prefix):
                line = line[len(prefix):].strip()
                break
        for token in _split_respecting_parens(line):
            token = token.strip()
            if token:
                skills.append(token)
    seen: set[str] = set()
    deduped: list[str] = []
    for s in skills:
        key = s.lower()
        if key not in seen:
            seen.add(key)
            deduped.append(s)
    return deduped


def _parse_experience(lines: list[str]) -> list[ExperienceEntry]:
    entries: list[ExperienceEntry] = []
    current: ExperienceEntry | None = None
    pending_bullet: str | None = None

    def flush_bullet() -> None:
        nonlocal pending_bullet
        if pending_bullet is not None and current is not None:
            current.bullets.append(pending_bullet.strip())
        pending_bullet = None

    for line in lines:
        if _is_bullet_line(line):
            flush_bullet()
            pending_bullet = _clean_bullet(line)
            continue

        date_match = _DATE_LINE_RE.match(line)
        if date_match is not None and current is not None and current.start_date is None:
            flush_bullet()
            current.start_date = date_match.group("start")
            current.end_date = date_match.group("end")
            current.location = date_match.group("location")
            continue

        if pending_bullet is not None and not pending_bullet.rstrip().endswith(_SENTENCE_END):
            # Wrapped continuation of the bullet in progress.
            pending_bullet = f"{pending_bullet} {line}"
            continue

        # Otherwise this line starts a new role: "Title, Company".
        flush_bullet()
        if "," in line:
            title, company = line.split(",", 1)
        else:
            title, company = line, ""
        current = ExperienceEntry(title=title.strip(), company=company.strip())
        entries.append(current)

    flush_bullet()

    # Fallback for prose-style CVs with neither "(cid:127)"-bulleted
    # achievements nor MM/YYYY date lines (see 08_ali_raza_canva.pdf,
    # Day 4 Session 3): every line falls through to "starts a new role"
    # above, shredding one job into one bogus entry per sentence. Detect
    # that pattern — every entry ended up with zero bullets and zero
    # matched dates — and collapse back into a single coherent entry
    # instead, treating the later fragments as the role's achievement
    # text rather than as separate jobs. Gated on BOTH conditions being
    # true for the whole section, so a normally-formatted CV (which has
    # real bullets and/or real dates) can never hit this path.
    if len(entries) > 1 and not any(e.bullets for e in entries) and not any(e.start_date for e in entries):
        first = entries[0]
        collapsed_bullets = [e.title for e in entries[1:] if e.title]
        return [
            ExperienceEntry(
                title=first.title,
                company=first.company,
                start_date=first.start_date,
                end_date=first.end_date,
                location=first.location,
                bullets=collapsed_bullets,
            )
        ]
    return entries


def _parse_projects(lines: list[str]) -> list[ProjectEntry]:
    projects: list[ProjectEntry] = []
    name: str | None = None
    desc: str | None = None

    def flush() -> None:
        if name is not None:
            projects.append(ProjectEntry(name=name.strip(), description=(desc or "").strip()))

    for line in lines:
        if desc is not None and not desc.rstrip().endswith(_SENTENCE_END):
            desc = f"{desc} {line}"
            continue
        parts = _DASH_SPLIT_RE.split(line, maxsplit=1)
        if len(parts) == 2:
            flush()
            name, desc = parts[0], parts[1]
        elif desc is not None:
            desc = f"{desc} {line}"
        # else: a line with no dash and no project started yet — skip it
        # rather than guess at a project name from a fragment.

    flush()
    if projects:
        return projects

    # Fallback for prose-style project sections with no "Name — description"
    # dash convention (see 08_ali_raza_canva.pdf, Day 4 Session 3): every
    # line has no dash to split on, so the loop above skips all of them and
    # returns an empty list even though real project content exists. Only
    # triggers when normal parsing found nothing at all, so a CV that
    # already parses correctly (the dash-format CVs) is unaffected.
    if lines:
        return [ProjectEntry(name=lines[0].strip(), description=" ".join(lines[1:]).strip())]
    return []


def _parse_education(lines: list[str]) -> list[EducationEntry]:
    entries: list[EducationEntry] = []
    for line in lines:
        parts = _DASH_SPLIT_RE.split(line, maxsplit=1)
        if len(parts) != 2:
            entries.append(EducationEntry(degree=line.strip()))
            continue
        degree, rest = parts[0].strip(), parts[1].strip()
        if "," in rest:
            institution, dates = rest.rsplit(",", 1)
            entries.append(EducationEntry(degree=degree, institution=institution.strip(), dates=dates.strip()))
        else:
            entries.append(EducationEntry(degree=degree, institution=rest))
    return entries


def parse_resume_text(text: str, source_file: str | None = None) -> CandidateFacts:
    """Parse already-extracted resume text into a CandidateFacts."""
    warnings: list[str] = []
    all_lines = [ln for ln in text.splitlines()]
    non_empty = [ln.strip() for ln in all_lines if ln.strip()]

    name = non_empty[0] if non_empty else ""
    if not name:
        warnings.append("Could not find a name on the first line of the CV text.")

    email_match = _EMAIL_RE.search(text)
    if email_match is None:
        # Fallback for a narrow sidebar column wrapping an email across two
        # lines (see 08_ali_raza_canva.pdf: "ali.raza.contact@\nexample.com"
        # — a real layout quirk, not a parsing bug). Only join a line onto
        # the next one when it ends with '@' — collapsing ALL whitespace in
        # the document is too aggressive and lets the greedy local-part
        # character class swallow unrelated preceding words into a bogus
        # match.
        stitched_lines: list[str] = []
        text_lines = text.split("\n")
        i = 0
        while i < len(text_lines):
            line = text_lines[i]
            if line.rstrip().endswith("@") and i + 1 < len(text_lines):
                stitched_lines.append(line.rstrip() + text_lines[i + 1].lstrip())
                i += 2
            else:
                stitched_lines.append(line)
                i += 1
        email_match = _EMAIL_RE.search("\n".join(stitched_lines))
    email = email_match.group(0) if email_match else None
    if email is None:
        warnings.append("No email address found in CV text.")

    phone_match = _PHONE_RE.search(text)
    phone = phone_match.group(0) if phone_match else None
    if phone is None:
        warnings.append("No phone number found in CV text.")

    sections = _split_sections(all_lines)

    experience: list[ExperienceEntry] = []
    if "experience" in sections:
        experience = _parse_experience(sections["experience"])
    else:
        warnings.append("No EXPERIENCE section detected.")

    projects: list[ProjectEntry] = []
    projects_lines = sections.get("key projects") or sections.get("projects")
    if projects_lines:
        projects = _parse_projects(projects_lines)
    else:
        warnings.append("No KEY PROJECTS/PROJECTS section detected.")

    education: list[EducationEntry] = []
    if "education" in sections:
        education = _parse_education(sections["education"])
    else:
        warnings.append("No EDUCATION section detected.")

    skills: list[str] = []
    if "skills" in sections:
        skills = _parse_skills(sections["skills"])
    else:
        warnings.append("No SKILLS section detected.")

    return CandidateFacts(
        name=name,
        email=email,
        phone=phone,
        source_file=source_file,
        skills=skills,
        experience=experience,
        projects=projects,
        education=education,
        parse_warnings=warnings,
    )


def parse_resume(path: str | Path) -> CandidateFacts:
    """Extract text from a resume PDF and parse it into a CandidateFacts."""
    path = Path(path)
    text = extract_text_from_pdf(path)
    return parse_resume_text(text, source_file=str(path))

# Architecture — Student AI Guidance Portal Counsellor

## High level

The existing FastAPI application remains the system of record for structured
college and scholarship data. The new counsellor is an orchestration module:
it decides what evidence is needed, retrieves it, applies deterministic rules,
then asks the LLM to explain the resulting evidence to the student.

```
Student question + profile + preferences
        |
        v
Counsellor orchestration module
        |
        +--> intent and evidence planner
        |      |-- determine pathway, admission, scholarship, review, or safety need
        |      `-- decide whether DB evidence is sufficient and current
        |
        +--> local retrieval module
        |      |-- pathways / colleges / scholarship facts
        |      `-- deterministic eligibility evaluation
        |
        +--> live research module (only when needed)
        |      |-- official-source research for changing material facts
        |      `-- current student-experience research for subjective questions
        |
        +--> verification-and-ingestion module
        |      |-- validate source authority, academic year, freshness, and schema
        |      |-- compare evidence with current facts
        |      `-- add / update / retain / conflict / reject with audit trail
        |
        `--> grounded answer composer + LLM
               |-- source-backed facts and calculated eligibility only
               `-- citations, uncertainty, actions, notices
        |
        v
Student response
```

## Primary modules and their interfaces

### Counsellor orchestration module

**Interface:** `answer(question, student_context) -> CounsellingResponse`

This deep module owns the complexity of planning retrieval, handling missing
facts, combining deterministic results, and rendering a safe answer. Callers
do not choose individual DB queries or web tools.

### Eligibility module

**Interface:** `evaluate(profile, opportunity) -> EligibilityAssessment`

It evaluates state, category, education level, marks, income, PWD and any
future structured criteria. It returns per-criterion evidence and one of four
statuses: eligible, potentially eligible, not eligible, or insufficient
verified data. It never relies on semantic similarity for a hard rule.

### Evidence verification-and-ingestion module

**Interface:** `assess(candidate_evidence) -> EvidenceDecision`

It is the only module allowed to write sourced facts. It validates source
class, publication date, effective academic year, field completeness, and
conflicts. The decision is one of `reuse`, `add`, `supersede`, `conflict`, or
`reject`. A conflict between current authoritative sources must be surfaced,
not guessed away.

### Student-experience module

**Interface:** `summarize(college, research_window) -> ExperienceSnapshot`

This module fetches current, permitted forum/community evidence only when a
question needs it. It produces source-attributed aggregates and short
observations, never an unsupported institutional claim. Raw third-party review
text and usernames are not stored by default.

### Safety-notice module

**Interface:** `notices_for(college, now) -> list[SafetyNotice]`

It returns material notices automatically whenever a college is recommended.
It tracks allegation/outcome status, severity, sources, expiration, and
historical context independently from the college-experience label.

## Retrieval policy

| Need | First source | Live retrieval? | Storage |
|---|---|---|---|
| City, recognised status, course list | verified DB fact | only if missing/stale | structured fact + evidence history |
| Admission eligibility/process/deadline | verified DB fact | yes if year-sensitive or stale | structured fact + source/version history |
| Scholarship criteria/deadline | verified DB fact | yes if time-sensitive or stale | structured fact + source/version history |
| “What do students think?” | no DB assumption | yes, on demand | permitted aggregate snapshot only |
| Google public rating | provider integration | live display only | no copied permanent rating/content |
| Serious event | verified safety record | live recheck when material | notice lifecycle + minimal audit history |

## Freshness and conflict policy

- Every material official fact records `effective_academic_year` and
  `verified_at`.
- Admission rules, counselling routes, entrance exams, scholarship deadlines,
  fees, and reservation requirements are stale at the relevant cycle boundary
  or earlier when a trusted newer publication appears.
- A newer authoritative source can supersede an older fact but must not delete
  it; the old record becomes historical.
- Two authoritative current sources that disagree produce a `conflict` result
  and an honest student-facing explanation.

## LLM boundary

The LLM writes clear counselling prose. It receives only retrieved facts,
eligibility assessments, source citations, student preferences, and clearly
labelled community observations. It may not manufacture a source, eligibility
result, deadline, or rating.

## Existing-code integration

- `Backend/app/services/recommendation.py` becomes the initial seam for the
  eligibility module.
- `Backend/app/services/embeddings.py` supports semantic candidate retrieval,
  but does not replace eligibility checks.
- `Backend/app/services/ai_guidance.py` becomes a grounded answer composer;
  raw prompt construction should not own retrieval policy.
- `Backend/app/api/routers/recommendations.py` becomes the entry point for a
  counsellor endpoint after the modules above exist.
- `Backend/app/api/routers/external.py` currently reads mocked local data; it
  must not be represented as live-government synchronization.

## Runtime and observability

- Long-running research/verification runs in a job queue, not inside a normal
  student request.
- A student request may use a bounded live lookup and return a pending/retry
  state if verification cannot complete promptly.
- Log source domain, evidence decision, fact version, freshness decision,
  latency, and failure class. Do not log sensitive profile fields or raw review
  content.

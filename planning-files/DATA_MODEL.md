# Data Model — Student AI Guidance Portal Counsellor

## Existing entities to retain

- `users` — account identity and authentication.
- `colleges` — stable directory information and admission-related fields.
- `scholarships` — structured scholarship rules and application details.
- `user_scholarships` — student bookmarks.

The existing `Scholarship` fields remain useful for deterministic eligibility:
state, education level, marks, income, category, and PWD requirement.

## New entities

### `student_profiles`

One editable profile per user. Sensitive fields are optional and used only for
eligibility calculations that need them.

| Field | Notes |
|---|---|
| user_id | FK, unique |
| education_level, current_branch | current academic context |
| marks_percent, family_income | optional eligibility inputs |
| domicile_state, category, is_pwd | optional eligibility inputs |
| entrance_exam_status | structured list/status, not free prose |
| documents_available | structured checklist |
| updated_at | profile freshness |

### `student_preferences`

| Field | Notes |
|---|---|
| user_id | FK, unique |
| budget_limit, preferred_states | ranking preferences |
| preferred_branches, career_goal | guidance/retrieval signals |
| hostel_required, college_types | practical filters |
| risk_sensitivity | controls prominence of non-critical experience signals |

Preferences must never alter a hard eligibility finding.

### `education_pathways`

Represents a structured transition such as `Diploma → B.Tech lateral entry`.

| Field | Notes |
|---|---|
| from_level, to_level, branch_mapping | structured pathway |
| authority, state | who governs it and where |
| requirements_json | structured, versioned requirements |
| effective_academic_year | required for cycle-specific rules |
| current_fact_id | points to the verified evidence version |

### `evidence_sources`

One record per discovered source.

| Field | Notes |
|---|---|
| url, canonical_url, publisher, domain | source identity |
| source_class | `official`, `reputable_secondary`, `community`, `platform` |
| published_at, retrieved_at | time evidence |
| authority_scope | what it may establish |
| content_fingerprint | dedup without retaining unnecessary raw content |
| terms_status | permitted storage/display/use decision |

### `verified_facts`

The fact-history table. A fact is never silently overwritten.

| Field | Notes |
|---|---|
| subject_type, subject_id, fact_key | e.g. college/123/admission.lateral_entry_exam |
| value_json | validated structured value |
| evidence_source_id | source backing the value |
| effective_from, effective_to | cycle/version window |
| verified_at, verification_status | current, superseded, disputed, rejected |
| supersedes_fact_id | preserves history |
| confidence | evidence confidence, not LLM confidence |

### `verification_runs` and `evidence_decisions`

Record why a lookup was made and whether it reused, added, superseded,
conflicted, or rejected a candidate fact. They support retrying failures and a
complete audit trail.

### `college_experience_snapshots`

Stores only permitted, aggregated, time-bounded community experience.

| Field | Notes |
|---|---|
| college_id | FK |
| label | positive / mixed / alerting / poor / insufficient recent evidence |
| dimensions_json | teaching, hostel, branch culture, administration, etc. |
| sample_count, window_start, window_end | explain representativeness |
| source_summary_json | source links/attribution, no copied raw reviews by default |
| generated_at, expires_at | decay/freshness |

Google Maps/Places ratings and review text are not copied into this table.
They are fetched/displayed live only through a compliant integration.

### `safety_notices`

| Field | Notes |
|---|---|
| college_id, severity | scoped, calibrated seriousness |
| status | reported allegation / police case / inquiry / confirmed finding / resolved |
| summary | neutral, source-backed minimum necessary description |
| source_ids | credible evidence references |
| occurred_at, resolved_at | lifecycle dates |
| public_until | calculated expiry |
| continuing_impact | prevents expiry while an official concern remains |

Public retention after resolution: critical/systemic events 10 years, serious
substantiated concerns 5 years, isolated non-violent incidents 2 years. Events
with an unresolved or continuing official impact remain public. Expired notices
are removed from student-facing output while minimal audit metadata remains.

## Data integrity rules

- Facts that drive eligibility require at least one permitted authoritative
  source and an applicable academic year where relevant.
- Official facts and community experience cannot share a field or overwrite
  one another.
- A `conflicted` fact is never used to produce an unqualified recommendation.
- Every automated mutation records source, run, decision, and timestamp.
- No raw third-party review text, handles, or unnecessary personal data is kept
  unless the source terms and privacy policy explicitly permit it.

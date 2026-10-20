# Module Index — Student AI Guidance Portal Counsellor

This is the compact map for future implementation. It names the intended
modules and their responsibilities without prescribing their internal code.

## Existing modules to evolve

- `Backend/app/services/recommendation.py` — deterministic scholarship
  eligibility; generalize into the eligibility module.
- `Backend/app/services/embeddings.py` — semantic candidate retrieval only;
  never a substitute for factual eligibility.
- `Backend/app/services/ai_guidance.py` — grounded explanation composer after
  retrieval/verification, not the source of truth.
- `Backend/app/api/routers/recommendations.py` — future counsellor endpoint.
- `Backend/app/api/routers/colleges.py` and `scholarships.py` — directory
  CRUD/search seams and factual record updates.
- `Backend/app/api/routers/external.py` — replace its mock-data premise before
  presenting it as a live source integration.

## Proposed modules

- `student_context` — validates profile and preference inputs.
- `counsellor` — accepts a question and returns one grounded response.
- `pathway_retrieval` — finds valid academic transitions and course paths.
- `eligibility` — returns a criterion-level assessment for scholarships and
  admission pathways.
- `evidence` — source metadata, freshness, authority, and citations.
- `research` — bounded live discovery adapters with a strict schema.
- `verification` — decides reuse/add/supersede/conflict/reject for a fact.
- `ingestion` — persists permitted verified evidence transactionally.
- `experience` — produces temporary/allowed community-experience aggregates.
- `safety_notices` — lifecycle and automatic presentation of verified notices.
- `answer_composer` — gives the LLM only grounded material and enforces the
  answer contract.

## Suggested implementation order

1. Define profile/preferences and the counsellor response contract.
2. Generalize existing scholarship eligibility and add admission-pathway
   eligibility tests.
3. Add evidence sources, fact versions, freshness checks, and audit records.
4. Build official-source verification/ingestion for one pilot pathway:
   Gujarat Diploma → B.Tech lateral entry.
5. Add the counsellor orchestration endpoint and source-backed answer format.
6. Add on-demand community experience using permitted source adapters.
7. Add safety notices, lifecycle rules, conflict workflows, and monitoring.

## Required acceptance scenarios

- A Gujarat diploma student receives only current, source-backed lateral-entry
  guidance for the applicable admission year.
- A General, non-PWD student is not told an SC-only or PWD-only scholarship is
  applicable.
- A missing fact triggers bounded research and either a sourced update or an
  explicit insufficient-data answer.
- A current official source that contradicts an older DB fact supersedes it
  without deleting the old evidence.
- A college recommendation automatically includes any active verified safety
  notice with neutral status and source.
- A forum-only claim remains attributed community experience and never becomes
  a hard admission or eligibility rule.

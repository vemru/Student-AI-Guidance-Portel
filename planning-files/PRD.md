# PRD — Student AI Guidance Portal Counsellor

## What we are building

An evidence-grounded counsellor for Indian students. A student can describe
their current education and goals in ordinary language, then receive a
practical path from where they are now to their next course, college admission,
and relevant scholarships.

For example, a diploma student asking about B.Tech should receive:

- eligible further-study paths and branches;
- colleges and universities whose published admission rules support those
  paths;
- the admission route, entrance/counselling requirements, documents, and next
  actions;
- scholarships they are eligible for, their criteria, deadlines, and official
  application links; and
- clearly-labelled current student experience and material safety notices.

The counsellor must say when it lacks verified data. It must never invent an
eligibility result, rule, deadline, or source.

## Users

- **Student** — maintains an optional profile and preferences, asks questions,
  and receives grounded guidance.
- **Administrator** — corrects records, reviews unresolved source conflicts,
  and monitors ingestion/audit activity.
- **Verification worker** — an automated module that researches, validates,
  compares, and updates eligible stored facts according to policy.

## Product principles

1. **Advice is evidence-backed.** Official sources establish admissions,
   eligibility, scholarships, fees, dates, and institutional status.
2. **Eligibility and preference are different.** Eligibility determines what a
   student may apply for; preferences rank the viable options.
3. **Live research is selective.** Search only when DB evidence is missing,
   stale, requested explicitly, or when a subjective/current answer is needed.
4. **Student experience is not official fact.** It is source-attributed,
   current, and presented as experience rather than policy or guarantee.
5. **A lack of evidence is an answer.** Say “no verified data found” rather
   than filling gaps with plausible text.
6. **History is preserved fairly.** Superseded official facts remain auditable;
   resolved safety events expire from student-facing recommendations on policy.

## Core v1 capabilities

- Conversational question intake with a saved, editable student profile.
- Structured profile: education/branch, marks, domicile, category, income,
  PWD status, entrance-exam status, and documents available.
- Preferences: budget, branch interests, location, hostel requirement, college
  type, career goal, and risk sensitivity.
- Pathway guidance for transitions such as Diploma → B.Tech lateral entry.
- College and scholarship retrieval from the local directory.
- Deterministic eligibility checks with a criterion-by-criterion explanation.
- Evidence-aware answer generation with source links and “last verified” dates.
- On-demand live research for stale/missing official facts and current student
  experience.
- Automated verification and ingestion of structured facts from appropriate
  official sources.
- Student-experience labels: `positive`, `mixed`, `alerting`, `poor`, or
  `insufficient_recent_evidence`.
- Automatic, carefully worded notices for serious verified safety or
  institutional events whenever a college is recommended.

## Explicit non-goals for v1

- Guaranteeing admission, scholarship award, placement, or safety.
- Treating social posts, ratings, or discussion forums as official evidence.
- Scraping or permanently storing third-party review content contrary to the
  source’s terms; Google Places/Maps content is displayed live and attributed
  only where the integration permits it.
- Automatically resolving conflicts between two current authoritative sources.
- Replacing counselling authorities, universities, or legal/medical support.

## Answer contract

Every recommendation must identify:

1. **Why it is relevant** to the question and stated preferences.
2. **Eligibility status:** `eligible`, `potentially_eligible`, `not_eligible`,
   or `insufficient_verified_data`.
3. **Evidence:** source authority, URL, applicable academic year, and verified
   date for material claims.
4. **Next action:** application, counselling, document, or verification step.
5. **Uncertainty:** missing information, conflicts, or assumptions.

## Success measures

- A test student can obtain a complete, evidence-linked Diploma → B.Tech path.
- No ineligible scholarship is phrased as one the student “can apply for.”
- Time-sensitive admissions and scholarship claims include an applicable year
  and official source.
- The system returns an explicit insufficient-data answer when research fails.
- Every automated fact update is attributable and reversible.

## Open product decisions

- Which official Indian sources are onboarded first (for example ACPC, AICTE,
  UGC, state counselling authorities, NSP, and state scholarship portals).
- Whether verification runs solely on demand or also before each admission and
  scholarship cycle.
- The initial source and retention policy for stored community-sentiment
  aggregates.

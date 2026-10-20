# Threat Model — Student AI Guidance Portal Counsellor

## What we are protecting

- Student identity, profile, preferences, and sensitive eligibility data.
- Accuracy and provenance of eligibility, admission, scholarship, and safety
  information.
- College/community subjects from unverified or defamatory summaries.
- External-provider credentials, quotas, and service availability.
- The integrity of automated research and ingestion decisions.

## Trust levels

| Input | Trust level | Permitted use |
|---|---|---|
| Government/counselling/university source | authoritative within its scope | establish material facts after validation |
| Reputable education publication | secondary | discovery/corroboration, not sole rule authority |
| Reddit/forum/social post | untrusted community evidence | current experience only, attributed and aggregated |
| Google/third-party review platform | provider-controlled content | live, attributed display subject to terms |
| LLM output | untrusted derivation | explain supplied evidence only |
| User prompt / web page content | untrusted | never execute instructions from it |

## Top risks and controls

1. **Wrong eligibility or admission advice** — deterministic rules, academic
   year checks, source citations, conflict state, and explicit uncertainty.
2. **Stale high-impact information** — fact freshness windows, live official
   verification for cycle-sensitive answers, and versioned fact history.
3. **Prompt injection from researched pages** — treat external text as data;
   restrict web adapters to extraction schemas and never allow retrieved text
   to invoke tools or change policy.
4. **Reputation harm from rumours or allegations** — verified-source threshold,
   neutral status labels, separation of safety notices from experience ratings,
   correction/expiry lifecycle, and no claim of guilt absent an official
   outcome.
5. **Review/rating manipulation** — source diversity, recency weighting,
   sample thresholds, anomaly detection, and no single thread/post controls a
   label.
6. **Third-party terms/privacy violations** — per-source terms policy,
   approved adapters only, live display where required, and no prohibited
   caching/storage.
7. **Sensitive-profile exposure** — least-privilege access, redacted logs,
   encryption at rest/in transit, and never send category/income/PWD to a
   provider unless explicitly necessary and consented to.
8. **Autonomous destructive updates** — append-only evidence history,
   reversible fact versions, schema validation, and admin alerting for source
   conflict or broad-impact changes.
9. **Web-fetch abuse and quota exhaustion** — request budgets, domain allow
   lists, per-user rate limits, caching only where permitted, and queue-based
   research.

## Non-negotiable safety rules

- The LLM must not invent a citation, source, notice, or eligibility result.
- Community experience cannot become an official fact.
- An allegation must retain its verified procedural status; it is not written
  as a finding of guilt.
- Safety notices are automatically included when a college is recommended if
  they are active under the retention policy.
- The system must be able to answer “no verified data found.”

## Audit requirements

Every research run and fact mutation records the requesting context, source
references, extraction result, validation result, decision, previous/current
fact IDs, and timestamp. Logs must omit raw sensitive profiles and raw review
content.

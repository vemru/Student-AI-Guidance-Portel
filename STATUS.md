# Status

Run `./config/start.py` in a terminal. Enter keys privately or press Enter to reuse them.
Home and health returned 200. A local provider stub answered through `/api/chat`.

## Verification

Offline pytest with index: 122 passed, 2 hosted checks skipped. Earlier run without index: 112 passed, 4 skipped.
Size: `app/` 1,335/1,500 lines, `ingest.py` 232 lines, 417 local index chunks.
See the [updated report](docs/REPORT.md) for evidence and evaluation results.

## Audit findings

- The API accepts a 5,000-character budget and passes it to the counselor despite the 200-character limit (app/models.py:63).
- Fixed saved chats carrying over unrelated profile fields.
- Preserved dotted degree names like B.Com while filtering unverified short domains.
- Ingestion skips hosts on robots.txt timeouts and server errors.
- When the planner omits breadth, the panel loses level updates and “catch up” can set a false state (app/main.py:79).
- Changing a source URL and shortening its content leaves old chunks available for citation (app/store.py:38).
- A DE destination excludes all three EU-tagged sources (app/sources.py:101).

Other gaps include thin Gujarat coverage, 65 Decider flags and two failed checks. Held-out evaluation remains pending.

## Changes for review

- Two-layer reply rules: uncited general guidance vs facts needing a region-correct `[n]` citation; missing facts stated once with the publisher to check.
- Removed post-generation rewrites from `app/main.py`; citation renumbering, unverified bare-URL cleanup, tracking-link cleanup and source selection remain.
- `OFFICIAL` now comes only from `config/official_publishers.yaml` (76 domains), never a `.gov`/`.ac` suffix.
- PDF URLs extract with `pdftotext -layout` (NIOS prospectus 15 → 76 chunks); added route × level × region coverage matrix and offline coverage checker.

## Constraints

The recorded classic judge preflight needed 512 requests with 50 left. Coverage
is 22/48 cells at target, with 26 below target. Ten proposed sources await approval.

## Before final submission

- [ ] Approve or reject sources in `docs/coverage_matrix.md`.
- [ ] Review judge flags and run held-out evaluation when authorized.
- [ ] Keep the separate Terraform project and local credentials out of the submission.

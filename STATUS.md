# Status

College capstone demo: an AI counselor for any level, field and country. Facts come from sources, not the model's memory. No accounts; chat and profile stay
in the browser.

## Run

Follow the [README](README.md) for local setup and the chat-flow diagram.
Home and health responded in the local FastAPI test client.

## Verification

Credential-free pytest with the index: 114 passed, 2 skipped. Without the index:
112 passed, 4 skipped. Recorded regression: 15 replies with 2 quality retries.
Size: `app/` 1,332/1,500 lines, `ingest.py` 230 lines, 417 local index chunks.
See the [updated report](docs/REPORT.md) for evidence and evaluation results.

## Known gaps

- Thin Gujarat coverage
- Held-out evaluation not run yet
- 65 Decider flags awaiting review and 2 failed checks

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
- [ ] Review uncommitted changes and `portal-terraform-aws/`; commit after approval.

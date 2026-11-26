# Status

College capstone demo: an AI counselor for any level, field and country. Facts
come from sources, not the model's memory. No accounts; chat and profile stay
in the browser.

## Run

`.venv/bin/uvicorn app.main:app --reload --port 8000` (or `python -m uvicorn
app.main:app --reload`). Run `.venv/bin/python ingest.py` once after `cp
.env.example .env`. Ollama handles embeddings; keys in `.env`. No commit yet.

## Verification

116 passed via `.venv/bin/pytest -q`. Regression 15/15 (`docs/regression_after.md`). Size: `app/` 1,321/1,500 lines, `ingest.py` 230, 414 chunks.

## Known gaps

- Thin Gujarat coverage
- Held-out evaluation not run yet
- 65 judge flags unreviewed

## Changes for review

- Two-layer reply rules: uncited general guidance vs facts needing a region-correct `[n]` citation; missing facts stated once with the publisher to check.
- Removed post-generation rewrites from `app/main.py`; only citation renumbering, tracking-link cleanup and source selection remain.
- `OFFICIAL` now comes only from `config/official_publishers.yaml` (75 domains), never a `.gov`/`.ac` suffix.
- PDF URLs extract with `pdftotext -layout` (NIOS prospectus 15 → 76 chunks); added route × level × region coverage matrix and offline coverage checker.

## Constraints

Judge baseline blocked by quota (512 calls needed, 50 left); coverage 22/48
cells meet target, 26 thin (20 Gujarat). Ten proposed sources await approval.

## Before final submission

- [ ] Approve or reject sources in `docs/coverage_matrix.md`.
- [ ] Review judge flags and run held-out evaluation when authorized.
- [ ] Review uncommitted changes and `portal-terraform-aws/`; commit after approval.

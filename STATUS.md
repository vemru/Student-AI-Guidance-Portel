# Status

**Current review item:** Local topic commits, eligibility/missing-fact wording, and pre-held-out checks

The approved `app/` limit is 1,500 Python lines.

## Changes for review

- Chat routes accept bounded user/assistant history, keep country vs state/region separate, route per query part, and soften eligibility claims.
- Added language detection from the latest student turn and stripped tracking parameters from inline links and cited sources.
- Fixed uncertainty prefix handling (`_UNCERTAINTY_RE`), widened future/conditional eligibility softening, and reinforced third-person authority attribution and scam `Support:` guidance.
- Indexed approved sources (DGT Craftsmen Training Scheme, Gujarat ACPDC, UPSC 2027 calendar, NIOS 2026-27 prospectus, ICMAI eligibility, NQR, SSC calendar, UGC fake-university list, I4C, PIB 1930, and `india.gov.in` service entry).
- Candidate diploma source ready for human review before adding: Tripura DEEET-2026 Prospectus (`highereducation.tripura.gov.in`, `Last-Modified` 2026-04-24). ICSI student HTML pages returned empty extracted text.

## Verification

- `125 passed` via `.venv/bin/pytest -q` across unit, retrieval, counselor, and eval runner tests.
- Serper `SEARCH_API_KEY` verified live; offline scam reply (`q09`, `--no-live`) kept all safety steps and cited I4C, PIB 1930, and `india.gov.in`.
- Four live checks (`q01` after-10th, `q02` Gujarat ACPDC, `q03` NIOS Class 10, `q04` Class 12 CMA) returned clean third-person rules and student-friendly unverified wording.
- Held-out evaluation intentionally paused awaiting human go-ahead. [Evaluation results](docs/EVAL_RESULTS.md).
- Size: 1,447 `app/` Python lines, 233 `ingest.py` lines, 353 indexed Chroma chunks.

## Before final submission

- [ ] Approve candidate student-facing diploma source if desired, then run held-out evaluation when ready.
- [ ] Grade the PRD success criteria and record the live demo.
- [ ] Review untracked/doc changes and `portal-terraform-aws/` (left uncommitted).

# Project Status

## 2026-10-26 — AGENTS.md tracked & .gitignore restored

- `AGENTS.md` committed and pushed to `origin/main` to establish teaching-and-reporting rules across all agents.
- `.gitignore` restored to its original state so that local agent instruction ignores remain intact while keeping `AGENTS.md` tracked in git.
- Net diff between commit `c8b9d44` and `92fd21a` on `main` is strictly `AGENTS.md` (+30 lines).

## 2026-10-25 / 2026-10-26 — Multi-fact pathway architecture & deterministic lateral entry live in production

- **Multi-Fact Pathway Resolution**: Redesigned education pathways to resolve multiple verified facts atomically (`admission.rules` and `admission.marks`). Exact-cycle facts take priority over `cycle_independent` ones for the same fact key. Deprecated and nulled `education_pathways.current_fact_id`, merging all active facts for a pathway into `requirements_json` and projecting `branch_mapping`.
- **Deterministic Marks & Category Logic**:
  - General / Open: requires `min_marks_percent_default` (45.0% for ACPC D2D). Below threshold without PWD fails unconditionally.
  - Reserved Categories (`SC`, `ST`, `SEBC`, `EWS`): qualifying marks (40.0%–45.0%) yield `POTENTIALLY_ELIGIBLE` with guidance advising students to confirm both the marks relaxation and their category eligibility with ACPC during application.
  - `OBC` Distinction: In-between marks with category `OBC` yield `INSUFFICIENT_VERIFIED_DATA` with `missing_inputs=["pathway.reserved_categories.obc"]`, explaining that official Gujarat rules require `SEBC` certification.
  - PWD Relaxation: Handled via dedicated `min_marks_percent_pwd`. If absent from the verified fact, yields `missing_inputs=["pathway.min_marks_percent_pwd"]` without asking the student for `is_pwd`.
  - Counsellor Gap Filter: Updated `_scholarship_actions` so pathway-side gaps (`pathway.*`) are filtered out and never generate misleading "Add your X" profile actions for students.
- **Unmodeled Conditions & Evidence Reporting**:
  - Evaluation results now report explicit `unmodeled_conditions` (AICTE Gujarat institution approval, DDCET appearance verified against `entrance_exam_status`, supporting certificates, and Gujarat-origin reservation criteria).
  - Overall pathway status is capped at `POTENTIALLY_ELIGIBLE` whenever unmodeled conditions exist (never falsely claims full eligibility).
  - Assessment carries full fact provenance: source URLs, publishers, verification timestamps, and SHA-256 fingerprint prefixes.
- **CLI Loader Enhancements (`scripts/load_verified_fact.py`)**:
  - Mutually exclusive modes: `--create`, `--add-fact`, and `--supersede`. Dry-run by default, requiring explicit `--write` to commit.
  - Validates payloads against strict allowed-key schemas for rules and marks.
- **Production Rollout & Live Data Seeding**:
  - Rehearsed clean backup/restore and loader modes on `scratch_rehearsal_db` before modifying production.
  - Verified SHA-256 hashes of raw official PDFs:
    - 2024 D2D Engineering Notification (`admission.rules`, cycle-independent): `5b7a56b51b18ead6040c56b67608f8e55822b435eb053144489f2e15e6ad9c7d`
    - 2026 D2D Cutoff Notice (`admission.marks`, 2026-2027): `d97330b23cdb00717464e20cf4b8fde45bbdc13b0bb35ab922fa713b5ede201a`
  - Successfully loaded both verified facts for ACPC Gujarat Diploma → Undergraduate lateral entry into production `scholarship_db`.
- **Test Suite**: Expanded to **215 passed, 2 skipped** (217 total). Rebuilt and verified `backend_web_1` container live.

## 2026-10-23 — Strict S3WaaS tenant allowlist & verified sources audit log

- **S3WaaS Tenant Path-Prefix Restriction**: Replaced bare hostname matching for `cdnbbsr.s3waas.gov.in` with strict path-prefix validation requiring the exact ACPC tenant prefix (`/s35938b4d054136e5d59ada6ec9c295d7a/`), path normalization, and rejection of traversal (`..`), percent-encoding (`%2e`, `%2f`), consecutive slashes, and embedded userinfo.
- **Confirmed Domain Enforcement**: Unconfirmed allowlist domains are rejected unless explicitly overridden; confirmed domains include `acpc.gujarat.gov.in`, `gujacpc.admissions.nic.in`, and the restricted S3WaaS tenant prefix.
- **Official Sources Log**: Established `planning-files/VERIFIED_SOURCES_LOG.md` detailing official domain confirmations, verification chains, and legal citations maintained manually.

## 2026-10-21 / 2026-10-22 — Evidence sources, verified facts seam, privacy-preserving guidance & fail-closed security

- **Verified Facts & Evidence Sources Architecture**:
  - Added `evidence_sources` and `verified_facts` tables via Alembic migration (`b8c4d2e1a90f`).
  - Implemented duck-typed read seam: verified facts override raw directory values for scholarship and pathway decisions.
  - Automatic SHA-256 fingerprinting of source notices; facts never overwritten in place (superseded facts retain history).
  - Explicit authority scopes (`["pathway.admission.rules"]` etc.) prevent wildcard overreach.
- **Privacy & Security Hardening**:
  - LLM guidance prompts are built strictly from eligibility results and reasons; sensitive student profile inputs (income, disability, caste) are excluded from external LLM contexts.
  - Fail-closed security: removed hardcoded config defaults, requiring explicit non-placeholder `SECRET_KEY` and `DATABASE_URL`.
  - Added optional gender eligibility check (Pragati scheme no longer defaults to eligible when gender is unstated).

## 2026-09-21 — Laptop boot fixed (emergency mode + root locked)

 From CachyOS live ISO (`/dev/nvme0n1p6` btrfs `@`, `/dev/nvme0n1p7` vfat `/boot`):
 `lsblk`, `btrfs subvolume list`, `journalctl --directory=/mnt/var/log/journal -b 0/-1`,
 `cat /boot/limine.conf`, `snapper --no-dbus list`, `pacman.log`.
 Cause: booted snapshot `216 overlay-test2` (`rootflags=subvol=/@/.snapshots/216/snapshot`
 + `overlayfs-setup` tmpfs upper) with `remember_last_entry: yes`, so reboots stuck
 on snapshot. `/boot` (vfat, not overlayed) updated to `linux-cachyos 7.2.6-1` at
 `15:17` while snapshot root stayed `7.2.4-3` -> `mount: /: fsconfig() failed:
 overlay: No changes allowed in reconfigure`, `systemd-remount-fs` exit 32,
 initrd switch-root fails -> emergency. Initrd has no root password, hence
 `Cannot open access to console, the root account is locked`.
 Fix: `snapper delete 215 216`, `limine-update` (both initramfs `~220M` rebuilt,
 BLAKE2 re-enrolled, EFI re-signed), `/boot/limine.conf`: `default_entry: 2`,
 `remember_last_entry: no`, temp root pw `TempFix123` (`chpasswd`, change after
 reboot with `sudo passwd root`). Verified `fstab` UUIDs, `btrfs filesystem df`
 (43% used), `/boot` 66%. Reboot to `linux-cachyos-lts`, then `linux-cachyos`.
 Rule: never `pacman -Syu` inside a `Snapshots` boot, only on main `subvol=/@`.

## 2026-09-19 — #15 done: route card + on-the-spot discovery (Maharashtra proven)

 Diploma→B.Tech shows the lateral-entry route deterministically (state
 counselling table); Class-12 paths marked not-applicable. Web finds become
 structured candidates: official entities auto-persisted (deduped,
 unverified) and served link-checked; listicles can never become colleges
 (caught live, junk row purged, guard test added). Backend **51 passed**,
 TUI 5 green. Nothing committed.

## 2026-09-19 — #14 done: admission-aware matching + response validation

 Diploma→B.Tech no longer recommends SVNIT blindly: colleges carry admission
 facts (migration `4b2c8d1e6f7a`, LDCE seeded live via enrichment path);
 fit split (LDCE lateral-entry vs SVNIT no-lateral 10+2+JEE) with reasons;
 validation appends missing colleges under plain headers (no exposed
 thinking, dead links unserved); anti-filler prompt rule; college-targeted
 web query when DB thin. Backend **45 passed**, TUI 5 green. Nothing committed.

## 2026-09-19 — Serper live as primary web tier (key in gitignored `.env` only)

 `fetch_serper_bundle` in `retrieval.py` (official-first, snippet context);
 `fetch_web_bundle` tries Serper when `SERPER_API_KEY` is set, DDG scraper
 otherwise/fallback. Verified live: latest-query returns 8 web sources
 (AICTE official first), AI-powered answer. Backend **38 passed**. Key never
 committed (`.env` ignored; `.env.example` holds an empty placeholder).

## 2026-09-19 — Wayfinder #4 done: intent beats profile, all 9 tickets closed

 Rebuilt the guidance pipeline (`Backend/app/services/intent.py`,
 `retrieval.py`, `verify.py`, `enrichment.py`, migration `3f1a9c2d4e5b`,
 grounded prompt + link-strip filter, TUI history + multi-intent routing).
 Same failing query now: intent UG/B.Tech, effective profile UG, SVNIT +
 UG scholarships, AI-powered, no fabricated links; reverse pivot works.
 Backend **34 passed** (incl. 17 regression/guard tests), TUI 5 checks pass.
 Map: #4 with #5–#13 all closed on GitHub.

## 2026-09-19 — OpenRouter model switched to `openrouter/free`

 Set in `.env` + compose default + code default + `.env.example`; verified live
 (`provider: openrouter/openrouter/free`, AI-powered B.Tech answer).

## 2026-09-19 — Irrelevant answers fixed (scholarship-for-BTech returned colleges + template)

 Three causes, all fixed and verified live:
 1. OpenRouter key never reached the container (`docker-compose.yml` didn't map
    it) → every answer fell back to the generic template. Mapped
    `OPENROUTER_API_KEY`/`OPENROUTER_MODEL`; guidance is now AI-powered
    (`openrouter/nvidia/nemotron-3-super-120b-a12b:free`, 2/2 live calls).
 2. TUI routed "i need scholarship for my btech in cse" to colleges ("btech"
    keyword beat the scholarship intent). Now the college branch is skipped
    when the query mentions scholarships; "recommend me some btech clg" still
    returns colleges (regression-tested both).
 3. Everything scored against the saved Diploma profile while asking about
    B.Tech. The TUI now detects the level cue (`btech`→UG, `mtech`→PG, …) and
    scores that turn with it, noting the override; saved profile untouched.
 Same query now: UG-scored matches (Central Sector for College Students 100%,
 INSPIRE 85%) + tailored 120B answer instead of colleges + template.

## 2026-09-19 — Backend boot fixed (was restart-looping)

 `docker compose up --build` crashed `web` on boot. Two causes, both fixed:
 1. `Backend/.env` was hand-rolled, missing `SECRET_KEY`/`CORS_ORIGINS` (compose
    warned `SECRET_KEY` unset; its unquoted `CORS_ORIGINS` default got mangled
    → pydantic `SettingsError: error parsing value for field "cors_origins"`).
    Added generated `SECRET_KEY`, `CORS_ORIGINS`, `ENVIRONMENT` to `.env` and
    single-quoted the compose default so it survives without the var.
 2. Uncommitted `commit_or_raise` in `app/db/database.py` used a `Session`
    annotation without importing it → `NameError` at import. Added `Session`
    to the `sqlalchemy.orm` import (one line).
 Verified live: `/health` ok, `/health/database` connected, register → login →
 `/auth/me` → recommendations (15 scanned, real summary + amounts), colleges
 endpoint returns 25 rows, suite **17 passed**, no warnings/errors in logs.
 Lesson: the suite (sqlite/TestClient) doesn't cover the container boot path
 (alembic import chain + compose env interpolation) — boot the stack to be sure.

## 2026-09-19 — Terminal-native rewrite verified (WAYFINDER.md 14 decisions)

 Single chat pane + Login / Settings / Help overlays, earth-tone TCSS
 (`#1c1917` / `#e7e0d8` / `#a3866a`), no web dependencies. Key behaviors:
 college intent checked before recommend (no scholarship hijack), one-shot
 profile (`Set my profile to Gujarat, General, Diploma, 78%, 4 lakh`),
 `F1` help, `Ctrl+S` settings with runtime API URL rebuild, `~/.sagp/config.json`.
 Verified: 10 files AST-clean, imports clean, formatter (incl. `₹4,50,000`,
 no `6000%` regression) + settings persistence + parser variations pass;
 headless pilot green (mount → login push/dismiss, register toggle,
 validation, F1, Ctrl+S, chat echo + guidance, college-first routing);
 backend pytest **17 passed**. Live smoke deferred — no docker/postgres in
 this env; TUI degrades to friendly "couldn't reach the server" message.

## 2026-09-18 — Smarter model (120B cloud) + web grounding + place fix

1. **Smarter model, no new hardware**: the box (7GB RAM / 4GB VRAM) can't run
   anything bigger than gemma3:4b, so the backend gained an **OpenRouter tier
   first** (`nvidia/nemotron-3-super-120b-a12b:free` — free, no spend, key
   already in `.env`): OpenRouter → Ollama → Gemini → template. The screenshot
   question now gets ACPC lateral-entry guidance from a 120B model instead of
   4B hallucinations ("BPUT exam", "10 years experience").
2. **Web-search grounding**: guidance fetches live DuckDuckGo results (fail-soft,
   10s cap) for college questions or thin DB matches and feeds them to the LLM.
   No new dependencies.
3. **Prompt hardened** with domain facts (10+diploma = Class 10 + diploma,
   ACPC lateral entry) + "never invent exam names".
4. **Place parser fixed**: `cse after diploma with` is no longer treated as a
   location — known states match first, city candidates are stopword-guarded,
   otherwise falls back to your profile state silently.
5. Verified: backend **17 passed**; screenshot pilot + full regression pilot green.

## 2026-09-18 — College questions actually answer (screenshot fix)

`recommend me some btech clg…` was hijacked by the scholarship-`recommend`
keyword and dumped an irrelevant table. Now college intent is checked first:
any mention of college/clg/BTech/university/admission/engineering returns
**matching directory colleges (engineering-first ranking) + tailored LLM
advice** in one reply. Also stripped `<unused*>` tokenizer junk the model
sometimes emits, and removed the last `/recommend` nudge from the greeting.
Seeded 3 Gujarat engineering colleges; screenshot scenario verified live.

## 2026-09-18 — LLM wired up + chat got common sense (no more slashes)

1. **LLM works via API now** (`provider: ollama/gemma3:4b`, `ai_powered: true`).
   Root causes, all environmental: the server pointed at Docker's
   `host.docker.internal` (unreachable locally), the 30s timeout was shorter
   than CPU inference, and cold model loads race the GPU runner (CUDA
   `illegal instruction` crashes in ollama's log). Fixed with env
   (`OLLAMA_BASE_URL=http://localhost:11434`, timeout 120s) plus one backend
   line: `keep_alive: 30m` on the Ollama payload so the model stays loaded.
   Caveat: this box's GPU runner is flaky — if answers fall back to
   `template`, Ollama's GPU crashed again; CPU-only hosting would end it.
2. **Match % fixed** — backend scores are already 0–100; the TUI multiplied by
   100 again (`6000%` in the screenshot). Now renders `60%`.
3. **Smart setup** — typos get `Did you mean **Gujarat**?`; `8.5 cgpa`
   triggers a 10/4-point scale question and converts (×9.5); a bare `8.5`
   asks `% or CGPA?` instead of rejecting.
4. **Conversational, no slashes** — `recommend scholarships for me`,
   `save the first one`, `show my bookmarks`, `remove 12`,
   `colleges in Gujarat`, `update my profile`, plus hi/thanks small talk.
   Old `/commands` still work silently as aliases.
5. Verified: backend **17 passed**; full pilot (typo → CGPA → recommend →
   save → bookmarks → live LLM answer) passes.

## 2026-09-18 — TUI redesigned: single chat tab (replaces all 5 tabs)

Per request, the tabbed UI (Scholarships / Colleges / Recommend / AI Guidance / Bookmarks)
was replaced with one ChatGPT-style chat (`tui/sagp/screens/chat.py`):

- **Conversational profile setup** — the assistant asks state → category → level →
  marks → income → disability, parses free-text answers (aliases, `4.5 lakh`,
  `12th`, yes/no…), shows a summary to confirm, and saves it itself.
- **Everything through chat** — free questions go to AI guidance;
  `/recommend`, `/save N`, `/saved`, `/unsave`, `/colleges <place>`,
  `/profile`, `/clear`, `/help` cover the old tabs.
- **Scrolling fixed** — history is one `ScrollableContainer` that auto-scrolls;
  `PageUp`/`PageDown` scroll manually (verified: overflow + auto-scroll + pageup).
- Deleted: `dashboard.py`, all 5 tab screens, `widgets/` (7 files gone).
- Verified live: full pilot journey login → setup → recommend → save → saved →
  guidance → help passes against real data (seeded 1 scholarship via temp admin).

## What we've done so far (earlier):

1. **Fixed Dashboard UI Bug**: The TUI application was crashing because the `Dashboard` class (in `tui/sagp/screens/dashboard.py`) was improperly overriding `compose()`. It has been fixed to use `compose_add_child()` and `on_mount()` to add tabs without breaking Textual's internal widgets (`ContentTabs` and `ContentSwitcher`).
2. **Fixed Premature API Loading**: The tab panes (`ScholarshipsPane`, `CollegesPane`, `BookmarksPane`) were trying to load data (making API requests) instantly on mount, before the user even logged in. This resulted in "All connection attempts failed" popups stacking up. We removed `_load()` from their `on_mount()` events.
3. **Trigger Data Load After Login**: Added a `load_data()` method to the `Dashboard` and updated `tui/sagp/app.py` so that data is correctly fetched only *after* a successful login.

## What is left to do:

1. ~~**Start the Backend**~~ — **Done (smoke environment).**started for testing.
2. ~~**Test Authentication Flow**~~ — **Done and passing.** Verified live `register → login → /auth/me`, plus `401` on bookmarks without a token and `403` on scholarship `PATCH` as a non-admin. A Textual pilot test also proved the full TUI path: filling the login form dismisses `LoginScreen` and the dashboard panes fetch data (`Page 1/1 (0 results)` on the empty catalog).

   **Correction to step 3 above:** the `load_data()` wiring was *not* actually in place — `app.py`'s login callback only handled the failure case. Fixed by making `on_login_result` async and awaiting `Dashboard.load_data()` on success (`tui/sagp/app.py`). A second gap found while testing: returning users with a valid saved session skipped login *and* never loaded data. Fixed by calling `load_data()` in `on_mount` when the session validates. Also removed a stray `else: run_worker(load_data())` that fired a duplicate second load on every login — verified exactly 1 request per endpoint in the server log.

## Test results (all passing)

- Backend pytest: **17 passed**.
- Live API: login → `/auth/me` 200, `/external/sync` without token 401, OpenAPI schema 200.
- TUI pilot (fresh login): login dismisses, panes fetch data — **pass**.
- TUI pilot (saved session): no login screen, panes still fetch data — **pass**.

## Current Test Suite & Production Stack (Verified 2026-10-26)

- **Test Suite**: **215 passed, 2 skipped** (hermetic pytest in container).
- **Alembic Head**: `b8c4d2e1a90f` (10 tables: `alembic_version`, `colleges`, `education_pathways`, `evidence_sources`, `scholarships`, `student_preferences`, `student_profiles`, `user_scholarships`, `users`, `verified_facts`).
- **Live Containers**:
  - `backend_web_1` (`localhost/backend_web:latest`): FastAPI/Uvicorn on port 8000 (`/health`: ok, `/health/database`: connected, restart count: 0).
  - `backend_db_1` (`postgres:15`): PostgreSQL 15 on port 5432 (`scholarship_db`).
- **Backup Standard**: Full binary dumps (`pg_dump -Fc`) saved to `/home/vamshi/backups/student-ai-guidance-portal/<timestamp>` with `0700`/`0600` permissions, `SHA256SUMS`, `latest` symlink, and verified via `pg_restore -l`.
- **Live Pathway Data**: ACPC Gujarat Diploma → Undergraduate (ID 1) active with verified multi-fact evidence (`admission.rules` + `admission.marks`).

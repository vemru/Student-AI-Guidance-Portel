# CODE_STYLE.md — How the code and repo should read

Goal: a small, plain project that one student could have written and can explain
line by line. Read this together with `AGENTS.md`. When unsure, choose the
simpler, shorter, more boring option.

## 1. Size

- `app/` about 700 lines in total, `ingest.py` about 250. Fewer is better.
- A file stays under ~200 lines, a function under ~30. If it's longer, the design is probably too clever.
- Do not add a file or folder unless the current task needs it.

## 2. Keep it simple (no over-engineering)

Do not add any of these:
- classes where a function does the job; base classes, interfaces, factories, builders, registries, plugins, dependency injection
- custom exception hierarchies, retry/backoff libraries, caching layers, event systems, middleware stacks
- a logging framework (use `print` or the standard `logging.basicConfig` once)
- settings classes (read `os.environ` in one place)
- async code unless something truly needs it (plain `def` endpoints are fine)
- name suffixes like `Manager`, `Handler`, `Service`, `Provider`, `Orchestrator`, `Helper`
- `utils/`, `core/`, `common/`, `helpers/` folders
- Makefile, Dockerfile, pre-commit, CI files, `pyproject.toml`/`setup.py` (just `requirements.txt`)
- try/except around everything. Catch errors only at real failure points (network calls, file reads, JSON parsing) and say plainly what went wrong.
- clever Python (nested comprehensions, decorators for show, metaclasses, walrus tricks, `functools` gymnastics). Prefer a plain loop.
- type annotations everywhere. Simple annotations on function signatures are fine; no generics or `TypedDict` pyramids. Use pydantic only for the API request/response.

Prefer: a few small functions, clear names, straightforward flow, standard library first.

## 3. Comments and docs in code

- Few comments. Explain *why*, never restate *what* the line does.
- No docstring on every function. One short line is enough where the name isn't obvious.
- No banner comments, no "Step 1 / Step 2" comments, no section dividers, no emoji, no long TODO essays.
- No module-level essays. No explanation of obvious things.
- Remove dead code, unused imports and commented-out code before finishing.
- Error messages: short and plain ("search failed, try again").

## 4. Words to avoid (code, comments, README, docs, commits)

Marketing and filler language: leverage, seamless, robust, comprehensive, cutting-edge,
state-of-the-art, powerful, empower, delve, holistic, streamline, "AI-powered",
"agentic", "production-ready", "enterprise-grade", "best practices", "ensures that".
Technical words the project really uses (embedding, vector, retrieval, index, chunk,
prompt) are fine, and the README explains them in plain words.

Write sentences the way you would explain it to a classmate: short, direct, no hype.
Avoid stacks of bold text, emoji, long dashes and bullet-point walls in the README.

## 5. README

- Plain English, first person is fine ("this project helps students...").
- Sections: what it does, how to run it, how it works (one short paragraph + the flow), folder overview, limits.
- No badges, no emoji, no feature-list marketing, no "Table of Contents" for a short file.
- Setup commands must actually work on a fresh clone. Run them.

## 6. Git

- The agent does not commit. It leaves changes in the working tree; the human reviews `git diff` and commits as themselves.
- In its report the agent suggests commit messages: short, lowercase, present tense, one line: `add live search`, `fix chunk overlap`, `show sources in chat`. No phase numbers, no prefixes, no emoji.
- If the human asks the agent to commit: use the git identity already configured, never change git config, never add `Co-authored-by`, "Generated with ...", tool names, robot emoji or any trailer/footer, and one change per commit.
- Never mention the coding tool, agent or assistant in code, comments, docs, commit messages or branch names.
- Don't rewrite history. Don't push unless the human asks.

## 7. Repo hygiene

`.gitignore` covers: `.env`, `index/`, `__pycache__/`, `.venv/`, logs.
Everything else is tracked while the team is working, including `tests/` and the working notes
(`AGENTS.md`, `CODE_STYLE.md`, `TASKS.md`, `STATUS.md`), so a teammate gets the same checks and rules.
Before final submission the human decides what stays in the submitted repo (see the checklist in `STATUS.md`).
`PRD.md`, `ARCHITECTURE.md`, `DATA_PLAN.md` are the human's design notes; the human decides whether to move them into `docs/`.

## 8. UI

Plain HTML/CSS/JS. Self-hosted open-licence fonts in static/fonts/ (WOFF2 only, no CDN, no external requests at runtime). Keep a system fallback stack on every font-family.
No gradients-and-glass effects, no animation libraries, no component frameworks, no icon packs.

## 9. Tests and dev tools

- Tests are the agent's private checking tool, not part of the app. They live in `tests/` (outside `app/`), and nothing in `app/` or `ingest.py` imports from them. They are tracked during development so a teammate can run them.
- No test-only code inside the app: no `if TESTING`, no fake modes, no mock classes, no hooks added "for testability". Tests patch things from the outside.
- Keep tests few and quick: enough to confirm the current task works. They are not graded work.
- The question sets in `eval/` are different: they are the human's evidence for the report and are committed.

## 10. Understand-it rule

Every piece of code must be something the student can explain in a viva. If the
agent writes anything non-obvious, it adds three short lines in its end-of-phase
report: what it does, why this way, what would break if removed.

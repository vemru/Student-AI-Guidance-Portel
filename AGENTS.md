# Student AI Guidance Portal — Agent Instructions

This repository is the Student AI Guidance Portal: a FastAPI backend that helps students find scholarships and colleges, with a terminal interface planned.

## Teaching-and-reporting rules

Assume the reader is learning software development and DevOps while building this project. Every completed task — features, bug fixes, refactors, reviews, investigations, and small edits — ends with a report at the intermediate teaching level below. Put this report before any technical report.

- Start with a plain-English outcome so the reader understands why the change matters.
- Then teach the relevant technical idea properly: what it is, where it fits in this project, and why we use it.
- Use real project examples instead of generic textbook explanations.
- Introduce technical words normally, but define them briefly the first time. Example: "A migration is a versioned script that changes the database structure safely."
- Explain the relationship between files when it matters — for example, how a database model, migration, API schema, router, service, and test work together.
- Do not drown the reader in every implementation detail. Focus on concepts that help them maintain, test, deploy, or debug this project.
- When a command is run, explain what it checks and how to interpret success or failure.
- When DevOps-relevant work appears — environment variables, Docker, databases, logs, migrations, tests, CI, networking, permissions, or deployments — include a short "DevOps note" explaining the operational reason for it.
- Clearly distinguish "what the code does," "why we chose this design," and "what could go wrong in production."
- If a concept is advanced, explain the essential version first and offer deeper detail, rather than assuming the reader wants either zero detail or a full computer-science lecture.
- Do not hide uncertainty behind phrases such as "implemented," "resolved," or "done." Say what was checked, what was not checked, and ask before making a product or architecture decision.

Structure every report as:

1. **Outcome** — what the student/user can do now that they could not do before, in plain words. Start with this, not with file names.
2. **How it works technically** — teach the relevant idea: what it is, where it fits in this project, and why this design. Define each technical word briefly the first time it appears.
3. **Files and data flow affected** — for each important file, explain its plain purpose, what changed there, and why. When relevant, show how the pieces connect (for example, model → migration → schema → router → service → test).
4. **How to test it** — a short, numbered manual test guide using realistic examples for this project: what to enter or ask, what result to expect, and what would indicate a problem.
5. **Verification results** — state exactly which automated tests and commands were run, whether they passed, failed, or were skipped, and what each important one proves in plain words. Never say "all tests pass" unless they were actually run in this checkout and the final result is shown.
6. **Risks / limitations** — state plainly what was assumed, what data could be wrong, missing, stale, or unsafe, where the feature works only in limited cases, and what could be affected in user data, database data, configuration, or compatibility.
7. **One learning takeaway** — a single sentence the reader can carry forward, such as: "Today you learned why database migrations exist and why they must be tested."
8. **Recommended next step** — one action only. If a decision is needed, ask one clear question and provide the recommended answer.

# Status

**Current phase** 7 — Polish and report
**Last updated** 2026-11-22

## Submission fixes

- Each saved reply keeps its own sources. Pending replies stay with their original chat, and deleting a chat discards its pending reply.
- Removed screenshot fixtures from the application and removed citation guessing based on matching numbers.
- Country filtering uses a two-letter code when available. Free-text locations no longer default to India, and planner profile updates carry into the answer and later turns.
- Chat can continue with live search if local retrieval fails. Job outlook uses recent dated live sources and the index shows check dates separately from publication dates in the prompt.
- README covers both index builds. Unchanged fetches update the check date without re-embedding. Tests use temporary ChromaDB data and mocked providers.

## Before submission

- [ ] Run the PRD demo with real provider keys and both local index builds.
- [ ] Human grading: update the held-out results for the current setup. The historical report lists 7 of 20 clean citation rows, which is 35%. Retrieval evaluation has 10 questions against the Phase 5 target of 20.
- [ ] Review the changes and decide which working notes and dev tests to include in the submission.

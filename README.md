# Student AI Guidance Portal

A college project that helps students compare study and career options. Students can add an optional profile, ask follow-up questions, and open the sources attached to a reply.

## Run locally

**Windows** — Install 64-bit Python 3.12 with the Python launcher or add Python to PATH. Extract the project and double-click `config\start.cmd`. Use a fresh copy without another laptop's `.venv`. For the commands below, replace `.venv/bin/python` with `.venv\Scripts\python.exe`.

**Linux** — From the project root, run this in a terminal with Python 3.11+ (3.12 recommended).

```bash
./config/start.py
```

On both systems, the first run creates `.venv` and downloads the project requirements over the internet. Enter your Gemini chat key and optionally your Serper search key at the hidden prompts. Press Enter to reuse a configured key. New keys last only for this run. The script leaves `.env` untouched.

Open the URL printed in the terminal. It starts at http://127.0.0.1:8000 and tries the next port if busy. Each port has separate browser history. Press Ctrl+C to stop.

For a different OpenAI-compatible provider, set `LLM_BASE_URL`, `LLM_MODEL` and optionally `PLANNER_MODEL` in `.env` before running. Check the displayed provider before entering its key.

A remote embedding provider prompts for its own key. Fallback chat is optional and requires all three `LLM_FALLBACK_*` settings in `.env`. A blank shell variable overrides the matching saved setting.

### Optional local sources

Chat can start without a local index. For local retrieval, run Ollama with the matching embedding model. Start it with `ollama serve` if needed. Install Poppler's `pdftotext` for PDFs. To build the index after initial setup, run these commands in another terminal.

```bash
ollama pull embeddinggemma:300m
.venv/bin/python ingest.py
.venv/bin/python ingest.py --library
```

## How a question becomes an answer

![The browser sends a question and profile to FastAPI. A planner guides local retrieval and optional web search. The counselor writes the reply, and FastAPI aligns citations before returning it.](docs/chat-flow.svg)

The planner decides whether to retrieve evidence. The server can search the web when fresh or stronger evidence is needed. The reply links to selected sources. A matching citation number helps you find a source, but the passage still needs to support the claim.

The browser stores chat history and profile locally. The server sends conversation context to the configured chat provider and can send queries to the embedding and search services.

## Checks and results

```bash
# Install the test runner once after initial setup.
.venv/bin/python -m pip install pytest

# Run the suite without hosted chat or search credentials.
LLM_API_KEY= LLM_FALLBACK_API_KEY= SEARCH_API_KEY= .venv/bin/python -m pytest -q

# Evaluate local retrieval with Ollama and the index ready.
.venv/bin/python eval/run_eval.py retrieval --no-live
```

For the offline test in PowerShell, run this command to clear credentials for the test process only.

```powershell
.venv\Scripts\python.exe -c "import os, pytest; os.environ.update(LLM_API_KEY='', LLM_FALLBACK_API_KEY='', SEARCH_API_KEY=''); raise SystemExit(pytest.main(['-q']))"
```

Hosted safety tests skip without chat credentials. Some checks need the populated index. See [evaluation results](docs/EVAL_RESULTS.md) for measured outcomes and [coverage gaps](docs/coverage_matrix.md) for limits.

[Source-card screenshot](docs/screenshots/ui-chat-sources.png) · [Project report outline](docs/REPORT_OUTLINE.md)

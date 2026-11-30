# Student AI Guidance Portal

A college project that helps students compare study and career options. Students can add an optional profile, ask follow-up questions, and open the sources attached to a reply.

## Run locally

You need Python 3.11 or later, Ollama for the default local embeddings, and an OpenAI-compatible chat provider. Install Poppler's `pdftotext` for PDF ingestion.

1. From the repository root, set up Python and create your local configuration:

   ```bash
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   cp -n .env.example .env
   ```

2. In `.env`, set `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL`. Use the same model for `PLANNER_MODEL` or set it to a supported planner model. Set `SEARCH_API_KEY` to enable Serper web search. Clear the three `LLM_FALLBACK_*` settings if you are using one provider.

3. Start Ollama in a separate terminal with `ollama serve` if it is not already running. Set up the local index and start the portal:

   ```bash
   ollama pull embeddinggemma:300m
   .venv/bin/python ingest.py
   .venv/bin/python ingest.py --library
   .venv/bin/uvicorn app.main:app --port 8000
   ```

4. Open [localhost:8000](http://localhost:8000). Ask a question such as “What should I compare when choosing between a diploma and Class 11 science?”

The two ingestion commands add listed documents and reviewed facts to `index/`. The app can start before indexing, but local evidence requires a populated index and a matching embedding model.

## How a question becomes an answer

![The browser sends a question and profile to FastAPI. A planner guides local retrieval and optional web search. The counselor writes the reply, and FastAPI aligns citations before returning it.](docs/chat-flow.svg)

The planner decides whether to retrieve evidence. The server can search the web when fresh or stronger evidence is needed. The reply links to selected sources. A matching citation number helps you find a source, but the passage still needs to support the claim.

The browser stores chat history and profile locally. The server sends conversation context to the configured chat provider and can send queries to the embedding and search services.

## Checks and results

```bash
# Run the suite without hosted chat or search credentials.
LLM_API_KEY= LLM_FALLBACK_API_KEY= SEARCH_API_KEY= .venv/bin/python -m pytest -q

# Evaluate local retrieval with Ollama and the index ready.
.venv/bin/python eval/run_eval.py retrieval --no-live
```

Hosted safety tests skip without chat credentials. Some checks need the populated index. See [evaluation results](docs/EVAL_RESULTS.md) for measured outcomes and [coverage gaps](docs/coverage_matrix.md) for limits.

[Source-card screenshot](docs/screenshots/ui-chat-sources.png) · [Project report outline](docs/REPORT_OUTLINE.md)

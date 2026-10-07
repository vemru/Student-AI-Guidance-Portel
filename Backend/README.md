# Scholarship & College Directory API

The backend exposes a versioned FastAPI contract for the frontend. Start all application requests with `/api/v1`; the interactive schema is available at `/docs` and the machine-readable schema at `/openapi.json`.

## Run locally

1. Copy `.env.example` to `.env` and replace the placeholder `SECRET_KEY` and database password.
2. From `Backend`, run `docker compose up --build`.
3. The API is available at `http://localhost:8000`; run `docker compose exec web python seed.py` only when sample catalog data is wanted.

For a production deployment, set `ENVIRONMENT=production`, a long random `SECRET_KEY`, a PostgreSQL `DATABASE_URL`, and the exact `CORS_ORIGINS` JSON array for the deployed frontend. The app refuses to start in production with an unsafe secret, SQLite, or no allowed origin.

## Frontend contract

| Area | Endpoint | Notes |
| --- | --- | --- |
| Health | `GET /health`, `GET /health/database` | Deployment probes; not prefixed. |
| Auth | `POST /api/v1/auth/register` | JSON body: `email`, `password` (8–72 bytes), optional `full_name`. |
| Auth | `POST /api/v1/auth/login` | Submit `application/x-www-form-urlencoded` fields `username` (email) and `password`; returns a bearer token. |
| Auth | `GET /api/v1/auth/me` | Requires `Authorization: Bearer <token>`. |
| Scholarships | `GET /api/v1/scholarships` | Supports `search_query`, `state`, `category`, `education_level`, `max_income`, `min_marks`, `pwd_only`, `active_only`, `skip`, and `limit`. |
| Colleges | `GET /api/v1/colleges` | Supports `state`, `city`, `recognized_only`, `skip`, and `limit`. |
| Recommendations | `POST /api/v1/recommendations` | JSON student profile; optional `eligible_only` and `top_n` query parameters. |
| Guidance | `POST /api/v1/recommendations/guidance` | JSON `{ "profile": ..., "question": "..." }`; always returns a fallback if no AI provider is configured. |
| Bookmarks | `GET/POST /api/v1/users/me/bookmarks` | Requires bearer token; list supports `skip` and `limit`. |
| Admin writes | `POST` and `PATCH` under `/api/v1/colleges` and `/api/v1/scholarships` | Require an administrator bearer token. |
| Admin sync | `POST /api/v1/external/sync` | Imports the bundled development fixture only; requires an administrator token. |

Collection endpoints return `{ "count": number, "data": [...] }`. Lists are ordered by `id` for stable pagination. `PATCH` updates only supplied fields.

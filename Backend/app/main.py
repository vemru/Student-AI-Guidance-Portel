import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware

from app.api.routers import (
    auth,
    users,
    scholarships,
    colleges,
    recommendations,
    external,
    student_context,
    counsellor,
)
from app.core.config import settings
from app.core.middleware import RequestLoggingMiddleware, SecurityHeadersMiddleware
from app.db.database import engine
from app.services.embeddings import embed_texts

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Schema is managed by Alembic (see docker-compose command and alembic/).
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)

# Middleware order: the last one added is the outermost.
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(scholarships.router, prefix=settings.api_v1_prefix)
app.include_router(colleges.router, prefix=settings.api_v1_prefix)
app.include_router(recommendations.router, prefix=settings.api_v1_prefix)
app.include_router(student_context.router, prefix=settings.api_v1_prefix)
app.include_router(counsellor.router, prefix=settings.api_v1_prefix)
app.include_router(external.router, prefix=settings.api_v1_prefix)
app.include_router(auth.router, prefix=settings.api_v1_prefix)
app.include_router(users.router, prefix=settings.api_v1_prefix)


@app.get("/health")
def health():
    return {"status": "ok"}


def _check_db() -> None:
    try:
        with engine.connect():
            pass
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("Database connection check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection unavailable",
        ) from None


@app.get("/health/database")
def health_database():
    _check_db()
    return {"status": "connected"}


@app.get("/health/embeddings")
def health_embeddings(live: bool = False):
    """Config check by default; pass ?live=true to burn 1 API call.

    Live mode bypasses the query cache on purpose — health must reflect
    the API's current state, not a cached "ping" vector.
    """
    if not settings.embed_enabled:
        return {"status": "disabled"}
    if not settings.openrouter_api_key:
        return {"status": "unconfigured", "reason": "OPENROUTER_API_KEY missing"}
    if not live:
        return {
            "status": "configured",
            "model": settings.embed_model,
            "expected_dim": settings.embed_dim,
            "hint": "pass ?live=true for a live ping (uses quota)",
        }

    res = embed_texts(["ping"], prefix="query: ")
    if not res:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Embedding API unreachable or returned None",
        )
    dim = len(res[0])
    if dim != settings.embed_dim:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Dimension mismatch: got {dim}, expected {settings.embed_dim}",
        )
    return {
        "status": "ok",
        "model": settings.embed_model,
        "dim": dim,
        "expected_dim": settings.embed_dim,
    }


@app.get("/")
def read_root():
    return {"message": "Directory API is online"}


@app.get("/db-check")
def test_db_connection():
    _check_db()
    return {"status": "db connection successful"}

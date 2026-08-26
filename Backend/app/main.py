import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware

from app.api.routers import auth, users, scholarships, colleges, recommendations, external
from app.core.config import settings
from app.core.middleware import RequestLoggingMiddleware, SecurityHeadersMiddleware
from app.db.database import engine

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

app.include_router(scholarships.router)
app.include_router(colleges.router)
app.include_router(recommendations.router)
app.include_router(external.router)
app.include_router(auth.router)
app.include_router(users.router)


@app.get("/")
def read_root():
    return {"message": "Directory API is online"}


@app.get("/db-check")
def test_db_connection():
    try:
        with engine.connect():
            pass
        return {"status": "db connection successful"}
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("Database connection check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection unavailable",
        ) from None

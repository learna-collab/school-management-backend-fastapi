from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
import logging
from time import perf_counter

import cloudinary
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.router import api_router
from app.core.config import settings
from app.db.database import engine, get_db

logger = logging.getLogger(__name__)


cloudinary.config(
    cloud_name=settings.cloudinary_cloud_name,
    api_key=settings.cloudinary_api_key,
    api_secret=settings.cloudinary_api_secret,
    secure=True,
)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Release the process-wide database pool cleanly during shutdown."""
    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(title="LERNA API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        settings.frontend_url,
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(
    GZipMiddleware,
    minimum_size=settings.api_gzip_minimum_size,
    compresslevel=5,
)

app.include_router(api_router, prefix="/api/v1")


@app.get("/")
def root():
    return {"message": "LERNA backend running 🚀"}


@app.get("/health/live", tags=["Health"])
async def health_live():
    """Confirm that the deployed application process can answer HTTP requests."""
    return {"status": "ok"}


@app.get("/health/ready", tags=["Health"])
async def health_ready(db: AsyncSession = Depends(get_db)):
    """Check database reachability without exposing connection details."""
    started_at = perf_counter()
    try:
        await db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("health.ready.database_check_failed")
        raise HTTPException(
            status_code=503,
            detail="Database is temporarily unavailable",
        )

    elapsed_ms = (perf_counter() - started_at) * 1000
    logger.info("health.ready.database_check_finished duration_ms=%.2f", elapsed_ms)
    return {"status": "ready", "database": "connected", "database_latency_ms": round(elapsed_ms, 2)}

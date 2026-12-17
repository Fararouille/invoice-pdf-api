"""
Main FastAPI application
Invoice PDF API
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
import sys
from pathlib import Path

API_DIR = Path(__file__).resolve().parent
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.config import settings
from app.database import db
from app.models import HealthCheck
from app.routes import invoices

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Create the database schema on boot, close connections on shutdown."""
    logger.info("Starting %s v%s...", settings.api_title, settings.api_version)
    db.init_db()
    logger.info("API Docs:  http://localhost:%s/docs", settings.port)
    logger.info("Auth:      %s", "API key required" if settings.api_key else "OPEN (no API_KEY set)")
    yield
    db.close()


# Create FastAPI application
app = FastAPI(
    title=settings.api_title,
    version=settings.api_version,
    description=settings.api_description,
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=settings.cors_allow_origin_regex,
    allow_credentials=settings.cors_allow_credentials,
    allow_methods=settings.cors_allow_methods,
    allow_headers=settings.cors_allow_headers,
)

# Routes
app.include_router(invoices.router)


@app.get("/health", response_model=HealthCheck, tags=["System"])
def health() -> HealthCheck:
    """Liveness probe used by the CI workflow and uptime monitors."""
    return HealthCheck(
        status="ok",
        service=settings.api_title,
        version=settings.api_version,
        invoices=db.count(),
        database=settings.sqlite_path,
    )


@app.get("/", tags=["System"])
def root() -> dict:
    return {
        "service": settings.api_title,
        "version": settings.api_version,
        "docs": "/docs",
        "health": "/health",
        "invoices": "/invoices",
        "pdf_example": "/invoices/1/pdf",
        "time": datetime.now(timezone.utc).isoformat(),
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.reload,
    )

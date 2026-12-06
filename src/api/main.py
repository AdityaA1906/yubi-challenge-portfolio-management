"""FastAPI application entrypoint with lifespan seeding, cold-start guard, and static UI support."""

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from src.api.routes import router
from src.core.config import settings
from src.core.exceptions import PortfolioSystemError
from src.core.logging import get_logger, setup_logging
from src.database.models import SimulationRun
from src.database.session import SessionLocal, get_db, init_db
from src.simulation.engine import SimulationEngine

setup_logging(settings.LOG_LEVEL)
logger = get_logger(__name__)

_INITIALIZED = False


def ensure_initialized() -> None:
    """Idempotently initialize DB and run initial simulation if empty (supports Vercel cold starts)."""
    global _INITIALIZED
    if _INITIALIZED:
        return
    init_db()
    db = SessionLocal()
    try:
        has_sim = db.query(SimulationRun).first() is not None
        if not has_sim:
            days = 252 if os.environ.get("VERCEL") else settings.SIMULATION_DAYS
            logger.info(f"Seeding 50 clients and running initial {days}-day simulation...")
            SimulationEngine(db).run_simulation(
                seed=settings.SIMULATION_SEED,
                total_days=days,
                rebalance_threshold=settings.DEFAULT_REBALANCE_THRESHOLD,
                include_stress_scenarios=True,
            )
        _INITIALIZED = True
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_initialized()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Autonomous Multi-Agent Portfolio Management System with Deterministic Compliance & Risk Gates",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def cold_start_seed_middleware(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.url.path != "/api/v1/health":
        if get_db not in app.dependency_overrides:
            ensure_initialized()
    return await call_next(request)


@app.exception_handler(PortfolioSystemError)
async def domain_exception_handler(request: Request, exc: PortfolioSystemError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


app.include_router(router)

# Serve built frontend locally / in Docker if present
frontend_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if frontend_dist.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")

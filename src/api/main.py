"""FastAPI application entrypoint with lifespan seeding, exception handling, and static UI support."""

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
from src.database.session import SessionLocal, init_db
from src.simulation.engine import SimulationEngine

setup_logging(settings.LOG_LEVEL)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize DB and run initial 2-year simulation if empty so dashboard has live data."""
    init_db()
    db = SessionLocal()
    try:
        has_sim = db.query(SimulationRun).first() is not None
        if not has_sim:
            logger.info("No simulation run found; seeding 50 clients and running initial 2-year simulation...")
            engine = SimulationEngine(db)
            engine.run_simulation(
                seed=settings.SIMULATION_SEED,
                total_days=settings.SIMULATION_DAYS,
                rebalance_threshold=settings.DEFAULT_REBALANCE_THRESHOLD,
                include_stress_scenarios=True,
            )
    finally:
        db.close()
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


@app.exception_handler(PortfolioSystemError)
async def domain_exception_handler(request: Request, exc: PortfolioSystemError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


app.include_router(router)

# Serve built frontend in production Docker image if present
frontend_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if frontend_dist.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")

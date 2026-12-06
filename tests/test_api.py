"""API endpoint integration tests using httpx.AsyncClient + ASGITransport."""

import asyncio

import httpx
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.api.main import app
from src.database import models  # noqa: F401
from src.database.session import Base, get_db
from src.simulation.engine import SimulationEngine


async def _run_api_checks():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r_health = await client.get("/api/v1/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "healthy"

        r_sum = await client.get("/api/v1/dashboard/summary")
        assert r_sum.status_code == 200
        data = r_sum.json()
        assert data["total_clients"] == 50
        assert data["compliance_breaches"] == 0
        assert data["total_aum"] > 0

        r_clients = await client.get("/api/v1/clients")
        assert r_clients.status_code == 200
        assert len(r_clients.json()) == 50

        r_detail = await client.get("/api/v1/clients/CLI-001")
        assert r_detail.status_code == 200
        assert r_detail.json()["id"] == "CLI-001"

        r_risk = await client.get("/api/v1/clients/CLI-001/risk")
        assert r_risk.status_code == 200
        assert "sharpe_ratio" in r_risk.json()

        r_agents = await client.get("/api/v1/agents/status")
        assert r_agents.status_code == 200
        assert len(r_agents.json()) == 8

        r_comp = await client.get("/api/v1/compliance/checks")
        assert r_comp.status_code == 200
        assert len(r_comp.json()) > 0

        r_bench = await client.get("/api/v1/benchmarks")
        assert r_bench.status_code == 200
        assert len(r_bench.json()["client_cohorts"]) > 0

        r_reg = await client.get("/api/v1/market/regimes")
        assert r_reg.status_code == 200
        assert len(r_reg.json()) == 30


def test_api_endpoints_end_to_end():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _pragma(dbapi_connection, _):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    db = TestingSession()
    SimulationEngine(db).run_simulation(seed=42, total_days=30, rebalance_threshold=0.05)
    db.close()

    def override_get_db():
        s = TestingSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        asyncio.run(_run_api_checks())
    finally:
        app.dependency_overrides.clear()
        engine.dispose()

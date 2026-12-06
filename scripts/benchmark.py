"""Quantitative & systems benchmark script for the 50-client, 2-year simulation."""

import asyncio
import json
import platform
import time

import httpx
import numpy as np

from src.api.main import app
from src.database.session import SessionLocal, init_db
from src.simulation.engine import SimulationEngine


async def _measure_api_latencies() -> list[float]:
    latencies_ms: list[float] = []
    endpoints = [
        "/api/v1/health",
        "/api/v1/dashboard/summary",
        "/api/v1/clients",
        "/api/v1/clients/CLI-001",
        "/api/v1/clients/CLI-001/risk",
        "/api/v1/agents/status",
        "/api/v1/compliance/checks",
    ]
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        for _ in range(5):
            for ep in endpoints:
                t0 = time.perf_counter()
                res = await client.get(ep)
                assert res.status_code == 200
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)
    return latencies_ms


def main() -> None:
    init_db()
    db = SessionLocal()
    try:
        engine = SimulationEngine(db)
        sim_run = engine.run_simulation(
            seed=42,
            total_days=504,
            rebalance_threshold=0.05,
            include_stress_scenarios=True,
        )
        summary = json.loads(sim_run.summary_json)
    finally:
        db.close()

    latencies_ms = asyncio.run(_measure_api_latencies())

    report = {
        "environment": {
            "python": platform.python_version(),
            "os": f"{platform.system()} {platform.release()}",
            "processor": platform.processor(),
        },
        "simulation": {
            "run_id": sim_run.id,
            "clients": sim_run.total_clients,
            "trading_days": sim_run.days_processed,
            "runtime_seconds": sim_run.runtime_seconds,
            "avg_client_eval_ms": sim_run.avg_client_ms,
            "p95_client_eval_ms": summary.get("p95_client_eval_ms"),
            "throughput_client_days_per_sec": summary.get("throughput_client_days_per_sec"),
            "total_orders": sim_run.total_orders,
            "executed_trades": sim_run.executed_trades,
            "rejected_orders": sim_run.rejected_orders,
            "compliance_breaches": sim_run.compliance_breaches,
            "stress_probes_blocked": summary.get("stress_probes_blocked"),
            "avg_return_pct": summary.get("avg_return_pct"),
            "median_return_pct": summary.get("median_return_pct"),
            "avg_sharpe_ratio": summary.get("avg_sharpe_ratio"),
            "avg_max_drawdown_pct": summary.get("avg_max_drawdown_pct"),
        },
        "api_latency_ms": {
            "p50": round(float(np.percentile(latencies_ms, 50)), 2),
            "p95": round(float(np.percentile(latencies_ms, 95)), 2),
            "max": round(float(np.max(latencies_ms)), 2),
        },
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

"""Modular REST API routes for the Autonomous Portfolio Management System."""

import json
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.core.config import settings
from src.database.models import MarketPrice
from src.database.repository import PortfolioRepository
from src.database.session import SessionLocal, get_db
from src.models.schemas import (
    AgentDecisionOut,
    AuditEventOut,
    ClientDetailOut,
    ClientSummaryOut,
    ComplianceCheckOut,
    DashboardSummaryOut,
    HoldingOut,
    PolicyOut,
    PortfolioSnapshotOut,
    RiskAnalyticsOut,
    SimulationRequest,
    SimulationRunOut,
    TransactionOut,
)
from src.risk.engine import calculate_risk_metrics
from src.simulation.engine import SimulationEngine

router = APIRouter(prefix="/api/v1")


@router.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }


@router.get("/dashboard/summary", response_model=DashboardSummaryOut)
def get_dashboard_summary(db: Session = Depends(get_db)):
    repo = PortfolioRepository(db)
    clients = repo.get_all_clients()
    executed, rejected, breaches = repo.get_trade_counts()
    latest_sim = repo.get_latest_simulation()

    total_aum = sum(float(c.portfolio.total_value) for c in clients if c.portfolio)
    total_init = sum(float(c.initial_capital) for c in clients)
    agg_ret = ((total_aum - total_init) / total_init * 100.0) if total_init > 0 else 0.0

    # Compute aggregate allocation from latest snapshots or holdings
    alloc_totals = {"Equity": 0.0, "Bonds": 0.0, "Gold": 0.0, "Cash": 0.0}
    risk_dist: dict[str, int] = {}
    asset_map = repo.get_asset_map()

    for c in clients:
        risk_dist[c.risk_profile] = risk_dist.get(c.risk_profile, 0) + 1
        if c.portfolio:
            alloc_totals["Cash"] += float(c.portfolio.cash_balance)
            for h in repo.get_client_holdings(c.id):
                cls = asset_map[h.ticker].asset_class if h.ticker in asset_map else "Equity"
                alloc_totals[cls] = alloc_totals.get(cls, 0.0) + float(h.market_value)

    alloc_pct = {
        k: round((v / total_aum * 100.0) if total_aum > 0 else 0.0, 2)
        for k, v in alloc_totals.items()
    }

    sim_summary = json.loads(latest_sim.summary_json) if latest_sim and latest_sim.summary_json else {}

    return DashboardSummaryOut(
        total_aum=round(total_aum, 2),
        total_initial_capital=round(total_init, 2),
        aggregate_return_pct=round(agg_ret, 2),
        total_clients=len(clients),
        total_executed_trades=executed,
        rejected_orders=rejected,
        compliance_breaches=breaches,
        avg_sharpe_ratio=sim_summary.get("avg_sharpe_ratio", 0.0),
        avg_max_drawdown_pct=sim_summary.get("avg_max_drawdown_pct", 0.0),
        latest_simulation_id=latest_sim.id if latest_sim else None,
        latest_simulation_status=latest_sim.status if latest_sim else None,
        allocation_summary=alloc_pct,
        risk_profile_distribution=risk_dist,
    )


@router.get("/clients", response_model=list[ClientSummaryOut])
def list_clients(
    search: Optional[str] = Query(default=None),
    risk_profile: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    repo = PortfolioRepository(db)
    clients = repo.get_all_clients(search=search, risk_profile=risk_profile)
    out: list[ClientSummaryOut] = []
    for c in clients:
        init_cap = float(c.initial_capital)
        curr_val = float(c.portfolio.total_value) if c.portfolio else init_cap
        cash_bal = float(c.portfolio.cash_balance) if c.portfolio else init_cap
        ret_pct = ((curr_val - init_cap) / init_cap * 100.0) if init_cap > 0 else 0.0
        dd_pct = float(c.portfolio.current_drawdown * 100.0) if c.portfolio else 0.0
        out.append(
            ClientSummaryOut(
                id=c.id,
                name=c.name,
                email=c.email,
                risk_profile=c.risk_profile,
                initial_capital=round(init_cap, 2),
                current_value=round(curr_val, 2),
                cash_balance=round(cash_bal, 2),
                total_return_pct=round(ret_pct, 2),
                current_drawdown_pct=round(dd_pct, 2),
                investment_horizon_years=c.investment_horizon_years,
                investment_objective=c.investment_objective,
            )
        )
    return out


@router.get("/clients/{client_id}", response_model=ClientDetailOut)
def get_client_detail(client_id: str, db: Session = Depends(get_db)):
    repo = PortfolioRepository(db)
    c = repo.get_client(client_id)
    if not c or not c.portfolio or not c.policy:
        raise HTTPException(status_code=404, detail=f"Client {client_id} not found")

    asset_map = repo.get_asset_map()
    total_val = float(c.portfolio.total_value)
    init_cap = float(c.initial_capital)

    holdings_out: list[HoldingOut] = []
    alloc_vals = {"Equity": 0.0, "Bonds": 0.0, "Gold": 0.0, "Cash": float(c.portfolio.cash_balance)}

    for h in c.portfolio.holdings:
        if float(h.quantity) <= 0:
            continue
        asset = asset_map.get(h.ticker)
        cls = asset.asset_class if asset else "Equity"
        mv = float(h.market_value)
        alloc_vals[cls] = alloc_vals.get(cls, 0.0) + mv
        holdings_out.append(
            HoldingOut(
                ticker=h.ticker,
                name=asset.name if asset else h.ticker,
                asset_class=cls,
                quantity=round(float(h.quantity), 4),
                avg_cost=round(float(h.avg_cost), 4),
                market_price=round(float(h.market_price), 4),
                market_value=round(mv, 2),
                unrealized_pnl=round(float(h.unrealized_pnl), 2),
                weight_pct=round((mv / total_val * 100.0) if total_val > 0 else 0.0, 2),
            )
        )

    alloc_pct = {
        k: round((v / total_val * 100.0) if total_val > 0 else 0.0, 2)
        for k, v in alloc_vals.items()
    }

    return ClientDetailOut(
        id=c.id,
        name=c.name,
        email=c.email,
        risk_profile=c.risk_profile,
        initial_capital=round(init_cap, 2),
        current_value=round(total_val, 2),
        cash_balance=round(float(c.portfolio.cash_balance), 2),
        total_return_pct=round(((total_val - init_cap) / init_cap * 100.0) if init_cap > 0 else 0.0, 2),
        current_drawdown_pct=round(float(c.portfolio.current_drawdown * 100.0), 2),
        investment_horizon_years=c.investment_horizon_years,
        investment_objective=c.investment_objective,
        realized_pnl=round(float(c.portfolio.realized_pnl), 2),
        unrealized_pnl=round(float(c.portfolio.unrealized_pnl), 2),
        policy=PolicyOut(
            target_equity_pct=c.policy.target_equity_pct,
            target_bonds_pct=c.policy.target_bonds_pct,
            target_gold_pct=c.policy.target_gold_pct,
            target_cash_pct=c.policy.target_cash_pct,
            max_single_asset_pct=c.policy.max_single_asset_pct,
            max_equity_pct=c.policy.max_equity_pct,
            min_cash_pct=c.policy.min_cash_pct,
            max_drawdown_pct=c.policy.max_drawdown_pct,
            max_volatility_pct=c.policy.max_volatility_pct,
            rebalance_threshold_pct=c.policy.rebalance_threshold_pct,
            restricted_assets=json.loads(c.policy.restricted_assets or "[]"),
            liquidity_requirement_pct=c.policy.liquidity_requirement_pct,
        ),
        holdings=holdings_out,
        allocation=alloc_pct,
    )


@router.get("/clients/{client_id}/transactions", response_model=list[TransactionOut])
def get_client_transactions(client_id: str, limit: int = 100, db: Session = Depends(get_db)):
    repo = PortfolioRepository(db)
    txs = repo.get_client_transactions(client_id, limit=limit)
    return [
        TransactionOut(
            id=t.id,
            order_id=t.order_id,
            client_id=t.client_id,
            ticker=t.ticker,
            side=t.side,
            quantity=float(t.quantity),
            executed_price=float(t.executed_price),
            gross_amount=float(t.gross_amount),
            transaction_cost=float(t.transaction_cost),
            slippage_cost=float(t.slippage_cost),
            net_cash_impact=float(t.net_cash_impact),
            realized_pnl=float(t.realized_pnl),
            trade_date=t.trade_date,
            executed_at=t.executed_at,
        )
        for t in txs
    ]


@router.get("/clients/{client_id}/performance", response_model=list[PortfolioSnapshotOut])
def get_client_performance(client_id: str, db: Session = Depends(get_db)):
    repo = PortfolioRepository(db)
    latest_sim = repo.get_latest_simulation()
    snaps = repo.get_client_snapshots(client_id, simulation_run_id=latest_sim.id if latest_sim else None)
    return [
        PortfolioSnapshotOut(
            snapshot_date=s.snapshot_date,
            total_value=float(s.total_value),
            cash_balance=float(s.cash_balance),
            daily_return=s.daily_return,
            cumulative_return=s.cumulative_return,
            drawdown=s.drawdown,
            volatility_annualized=s.volatility_annualized,
            var_95=s.var_95,
            equity_pct=s.equity_pct,
            bonds_pct=s.bonds_pct,
            gold_pct=s.gold_pct,
            cash_pct=s.cash_pct,
        )
        for s in snaps
    ]


@router.get("/clients/{client_id}/risk", response_model=RiskAnalyticsOut)
def get_client_risk(client_id: str, db: Session = Depends(get_db)):
    repo = PortfolioRepository(db)
    c = repo.get_client(client_id)
    if not c or not c.portfolio:
        raise HTTPException(status_code=404, detail=f"Client {client_id} not found")
    latest_sim = repo.get_latest_simulation()
    snaps = repo.get_client_snapshots(client_id, simulation_run_id=latest_sim.id if latest_sim else None)
    returns = [s.daily_return for s in snaps]
    navs = [float(s.total_value) for s in snaps]
    total_val = float(c.portfolio.total_value)
    weights = [float(h.market_value) / total_val for h in c.portfolio.holdings if total_val > 0 and float(h.quantity) > 0]
    metrics = calculate_risk_metrics(returns, navs, weights)
    return RiskAnalyticsOut(
        client_id=client_id,
        annualized_volatility=metrics.annualized_volatility,
        sharpe_ratio=metrics.sharpe_ratio,
        max_drawdown=metrics.max_drawdown,
        current_drawdown=metrics.current_drawdown,
        var_95=metrics.var_95,
        cvar_95=metrics.cvar_95,
        herfindahl_concentration=metrics.herfindahl_concentration,
        diversification_score=metrics.diversification_score,
        beta_to_market=metrics.beta_to_market,
    )


@router.get("/agents/status")
def get_agents_status(db: Session = Depends(get_db)):
    agents = [
        ("ClientProfilingAgent", "Reads client investment profiles, horizons, and policy constraints"),
        ("MarketIntelligenceAgent", "Analyses asset prices, returns, 20D volatility, and market regimes"),
        ("PortfolioAnalysisAgent", "Evaluates holdings, mark-to-market NAV, P&L, and allocation drift"),
        ("AssetAllocationAgent", "Computes target weights and generates rebalancing order proposals"),
        ("RiskManagementAgent", "Evaluates VaR, drawdown, volatility, and blocks high-risk buys"),
        ("ComplianceAgent", "Independently validates every order against 11 deterministic policy rules"),
        ("ExecutionAgent", "Atomically executes compliance-approved orders with idempotency"),
        ("MonitoringAgent", "Detects drift, drawdown alerts, invalid prices, and execution failures"),
    ]
    repo = PortfolioRepository(db)
    recent = repo.get_agent_decisions(limit=500)
    counts: dict[str, dict[str, int]] = {}
    for d in recent:
        c = counts.setdefault(d.agent_name, {"total": 0, "rejected": 0})
        c["total"] += 1
        if d.status in ("REJECTED", "FAILED"):
            c["rejected"] += 1

    return [
        {
            "name": name,
            "role": role,
            "status": "ACTIVE",
            "recent_decisions": counts.get(name, {}).get("total", 0),
            "recent_blocks": counts.get(name, {}).get("rejected", 0),
        }
        for name, role in agents
    ]


@router.get("/agents/decisions", response_model=list[AgentDecisionOut])
def get_agent_decisions(
    agent_name: Optional[str] = Query(default=None),
    client_id: Optional[str] = Query(default=None),
    limit: int = Query(default=100, le=500),
    db: Session = Depends(get_db),
):
    repo = PortfolioRepository(db)
    rows = repo.get_agent_decisions(agent_name=agent_name, client_id=client_id, limit=limit)
    return [
        AgentDecisionOut(
            id=r.id,
            agent_name=r.agent_name,
            client_id=r.client_id,
            decision_date=r.decision_date,
            action=r.action,
            status=r.status,
            summary=r.summary,
            latency_ms=r.latency_ms,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/compliance/checks", response_model=list[ComplianceCheckOut])
def get_compliance_checks(
    client_id: Optional[str] = Query(default=None),
    passed: Optional[bool] = Query(default=None),
    limit: int = Query(default=100, le=500),
    db: Session = Depends(get_db),
):
    repo = PortfolioRepository(db)
    rows = repo.get_compliance_checks(client_id=client_id, passed=passed, limit=limit)
    return [
        ComplianceCheckOut(
            id=chk.id,
            order_id=chk.order_id,
            client_id=chk.client_id,
            ticker=order.ticker,
            side=order.side,
            order_status=order.status,
            check_date=chk.check_date,
            passed=chk.passed,
            rules_evaluated=json.loads(chk.rules_evaluated),
            violated_rules=json.loads(chk.violated_rules),
            reason=chk.reason,
            checked_at=chk.checked_at,
        )
        for chk, order in rows
    ]


@router.get("/audit/events", response_model=list[AuditEventOut])
def get_audit_events(
    event_type: Optional[str] = Query(default=None),
    limit: int = Query(default=100, le=500),
    db: Session = Depends(get_db),
):
    repo = PortfolioRepository(db)
    rows = repo.get_audit_events(event_type=event_type, limit=limit)
    return [
        AuditEventOut(
            id=r.id,
            event_type=r.event_type,
            client_id=r.client_id,
            order_id=r.order_id,
            actor=r.actor,
            severity=r.severity,
            details=json.loads(r.details_json or "{}"),
            created_at=r.created_at,
        )
        for r in rows
    ]


def _run_sim_background(req: SimulationRequest) -> None:
    db = SessionLocal()
    try:
        engine = SimulationEngine(db)
        engine.run_simulation(
            seed=req.seed,
            total_days=req.total_days,
            rebalance_threshold=req.rebalance_threshold,
            include_stress_scenarios=req.include_stress_scenarios,
        )
    finally:
        db.close()


@router.post("/simulation/run", response_model=SimulationRunOut)
def trigger_simulation(req: SimulationRequest, db: Session = Depends(get_db)):
    engine = SimulationEngine(db)
    run = engine.run_simulation(
        seed=req.seed,
        total_days=req.total_days,
        rebalance_threshold=req.rebalance_threshold,
        include_stress_scenarios=req.include_stress_scenarios,
    )
    return _to_sim_out(run)


@router.post("/simulation/run-async")
def trigger_simulation_async(req: SimulationRequest, background_tasks: BackgroundTasks):
    background_tasks.add_task(_run_sim_background, req)
    return {"status": "SCHEDULED", "message": "Simulation started in background."}


@router.get("/simulation/runs", response_model=list[SimulationRunOut])
def list_simulation_runs(db: Session = Depends(get_db)):
    repo = PortfolioRepository(db)
    return [_to_sim_out(r) for r in repo.get_all_simulations()]


@router.get("/simulation/runs/{run_id}", response_model=SimulationRunOut)
def get_simulation_run(run_id: str, db: Session = Depends(get_db)):
    repo = PortfolioRepository(db)
    run = repo.get_simulation(run_id)
    if not run:
        raise HTTPException(status_code=404, detail=f"Simulation {run_id} not found")
    return _to_sim_out(run)


@router.get("/simulation/config")
def get_simulation_config():
    return {
        "default_seed": settings.SIMULATION_SEED,
        "default_days": settings.SIMULATION_DAYS,
        "default_rebalance_threshold": settings.DEFAULT_REBALANCE_THRESHOLD,
        "transaction_cost_bps": settings.TRANSACTION_COST_BPS,
        "slippage_bps": settings.SLIPPAGE_BPS,
        "risk_free_rate": settings.RISK_FREE_RATE,
        "max_single_asset_weight": settings.MAX_SINGLE_ASSET_WEIGHT,
        "min_cash_reserve_pct": settings.MIN_CASH_RESERVE_PCT,
        "stale_price_max_days": settings.STALE_PRICE_MAX_DAYS,
    }


@router.get("/benchmarks")
def get_benchmarks(db: Session = Depends(get_db)):
    repo = PortfolioRepository(db)
    clients = repo.get_all_clients()

    # Group client returns by risk profile
    by_profile: dict[str, list[float]] = {}
    for c in clients:
        if not c.portfolio:
            continue
        init_cap = float(c.initial_capital)
        curr_val = float(c.portfolio.total_value)
        ret_pct = ((curr_val - init_cap) / init_cap * 100.0) if init_cap > 0 else 0.0
        by_profile.setdefault(c.risk_profile, []).append(ret_pct)

    profile_benchmarks = [
        {
            "name": f"{prof} Portfolios",
            "category": "Client Cohort",
            "count": len(rets),
            "return_pct": round(sum(rets) / len(rets), 2),
        }
        for prof, rets in by_profile.items()
    ]

    # Market index benchmarks from MarketPrice (SPY, AGG, GLD)
    market_benchmarks = []
    for ticker, label in [("SPY", "SPY (Equity Benchmark)"), ("AGG", "AGG (Bond Benchmark)"), ("GLD", "GLD (Gold Benchmark)")]:
        prices = list(
            db.scalars(select(MarketPrice).where(MarketPrice.ticker == ticker).order_by(MarketPrice.price_date)).all()
        )
        if len(prices) >= 2:
            p0 = float(prices[0].close_price)
            p1 = float(prices[-1].close_price)
            ret = ((p1 - p0) / p0 * 100.0) if p0 > 0 else 0.0
            market_benchmarks.append({
                "name": label,
                "category": "Market Index",
                "count": len(prices),
                "return_pct": round(ret, 2),
            })

    return {
        "client_cohorts": profile_benchmarks,
        "market_indices": market_benchmarks,
    }


@router.get("/market/regimes")
def get_market_regimes(db: Session = Depends(get_db)):
    rows = list(
        db.scalars(select(MarketPrice).where(MarketPrice.ticker == "SPY").order_by(MarketPrice.price_date)).all()
    )
    return [
        {
            "date": r.price_date.isoformat(),
            "spy_price": float(r.close_price),
            "daily_return_pct": round(r.daily_return * 100.0, 3),
            "volatility_20d_pct": round(r.volatility_20d * 100.0, 2),
            "regime": r.regime,
        }
        for r in rows
    ]


def _to_sim_out(r) -> SimulationRunOut:
    return SimulationRunOut(
        id=r.id,
        status=r.status,
        seed=r.seed,
        total_days=r.total_days,
        days_processed=r.days_processed,
        rebalance_threshold=r.rebalance_threshold,
        total_clients=r.total_clients,
        total_orders=r.total_orders,
        executed_trades=r.executed_trades,
        rejected_orders=r.rejected_orders,
        compliance_breaches=r.compliance_breaches,
        runtime_seconds=r.runtime_seconds,
        avg_client_ms=r.avg_client_ms,
        summary=json.loads(r.summary_json or "{}"),
        started_at=r.started_at,
        completed_at=r.completed_at,
    )

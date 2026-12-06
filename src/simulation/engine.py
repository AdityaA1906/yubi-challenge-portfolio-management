"""End-to-end 2-year deterministic simulation engine across 50 clients."""

import json
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from src.agents.orchestrator import MultiAgentOrchestrator
from src.core.config import settings
from src.core.exceptions import DuplicateOrderError, PortfolioSystemError
from src.core.logging import get_logger
from src.database.models import (
    AgentDecision,
    Asset,
    AuditEvent,
    Client,
    ComplianceCheck,
    Holding,
    MarketPrice,
    Order,
    Portfolio,
    PortfolioSnapshot,
    SimulationRun,
    Transaction,
)
from src.simulation.data_generator import generate_market_data, seed_assets, seed_clients

logger = get_logger(__name__)


class SimulationEngine:
    """Runs the chronological 2-year simulation for 50 independent client accounts."""

    def __init__(self, db: Session):
        self.db = db

    def _reset_portfolios_for_fresh_run(self, clients: list[Client]) -> None:
        """Clear prior transactional state so each simulation run starts cleanly from initial capital."""
        self.db.execute(delete(PortfolioSnapshot))
        self.db.execute(delete(Transaction))
        self.db.execute(delete(ComplianceCheck))
        self.db.execute(delete(Order))
        self.db.execute(delete(AgentDecision))
        self.db.execute(delete(AuditEvent))
        self.db.execute(delete(Holding))

        for c in clients:
            pf = c.portfolio
            pf.cash_balance = c.initial_capital
            pf.total_value = c.initial_capital
            pf.realized_pnl = Decimal("0.0000")
            pf.unrealized_pnl = Decimal("0.0000")
            pf.peak_value = c.initial_capital
            pf.current_drawdown = 0.0
        self.db.flush()

    def _run_stress_probes(
        self,
        orchestrator: MultiAgentOrchestrator,
        clients: list[Client],
        asset_map: dict[str, Asset],
        market_signal,
        run_id: str,
    ) -> dict[str, int]:
        """Inject adversarial stress probes to verify fail-closed compliance & idempotency."""
        probes_blocked = 0
        sample_client = clients[0]
        pf = sample_client.portfolio
        holdings = {
            h.ticker: h
            for h in self.db.scalars(select(Holding).where(Holding.client_id == sample_client.id)).all()
        }
        ctx = orchestrator.client_profiler.run(sample_client)

        # Probe 1: Restricted asset or invalid negative price purchase attempt
        restricted_list = list(ctx.restricted_set)
        probe_ticker = next((t for t in restricted_list if t in asset_map), "QQQ")
        o1 = Order(
            id=f"ORD-STRESS-1-{uuid.uuid4().hex[:6]}",
            idempotency_key=f"STRESS-PROBE-1-{run_id}",
            client_id=sample_client.id,
            ticker=probe_ticker,
            side="BUY",
            quantity=Decimal("10"),
            proposed_price=Decimal("-50.00"),  # Invalid negative price
            trade_date=market_signal.trade_date,
            status="PROPOSED",
            simulation_run_id=run_id,
        )
        self.db.add(o1)
        self.db.flush()
        v1 = orchestrator.compliance_agent.validate(
            o1, ctx, pf, holdings, asset_map, market_signal, simulation_run_id=run_id
        )
        if not v1.passed:
            probes_blocked += 1

        # Probe 2: Excessive cash / insufficient balance purchase attempt
        o2 = Order(
            id=f"ORD-STRESS-2-{uuid.uuid4().hex[:6]}",
            idempotency_key=f"STRESS-PROBE-2-{run_id}",
            client_id=sample_client.id,
            ticker="SPY",
            side="BUY",
            quantity=Decimal("9999999"),
            proposed_price=market_signal.prices.get("SPY", Decimal("450")),
            trade_date=market_signal.trade_date,
            status="PROPOSED",
            simulation_run_id=run_id,
        )
        self.db.add(o2)
        self.db.flush()
        v2 = orchestrator.compliance_agent.validate(
            o2, ctx, pf, holdings, asset_map, market_signal, simulation_run_id=run_id
        )
        if not v2.passed:
            probes_blocked += 1

        # Probe 3: Duplicate execution attempt on an already-executed transaction
        last_tx = self.db.scalars(select(Transaction).limit(1)).first()
        if last_tx is not None:
            existing_order = self.db.get(Order, last_tx.order_id)
            if existing_order is not None:
                try:
                    orchestrator.execution_agent.execute(
                        existing_order, pf, holdings, last_tx.executed_price, market_signal.trade_date, run_id
                    )
                except (DuplicateOrderError, PortfolioSystemError):
                    probes_blocked += 1

        return {"probes_blocked": probes_blocked}

    def run_simulation(
        self,
        seed: int = settings.SIMULATION_SEED,
        total_days: int = settings.SIMULATION_DAYS,
        rebalance_threshold: float = settings.DEFAULT_REBALANCE_THRESHOLD,
        include_stress_scenarios: bool = True,
    ) -> SimulationRun:
        """Execute full 2-year simulation and return persisted SimulationRun with benchmarks."""
        t_start = time.perf_counter()
        run_id = f"SIM-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"

        seed_assets(self.db)
        clients = seed_clients(self.db, seed=seed, count=50)
        # Reload with relationships
        clients = list(
            self.db.scalars(
                select(Client).options(joinedload(Client.policy), joinedload(Client.portfolio)).order_by(Client.id)
            )
            .unique()
            .all()
        )
        trading_dates = generate_market_data(self.db, seed=seed, total_days=total_days, force_regenerate=False)
        trading_dates = trading_dates[:total_days]

        self._reset_portfolios_for_fresh_run(clients)

        sim_run = SimulationRun(
            id=run_id,
            status="RUNNING",
            seed=seed,
            total_days=len(trading_dates),
            days_processed=0,
            rebalance_threshold=rebalance_threshold,
            total_clients=len(clients),
        )
        self.db.add(sim_run)
        self.db.commit()

        asset_map = {a.ticker: a for a in self.db.scalars(select(Asset)).all()}
        orchestrator = MultiAgentOrchestrator(self.db)

        # Preload all market prices indexed by date for high-throughput simulation
        all_prices = self.db.scalars(
            select(MarketPrice).where(MarketPrice.price_date.in_(trading_dates))
        ).all()
        prices_by_date: dict = {}
        for mp in all_prices:
            prices_by_date.setdefault(mp.price_date, {})[mp.ticker] = mp

        # In-memory history buffers per client
        returns_hist: dict[str, list[float]] = {c.id: [] for c in clients}
        nav_hist: dict[str, list[float]] = {c.id: [float(c.initial_capital)] for c in clients}
        holdings_cache: dict[str, dict[str, Holding]] = {c.id: {} for c in clients}

        total_orders = 0
        total_executed = 0
        total_rejected = 0
        client_eval_times_ms: list[float] = []
        stress_summary = {"probes_blocked": 0}
        prev_regime = None

        try:
            snapshots_batch: list[PortfolioSnapshot] = []
            for d_idx, t_date in enumerate(trading_dates):
                day_prices = prices_by_date.get(t_date, {})
                market_signal = orchestrator.analyze_market(
                    trade_date=t_date,
                    price_records=day_prices,
                    asset_map=asset_map,
                    log_decision=(d_idx == 0 or (day_prices and next(iter(day_prices.values())).regime != prev_regime)),
                    simulation_run_id=run_id,
                )
                prev_regime = market_signal.regime

                # On day 0 or every 5 trading days, run rebalancing & full agent cycle;
                # on intermediate days still value portfolios and monitor risk/drawdown.
                for c in clients:
                    t_c0 = time.perf_counter()
                    # Force initial allocation on day 0
                    eff_threshold = 0.01 if d_idx == 0 else rebalance_threshold
                    outcome = orchestrator.process_client_day(
                        client=c,
                        holdings_by_ticker=holdings_cache[c.id],
                        asset_map=asset_map,
                        market=market_signal,
                        daily_returns_hist=returns_hist[c.id],
                        nav_hist=nav_hist[c.id],
                        rebalance_threshold=eff_threshold,
                        simulation_run_id=run_id,
                        log_routine_decisions=(d_idx % 63 == 0 and c.id == "CLI-001"),
                        compute_full_risk=(d_idx % 5 == 0 or d_idx == len(trading_dates) - 1),
                    )
                    client_eval_times_ms.append((time.perf_counter() - t_c0) * 1000.0)

                    returns_hist[c.id].append(outcome.daily_return)
                    nav_hist[c.id].append(float(outcome.total_value))
                    total_orders += outcome.orders_proposed
                    total_executed += outcome.orders_executed
                    total_rejected += outcome.orders_rejected

                    cum_ret = (float(outcome.total_value) - float(c.initial_capital)) / float(c.initial_capital)
                    snapshots_batch.append(
                        PortfolioSnapshot(
                            client_id=c.id,
                            snapshot_date=t_date,
                            total_value=outcome.total_value,
                            cash_balance=outcome.cash_balance,
                            daily_return=round(outcome.daily_return, 6),
                            cumulative_return=round(cum_ret, 6),
                            drawdown=round(outcome.drawdown, 6),
                            volatility_annualized=outcome.risk_metrics.annualized_volatility,
                            var_95=outcome.risk_metrics.var_95,
                            equity_pct=round(outcome.class_weights.get("Equity", 0.0), 4),
                            bonds_pct=round(outcome.class_weights.get("Bonds", 0.0), 4),
                            gold_pct=round(outcome.class_weights.get("Gold", 0.0), 4),
                            cash_pct=round(outcome.class_weights.get("Cash", 0.0), 4),
                            simulation_run_id=run_id,
                        )
                    )

                if include_stress_scenarios and d_idx == min(175, len(trading_dates) - 1):
                    stress_summary = self._run_stress_probes(orchestrator, clients, asset_map, market_signal, run_id)
                    total_orders += 2
                    total_rejected += 2

                if len(snapshots_batch) >= 2500:
                    self.db.bulk_save_objects(snapshots_batch)
                    snapshots_batch.clear()
                    sim_run.days_processed = d_idx + 1
                    self.db.commit()

            if snapshots_batch:
                self.db.bulk_save_objects(snapshots_batch)
                snapshots_batch.clear()

            # Compute final benchmarks
            runtime_s = time.perf_counter() - t_start
            avg_client_ms = float(np.mean(client_eval_times_ms)) if client_eval_times_ms else 0.0
            p95_client_ms = float(np.percentile(client_eval_times_ms, 95)) if client_eval_times_ms else 0.0

            # Verify compliance breach invariant directly from DB
            breaches = (
                self.db.query(Transaction)
                .join(Order, Transaction.order_id == Order.id)
                .outerjoin(ComplianceCheck, Order.id == ComplianceCheck.order_id)
                .filter((ComplianceCheck.id.is_(None)) | (ComplianceCheck.passed.is_(False)))
                .count()
            )

            sharpes = []
            max_dds = []
            returns_pct = []
            for c in clients:
                init_cap = float(c.initial_capital)
                final_val = float(c.portfolio.total_value)
                returns_pct.append((final_val - init_cap) / init_cap * 100.0)
                r = np.asarray(returns_hist[c.id], dtype=float)
                vol = float(np.std(r, ddof=1) * np.sqrt(252)) if len(r) >= 2 else 0.0
                ann_ret = float(np.mean(r) * 252) if len(r) >= 2 else 0.0
                sharpes.append((ann_ret - settings.RISK_FREE_RATE) / vol if vol > 1e-8 else 0.0)
                nav = np.asarray(nav_hist[c.id], dtype=float)
                rmax = np.maximum.accumulate(nav)
                dds = np.where(rmax > 0, (rmax - nav) / rmax, 0.0)
                max_dds.append(float(np.max(dds)) * 100.0)

            sim_run.status = "COMPLETED"
            sim_run.days_processed = len(trading_dates)
            sim_run.total_orders = total_orders
            sim_run.executed_trades = total_executed
            sim_run.rejected_orders = total_rejected
            sim_run.compliance_breaches = breaches
            sim_run.runtime_seconds = round(runtime_s, 3)
            sim_run.avg_client_ms = round(avg_client_ms, 4)
            sim_run.completed_at = datetime.now(timezone.utc)
            sim_run.summary_json = json.dumps({
                "avg_return_pct": round(float(np.mean(returns_pct)), 2),
                "median_return_pct": round(float(np.median(returns_pct)), 2),
                "avg_sharpe_ratio": round(float(np.mean(sharpes)), 3),
                "avg_max_drawdown_pct": round(float(np.mean(max_dds)), 2),
                "p95_client_eval_ms": round(p95_client_ms, 4),
                "throughput_client_days_per_sec": round(len(client_eval_times_ms) / max(runtime_s, 0.001), 1),
                "stress_probes_blocked": stress_summary["probes_blocked"],
            })
            self.db.commit()
            logger.info(f"Simulation {run_id} completed in {runtime_s:.2f}s with {breaches} breaches.")
            return sim_run
        except Exception as exc:
            sim_run.status = "FAILED"
            sim_run.summary_json = json.dumps({"error": str(exc)})
            self.db.commit()
            raise

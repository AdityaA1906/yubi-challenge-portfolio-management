"""Multi-Agent Orchestrator coordinating the 8 autonomous agents in deterministic sequence."""

import time
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from src.agents.agents import (
    AssetAllocationAgent,
    ClientProfilingAgent,
    ComplianceAgent,
    ExecutionAgent,
    MarketIntelligenceAgent,
    MarketSignal,
    MonitoringAgent,
    PortfolioAnalysisAgent,
    RiskManagementAgent,
    record_agent_decision,
)
from src.core.exceptions import PortfolioSystemError
from src.database.models import Asset, Client, Holding, MarketPrice, Order
from src.financial.calculator import compute_daily_return, q_money
from src.risk.engine import RiskMetrics, calculate_risk_metrics


@dataclass
class DailyClientOutcome:
    client_id: str
    total_value: Decimal
    cash_balance: Decimal
    daily_return: float
    drawdown: float
    risk_metrics: RiskMetrics
    class_weights: dict[str, float]
    orders_proposed: int
    orders_executed: int
    orders_rejected: int


class MultiAgentOrchestrator:
    """Coordinates all 8 agents for each trading day across all clients."""

    def __init__(self, db: Session):
        self.db = db
        self.client_profiler = ClientProfilingAgent()
        self.market_intel = MarketIntelligenceAgent()
        self.portfolio_analyst = PortfolioAnalysisAgent()
        self.asset_allocator = AssetAllocationAgent()
        self.risk_manager = RiskManagementAgent()
        self.compliance_agent = ComplianceAgent(db)
        self.execution_agent = ExecutionAgent(db)
        self.monitor = MonitoringAgent()

    def analyze_market(
        self,
        trade_date: date,
        price_records: dict[str, MarketPrice],
        asset_map: dict[str, Asset],
        log_decision: bool = False,
        simulation_run_id: Optional[str] = None,
    ) -> MarketSignal:
        t0 = time.perf_counter()
        signal = self.market_intel.run(trade_date, price_records, asset_map)
        if log_decision:
            record_agent_decision(
                self.db,
                agent_name=self.market_intel.NAME,
                decision_date=trade_date,
                action="MARKET_REGIME_ASSESSMENT",
                status="WARNING" if signal.invalid_tickers or signal.regime in ("Crash", "HighVolatility") else "SUCCESS",
                summary=f"Regime={signal.regime}, avg_eq_vol={signal.avg_equity_vol:.2%}, invalid={len(signal.invalid_tickers)}",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                simulation_run_id=simulation_run_id,
            )
        return signal

    def process_client_day(
        self,
        client: Client,
        holdings_by_ticker: dict[str, Holding],
        asset_map: dict[str, Asset],
        market: MarketSignal,
        daily_returns_hist: list[float],
        nav_hist: list[float],
        rebalance_threshold: float,
        simulation_run_id: Optional[str] = None,
        log_routine_decisions: bool = False,
        compute_full_risk: bool = True,
    ) -> DailyClientOutcome:
        portfolio = client.portfolio
        prev_value = portfolio.total_value

        # 1. Client Profiling Agent
        ctx = self.client_profiler.run(client)

        # 2. Portfolio Analysis Agent
        t_pa = time.perf_counter()
        analysis = self.portfolio_analyst.run(
            portfolio=portfolio,
            holdings_by_ticker=holdings_by_ticker,
            asset_map=asset_map,
            prices=market.prices,
            policy=ctx.policy,
            rebalance_threshold=rebalance_threshold,
        )
        # Update holding mark-to-market values
        for ticker, h in holdings_by_ticker.items():
            p = market.prices.get(ticker)
            if p is not None and p > Decimal("0"):
                h.market_price = p
                h.market_value = q_money(h.quantity * p)
                h.unrealized_pnl = q_money(h.market_value - (h.quantity * h.avg_cost))

        if log_routine_decisions:
            record_agent_decision(
                self.db,
                agent_name=self.portfolio_analyst.NAME,
                client_id=client.id,
                decision_date=market.trade_date,
                action="PORTFOLIO_VALUATION",
                status="SUCCESS",
                summary=f"NAV=${analysis.valuation.total_value:,.2f}, max_drift={analysis.max_drift:.2%}",
                latency_ms=(time.perf_counter() - t_pa) * 1000.0,
                simulation_run_id=simulation_run_id,
            )

        # 3. Asset Allocation Agent
        t_aa = time.perf_counter()
        proposals = self.asset_allocator.run(
            ctx=ctx,
            analysis=analysis,
            market=market,
            holdings_by_ticker=holdings_by_ticker,
            asset_map=asset_map,
        )
        if proposals:
            record_agent_decision(
                self.db,
                agent_name=self.asset_allocator.NAME,
                client_id=client.id,
                decision_date=market.trade_date,
                action="PROPOSE_REBALANCE",
                status="SUCCESS",
                summary=f"Proposed {len(proposals)} orders (max_drift={analysis.max_drift:.2%})",
                latency_ms=(time.perf_counter() - t_aa) * 1000.0,
                simulation_run_id=simulation_run_id,
            )

        orders_proposed = len(proposals)
        orders_executed = 0
        orders_rejected = 0
        exec_failures = 0

        # 4-7. Risk Management -> Compliance -> Execution
        for idx, prop in enumerate(proposals):
            order_id = f"ORD-{uuid.uuid4().hex[:12].upper()}"
            idem_key = f"{simulation_run_id or 'LIVE'}:{client.id}:{market.trade_date.isoformat()}:{prop.ticker}:{prop.side}:{idx}"
            order = Order(
                id=order_id,
                idempotency_key=idem_key,
                client_id=client.id,
                ticker=prop.ticker,
                side=prop.side,
                quantity=prop.quantity,
                proposed_price=prop.proposed_price,
                trade_date=market.trade_date,
                status="PROPOSED",
                simulation_run_id=simulation_run_id,
            )
            self.db.add(order)
            self.db.flush()

            # 5. Risk Management Agent
            t_rm = time.perf_counter()
            _, risk_verdict = self.risk_manager.evaluate_and_validate(
                daily_returns=daily_returns_hist,
                nav_series=nav_hist,
                analysis=analysis,
                proposal=prop,
                policy=ctx.policy,
                market=market,
            )
            if not risk_verdict.approved:
                order.status = "REJECTED"
                order.rejection_reason = f"RiskGate: {risk_verdict.reason}"
                orders_rejected += 1
                record_agent_decision(
                    self.db,
                    agent_name=self.risk_manager.NAME,
                    client_id=client.id,
                    decision_date=market.trade_date,
                    action=f"RISK_CHECK_{prop.side}_{prop.ticker}",
                    status="REJECTED",
                    summary=risk_verdict.reason,
                    latency_ms=(time.perf_counter() - t_rm) * 1000.0,
                    simulation_run_id=simulation_run_id,
                )
                continue

            # 6. Compliance Agent (fail-closed)
            t_cm = time.perf_counter()
            comp_verdict = self.compliance_agent.validate(
                order=order,
                ctx=ctx,
                portfolio=portfolio,
                holdings_by_ticker=holdings_by_ticker,
                asset_map=asset_map,
                market=market,
                simulation_run_id=simulation_run_id,
            )
            if not comp_verdict.passed:
                orders_rejected += 1
                record_agent_decision(
                    self.db,
                    agent_name=self.compliance_agent.NAME,
                    client_id=client.id,
                    decision_date=market.trade_date,
                    action=f"COMPLIANCE_CHECK_{prop.side}_{prop.ticker}",
                    status="REJECTED",
                    summary=comp_verdict.reason,
                    latency_ms=(time.perf_counter() - t_cm) * 1000.0,
                    simulation_run_id=simulation_run_id,
                )
                continue

            # 7. Execution Agent
            t_ex = time.perf_counter()
            try:
                self.execution_agent.execute(
                    order=order,
                    portfolio=portfolio,
                    holdings_by_ticker=holdings_by_ticker,
                    execution_price=prop.proposed_price,
                    trade_date=market.trade_date,
                    simulation_run_id=simulation_run_id,
                )
                orders_executed += 1
                record_agent_decision(
                    self.db,
                    agent_name=self.execution_agent.NAME,
                    client_id=client.id,
                    decision_date=market.trade_date,
                    action=f"EXECUTE_{prop.side}_{prop.ticker}",
                    status="SUCCESS",
                    summary=f"Executed {prop.side} {prop.quantity} {prop.ticker} @ ${prop.proposed_price:,.2f}",
                    latency_ms=(time.perf_counter() - t_ex) * 1000.0,
                    simulation_run_id=simulation_run_id,
                )
            except PortfolioSystemError as exc:
                orders_rejected += 1
                exec_failures += 1
                record_agent_decision(
                    self.db,
                    agent_name=self.execution_agent.NAME,
                    client_id=client.id,
                    decision_date=market.trade_date,
                    action=f"EXECUTE_{prop.side}_{prop.ticker}",
                    status="FAILED",
                    summary=str(exc),
                    latency_ms=(time.perf_counter() - t_ex) * 1000.0,
                    simulation_run_id=simulation_run_id,
                )

        # Re-value portfolio after trades
        post_analysis = self.portfolio_analyst.run(
            portfolio=portfolio,
            holdings_by_ticker=holdings_by_ticker,
            asset_map=asset_map,
            prices=market.prices,
            policy=ctx.policy,
            rebalance_threshold=rebalance_threshold,
        )
        curr_val = post_analysis.valuation.total_value
        portfolio.total_value = curr_val
        portfolio.unrealized_pnl = post_analysis.valuation.unrealized_pnl
        if curr_val > portfolio.peak_value:
            portfolio.peak_value = curr_val
        dd = float((portfolio.peak_value - curr_val) / portfolio.peak_value) if portfolio.peak_value > Decimal("0") else 0.0
        portfolio.current_drawdown = dd

        daily_ret = compute_daily_return(prev_value, curr_val)
        new_returns = daily_returns_hist + [daily_ret]
        new_nav = nav_hist + [float(curr_val)]

        if compute_full_risk or orders_proposed > 0:
            risk_metrics = calculate_risk_metrics(
                daily_returns=new_returns,
                nav_series=new_nav,
                asset_weights=list(post_analysis.valuation.asset_weights.values()),
            )
        else:
            risk_metrics = RiskMetrics(
                annualized_volatility=0.0,
                sharpe_ratio=0.0,
                max_drawdown=dd,
                current_drawdown=dd,
                var_95=0.0,
                cvar_95=0.0,
                herfindahl_concentration=0.0,
                diversification_score=0.0,
                beta_to_market=1.0,
            )

        # 8. Monitoring Agent
        self.monitor.check(
            db=self.db,
            ctx=ctx,
            analysis=post_analysis,
            metrics=risk_metrics,
            market=market,
            execution_failures=exec_failures,
            simulation_run_id=simulation_run_id,
        )

        return DailyClientOutcome(
            client_id=client.id,
            total_value=curr_val,
            cash_balance=portfolio.cash_balance,
            daily_return=daily_ret,
            drawdown=dd,
            risk_metrics=risk_metrics,
            class_weights=post_analysis.valuation.class_weights,
            orders_proposed=orders_proposed,
            orders_executed=orders_executed,
            orders_rejected=orders_rejected,
        )

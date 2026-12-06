"""Multi-Agent System: 8 specialized autonomous agents with structured I/O."""

import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from src.compliance.engine import ComplianceEngine, ComplianceVerdict
from src.core.config import settings
from src.database.models import (
    AgentDecision,
    Asset,
    AuditEvent,
    Client,
    Holding,
    InvestmentPolicy,
    MarketPrice,
    Order,
    Portfolio,
    Transaction,
)
from src.execution.engine import ExecutionEngine
from src.financial.calculator import ValuationResult, compute_portfolio_valuation, q_qty, to_decimal
from src.risk.engine import RiskMetrics, RiskValidationResult, calculate_risk_metrics, validate_trade_risk


@dataclass
class MarketSignal:
    trade_date: date
    regime: str
    prices: dict[str, Decimal]
    price_records: dict[str, MarketPrice]
    invalid_tickers: list[str]
    avg_equity_vol: float


@dataclass
class ClientProfileContext:
    client: Client
    policy: InvestmentPolicy
    restricted_set: set[str]


@dataclass
class PortfolioAnalysisResult:
    valuation: ValuationResult
    drift_by_class: dict[str, float]
    max_drift: float
    needs_rebalance: bool


@dataclass
class ProposedOrderSpec:
    ticker: str
    side: str
    quantity: Decimal
    proposed_price: Decimal
    reason: str


def record_agent_decision(
    db: Session,
    agent_name: str,
    decision_date: date,
    action: str,
    status: str,
    summary: str,
    latency_ms: float,
    client_id: Optional[str] = None,
    payload: Optional[dict] = None,
    simulation_run_id: Optional[str] = None,
) -> None:
    db.add(
        AgentDecision(
            agent_name=agent_name,
            client_id=client_id,
            decision_date=decision_date,
            action=action,
            status=status,
            summary=summary,
            payload_json=json.dumps(payload or {}),
            latency_ms=round(latency_ms, 3),
            simulation_run_id=simulation_run_id,
        )
    )


class ClientProfilingAgent:
    """1. Reads client investment profiles, objectives, and policy constraints."""

    NAME = "ClientProfilingAgent"

    def run(self, client: Client) -> ClientProfileContext:
        restricted = set(json.loads(client.policy.restricted_assets or "[]"))
        return ClientProfileContext(
            client=client,
            policy=client.policy,
            restricted_set=restricted,
        )


class MarketIntelligenceAgent:
    """2. Analyses asset prices, returns, volatility, and market regimes."""

    NAME = "MarketIntelligenceAgent"

    def run(
        self,
        trade_date: date,
        price_records: dict[str, MarketPrice],
        asset_map: dict[str, Asset],
    ) -> MarketSignal:
        prices: dict[str, Decimal] = {}
        invalid_tickers: list[str] = []
        vols: list[float] = []
        regimes: list[str] = []

        for ticker, asset in asset_map.items():
            mp = price_records.get(ticker)
            if mp is None or not mp.is_valid or mp.close_price <= Decimal("0"):
                invalid_tickers.append(ticker)
            else:
                prices[ticker] = mp.close_price
                regimes.append(mp.regime)
                if asset.asset_class == "Equity":
                    vols.append(mp.volatility_20d)

        regime = max(set(regimes), key=regimes.count) if regimes else "Normal"
        avg_vol = sum(vols) / len(vols) if vols else 0.0
        return MarketSignal(
            trade_date=trade_date,
            regime=regime,
            prices=prices,
            price_records=price_records,
            invalid_tickers=invalid_tickers,
            avg_equity_vol=avg_vol,
        )


class PortfolioAnalysisAgent:
    """3. Evaluates existing holdings, current allocation, and drift vs policy."""

    NAME = "PortfolioAnalysisAgent"

    def run(
        self,
        portfolio: Portfolio,
        holdings_by_ticker: dict[str, Holding],
        asset_map: dict[str, Asset],
        prices: dict[str, Decimal],
        policy: InvestmentPolicy,
        rebalance_threshold: float,
    ) -> PortfolioAnalysisResult:
        holding_tuples = [
            (
                t,
                h.quantity,
                h.avg_cost,
                asset_map[t].asset_class if t in asset_map else "Equity",
            )
            for t, h in holdings_by_ticker.items()
        ]
        valuation = compute_portfolio_valuation(portfolio.cash_balance, holding_tuples, prices)

        targets = {
            "Equity": policy.target_equity_pct,
            "Bonds": policy.target_bonds_pct,
            "Gold": policy.target_gold_pct,
            "Cash": policy.target_cash_pct,
        }
        drift_by_class = {
            cls: valuation.class_weights.get(cls, 0.0) - tgt
            for cls, tgt in targets.items()
        }
        max_drift = max(abs(d) for d in drift_by_class.values()) if drift_by_class else 0.0
        needs_rebalance = max_drift >= rebalance_threshold

        return PortfolioAnalysisResult(
            valuation=valuation,
            drift_by_class=drift_by_class,
            max_drift=max_drift,
            needs_rebalance=needs_rebalance,
        )


class AssetAllocationAgent:
    """4. Calculates target allocations and generates rebalancing order proposals."""

    NAME = "AssetAllocationAgent"

    def run(
        self,
        ctx: ClientProfileContext,
        analysis: PortfolioAnalysisResult,
        market: MarketSignal,
        holdings_by_ticker: dict[str, Holding],
        asset_map: dict[str, Asset],
    ) -> list[ProposedOrderSpec]:
        if not analysis.needs_rebalance:
            return []

        total_val = analysis.valuation.total_value
        if total_val <= Decimal("0"):
            return []

        policy = ctx.policy
        # Tactical regime adjustment (bounded by policy caps)
        eq_target = policy.target_equity_pct
        bond_target = policy.target_bonds_pct
        gold_target = policy.target_gold_pct
        if market.regime in ("Crash", "HighVolatility"):
            shift = min(0.05, eq_target * 0.15)
            eq_target = max(0.0, eq_target - shift)
            bond_target = bond_target + shift * 0.7
            gold_target = gold_target + shift * 0.3

        class_targets = {"Equity": eq_target, "Bonds": bond_target, "Gold": gold_target}

        # Group eligible assets per class
        eligible_by_class: dict[str, list[Asset]] = {"Equity": [], "Bonds": [], "Gold": []}
        for ticker, asset in asset_map.items():
            if asset.asset_class not in eligible_by_class:
                continue
            if ticker in ctx.restricted_set or asset.sector in ctx.restricted_set:
                continue
            if ctx.client.risk_profile == "Conservative" and asset.risk_tier == "High":
                continue
            if ticker not in market.prices:
                continue
            eligible_by_class[asset.asset_class].append(asset)

        proposals: list[ProposedOrderSpec] = []
        min_trade_val = max(Decimal("250"), total_val * Decimal("0.0025"))

        # First generate SELL orders to free cash, then BUY orders
        sell_proposals: list[ProposedOrderSpec] = []
        buy_proposals: list[ProposedOrderSpec] = []

        for cls_name, cls_target_wt in class_targets.items():
            assets = eligible_by_class[cls_name]
            if not assets:
                continue
            per_asset_wt = min(cls_target_wt / len(assets), policy.max_single_asset_pct * 0.95)
            for asset in assets:
                price = market.prices[asset.ticker]
                target_val = total_val * to_decimal(per_asset_wt)
                curr_qty = holdings_by_ticker[asset.ticker].quantity if asset.ticker in holdings_by_ticker else Decimal("0")
                curr_val = curr_qty * price
                delta_val = target_val - curr_val

                if abs(delta_val) < min_trade_val:
                    continue

                if delta_val < Decimal("0") and curr_qty > Decimal("0"):
                    sell_qty = min(curr_qty, q_qty(abs(delta_val) / price))
                    if sell_qty > Decimal("0"):
                        sell_proposals.append(
                            ProposedOrderSpec(
                                ticker=asset.ticker,
                                side="SELL",
                                quantity=sell_qty,
                                proposed_price=price,
                                reason=f"Rebalance {cls_name} overweight ({market.regime} regime)",
                            )
                        )
                elif delta_val > Decimal("0"):
                    buy_qty = q_qty(delta_val / price)
                    if buy_qty > Decimal("0"):
                        buy_proposals.append(
                            ProposedOrderSpec(
                                ticker=asset.ticker,
                                side="BUY",
                                quantity=buy_qty,
                                proposed_price=price,
                                reason=f"Rebalance {cls_name} underweight ({market.regime} regime)",
                            )
                        )

        proposals.extend(sell_proposals)
        proposals.extend(buy_proposals)
        return proposals


class RiskManagementAgent:
    """5. Evaluates portfolio risk metrics and validates proposed trades."""

    NAME = "RiskManagementAgent"

    def evaluate_and_validate(
        self,
        daily_returns: list[float],
        nav_series: list[float],
        analysis: PortfolioAnalysisResult,
        proposal: ProposedOrderSpec,
        policy: InvestmentPolicy,
        market: MarketSignal,
    ) -> tuple[RiskMetrics, RiskValidationResult]:
        metrics = calculate_risk_metrics(
            daily_returns=daily_returns,
            nav_series=nav_series,
            asset_weights=list(analysis.valuation.asset_weights.values()),
        )
        mp = market.price_records.get(proposal.ticker)
        asset_vol = mp.volatility_20d if mp else 0.15

        total_val = float(analysis.valuation.total_value)
        trade_val = float(proposal.quantity * proposal.proposed_price)
        eq_wt = analysis.valuation.class_weights.get("Equity", 0.0)
        if total_val > 0 and proposal.side == "BUY":
            eq_wt += trade_val / total_val

        verdict = validate_trade_risk(
            side=proposal.side,
            post_trade_equity_weight=eq_wt,
            asset_volatility_20d=asset_vol,
            portfolio_volatility=metrics.annualized_volatility,
            max_volatility_pct=policy.max_volatility_pct,
            current_drawdown=metrics.current_drawdown,
            max_drawdown_pct=policy.max_drawdown_pct,
        )
        return metrics, verdict


class ComplianceAgent:
    """6. Independently validates proposed trades via the deterministic ComplianceEngine."""

    NAME = "ComplianceAgent"

    def __init__(self, db: Session):
        self.engine = ComplianceEngine(db)

    def validate(
        self,
        order: Order,
        ctx: ClientProfileContext,
        portfolio: Portfolio,
        holdings_by_ticker: dict[str, Holding],
        asset_map: dict[str, Asset],
        market: MarketSignal,
        simulation_run_id: Optional[str] = None,
    ) -> ComplianceVerdict:
        return self.engine.validate_and_record(
            order=order,
            client=ctx.client,
            policy=ctx.policy,
            portfolio=portfolio,
            asset=asset_map.get(order.ticker),
            market_price=market.price_records.get(order.ticker),
            holdings_by_ticker=holdings_by_ticker,
            asset_map=asset_map,
            current_prices=market.prices,
            trade_date=market.trade_date,
            simulation_run_id=simulation_run_id,
        )


class ExecutionAgent:
    """7. Executes only risk- and compliance-approved orders."""

    NAME = "ExecutionAgent"

    def __init__(self, db: Session):
        self.engine = ExecutionEngine(db)

    def execute(
        self,
        order: Order,
        portfolio: Portfolio,
        holdings_by_ticker: dict[str, Holding],
        execution_price: Decimal,
        trade_date: date,
        simulation_run_id: Optional[str] = None,
    ) -> Transaction:
        return self.engine.execute_order(
            order=order,
            portfolio=portfolio,
            holdings_by_ticker=holdings_by_ticker,
            execution_price=execution_price,
            trade_date=trade_date,
            simulation_run_id=simulation_run_id,
        )


class MonitoringAgent:
    """8. Detects portfolio drift, drawdown breaches, invalid prices, and execution failures."""

    NAME = "MonitoringAgent"

    def check(
        self,
        db: Session,
        ctx: ClientProfileContext,
        analysis: PortfolioAnalysisResult,
        metrics: RiskMetrics,
        market: MarketSignal,
        execution_failures: int,
        simulation_run_id: Optional[str] = None,
    ) -> list[str]:
        alerts: list[str] = []
        if market.invalid_tickers:
            alerts.append(f"Invalid/missing market prices: {','.join(market.invalid_tickers)}")
        if metrics.current_drawdown > ctx.policy.max_drawdown_pct:
            alerts.append(
                f"Drawdown alert: {metrics.current_drawdown:.2%} > policy max {ctx.policy.max_drawdown_pct:.2%}"
            )
        if analysis.max_drift > ctx.policy.rebalance_threshold_pct * 1.5:
            alerts.append(f"High allocation drift: {analysis.max_drift:.2%}")
        if execution_failures > 0:
            alerts.append(f"Execution failures detected: {execution_failures}")

        if alerts:
            db.add(
                AuditEvent(
                    event_type="MONITORING_ALERT",
                    client_id=ctx.client.id,
                    actor=self.NAME,
                    severity="WARN",
                    details_json=json.dumps({"alerts": alerts}),
                    simulation_run_id=simulation_run_id,
                )
            )
        return alerts

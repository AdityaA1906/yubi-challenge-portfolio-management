"""Pydantic schemas for API requests, responses, and inter-agent communication."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional
from pydantic import BaseModel, Field


class PolicyOut(BaseModel):
    target_equity_pct: float
    target_bonds_pct: float
    target_gold_pct: float
    target_cash_pct: float
    max_single_asset_pct: float
    max_equity_pct: float
    min_cash_pct: float
    max_drawdown_pct: float
    max_volatility_pct: float
    rebalance_threshold_pct: float
    restricted_assets: list[str]
    liquidity_requirement_pct: float


class HoldingOut(BaseModel):
    ticker: str
    name: str
    asset_class: str
    quantity: float
    avg_cost: float
    market_price: float
    market_value: float
    unrealized_pnl: float
    weight_pct: float


class ClientSummaryOut(BaseModel):
    id: str
    name: str
    email: str
    risk_profile: str
    initial_capital: float
    current_value: float
    cash_balance: float
    total_return_pct: float
    current_drawdown_pct: float
    investment_horizon_years: int
    investment_objective: str


class ClientDetailOut(ClientSummaryOut):
    realized_pnl: float
    unrealized_pnl: float
    policy: PolicyOut
    holdings: list[HoldingOut]
    allocation: dict[str, float]


class TransactionOut(BaseModel):
    id: str
    order_id: str
    client_id: str
    ticker: str
    side: str
    quantity: float
    executed_price: float
    gross_amount: float
    transaction_cost: float
    slippage_cost: float
    net_cash_impact: float
    realized_pnl: float
    trade_date: date
    executed_at: datetime


class ComplianceCheckOut(BaseModel):
    id: int
    order_id: str
    client_id: str
    ticker: Optional[str] = None
    side: Optional[str] = None
    order_status: Optional[str] = None
    check_date: date
    passed: bool
    rules_evaluated: list[str]
    violated_rules: list[str]
    reason: str
    checked_at: datetime


class AgentDecisionOut(BaseModel):
    id: int
    agent_name: str
    client_id: Optional[str]
    decision_date: date
    action: str
    status: str
    summary: str
    latency_ms: float
    created_at: datetime


class AuditEventOut(BaseModel):
    id: int
    event_type: str
    client_id: Optional[str]
    order_id: Optional[str]
    actor: str
    severity: str
    details: dict[str, Any]
    created_at: datetime


class PortfolioSnapshotOut(BaseModel):
    snapshot_date: date
    total_value: float
    cash_balance: float
    daily_return: float
    cumulative_return: float
    drawdown: float
    volatility_annualized: float
    var_95: float
    equity_pct: float
    bonds_pct: float
    gold_pct: float
    cash_pct: float


class RiskAnalyticsOut(BaseModel):
    client_id: str
    annualized_volatility: float
    sharpe_ratio: float
    max_drawdown: float
    current_drawdown: float
    var_95: float
    cvar_95: float
    herfindahl_concentration: float
    diversification_score: float
    beta_to_market: float


class DashboardSummaryOut(BaseModel):
    total_aum: float
    total_initial_capital: float
    aggregate_return_pct: float
    total_clients: int
    total_executed_trades: int
    rejected_orders: int
    compliance_breaches: int
    avg_sharpe_ratio: float
    avg_max_drawdown_pct: float
    latest_simulation_id: Optional[str]
    latest_simulation_status: Optional[str]
    allocation_summary: dict[str, float]
    risk_profile_distribution: dict[str, int]


class SimulationRequest(BaseModel):
    seed: int = Field(default=42, ge=1, le=999999)
    total_days: int = Field(default=504, ge=30, le=756)
    rebalance_threshold: float = Field(default=0.05, ge=0.01, le=0.25)
    include_stress_scenarios: bool = Field(default=True)


class SimulationRunOut(BaseModel):
    id: str
    status: str
    seed: int
    total_days: int
    days_processed: int
    rebalance_threshold: float
    total_clients: int
    total_orders: int
    executed_trades: int
    rejected_orders: int
    compliance_breaches: int
    runtime_seconds: float
    avg_client_ms: float
    summary: dict[str, Any]
    started_at: datetime
    completed_at: Optional[datetime]

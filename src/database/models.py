"""SQLAlchemy ORM models for the Autonomous Portfolio Management System."""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Client(Base):
    __tablename__ = "clients"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    risk_profile: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    initial_capital: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    investment_horizon_years: Mapped[int] = mapped_column(Integer, nullable=False)
    investment_objective: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    policy: Mapped["InvestmentPolicy"] = relationship(back_populates="client", uselist=False, cascade="all, delete-orphan")
    portfolio: Mapped["Portfolio"] = relationship(back_populates="client", uselist=False, cascade="all, delete-orphan")


class InvestmentPolicy(Base):
    __tablename__ = "investment_policies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), unique=True, nullable=False)
    target_equity_pct: Mapped[float] = mapped_column(Float, nullable=False)
    target_bonds_pct: Mapped[float] = mapped_column(Float, nullable=False)
    target_gold_pct: Mapped[float] = mapped_column(Float, nullable=False)
    target_cash_pct: Mapped[float] = mapped_column(Float, nullable=False)
    max_single_asset_pct: Mapped[float] = mapped_column(Float, nullable=False)
    max_equity_pct: Mapped[float] = mapped_column(Float, nullable=False)
    min_cash_pct: Mapped[float] = mapped_column(Float, nullable=False)
    max_drawdown_pct: Mapped[float] = mapped_column(Float, nullable=False)
    max_volatility_pct: Mapped[float] = mapped_column(Float, nullable=False)
    rebalance_threshold_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.05)
    restricted_assets: Mapped[str] = mapped_column(Text, nullable=False, default="[]")  # JSON list of tickers/sectors
    liquidity_requirement_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.02)

    client: Mapped["Client"] = relationship(back_populates="policy")


class Asset(Base):
    __tablename__ = "assets"

    ticker: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # Equity, Bonds, Gold, Cash
    sector: Mapped[str] = mapped_column(String(64), nullable=False)
    risk_tier: Mapped[str] = mapped_column(String(32), nullable=False)  # Low, Medium, High
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class MarketPrice(Base):
    __tablename__ = "market_prices"
    __table_args__ = (
        UniqueConstraint("ticker", "price_date", name="uq_market_price_ticker_date"),
        Index("ix_market_prices_date", "price_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker: Mapped[str] = mapped_column(ForeignKey("assets.ticker", ondelete="CASCADE"), nullable=False, index=True)
    price_date: Mapped[date] = mapped_column(Date, nullable=False)
    close_price: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    daily_return: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    volatility_20d: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    regime: Mapped[str] = mapped_column(String(32), nullable=False, default="Normal")
    is_valid: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Portfolio(Base):
    __tablename__ = "portfolios"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), unique=True, nullable=False)
    cash_balance: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    total_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    realized_pnl: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    unrealized_pnl: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    peak_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    current_drawdown: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    client: Mapped["Client"] = relationship(back_populates="portfolio")
    holdings: Mapped[list["Holding"]] = relationship(back_populates="portfolio", cascade="all, delete-orphan")


class Holding(Base):
    __tablename__ = "holdings"
    __table_args__ = (
        UniqueConstraint("portfolio_id", "ticker", name="uq_holding_portfolio_ticker"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    portfolio_id: Mapped[str] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"), nullable=False, index=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True)
    ticker: Mapped[str] = mapped_column(ForeignKey("assets.ticker"), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal("0"))
    avg_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal("0"))
    market_price: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal("0"))
    market_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    unrealized_pnl: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))

    portfolio: Mapped["Portfolio"] = relationship(back_populates="holdings")


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("ix_orders_client_date", "client_id", "trade_date"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True)
    ticker: Mapped[str] = mapped_column(ForeignKey("assets.ticker"), nullable=False)
    side: Mapped[str] = mapped_column(String(10), nullable=False)  # BUY or SELL
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    proposed_price: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)  # PROPOSED, APPROVED, REJECTED, EXECUTED, FAILED
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    simulation_run_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        Index("ix_transactions_client_date", "client_id", "trade_date"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), unique=True, nullable=False)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True)
    ticker: Mapped[str] = mapped_column(ForeignKey("assets.ticker"), nullable=False)
    side: Mapped[str] = mapped_column(String(10), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    executed_price: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    transaction_cost: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    slippage_cost: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    net_cash_impact: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    realized_pnl: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    trade_date: Mapped[date] = mapped_column(Date, nullable=False)
    simulation_run_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AgentDecision(Base):
    __tablename__ = "agent_decisions"
    __table_args__ = (
        Index("ix_agent_decisions_agent_date", "agent_name", "decision_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agent_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    client_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    decision_date: Mapped[date] = mapped_column(Date, nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)  # SUCCESS, WARNING, REJECTED, FAILED
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    simulation_run_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ComplianceCheck(Base):
    __tablename__ = "compliance_checks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), nullable=False, index=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True)
    check_date: Mapped[date] = mapped_column(Date, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False, index=True)
    rules_evaluated: Mapped[str] = mapped_column(Text, nullable=False)  # JSON list
    violated_rules: Mapped[str] = mapped_column(Text, nullable=False, default="[]")  # JSON list
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    simulation_run_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    client_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    order_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="INFO")  # INFO, WARN, CRITICAL
    details_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    simulation_run_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PortfolioSnapshot(Base):
    __tablename__ = "portfolio_snapshots"
    __table_args__ = (
        UniqueConstraint("client_id", "snapshot_date", "simulation_run_id", name="uq_snapshot_client_date_run"),
        Index("ix_snapshots_client_date", "client_id", "snapshot_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), nullable=False)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    total_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    cash_balance: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    daily_return: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    cumulative_return: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    drawdown: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    volatility_annualized: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    var_95: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    equity_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    bonds_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    gold_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    cash_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    simulation_run_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)


class SimulationRun(Base):
    __tablename__ = "simulation_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)  # RUNNING, COMPLETED, FAILED
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    total_days: Mapped[int] = mapped_column(Integer, nullable=False)
    days_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rebalance_threshold: Mapped[float] = mapped_column(Float, nullable=False)
    total_clients: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    total_orders: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    executed_trades: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_orders: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    compliance_breaches: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    runtime_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    avg_client_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    summary_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

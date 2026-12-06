"""Repository layer providing clean data-access separation and client isolation."""

import json
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session, joinedload

from src.database.models import (
    AgentDecision,
    Asset,
    AuditEvent,
    Client,
    ComplianceCheck,
    Holding,
    InvestmentPolicy,
    MarketPrice,
    Order,
    Portfolio,
    PortfolioSnapshot,
    SimulationRun,
    Transaction,
)


class PortfolioRepository:
    """Data access repository with strict client-scoped queries."""

    def __init__(self, db: Session):
        self.db = db

    # --- Clients & Policies ---
    def get_all_clients(self, search: Optional[str] = None, risk_profile: Optional[str] = None) -> list[Client]:
        stmt = (
            select(Client)
            .options(joinedload(Client.policy), joinedload(Client.portfolio))
            .order_by(Client.id)
        )
        if risk_profile and risk_profile != "ALL":
            stmt = stmt.where(Client.risk_profile == risk_profile)
        if search:
            like = f"%{search}%"
            stmt = stmt.where((Client.name.ilike(like)) | (Client.id.ilike(like)) | (Client.email.ilike(like)))
        return list(self.db.scalars(stmt).unique().all())

    def get_client(self, client_id: str) -> Optional[Client]:
        stmt = (
            select(Client)
            .options(
                joinedload(Client.policy),
                joinedload(Client.portfolio).joinedload(Portfolio.holdings),
            )
            .where(Client.id == client_id)
        )
        return self.db.scalars(stmt).unique().first()

    # --- Assets & Market Prices ---
    def get_active_assets(self) -> list[Asset]:
        return list(self.db.scalars(select(Asset).where(Asset.is_active.is_(True)).order_by(Asset.ticker)).all())

    def get_asset_map(self) -> dict[str, Asset]:
        return {a.ticker: a for a in self.get_active_assets()}

    def get_prices_on_date(self, price_date: date) -> dict[str, MarketPrice]:
        stmt = select(MarketPrice).where(MarketPrice.price_date == price_date)
        return {mp.ticker: mp for mp in self.db.scalars(stmt).all()}

    def get_price_history(self, end_date: date, limit_days: int = 60) -> list[MarketPrice]:
        stmt = (
            select(MarketPrice)
            .where(MarketPrice.price_date <= end_date)
            .order_by(desc(MarketPrice.price_date))
            .limit(limit_days * 15)
        )
        return list(self.db.scalars(stmt).all())

    def get_all_trading_dates(self) -> list[date]:
        stmt = select(MarketPrice.price_date).distinct().order_by(MarketPrice.price_date)
        return list(self.db.scalars(stmt).all())

    # --- Holdings & Orders ---
    def get_client_holdings(self, client_id: str) -> list[Holding]:
        stmt = select(Holding).where(Holding.client_id == client_id).order_by(Holding.ticker)
        return list(self.db.scalars(stmt).all())

    def get_order_by_idempotency_key(self, key: str) -> Optional[Order]:
        return self.db.scalars(select(Order).where(Order.idempotency_key == key)).first()

    def get_client_transactions(self, client_id: str, limit: int = 200) -> list[Transaction]:
        stmt = (
            select(Transaction)
            .where(Transaction.client_id == client_id)
            .order_by(desc(Transaction.trade_date), desc(Transaction.executed_at))
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

    def get_client_snapshots(self, client_id: str, simulation_run_id: Optional[str] = None) -> list[PortfolioSnapshot]:
        stmt = select(PortfolioSnapshot).where(PortfolioSnapshot.client_id == client_id)
        if simulation_run_id:
            stmt = stmt.where(PortfolioSnapshot.simulation_run_id == simulation_run_id)
        stmt = stmt.order_by(PortfolioSnapshot.snapshot_date)
        return list(self.db.scalars(stmt).all())

    # --- Compliance, Agents & Audit ---
    def get_compliance_checks(
        self, client_id: Optional[str] = None, passed: Optional[bool] = None, limit: int = 200
    ) -> list[tuple[ComplianceCheck, Order]]:
        stmt = (
            select(ComplianceCheck, Order)
            .join(Order, ComplianceCheck.order_id == Order.id)
            .order_by(desc(ComplianceCheck.checked_at), desc(ComplianceCheck.id))
            .limit(limit)
        )
        if client_id:
            stmt = stmt.where(ComplianceCheck.client_id == client_id)
        if passed is not None:
            stmt = stmt.where(ComplianceCheck.passed == passed)
        return list(self.db.execute(stmt).all())

    def get_agent_decisions(
        self, agent_name: Optional[str] = None, client_id: Optional[str] = None, limit: int = 200
    ) -> list[AgentDecision]:
        stmt = select(AgentDecision).order_by(desc(AgentDecision.id)).limit(limit)
        if agent_name and agent_name != "ALL":
            stmt = stmt.where(AgentDecision.agent_name == agent_name)
        if client_id:
            stmt = stmt.where(AgentDecision.client_id == client_id)
        return list(self.db.scalars(stmt).all())

    def get_audit_events(self, event_type: Optional[str] = None, limit: int = 200) -> list[AuditEvent]:
        stmt = select(AuditEvent).order_by(desc(AuditEvent.id)).limit(limit)
        if event_type and event_type != "ALL":
            stmt = stmt.where(AuditEvent.event_type == event_type)
        return list(self.db.scalars(stmt).all())

    def log_audit_event(
        self,
        event_type: str,
        actor: str,
        severity: str = "INFO",
        client_id: Optional[str] = None,
        order_id: Optional[str] = None,
        details: Optional[dict] = None,
        simulation_run_id: Optional[str] = None,
    ) -> AuditEvent:
        ev = AuditEvent(
            event_type=event_type,
            actor=actor,
            severity=severity,
            client_id=client_id,
            order_id=order_id,
            details_json=json.dumps(details or {}),
            simulation_run_id=simulation_run_id,
        )
        self.db.add(ev)
        return ev

    # --- Simulation Runs ---
    def get_latest_simulation(self) -> Optional[SimulationRun]:
        return self.db.scalars(select(SimulationRun).order_by(desc(SimulationRun.started_at))).first()

    def get_all_simulations(self, limit: int = 20) -> list[SimulationRun]:
        return list(self.db.scalars(select(SimulationRun).order_by(desc(SimulationRun.started_at)).limit(limit)).all())

    def get_simulation(self, run_id: str) -> Optional[SimulationRun]:
        return self.db.scalars(select(SimulationRun).where(SimulationRun.id == run_id)).first()

    # --- Aggregates ---
    def get_trade_counts(self) -> tuple[int, int, int]:
        executed = self.db.scalar(select(func.count(Transaction.id))) or 0
        rejected = self.db.scalar(select(func.count(Order.id)).where(Order.status == "REJECTED")) or 0
        # Compliance breach = an executed transaction whose order does not have a passing compliance check
        # or a transaction on a restricted asset / negative cash.
        breaches = (
            self.db.scalar(
                select(func.count(Transaction.id))
                .join(Order, Transaction.order_id == Order.id)
                .outerjoin(ComplianceCheck, Order.id == ComplianceCheck.order_id)
                .where((ComplianceCheck.id.is_(None)) | (ComplianceCheck.passed.is_(False)))
            )
            or 0
        )
        return int(executed), int(rejected), int(breaches)

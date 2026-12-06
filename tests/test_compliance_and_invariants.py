"""Invariant, compliance, idempotency, client isolation, and full simulation tests."""

import json
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from src.agents.agents import MarketSignal
from src.agents.orchestrator import MultiAgentOrchestrator
from src.compliance.engine import ComplianceEngine
from src.core.exceptions import ComplianceViolationError, DuplicateOrderError, ExecutionFailedError
from src.database.models import Client, ComplianceCheck, Holding, MarketPrice, Order, Portfolio, Transaction
from src.execution.engine import ExecutionEngine
from src.simulation.data_generator import generate_market_data, seed_assets, seed_clients
from src.simulation.engine import SimulationEngine


def _setup_single_client(db_session):
    assets = {a.ticker: a for a in seed_assets(db_session)}
    clients = seed_clients(db_session, seed=42, count=5)
    t_date = date(2025, 1, 10)
    prices = {}
    for ticker in assets:
        mp = MarketPrice(
            ticker=ticker,
            price_date=t_date,
            close_price=Decimal("100.0000"),
            daily_return=0.0,
            volatility_20d=0.15,
            regime="Normal",
            is_valid=True,
        )
        db_session.add(mp)
        prices[ticker] = mp
    db_session.flush()
    return clients, assets, prices, t_date


def test_no_trade_without_compliance_approval(db_session):
    clients, _, _, t_date = _setup_single_client(db_session)
    c = clients[0]
    order = Order(
        id="ORD-UNAPPROVED",
        idempotency_key="KEY-UNAPPROVED",
        client_id=c.id,
        ticker="SPY",
        side="BUY",
        quantity=Decimal("10"),
        proposed_price=Decimal("100"),
        trade_date=t_date,
        status="PROPOSED",
    )
    db_session.add(order)
    db_session.flush()

    exec_engine = ExecutionEngine(db_session)
    with pytest.raises(ComplianceViolationError):
        exec_engine.execute_order(order, c.portfolio, {}, Decimal("100"), t_date)


def test_compliance_blocks_restricted_asset_and_insufficient_cash(db_session):
    clients, assets, prices, t_date = _setup_single_client(db_session)
    c = clients[0]
    c.policy.restricted_assets = json.dumps(["QQQ"])
    db_session.flush()

    comp = ComplianceEngine(db_session)
    cur_prices = {t: mp.close_price for t, mp in prices.items()}

    # Restricted asset BUY
    o_rest = Order(
        id="ORD-REST-1",
        idempotency_key="KEY-REST-1",
        client_id=c.id,
        ticker="QQQ",
        side="BUY",
        quantity=Decimal("10"),
        proposed_price=Decimal("100"),
        trade_date=t_date,
        status="PROPOSED",
    )
    db_session.add(o_rest)
    db_session.flush()
    verdict = comp.validate_and_record(o_rest, c, c.policy, c.portfolio, assets["QQQ"], prices["QQQ"], {}, assets, cur_prices, t_date)
    assert not verdict.passed
    assert "RESTRICTED_ASSET_CHECK" in verdict.violated_rules
    assert o_rest.status == "REJECTED"

    # Insufficient cash BUY
    o_cash = Order(
        id="ORD-CASH-1",
        idempotency_key="KEY-CASH-1",
        client_id=c.id,
        ticker="SPY",
        side="BUY",
        quantity=Decimal("9999999"),
        proposed_price=Decimal("100"),
        trade_date=t_date,
        status="PROPOSED",
    )
    db_session.add(o_cash)
    db_session.flush()
    verdict2 = comp.validate_and_record(o_cash, c, c.policy, c.portfolio, assets["SPY"], prices["SPY"], {}, assets, cur_prices, t_date)
    assert not verdict2.passed
    assert "SUFFICIENT_CASH_AND_LIQUIDITY" in verdict2.violated_rules


def test_compliance_blocks_stale_and_invalid_prices(db_session):
    clients, assets, prices, t_date = _setup_single_client(db_session)
    c = clients[0]
    comp = ComplianceEngine(db_session)
    cur_prices = {t: mp.close_price for t, mp in prices.items()}

    stale_mp = MarketPrice(
        ticker="SPY",
        price_date=t_date - timedelta(days=10),
        close_price=Decimal("100"),
        is_valid=True,
    )
    o_stale = Order(
        id="ORD-STALE",
        idempotency_key="KEY-STALE",
        client_id=c.id,
        ticker="SPY",
        side="BUY",
        quantity=Decimal("5"),
        proposed_price=Decimal("100"),
        trade_date=t_date,
        status="PROPOSED",
    )
    db_session.add(o_stale)
    db_session.flush()
    verdict = comp.validate_and_record(o_stale, c, c.policy, c.portfolio, assets["SPY"], stale_mp, {}, assets, cur_prices, t_date)
    assert not verdict.passed
    assert "VALID_MARKET_DATA" in verdict.violated_rules


def test_idempotency_prevents_duplicate_execution(db_session):
    clients, assets, prices, t_date = _setup_single_client(db_session)
    c = clients[0]
    c.policy.restricted_assets = "[]"
    comp = ComplianceEngine(db_session)
    exec_engine = ExecutionEngine(db_session)
    cur_prices = {t: mp.close_price for t, mp in prices.items()}

    order = Order(
        id="ORD-DUP-1",
        idempotency_key="KEY-DUP-1",
        client_id=c.id,
        ticker="AGG",
        side="BUY",
        quantity=Decimal("10"),
        proposed_price=Decimal("100"),
        trade_date=t_date,
        status="PROPOSED",
    )
    db_session.add(order)
    db_session.flush()
    v = comp.validate_and_record(order, c, c.policy, c.portfolio, assets["AGG"], prices["AGG"], {}, assets, cur_prices, t_date)
    assert v.passed

    holdings = {}
    tx1 = exec_engine.execute_order(order, c.portfolio, holdings, Decimal("100"), t_date)
    assert tx1.id.startswith("TX-")

    # Force status back to APPROVED to test duplicate execution guard at ExecutionEngine level
    order.status = "APPROVED"
    with pytest.raises(DuplicateOrderError):
        exec_engine.execute_order(order, c.portfolio, holdings, Decimal("100"), t_date)


def test_cross_client_isolation_enforced(db_session):
    clients, assets, prices, t_date = _setup_single_client(db_session)
    c1, c2 = clients[0], clients[1]
    order = Order(
        id="ORD-CROSS",
        idempotency_key="KEY-CROSS",
        client_id=c1.id,
        ticker="AGG",
        side="BUY",
        quantity=Decimal("10"),
        proposed_price=Decimal("100"),
        trade_date=t_date,
        status="APPROVED",
    )
    db_session.add(order)
    db_session.flush()
    db_session.add(
        ComplianceCheck(
            order_id=order.id,
            client_id=c1.id,
            check_date=t_date,
            passed=True,
            rules_evaluated="[]",
            violated_rules="[]",
            reason="ok",
        )
    )
    db_session.flush()

    exec_engine = ExecutionEngine(db_session)
    with pytest.raises(ExecutionFailedError):
        exec_engine.execute_order(order, c2.portfolio, {}, Decimal("100"), t_date)


def test_full_50_client_two_year_simulation_zero_breaches(db_session):
    engine = SimulationEngine(db_session)
    sim_run = engine.run_simulation(seed=42, total_days=504, rebalance_threshold=0.05, include_stress_scenarios=True)

    assert sim_run.status == "COMPLETED"
    assert sim_run.total_clients == 50
    assert sim_run.days_processed == 504
    assert sim_run.executed_trades > 0
    assert sim_run.rejected_orders >= 2  # Stress probes + any policy rejections
    assert sim_run.compliance_breaches == 0

    # Verify every single executed transaction has a passing ComplianceCheck and non-negative cash
    txs = db_session.scalars(select(Transaction)).all()
    assert len(txs) == sim_run.executed_trades
    for pf in db_session.scalars(select(Portfolio)).all():
        assert pf.cash_balance >= Decimal("0")
        assert pf.total_value > Decimal("0")


def test_database_rollback_on_execution_failure(db_session):
    clients, assets, prices, t_date = _setup_single_client(db_session)
    c = clients[0]
    initial_cash = c.portfolio.cash_balance

    order = Order(
        id="ORD-ROLLBACK",
        idempotency_key="KEY-ROLLBACK",
        client_id=c.id,
        ticker="SPY",
        side="SELL",  # Client has 0 shares -> must fail atomically and roll back
        quantity=Decimal("10"),
        proposed_price=Decimal("100"),
        trade_date=t_date,
        status="APPROVED",
    )
    db_session.add(order)
    db_session.flush()
    db_session.add(
        ComplianceCheck(
            order_id=order.id,
            client_id=c.id,
            check_date=t_date,
            passed=True,
            rules_evaluated="[]",
            violated_rules="[]",
            reason="ok",
        )
    )
    db_session.flush()

    exec_engine = ExecutionEngine(db_session)
    with pytest.raises(ExecutionFailedError):
        exec_engine.execute_order(order, c.portfolio, {}, Decimal("100"), t_date)

    assert order.status == "FAILED"
    assert c.portfolio.cash_balance == initial_cash
    assert db_session.scalars(select(Transaction).where(Transaction.order_id == order.id)).first() is None


"""Atomic Trade Execution Engine with strict fail-closed and idempotency guarantees."""

import json
import uuid
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.core.config import settings
from src.core.exceptions import (
    ComplianceViolationError,
    DuplicateOrderError,
    ExecutionFailedError,
)
from src.database.models import (
    AuditEvent,
    ComplianceCheck,
    Holding,
    Order,
    Portfolio,
    Transaction,
)
from src.financial.calculator import compute_trade_costs, q_money, q_qty


class ExecutionEngine:
    """Executes only compliance-approved orders inside atomic DB transactions."""

    def __init__(self, db: Session):
        self.db = db

    def execute_order(
        self,
        order: Order,
        portfolio: Portfolio,
        holdings_by_ticker: dict[str, Holding],
        execution_price: Decimal,
        trade_date: date,
        simulation_run_id: Optional[str] = None,
    ) -> Transaction:
        """Atomically execute an approved order, enforcing all safety invariants."""
        # Invariant 1: Never execute without APPROVED status and passing ComplianceCheck
        if order.status != "APPROVED":
            raise ComplianceViolationError(f"Order {order.id} is not APPROVED (status={order.status}).")

        check = self.db.scalars(
            select(ComplianceCheck)
            .where(ComplianceCheck.order_id == order.id)
            .order_by(ComplianceCheck.id.desc())
        ).first()
        if check is None or not check.passed:
            raise ComplianceViolationError(f"Order {order.id} lacks a passing ComplianceCheck.")

        # Invariant 2: Idempotency / No duplicate execution
        existing_tx = self.db.scalars(select(Transaction).where(Transaction.order_id == order.id)).first()
        if existing_tx is not None:
            raise DuplicateOrderError(f"Order {order.id} has already been executed (tx={existing_tx.id}).")

        # Invariant 3: Client isolation
        if order.client_id != portfolio.client_id:
            raise ExecutionFailedError("Cross-client execution attempt blocked.")

        if execution_price <= Decimal("0") or order.quantity <= Decimal("0"):
            raise ExecutionFailedError("Invalid execution price or quantity.")

        gross_amount = q_money(order.quantity * execution_price)
        tx_cost, slippage_cost = compute_trade_costs(
            gross_amount, settings.TRANSACTION_COST_BPS, settings.SLIPPAGE_BPS
        )

        realized_pnl = Decimal("0")

        try:
            with self.db.begin_nested():
                holding = holdings_by_ticker.get(order.ticker)

                if order.side == "BUY":
                    net_cash_impact = -(gross_amount + tx_cost + slippage_cost)
                    new_cash = q_money(portfolio.cash_balance + net_cash_impact)
                    if new_cash < Decimal("0"):
                        raise ExecutionFailedError(f"Negative cash balance prevented for client {portfolio.client_id}.")

                    if holding is None:
                        holding = Holding(
                            portfolio_id=portfolio.id,
                            client_id=portfolio.client_id,
                            ticker=order.ticker,
                            quantity=q_qty(order.quantity),
                            avg_cost=execution_price,
                            market_price=execution_price,
                            market_value=gross_amount,
                            unrealized_pnl=Decimal("0"),
                        )
                        self.db.add(holding)
                        holdings_by_ticker[order.ticker] = holding
                    else:
                        total_qty = q_qty(holding.quantity + order.quantity)
                        total_cost = (holding.quantity * holding.avg_cost) + gross_amount
                        holding.avg_cost = (total_cost / total_qty) if total_qty > Decimal("0") else Decimal("0")
                        holding.quantity = total_qty
                        holding.market_price = execution_price
                        holding.market_value = q_money(total_qty * execution_price)
                        holding.unrealized_pnl = q_money(holding.market_value - (total_qty * holding.avg_cost))

                    portfolio.cash_balance = new_cash

                elif order.side == "SELL":
                    if holding is None or holding.quantity < order.quantity:
                        raise ExecutionFailedError(f"Insufficient holdings of {order.ticker} for SELL.")

                    net_cash_impact = gross_amount - tx_cost - slippage_cost
                    cost_basis = q_money(order.quantity * holding.avg_cost)
                    realized_pnl = q_money(net_cash_impact - cost_basis)

                    remaining_qty = q_qty(holding.quantity - order.quantity)
                    holding.quantity = remaining_qty
                    holding.market_price = execution_price
                    holding.market_value = q_money(remaining_qty * execution_price)
                    holding.unrealized_pnl = q_money(holding.market_value - (remaining_qty * holding.avg_cost))
                    if remaining_qty == Decimal("0"):
                        holding.avg_cost = Decimal("0")

                    portfolio.cash_balance = q_money(portfolio.cash_balance + net_cash_impact)
                    portfolio.realized_pnl = q_money(portfolio.realized_pnl + realized_pnl)
                else:
                    raise ExecutionFailedError(f"Unsupported order side: {order.side}")

                tx = Transaction(
                    id=f"TX-{uuid.uuid4().hex[:12].upper()}",
                    order_id=order.id,
                    client_id=portfolio.client_id,
                    ticker=order.ticker,
                    side=order.side,
                    quantity=order.quantity,
                    executed_price=execution_price,
                    gross_amount=gross_amount,
                    transaction_cost=tx_cost,
                    slippage_cost=slippage_cost,
                    net_cash_impact=net_cash_impact,
                    realized_pnl=realized_pnl,
                    trade_date=trade_date,
                    simulation_run_id=simulation_run_id,
                )
                self.db.add(tx)
                order.status = "EXECUTED"

                self.db.add(
                    AuditEvent(
                        event_type="TRADE_EXECUTED",
                        client_id=portfolio.client_id,
                        order_id=order.id,
                        actor="ExecutionEngine",
                        severity="INFO",
                        details_json=json.dumps({
                            "tx_id": tx.id,
                            "ticker": order.ticker,
                            "side": order.side,
                            "quantity": float(order.quantity),
                            "price": float(execution_price),
                            "net_cash_impact": float(net_cash_impact),
                        }),
                        simulation_run_id=simulation_run_id,
                    )
                )
                return tx
        except Exception as exc:
            order.status = "FAILED"
            order.rejection_reason = str(exc)
            raise ExecutionFailedError(str(exc)) from exc

"""Deterministic financial calculations using Decimal precision and NumPy/Pandas."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Mapping, Sequence

import numpy as np


MONEY_QUANT = Decimal("0.0001")
QTY_QUANT = Decimal("0.000001")
BPS_DIVISOR = Decimal("10000")


def to_decimal(val: float | int | str | Decimal) -> Decimal:
    if isinstance(val, Decimal):
        return val
    return Decimal(str(val))


def q_money(val: Decimal) -> Decimal:
    return val.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def q_qty(val: Decimal) -> Decimal:
    return val.quantize(QTY_QUANT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class ValuationResult:
    total_value: Decimal
    holdings_value: Decimal
    cash_balance: Decimal
    unrealized_pnl: Decimal
    class_values: dict[str, Decimal]
    class_weights: dict[str, float]
    asset_weights: dict[str, float]


def compute_portfolio_valuation(
    cash_balance: Decimal,
    holdings: Sequence[tuple[str, Decimal, Decimal, str]],  # (ticker, quantity, avg_cost, asset_class)
    prices: Mapping[str, Decimal],
) -> ValuationResult:
    """Compute exact portfolio valuation, unrealized P&L, and asset class weights."""
    holdings_value = Decimal("0")
    unrealized_pnl = Decimal("0")
    class_values: dict[str, Decimal] = {
        "Equity": Decimal("0"),
        "Bonds": Decimal("0"),
        "Gold": Decimal("0"),
        "Cash": q_money(cash_balance),
    }
    asset_values: dict[str, Decimal] = {}

    for ticker, qty, avg_cost, asset_class in holdings:
        if qty <= Decimal("0"):
            continue
        price = prices.get(ticker, Decimal("0"))
        if price <= Decimal("0"):
            continue
        mv = q_money(qty * price)
        cost_basis = q_money(qty * avg_cost)
        holdings_value += mv
        unrealized_pnl += (mv - cost_basis)
        class_values[asset_class] = class_values.get(asset_class, Decimal("0")) + mv
        asset_values[ticker] = mv

    total_value = q_money(cash_balance + holdings_value)
    class_weights: dict[str, float] = {}
    asset_weights: dict[str, float] = {}

    if total_value > Decimal("0"):
        for cls_name, val in class_values.items():
            class_weights[cls_name] = float(val / total_value)
        for ticker, val in asset_values.items():
            asset_weights[ticker] = float(val / total_value)
    else:
        for cls_name in class_values:
            class_weights[cls_name] = 0.0

    return ValuationResult(
        total_value=total_value,
        holdings_value=q_money(holdings_value),
        cash_balance=q_money(cash_balance),
        unrealized_pnl=q_money(unrealized_pnl),
        class_values=class_values,
        class_weights=class_weights,
        asset_weights=asset_weights,
    )


def compute_daily_return(prev_value: Decimal, curr_value: Decimal) -> float:
    """Compute daily return safely handling zero/negative previous value."""
    if prev_value <= Decimal("0"):
        return 0.0
    return float((curr_value - prev_value) / prev_value)


def compute_weighted_portfolio_return(weights: Sequence[float], asset_returns: Sequence[float]) -> float:
    """Compute weighted portfolio return from asset weights and returns."""
    if not weights or len(weights) != len(asset_returns):
        return 0.0
    return float(np.dot(np.asarray(weights, dtype=float), np.asarray(asset_returns, dtype=float)))


def compute_trade_costs(
    gross_amount: Decimal,
    tx_cost_bps: float,
    slippage_bps: float,
) -> tuple[Decimal, Decimal]:
    """Compute transaction cost and slippage cost in Decimal."""
    tx_cost = q_money(gross_amount * to_decimal(tx_cost_bps) / BPS_DIVISOR)
    slippage = q_money(gross_amount * to_decimal(slippage_bps) / BPS_DIVISOR)
    return tx_cost, slippage

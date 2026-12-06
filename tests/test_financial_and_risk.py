"""Unit tests for financial calculations and quantitative risk analytics."""

from decimal import Decimal
import pytest

from src.financial.calculator import (
    compute_daily_return,
    compute_portfolio_valuation,
    compute_trade_costs,
    compute_weighted_portfolio_return,
)
from src.risk.engine import calculate_risk_metrics, validate_trade_risk


def test_portfolio_valuation_and_weights():
    holdings = [
        ("SPY", Decimal("10"), Decimal("400"), "Equity"),
        ("AGG", Decimal("20"), Decimal("100"), "Bonds"),
        ("GLD", Decimal("5"), Decimal("200"), "Gold"),
    ]
    prices = {"SPY": Decimal("450"), "AGG": Decimal("100"), "GLD": Decimal("210")}
    val = compute_portfolio_valuation(Decimal("1000"), holdings, prices)

    # 10*450 + 20*100 + 5*210 + 1000 = 4500 + 2000 + 1050 + 1000 = 8550
    assert val.total_value == Decimal("8550.0000")
    assert val.holdings_value == Decimal("7550.0000")
    # Unrealized: (4500-4000) + (2000-2000) + (1050-1000) = 550
    assert val.unrealized_pnl == Decimal("550.0000")
    assert pytest.approx(sum(val.class_weights.values()), abs=1e-6) == 1.0


def test_division_by_zero_and_missing_prices():
    assert compute_daily_return(Decimal("0"), Decimal("100")) == 0.0
    assert compute_weighted_portfolio_return([], []) == 0.0
    val = compute_portfolio_valuation(
        Decimal("500"),
        [("SPY", Decimal("10"), Decimal("400"), "Equity")],
        {},  # missing price
    )
    assert val.total_value == Decimal("500.0000")


def test_trade_costs_decimal_precision():
    tx_cost, slippage = compute_trade_costs(Decimal("10000"), tx_cost_bps=10.0, slippage_bps=5.0)
    assert tx_cost == Decimal("10.0000")
    assert slippage == Decimal("5.0000")


def test_risk_metrics_and_drawdown():
    returns = [0.01, -0.02, 0.015, -0.03, 0.02, 0.005, -0.01]
    navs = [100.0, 101.0, 98.98, 100.46, 97.45, 99.40, 99.90, 98.90]
    metrics = calculate_risk_metrics(returns, navs, [0.5, 0.3, 0.2])

    assert metrics.annualized_volatility > 0
    assert metrics.max_drawdown > 0
    assert metrics.var_95 >= 0
    assert metrics.cvar_95 >= metrics.var_95
    assert pytest.approx(metrics.herfindahl_concentration, abs=1e-6) == 0.38
    assert pytest.approx(metrics.diversification_score, abs=1e-6) == 0.62


def test_risk_gate_blocks_buy_on_drawdown_breach():
    res = validate_trade_risk(
        side="BUY",
        post_trade_equity_weight=0.6,
        asset_volatility_20d=0.20,
        portfolio_volatility=0.12,
        max_volatility_pct=0.15,
        current_drawdown=0.20,
        max_drawdown_pct=0.15,
    )
    assert not res.approved

    # SELL must still be allowed to de-risk
    sell_res = validate_trade_risk(
        side="SELL",
        post_trade_equity_weight=0.4,
        asset_volatility_20d=0.20,
        portfolio_volatility=0.12,
        max_volatility_pct=0.15,
        current_drawdown=0.20,
        max_drawdown_pct=0.15,
    )
    assert sell_res.approved

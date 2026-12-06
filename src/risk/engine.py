"""Quantitative risk analytics and risk-gate validation engine."""

from dataclasses import dataclass
from typing import Sequence

import numpy as np

from src.core.config import settings


@dataclass(frozen=True)
class RiskMetrics:
    annualized_volatility: float
    sharpe_ratio: float
    max_drawdown: float
    current_drawdown: float
    var_95: float
    cvar_95: float
    herfindahl_concentration: float
    diversification_score: float
    beta_to_market: float


@dataclass(frozen=True)
class RiskValidationResult:
    approved: bool
    reason: str
    projected_volatility: float
    current_drawdown: float


def calculate_risk_metrics(
    daily_returns: Sequence[float],
    nav_series: Sequence[float],
    asset_weights: Sequence[float],
    benchmark_returns: Sequence[float] | None = None,
    risk_free_rate: float = settings.RISK_FREE_RATE,
) -> RiskMetrics:
    """Calculate annualized volatility, Sharpe, max drawdown, VaR, CVaR, HHI, and beta."""
    ret = np.asarray(daily_returns, dtype=float)
    nav = np.asarray(nav_series, dtype=float)

    if len(ret) >= 2:
        daily_vol = float(np.std(ret, ddof=1))
        ann_vol = daily_vol * float(np.sqrt(252))
        mean_daily_ret = float(np.mean(ret))
        ann_ret = mean_daily_ret * 252.0
        sharpe = (ann_ret - risk_free_rate) / ann_vol if ann_vol > 1e-8 else 0.0

        # Historical VaR & CVaR (positive loss convention)
        var_quantile = float(np.percentile(ret, (1.0 - settings.VAR_CONFIDENCE_LEVEL) * 100.0))
        var_95 = max(0.0, -var_quantile)
        tail_losses = ret[ret <= var_quantile]
        cvar_95 = max(0.0, -float(np.mean(tail_losses))) if len(tail_losses) > 0 else var_95
    else:
        ann_vol = 0.0
        sharpe = 0.0
        var_95 = 0.0
        cvar_95 = 0.0

    if len(nav) >= 1 and np.max(nav) > 0:
        running_max = np.maximum.accumulate(nav)
        drawdowns = np.where(running_max > 0, (running_max - nav) / running_max, 0.0)
        max_dd = float(np.max(drawdowns))
        curr_dd = float(drawdowns[-1])
    else:
        max_dd = 0.0
        curr_dd = 0.0

    w = np.asarray([max(0.0, x) for x in asset_weights], dtype=float)
    w_sum = float(np.sum(w))
    if w_sum > 0:
        w_norm = w / w_sum
        hhi = float(np.sum(w_norm ** 2))
        div_score = max(0.0, 1.0 - hhi)
    else:
        hhi = 1.0
        div_score = 0.0

    beta = 1.0
    if benchmark_returns is not None and len(benchmark_returns) == len(ret) and len(ret) >= 5:
        b = np.asarray(benchmark_returns, dtype=float)
        b_var = float(np.var(b, ddof=1))
        if b_var > 1e-10:
            cov = float(np.cov(ret, b, ddof=1)[0, 1])
            beta = cov / b_var

    return RiskMetrics(
        annualized_volatility=round(ann_vol, 6),
        sharpe_ratio=round(sharpe, 4),
        max_drawdown=round(max_dd, 6),
        current_drawdown=round(curr_dd, 6),
        var_95=round(var_95, 6),
        cvar_95=round(cvar_95, 6),
        herfindahl_concentration=round(hhi, 6),
        diversification_score=round(div_score, 6),
        beta_to_market=round(beta, 4),
    )


def validate_trade_risk(
    side: str,
    post_trade_equity_weight: float,
    asset_volatility_20d: float,
    portfolio_volatility: float,
    max_volatility_pct: float,
    current_drawdown: float,
    max_drawdown_pct: float,
) -> RiskValidationResult:
    """Fail-closed risk gate for proposed trades."""
    # Allow risk-reducing SELL orders even during high drawdown/volatility
    if side == "SELL":
        return RiskValidationResult(
            approved=True,
            reason="Risk-reducing SELL order permitted.",
            projected_volatility=portfolio_volatility,
            current_drawdown=current_drawdown,
        )

    if current_drawdown > max_drawdown_pct:
        return RiskValidationResult(
            approved=False,
            reason=f"Drawdown breach ({current_drawdown:.2%} > max {max_drawdown_pct:.2%}); new BUY blocked.",
            projected_volatility=portfolio_volatility,
            current_drawdown=current_drawdown,
        )

    # Approximate projected portfolio volatility
    projected_vol = max(portfolio_volatility, post_trade_equity_weight * asset_volatility_20d)
    if projected_vol > max_volatility_pct * 1.25 and post_trade_equity_weight > 0.25:
        return RiskValidationResult(
            approved=False,
            reason=f"Projected volatility ({projected_vol:.2%}) exceeds risk ceiling ({max_volatility_pct * 1.25:.2%}).",
            projected_volatility=projected_vol,
            current_drawdown=current_drawdown,
        )

    return RiskValidationResult(
        approved=True,
        reason="Risk parameters within policy bounds.",
        projected_volatility=projected_vol,
        current_drawdown=current_drawdown,
    )

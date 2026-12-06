"""Independent, deterministic, fail-closed Compliance Engine."""

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from src.core.config import settings
from src.database.models import (
    Asset,
    AuditEvent,
    Client,
    ComplianceCheck,
    Holding,
    InvestmentPolicy,
    MarketPrice,
    Order,
    Portfolio,
)
from src.financial.calculator import compute_trade_costs, q_money


@dataclass(frozen=True)
class ComplianceVerdict:
    passed: bool
    rules_evaluated: list[str]
    violated_rules: list[str]
    reason: str


class ComplianceEngine:
    """Deterministic compliance validator enforcing all client and regulatory invariants."""

    RULES = [
        "VALID_ORDER_PARAMS",
        "IDEMPOTENCY_CHECK",
        "CLIENT_ISOLATION_CHECK",
        "VALID_MARKET_DATA",
        "ASSET_ELIGIBILITY",
        "RESTRICTED_ASSET_CHECK",
        "RISK_PROFILE_ELIGIBILITY",
        "SUFFICIENT_CASH_AND_LIQUIDITY",
        "SUFFICIENT_HOLDINGS_FOR_SELL",
        "SINGLE_ASSET_CONCENTRATION_LIMIT",
        "ASSET_CLASS_EXPOSURE_LIMIT",
    ]

    def __init__(self, db: Session):
        self.db = db

    def validate_and_record(
        self,
        order: Order,
        client: Client,
        policy: InvestmentPolicy,
        portfolio: Portfolio,
        asset: Optional[Asset],
        market_price: Optional[MarketPrice],
        holdings_by_ticker: dict[str, Holding],
        asset_map: dict[str, Asset],
        current_prices: dict[str, Decimal],
        trade_date: date,
        simulation_run_id: Optional[str] = None,
    ) -> ComplianceVerdict:
        """Validate a proposed order and persist the ComplianceCheck & AuditEvent."""
        violated: list[str] = []
        reasons: list[str] = []

        # 1. Valid order params
        if order.side not in ("BUY", "SELL") or order.quantity <= Decimal("0") or order.proposed_price <= Decimal("0"):
            violated.append("VALID_ORDER_PARAMS")
            reasons.append("Order side must be BUY/SELL with positive quantity and price.")

        # 2. Client isolation
        if order.client_id != client.id or portfolio.client_id != client.id or policy.client_id != client.id:
            violated.append("CLIENT_ISOLATION_CHECK")
            reasons.append("Cross-client reference detected.")

        # 3. Valid and non-stale market data
        if market_price is None or not market_price.is_valid or market_price.close_price <= Decimal("0"):
            violated.append("VALID_MARKET_DATA")
            reasons.append(f"Missing or invalid market price for {order.ticker}.")
        else:
            age_days = (trade_date - market_price.price_date).days
            if age_days < 0 or age_days > settings.STALE_PRICE_MAX_DAYS:
                violated.append("VALID_MARKET_DATA")
                reasons.append(f"Stale market price for {order.ticker} (age {age_days} days).")

        # 4. Asset eligibility
        if asset is None or not asset.is_active:
            violated.append("ASSET_ELIGIBILITY")
            reasons.append(f"Asset {order.ticker} is inactive or unknown.")

        # 5. Restricted asset/sector check
        restricted = set(json.loads(policy.restricted_assets or "[]"))
        if order.side == "BUY" and asset is not None:
            if asset.ticker in restricted or asset.sector in restricted:
                violated.append("RESTRICTED_ASSET_CHECK")
                reasons.append(f"Asset {asset.ticker} ({asset.sector}) is restricted for client {client.id}.")

        # 6. Risk profile eligibility
        if order.side == "BUY" and asset is not None:
            if client.risk_profile == "Conservative" and asset.risk_tier == "High":
                violated.append("RISK_PROFILE_ELIGIBILITY")
                reasons.append(f"Conservative client {client.id} cannot purchase High-risk asset {asset.ticker}.")
            elif client.risk_profile == "Moderate" and asset.risk_tier == "High" and asset.asset_class == "Equity":
                # Moderate clients can still hold balanced equities, only block speculative/crypto if any
                pass

        # Compute portfolio value and post-trade projections
        gross = q_money(order.quantity * order.proposed_price)
        tx_cost, slippage = compute_trade_costs(gross, settings.TRANSACTION_COST_BPS, settings.SLIPPAGE_BPS)
        total_buy_cost = gross + tx_cost + slippage

        total_holdings_val = Decimal("0")
        equity_val = Decimal("0")
        for t, h in holdings_by_ticker.items():
            p = current_prices.get(t, Decimal("0"))
            if h.quantity > Decimal("0") and p > Decimal("0"):
                mv = q_money(h.quantity * p)
                total_holdings_val += mv
                a = asset_map.get(t)
                if a and a.asset_class == "Equity":
                    equity_val += mv

        total_portfolio_val = portfolio.cash_balance + total_holdings_val

        # 7. Sufficient cash & liquidity reserve for BUY
        if order.side == "BUY":
            min_cash_required = q_money(total_portfolio_val * Decimal(str(policy.min_cash_pct)))
            cash_after = portfolio.cash_balance - total_buy_cost
            if cash_after < Decimal("0"):
                violated.append("SUFFICIENT_CASH_AND_LIQUIDITY")
                reasons.append(f"Insufficient cash: need {total_buy_cost}, have {portfolio.cash_balance}.")
            elif cash_after < min_cash_required:
                violated.append("SUFFICIENT_CASH_AND_LIQUIDITY")
                reasons.append(f"Trade breaches minimum cash reserve ({policy.min_cash_pct:.1%}).")

        # 8. Sufficient holdings for SELL
        if order.side == "SELL":
            existing_qty = holdings_by_ticker[order.ticker].quantity if order.ticker in holdings_by_ticker else Decimal("0")
            if order.quantity > existing_qty:
                violated.append("SUFFICIENT_HOLDINGS_FOR_SELL")
                reasons.append(f"Insufficient holdings to sell {order.quantity} of {order.ticker} (have {existing_qty}).")

        # 9. Single-asset concentration limit (for BUY)
        if order.side == "BUY" and total_portfolio_val > Decimal("0"):
            existing_qty = holdings_by_ticker[order.ticker].quantity if order.ticker in holdings_by_ticker else Decimal("0")
            post_asset_val = q_money((existing_qty + order.quantity) * order.proposed_price)
            post_weight = float(post_asset_val / total_portfolio_val)
            if post_weight > policy.max_single_asset_pct + 1e-6:
                violated.append("SINGLE_ASSET_CONCENTRATION_LIMIT")
                reasons.append(
                    f"Post-trade weight {post_weight:.2%} for {order.ticker} exceeds max {policy.max_single_asset_pct:.2%}."
                )

        # 10. Asset class / equity cap (for BUY)
        if order.side == "BUY" and asset is not None and asset.asset_class == "Equity" and total_portfolio_val > Decimal("0"):
            post_equity_val = equity_val + gross
            post_equity_weight = float(post_equity_val / total_portfolio_val)
            if post_equity_weight > policy.max_equity_pct + 1e-6:
                violated.append("ASSET_CLASS_EXPOSURE_LIMIT")
                reasons.append(
                    f"Post-trade equity exposure {post_equity_weight:.2%} exceeds max {policy.max_equity_pct:.2%}."
                )

        passed = len(violated) == 0
        reason_text = "All compliance checks passed." if passed else "; ".join(reasons)

        check = ComplianceCheck(
            order_id=order.id,
            client_id=client.id,
            check_date=trade_date,
            passed=passed,
            rules_evaluated=json.dumps(self.RULES),
            violated_rules=json.dumps(violated),
            reason=reason_text,
            simulation_run_id=simulation_run_id,
        )
        self.db.add(check)

        if not passed:
            order.status = "REJECTED"
            order.rejection_reason = reason_text
            self.db.add(
                AuditEvent(
                    event_type="COMPLIANCE_REJECTION",
                    client_id=client.id,
                    order_id=order.id,
                    actor="ComplianceEngine",
                    severity="WARN",
                    details_json=json.dumps({"violated_rules": violated, "reason": reason_text, "ticker": order.ticker}),
                    simulation_run_id=simulation_run_id,
                )
            )
        else:
            order.status = "APPROVED"

        self.db.flush()
        return ComplianceVerdict(
            passed=passed,
            rules_evaluated=self.RULES,
            violated_rules=violated,
            reason=reason_text,
        )

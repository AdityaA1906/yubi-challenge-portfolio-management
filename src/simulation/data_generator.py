"""Deterministic seeded generator for assets, 50 diverse clients, and 2-year market regimes."""

import json
import uuid
from datetime import date, timedelta
from decimal import Decimal

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.core.config import settings
from src.database.models import Asset, Client, InvestmentPolicy, MarketPrice, Portfolio


ASSET_CATALOG = [
    # Equities (6)
    ("SPY", "US Large Cap Core ETF", "Equity", "Broad Market", "Medium", 450.0, 0.10, 0.16),
    ("QQQ", "US Tech Growth ETF", "Equity", "Technology", "High", 380.0, 0.14, 0.24),
    ("IWM", "US Small Cap Value ETF", "Equity", "Small Cap", "High", 195.0, 0.11, 0.22),
    ("XLF", "Financial Sector Select ETF", "Equity", "Financials", "Medium", 42.0, 0.09, 0.19),
    ("XLV", "Healthcare Defensive ETF", "Equity", "Healthcare", "Low", 140.0, 0.08, 0.13),
    ("EFA", "Developed International ETF", "Equity", "International", "Medium", 78.0, 0.07, 0.17),
    # Bonds / Fixed Income (4)
    ("AGG", "US Aggregate Bond ETF", "Bonds", "Fixed Income", "Low", 98.0, 0.042, 0.055),
    ("TLT", "20+ Year Treasury Bond ETF", "Bonds", "Government", "Medium", 94.0, 0.038, 0.12),
    ("LQD", "Investment Grade Corp Bond ETF", "Bonds", "Corporate", "Low", 108.0, 0.048, 0.075),
    ("SHY", "1-3 Year Treasury Bond ETF", "Bonds", "Government", "Low", 82.0, 0.044, 0.025),
    # Gold (2)
    ("GLD", "Physical Gold Trust ETF", "Gold", "Commodities", "Medium", 210.0, 0.065, 0.14),
    ("IAU", "Gold Bullion Reserve ETF", "Gold", "Commodities", "Medium", 43.0, 0.064, 0.14),
]

RISK_PROFILE_TEMPLATES = {
    "Conservative": {
        "eq": 0.20, "bonds": 0.62, "gold": 0.10, "cash": 0.08,
        "max_single": 0.30, "max_eq": 0.30, "min_cash": 0.05,
        "max_dd": 0.10, "max_vol": 0.08, "objective": "Capital Preservation & Income",
    },
    "Moderate": {
        "eq": 0.40, "bonds": 0.44, "gold": 0.10, "cash": 0.06,
        "max_single": 0.32, "max_eq": 0.50, "min_cash": 0.04,
        "max_dd": 0.14, "max_vol": 0.11, "objective": "Steady Income & Moderate Growth",
    },
    "Balanced": {
        "eq": 0.55, "bonds": 0.30, "gold": 0.10, "cash": 0.05,
        "max_single": 0.35, "max_eq": 0.65, "min_cash": 0.03,
        "max_dd": 0.18, "max_vol": 0.14, "objective": "Balanced Risk-Adjusted Growth",
    },
    "Growth": {
        "eq": 0.72, "bonds": 0.16, "gold": 0.08, "cash": 0.04,
        "max_single": 0.40, "max_eq": 0.80, "min_cash": 0.02,
        "max_dd": 0.24, "max_vol": 0.18, "objective": "Long-Term Capital Appreciation",
    },
    "Aggressive": {
        "eq": 0.84, "bonds": 0.06, "gold": 0.07, "cash": 0.03,
        "max_single": 0.45, "max_eq": 0.90, "min_cash": 0.02,
        "max_dd": 0.32, "max_vol": 0.24, "objective": "Maximum Wealth Accumulation",
    },
}

RESTRICTED_POOL = ["QQQ", "IWM", "XLF", "TLT", "Technology", "Financials"]

FIRST_NAMES = [
    "Aarav", "Ananya", "Vikram", "Priya", "Rohan", "Meera", "Siddharth", "Kavya", "Arjun", "Neha",
    "Aditya", "Ishita", "Karan", "Divya", "Nikhil", "Pooja", "Rahul", "Sneha", "Varun", "Riya",
    "Elena", "Marcus", "Sophia", "Liam", "Olivia", "Noah", "Emma", "Lucas", "Ava", "Ethan",
    "Maya", "Daniel", "Chloe", "James", "Grace", "Benjamin", "Zara", "Henry", "Nadia", "Samuel",
    "Tara", "Kabir", "Sanya", "Dev", "Alisha", "Pranav", "Tanvi", "Yash", "Aisha", "Omkar",
]

LAST_NAMES = [
    "Sharma", "Patel", "Mehta", "Kapoor", "Verma", "Nair", "Iyer", "Rao", "Gupta", "Joshi",
    "Malhotra", "Bhat", "Desai", "Kulkarni", "Reddy", "Menon", "Choudhary", "Agarwal", "Singhal", "Bose",
    "Vance", "Sterling", "Mercer", "Thorne", "Whitman", "Kensington", "Hayes", "Brooks", "Bennett", "Reed",
    "Foster", "Morgan", "Grant", "Ellis", "Cole", "Hayes", "walsh", "Harper", "Sinha", "Das",
    "Khanna", "Bansal", "Goel", "Saxena", "Tiwari", "Pandey", "Mishra", "Chopra", "Bajaj", "Gill",
]


def seed_assets(db: Session) -> list[Asset]:
    existing = {a.ticker: a for a in db.scalars(select(Asset)).all()}
    assets: list[Asset] = []
    for ticker, name, cls, sector, risk_tier, *_ in ASSET_CATALOG:
        if ticker in existing:
            assets.append(existing[ticker])
        else:
            a = Asset(ticker=ticker, name=name, asset_class=cls, sector=sector, risk_tier=risk_tier, is_active=True)
            db.add(a)
            assets.append(a)
    db.flush()
    return assets


def seed_clients(db: Session, seed: int = settings.SIMULATION_SEED, count: int = 50) -> list[Client]:
    existing_count = db.query(Client).count()
    if existing_count >= count:
        return list(db.scalars(select(Client).order_by(Client.id)).all())

    rng = np.random.default_rng(seed)
    profiles = ["Conservative", "Moderate", "Balanced", "Growth", "Aggressive"]
    clients: list[Client] = []

    for i in range(count):
        cid = f"CLI-{i + 1:03d}"
        if db.get(Client, cid) is not None:
            continue

        profile_name = profiles[i % len(profiles)]
        tpl = RISK_PROFILE_TEMPLATES[profile_name]

        capital = float(rng.integers(150, 5000)) * 1000.0  # $150k to $5.0M
        horizon = int(rng.integers(2, 25))
        jitter = float(rng.uniform(-0.03, 0.03))
        eq = round(max(0.10, min(0.90, tpl["eq"] + jitter)), 4)
        bonds = round(max(0.04, min(0.75, tpl["bonds"] - jitter * 0.7)), 4)
        gold = round(max(0.04, 1.0 - eq - bonds - tpl["cash"]), 4)
        cash = round(max(0.02, 1.0 - eq - bonds - gold), 4)
        # Normalize exactly to 1.0
        total_w = eq + bonds + gold + cash
        eq, bonds, gold = round(eq / total_w, 4), round(bonds / total_w, 4), round(gold / total_w, 4)
        cash = round(1.0 - eq - bonds - gold, 4)

        n_restrict = int(rng.integers(0, 3))
        restricted = sorted(list(rng.choice(RESTRICTED_POOL, size=n_restrict, replace=False))) if n_restrict > 0 else []

        fname = FIRST_NAMES[i % len(FIRST_NAMES)]
        lname = LAST_NAMES[i % len(LAST_NAMES)].capitalize()

        client = Client(
            id=cid,
            name=f"{fname} {lname}",
            email=f"{fname.lower()}.{lname.lower()}.{i + 1}@yubiwealth.demo",
            risk_profile=profile_name,
            initial_capital=Decimal(str(capital)).quantize(Decimal("0.0001")),
            investment_horizon_years=horizon,
            investment_objective=tpl["objective"],
        )
        db.add(client)

        policy = InvestmentPolicy(
            client_id=cid,
            target_equity_pct=eq,
            target_bonds_pct=bonds,
            target_gold_pct=gold,
            target_cash_pct=cash,
            max_single_asset_pct=tpl["max_single"],
            max_equity_pct=tpl["max_eq"],
            min_cash_pct=tpl["min_cash"],
            max_drawdown_pct=tpl["max_dd"],
            max_volatility_pct=tpl["max_vol"],
            rebalance_threshold_pct=settings.DEFAULT_REBALANCE_THRESHOLD,
            restricted_assets=json.dumps(restricted),
            liquidity_requirement_pct=tpl["min_cash"],
        )
        db.add(policy)

        portfolio = Portfolio(
            id=f"PF-{cid}",
            client_id=cid,
            cash_balance=Decimal(str(capital)).quantize(Decimal("0.0001")),
            total_value=Decimal(str(capital)).quantize(Decimal("0.0001")),
            realized_pnl=Decimal("0.0000"),
            unrealized_pnl=Decimal("0.0000"),
            peak_value=Decimal(str(capital)).quantize(Decimal("0.0001")),
            current_drawdown=0.0,
        )
        db.add(portfolio)
        clients.append(client)

    db.flush()
    return list(db.scalars(select(Client).order_by(Client.id)).all())


def _get_regime_params(day_idx: int) -> tuple[str, float, float]:
    """Return (regime_name, equity_drift_mult, vol_mult) across 2-year horizon."""
    if day_idx < 126:
        return "Bull", 1.35, 0.85
    if day_idx < 160:
        return "HighVolatility", 0.2, 1.9
    if day_idx < 190:
        return "Crash", -3.8, 2.6
    if day_idx < 310:
        return "Bear", -0.3, 1.25
    return "Recovery", 1.45, 0.95


def generate_market_data(
    db: Session,
    seed: int = settings.SIMULATION_SEED,
    total_days: int = settings.SIMULATION_DAYS,
    force_regenerate: bool = False,
) -> list[date]:
    """Generate deterministic 2-year synthetic market prices with bull/crash/recovery regimes."""
    existing_dates = list(db.scalars(select(MarketPrice.price_date).distinct().order_by(MarketPrice.price_date)).all())
    if len(existing_dates) >= total_days and not force_regenerate:
        return existing_dates[:total_days]

    if force_regenerate:
        db.query(MarketPrice).delete()
        db.flush()

    seed_assets(db)
    rng = np.random.default_rng(seed)

    # Generate trading dates (Mon-Fri) starting 2 years before 2026-12-01
    start_date = date(2024, 12, 2)
    trading_dates: list[date] = []
    cur = start_date
    while len(trading_dates) < total_days:
        if cur.weekday() < 5:
            trading_dates.append(cur)
        cur += timedelta(days=1)

    # Shared market factor for realistic cross-asset correlation
    market_shocks = rng.normal(0.0, 1.0, size=total_days)

    records: list[MarketPrice] = []
    for ticker, _, cls, _, _, init_price, ann_ret, ann_vol in ASSET_CATALOG:
        price = float(init_price)
        dt = 1.0 / 252.0
        returns_buf: list[float] = []

        for d_idx, t_date in enumerate(trading_dates):
            regime, drift_mult, vol_mult = _get_regime_params(d_idx)

            if cls == "Equity":
                eff_mu = ann_ret * drift_mult
                eff_vol = ann_vol * vol_mult
                idio = float(rng.normal(0.0, 1.0))
                shock = 0.72 * float(market_shocks[d_idx]) + 0.69 * idio
            elif cls == "Bonds":
                # Bonds act as partial flight-to-safety during Crash
                bond_drift = ann_ret + (0.04 if regime == "Crash" else 0.0)
                eff_mu = bond_drift
                eff_vol = ann_vol * (1.2 if regime in ("HighVolatility", "Crash") else 1.0)
                idio = float(rng.normal(0.0, 1.0))
                shock = -0.25 * float(market_shocks[d_idx]) + 0.96 * idio
            else:  # Gold
                gold_drift = ann_ret + (0.08 if regime == "Crash" else 0.0)
                eff_mu = gold_drift
                eff_vol = ann_vol * (1.3 if regime in ("HighVolatility", "Crash") else 1.0)
                idio = float(rng.normal(0.0, 1.0))
                shock = -0.15 * float(market_shocks[d_idx]) + 0.98 * idio

            daily_ret = (eff_mu - 0.5 * eff_vol ** 2) * dt + eff_vol * np.sqrt(dt) * shock
            if d_idx == 0:
                daily_ret = 0.0
            price = max(1.0, price * float(np.exp(daily_ret)))
            returns_buf.append(daily_ret)

            vol_20d = float(np.std(returns_buf[-20:], ddof=1) * np.sqrt(252)) if len(returns_buf) >= 2 else ann_vol

            records.append(
                MarketPrice(
                    ticker=ticker,
                    price_date=t_date,
                    close_price=Decimal(str(round(price, 4))),
                    daily_return=round(float(daily_ret), 6),
                    volatility_20d=round(vol_20d, 6),
                    regime=regime,
                    is_valid=True,
                )
            )

    db.bulk_save_objects(records)
    db.flush()
    return trading_dates

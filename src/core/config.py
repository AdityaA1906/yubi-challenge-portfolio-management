"""Application configuration using Pydantic Settings."""

import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent.parent


def _default_db_url() -> str:
    if os.environ.get("VERCEL"):
        return "sqlite:////tmp/portfolio.db"
    return f"sqlite:///{(BASE_DIR / 'data' / 'portfolio.db').as_posix()}"


class Settings(BaseSettings):
    """Centralized environment-based configuration."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "Yubi Autonomous Portfolio Management System"
    APP_VERSION: str = "1.0.0"
    ENVIRONMENT: str = "production"
    LOG_LEVEL: str = "INFO"

    DATABASE_URL: str = _default_db_url()

    # Simulation & Market Defaults
    SIMULATION_SEED: int = 42
    SIMULATION_DAYS: int = 504  # ~2 trading years (252 * 2)
    DEFAULT_REBALANCE_THRESHOLD: float = 0.05  # 5% drift threshold
    TRANSACTION_COST_BPS: float = 10.0  # 10 bps
    SLIPPAGE_BPS: float = 5.0  # 5 bps
    RISK_FREE_RATE: float = 0.045  # 4.5% annualized

    # Safety & Compliance Limits
    MAX_SINGLE_ASSET_WEIGHT: float = 0.45
    MIN_CASH_RESERVE_PCT: float = 0.02
    VAR_CONFIDENCE_LEVEL: float = 0.95
    STALE_PRICE_MAX_DAYS: int = 3


settings = Settings()

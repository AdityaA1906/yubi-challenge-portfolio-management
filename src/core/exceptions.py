"""Domain-specific exceptions for fail-closed portfolio management."""


class PortfolioSystemError(Exception):
    """Base exception for the portfolio management system."""


class ComplianceViolationError(PortfolioSystemError):
    """Raised when a proposed trade violates compliance or policy rules."""


class RiskLimitExceededError(PortfolioSystemError):
    """Raised when a portfolio or trade exceeds risk thresholds."""


class InsufficientCashError(PortfolioSystemError):
    """Raised when a client lacks sufficient cash for an order."""


class InvalidMarketDataError(PortfolioSystemError):
    """Raised when market prices are missing, stale, or non-positive."""


class DuplicateOrderError(PortfolioSystemError):
    """Raised when an idempotency key or order ID is already processed."""


class ClientNotFoundError(PortfolioSystemError):
    """Raised when a client ID does not exist."""


class ExecutionFailedError(PortfolioSystemError):
    """Raised when trade execution fails atomically."""

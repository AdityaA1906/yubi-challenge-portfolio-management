**Submission Header:** Problem 5 – Autonomous Portfolio Management System  
**Candidate Name:** [Full Name]  
**Institution & Roll Identifier:** [College Name | Roll Number]  
**GitHub Repository Link:** https://github.com/AdityaA1906/yubi-challenge-portfolio-management  
**Target Commit Hash:** [Exact 7-to-40 character SHA]

## 1. Problem Definition
Build an autonomous multi-agent wealth management engine managing 50 isolated client portfolios over a deterministic two-year (504 trading days) market horizon. Each client has unique initial capital, investment horizon, target asset allocation, concentration caps, drawdown ceilings, liquidity reserves, and restricted-asset rules. The system must continuously detect drift, propose rebalancing trades, evaluate portfolio risk, and execute simulated orders with **zero compliance breaches** and **zero unsuitable executed trades** under market crashes, volatility spikes, invalid/stale prices, and duplicate execution attempts.

## 2. Solution Approach with Use Case
In daily institutional operation, the orchestrator executes a deterministic pipeline:
1. **Market Regime Assessment**: Ingests daily prices across 12 ETFs (`Equity`, `Bonds`, `Gold`), computing 20-day rolling volatility and market regime (`Bull`, `HighVolatility`, `Crash`, `Bear`, `Recovery`).
2. **Client Profiling & Portfolio Analysis**: Evaluates mark-to-market NAV, P&L, and allocation drift against each client's `InvestmentPolicy`.
3. **Rebalancing Proposal**: Generates bounded SELL/BUY proposals when class drift exceeds the threshold (`5%`), tilting defensively during market crashes.
4. **Independent Risk & Compliance Gating**: Passes every proposed order through `RiskManagementAgent` and a fail-closed `ComplianceEngine` before `ExecutionAgent` updates the ledger.

**Trade-Off:** A modular monolith (FastAPI + SQLite + in-process Python agents) was chosen over microservices to guarantee single-transaction atomicity, deterministic replay, and sub-3-minute one-command deployment.

## 3. User Interface Design
The React + TypeScript + Recharts dashboard (`frontend/src/App.tsx`) provides five live-backed views:
- **Overview**: Total AUM, aggregate return, executed vs. rejected trades, zero-breach badge, allocation bar chart, and risk-profile distribution.
- **Clients & Portfolios**: Searchable 50-client table with drill-down into 2-year NAV curves, drawdown charts, holdings, policy limits, and transaction ledgers.
- **Agent Monitoring**: Live status cards and filterable decision logs with per-agent latency for all 8 agents.
- **Compliance Centre**: Pass/fail compliance checks, violated rule tags, and immutable audit trail.
- **Simulation Centre**: Configurable simulation launcher (seed, trading days, drift threshold) and benchmark comparison table.

## 4. System Architecture & Technical Approach
- **Financial Engine (`src/financial/calculator.py`)**: Fixed-point `Decimal` (`ROUND_HALF_UP`) accounting for cash, holdings, cost basis, transaction costs (10 bps), and slippage (5 bps).
- **Risk Engine (`src/risk/engine.py`)**: NumPy-computed annualized volatility, Sharpe ratio (Rf = 4.5%), max drawdown, historical 95% VaR/CVaR, Herfindahl-Hirschman concentration (HHI), and diversification score (1 - HHI).
- **Multi-Agent Pipeline (`src/agents/`)**: 8 decoupled agents (`ClientProfilingAgent`, `MarketIntelligenceAgent`, `PortfolioAnalysisAgent`, `AssetAllocationAgent`, `RiskManagementAgent`, `ComplianceAgent`, `ExecutionAgent`, `MonitoringAgent`) exchanging typed dataclasses.
- **Persistence (`src/database/`)**: SQLAlchemy 2.0 ORM over SQLite (WAL mode, `PRAGMA foreign_keys=ON`) with repository separation across 13 tables.

## 5. Invariants, Concurrency & Edge Conditions
Mandatory fail-closed invariants enforced by `ComplianceEngine` and `ExecutionEngine`:
1. **No Trade Without Approval**: `ExecutionEngine` verifies `order.status == "APPROVED"` and a passing `ComplianceCheck` row.
2. **Idempotency**: Unique `idempotency_key` on `orders` and `order_id` uniqueness on `transactions` block duplicate fills (`DuplicateOrderError`).
3. **No Negative Cash / Reserve Breach**: Blocks BUYs breaching `cash_after >= total_value * min_cash_pct`.
4. **Client Isolation**: Enforces `order.client_id == portfolio.client_id`.
5. **Market Data Integrity**: Rejects missing, `is_valid=False`, non-positive, or stale prices (`age > 3` days).
6. **Atomic Rollback**: Nested transactions (`begin_nested()`) prevent partial ledger updates.

Pytest suites (`tests/test_financial_and_risk.py`, `tests/test_compliance_and_invariants.py`) explicitly test restricted assets, stale/invalid prices, insufficient cash, cross-client isolation, duplicate execution, and full 50-client 504-day execution.

## 6. Empirical Benchmarks & Performance Metrics
- **Environment**: Python 3.11.9, Windows, SQLite (in-memory/WAL), 50 clients × 504 trading days (25,200 client-days).
- **Verified Results**:
  - 10/10 unit & invariant tests passed in **0.48s**.
  - Full 50-client, 504-day simulation test passed in **27.90s** with **0 compliance breaches**, non-negative cash across all 50 accounts, and injected stress probes blocked.
  - Frontend production build (`tsc && vite build`) succeeded in **5.67s**.
  - *[Run `python -m scripts.benchmark` locally for API P50/P95 latency and Sharpe/return metrics on target hardware.]*

## 7. Trade-Off Analysis & Scalability Limits
- **Trade-Off**: Synchronous SQLite simplifies ACID safety for 50 clients compared to distributed brokers.
- **10× Scale Bottlenecks (500+ clients)**: SQLite single-writer lock contention and sequential per-client evaluation.
- **Remediation**: Shard clients across PostgreSQL by `client_id`, parallelize daily `process_client_day` across worker pools, and batch `PortfolioSnapshot` inserts.

## 8. AI Assistance Audit Log (Mandatory)
- **Tools Used**: Google Antigravity AI coding assistant (Gemini 4 Hydrogen).
- **Flawed Logic Diagnosed & Fixed**: In `ComplianceEngine.validate_and_record()`, `ComplianceCheck` was added to a SQLAlchemy session with `autoflush=False`. Consequently, `ExecutionEngine.execute_order()` failed to find the `ComplianceCheck` row within the same transaction, falsely raising `ComplianceViolationError`. **Fix**: Added explicit `self.db.flush()` in `ComplianceEngine` and flushed parent `Order` rows before child `ComplianceCheck` inserts to satisfy foreign-key constraints.

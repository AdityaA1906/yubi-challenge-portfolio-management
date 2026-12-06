**Submission Header:** Problem 5 – Autonomous Portfolio Management System  
**Candidate Name:** [Full Name]  
**Institution & Roll Identifier:** [College Name | Roll Number]  
**GitHub Repository Link:** https://github.com/AdityaA1906/yubi-challenge-portfolio-management  
**Target Commit Hash:** [Exact 7-to-40 character SHA]

## 1. Problem Definition
Build an autonomous multi-agent wealth management engine that continuously manages 50 isolated client portfolios across a deterministic two-year (504 trading days) market horizon. Each client possesses individualized capital, investment horizon, target asset allocation, concentration ceilings, drawdown limits, liquidity reserves, and restricted-asset lists. The system must detect drift, propose rebalancing trades, evaluate portfolio risk, and execute simulated orders with **zero compliance breaches** and **zero unsuitable executed trades**, even under market crashes, volatility spikes, missing/invalid prices, and duplicate execution attempts.

## 2. Solution Approach with Use Case
From an institutional portfolio manager's perspective, the system operates in a deterministic daily loop:
1. **Market Regime & Data Validation**: Ingests daily prices across 12 ETFs (`Equity`, `Bonds`, `Gold`), computing 20-day rolling volatility and classifying market regimes (`Bull`, `HighVolatility`, `Crash`, `Bear`, `Recovery`).
2. **Client Profiling & Portfolio Analysis**: Evaluates mark-to-market NAV, unrealized/realized P&L, and class-weight drift against each client's `InvestmentPolicy`.
3. **Rebalancing Proposal**: Generates bounded SELL/BUY proposals when allocation drift exceeds the configured threshold (`5%`), tilting defensively during crashes.
4. **Independent Risk & Compliance Gating**: Passes every proposed order through `RiskManagementAgent` and a fail-closed `ComplianceEngine` before `ExecutionAgent` can commit atomic ledger updates.

**Key Trade-Off:** We chose a modular monolith (FastAPI + SQLite + in-process Python agents) over distributed microservices to guarantee single-transaction atomicity, deterministic reproducibility, and sub-3-minute one-command deployment.

## 3. User Interface Design
The React + TypeScript + Recharts institutional dashboard (`frontend/src/App.tsx`) provides five views backed by live REST endpoints:
- **Overview**: Total AUM, aggregate return, executed vs. rejected orders, zero-breach compliance badge, aggregate asset allocation bar chart, and risk-profile pie chart.
- **Clients & Portfolios**: Searchable/filterable 50-client table with drill-down into 2-year NAV curves, drawdown charts, holdings, policy restrictions, and transaction ledgers.
- **Agent Monitoring**: Live status cards and filterable decision logs with per-agent latency for all 8 agents.
- **Compliance Centre**: Pass/fail compliance check ledger, violated rule tags, and immutable audit trail.
- **Simulation Centre**: Configurable simulation launcher (seed, trading days, drift threshold) and run benchmark comparison table.

## 4. System Architecture & Technical Approach
- **Financial Engine (`src/financial/calculator.py`)**: Uses fixed-point `Decimal` (`ROUND_HALF_UP`) for cash, holdings, cost basis, transaction costs (10 bps), and slippage (5 bps), eliminating floating-point drift.
- **Risk Engine (`src/risk/engine.py`)**: Uses NumPy for annualized volatility, Sharpe ratio ($R_f = 4.5\%$), running maximum drawdown, historical 95% VaR/CVaR, Herfindahl-Hirschman concentration ($HHI = \sum w_i^2$), and diversification ($1 - HHI$).
- **Multi-Agent Orchestration (`src/agents/`)**: 8 decoupled agents (`ClientProfilingAgent`, `MarketIntelligenceAgent`, `PortfolioAnalysisAgent`, `AssetAllocationAgent`, `RiskManagementAgent`, `ComplianceAgent`, `ExecutionAgent`, `MonitoringAgent`) execute in strict sequence with structured dataclasses.
- **Persistence (`src/database/`)**: SQLAlchemy 2.0 ORM over SQLite (WAL mode + `PRAGMA foreign_keys=ON`) with repository separation across 13 normalized tables.

## 5. Invariants, Concurrency & Edge Conditions
Mandatory fail-closed invariants enforced by `ComplianceEngine` and `ExecutionEngine`:
1. **No Trade Without Approval**: `ExecutionEngine` verifies `order.status == "APPROVED"` and queries a passing `ComplianceCheck` row.
2. **Idempotency**: Unique `idempotency_key` on `orders` and unique `order_id` constraint on `transactions` block duplicate fills (`DuplicateOrderError`).
3. **No Negative Cash or Reserve Breach**: Blocks BUYs violating `cash_after >= total_value * min_cash_pct`.
4. **Client Isolation**: Strict `order.client_id == portfolio.client_id` validation.
5. **Market Data Integrity**: Rejects missing, `is_valid=False`, non-positive, or stale prices (`age > 3` days).
6. **Atomic Rollback**: Nested SQLite transactions (`begin_nested()`) ensure zero partial ledger updates on failure.

Automated Pytest invariant tests (`tests/test_financial_and_risk.py`, `tests/test_compliance_and_invariants.py`) explicitly verify restricted assets, stale/invalid prices, insufficient cash, cross-client isolation, duplicate execution, and full 50-client 504-day zero-breach execution.

## 6. Empirical Benchmarks & Performance Metrics
- **Environment**: Python 3.11.9, Windows, SQLite (in-memory/WAL), 50 clients × 504 trading days (25,200 client-days).
- **Automated Test Verification**:
  - 10/10 unit & invariant tests passed in **0.48s**.
  - Full 50-client, 504-day integration simulation test (`test_full_50_client_two_year_simulation_zero_breaches`) passed in **27.90s** with **0 compliance breaches**, positive executed trades, non-negative cash across all 50 accounts, and injected stress probes blocked.
  - Frontend production bundle (`tsc && vite build`) compiled cleanly in **5.67s**.
  - *[Run `python -m scripts.benchmark` locally for full API P50/P95 latency and Sharpe/return breakdown on target hardware.]*

## 7. Trade-Off Analysis & Scalability Limits
- **Trade-Offs**: Synchronous SQLite + single-process orchestration simplifies transactional safety at 50 clients, whereas asynchronous message queues would add eventual-consistency complexity.
- **10× Scale Bottlenecks (500+ clients / 5,000+ days)**: SQLite single-writer lock contention and sequential per-client loop execution.
- **Remediation**: Partition clients across PostgreSQL shards by `client_id`, parallelize daily `process_client_day` across worker pools per client shard, and batch `PortfolioSnapshot` writes via `COPY`.

## 8. AI Assistance Audit Log (Mandatory)
- **Tools Used**: Google Antigravity AI coding assistant (Gemini 4 Hydrogen).
- **Flawed Logic Diagnosed & Fixed**: During invariant testing, `ComplianceEngine.validate_and_record()` added `ComplianceCheck` to a SQLAlchemy session configured with `autoflush=False`. Consequently, `ExecutionEngine.execute_order()` failed to locate the newly created `ComplianceCheck` row when queried within the same transaction, falsely raising `ComplianceViolationError`. **Fix**: Added an explicit `self.db.flush()` inside `ComplianceEngine.validate_and_record()` and ordered `Order` flushes prior to child `ComplianceCheck` inserts to satisfy SQLite foreign-key enforcement.

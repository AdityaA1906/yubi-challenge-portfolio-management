# Yubi Autonomous Portfolio Management System (Problem 5)

An institutional-grade, multi-agent **Autonomous Portfolio Management System** managing **50 independent client investment accounts** continuously across a **deterministic two-year (504 trading days) horizon** with **zero compliance breaches** and **zero unsuitable executed trades**.

## Features

- **8-Agent Deterministic Orchestration**:
  1. `ClientProfilingAgent`: Reads client capital, horizon, risk tolerance, and policy constraints.
  2. `MarketIntelligenceAgent`: Analyses asset prices, 20-day rolling volatility, and market regimes (`Bull`, `HighVolatility`, `Crash`, `Bear`, `Recovery`).
  3. `PortfolioAnalysisAgent`: Evaluates mark-to-market NAV, unrealized P&L, and allocation drift.
  4. `AssetAllocationAgent`: Generates rebalancing order proposals with bounded regime-aware tilts.
  5. `RiskManagementAgent`: Computes Volatility, Sharpe, Max Drawdown, VaR (95%), CVaR (95%), HHI concentration, and enforces risk gates.
  6. `ComplianceAgent`: Independently validates every proposed order against 11 deterministic rules in fail-closed mode.
  7. `ExecutionAgent`: Atomically executes only compliance-approved orders with idempotency keys, slippage, and transaction costs.
  8. `MonitoringAgent`: Detects allocation drift, drawdown breaches, invalid/stale market prices, and execution failures.
- **50 Isolated Client Accounts**: Spanning `Conservative`, `Moderate`, `Balanced`, `Growth`, and `Aggressive` risk profiles with distinct capital, sector/ticker restrictions, concentration caps, and liquidity reserves.
- **Deterministic Financial & Risk Engine**: `Decimal`-precision monetary accounting (`ROUND_HALF_UP`), transaction costs (10 bps), slippage (5 bps), and NumPy-powered risk analytics.
- **Fail-Closed Compliance Invariants**:
  - No trade without compliance approval
  - No duplicate trade execution (idempotency keys)
  - No negative cash balance or liquidity reserve breach
  - No cross-client transactions
  - No restricted asset purchases
  - No execution on missing, invalid, or stale market prices
  - Atomic database transactions with rollback on failure
- **Institutional Wealth Dashboard**: React + TypeScript + Vite + Recharts UI with Overview, Clients & Portfolios, Agent Monitoring, Compliance Centre, and Simulation Centre.

## Architecture & Execution Flow

### Daily Multi-Agent Execution Flow
```
MarketPrice (504 Days)
   │
   ▼
[1. MarketIntelligenceAgent] ──► Regime (Bull/HighVol/Crash/Bear/Recovery) + Validated Prices
   │
   ▼ (For each of 50 isolated clients)
[2. ClientProfilingAgent]    ──► Policy, Target Weights, Restricted Assets, Caps
   │
   ▼
[3. PortfolioAnalysisAgent]  ──► Mark-to-Market NAV, Unrealized P&L, Class Drift
   │
   ▼ (If max_drift >= threshold)
[4. AssetAllocationAgent]    ──► Bounded Rebalance Order Proposals (SELL then BUY)
   │
   ▼
[5. RiskManagementAgent]     ──► VaR, CVaR, Volatility & Drawdown Risk Gate
   │
   ▼ (Approved only)
[6. ComplianceAgent]         ──► 11-Rule Deterministic Fail-Closed Validation
   │
   ▼ (APPROVED + ComplianceCheck persisted)
[7. ExecutionAgent]          ──► Atomic Ledger Update + Idempotency + Costs/Slippage
   │
   ▼
[8. MonitoringAgent]         ──► Drift, Drawdown & Price Anomaly Audit Alerts
```

```
yubi-challenge-portfolio-management/
├── README.md
├── SUBMISSION.md
├── Dockerfile
├── docker-compose.yml
├── Makefile
├── requirements.txt
├── src/
│   ├── agents/          # 8 specialized agents + MultiAgentOrchestrator
│   ├── api/             # FastAPI routes, lifespan auto-seeding, exception handling
│   ├── compliance/      # Fail-closed deterministic ComplianceEngine
│   ├── core/            # Pydantic Settings, structured JSON logging, exceptions
│   ├── database/        # SQLAlchemy ORM models, session management, repository
│   ├── execution/       # Atomic ExecutionEngine with idempotency
│   ├── financial/       # Decimal valuation, P&L, returns, trade cost calculators
│   ├── models/          # Pydantic request/response schemas
│   ├── risk/            # Volatility, Sharpe, Drawdown, VaR, CVaR, HHI, RiskGate
│   └── simulation/      # Seeded 2-year market/client generator & SimulationEngine
├── frontend/            # React + Vite + TypeScript + Recharts dashboard
├── scripts/             # Benchmark runner
└── tests/               # Pytest unit, invariant, compliance, and API tests
```

## Quick Start (One-Command Execution)

### Option 1: Docker Compose (Recommended)
```bash
docker compose up --build
```
The application builds both frontend and backend, initializes SQLite automatically, seeds 50 clients and 2 years of market data, runs the initial 504-day simulation, and serves the dashboard + Swagger API at:
- **Dashboard**: `http://localhost:8000`
- **API Docs (Swagger)**: `http://localhost:8000/docs`

### Option 2: Local Execution (`make run`)
```bash
pip install -r requirements.txt
cd frontend && npm ci && npm run build && cd ..
make run
```

### Option 3: Vercel Full-Stack Deployment
The repository includes [vercel.json](vercel.json) and [api/index.py](api/index.py) configured for Vercel's static Vite build (`frontend/dist`) + Python FastAPI Serverless Function (`/api/*` -> `api/index.py` with `/tmp/portfolio.db` cold-start seeding). Import `AdityaA1906/yubi-challenge-portfolio-management` in Vercel (`https://vercel.com/new`) and click **Deploy**.

## Testing & Verification

Run the full Pytest suite (unit, compliance invariant, idempotency, client isolation, API integration, and 50-client simulation tests):
```bash
python -m pytest -v
```

## Benchmarking

Run the quantitative and API latency benchmark:
```bash
python -m scripts.benchmark
```

Latest observed benchmark (Python 3.11.9, Windows 10, seed `42`, 50 clients × 504 trading days):
- **Simulation Runtime**: `20.01s` (`0.70 ms` avg per client-day, `1,259.7 client-days/s`)
- **Orders / Trades**: `3,831` proposed, `2,226` executed, `1,605` rejected, **`0` compliance breaches**
- **Portfolio Metrics**: `+0.61%` avg return (`+0.58%` median), `14.29%` avg max drawdown, `-0.359` avg Sharpe
- **API Latency**: `P50 = 9.76 ms`, `P95 = 35.20 ms`

## Key API Endpoints

- `GET /api/v1/health` — Service health check
- `GET /api/v1/dashboard/summary` — Aggregate AUM, returns, trades, compliance breaches
- `GET /api/v1/clients` — Searchable/filterable list of 50 clients
- `GET /api/v1/clients/{id}` — Client holdings, policy, and allocation
- `GET /api/v1/clients/{id}/performance` — Daily NAV, returns, and drawdown series
- `GET /api/v1/clients/{id}/risk` — Sharpe, volatility, VaR, CVaR, HHI, beta
- `GET /api/v1/agents/status` & `/api/v1/agents/decisions` — Agent telemetry
- `GET /api/v1/compliance/checks` & `/api/v1/audit/events` — Compliance & audit trail
- `POST /api/v1/simulation/run` — Trigger a configurable 2-year simulation

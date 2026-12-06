const API_BASE = '/api/v1';

async function fetchJson<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || 'API request failed');
  }
  return res.json();
}

export interface DashboardSummary {
  total_aum: number;
  total_initial_capital: number;
  aggregate_return_pct: number;
  total_clients: number;
  total_executed_trades: number;
  rejected_orders: number;
  compliance_breaches: number;
  avg_sharpe_ratio: number;
  avg_max_drawdown_pct: number;
  latest_simulation_id: string | null;
  latest_simulation_status: string | null;
  allocation_summary: Record<string, number>;
  risk_profile_distribution: Record<string, number>;
}

export interface ClientSummary {
  id: string;
  name: string;
  email: string;
  risk_profile: string;
  initial_capital: number;
  current_value: number;
  cash_balance: number;
  total_return_pct: number;
  current_drawdown_pct: number;
  investment_horizon_years: number;
  investment_objective: string;
}

export interface ClientDetail extends ClientSummary {
  realized_pnl: number;
  unrealized_pnl: number;
  policy: {
    target_equity_pct: number;
    target_bonds_pct: number;
    target_gold_pct: number;
    target_cash_pct: number;
    max_single_asset_pct: number;
    max_equity_pct: number;
    min_cash_pct: number;
    max_drawdown_pct: number;
    max_volatility_pct: number;
    rebalance_threshold_pct: number;
    restricted_assets: string[];
    liquidity_requirement_pct: number;
  };
  holdings: Array<{
    ticker: string;
    name: string;
    asset_class: string;
    quantity: number;
    avg_cost: number;
    market_price: number;
    market_value: number;
    unrealized_pnl: number;
    weight_pct: number;
  }>;
  allocation: Record<string, number>;
}

export interface PortfolioSnapshot {
  snapshot_date: string;
  total_value: number;
  cash_balance: number;
  daily_return: number;
  cumulative_return: number;
  drawdown: number;
  volatility_annualized: number;
  var_95: number;
  equity_pct: number;
  bonds_pct: number;
  gold_pct: number;
  cash_pct: number;
}

export interface RiskAnalytics {
  client_id: string;
  annualized_volatility: number;
  sharpe_ratio: number;
  max_drawdown: number;
  current_drawdown: number;
  var_95: number;
  cvar_95: number;
  herfindahl_concentration: number;
  diversification_score: number;
  beta_to_market: number;
}

export interface TransactionItem {
  id: string;
  order_id: string;
  client_id: string;
  ticker: string;
  side: string;
  quantity: number;
  executed_price: number;
  gross_amount: number;
  transaction_cost: number;
  slippage_cost: number;
  net_cash_impact: number;
  realized_pnl: number;
  trade_date: string;
}

export interface AgentStatusItem {
  name: string;
  role: string;
  status: string;
  recent_decisions: number;
  recent_blocks: number;
}

export interface AgentDecisionItem {
  id: number;
  agent_name: string;
  client_id: string | null;
  decision_date: string;
  action: string;
  status: string;
  summary: string;
  latency_ms: number;
}

export interface ComplianceCheckItem {
  id: number;
  order_id: string;
  client_id: string;
  ticker: string | null;
  side: string | null;
  order_status: string | null;
  check_date: string;
  passed: boolean;
  rules_evaluated: string[];
  violated_rules: string[];
  reason: string;
}

export interface AuditEventItem {
  id: number;
  event_type: string;
  client_id: string | null;
  order_id: string | null;
  actor: string;
  severity: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface SimulationRunItem {
  id: string;
  status: string;
  seed: number;
  total_days: number;
  days_processed: number;
  rebalance_threshold: number;
  total_clients: number;
  total_orders: number;
  executed_trades: number;
  rejected_orders: number;
  compliance_breaches: number;
  runtime_seconds: number;
  avg_client_ms: number;
  summary: Record<string, number>;
  started_at: string;
  completed_at: string | null;
}

export interface BenchmarkItem {
  name: string;
  category: string;
  count: number;
  return_pct: number;
}

export interface BenchmarksResponse {
  client_cohorts: BenchmarkItem[];
  market_indices: BenchmarkItem[];
}

export interface MarketRegimePoint {
  date: string;
  spy_price: number;
  daily_return_pct: number;
  volatility_20d_pct: number;
  regime: string;
}

export const api = {
  getDashboardSummary: () => fetchJson<DashboardSummary>('/dashboard/summary'),
  getClients: (search?: string, riskProfile?: string) => {
    const params = new URLSearchParams();
    if (search) params.set('search', search);
    if (riskProfile && riskProfile !== 'ALL') params.set('risk_profile', riskProfile);
    const qs = params.toString();
    return fetchJson<ClientSummary[]>(`/clients${qs ? `?${qs}` : ''}`);
  },
  getClientDetail: (id: string) => fetchJson<ClientDetail>(`/clients/${id}`),
  getClientPerformance: (id: string) => fetchJson<PortfolioSnapshot[]>(`/clients/${id}/performance`),
  getClientRisk: (id: string) => fetchJson<RiskAnalytics>(`/clients/${id}/risk`),
  getClientTransactions: (id: string) => fetchJson<TransactionItem[]>(`/clients/${id}/transactions`),
  getAgentsStatus: () => fetchJson<AgentStatusItem[]>('/agents/status'),
  getAgentDecisions: (agentName?: string) => {
    const qs = agentName && agentName !== 'ALL' ? `?agent_name=${encodeURIComponent(agentName)}` : '';
    return fetchJson<AgentDecisionItem[]>(`/agents/decisions${qs}`);
  },
  getComplianceChecks: (passed?: string) => {
    const qs = passed === 'true' || passed === 'false' ? `?passed=${passed}` : '';
    return fetchJson<ComplianceCheckItem[]>(`/compliance/checks${qs}`);
  },
  getAuditEvents: () => fetchJson<AuditEventItem[]>('/audit/events'),
  getSimulations: () => fetchJson<SimulationRunItem[]>('/simulation/runs'),
  getBenchmarks: () => fetchJson<BenchmarksResponse>('/benchmarks'),
  getMarketRegimes: () => fetchJson<MarketRegimePoint[]>('/market/regimes'),
  runSimulation: (payload: {
    seed: number;
    total_days: number;
    rebalance_threshold: number;
    include_stress_scenarios: boolean;
  }) =>
    fetchJson<SimulationRunItem>('/simulation/run', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};

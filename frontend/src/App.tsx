import { useEffect, useState } from 'react';
import {
  Activity,
  BarChart3,
  Bot,
  LayoutDashboard,
  Play,
  RefreshCw,
  ShieldCheck,
  Users,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  AgentDecisionItem,
  AgentStatusItem,
  AuditEventItem,
  BenchmarksResponse,
  ClientDetail,
  ClientSummary,
  ComplianceCheckItem,
  DashboardSummary,
  MarketRegimePoint,
  PortfolioSnapshot,
  RiskAnalytics,
  SimulationRunItem,
  TransactionItem,
  api,
} from './api';

type Tab = 'overview' | 'clients' | 'agents' | 'compliance' | 'simulation';

const COLORS = ['#3b82f6', '#10b981', '#f59e0b', '#8b5cf6', '#ec4899'];

const fmtUSD = (v: number) =>
  new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(v);

const fmtPct = (v: number) => `${v >= 0 ? '+' : ''}${v.toFixed(2)}%`;

export default function App() {
  const [tab, setTab] = useState<Tab>('overview');
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [clients, setClients] = useState<ClientSummary[]>([]);
  const [selectedClientId, setSelectedClientId] = useState<string>('CLI-001');
  const [clientDetail, setClientDetail] = useState<ClientDetail | null>(null);
  const [clientPerf, setClientPerf] = useState<PortfolioSnapshot[]>([]);
  const [clientRisk, setClientRisk] = useState<RiskAnalytics | null>(null);
  const [clientTxs, setClientTxs] = useState<TransactionItem[]>([]);
  const [agentsStatus, setAgentsStatus] = useState<AgentStatusItem[]>([]);
  const [agentDecisions, setAgentDecisions] = useState<AgentDecisionItem[]>([]);
  const [complianceChecks, setComplianceChecks] = useState<ComplianceCheckItem[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEventItem[]>([]);
  const [simulations, setSimulations] = useState<SimulationRunItem[]>([]);
  const [benchmarks, setBenchmarks] = useState<BenchmarksResponse | null>(null);
  const [regimes, setRegimes] = useState<MarketRegimePoint[]>([]);

  const [search, setSearch] = useState('');
  const [riskFilter, setRiskFilter] = useState('ALL');
  const [agentFilter, setAgentFilter] = useState('ALL');
  const [complianceFilter, setComplianceFilter] = useState('ALL');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Simulation controls
  const [simSeed, setSimSeed] = useState(42);
  const [simDays, setSimDays] = useState(504);
  const [simThreshold, setSimThreshold] = useState(0.05);
  const [simRunning, setSimRunning] = useState(false);

  const loadAll = async () => {
    setLoading(true);
    setError(null);
    try {
      const [sumData, cliData, agStat, simData, benchData, regData] = await Promise.all([
        api.getDashboardSummary(),
        api.getClients(),
        api.getAgentsStatus(),
        api.getSimulations(),
        api.getBenchmarks(),
        api.getMarketRegimes(),
      ]);
      setSummary(sumData);
      setClients(cliData);
      setAgentsStatus(agStat);
      setSimulations(simData);
      setBenchmarks(benchData);
      setRegimes(regData);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load dashboard data');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  useEffect(() => {
    if (!selectedClientId) return;
    Promise.all([
      api.getClientDetail(selectedClientId),
      api.getClientPerformance(selectedClientId),
      api.getClientRisk(selectedClientId),
      api.getClientTransactions(selectedClientId),
    ])
      .then(([det, perf, risk, txs]) => {
        setClientDetail(det);
        setClientPerf(perf);
        setClientRisk(risk);
        setClientTxs(txs);
      })
      .catch(() => {});
  }, [selectedClientId]);

  useEffect(() => {
    if (tab === 'agents') {
      api.getAgentDecisions(agentFilter).then(setAgentDecisions).catch(() => {});
    } else if (tab === 'compliance') {
      Promise.all([api.getComplianceChecks(complianceFilter), api.getAuditEvents()])
        .then(([checks, events]) => {
          setComplianceChecks(checks);
          setAuditEvents(events);
        })
        .catch(() => {});
    }
  }, [tab, agentFilter, complianceFilter]);

  const handleRunSimulation = async () => {
    setSimRunning(true);
    setError(null);
    try {
      await api.runSimulation({
        seed: simSeed,
        total_days: simDays,
        rebalance_threshold: simThreshold,
        include_stress_scenarios: true,
      });
      await loadAll();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Simulation failed');
    } finally {
      setSimRunning(false);
    }
  };

  const filteredClients = clients.filter((c) => {
    const matchesRisk = riskFilter === 'ALL' || c.risk_profile === riskFilter;
    const q = search.toLowerCase();
    const matchesSearch =
      !q || c.name.toLowerCase().includes(q) || c.id.toLowerCase().includes(q) || c.email.toLowerCase().includes(q);
    return matchesRisk && matchesSearch;
  });

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-logo">Y</div>
          <div>
            <div className="brand-title">Yubi Wealth</div>
            <div className="brand-sub">Autonomous Portfolio OS</div>
          </div>
        </div>

        <button className={`nav-item ${tab === 'overview' ? 'active' : ''}`} onClick={() => setTab('overview')}>
          <LayoutDashboard size={17} /> Overview
        </button>
        <button className={`nav-item ${tab === 'clients' ? 'active' : ''}`} onClick={() => setTab('clients')}>
          <Users size={17} /> Clients & Portfolios
        </button>
        <button className={`nav-item ${tab === 'agents' ? 'active' : ''}`} onClick={() => setTab('agents')}>
          <Bot size={17} /> Agent Monitoring
        </button>
        <button className={`nav-item ${tab === 'compliance' ? 'active' : ''}`} onClick={() => setTab('compliance')}>
          <ShieldCheck size={17} /> Compliance Centre
        </button>
        <button className={`nav-item ${tab === 'simulation' ? 'active' : ''}`} onClick={() => setTab('simulation')}>
          <Activity size={17} /> Simulation Centre
        </button>

        <div style={{ marginTop: 'auto', padding: '12px 10px', borderTop: '1px solid var(--border)', fontSize: 12, color: 'var(--text-muted)' }}>
          <div>Compliance Gate: <span className="positive">FAIL-CLOSED</span></div>
          <div>Breaches: <span className="positive">{summary?.compliance_breaches ?? 0}</span></div>
        </div>
      </aside>

      <main className="main-content">
        {error && (
          <div className="card" style={{ borderColor: 'var(--accent-crimson)', color: '#fca5a5' }}>
            Error: {error}
          </div>
        )}

        {tab === 'overview' && (
          <>
            <div className="page-header">
              <div>
                <h1 className="page-title">Institutional Portfolio Overview</h1>
                <p className="page-subtitle">Real-time multi-agent wealth management across 50 isolated client accounts</p>
              </div>
              <button className="btn btn-primary" onClick={loadAll} disabled={loading}>
                <RefreshCw size={15} /> Refresh
              </button>
            </div>

            {summary && (
              <>
                <div className="kpi-grid">
                  <div className="kpi-card">
                    <div className="kpi-label">Total AUM</div>
                    <div className="kpi-value">{fmtUSD(summary.total_aum)}</div>
                    <div className="kpi-meta">Initial: {fmtUSD(summary.total_initial_capital)}</div>
                  </div>
                  <div className="kpi-card">
                    <div className="kpi-label">Aggregate Return</div>
                    <div className={`kpi-value ${summary.aggregate_return_pct >= 0 ? 'positive' : 'negative'}`}>
                      {fmtPct(summary.aggregate_return_pct)}
                    </div>
                    <div className="kpi-meta">Across {summary.total_clients} active accounts</div>
                  </div>
                  <div className="kpi-card">
                    <div className="kpi-label">Executed Trades</div>
                    <div className="kpi-value">{summary.total_executed_trades.toLocaleString()}</div>
                    <div className="kpi-meta">Rejected / Blocked: {summary.rejected_orders}</div>
                  </div>
                  <div className="kpi-card">
                    <div className="kpi-label">Compliance Breaches</div>
                    <div className={`kpi-value ${summary.compliance_breaches === 0 ? 'positive' : 'negative'}`}>
                      {summary.compliance_breaches}
                    </div>
                    <div className="kpi-meta">100% deterministic policy gate</div>
                  </div>
                  <div className="kpi-card">
                    <div className="kpi-label">Avg Sharpe Ratio</div>
                    <div className="kpi-value">{summary.avg_sharpe_ratio.toFixed(3)}</div>
                    <div className="kpi-meta">Avg Max DD: {summary.avg_max_drawdown_pct.toFixed(2)}%</div>
                  </div>
                </div>

                <div className="grid-equal">
                  <div className="card">
                    <div className="card-title">
                      <span>Aggregate Asset Allocation (%)</span>
                      <BarChart3 size={16} color="#94a3b8" />
                    </div>
                    <div style={{ height: 260 }}>
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart
                          data={Object.entries(summary.allocation_summary).map(([name, value]) => ({ name, value }))}
                        >
                          <CartesianGrid strokeDasharray="3 3" stroke="#263248" />
                          <XAxis dataKey="name" stroke="#94a3b8" />
                          <YAxis stroke="#94a3b8" unit="%" />
                          <Tooltip contentStyle={{ background: '#121826', border: '1px solid #263248' }} />
                          <Bar dataKey="value" fill="#3b82f6" radius={[6, 6, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </div>

                  <div className="card">
                    <div className="card-title">
                      <span>Client Risk Profile Distribution</span>
                      <span className="badge badge-blue">{summary.total_clients} Clients</span>
                    </div>
                    <div style={{ height: 260 }}>
                      <ResponsiveContainer width="100%" height="100%">
                        <PieChart>
                          <Pie
                            data={Object.entries(summary.risk_profile_distribution).map(([name, value]) => ({ name, value }))}
                            dataKey="value"
                            nameKey="name"
                            cx="50%"
                            cy="50%"
                            outerRadius={88}
                            label={({ name, value }) => `${name}: ${value}`}
                          >
                            {Object.keys(summary.risk_profile_distribution).map((_, idx) => (
                              <Cell key={idx} fill={COLORS[idx % COLORS.length]} />
                            ))}
                          </Pie>
                          <Tooltip contentStyle={{ background: '#121826', border: '1px solid #263248' }} />
                        </PieChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                </div>
              </>
            )}
          </>
        )}

        {tab === 'clients' && (
          <>
            <div className="page-header">
              <div>
                <h1 className="page-title">Client Accounts & Portfolio Analytics</h1>
                <p className="page-subtitle">50 isolated portfolios with individualized policies, holdings, and risk metrics</p>
              </div>
              <div className="controls-row">
                <input
                  className="input"
                  placeholder="Search client ID or name..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
                <select className="select" value={riskFilter} onChange={(e) => setRiskFilter(e.target.value)}>
                  <option value="ALL">All Risk Profiles</option>
                  <option value="Conservative">Conservative</option>
                  <option value="Moderate">Moderate</option>
                  <option value="Balanced">Balanced</option>
                  <option value="Growth">Growth</option>
                  <option value="Aggressive">Aggressive</option>
                </select>
              </div>
            </div>

            {clientDetail && (
              <div className="card">
                <div className="card-title">
                  <span>
                    {clientDetail.id} — {clientDetail.name}{' '}
                    <span className="badge badge-blue">{clientDetail.risk_profile}</span>
                  </span>
                  <span className="tabular" style={{ fontSize: 14 }}>
                    NAV: <strong>{fmtUSD(clientDetail.current_value)}</strong> ({fmtPct(clientDetail.total_return_pct)})
                  </span>
                </div>

                <div className="kpi-grid">
                  <div className="kpi-card">
                    <div className="kpi-label">Sharpe / Volatility</div>
                    <div className="kpi-value" style={{ fontSize: 18 }}>
                      {clientRisk?.sharpe_ratio.toFixed(2) ?? '—'} / {((clientRisk?.annualized_volatility ?? 0) * 100).toFixed(1)}%
                    </div>
                  </div>
                  <div className="kpi-card">
                    <div className="kpi-label">Max Drawdown</div>
                    <div className="kpi-value negative" style={{ fontSize: 18 }}>
                      {((clientRisk?.max_drawdown ?? 0) * 100).toFixed(2)}%
                    </div>
                  </div>
                  <div className="kpi-card">
                    <div className="kpi-label">95% VaR / CVaR (Daily)</div>
                    <div className="kpi-value" style={{ fontSize: 18 }}>
                      {((clientRisk?.var_95 ?? 0) * 100).toFixed(2)}% / {((clientRisk?.cvar_95 ?? 0) * 100).toFixed(2)}%
                    </div>
                  </div>
                  <div className="kpi-card">
                    <div className="kpi-label">Restricted Assets</div>
                    <div className="kpi-value" style={{ fontSize: 15 }}>
                      {clientDetail.policy.restricted_assets.length > 0
                        ? clientDetail.policy.restricted_assets.join(', ')
                        : 'None'}
                    </div>
                  </div>
                </div>

                <div className="grid-equal">
                  <div>
                    <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 8 }}>2-Year Portfolio NAV Curve</div>
                    <div style={{ height: 220 }}>
                      <ResponsiveContainer width="100%" height="100%">
                        <AreaChart data={clientPerf.filter((_, i) => i % 4 === 0 || i === clientPerf.length - 1)}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#263248" />
                          <XAxis dataKey="snapshot_date" stroke="#64748b" tick={{ fontSize: 11 }} />
                          <YAxis stroke="#64748b" domain={['auto', 'auto']} tickFormatter={(v) => `$${(v / 1000).toFixed(0)}k`} />
                          <Tooltip contentStyle={{ background: '#121826', border: '1px solid #263248' }} />
                          <Area type="monotone" dataKey="total_value" stroke="#3b82f6" fill="rgba(59,130,246,0.2)" />
                        </AreaChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                  <div>
                    <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 8 }}>Drawdown (%)</div>
                    <div style={{ height: 220 }}>
                      <ResponsiveContainer width="100%" height="100%">
                        <AreaChart data={clientPerf.filter((_, i) => i % 4 === 0 || i === clientPerf.length - 1)}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#263248" />
                          <XAxis dataKey="snapshot_date" stroke="#64748b" tick={{ fontSize: 11 }} />
                          <YAxis stroke="#64748b" tickFormatter={(v) => `${(v * 100).toFixed(1)}%`} />
                          <Tooltip contentStyle={{ background: '#121826', border: '1px solid #263248' }} />
                          <Area type="monotone" dataKey="drawdown" stroke="#ef4444" fill="rgba(239,68,68,0.2)" />
                        </AreaChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                </div>

                <div className="grid-equal" style={{ marginTop: 14 }}>
                  <div className="table-wrap">
                    <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 8 }}>Current Holdings</div>
                    <table>
                      <thead>
                        <tr><th>Ticker</th><th>Class</th><th>Qty</th><th>Price</th><th>Value</th><th>Weight</th></tr>
                      </thead>
                      <tbody>
                        {clientDetail.holdings.map((h) => (
                          <tr key={h.ticker}>
                            <td><strong>{h.ticker}</strong></td>
                            <td>{h.asset_class}</td>
                            <td className="tabular">{h.quantity.toFixed(2)}</td>
                            <td className="tabular">${h.market_price.toFixed(2)}</td>
                            <td className="tabular">{fmtUSD(h.market_value)}</td>
                            <td className="tabular">{h.weight_pct.toFixed(1)}%</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="table-wrap">
                    <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 8 }}>Recent Executed Trades</div>
                    <table>
                      <thead>
                        <tr><th>Date</th><th>Side</th><th>Ticker</th><th>Qty</th><th>Price</th><th>Net Cash</th></tr>
                      </thead>
                      <tbody>
                        {clientTxs.slice(0, 8).map((t) => (
                          <tr key={t.id}>
                            <td>{t.trade_date}</td>
                            <td><span className={`badge ${t.side === 'BUY' ? 'badge-blue' : 'badge-amber'}`}>{t.side}</span></td>
                            <td><strong>{t.ticker}</strong></td>
                            <td className="tabular">{t.quantity.toFixed(2)}</td>
                            <td className="tabular">${t.executed_price.toFixed(2)}</td>
                            <td className="tabular">{fmtUSD(t.net_cash_impact)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            )}

            <div className="card">
              <div className="card-title">All Clients ({filteredClients.length})</div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Client ID</th><th>Name</th><th>Risk Profile</th><th>Initial Capital</th>
                      <th>Current NAV</th><th>Return</th><th>Drawdown</th><th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredClients.map((c) => (
                      <tr key={c.id} style={{ background: c.id === selectedClientId ? 'rgba(59,130,246,0.08)' : undefined }}>
                        <td><strong>{c.id}</strong></td>
                        <td>{c.name}</td>
                        <td><span className="badge badge-purple">{c.risk_profile}</span></td>
                        <td className="tabular">{fmtUSD(c.initial_capital)}</td>
                        <td className="tabular">{fmtUSD(c.current_value)}</td>
                        <td className={`tabular ${c.total_return_pct >= 0 ? 'positive' : 'negative'}`}>{fmtPct(c.total_return_pct)}</td>
                        <td className="tabular">{c.current_drawdown_pct.toFixed(2)}%</td>
                        <td>
                          <button className="btn btn-primary" style={{ padding: '4px 10px', fontSize: 12 }} onClick={() => setSelectedClientId(c.id)}>
                            Inspect
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        )}

        {tab === 'agents' && (
          <>
            <div className="page-header">
              <div>
                <h1 className="page-title">Multi-Agent Monitoring</h1>
                <p className="page-subtitle">8 specialized autonomous agents orchestrated in deterministic sequence</p>
              </div>
              <select className="select" value={agentFilter} onChange={(e) => setAgentFilter(e.target.value)}>
                <option value="ALL">All Agents</option>
                {agentsStatus.map((a) => (
                  <option key={a.name} value={a.name}>{a.name}</option>
                ))}
              </select>
            </div>

            <div className="kpi-grid">
              {agentsStatus.map((a) => (
                <div className="kpi-card" key={a.name}>
                  <div className="card-title" style={{ marginBottom: 6 }}>
                    <span style={{ fontSize: 13 }}>{a.name}</span>
                    <span className="badge badge-green">{a.status}</span>
                  </div>
                  <div style={{ fontSize: 12, color: 'var(--text-secondary)', minHeight: 36 }}>{a.role}</div>
                  <div className="kpi-meta" style={{ marginTop: 8 }}>
                    Recent: {a.recent_decisions} | Blocks: {a.recent_blocks}
                  </div>
                </div>
              ))}
            </div>

            <div className="card">
              <div className="card-title">Recent Agent Decisions</div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>Date</th><th>Agent</th><th>Client</th><th>Action</th><th>Status</th><th>Summary</th><th>Latency</th></tr>
                  </thead>
                  <tbody>
                    {agentDecisions.slice(0, 60).map((d) => (
                      <tr key={d.id}>
                        <td>{d.decision_date}</td>
                        <td><strong>{d.agent_name}</strong></td>
                        <td>{d.client_id || 'MARKET'}</td>
                        <td>{d.action}</td>
                        <td>
                          <span className={`badge ${d.status === 'SUCCESS' ? 'badge-green' : d.status === 'WARNING' ? 'badge-amber' : 'badge-red'}`}>
                            {d.status}
                          </span>
                        </td>
                        <td>{d.summary}</td>
                        <td className="tabular">{d.latency_ms.toFixed(2)} ms</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        )}

        {tab === 'compliance' && (
          <>
            <div className="page-header">
              <div>
                <h1 className="page-title">Compliance & Audit Centre</h1>
                <p className="page-subtitle">Deterministic fail-closed policy enforcement and immutable audit trail</p>
              </div>
              <select className="select" value={complianceFilter} onChange={(e) => setComplianceFilter(e.target.value)}>
                <option value="ALL">All Checks</option>
                <option value="false">Rejected / Blocked Only</option>
                <option value="true">Approved Only</option>
              </select>
            </div>

            <div className="card">
              <div className="card-title">Compliance Checks ({complianceChecks.length})</div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>Date</th><th>Order</th><th>Client</th><th>Trade</th><th>Verdict</th><th>Violated Rules</th><th>Reason</th></tr>
                  </thead>
                  <tbody>
                    {complianceChecks.slice(0, 50).map((c) => (
                      <tr key={c.id}>
                        <td>{c.check_date}</td>
                        <td className="tabular">{c.order_id}</td>
                        <td>{c.client_id}</td>
                        <td>{c.side} {c.ticker}</td>
                        <td>
                          <span className={`badge ${c.passed ? 'badge-green' : 'badge-red'}`}>
                            {c.passed ? 'APPROVED' : 'REJECTED'}
                          </span>
                        </td>
                        <td>{c.violated_rules.join(', ') || '—'}</td>
                        <td>{c.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="card">
              <div className="card-title">Audit Trail ({auditEvents.length})</div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>Event Type</th><th>Actor</th><th>Client</th><th>Severity</th><th>Details</th></tr>
                  </thead>
                  <tbody>
                    {auditEvents.slice(0, 40).map((e) => (
                      <tr key={e.id}>
                        <td><strong>{e.event_type}</strong></td>
                        <td>{e.actor}</td>
                        <td>{e.client_id || 'SYSTEM'}</td>
                        <td>
                          <span className={`badge ${e.severity === 'INFO' ? 'badge-blue' : 'badge-amber'}`}>{e.severity}</span>
                        </td>
                        <td style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{JSON.stringify(e.details)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        )}

        {tab === 'simulation' && (
          <>
            <div className="page-header">
              <div>
                <h1 className="page-title">Simulation & Benchmark Centre</h1>
                <p className="page-subtitle">Run deterministic 2-year multi-agent simulations with stress probes</p>
              </div>
            </div>

            <div className="card">
              <div className="card-title">Configure & Launch Simulation</div>
              <div className="controls-row">
                <label style={{ fontSize: 12 }}>
                  Seed:{' '}
                  <input className="input" type="number" value={simSeed} onChange={(e) => setSimSeed(Number(e.target.value))} style={{ width: 90 }} />
                </label>
                <label style={{ fontSize: 12 }}>
                  Trading Days:{' '}
                  <input className="input" type="number" value={simDays} onChange={(e) => setSimDays(Number(e.target.value))} style={{ width: 90 }} />
                </label>
                <label style={{ fontSize: 12 }}>
                  Drift Threshold:{' '}
                  <input className="input" type="number" step="0.01" value={simThreshold} onChange={(e) => setSimThreshold(Number(e.target.value))} style={{ width: 90 }} />
                </label>
                <button className="btn btn-primary" onClick={handleRunSimulation} disabled={simRunning}>
                  <Play size={15} /> {simRunning ? 'Running 2-Year Simulation...' : 'Run Simulation'}
                </button>
              </div>
            </div>

            <div className="card">
              <div className="card-title">Simulation Runs & Empirical Benchmarks</div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Run ID</th><th>Status</th><th>Days</th><th>Executed</th><th>Rejected</th>
                      <th>Breaches</th><th>Runtime</th><th>Avg Client</th><th>Avg Sharpe</th><th>Avg Return</th>
                    </tr>
                  </thead>
                  <tbody>
                    {simulations.map((s) => (
                      <tr key={s.id}>
                        <td><strong>{s.id}</strong></td>
                        <td><span className={`badge ${s.status === 'COMPLETED' ? 'badge-green' : 'badge-amber'}`}>{s.status}</span></td>
                        <td className="tabular">{s.days_processed}/{s.total_days}</td>
                        <td className="tabular">{s.executed_trades}</td>
                        <td className="tabular">{s.rejected_orders}</td>
                        <td className={`tabular ${s.compliance_breaches === 0 ? 'positive' : 'negative'}`}>{s.compliance_breaches}</td>
                        <td className="tabular">{s.runtime_seconds.toFixed(2)}s</td>
                        <td className="tabular">{s.avg_client_ms.toFixed(3)} ms</td>
                        <td className="tabular">{s.summary.avg_sharpe_ratio ?? '—'}</td>
                        <td className="tabular">{s.summary.avg_return_pct !== undefined ? `${s.summary.avg_return_pct}%` : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="grid-equal">
              <div className="card">
                <div className="card-title">Cohort Returns vs Market Benchmarks (%)</div>
                <div style={{ height: 260 }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={[...(benchmarks?.client_cohorts ?? []), ...(benchmarks?.market_indices ?? [])]}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#263248" />
                      <XAxis dataKey="name" stroke="#94a3b8" tick={{ fontSize: 10 }} />
                      <YAxis stroke="#94a3b8" unit="%" />
                      <Tooltip contentStyle={{ background: '#121826', border: '1px solid #263248' }} />
                      <Bar dataKey="return_pct" fill="#10b981" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="card">
                <div className="card-title">2-Year Market Regime & Crash Stress Profile (SPY)</div>
                <div style={{ height: 260 }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={regimes.filter((_, i) => i % 4 === 0 || i === regimes.length - 1)}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#263248" />
                      <XAxis dataKey="date" stroke="#64748b" tick={{ fontSize: 10 }} />
                      <YAxis stroke="#64748b" domain={['auto', 'auto']} />
                      <Tooltip contentStyle={{ background: '#121826', border: '1px solid #263248' }} />
                      <Area type="monotone" dataKey="spy_price" stroke="#f59e0b" fill="rgba(245,158,11,0.2)" />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          </>
        )}
      </main>
    </div>
  );
}

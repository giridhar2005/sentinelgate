import { type FormEvent, type ReactNode, useEffect, useMemo, useState } from "react";
import {
  Activity,
  ArrowDownToLine,
  ArrowRight,
  Check,
  ChevronDown,
  CircleAlert,
  CircleCheck,
  CircleHelp,
  Database,
  ExternalLink,
  Eye,
  EyeOff,
  KeyRound,
  LockKeyhole,
  Moon,
  Pause,
  Play,
  RefreshCw,
  Server,
  Shield,
  Sun,
  Terminal,
  X,
} from "lucide-react";
import { apiFetch, setAdminToken } from "./api";
import { ApiError } from "./api";
import { DashboardData, RequestMetric, useMetrics } from "./hooks/useMetrics";
import { VirtualKeysModal } from "./components/VirtualKeysModal";
import "./index.css";

const money = (value: number | undefined, digits = 2) =>
  typeof value === "number" && Number.isFinite(value)
    ? new Intl.NumberFormat(undefined, { style: "currency", currency: "USD", minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value)
    : "—";

const count = (value: number | undefined) =>
  typeof value === "number" && Number.isFinite(value) ? new Intl.NumberFormat().format(value) : "—";

const timeLabel = (value: string | number) => {
  const date = typeof value === "number" ? new Date(value * 1000) : new Date(value);
  return Number.isNaN(date.getTime()) ? "Time unavailable" : date.toLocaleString();
};

function MetricCard({ label, value, note, icon: Icon }: { label: string; value: string; note: string; icon: typeof Activity }) {
  return (
    <article className="metric-card">
      <div className="metric-heading"><span>{label}</span><Icon size={16} aria-hidden="true" /></div>
      <strong className="metric-value">{value}</strong>
      <span className="metric-note">{note}</span>
    </article>
  );
}

function Empty({ title, detail }: { title: string; detail: string }) {
  return <div className="empty-state"><span className="empty-mark" aria-hidden="true">—</span><strong>{title}</strong><span>{detail}</span></div>;
}

function LatencyChart({ data }: { data: DashboardData["latency"] }) {
  const values = Object.entries(data.histogram ?? {});
  const maximum = Math.max(1, ...values.map(([, value]) => value));
  if (!data.sample_count) return <Empty title="No latency samples" detail="Latency distribution appears after requests are recorded." />;
  return (
    <div className="chart-wrap">
      <div className="chart-summary" aria-label="Measured latency percentiles">
        <span><b>{data.p50_ms.toFixed(1)} ms</b><small>p50</small></span>
        <span><b>{data.p95_ms.toFixed(1)} ms</b><small>p95</small></span>
        <span><b>{data.p99_ms.toFixed(1)} ms</b><small>p99</small></span>
      </div>
      <div className="histogram" role="img" aria-label={`Latency histogram from ${count(data.sample_count)} measured requests`}>
        {values.map(([label, value]) => (
          <div className="histogram-column" key={label}>
            <span className="histogram-count">{count(value)}</span>
            <div className="histogram-track"><div className="histogram-bar" style={{ height: `${Math.max(2, (value / maximum) * 100)}%` }} /></div>
            <span className="histogram-label">{label}</span>
          </div>
        ))}
      </div>
      <p className="chart-caption">Recorded request latency · last 24 hours · {count(data.sample_count)} samples</p>
    </div>
  );
}

function ProviderList({ providers }: { providers: DashboardData["providers"] }) {
  const entries = Object.entries(providers ?? {});
  if (!entries.length) return <Empty title="No providers configured" detail="Provider health is reported when a provider is configured." />;
  return <ul className="provider-list">{entries.map(([name, provider]) => {
    const status = provider.status.toLowerCase();
    const healthy = status === "healthy";
    const label = healthy ? "Circuit closed" : status === "half_open" ? "Testing" : status.replace(/_/g, " ");
    return <li key={name}>
      <span className={`status-dot ${healthy ? "is-good" : status === "cooldown" ? "is-warn" : "is-muted"}`} aria-hidden="true" />
      <span className="provider-name">{name}</span>
      <span className={`status-label ${healthy ? "good-text" : status === "cooldown" ? "warn-text" : ""}`}>{label}</span>
      {provider.cooldown_remaining_sec > 0 && <small className="provider-note">retry in {provider.cooldown_remaining_sec.toFixed(0)}s</small>}
    </li>;
  })}</ul>;
}

function ActivityTable({ rows }: { rows: RequestMetric[] }) {
  const [query, setQuery] = useState("");
  const [outcome, setOutcome] = useState("all");
  const filteredRows = rows.filter((row) => {
    const textMatch = `${row.request_id} ${row.model} ${row.provider} ${row.status}`.toLowerCase().includes(query.trim().toLowerCase());
    const outcomeMatch = outcome === "all" || (outcome === "cache" ? Boolean(row.cache_hit) : !row.cache_hit);
    return textMatch && outcomeMatch;
  });
  if (!rows.length) return <Empty title="No requests recorded" detail="Request metadata will appear here after the gateway handles traffic." />;
  return <><div className="table-filters"><label><span className="sr-only">Filter recent requests</span><input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Filter model, provider or ID" /></label><label><span className="sr-only">Filter request outcome</span><select value={outcome} onChange={(event) => setOutcome(event.target.value)}><option value="all">All outcomes</option><option value="cache">Cache hits</option><option value="provider">Provider requests</option></select></label><span className="filter-count">{filteredRows.length} / {rows.length}</span></div><div className="table-scroll"><table className="data-table">
    <thead><tr><th scope="col">Request</th><th scope="col">Route</th><th scope="col">Outcome</th><th scope="col">Latency</th><th scope="col">Tokens</th><th scope="col">Cost</th><th scope="col">Time</th></tr></thead>
    <tbody>{filteredRows.map((row) => {
      const cached = Boolean(row.cache_hit);
      return <tr key={row.request_id}>
        <td><code>{row.request_id.slice(0, 12)}</code></td>
        <td><span>{row.model || "Unknown model"}</span><small>{row.provider || "Provider unavailable"}</small></td>
        <td><span className={`outcome ${cached ? "outcome-cache" : row.status.toLowerCase().includes("error") ? "outcome-error" : ""}`}>{cached ? "cache hit" : row.status.toLowerCase().replace(/_/g, " ")}</span></td>
        <td>{Number.isFinite(row.latency_ms) ? `${row.latency_ms.toFixed(1)} ms` : "—"}</td>
        <td>{count(row.prompt_tokens + row.completion_tokens)}</td>
        <td>{money(row.cost_usd, 5)}</td>
        <td>{timeLabel(row.timestamp)}</td>
      </tr>;
    })}</tbody>
  </table>{filteredRows.length === 0 && <div className="filter-empty">No recent requests match this filter.</div>}</div></>;
}

function SecurityEvents({ events }: { events: DashboardData["audit"] }) {
  if (!events.length) return <Empty title="No audit events in this window" detail="The event list is scoped to the authenticated reporting principal." />;
  return <ul className="event-list">{events.map((event, index) => {
    const denied = event.outcome.toLowerCase() === "denied" || event.event_type.toLowerCase().includes("block");
    return <li key={`${event.timestamp}-${event.event_type}-${index}`}>
      {denied ? <CircleAlert className="event-icon event-warning" size={17} aria-hidden="true" /> : <CircleCheck className="event-icon event-ok" size={17} aria-hidden="true" />}
      <div className="event-main"><strong>{event.event_type.replace(/\./g, " · ").replace(/_/g, " ")}</strong><span>{event.action} · {event.outcome}</span></div>
      <time>{timeLabel(event.timestamp)}</time>
    </li>;
  })}</ul>;
}

function LocalDemo({ threshold, cacheEnabled, semanticCacheEnabled, embeddingStatus }: { threshold: number | null; cacheEnabled: boolean; semanticCacheEnabled: boolean; embeddingStatus: string }) {
  const initialPrompt = "Explain how SQLite WAL lets readers and a writer make progress at the same time.";
  const [prompt, setPrompt] = useState(initialPrompt);
  const [result, setResult] = useState<{ answer: string; cache: string | null; model: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function send(exactRepeat: boolean) {
    setBusy(true);
    setError(null);
    try {
      const response = await apiFetch("/v1/chat/completions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ model: "gpt-4o-mini", messages: [{ role: "user", content: prompt }], temperature: 0 }),
      });
      const body = await response.json() as { choices?: Array<{ message?: { content?: string } }>; model?: string };
      setResult({
        answer: body.choices?.[0]?.message?.content ?? "The sandbox returned no text content.",
        cache: response.headers.get("X-Cache-Match") ?? response.headers.get("X-Cache"),
        model: body.model ?? "model unavailable",
      });
      if (exactRepeat && !response.headers.get("X-Cache")?.toLowerCase().includes("hit")) setError("The gateway did not report a cache hit for this repeat.");
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "The local sandbox request failed.");
    } finally {
      setBusy(false);
    }
  }

  return <div className="demo-panel">
    <div className="demo-heading"><div><span className="eyebrow">DETERMINISTIC OFFLINE SANDBOX</span><h3>Send a request through the gateway</h3></div><span className="mock-badge"><span className="status-dot is-good" />mock provider · no paid calls</span></div>
    <p className="section-copy">Loopback demo mode uses SentinelGate's built-in deterministic response simulator. It does not call an upstream provider. Responses are illustrative sandbox output, not model-generated answers or production measurements.</p>
    <p className="threshold-note">Exact cache {cacheEnabled ? "enabled" : "disabled"} by configuration. Semantic cache {semanticCacheEnabled ? `available · configured threshold ${threshold?.toFixed(2) ?? "unavailable"}` : `unavailable · embedding status ${embeddingStatus}`}. Each response reports the actual cache header.</p>
    <label className="field-label" htmlFor="demo-prompt">Request text</label>
    <textarea id="demo-prompt" value={prompt} onChange={(event) => setPrompt(event.target.value)} rows={3} />
    <div className="demo-actions"><button className="button button-primary" disabled={busy || !prompt.trim()} onClick={() => void send(false)}><Terminal size={16} />Send sandbox request</button><button className="button button-secondary" disabled={busy || !result || !prompt.trim()} onClick={() => void send(true)}><Database size={16} />Repeat exact request</button></div>
    {error && <p className="inline-error" role="alert">{error}</p>}
    {result && <div className="demo-result" aria-live="polite"><div><span>Actual result</span><strong>{result.cache ?? "Cache header unavailable"}</strong></div><div><span>Returned model</span><strong>{result.model}</strong></div><p>{result.answer}</p></div>}
  </div>;
}

export const App = () => {
  const { data, loading, error, authRequired, lastUpdated, isLive, setIsLive, refresh, signOut } = useMetrics();
  const [credential, setCredential] = useState("");
  const [credentialVisible, setCredentialVisible] = useState(false);
  const [credentialPanel, setCredentialPanel] = useState(false);
  const [authMessage, setAuthMessage] = useState<string | null>(null);
  const [theme, setTheme] = useState<"light" | "dark">(() => {
    try { return localStorage.getItem("sg-theme") === "light" ? "light" : "dark"; }
    catch { return "dark"; }
  });
  const [keysOpen, setKeysOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("sg-theme", theme); } catch { /* Theme preference is optional. */ }
  }, [theme]);

  const topModels = useMemo(() => [...(data?.models ?? [])].sort((a, b) => b.requests - a.requests).slice(0, 6), [data?.models]);
  const signIn = (event: FormEvent) => {
    event.preventDefault();
    if (!credential.trim()) return;
    setAdminToken(credential);
    setAuthMessage(null);
    setCredential("");
    refresh();
  };
  const disconnect = () => {
    setAdminToken(null);
    setCredential("");
    signOut();
    setAuthMessage(null);
  };

  if (loading && !data) return <div className="app-shell"><header className="topbar"><Brand /><span className="connection-chip"><span className="status-dot is-muted" />Connecting</span></header><main className="content"><div className="loading-panel" role="status"><span className="loading-line" /><span className="loading-line short" /><span className="loading-grid" /></div></main></div>;

  if (authRequired || (!data && error)) return <div className="app-shell"><header className="topbar"><Brand /><span className="connection-chip"><span className="status-dot is-warn" />Authentication required</span></header><main className="auth-page"><div className="auth-card"><div className="auth-icon"><LockKeyhole size={22} /></div><span className="eyebrow">ADMIN CONSOLE</span><h1>Connect to your gateway</h1><p>Enter the administrator token configured on this SentinelGate instance. It stays in memory for this tab and is cleared when you disconnect or reload.</p><form onSubmit={signIn} className="auth-form"><label htmlFor="admin-token">Administrator token</label><div className="token-input"><input id="admin-token" type={credentialVisible ? "text" : "password"} autoComplete="off" value={credential} onChange={(event) => setCredential(event.target.value)} placeholder="Paste administrator token" /><button type="button" className="icon-button" aria-label={credentialVisible ? "Hide token" : "Show token"} onClick={() => setCredentialVisible(!credentialVisible)}>{credentialVisible ? <EyeOff size={17} /> : <Eye size={17} />}</button></div><button className="button button-primary full-width" type="submit" disabled={!credential.trim()}>Connect securely <ArrowRight size={16} /></button></form>{authMessage && <p className="inline-error" role="alert">{authMessage}</p>}<div className="auth-note"><Shield size={16} /><span>Dashboard data APIs still enforce administrator or principal authorization. The page shell contains no gateway data.</span></div></div></main></div>;

  if (error && !data) return <div className="app-shell"><header className="topbar"><Brand /></header><main className="content"><div className="state-panel"><CircleAlert /><h1>Gateway data is unavailable</h1><p>{error}</p><button className="button button-secondary" onClick={refresh}><RefreshCw size={16} />Retry</button></div></main></div>;

  const dashboard = data;
  const noRequests = dashboard?.summary.total_requests === 0;
  const chatEndpoint = new URL("/v1/chat/completions", window.location.href).toString();

  return <div className="app-shell" data-demo={dashboard?.demo_mode ? "true" : "false"}>
    <header className="topbar">
      <Brand />
      <nav className="primary-nav" aria-label="Dashboard sections"><a href="#overview">Overview</a><a href="#traffic">Traffic</a><a href="#security">Security</a><a href="#setup">Connect</a></nav>
      <div className="top-actions">
        <span className="connection-chip"><span className={`status-dot ${dashboard?.readiness?.status === "ready" || dashboard?.readiness?.ready ? "is-good" : "is-warn"}`} />{dashboard?.readiness?.status === "ready" || dashboard?.readiness?.ready ? "Ready" : "Degraded"}</span>
        <button className="icon-button" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`} title="Change theme">{theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}</button>
        <button className="icon-button" onClick={() => setIsLive(!isLive)} aria-label={isLive ? "Pause automatic refresh" : "Resume automatic refresh"} title={isLive ? "Pause refresh" : "Resume refresh"}>{isLive ? <Pause size={17} /> : <Play size={17} />}</button>
        <button className="icon-button" onClick={refresh} aria-label="Refresh dashboard" title="Refresh now"><RefreshCw size={17} /></button>
        <button className="button button-secondary compact" aria-label="Manage virtual keys" onClick={() => setKeysOpen(true)}><KeyRound size={15} /><span>Virtual keys</span></button>
        <div className="account-menu"><button className="button button-secondary compact" aria-label="Admin session" aria-expanded={credentialPanel} onClick={() => setCredentialPanel(!credentialPanel)}><LockKeyhole size={15} /><span>Admin session</span><ChevronDown size={14} /></button>{credentialPanel && <div className="account-popover"><strong>Credential handling</strong><p>The administrator token is held in memory for this tab. It is never written to browser storage.</p><button className="text-button" onClick={disconnect}>Disconnect and clear token</button></div>}</div>
      </div>
    </header>

    <nav className="compact-nav" aria-label="Dashboard sections">
      <a href="#overview">Overview</a><a href="#traffic">Traffic</a><a href="#security">Security</a><a href="#setup">Connect</a>
    </nav>

    {error && <div className="stale-banner" role="status"><CircleAlert size={16} /> Refresh failed. Showing the last successful snapshot: {error}<button onClick={refresh}>Retry</button></div>}
    <main id="overview" className="content">
      <section className="page-heading"><div><span className="eyebrow">SENTINELGATE / OPERATIONS</span><h1>Gateway overview</h1><p>Observed request, cost, cache and security activity for the last 24 hours.</p></div><div className="snapshot-meta"><span className="live-indicator"><i className={isLive ? "pulse" : "paused"} />{isLive ? "Auto refresh · 10s" : "Refresh paused"}</span><span>Updated {lastUpdated ? lastUpdated.toLocaleTimeString() : "—"}</span></div></section>

      {noRequests && <div className="notice-panel"><div className="notice-icon"><CircleHelp size={19} /></div><div><strong>No traffic in the current window</strong><p>The values below are actual empty-window results. Send an authenticated request or use the loopback sandbox demonstration below.</p></div></div>}

      <section className="metric-grid" aria-label="Gateway metrics">
        <MetricCard label="Requests · 24h" value={count(dashboard?.summary.total_requests)} note={`${count(dashboard?.summary.errors)} recorded errors`} icon={Activity} />
        <MetricCard label="Mean throughput · 24h" value={dashboard?.summary.total_requests ? `${(dashboard.summary.total_requests / 86400).toFixed(3)} req/s` : "0 req/s"} note="Window average, not instantaneous rate" icon={Activity} />
        <MetricCard label="Cache hit rate" value={dashboard?.summary.total_requests ? `${dashboard.summary.cache_hit_rate_pct.toFixed(1)}%` : "—"} note={`${count(dashboard?.summary.cache_hits)} recorded hits · cache types combined`} icon={Database} />
        <MetricCard label="Recorded tokens · 24h" value={count(dashboard?.summary.total_tokens)} note="Prompt and completion usage" icon={Terminal} />
        <MetricCard label="Recorded spend · today" value={money(dashboard?.spend.today.spend_usd, 4)} note={`Configured daily limit ${money(dashboard?.metrics.budget?.limit_usd, 2)}`} icon={Activity} />
        <MetricCard label="Recorded cost avoided" value={money(dashboard?.summary.total_saved_usd, 4)} note="Calculated from configured provider prices" icon={ArrowDownToLine} />
      </section>

      <section className="overview-grid">
        <Panel id="latency" title="Latency distribution" description="Measured request durations from the local SQLite telemetry window." trailing={<span className="sample-chip">{count(dashboard?.latency.sample_count)} samples</span>}><LatencyChart data={dashboard!.latency} /></Panel>
        <Panel id="providers" title="Provider circuits" description="Circuit-breaker state; this is not a live upstream connectivity check."><ProviderList providers={dashboard!.providers} /></Panel>
      </section>

      <section id="traffic" className="section-block">
        <SectionHeading eyebrow="TRAFFIC" title="Request activity" description="Trace metadata is shown without prompts or response content." />
        <div className="activity-grid">
          <Panel title="Recent requests" description="Newest 50 recorded requests."><ActivityTable rows={dashboard?.metrics.recent_requests ?? []} /></Panel>
          <Panel title="Model usage" description="Measured request count, latency, tokens and cost by configured route.">
            {topModels.length ? <div className="model-list">{topModels.map((model) => <div className="model-row" key={`${model.provider}/${model.model}`}><div className="model-title"><strong>{model.model}</strong><span>{model.provider}</span></div><div className="model-stats"><span>{count(model.requests)} req</span><span>{count(model.tokens)} tok</span><span>{model.avg_latency_ms.toFixed(1)} ms avg</span><span>{money(model.cost_usd, 4)}</span></div></div>)}</div> : <Empty title="No model usage" detail="Model breakdowns appear when requests are recorded." />}
          </Panel>
        </div>
      </section>

      <section id="security" className="section-block">
        <SectionHeading eyebrow="SECURITY & ACCOUNTING" title="Control events" description="Event metadata is scoped by the authenticated reporting identity. Sensitive detail fields are not rendered." />
        <div className="security-grid">
          <Panel title="Guardrail activity" description="Counts reported by the gateway for the last 24 hours."><div className="security-counts"><div><Shield size={17} /><span>Blocked requests</span><strong>{count(dashboard?.summary.blocked_requests)}</strong></div><div><EyeOff size={17} /><span>Secrets redacted · recorded total</span><strong>{count(dashboard?.metrics.secrets_scrubbed)}</strong></div><div><LockKeyhole size={17} /><span>Spend reserved</span><strong>{money(dashboard?.spend.today.reserved_usd, 4)}</strong></div><div><CircleAlert size={17} /><span>Uncertain spend exposure</span><strong>{money(dashboard?.spend.today.uncertain_usd, 4)}</strong></div></div></Panel>
          <Panel title="Recent audit events" description="Event types and outcomes only; no prompt, credential or event detail content."><SecurityEvents events={dashboard?.audit ?? []} /></Panel>
        </div>
      </section>

      {dashboard?.demo_mode && <section className="section-block" aria-labelledby="demo-title"><SectionHeading id="demo-title" eyebrow="LOCAL WALKTHROUGH" title="Try the gateway" description="The interactive request panel appears only in constrained loopback demo mode." /><LocalDemo threshold={dashboard.similarity_threshold} cacheEnabled={dashboard.cache_enabled} semanticCacheEnabled={dashboard.semantic_cache_enabled} embeddingStatus={dashboard.embedding_model_status} /></section>}

      <section id="setup" className="section-block setup-section">
        <SectionHeading eyebrow="DEVELOPER ENTRY POINT" title="Connect a client" description="Use a virtual key for an application. Keep administrator tokens out of SDK clients." />
        <div className="setup-grid"><div className="setup-card"><div className="setup-card-head"><Terminal size={18} /><strong>OpenAI-compatible request</strong></div><pre><code>{`curl ${chatEndpoint} \\\n  -H "Authorization: Bearer $SENTINELGATE_CLIENT_KEY" \\\n  -H "Content-Type: application/json" \\\n  -d '{"model":"auto","messages":[{"role":"user","content":"Hello"}]}'`}</code></pre><a href="https://github.com/giridhar2005/sentinelgate/blob/main/docs/INTEGRATIONS.md" className="inline-link" target="_blank" rel="noreferrer">Integration examples <ExternalLink size={14} /></a></div><div className="setup-card setup-note"><div className="setup-card-head"><Shield size={18} /><strong>Use a scoped client key</strong></div><p>Create a virtual key with the limits your client needs. The gateway derives reporting scope from the key; it does not accept a client-supplied tenant ID.</p><button className="text-button" onClick={() => setKeysOpen(true)}>Manage virtual keys <ArrowRight size={14} /></button></div></div>
      </section>
      <footer className="footer"><span>SentinelGate · single-process AI gateway</span><span>Operational measurements are from the configured instance. Research evaluations are not production metrics.</span></footer>
    </main>
    <VirtualKeysModal isOpen={keysOpen} onClose={() => setKeysOpen(false)} onCopySuccess={() => setToast("New key copied")} onToast={(title, message) => setToast(message ? `${title}: ${message}` : title)} />
    {toast && <div className="toast" role="status"><Check size={16} />{toast}<button aria-label="Dismiss notification" onClick={() => setToast(null)}><X size={15} /></button></div>}
  </div>;
};

function Brand() {
  return <a className="brand" href="#overview" aria-label="SentinelGate dashboard home"><span className="brand-mark"><Server size={17} aria-hidden="true" /></span><span className="brand-name">Sentinel<span>Gate</span></span><span className="brand-product">Gateway</span></a>;
}

function Panel({ id, title, description, trailing, children }: { id?: string; title: string; description: string; trailing?: ReactNode; children: ReactNode }) {
  return <article id={id} className="panel"><header className="panel-header"><div><h2>{title}</h2><p>{description}</p></div>{trailing}</header>{children}</article>;
}

function SectionHeading({ id, eyebrow, title, description }: { id?: string; eyebrow: string; title: string; description: string }) {
  return <div className="section-heading"><span className="eyebrow">{eyebrow}</span><h2 id={id}>{title}</h2><p>{description}</p></div>;
}

export default App;

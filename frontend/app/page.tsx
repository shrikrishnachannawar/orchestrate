"use client";

import { useState } from "react";
import { createClient } from "@supabase/supabase-js";
import {
  Activity, ArrowDownRight, ArrowRight, ArrowUpRight, BarChart3, Check,
  CircleHelp, Clock3, Code2, FlaskConical, GitBranch, KeyRound,
  LayoutDashboard, LockKeyhole, Plus, Play, ShieldCheck, Sparkles, Target, Trash2, Workflow, Zap,
} from "lucide-react";
import {
  api, defaultCandidates, defaultCases, defaultPolicy, defaultPrompt, demoReport,
  providerNames, providers, selectCandidate,
  type BenchmarkInput, type Candidate, type EvaluationCase, type Outcome, type Policy, type Provider, type Report,
} from "../lib/api";

type Page = "overview" | "benchmarks" | "workflow" | "credentials";
type Mode = "demo" | "live";

const nav = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "benchmarks", label: "Benchmarks", icon: FlaskConical },
  { id: "workflow", label: "Workflow runner", icon: Workflow },
  { id: "credentials", label: "Credentials", icon: KeyRound },
] as const;
const providerColor: Record<Provider, string> = { gemini: "#a68afa", openai: "#56d7ab", anthropic: "#e9a57f" };
const money = (value: number) => `$${value.toFixed(4)}`;
const pct = (value: number) => `${Math.round(value * 100)}%`;
const formatStatus = (value: string) => value.replaceAll("_", " ");

function ProviderMark({ provider }: { provider: Provider }) {
  return <span className="provider-mark" style={{ color: providerColor[provider], background: `${providerColor[provider]}1a` }}>
    {provider === "gemini" ? <Sparkles size={16} /> : provider === "openai" ? <Zap size={16} /> : <Activity size={16} />}
  </span>;
}

function SectionTitle({ title, subtitle, action }: { title: string; subtitle?: string; action?: React.ReactNode }) {
  return <div className="section-title"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</div>;
}

function Notice({ message, kind = "info" }: { message: string; kind?: "info" | "error" | "success" }) {
  return <div className={`notice ${kind}`} role="status">{kind === "success" ? <Check size={16} /> : <CircleHelp size={16} />}{message}</div>;
}

function Metrics({ report }: { report: Report }) {
  const best = report.recommendation?.selected;
  const tested = report.models.reduce((sum, model) => sum + model.cases.length, 0);
  const metrics = [
    { label: "Models evaluated", value: String(report.models.length), icon: BarChart3, sub: `${tested} total test runs`, tone: "purple" },
    { label: "Selected model quality", value: best ? pct(best.quality_score) : "—", icon: Target, sub: best ? best.model : "No model selected", tone: "green" },
    { label: "Recommended cost / run", value: best ? money(best.estimated_cost_usd) : "—", icon: ArrowDownRight, sub: "Estimated, USD", tone: "blue" },
    { label: "Recommended latency", value: best ? `${best.estimated_latency_seconds.toFixed(1)}s` : "—", icon: Clock3, sub: "Average response time", tone: "orange" },
  ];
  return <div className="metrics-grid">{metrics.map(metric => <div className="metric-card" key={metric.label}>
    <div className="metric-head"><span>{metric.label}</span><span className={`metric-icon ${metric.tone}`}><metric.icon size={17} /></span></div>
    <strong>{metric.value}</strong><p>{metric.sub}</p>
  </div>)}</div>;
}

function Comparison({ report, sample }: { report: Report; sample: boolean }) {
  const maxCost = Math.max(...report.models.map(m => m.candidate.estimated_cost_usd), 0.0001);
  const selected = report.recommendation?.selected;
  const mostExpensive = Math.max(...report.models.map(m => m.candidate.estimated_cost_usd), 0);
  const savings = selected && mostExpensive > 0 ? 1 - selected.estimated_cost_usd / mostExpensive : null;
  return <>
    <div className="comparison-grid">
      <section className="panel chart-panel">
        <SectionTitle title="Model performance" subtitle="Quality score and estimated cost per response" action={<span className="tiny-badge">{sample ? "Sample results" : "Benchmark results"}</span>} />
        <div className="chart-legend"><span><i className="legend-dot quality" /> Quality score</span><span><i className="legend-dot cost" /> Estimated cost</span></div>
        <div className="chart-rows">{report.models.map(({candidate: c}) => <div key={`${c.provider}/${c.model}`} className="chart-row">
          <div className="chart-label"><ProviderMark provider={c.provider} /><div><strong>{c.model}</strong><small>{providerNames[c.provider]}</small></div></div>
          <div className="bars"><div className="bar-line"><div className="bar-track"><div className="bar quality" style={{ width: `${c.quality_score * 100}%` }}/></div><span>{pct(c.quality_score)}</span></div>
            <div className="bar-line"><div className="bar-track"><div className="bar cost" style={{ width: `${c.estimated_cost_usd / maxCost * 100}%` }}/></div><span>{money(c.estimated_cost_usd)}</span></div></div>
        </div>)}</div>
      </section>
      <section className="panel recommendation-panel">
        <div className="recommendation-heading"><div className="recommendation-icon"><Sparkles size={21} /></div><span>Routing recommendation</span></div>
        {selected ? <><div className="selected-model"><ProviderMark provider={selected.provider} /><div><h3>{selected.model}</h3><p>{providerNames[selected.provider]}</p></div><span className="pill positive"><Check size={12}/> Eligible</span></div>
          <p className="recommendation-reason">{report.recommendation?.reason}</p>
          {savings !== null && <div className="savings"><div className="savings-icon"><ArrowDownRight size={22}/></div><div><strong>{pct(savings)} lower cost</strong><span>vs. the highest-cost tested model</span></div></div>}
          <div className="recommendation-stats"><div><span>Quality</span><strong>{pct(selected.quality_score)}</strong></div><div><span>Latency</span><strong>{selected.estimated_latency_seconds.toFixed(1)}s</strong></div></div>
        </> : <p className="recommendation-reason">No model satisfies the current policy. Adjust the constraints or evaluate additional models.</p>}
      </section>
    </div>
    <section className="panel results-panel">
      <SectionTitle title="Benchmark results" subtitle={report.name} action={<span className="tiny-badge"><Activity size={13}/>{report.complete ? "Complete" : "Partial"}</span>} />
      <div className="table-scroll"><table><thead><tr><th>Model</th><th>Quality</th><th>Est. cost / run</th><th>Latency</th><th>Success rate</th><th>Routing</th></tr></thead><tbody>
        {report.models.map(({candidate: c, success_rate}) => { const chosen = selected?.provider === c.provider && selected?.model === c.model; return <tr key={`${c.provider}/${c.model}`}>
          <td><div className="table-model"><ProviderMark provider={c.provider}/><div><strong>{c.model}</strong><small>{providerNames[c.provider]}</small></div></div></td>
          <td><div className="quality-cell"><span>{pct(c.quality_score)}</span><div className="mini-track"><i style={{width:`${c.quality_score * 100}%`}}/></div></div></td>
          <td className="mono">{money(c.estimated_cost_usd)}</td><td className="mono">{c.estimated_latency_seconds.toFixed(2)}s</td><td>{pct(success_rate)}</td>
          <td><span className={`pill ${chosen ? "positive" : "neutral"}`}>{chosen ? <><Check size={12}/>Selected</> : c.available ? "Candidate" : "Unavailable"}</span></td>
        </tr>})}
      </tbody></table></div>
      <div className="table-footer">Estimated total benchmark cost <strong>{money(report.total_estimated_cost_usd)}</strong><span>Elapsed {report.elapsed_seconds.toFixed(1)}s</span></div>
    </section>
  </>;
}

function PolicyEditor({ policy, onChange }: { policy: Policy; onChange: (value: Policy) => void }) {
  return <div className="form-grid">
    <label>Optimization objective<select value={policy.objective} onChange={e => onChange({...policy, objective: e.target.value as Policy["objective"]})}><option value="cost">Lowest cost</option><option value="quality">Highest quality</option><option value="latency">Lowest latency</option></select></label>
    <label>Minimum quality (%)<input type="number" min={0} max={100} value={Math.round(policy.min_quality_score * 100)} onChange={e => onChange({...policy, min_quality_score: Number(e.target.value)/100})}/></label>
    <label>Max estimated cost / run (USD)<input type="number" min="0.0001" max="100" step="0.0001" value={policy.max_estimated_cost_usd} onChange={e => onChange({...policy, max_estimated_cost_usd: Number(e.target.value)})}/></label>
    <label>Max run time (seconds)<input type="number" min={1} max={900} value={policy.max_latency_seconds} onChange={e => onChange({...policy, max_latency_seconds: Number(e.target.value)})}/></label>
    <label className="checkbox-label full"><input type="checkbox" checked={policy.allow_provider_fallback} onChange={e => onChange({...policy, allow_provider_fallback: e.target.checked})}/> Allow provider fallback</label>
    <div className="full"><span className="field-label">Allowed providers</span><div className="checkbox-row">{providers.map(p => <label key={p} className="checkbox-label"><input type="checkbox" checked={policy.allowed_providers.includes(p)} onChange={e => onChange({...policy, allowed_providers: e.target.checked ? [...policy.allowed_providers, p] : policy.allowed_providers.filter(x => x !== p)})}/>{providerNames[p]}</label>)}</div></div>
  </div>;
}

export default function Dashboard() {
  const [page, setPage] = useState<Page>("overview");
  const [mode, setMode] = useState<Mode>("demo");
  const [report, setReport] = useState<Report>(() => demoReport("Document summarization · baseline", defaultCandidates, defaultCases, defaultPolicy));
  const [reportIsDemo, setReportIsDemo] = useState(true);
  const [name, setName] = useState("Document summarization · baseline");
  const [prompt, setPrompt] = useState(defaultPrompt);
  const [systemPrompt, setSystemPrompt] = useState("Extract the important facts accurately and concisely.");
  const [candidates, setCandidates] = useState<Candidate[]>(defaultCandidates.map(c => ({...c})));
  const [cases, setCases] = useState<EvaluationCase[]>(defaultCases.map(c => ({...c})));
  const [policy, setPolicy] = useState<Policy>({...defaultPolicy});
  const [totalBudget, setTotalBudget] = useState(1);
  const [totalTime, setTotalTime] = useState(120);
  const [input, setInput] = useState(defaultCases[0].input_text);
  const [highRisk, setHighRisk] = useState(false);
  const [useEvidence, setUseEvidence] = useState(true);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [demoPending, setDemoPending] = useState<{candidate: Candidate; input: string} | null>(null);
  const [token, setToken] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [credentialProvider, setCredentialProvider] = useState<Provider>("gemini");
  const [providerKey, setProviderKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [connection, setConnection] = useState<string>("");
  const [savedProviders, setSavedProviders] = useState<Provider[]>([]);

  const authConfigured = Boolean(process.env.NEXT_PUBLIC_SUPABASE_URL && process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY);
  const liveReady = mode === "live" && Boolean(token);
  const setActivePage = (next: Page) => { setPage(next); setError(""); setMessage(""); };
  const switchMode = (next: Mode) => { setMode(next); setError(""); setMessage(""); setOutcome(null); setDemoPending(null); };
  const updateCandidate = (index: number, change: Partial<Candidate>) => setCandidates(current => current.map((c, i) => i === index ? {...c, ...change} : c));
  const updateCase = (index: number, change: Partial<EvaluationCase>) => setCases(current => current.map((c, i) => i === index ? {...c, ...change} : c));
  const requireLive = () => { if (!liveReady) throw new Error("Connect your Supabase account in Credentials before running a live request."); };
  const task = async (callback: () => Promise<void>) => { setBusy(true); setError(""); setMessage(""); try { await callback(); } catch (err) { setError(err instanceof Error ? err.message : "The operation failed."); } finally { setBusy(false); } };

  function validateConfiguration(benchmark: boolean) {
    if (!name.trim() || !prompt.trim() || !policy.allowed_providers.length || policy.max_estimated_cost_usd <= 0 || policy.max_latency_seconds < 1 || policy.min_quality_score < 0 || policy.min_quality_score > 1) throw new Error("Enter a workflow name, prompt, allowed providers and valid routing limits.");
    if (candidates.length < (benchmark ? 2 : 1) || candidates.some(c => !c.model.trim() || c.estimated_cost_usd < 0 || c.estimated_latency_seconds < 0 || c.quality_score < 0 || c.quality_score > 1)) throw new Error("Enter valid model candidates and estimates.");
    if (new Set(candidates.map(c => `${c.provider}/${c.model}`)).size !== candidates.length) throw new Error("Model candidates must be unique.");
    if (benchmark && (!cases.length || cases.some(c => !c.name.trim() || !c.input_text.trim() || !c.expected.trim()))) throw new Error("Complete every evaluation case.");
    if (mode === "live" && (benchmark || !useEvidence || !report.benchmark_id) && candidates.some(c => defaultCandidates.some(d => d.model === c.model))) throw new Error("Replace the sample model names with valid provider API model IDs before a live run.");
  }

  function runBenchmark() { void task(async () => {
    validateConfiguration(true);
    const request: BenchmarkInput = { name, prompt, system_prompt: systemPrompt, cases, candidates, routing_policy: policy, max_total_estimated_cost_usd: totalBudget, max_total_seconds: totalTime };
    if (mode === "demo") { setReport(demoReport(name, candidates, cases, policy)); setReportIsDemo(true); }
    else { requireLive(); setReport(await api<Report>("/api/benchmarks", "POST", request, token)); setReportIsDemo(false); }
    setPage("overview"); setMessage(mode === "demo" ? "Sample comparison refreshed using your entered estimates." : "Benchmark completed. Review the reported results.");
  }); }

  function executeRun() { void task(async () => {
    validateConfiguration(false);
    if (!input.trim()) throw new Error("Enter a workflow input.");
    const runCandidates = useEvidence && (mode === "demo" || report.benchmark_id) ? report.models.map(m => m.candidate) : candidates;
    if (mode === "demo") {
      const selected = selectCandidate(runCandidates, policy);
      if (!selected) throw new Error("No eligible model satisfies this routing policy.");
      setDemoPending(highRisk ? {candidate: selected, input} : null);
      setOutcome({run_id: "demo-run", status: highRisk ? "waiting_approval" : "succeeded", output: highRisk ? null : `Sample output from ${selected.model}: ${input}`, waiting_for_approval_node_id: highRisk ? "agent" : null, error_code: null, usage: { input_tokens: highRisk ? 0 : 140, output_tokens: highRisk ? 0 : 65, estimated_cost_usd: highRisk ? 0 : selected.estimated_cost_usd, latency_ms: highRisk ? 0 : selected.estimated_latency_seconds * 1000 }});
    } else {
      requireLive();
      const workflow = { name, nodes: [{ id: "agent", label: "Configured agent", kind: "agent", risk_level: highRisk ? "high" : "low", configuration: { prompt, system_prompt: systemPrompt, model_candidates: candidates, max_attempts_per_provider: 2 } }], edges: [] };
      setOutcome(await api<Outcome>("/api/runs", "POST", { workflow, routing_policy: policy, input_text: input, benchmark_id: useEvidence && !reportIsDemo ? report.benchmark_id : null }, token));
    }
  }); }

  function resolveApproval(approved: boolean) { if (!outcome) return; void task(async () => {
    if (mode === "demo") {
      if (approved && !demoPending) throw new Error("No pending sample execution was found.");
      const candidate = demoPending?.candidate;
      setOutcome({...outcome, status: approved ? "succeeded" : "cancelled",
        output: approved ? `Sample approved output from ${candidate!.model}: ${demoPending!.input}` : null,
        usage: approved ? {input_tokens: 140, output_tokens: 65, estimated_cost_usd: candidate!.estimated_cost_usd, latency_ms: candidate!.estimated_latency_seconds * 1000} : outcome.usage,
        waiting_for_approval_node_id: null});
      setDemoPending(null);
    }
    else { requireLive(); setOutcome(await api<Outcome>(`/api/runs/${outcome.run_id}/approval`, "POST", { node_id: outcome.waiting_for_approval_node_id, approved }, token)); }
  }); }

  function signIn() { void task(async () => {
    if (!authConfigured) throw new Error("Configure NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY in frontend/.env.local, then restart the frontend.");
    const client = createClient(process.env.NEXT_PUBLIC_SUPABASE_URL!, process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!, {auth: {persistSession: false, autoRefreshToken: false}});
    const { data, error: signInError } = await client.auth.signInWithPassword({email, password});
    setPassword("");
    if (signInError || !data.session) throw new Error("Supabase sign-in failed. Check your account details.");
    setToken(data.session.access_token); setMessage("Signed in. Live mode is available for this session.");
  }); }

  function saveCredential() { void task(async () => {
    requireLive(); if (!providerKey.trim()) throw new Error("Enter an API key.");
    await api("/api/vault/save-key", "POST", {provider: credentialProvider, raw_api_key: providerKey}, token);
    setProviderKey(""); setSavedProviders(current => [...new Set([...current, credentialProvider])]); setMessage(`${providerNames[credentialProvider]} credential saved to the encrypted backend vault.`);
  }); }

  async function checkConnection() { void task(async () => {
    const health = await api<{ status: string; supabase_configured: boolean; encryption_configured: boolean }>("/", "GET");
    setConnection(`Backend reachable · Supabase ${health.supabase_configured ? "configured" : "missing"} · encryption ${health.encryption_configured ? "ready" : "missing"}`);
  }); }

  return <div className="workspace">
    <aside className="sidebar">
      <div className="brand"><div className="brand-icon"><GitBranch size={23}/></div><div><strong>orchestrate<span>.</span></strong><small>AI ENGINEERING</small></div></div>
      <div className="workspace-profile"><div className="profile-avatar">P</div><div><strong>Personal workspace</strong><small>Individual developer</small></div></div>
      <div className="nav-caption">WORKSPACE</div>
      <nav>{nav.map(item => <button key={item.id} onClick={() => setActivePage(item.id)} className={`nav-item ${page === item.id ? "active" : ""}`}><item.icon size={19}/><span>{item.label}</span>{page === item.id && <i/>}</button>)}</nav>
      <div className="sidebar-bottom"><div className="local-status"><div className="status-dot"/><div><strong>{mode === "demo" ? "Demo workspace" : liveReady ? "Live session" : "Live setup pending"}</strong><small>{mode === "demo" ? "No external API calls" : liveReady ? "Authenticated" : "Connect credentials"}</small></div><LockKeyhole size={15}/></div>
      <div className="sidebar-version">Developer preview <span>v0.1</span></div></div>
    </aside>
    <main className="main-area">
      <header className="topbar"><div className="breadcrumbs"><span>Workspace</span><span>/</span><strong>{nav.find(item => item.id === page)?.label}</strong></div><div className="topbar-actions"><div className="mode-switch" aria-label="Execution mode"><button className={mode === "demo" ? "selected" : ""} onClick={() => switchMode("demo")}>Demo</button><button className={mode === "live" ? "selected" : ""} onClick={() => switchMode("live")}>Live</button></div><button className="avatar-button" onClick={() => setActivePage("credentials")} title="Account and credentials">P</button></div></header>
      <div className="content">
        {page === "overview" && <><div className="page-heading"><div><div className="eyebrow"><span className="status-dot"/> OPTIMIZATION WORKSPACE</div><h1>Model optimization</h1><p>Evaluate models, compare quality and cost, and route your agents with evidence.</p></div><button className="primary-button" onClick={() => setActivePage("benchmarks")}><Plus size={18}/> New benchmark</button></div>
          {message && <Notice message={message} kind="success"/>}
          <div className="report-context"><div><span className="context-icon"><FlaskConical size={18}/></span><div><strong>{report.name}</strong><small>{reportIsDemo ? "Illustrative data generated locally" : "Measured results from your latest benchmark"}</small></div></div><button className="subtle-button" onClick={() => setActivePage("benchmarks")}>Configure benchmark <ArrowRight size={15}/></button></div>
          <Metrics report={report}/><Comparison report={report} sample={reportIsDemo}/>
          <div className="quick-actions"><button onClick={() => setActivePage("workflow")}><Code2 size={20}/><div><strong>Run a workflow</strong><span>Use your routing policy with an agent.</span></div><ArrowUpRight size={16}/></button><button onClick={() => setActivePage("credentials")}><ShieldCheck size={20}/><div><strong>Connect providers</strong><span>Secure your BYOK credentials.</span></div><ArrowUpRight size={16}/></button></div>
        </>}
        {page === "benchmarks" && <><div className="page-heading"><div><div className="eyebrow"><FlaskConical size={15}/> EVALUATION</div><h1>Configure a benchmark</h1><p>Compare providers on the same task and test cases.</p></div><button className="primary-button" disabled={busy} onClick={runBenchmark}><Play size={17}/>{busy ? "Running…" : mode === "demo" ? "Preview benchmark" : "Run benchmark"}</button></div>
          {mode === "demo" && <Notice message="Demo mode uses your sample estimates. The live backend evaluates actual responses when enabled."/>}{error && <Notice message={error} kind="error"/>}
          <div className="editor-grid"><section className="panel form-panel"><SectionTitle title="Task configuration" subtitle="Choose the shared instructions for all model candidates."/><div className="form-grid"><label className="full">Benchmark name<input value={name} onChange={e => setName(e.target.value)}/></label><label className="full">Agent prompt<textarea rows={4} value={prompt} onChange={e => setPrompt(e.target.value)}/><small>Use {"{{input}}"} to insert each evaluation case.</small></label><label className="full">System instructions<textarea rows={3} value={systemPrompt} onChange={e => setSystemPrompt(e.target.value)}/></label></div></section>
          <section className="panel form-panel"><SectionTitle title="Routing policy" subtitle="Set limits and optimization preferences."/><PolicyEditor policy={policy} onChange={setPolicy}/><div className="form-grid section-divider"><label>Benchmark total budget (USD)<input type="number" min="0.0001" max={100} value={totalBudget} onChange={e => setTotalBudget(Number(e.target.value))}/></label><label>Benchmark total time (seconds)<input type="number" min={1} max={900} value={totalTime} onChange={e => setTotalTime(Number(e.target.value))}/></label></div></section></div>
          <section className="panel form-panel"><SectionTitle title="Model candidates" subtitle="Use provider API model IDs and per-call estimates for live evaluation." action={<button className="secondary-button" disabled={candidates.length >= 10} onClick={() => setCandidates([...candidates,{provider:"gemini",model:"",estimated_cost_usd:0.01,estimated_latency_seconds:1,quality_score:0.8,available:true}])}><Plus size={15}/> Add model</button>}/>
            <div className="candidate-list">{candidates.map((c,i) => <div className="candidate-editor" key={i}><label>Provider<select value={c.provider} onChange={e => updateCandidate(i,{provider:e.target.value as Provider})}>{providers.map(p => <option key={p} value={p}>{providerNames[p]}</option>)}</select></label><label>Model ID<input value={c.model} onChange={e => updateCandidate(i,{model:e.target.value})}/></label><label>Est. cost (USD)<input type="number" step="0.0001" min={0} value={c.estimated_cost_usd} onChange={e => updateCandidate(i,{estimated_cost_usd:Number(e.target.value)})}/></label><label>Latency (s)<input type="number" step="0.1" min={0} value={c.estimated_latency_seconds} onChange={e => updateCandidate(i,{estimated_latency_seconds:Number(e.target.value)})}/></label><label>Sample quality (%)<input type="number" min={0} max={100} value={Math.round(c.quality_score*100)} onChange={e => updateCandidate(i,{quality_score:Number(e.target.value)/100})}/></label><button className="icon-button danger" title="Remove model" disabled={candidates.length <= 2} onClick={() => setCandidates(candidates.filter((_,j) => i!==j))}><Trash2 size={16}/></button></div>)}</div>
          </section>
          <section className="panel form-panel"><SectionTitle title="Evaluation cases" subtitle="Define expected outcomes for deterministic scoring." action={<button className="secondary-button" disabled={cases.length >= 20} onClick={() => setCases([...cases,{name:`Case ${cases.length+1}`, input_text:"",expected:"",match:"contains"}])}><Plus size={15}/> Add case</button>}/><div className="case-list">{cases.map((c,i) => <div className="case-editor" key={i}><div className="case-heading"><label>Case name<input value={c.name} onChange={e => updateCase(i,{name:e.target.value})}/></label><label>Assertion<select value={c.match} onChange={e => updateCase(i,{match:e.target.value as EvaluationCase["match"]})}><option value="contains">Contains expected text</option><option value="exact">Exact normalized match</option></select></label><button className="icon-button danger" title="Remove case" disabled={cases.length<=1} onClick={() => setCases(cases.filter((_,j) => i!==j))}><Trash2 size={16}/></button></div><div className="form-grid"><label>Input text<textarea rows={3} value={c.input_text} onChange={e => updateCase(i,{input_text:e.target.value})}/></label><label>Expected output<textarea rows={3} value={c.expected} onChange={e => updateCase(i,{expected:e.target.value})}/></label></div></div>)}</div></section>
        </>}
        {page === "workflow" && <><div className="page-heading"><div><div className="eyebrow"><Workflow size={15}/> EXECUTION</div><h1>Workflow runner</h1><p>Execute a short agent task using your configured routing policy.</p></div><button className="primary-button" disabled={busy || outcome?.status === "waiting_approval"} onClick={executeRun}><Play size={17}/>{busy ? "Running…" : mode === "demo" ? "Simulate run" : "Run agent"}</button></div>{error && <Notice message={error} kind="error"/>}{mode === "demo" && <Notice message="This simulation uses sample results and never contacts a provider."/>}
          <div className="editor-grid"><section className="panel form-panel"><SectionTitle title="Agent input" subtitle="The current benchmark task is shared with this runner."/><div className="form-grid"><label className="full">Workflow name<input value={name} onChange={e => setName(e.target.value)}/></label><label className="full">Prompt<textarea rows={3} value={prompt} onChange={e => setPrompt(e.target.value)}/></label><label className="full">Input text<textarea rows={5} value={input} onChange={e => setInput(e.target.value)}/></label><label className="checkbox-label full"><input type="checkbox" checked={highRisk} onChange={e => setHighRisk(e.target.checked)}/> Require human approval before model execution</label><label className="checkbox-label full"><input type="checkbox" checked={useEvidence} onChange={e => setUseEvidence(e.target.checked)}/> Route using the latest benchmark {reportIsDemo ? "(sample)" : "evidence"}</label></div><button className="secondary-button" onClick={() => setActivePage("benchmarks")}><FlaskConical size={16}/> Edit model candidates</button></section><section className="panel form-panel"><SectionTitle title="Execution policy" subtitle="Limits applied to the entire short run."/><PolicyEditor policy={policy} onChange={setPolicy}/></section></div>
          <section className="panel form-panel"><SectionTitle title="Execution outcome" subtitle={outcome ? `Run ${outcome.run_id}` : "Start a run to see its status and usage."} action={outcome && <span className={`pill ${outcome.status === "succeeded" ? "positive" : "neutral"}`}>{formatStatus(outcome.status)}</span>}/>{outcome ? <>{outcome.status === "waiting_approval" && <div className="approval-box"><div><ShieldCheck size={22}/><div><strong>Approval required</strong><p>Review the task before continuing to the model.</p></div></div><button className="secondary-button" disabled={busy} onClick={() => resolveApproval(false)}>Reject</button><button className="primary-button" disabled={busy} onClick={() => resolveApproval(true)}>Approve</button></div>}<div className="run-metrics"><div><span>Input tokens</span><strong>{outcome.usage.input_tokens}</strong></div><div><span>Output tokens</span><strong>{outcome.usage.output_tokens}</strong></div><div><span>Estimated cost</span><strong>{money(outcome.usage.estimated_cost_usd)}</strong></div><div><span>Latency</span><strong>{(outcome.usage.latency_ms/1000).toFixed(2)}s</strong></div></div>{outcome.output && <pre className="output-text">{outcome.output}</pre>}{outcome.error_code && <Notice message={outcome.error_code} kind="error"/>}</> : <div className="empty-state"><Activity size={28}/><p>No execution yet</p></div>}</section>
        </>}
        {page === "credentials" && <><div className="page-heading"><div><div className="eyebrow"><LockKeyhole size={15}/> CONNECTIONS</div><h1>Credentials & connection</h1><p>Connect your Supabase account and manage your provider keys.</p></div><button className="secondary-button" disabled={busy} onClick={checkConnection}><Activity size={17}/> Check local backend</button></div>{connection && <Notice message={connection} kind="success"/>}{error && <Notice message={error} kind="error"/>}{message && <Notice message={message} kind="success"/>}
          <div className="editor-grid"><section className="panel form-panel"><SectionTitle title="Supabase authentication" subtitle="Use your project's own user account." action={<span className={`pill ${token ? "positive" : "neutral"}`}>{token ? "Connected" : "Disconnected"}</span>}/>{token ? <><Notice message={`Signed in as ${email}`} kind="success"/><button className="secondary-button" onClick={() => {setToken(""); setSavedProviders([]); setMode("demo"); setProviderKey(""); setOutcome(null);}}>Disconnect session</button></> : <><div className="form-grid"><label className="full">Email<input type="email" autoComplete="username" value={email} onChange={e => setEmail(e.target.value)}/></label><label className="full">Password<input type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)}/></label></div>{!authConfigured && <Notice message="Frontend Supabase configuration is pending. Demo mode is ready."/>}<button className="primary-button" disabled={busy || !authConfigured || !email || !password || mode !== "live"} onClick={signIn}><LockKeyhole size={16}/> Sign in to Supabase</button><p className="helper-text">Switch to Live mode to enable external authentication.</p></>}</section>
          <section className="panel form-panel"><SectionTitle title="Provider vault" subtitle="Keys are sent to the authenticated backend over its configured connection."/><div className="form-grid"><label className="full">Provider<select value={credentialProvider} onChange={e => setCredentialProvider(e.target.value as Provider)}>{providers.map(p => <option value={p} key={p}>{providerNames[p]}</option>)}</select></label><label className="full">API key<input type="password" autoComplete="off" value={providerKey} onChange={e => setProviderKey(e.target.value)} placeholder="Enter provider API key"/></label></div><button className="primary-button" disabled={!liveReady || busy || !providerKey} onClick={saveCredential}><ShieldCheck size={17}/> Secure credential</button><p className="helper-text">Sign in and enable Live mode to save a credential. Saved keys are encrypted with Fernet in the backend.</p></section></div>
          <section className="panel form-panel"><SectionTitle title="Supported providers" subtitle="Connect your own API credentials."/>{providers.map(p => <div className="provider-row" key={p}><ProviderMark provider={p}/><div><strong>{providerNames[p]}</strong><p>Bring your own key</p></div><span className={`pill ${savedProviders.includes(p) ? "positive" : "neutral"}`}>{savedProviders.includes(p) ? "Saved this session" : "Available"}</span></div>)}</section>
        </>}
      </div>
    </main>
  </div>;
}

export type Provider = "openai" | "anthropic" | "gemini";
export type Objective = "quality" | "cost" | "latency";
export type Candidate = {
  provider: Provider; model: string; estimated_cost_usd: number;
  estimated_latency_seconds: number; quality_score: number; available: boolean;
};
export type Usage = { input_tokens: number; output_tokens: number; estimated_cost_usd: number; latency_ms: number };
export type Policy = { allowed_providers: Provider[]; max_estimated_cost_usd: number; max_latency_seconds: number;
  allow_provider_fallback: boolean; min_quality_score: number; objective: Objective };
export type EvaluationCase = { name: string; input_text: string; expected: string; match: "exact" | "contains" };
export type CaseResult = { case_name: string; run_id: string; status: string; passed: boolean; usage: Usage };
export type ModelResult = { candidate: Candidate; cases: CaseResult[]; success_rate: number; complete: boolean };
export type Report = {
  benchmark_id: string | null; name: string; task_fingerprint: string; models: ModelResult[];
  recommendation: { selected: Candidate; rejected: string[]; reason: string } | null;
  total_estimated_cost_usd: number; elapsed_seconds: number; complete: boolean;
};
export type Outcome = { run_id: string; status: string; output: string | null; waiting_for_approval_node_id: string | null;
  usage: Usage; error_code: string | null };
export type BenchmarkInput = { name: string; prompt: string; system_prompt: string; cases: EvaluationCase[];
  candidates: Candidate[]; routing_policy: Policy; max_total_estimated_cost_usd: number; max_total_seconds: number };

export const providerNames: Record<Provider, string> = { openai: "OpenAI", anthropic: "Anthropic", gemini: "Google Gemini" };
export const providers: Provider[] = ["openai", "anthropic", "gemini"];
export const defaultPolicy: Policy = { allowed_providers: providers, max_estimated_cost_usd: 1,
  max_latency_seconds: 120, allow_provider_fallback: true, min_quality_score: 0.8, objective: "cost" };
export const defaultCandidates: Candidate[] = [
  { provider: "gemini", model: "gemini-flash", estimated_cost_usd: 0.0042, estimated_latency_seconds: 1.4, quality_score: 0.92, available: true },
  { provider: "openai", model: "openai-mini", estimated_cost_usd: 0.0086, estimated_latency_seconds: 2.1, quality_score: 0.95, available: true },
  { provider: "anthropic", model: "claude-sonnet", estimated_cost_usd: 0.0185, estimated_latency_seconds: 3.6, quality_score: 1, available: true },
];
export const defaultCases: EvaluationCase[] = [
  { name: "Key finding", input_text: "The research team found a 24% reduction in processing time after automating document review.", expected: "24%", match: "contains" },
  { name: "Identify topic", input_text: "A study compares retrieval-augmented generation with fine-tuning for technical documentation.", expected: "retrieval", match: "contains" },
  { name: "Extract decision", input_text: "The team decided to use short-running agents with human approval for high-risk actions.", expected: "approval", match: "contains" },
];
export const defaultPrompt = "Summarize the key finding in this text: {{input}}";
export function selectCandidate(candidates: Candidate[], policy: Policy) {
  const eligible = candidates.filter(c => c.available && policy.allowed_providers.includes(c.provider) &&
    c.quality_score >= policy.min_quality_score && c.estimated_cost_usd <= policy.max_estimated_cost_usd &&
    c.estimated_latency_seconds <= policy.max_latency_seconds);
  return [...eligible].sort((a, b) => {
    const q = b.quality_score - a.quality_score, c = a.estimated_cost_usd - b.estimated_cost_usd,
      l = a.estimated_latency_seconds - b.estimated_latency_seconds;
    return (policy.objective === "cost" ? c || q || l : policy.objective === "latency" ? l || q || c : q || c || l)
      || a.provider.localeCompare(b.provider) || a.model.localeCompare(b.model);
  })[0];
}
export function demoReport(name: string, candidates: Candidate[], cases: EvaluationCase[], policy: Policy): Report {
  const models = candidates.map((candidate, index) => {
    const sample = cases.map((test, i) => ({ case_name: test.name, run_id: `demo-${index}-${i}`, status: "succeeded",
      passed: i < Math.round(candidate.quality_score * cases.length),
      usage: { input_tokens: 420 + i * 80, output_tokens: 110 + index * 35,
        estimated_cost_usd: candidate.estimated_cost_usd, latency_ms: candidate.estimated_latency_seconds * 1000 } }));
    return { candidate, cases: sample, success_rate: 1, complete: true };
  });
  const selected = selectCandidate(candidates, policy);
  return { benchmark_id: null, name, task_fingerprint: "demo", models,
    recommendation: selected ? { selected, rejected: [], reason: `Sample selection for the ${policy.objective} objective using the configured quality, cost and latency limits.` } : null,
    total_estimated_cost_usd: candidates.reduce((sum, c) => sum + c.estimated_cost_usd * cases.length, 0),
    elapsed_seconds: candidates.reduce((sum, c) => sum + c.estimated_latency_seconds * cases.length, 0), complete: true };
}

export async function api<T>(path: string, method: string, payload?: unknown, token?: string): Promise<T> {
  const response = await fetch(`/backend${path}`, {
    method, headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: payload === undefined ? undefined : JSON.stringify(payload), cache: "no-store",
  });
  if (!response.ok) {
    let message = `Backend request failed (${response.status}).`;
    try { const result = await response.json(); if (typeof result.detail === "string") message = result.detail; }
    catch { /* Keep the generic message when a proxy returns non-JSON. */ }
    throw new Error(message);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

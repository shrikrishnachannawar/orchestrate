-- Immutable workflow snapshots make benchmark and cost comparisons reproducible.
create table if not exists public.execution_runs (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    workflow_name text not null,
    workflow_snapshot jsonb not null,
    routing_policy jsonb not null,
    status text not null check (status in ('queued', 'running', 'waiting_approval', 'succeeded', 'failed', 'cancelled')),
    created_at timestamptz not null default now(),
    started_at timestamptz,
    completed_at timestamptz
);

create table if not exists public.execution_node_attempts (
    id uuid primary key default gen_random_uuid(),
    run_id uuid not null references public.execution_runs(id) on delete cascade,
    node_id text not null,
    attempt_number integer not null check (attempt_number >= 1),
    status text not null check (status in ('pending', 'running', 'waiting_approval', 'succeeded', 'failed', 'skipped')),
    provider text check (provider in ('openai', 'anthropic', 'gemini')),
    model text,
    input_tokens integer check (input_tokens >= 0),
    output_tokens integer check (output_tokens >= 0),
    estimated_cost_usd numeric(12, 6) check (estimated_cost_usd >= 0),
    latency_ms integer check (latency_ms >= 0),
    error_code text,
    started_at timestamptz,
    completed_at timestamptz,
    unique (run_id, node_id, attempt_number)
);

create table if not exists public.execution_events (
    id bigint generated always as identity primary key,
    run_id uuid not null references public.execution_runs(id) on delete cascade,
    node_attempt_id uuid references public.execution_node_attempts(id) on delete cascade,
    event_type text not null,
    data jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists execution_runs_user_created_idx on public.execution_runs(user_id, created_at desc);
create index if not exists execution_attempts_run_idx on public.execution_node_attempts(run_id, node_id);
create index if not exists execution_events_run_idx on public.execution_events(run_id, id);

alter table public.execution_runs enable row level security;
alter table public.execution_node_attempts enable row level security;
alter table public.execution_events enable row level security;

create policy "Users can read their own runs"
on public.execution_runs for select using (auth.uid() = user_id);

create policy "Users can read their own node attempts"
on public.execution_node_attempts for select using (
    exists (select 1 from public.execution_runs run where run.id = run_id and run.user_id = auth.uid())
);

create policy "Users can read their own execution events"
on public.execution_events for select using (
    exists (select 1 from public.execution_runs run where run.id = run_id and run.user_id = auth.uid())
);

create table if not exists public.model_benchmarks (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    result jsonb not null,
    created_at timestamptz not null default now()
);

create index if not exists model_benchmarks_user_created_idx on public.model_benchmarks(user_id, created_at desc);
alter table public.model_benchmarks enable row level security;
create policy "Users can read their own benchmarks"
    on public.model_benchmarks for select using (auth.uid() = user_id);

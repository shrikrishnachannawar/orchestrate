-- Execute this in the Supabase SQL editor before enabling credential storage.
create table if not exists public.user_keys (
    user_id uuid not null references auth.users(id) on delete cascade,
    provider text not null check (provider in ('openai', 'anthropic', 'gemini')),
    encrypted_key text not null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    primary key (user_id, provider)
);

alter table public.user_keys enable row level security;

create policy "Users can read their own credential metadata"
on public.user_keys for select
using (auth.uid() = user_id);

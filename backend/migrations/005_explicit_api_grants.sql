-- Existing projects may grant browser roles broad table privileges by default.
-- The vault is server-only; authenticated users retain owner-scoped reads of telemetry.
revoke all on table public.user_keys, public.execution_runs,
    public.execution_node_attempts, public.execution_events, public.model_benchmarks
    from public, anon, authenticated;

grant select on table public.execution_runs, public.execution_node_attempts,
    public.execution_events, public.model_benchmarks to authenticated;

grant select, insert, update on table public.user_keys, public.execution_runs,
    public.execution_node_attempts to service_role;
grant select, insert on table public.execution_events, public.model_benchmarks to service_role;
grant usage on sequence public.execution_events_id_seq to service_role;

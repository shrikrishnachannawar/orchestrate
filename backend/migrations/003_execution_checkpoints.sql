-- Continuation state contains workflow inputs and outputs encrypted by Fernet.
-- A conditional update on status and pending_node_id claims approval once.
alter table public.execution_runs
    add column if not exists encrypted_checkpoint text,
    add column if not exists pending_node_id text;

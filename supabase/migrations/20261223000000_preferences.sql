-- Watchlist und Einstellungen, eine Zeile je Person (TERMINAL_PROFILE in .env).
create table public.preferences (
  profile text primary key check (profile ~ '^[a-z0-9_-]{1,30}$'),
  data jsonb not null check (jsonb_typeof(data) = 'object' and pg_column_size(data) < 20000),
  updated_at timestamptz not null default now()
);

-- Nur das Backend (service_role) darf zugreifen. Ohne Policies sieht der öffentliche Key nichts.
alter table public.preferences enable row level security;
revoke all on public.preferences from anon, authenticated, service_role;
grant select, insert, update on public.preferences to service_role;

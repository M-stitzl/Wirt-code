-- Papierdepot: je Woche und Sektor genau eine Rangliste aus IDEA. Nur Ränge und Noten, keine Kurse.
create table public.idea_snapshots (
  week date not null check (extract(isodow from week) = 1),
  sector text not null check (sector ~ '^[a-z]{1,20}$'),
  day date not null check (day between week and week + 6),
  data jsonb not null check (jsonb_typeof(data) = 'object' and pg_column_size(data) < 20000),
  created_at timestamptz not null default now(),
  primary key (week, sector)
);

-- Nur das Backend (service_role) darf zugreifen. Bewusst ohne update und delete: Einträge bleiben,
-- auch wenn sie falsch lagen.
alter table public.idea_snapshots enable row level security;
revoke all on public.idea_snapshots from anon, authenticated, service_role;
grant select, insert on public.idea_snapshots to service_role;

-- Esquema para cuando el MVP pase de archivos locales a Supabase.
-- Las tablas financieras (workspace_files, mappings, model_runs) son privadas por RLS.

create table companies (
  slug text primary key,
  name text not null,
  legal_name text,
  industry text,
  city text,
  state text,
  size text,
  website text,
  source text,
  denue_id text,
  created_at timestamptz default now()
);
alter table companies enable row level security;
create policy "perfiles públicos" on companies for select using (true);

create table workspaces (
  id uuid primary key default gen_random_uuid(),
  company_slug text references companies(slug),
  owner uuid references auth.users(id),
  claimant jsonb not null,
  verified boolean default false,
  step text default 'subir',
  paid boolean default false,
  paid_at timestamptz,
  stats jsonb,
  created_at timestamptz default now()
);

create table workspace_files (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid references workspaces(id) on delete cascade,
  storage_path text not null,       -- bucket privado "libros"
  kind text check (kind in ('mayor','saldos')),
  size bigint,
  uploaded_at timestamptz default now()
);

create table trial_balances (
  workspace_id uuid primary key references workspaces(id) on delete cascade,
  data jsonb not null,
  ok boolean not null,
  created_at timestamptz default now()
);

create table mappings (
  workspace_id uuid references workspaces(id) on delete cascade,
  code text,
  name text,
  section text,
  category text,
  concept text,
  confidence numeric,
  source text,
  needs_review boolean,
  confirmed boolean default false,
  primary key (workspace_id, code)
);

-- Memoria compartida de mapeos (sin montos ni nombres de clientes)
create table mapping_library (
  code text,
  name text,
  section text,
  category text,
  concept text,
  times_confirmed int default 1,
  primary key (code, name)
);

create table model_runs (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid references workspaces(id) on delete cascade,
  result jsonb not null,
  created_at timestamptz default now()
);

alter table workspaces enable row level security;
alter table workspace_files enable row level security;
alter table trial_balances enable row level security;
alter table mappings enable row level security;
alter table model_runs enable row level security;
create policy "solo el dueño" on workspaces for all using (owner = auth.uid());
create policy "solo el dueño" on workspace_files for all using (workspace_id in (select id from workspaces where owner = auth.uid()));
create policy "solo el dueño" on trial_balances for all using (workspace_id in (select id from workspaces where owner = auth.uid()));
create policy "solo el dueño" on mappings for all using (workspace_id in (select id from workspaces where owner = auth.uid()));
create policy "solo el dueño" on model_runs for all using (workspace_id in (select id from workspaces where owner = auth.uid()));

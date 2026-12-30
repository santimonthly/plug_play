-- Base de empresas de México de Monthly (64,455 empresas con ventas, EBIT, empleados y NAICS).
-- Se guarda aparte, privada (solo la lee y escribe el motor con la llave de servicio): las ventas y el EBIT vienen de
-- fuentes con licencia (InfoMex, Techsalerator, WVB) y no se muestran en el perfil público.
-- Correr una vez en Supabase → SQL editor, antes de scripts/agregar_base_monthly.py.

create table if not exists public.empresas_monthly (
  id_monthly          integer primary key,          -- columna ID del Excel
  nombre              text not null,                -- razón social como viene
  nombre_norm         text,                         -- sin acentos, signos ni "S.A. de C.V.", para cruzar con el DENUE
  industria           text,                         -- industria de Monthly (Excel)
  subindustria        text,
  actividad           text,
  descripcion         text,
  sitio_web           text,
  dominio             text,
  ciudad              text,
  naics               text,
  otras_actividades   text,
  otras_industrias    text,
  ventas_mxn_m        numeric,
  anio_ventas         text,                         -- año o "Estimado"
  otras_ventas_mxn_m  text,
  fuente_ventas       text,
  ebit_mxn_m          numeric,
  margen_ebit         numeric,
  uai_mxn_m           numeric,                      -- utilidad antes de impuestos
  empleados           integer,
  empleados_rango     text,
  anio_empleados      text,
  auditado            text,
  consolidado         text,
  revisar             text,                         -- aviso de calidad del Excel (unidades, nombre repetido…)
  industry_tag_id     text,                         -- tag de Monthly-CAT asignado por el NAICS
  industry_tag        text,
  sector              text,
  tag_confianza       text,
  drivers             text,
  denue_id            bigint,                       -- id de la empresa en el directorio del DENUE, si coincide
  en_directorio       text,                         -- denue | linkedin | null
  en_buscador         boolean default false,
  actualizado         timestamptz default now()
);
create index if not exists empresas_monthly_dominio on public.empresas_monthly (dominio);
create index if not exists empresas_monthly_nombre_norm on public.empresas_monthly (nombre_norm);
alter table public.empresas_monthly enable row level security;

create table if not exists public.empresas_monthly_financieros (
  id_monthly   integer references public.empresas_monthly (id_monthly) on delete cascade,
  periodo      text not null,                       -- 2020, 2021… o Q1-26
  ventas       numeric, margen_bruto numeric, ebit numeric, margen_ebit numeric, uai numeric, impuestos numeric,
  utilidad_neta numeric, activos numeric, ppe numeric, intangibles numeric, efectivo numeric, pasivos numeric,
  capital      numeric, deuda numeric,
  fuente       text,
  primary key (id_monthly, periodo)
);
alter table public.empresas_monthly_financieros enable row level security;

-- Nombre normalizado igual al del script: minúsculas, sin acentos ni signos, sin la sociedad mercantil
create or replace function public.norm_razon(t text) returns text
language sql immutable as $$
  select trim(regexp_replace(regexp_replace(regexp_replace(
           translate(lower(coalesce(t, '')), 'áéíóúüñàèìòù.,', 'aeiouunaeiou  '),
           '[^a-z0-9 ]', ' ', 'g'),
           '\m(s ?a ?b|s ?a ?p ?i|s ?a|s ?de ?r ?l|s ?r ?l|s ?c|a ?c|de c ?v|c ?v|de r ?l|de|sofom|e ?n ?r|s ?a ?s|e ?p ?e|e ?p ?s)\M', ' ', 'g'),
           '\s+', ' ', 'g'))
$$;

-- Permisos para el motor (la llave de servicio). Sin esto Supabase responde 403 "permission denied".
grant select, insert, update, delete on public.empresas_monthly to service_role;
grant select, insert, update, delete on public.empresas_monthly_financieros to service_role;

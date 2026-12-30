-- Empresas de Monterrey (y luego otras ciudades) que salieron de Apollo + LinkedIn y NO están en el directorio
-- del DENUE. Se guardan aparte para decidir después si entran al buscador. Privada: solo la escribe y lee el
-- script con la llave de servicio. Correr una vez en Supabase → SQL editor.
create table if not exists public.empresas_linkedin (
  dominio       text primary key,
  nombre        text not null,
  linkedin_url  text,
  logo_url      text,
  industria     text,
  descripcion   text,
  empleados     text,
  rango_apollo  text,
  sede          text,
  telefono      text,
  fundada       integer,
  apollo_id     text,
  en_buscador   boolean default false,   -- para marcar las que se publiquen
  actualizado   timestamptz default now()
);

alter table public.empresas_linkedin enable row level security;

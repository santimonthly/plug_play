-- Datos de LinkedIn (vía Monid) para el directorio: una fila por dominio en directorio_marcas.
-- Los llena engine/scripts/enriquecer_linkedin.py. Correr una vez en Supabase → SQL editor.
alter table public.directorio_marcas
  add column if not exists linkedin_url         text,
  add column if not exists linkedin_industria   text,
  add column if not exists linkedin_descripcion text,
  add column if not exists linkedin_empleados   text,
  add column if not exists linkedin_estado      text,          -- ok | sin_match
  add column if not exists linkedin_confianza   real,
  add column if not exists linkedin_revisado    timestamptz;

create index if not exists directorio_marcas_linkedin_estado on public.directorio_marcas (linkedin_estado);

-- Para que el perfil público muestre la industria de LinkedIn hay que agregar linkedin_industria (y si se quiere
-- linkedin_empleados) a lo que regresa directorio_empresa(empresa_id). El logo y la descripción no lo necesitan:
-- el script los escribe en logo_url y descripcion, que la función ya regresa.

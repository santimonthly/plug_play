-- Lo que el perfil público muestra de LinkedIn. Solo las empresas confirmadas por su sitio web (linkedin_estado = 'ok');
-- las que coincidieron solo por nombre ('revisar') no se muestran. Correr una vez en Supabase → SQL editor.
-- Es una función aparte para no tocar directorio_empresa: el motor la llama con el dominio de la empresa.
create or replace function public.directorio_linkedin(p_dominio text)
returns table (linkedin_url text, linkedin_industria text, linkedin_empleados text, descripcion_fuente text)
language sql
stable
security definer
set search_path = public
as $$
  select m.linkedin_url, m.linkedin_industria, m.linkedin_empleados, m.descripcion_fuente
  from public.directorio_marcas m
  where m.dominio = p_dominio and m.linkedin_estado = 'ok'
  limit 1
$$;

revoke all on function public.directorio_linkedin(text) from public;
grant execute on function public.directorio_linkedin(text) to anon, authenticated;

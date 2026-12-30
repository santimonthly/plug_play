-- Logos 3D mate e industry tags de LinkedIn en el directorio. Correr una vez en Supabase (monthly-Base) → SQL editor,
-- antes de scripts/subir_logos3d.py y scripts/subir_tags.py. No borra nada: los logos de siempre se quedan en logo_url
-- y el buscador y el perfil usan el 3D cuando existe.

alter table public.directorio_marcas add column if not exists logo3d_url text;
alter table public.empresas_linkedin add column if not exists logo3d_url text;

-- Industry tag de Monthly y drivers de cada empresa sacada de LinkedIn (Monterrey, Jalisco), por dominio.
-- Las empresas del DENUE conservan su propio tag (empresas.tag_id); esta tabla es para las de LinkedIn.
create table if not exists public.linkedin_tags (
  dominio          text primary key,
  nombre           text,
  industry_tag_id  text,
  industry_tag     text,
  sector           text,
  industria        text,
  confianza        text,                 -- alta | media | baja
  regla            text,                 -- por qué se asignó
  drivers          text,                 -- KPIs de Monthly separados por " | "
  li_industria     text,
  actualizado      timestamptz default now()
);
alter table public.linkedin_tags enable row level security;
grant select, insert, update, delete on public.linkedin_tags to service_role;
grant select, insert, update, delete on public.empresas_linkedin to service_role;
grant select, insert, update on public.directorio_marcas to service_role;

create or replace function public.directorio_buscar(q text, lim integer default 8)
 returns table(id bigint, nombre text, razon_social text, actividad text, industria text, tag text, emoji text, sector text,
               tamano text, sitio_web text, dominio text, logo_url text, marca text, unidades bigint, descripcion text)
 language plpgsql stable security definer
 set search_path to 'public', 'extensions'
as $function$
declare
  t text := public.norm_texto(q);
  n int := least(greatest(lim, 1), 40);
  ids bigint[];
  vars text[];
begin
  if length(t) < 2 then return; end if;

  -- 1. empiezan con el texto
  select array_agg(x.id) into ids from (
    select e.id from public.empresas e
    left join public.directorio_marcas m on m.empresa_id = e.id
    where e.comercial_busqueda like t || '%' or e.nombre_busqueda like t || '%'
    order by (coalesce(m.logo3d_url, m.logo_url) is not null) desc, (m.dominio is not null) desc,
      case e.tamano when '251 y más personas' then 1 when '101 a 250 personas' then 2
        when '51 a 100 personas' then 3 when '31 a 50 personas' then 4
        when '11 a 30 personas' then 5 else 6 end,
      length(e.comercial_busqueda)
    limit n
  ) x;

  -- 2. lo contienen
  if coalesce(array_length(ids, 1), 0) < n and length(t) >= 3 then
    select coalesce(ids, '{}') || coalesce(array_agg(x.id), '{}') into ids from (
      select e.id from public.empresas e
      left join public.directorio_marcas m on m.empresa_id = e.id
      where (e.comercial_busqueda like '%' || t || '%' or e.nombre_busqueda like '%' || t || '%')
        and not (e.id = any(coalesce(ids, '{}')))
      order by (coalesce(m.logo3d_url, m.logo_url) is not null) desc, (m.dominio is not null) desc,
        case e.tamano when '251 y más personas' then 1 when '101 a 250 personas' then 2
          when '51 a 100 personas' then 3 when '31 a 50 personas' then 4
          when '11 a 30 personas' then 5 else 6 end
      limit n - coalesce(array_length(ids, 1), 0)
    ) x;
  end if;

  -- 3. se le parecen (errores de dedo), los más parecidos primero. Primero con el índice de trigramas (parecido de 0.6
  --    o más, el estándar de Postgres); si aún faltan, el texto con una letra cambiada, de más, de menos
  --    o dos letras volteadas (también con el índice).
  if coalesce(array_length(ids, 1), 0) < n and length(t) >= 4 then
    select coalesce(ids, '{}') || coalesce(array_agg(x.id), '{}') into ids from (
      select e.id from public.empresas e
      left join public.directorio_marcas m on m.empresa_id = e.id
      where (t <% e.comercial_busqueda or t <% e.nombre_busqueda)
        and not (e.id = any(coalesce(ids, '{}')))
      order by greatest(word_similarity(t, coalesce(e.comercial_busqueda, '')),
                        word_similarity(t, coalesce(e.nombre_busqueda, ''))) desc,
        (m.logo_url is not null) desc, (m.dominio is not null) desc
      limit n - coalesce(array_length(ids, 1), 0)
    ) x;
  end if;
  if coalesce(array_length(ids, 1), 0) < n and length(t) >= 4 then
    vars := public.dir_variantes(t);
    select coalesce(ids, '{}') || coalesce(array_agg(x.id), '{}') into ids from (
      select e.id from public.empresas e
      left join public.directorio_marcas m on m.empresa_id = e.id
      where (e.comercial_busqueda like any(vars) or e.nombre_busqueda like any(vars))
        and not (e.id = any(coalesce(ids, '{}')))
      order by greatest(word_similarity(t, coalesce(e.comercial_busqueda, '')),
                        word_similarity(t, coalesce(e.nombre_busqueda, ''))) desc,
        (m.logo_url is not null) desc, (m.dominio is not null) desc,
        case e.tamano when '251 y más personas' then 1 when '101 a 250 personas' then 2
          when '51 a 100 personas' then 3 when '31 a 50 personas' then 4
          when '11 a 30 personas' then 5 else 6 end
      limit n - coalesce(array_length(ids, 1), 0)
    ) x;
  end if;

  return query
    select e.id,
           public.dir_nombre(e.nombre_comercial, e.razon_social, e.nombre_empresa_fallback, m.linkedin_nombre, m.linkedin_estado, m.nombre_sitio),
           e.razon_social, e.actividad, it.industria, it.tag, it.emoji, s.nombre, e.tamano, e.sitio_web,
           m.dominio, coalesce(m.logo3d_url, m.logo_url), m.marca,
           case when m.marca is null then null
                else (select count(*) from public.directorio_marcas m2 where m2.marca = m.marca) end,
           m.descripcion
    from unnest(ids) with ordinality u(eid, ord)
    join public.empresas e on e.id = u.eid
    left join public.directorio_marcas m on m.empresa_id = e.id
    left join public.industry_tags it on it.id = e.tag_id
    left join public.sectores s on s.codigo = it.sector_codigo
    order by u.ord;
end;
$function$;

create or replace function public.directorio_empresa(empresa_id bigint)
 returns table(id bigint, nombre text, razon_social text, actividad text, industria text, tag text, emoji text, sector text,
               definicion text, tamano text, sitio_web text, dominio text, logo_url text, marca text, unidades bigint, descripcion text)
 language sql stable security definer
 set search_path to 'public'
as $function$
  select e.id,
         public.dir_nombre(e.nombre_comercial, e.razon_social, e.nombre_empresa_fallback, m.linkedin_nombre, m.linkedin_estado, m.nombre_sitio),
         e.razon_social, e.actividad, it.industria, it.tag, it.emoji, s.nombre, it.definicion, e.tamano, e.sitio_web,
         m.dominio, coalesce(m.logo3d_url, m.logo_url), m.marca,
         case when m.marca is null then null
              else (select count(*) from public.directorio_marcas m2 where m2.marca = m.marca) end,
         m.descripcion
  from public.empresas e
  left join public.directorio_marcas m on m.empresa_id = e.id
  left join public.industry_tags it on it.id = e.tag_id
  left join public.sectores s on s.codigo = it.sector_codigo
  where e.id = directorio_empresa.empresa_id;
$function$;

-- En la lista de unidades de una marca, el nombre de cada establecimiento (no el de LinkedIn de toda la marca)
create or replace function public.directorio_unidades(p_marca text, lim integer default 30)
 returns table(id bigint, nombre text, razon_social text, actividad text, tamano text)
 language sql stable security definer
 set search_path to 'public'
as $function$
  select e.id, public.dir_nombre(e.nombre_comercial, e.razon_social, e.nombre_empresa_fallback, null, null),
         e.razon_social, e.actividad, e.tamano
  from public.directorio_marcas m join public.empresas e on e.id = m.empresa_id
  where m.marca = p_marca
  order by case e.tamano when '251 y más personas' then 1 when '101 a 250 personas' then 2
    when '51 a 100 personas' then 3 when '31 a 50 personas' then 4 when '11 a 30 personas' then 5 else 6 end
  limit least(greatest(lim, 1), 100);
$function$;

select (select count(*) from public.directorio_marcas where logo3d_url is not null) as directorio_con_logo3d,
       (select count(*) from public.empresas_linkedin where logo3d_url is not null) as linkedin_con_logo3d,
       (select count(*) from public.linkedin_tags) as linkedin_con_tag;

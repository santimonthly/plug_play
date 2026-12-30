-- Buscador: mejor orden para los errores de dedo. Antes, "cemx" llenaba la lista con nombres que traen "cemx" en medio
-- ("Megaforcemx") y nunca llegaba a buscar el parecido, así que Cemex no salía. Ahora el orden es:
--   1. el nombre empieza con el texto · 2. una palabra empieza con el texto · 3. errores de dedo al inicio del nombre o de
--   una palabra · 4. el texto en medio de una palabra. Dentro de cada grupo, primero las que tienen logo, sitio y tamaño; en los errores de dedo,
-- también las marcas con más unidades (Cemex antes que Cemix).
-- Correr una vez en Supabase (monthly-Base) → SQL editor, después de 0009.

-- Variantes del texto como inicio de palabra: una letra cambiada, de más, de menos o dos volteadas ("cemx" → "cem_x%")
create or replace function public.dir_variantes_inicio(t text) returns text[] language sql immutable as $$
  select array_agg(distinct p || '%') from (
    select overlay(t placing '_' from i for 1) p from generate_series(2, length(t)) i
    union all select overlay(t placing '' from i for 1) from generate_series(2, length(t)) i
    union all select overlay(t placing '_' from i for 0) from generate_series(2, length(t) + 1) i
    union all select overlay(t placing substr(t, i + 1, 1) || substr(t, i, 1) from i for 2) from generate_series(1, length(t) - 1) i
  ) v where length(p) >= 4 and p <> t
$$;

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
  ini text[];
  pal text[];
begin
  if length(t) < 2 then return; end if;

  -- 1. el nombre empieza con el texto
  if coalesce(array_length(ids, 1), 0) < n and length(t) >= 2 then
    select coalesce(ids, '{}') || coalesce(array_agg(x.id), '{}') into ids from (
      select e.id from public.empresas e
      left join public.directorio_marcas m on m.empresa_id = e.id
      where (e.comercial_busqueda like t || '%' or e.nombre_busqueda like t || '%')
        and not (e.id = any(coalesce(ids, '{}')))
      order by (coalesce(m.logo3d_url, m.logo_url) is not null) desc, (m.dominio is not null) desc,
        case e.tamano when '251 y más personas' then 1 when '101 a 250 personas' then 2
          when '51 a 100 personas' then 3 when '31 a 50 personas' then 4
          when '11 a 30 personas' then 5 else 6 end,
        length(e.comercial_busqueda)
      limit n - coalesce(array_length(ids, 1), 0)
    ) x;
  end if;

  -- 2. una palabra del nombre empieza con el texto
  if coalesce(array_length(ids, 1), 0) < n and length(t) >= 3 then
    select coalesce(ids, '{}') || coalesce(array_agg(x.id), '{}') into ids from (
      select e.id from public.empresas e
      left join public.directorio_marcas m on m.empresa_id = e.id
      where (e.comercial_busqueda like '% ' || t || '%' or e.nombre_busqueda like '% ' || t || '%')
        and not (e.id = any(coalesce(ids, '{}')))
      order by (coalesce(m.logo3d_url, m.logo_url) is not null) desc, (m.dominio is not null) desc,
        case e.tamano when '251 y más personas' then 1 when '101 a 250 personas' then 2
          when '51 a 100 personas' then 3 when '31 a 50 personas' then 4
          when '11 a 30 personas' then 5 else 6 end
      limit n - coalesce(array_length(ids, 1), 0)
    ) x;
  end if;

  ini := public.dir_variantes_inicio(t);
  pal := array(select '% ' || v from unnest(ini) v);

  -- 3. errores de dedo: el nombre o una palabra empiezan con el texto con una letra cambiada, de más, de menos o dos volteadas
  if coalesce(array_length(ids, 1), 0) < n and length(t) >= 4 then
    select coalesce(ids, '{}') || coalesce(array_agg(x.id), '{}') into ids from (
      select e.id from public.empresas e
      left join public.directorio_marcas m on m.empresa_id = e.id
      where (e.comercial_busqueda like any(ini) or e.nombre_busqueda like any(ini) or e.comercial_busqueda like any(pal) or e.nombre_busqueda like any(pal))
        and not (e.id = any(coalesce(ids, '{}')))
      order by (coalesce(m.logo3d_url, m.logo_url) is not null) desc,
        (select count(*) from public.directorio_marcas m2 where m2.marca = m.marca) desc, (m.dominio is not null) desc,
        case e.tamano when '251 y más personas' then 1 when '101 a 250 personas' then 2
          when '51 a 100 personas' then 3 when '31 a 50 personas' then 4
          when '11 a 30 personas' then 5 else 6 end
      limit n - coalesce(array_length(ids, 1), 0)
    ) x;
  end if;

  -- 4. el texto aparece en medio de una palabra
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

select string_agg(nombre, ' | ') as prueba_cemx from public.directorio_buscar('cemx', 8);

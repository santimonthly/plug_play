-- Orden del buscador por tamaño de empresa: entre nombres igual de parecidos sale primero la más grande
-- ("cemx" → Cemex antes que CEMA o CEMS). El peso es el número más alto que aparece en los empleados
-- ("1001-5000" → 5000, "251 y más personas" → 251) y +1 si tiene LinkedIn.
set statement_timeout = '600s';

create or replace function public.dir_peso(empleados text, linkedin text)
returns integer language sql immutable as $$
  select coalesce((select max(least((m)[1]::numeric, 1000000))::int
                   from regexp_matches(replace(coalesce(empleados, ''), ',', ''), '(\d+)', 'g') m), 0)
         + case when linkedin is not null then 1 else 0 end
$$;

alter table public.directorio add column if not exists peso integer not null default 0;
update public.directorio set peso = public.dir_peso(empleados, linkedin_url);
analyze public.directorio;

create or replace function public.directorio_buscar(q text, lim integer default 8)
 returns table(id bigint, nombre text, razon_social text, actividad text, industria text, tag text, emoji text, sector text,
               tamano text, sitio_web text, dominio text, logo_url text, marca text, unidades bigint, descripcion text)
 language plpgsql stable security definer
 set search_path to 'public', 'extensions'
as $function$
declare
  t text := public.norm_texto(q);
  n int := least(greatest(lim, 1), 40);
  ids bigint[] := '{}';
  w text;
begin
  if length(t) < 2 then return; end if;

  -- 1. el nombre empieza con el texto
  select ids || coalesce(array_agg(x.id), '{}') into ids from (
    select d.id from public.directorio d
    where d.activo and d.busqueda like t || '%'
    order by d.peso desc, (d.logo_url is not null) desc, (d.descripcion is not null) desc, length(d.nombre)
    limit n) x;

  -- 2. una palabra del nombre empieza con el texto
  if coalesce(array_length(ids, 1), 0) < n and length(t) >= 3 then
    select ids || coalesce(array_agg(x.id), '{}') into ids from (
      select d.id from public.directorio d
      where d.activo and d.busqueda like '% ' || t || '%' and not (d.id = any(ids))
      order by d.peso desc, (d.logo_url is not null) desc, (d.descripcion is not null) desc, length(d.nombre)
      limit n - coalesce(array_length(ids, 1), 0)) x;
  end if;

  -- 3. errores de dedo: palabras que se parecen a la palabra más larga del texto
  if coalesce(array_length(ids, 1), 0) < n and length(t) >= 4 then
    w := (select p from regexp_split_to_table(t, '\s+') p order by length(p) desc limit 1);
    if length(w) >= 4 then
      select ids || coalesce(array_agg(x.id), '{}') into ids from (
        select d.id
        from (select dp.palabra, similarity(dp.palabra, w) sim from public.dir_palabras dp
              order by dp.palabra <-> w limit 100) c
        join public.dir_empresa_palabras ep on ep.palabra = c.palabra
        join public.directorio d on d.id = ep.empresa_id
        where d.activo and c.sim >= 0.3 and not (d.id = any(ids))
        group by d.id, d.peso, d.logo_url, d.descripcion, d.nombre
        order by round(max(c.sim)::numeric, 1) desc, d.peso desc, (d.logo_url is not null) desc, (d.descripcion is not null) desc, length(d.nombre)
        limit n - coalesce(array_length(ids, 1), 0)) x;
    end if;
  end if;

  -- 4. el texto en medio de una palabra
  if coalesce(array_length(ids, 1), 0) < n and length(t) >= 3 then
    select ids || coalesce(array_agg(x.id), '{}') into ids from (
      select d.id from public.directorio d
      where d.activo and d.busqueda like '%' || t || '%' and not (d.id = any(ids))
      order by d.peso desc, (d.logo_url is not null) desc, (d.descripcion is not null) desc, length(d.nombre)
      limit n - coalesce(array_length(ids, 1), 0)) x;
  end if;

  return query
    select d.id, d.nombre, d.razon_social, coalesce(d.actividad, d.industria_linkedin),
           coalesce(it.industria, d.industria_linkedin), it.tag, it.emoji, s.nombre, d.empleados, d.sitio_web,
           d.dominio, d.logo_url, null::text, null::bigint, d.descripcion
    from unnest(ids) with ordinality u(did, ord)
    join public.directorio d on d.id = u.did
    left join public.industry_tags it on it.id = d.industry_tag_id
    left join public.sectores s on s.codigo = it.sector_codigo
    order by u.ord;
end;
$function$;
grant execute on function public.directorio_buscar(text, integer) to anon, authenticated;

select string_agg(nombre, ' | ') as prueba_cemx from public.directorio_buscar('cemx', 8);

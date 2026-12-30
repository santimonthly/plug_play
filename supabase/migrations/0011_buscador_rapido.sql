-- Buscador más rápido con errores de dedo. La versión anterior (0010) tardaba más de lo que Supabase deja a la página
-- (unos segundos para el rol público) y el motor respondía 503. Ahora los errores de dedo se buscan en un vocabulario
-- de palabras del directorio con un índice de vecino más cercano, que responde en milisegundos.
-- Correr una vez en Supabase (monthly-Base) → SQL editor. Tarda uno o dos minutos (arma el vocabulario).
-- Si se agregan empresas al directorio: select public.dir_recalcular_palabras();

set statement_timeout = '600s';

create table if not exists public.dir_palabras (palabra text primary key);
create table if not exists public.dir_empresa_palabras (palabra text not null, empresa_id bigint not null,
                                                        primary key (palabra, empresa_id));
alter table public.dir_palabras enable row level security;
alter table public.dir_empresa_palabras enable row level security;

create or replace function public.dir_recalcular_palabras() returns bigint
language plpgsql security definer set search_path = public, extensions as $$
begin
  truncate public.dir_empresa_palabras, public.dir_palabras;
  insert into public.dir_empresa_palabras (palabra, empresa_id)
    select distinct p, id from (
      select id, regexp_split_to_table(coalesce(comercial_busqueda, '') || ' ' || coalesce(nombre_busqueda, ''), '[^a-z0-9]+') p
      from public.empresas) x
    where length(p) >= 4;
  insert into public.dir_palabras (palabra) select distinct palabra from public.dir_empresa_palabras;
  return (select count(*) from public.dir_palabras);
end $$;

select public.dir_recalcular_palabras() as palabras_en_el_vocabulario;
create index if not exists dir_palabras_trgm on public.dir_palabras using gist (palabra gist_trgm_ops);
analyze public.dir_palabras;
analyze public.dir_empresa_palabras;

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
  w text;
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

  -- 3. errores de dedo: palabras del directorio que se parecen a la palabra más larga del texto (índice de
  --    trigramas por vecino más cercano: "cemx" → cemex, "bimvo" → bimbo, "sorianna" → soriana)
  if coalesce(array_length(ids, 1), 0) < n and length(t) >= 4 then
    w := (select p from regexp_split_to_table(t, '\s+') p order by length(p) desc limit 1);
    if length(w) >= 4 then
      select coalesce(ids, '{}') || coalesce(array_agg(x.id), '{}') into ids from (
        select e.id
        from (select d.palabra, similarity(d.palabra, w) sim
                from public.dir_palabras d
               order by d.palabra <-> w
               limit 12) c
        join public.dir_empresa_palabras ep on ep.palabra = c.palabra
        join public.empresas e on e.id = ep.empresa_id
        left join public.directorio_marcas m on m.empresa_id = e.id
        where c.sim >= 0.3 and not (e.id = any(coalesce(ids, '{}')))
        group by e.id, m.logo3d_url, m.logo_url, m.marca, m.dominio, e.tamano
        order by max(c.sim) desc, (coalesce(m.logo3d_url, m.logo_url) is not null) desc,
          (select count(*) from public.directorio_marcas m2 where m2.marca = m.marca) desc,
          (m.dominio is not null) desc,
          case e.tamano when '251 y más personas' then 1 when '101 a 250 personas' then 2
            when '51 a 100 personas' then 3 when '31 a 50 personas' then 4
            when '11 a 30 personas' then 5 else 6 end
        limit n - coalesce(array_length(ids, 1), 0)
      ) x;
    end if;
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

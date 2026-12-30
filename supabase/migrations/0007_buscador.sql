-- Buscador del directorio: nombre comercial en lugar de la razón social, y búsqueda que perdona errores de dedo.
-- Correr una vez en Supabase (proyecto monthly-Base) → SQL editor. No borra datos; reemplaza tres funciones con la
-- misma forma de respuesta, así que el motor no cambia.
--
-- 1. Nombre que se muestra, en este orden:
--      el nombre comercial del DENUE (si no está vacío y no es la misma razón social)
--      → el nombre de su perfil de LinkedIn (solo confirmados por su sitio)
--      → el nombre de respaldo que ya tenía la tabla (nombre_empresa_fallback)
--      → la razón social sin la sociedad mercantil ("Aceros Camesa", no "Aceros Camesa, S.A. de C.V.").
--    La razón social completa sigue saliendo en su propio campo.
-- 2. Búsqueda: primero lo que empieza con el texto, luego lo que lo contiene y, si faltan resultados y el texto tiene
--    4 letras o más, lo que se le parece: "cemx", "bimvo" o "sorianna" siguen encontrando a la empresa.

alter table public.directorio_marcas add column if not exists linkedin_nombre text;

-- Razón social sin sociedad mercantil ni signos sueltos al final
create or replace function public.dir_sin_sociedad(t text) returns text
language sql immutable as $$
  select nullif(trim(both ' ,.-' from regexp_replace(regexp_replace(coalesce(t, ''),
    '[\s,]+(s\.?\s?a\.?\s?p\.?\s?i\.?|s\.?\s?a\.?\s?b\.?|s\.?\s?a\.?\s?s\.?|s\.?\s?a\.?|s\.?\s?de\s?r\.?\s?l\.?|s\.?\s?r\.?\s?l\.?|s\.?\s?c\.?|a\.?\s?c\.?|s\.?\s?p\.?\s?r\.?)'
    || '(\s+de\s+(c\.?\s?v\.?|r\.?\s?l\.?|i\.?\s?p\.?))?(\s+sofom)?(\s+e\.?\s?n\.?\s?r\.?|\s+e\.?\s?r\.?)?\.?\s*$', '', 'i'),
    '\s+', ' ', 'g')), '')
$$;

create or replace function public.dir_nombre(comercial text, razon text, respaldo text, li_nombre text, li_estado text)
returns text language sql immutable as $$
  select coalesce(
    case when nullif(trim(comercial), '') is not null
              and upper(public.dir_sin_sociedad(comercial)) <> upper(coalesce(public.dir_sin_sociedad(razon), ''))
         then trim(comercial) end,
    case when li_estado = 'ok' then nullif(trim(li_nombre), '') end,
    nullif(trim(respaldo), ''),
    public.dir_sin_sociedad(razon),
    nullif(trim(comercial), ''),
    razon)
$$;

-- Índices de trigramas para buscar por parecido (solo si no existen ya en esas columnas)
do $$
begin
  if not exists (select 1 from pg_indexes where schemaname = 'public' and tablename = 'empresas'
                 and indexdef ilike '%gin_trgm_ops%' and indexdef ilike '%comercial_busqueda%') then
    execute 'create index empresas_comercial_busqueda_trgm on public.empresas using gin (comercial_busqueda gin_trgm_ops)';
  end if;
  if not exists (select 1 from pg_indexes where schemaname = 'public' and tablename = 'empresas'
                 and indexdef ilike '%gin_trgm_ops%' and indexdef ilike '%nombre_busqueda%') then
    execute 'create index empresas_nombre_busqueda_trgm on public.empresas using gin (nombre_busqueda gin_trgm_ops)';
  end if;
end $$;

-- El texto con una letra cambiada, de más, de menos o dos letras volteadas, como patrones LIKE que usan el índice
create or replace function public.dir_variantes(t text) returns text[] language sql immutable as $$
  select array_agg(distinct p) from (
    -- una letra cambiada
    select '%' || overlay(t placing '_' from i for 1) || '%' p from generate_series(1, length(t)) i
    union all -- una letra de más en lo escrito
    select '%' || overlay(t placing '' from i for 1) || '%' from generate_series(1, length(t)) i
    union all -- una letra de menos en lo escrito
    select '%' || overlay(t placing '_' from i for 0) || '%' from generate_series(2, length(t)) i
    union all -- dos letras volteadas
    select '%' || overlay(t placing substr(t, i + 1, 1) || substr(t, i, 1) from i for 2) || '%' from generate_series(1, length(t) - 1) i
  ) v where length(replace(p, '%', '')) >= 3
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
  vars text[];
begin
  if length(t) < 2 then return; end if;

  -- 1. empiezan con el texto
  select array_agg(x.id) into ids from (
    select e.id from public.empresas e
    left join public.directorio_marcas m on m.empresa_id = e.id
    where e.comercial_busqueda like t || '%' or e.nombre_busqueda like t || '%'
    order by (m.logo_url is not null) desc, (m.dominio is not null) desc,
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
      order by (m.logo_url is not null) desc, (m.dominio is not null) desc,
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
           public.dir_nombre(e.nombre_comercial, e.razon_social, e.nombre_empresa_fallback, m.linkedin_nombre, m.linkedin_estado),
           e.razon_social, e.actividad, it.industria, it.tag, it.emoji, s.nombre, e.tamano, e.sitio_web,
           m.dominio, m.logo_url, m.marca,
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
         public.dir_nombre(e.nombre_comercial, e.razon_social, e.nombre_empresa_fallback, m.linkedin_nombre, m.linkedin_estado),
         e.razon_social, e.actividad, it.industria, it.tag, it.emoji, s.nombre, it.definicion, e.tamano, e.sitio_web,
         m.dominio, m.logo_url, m.marca,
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

-- Para ver el efecto: cuántas empresas dejaban de mostrarse con su razón social
select count(*) filter (where nullif(trim(nombre_comercial), '') is null) as sin_nombre_comercial,
       count(*) as empresas
from public.empresas;

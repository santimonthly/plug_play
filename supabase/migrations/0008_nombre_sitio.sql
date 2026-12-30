-- Nombre comercial desde el sitio web: si el dominio de la empresa es una palabra completa y distintiva de su razón
-- social ("GRUPO MOTORMEXA GUADALAJARA" + grupomotormexa.com no; "GAYOSSO" en "GRUPO GAYOSSO" + gayosso.com sí), el
-- buscador muestra esa palabra. Solo para las empresas cuyo nombre comercial del DENUE es la misma razón social, y
-- después del nombre de LinkedIn. Correr una vez en Supabase (monthly-Base) → SQL editor, después de 0007.
-- Al final muestra cuántas cambiaron y 30 ejemplos.

alter table public.directorio_marcas add column if not exists nombre_sitio text;

-- Palabras comunes que no cuentan como marca aunque sean el dominio
create or replace function public.dir_palabra_comun(w text) returns boolean language sql immutable as $$
  select lower(w) = any (array[
    'grupo','group','mexico','mexicana','mexicano','servicios','servicio','industrial','industrias','industria','comercial',
    'comercializadora','distribuidora','distribuidor','constructora','construcciones','transportes','transporte','logistica',
    'logistics','consultores','consultoria','asesores','asesoria','soluciones','sistemas','seguridad','mundo','global',
    'international','internacional','corp','corporativo','america','americas','american','norte','noreste','noroeste','sur',
    'sureste','centro','plasticos','aceros','acero','metal','metals','metales','muebles','pan','pasteles','autobuses',
    'turismo','travel','hotel','hoteles','colegio','instituto','escuela','universidad','laboratorios','laboratorio',
    'farmacia','farmacias','clinica','hospital','taller','talleres','refacciones','motors','auto','autos','gasolinera',
    'estacion','agua','ingles','design','express','editores','foods','food','alimentos','agricola','fruit','frutas',
    'cosmetic','cosmetics','tecnologia','technology','tech','energy','energia','solar','capital','financiera',
    'inmobiliaria','desarrolladora','arquitectura','proyectos','ingenieria','quimica','quimicos','textiles','pieles','papel',
    'empaques','packaging','maquinaria','equipos','herramientas','electrica','electricos','materiales','cables','triplay',
    'esperanza','country','ball','club','casa','tienda','tiendas','super','mercado','ventas','import','export','trading',
    'productos','manufacturas','fabrica','planta','obras','agencia','consultants','solutions','systems','services','supply',
    'supplies','partners','holding','capacitacion','desarrollo','inversiones','promotora','operadora','administradora',
    'medica','medical','dental','salud','vida','sol','luna','mar','oro','plata','real','royal','premier','prime','smart'])
$$;

-- Etiqueta del dominio sin el sufijo: gayosso.com → gayosso; country.atlas.com.mx → atlas
create or replace function public.dir_etiqueta(dominio text) returns text language sql immutable as $$
  select lower(split_part(reverse(split_part(reverse(
           regexp_replace(lower(coalesce(dominio, '')), '\.((com|net|org|edu|gob)\.)?(mx|com|net|org|us|es|co|io|biz|info|app|site|online|store|lat|tv)$', '')
         ), '.', 1)), '.', 1))
$$;

update public.directorio_marcas m
   set nombre_sitio = w.palabra
  from (
    select e.id, (select p from regexp_split_to_table(e.razon_social, '[\s\-/,]+') p
                  where lower(translate(p, 'ÁÉÍÓÚÑáéíóúñ', 'AEIOUNaeioun')) = public.dir_etiqueta(dm.dominio)
                  limit 1) palabra
    from public.empresas e join public.directorio_marcas dm on dm.empresa_id = e.id
    where dm.dominio is not null
      and upper(e.nombre_comercial) = upper(e.razon_social)
      and length(public.dir_etiqueta(dm.dominio)) >= 4
      and public.dir_etiqueta(dm.dominio) !~ '^[0-9]+$'
      and not public.dir_palabra_comun(public.dir_etiqueta(dm.dominio))
      and position(' ' in trim(e.razon_social)) > 0
  ) w
 where m.empresa_id = w.id and w.palabra is not null;

create or replace function public.dir_nombre(comercial text, razon text, respaldo text, li_nombre text, li_estado text, sitio text)
returns text language sql immutable as $$
  select coalesce(
    case when nullif(trim(comercial), '') is not null
              and upper(public.dir_sin_sociedad(comercial)) <> upper(coalesce(public.dir_sin_sociedad(razon), ''))
         then trim(comercial) end,
    case when li_estado = 'ok' then nullif(trim(li_nombre), '') end,
    nullif(trim(sitio), ''),
    nullif(trim(respaldo), ''),
    public.dir_sin_sociedad(razon),
    nullif(trim(comercial), ''),
    razon)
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
           public.dir_nombre(e.nombre_comercial, e.razon_social, e.nombre_empresa_fallback, m.linkedin_nombre, m.linkedin_estado, m.nombre_sitio),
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
         public.dir_nombre(e.nombre_comercial, e.razon_social, e.nombre_empresa_fallback, m.linkedin_nombre, m.linkedin_estado, m.nombre_sitio),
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

select count(*) as empresas_con_nombre_del_sitio from public.directorio_marcas where nombre_sitio is not null;
select e.razon_social, m.dominio, m.nombre_sitio as ahora
from public.directorio_marcas m join public.empresas e on e.id = m.empresa_id
where m.nombre_sitio is not null order by random() limit 30;

-- Cruza la Base de empresas de Monthly con lo que ya tiene el directorio. Correr en Supabase → SQL editor DESPUÉS de
-- scripts/agregar_base_monthly.py. Se puede correr las veces que sea: solo llena lo que encuentra.
--   1. Por razón social contra la tabla del DENUE (la que tiene id y razon_social): denue_id y en_directorio = 'denue'.
--   2. Por dominio contra directorio_marcas y empresas_linkedin.
-- Al final muestra cuántas cruzaron de cada forma.

update public.empresas_monthly set nombre_norm = public.norm_razon(nombre) where nombre_norm is null;

do $$
declare
  tabla text;
begin
  select c.table_name into tabla
  from information_schema.columns c
  where c.table_schema = 'public' and c.column_name = 'razon_social'
    and c.table_name not in ('empresas_monthly')
    and exists (select 1 from information_schema.columns k
                where k.table_schema = 'public' and k.table_name = c.table_name and k.column_name = 'id')
  order by c.table_name
  limit 1;
  if tabla is null then
    raise notice 'No encontré la tabla del DENUE (una con id y razon_social): no se cruzó por razón social.';
    return;
  end if;
  raise notice 'Cruzando por razón social contra public.%', tabla;
  execute format($f$
    update public.empresas_monthly m
       set denue_id = d.id, en_directorio = 'denue'
      from (select distinct on (public.norm_razon(razon_social)) id, public.norm_razon(razon_social) as n
              from public.%I
             where razon_social is not null
             order by public.norm_razon(razon_social), id) d
     where m.denue_id is null and m.nombre_norm <> '' and d.n = m.nombre_norm
  $f$, tabla);
end $$;

update public.empresas_monthly m set en_directorio = 'denue'
  from public.directorio_marcas d
 where m.en_directorio is null and m.dominio is not null and d.dominio = m.dominio;

update public.empresas_monthly m set en_directorio = 'linkedin'
  from public.empresas_linkedin l
 where m.en_directorio is null and m.dominio is not null and l.dominio = m.dominio;

select coalesce(en_directorio, 'nueva') as donde, count(*) as empresas,
       count(*) filter (where ventas_mxn_m is not null) as con_ventas
  from public.empresas_monthly group by 1 order by 2 desc;

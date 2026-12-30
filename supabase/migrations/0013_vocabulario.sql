-- Rehace el vocabulario de errores de dedo sobre el directorio unificado.
-- (0012 partía las palabras solo con minúsculas y norm_texto las deja en mayúsculas: quedaban 176 palabras.)
set statement_timeout = '600s';
truncate public.dir_empresa_palabras, public.dir_palabras;
insert into public.dir_empresa_palabras (palabra, empresa_id)
  select distinct p, id from (select id, regexp_split_to_table(busqueda, '[^[:alnum:]]+') p from public.directorio) x
  where length(p) >= 4;
insert into public.dir_palabras (palabra) select distinct palabra from public.dir_empresa_palabras;
analyze public.dir_palabras; analyze public.dir_empresa_palabras;
select (select count(*) from public.dir_palabras) as palabras,
       (select string_agg(nombre, ' | ') from public.directorio_buscar('cemx', 8)) as prueba_cemx;

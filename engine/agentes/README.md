# Agentes de Monthly dentro del motor

Copia de los módulos de `agente_monthly` que usa el motor:

- **Lector de formatos** (`formatos.py`, `balanza.py` y los lectores de cada formato): reconoce el formato del
  archivo que sube el cliente y lo convierte en la balanza de cada mes. Sin IA.
- **Alta de cliente** (`categorizar.py`, `estados.py`, `proponer.py`): la IA propone las categorías de la empresa
  y a cuál va cada cuenta, siguiendo los precedentes de los analistas (`ejemplos/`). El código valida la respuesta.

El motor los usa a través de `app/lector.py` y `app/alta.py`. Cuando se corrija un lector en `agente_monthly`,
copiar aquí el mismo archivo (son idénticos; no editar solo esta copia).

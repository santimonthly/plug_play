> **Nota (plug_play 8):** los agentes ya corren dentro del motor (`engine/agentes/`, `app/lector.py`, `app/alta.py`), así que este contrato por HTTP ya no se usa en el flujo principal. Se deja por si el alta se separa como servicio.

# Contrato entre el motor y los agentes de Monthly

El motor resuelve solo la mayoría del mapeo (memoria de modelos anteriores + reglas del
código agrupador SAT). Lo que queda con confianza < 0.80 se puede mandar a los agentes.

Se activa con la variable `MONTHLY_AGENT_URL` (p. ej. el servicio en Cloud Run).
Si no está configurada o el agente falla, el motor sigue con sus reglas y esas cuentas
van a la cola de confirmación del cliente. **El MVP nunca se cae por el agente.**

## Request

`POST {MONTHLY_AGENT_URL}/map-accounts`

```json
{
  "accounts": [
    {"code": "602.84.05", "name": "Fill rate facturado por clientes", "kind": "resultados",
     "total": -8172.0, "category": "Otros gastos", "confidence": 0.75}
  ],
  "categories": ["Activo Fijo", "Bancos", "...", "Ventas, marketing y logística"]
}
```

- `kind`: `activo | pasivo | capital | resultados | orden` (por el primer dígito del código).
- `total`: suma de movimientos del periodo, deudor positivo.
- `category` / `confidence`: lo que propone el motor.

## Response

```json
{
  "suggestions": [
    {"code": "602.84.05", "category": "Ventas, marketing y logística",
     "concept": "Punto de venta, promotoría y degustaciones",
     "confidence": 0.86, "reason": "cargo comercial facturado por cadena"}
  ]
}
```

- `category` debe ser exactamente una de `categories`.
- El motor solo acepta la sugerencia si `confidence` es mayor que la suya.
- Si `confidence` < 0.80 la cuenta sigue en revisión (igual que el agente de etiquetado:
  ante varios candidatos, que decida una persona).

## Lo que el agente NO hace

Sumar, armar la balanza, validar cuadres ni calcular el modelo. Eso es código
determinista en `engine/app/` y está verificado contra el Excel.

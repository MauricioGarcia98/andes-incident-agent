# Contrato de datos — fuente AndesRetail (API y PostgreSQL)

> Adaptado de la extensión "Fuentes reales" (Fase 16 original). La diferencia: acá se indica, regla por regla, **qué se verifica en código** (`notebooks/15_reconciliacion.py`) y qué queda solo escrito. Todo es **ficticio y sintético**.

## Alcance
- Entidades: `orders`, `customers`, `order_items`.
- Dueño de la fuente: equipo de Ventas (ficticio).
- Consumidor: plataforma de datos AndesRetail.
- Esta versión (v2) solo trae `orders` de forma incremental. `customers` con historial (SCD2) llega en la v3.

## Esquema esperado (`orders`)

Los tipos de la columna "En el JSON" son los que Spark infiere al leer el archivo crudo del lote. Contra eso compara `verificar_contrato()`.

| Campo | Tipo en la base | En el JSON | Obligatorio | Regla | ¿Se verifica en código? |
|---|---|---|---|---|---|
| `order_id` | text | string | sí | Clave primaria, única | Tipo y presencia: **sí**. Unicidad: la garantiza el `MERGE` (dedup) |
| `customer_id` | text | string | sí | Debe existir en `customers` | Tipo: **sí**. Integridad referencial: no (v3) |
| `store_id` | text | string | sí | Formato `S##` | Tipo: **sí**. Formato: no |
| `order_ts` | timestamptz | string ISO 8601 | sí | No futura | Tipo: **sí**. "No futura": no |
| `status` | text | string | sí | `created`, `paid`, `shipped`, `delivered`, `cancelled` | **Sí** (tipo y valores) |
| `amount` | numeric(12,2) | double (o bigint si no hay decimales) | sí | `>= 0` | Tipo: **sí**. `>= 0`: no |
| `is_deleted` | boolean | boolean | sí | Borrado lógico | **Sí** |
| `updated_at` | timestamptz | string ISO 8601 | sí | Cambia en TODA modificación | Tipo: **sí**. Que cambie siempre: lo detecta la reconciliación (diferencia negativa) |
| *(cualquier otro campo)* | — | — | — | No esperado | **Sí**: `contrato_campos_extra` en FAIL |

Cada regla deja una fila en `ops_dq_results` (`check_name` empieza con `contrato_`), así el agente la ve con `get_dq_results`. Si una regla falla, `ciclo_incremental(..., controles=[verificar_contrato])` **no carga nada en Bronze ni en Silver y no mueve el watermark**.

## Garantías que pedimos a la fuente
1. `updated_at` se actualiza en cada cambio (sin esto, la ingesta incremental pierde datos).
2. Las bajas son lógicas (`is_deleted = true`), nunca `DELETE` físico.
3. Los cambios de esquema se avisan con 5 días hábiles de anticipación.
4. La API respeta la paginación documentada e informa `total` y `has_more`.
5. La API ofrece `/counts` (totales y borrados lógicos) para reconciliar.
6. Disponibilidad objetivo: 99 % mensual; límite de 60 peticiones por minuto.

## Garantías que damos nosotros
1. Respetamos `Retry-After` y reintentamos con espera creciente (máx. 5 intentos).
2. No cargamos lotes incompletos ni lotes que no cumplen el contrato: ante la duda, no publicamos.
3. Reconciliamos los pedidos vigentes después de cada carga y dejamos el resultado en `ops_reconciliation`.
4. Nunca borramos filas del lago: las marcamos (`is_deleted = true`), y solo con aprobación humana.

## Qué pasa si se incumple

| Incumplimiento | Detección | Nuestra reacción |
|---|---|---|
| Borrado físico | `reconciliar()` → `EXTRA_EN_LAGO` (diferencia positiva). **Probado** (Fase 15) | Propuesta `RECONCILE_DELETES` con aprobación humana → `marcar_borrados_en_lago()` |
| Cambio de tipo sin aviso | `verificar_contrato()` en FAIL → `BLOCKED_BY_CONTROL`. **Probado** (Fase 15) | Pausar la carga, escalar a la fuente; al corregirse, la corrida siguiente trae lo pendiente |
| Campo nuevo sin aviso | `contrato_campos_extra` en FAIL → `BLOCKED_BY_CONTROL`. **Probado** (Fase 15, `15c`) | Igual que el anterior |
| Altas con `updated_at` viejo (anterior al watermark) | `reconciliar()` → `FALTAN_EN_LAGO`. **Probado** (Fase 15, `15c`) | Carga completa de respaldo y aviso a la fuente |
| Límite de peticiones excedido | HTTP 429 en `ops_ingestion_runs.codigos_http`. **Probado** (Fase 13) | El recolector espera lo que dice `Retry-After` |

# Reporte de pruebas

Cada fase: qué se probó, resultado, evidencia (salida real recortada), tiempo, consumo y estado.
Las corridas se hacen con `tools/run_notebook.py` (job serverless) salvo que se indique otra cosa.

## Fase A — Acceso y humo — PROBADO

- 7 llamadas del SDK (usuario, catálogos, esquemas, endpoints, workspace, jobs, warehouses, experimentos): todas OK con un token `all-apis`.
- Notebook mínimo `00_humo` en serverless: `TERMINATED/SUCCESS`, 33 s, creó la tabla Delta `workspace.andes_incident_test._humo` con 1 fila.
- Consumo: ~90 tokens.

## Fase 0 — Modelos — PROBADO CON CAMBIOS

**Qué se probó**
1. `00a_modelos` original (solo con los nombres de modelo completados): `FAILED` en 42 s, `ImportError: Open AI is not installed`.
2. Medición de 7 modelos de chat y 3 de embeddings (`tools/medir_modelos.py`, desde la sesión, pausa de 4 s entre llamadas). Detalle en `docs/ESTADO.md` y `docs/evidencia/fase0_medicion.json`.
3. Instalación del cliente dentro de un job: 2 cuelgues con `databricks-openai`, 1 falla por falta de `httpx`, 1 éxito con `openai httpx`.
4. `00a_modelos` final: `SUCCESS` en 103 s.

**Evidencia (salida real de `00a_modelos` final, recortada)**

```
--- celda 4
hola
Tokens usados: CompletionUsage(completion_tokens=3, prompt_tokens=44, total_tokens=47, ...)
--- celda 5
[ChatCompletionMessageFunctionToolCall(id='call_...', function=Function(arguments='{}', name='obtener_hora'), type='function')]
--- celda 6
2 vectores de 1024 números cada uno
```

**Consumo:** ~16,8 mil tokens de chat en la medición; ~0,3 mil en `00a`. Un 429 por límite de pedidos por segundo (QPS) al llamar sin pausas.

**Tiempo:** jobs de 42–103 s cada uno (más 2 jobs colgados cancelados a los 10 y 25 min).

## Fase 1 — Configuración y tablas operativas — PROBADO CON CAMBIOS

**Qué se probó:** `01_setup_tables` (con `%run ./00_config`) en job serverless, 3 versiones de `00_config` (ver `docs/ESTADO.md`), y un `%run` doble para confirmar que no se pierde estado.

**Evidencia (salida real, recortada)**

```
--- celda 3 (00_config)
Catálogo: workspace | Esquema: andes_incident_test
Carpeta de archivos: /Volumes/workspace/andes_incident_test/landing
Modelo de chat: databricks-meta-llama-3-3-70b-instruct | Embeddings: databricks-qwen3-embedding-0-6b
```

Verificación por SDK: `['ops_agent_audit', 'ops_dq_results', 'ops_incident_proposals', 'ops_pipeline_runs', 'ops_runbooks'] ['landing']` → OK.
Prueba de `%run` doble: `{"MARCA": "sigo vivo", "funcion": 42, "client": "OpenAI", "SCHEMA": "andes_incident_test"}`.

**Consumo:** 0 tokens LLM. **Tiempo:** jobs de 33–72 s.

## Fase 2 — Generador de datos — PROBADO

**Qué se probó:** `02_generator` tal cual la guía (job serverless), dos veces; verificación con `tools/verificacion/v02_generator.py` (lee la tabla y los 30 CSV del volumen).

**Evidencia (salida real de las celdas 6 y 8)**

```
30 lotes generados
order_id,store_id,order_date,customer_id,amount
,S03,2026-11-13,C02935,55.06
20261113-00001,S03,2026-11-13,C03149,91.38
...
Archivo: /Volumes/workspace/andes_incident_test/landing/B-20261113-nul/orders.csv
```

**Verificación (medida en los CSV)**

| Falla | Lotes | Filas | Medición |
|---|---|---|---|
| sano | 6 | 1000 | sin vacíos, duplicados ni `N/A` |
| `schema_drift` | 4 | 1000 | columnas `...,customer_id,total_amount` |
| `duplicates` | 4 | 1080 | 80 filas repetidas (8 %) |
| `null_keys` | 4 | 1000 | 30 `order_id` vacíos (3 %) |
| `late_data` | 4 | 1000 | todas las fechas 5 días antes del día del lote |
| `volume_drop` | 4 | 40 | — |
| `bad_type` | 4 | 1000 | 100 montos `N/A` (10 %) |

`ops_scenarios`: 30 filas, 30 `batch_id` distintos. Reproducibilidad: la 2ª corrida produjo los mismos md5 en los 30 archivos y la tabla quedó en 30 filas (el `overwrite` funciona). Detalle: `docs/evidencia/fase2_verificacion.json`.

**Consumo:** 0 tokens LLM. **Tiempo:** 41–52 s por corrida.

## Fase 3 — Pipeline — PROBADO

**Qué se probó:** `03b_run_all` (con `%run` de `00_config` y `03_pipeline`) en job serverless sobre los 30 lotes; verificación lote por lote contra la guía; idempotencia re-corriendo 4 lotes.

**Evidencia (salida real de la celda 3)**

```
SUCCESS: 6  |  FAILED: 24
```

Ejemplo de error registrado para `schema_drift`:

```
SchemaError: Columnas faltantes: ['amount']. Columnas recibidas: ['order_id', 'store_id', 'order_date', 'customer_id', 'total_amount']
```

| Tipo de lote | ingest_bronze | build_silver | build_gold | Control en FAIL | bronze / silver / cuarentena / gold |
|---|---|---|---|---|---|
| sano (6) | SUCCESS | SUCCESS | SUCCESS | — | 1000 / 1000 / 0 / 8 |
| `schema_drift` (4) | FAILED (`SchemaError`) | SKIPPED | SKIPPED | — | 0 / 0 / 0 / 0 |
| `duplicates` (4) | SUCCESS | DQ_FAILED | SKIPPED | `dup_rate` | 1080 / 0 / 0 / 0 |
| `null_keys` (4) | SUCCESS | DQ_FAILED | SKIPPED | `null_key_rate` | 1000 / 0 / 30 / 0 |
| `late_data` (4) | SUCCESS | DQ_FAILED | SKIPPED | `max_lag_days` | 1000 / 0 / 0 / 0 |
| `volume_drop` (4) | SUCCESS | DQ_FAILED | SKIPPED | `min_rows` | 40 / 0 / 0 / 0 |
| `bad_type` (4) | SUCCESS | DQ_FAILED | SKIPPED | `bad_type_rate` | 1000 / 0 / 100 / 0 |

Idempotencia: `{"antes": {"bronze_orders": 3080, "silver_orders": 1000, "silver_quarantine": 30, "gold_daily_sales": 8, "ops_pipeline_runs": 12, "ops_dq_results": 15}, "despues": {...idéntico...}, "iguales": true}`.

**Consumo:** 0 tokens LLM. **Tiempo:** 598 s la corrida completa; 114 s la prueba de idempotencia.

## Extra — Conjunto de robustez (`03c_robustez`) — PROBADO, 1 bug hallado

21 lotes `R-` con ids neutros, intensidades distintas a la guía y casos en el borde. **20/21** como se esperaba. El caso con una columna extra falla con `DELTA_METADATA_MISMATCH` en vez de un `SchemaError` legible. Ver tabla en `docs/ESTADO.md` y `docs/evidencia/fase3c_robustez.json`. Tiempo: 506 s. Consumo: 0 tokens LLM.

**Después del arreglo (opción A):** 21/21; `columna_extra` → `SUCCESS` con aviso `Columnas extra ignoradas: ['channel']`. Re-proceso de 4 lotes `B-`: conteos idénticos.

## Fase 4 — Runbooks — PROBADO

`04_runbooks` sin cambios: `SUCCESS` en 42 s. Verificación: `{"filas": 9, "ids": ["RB-01", ..., "RB-09"], "acciones_fuera_de_lista": [], "vacios": []}`. Consumo: 0 tokens LLM.

## Fase 5 — Herramientas del agente — PROBADO CON CAMBIOS

**Evidencia (salida real de `05b_test_tools`, celdas 15–17, recortada)**

```
DELETE FROM bronze_orders
  -> {'error': 'Solo se permiten consultas SELECT.'}
SELECT * FROM bronze_orders; DROP TABLE bronze_orders
  -> {'error': 'Solo se permite una sentencia.'}
SELECT * FROM ops_incident_proposals
  -> {'error': "Tablas no permitidas: ['ops_incident_proposals']. ..."}
search_runbooks("hay order_id repetidos")            -> RB-02 (0.679), RB-03 (0.606)
search_runbooks("no se encontró el archivo del lote") -> RB-09 (0.805), RB-04 (0.693)
propose_fix(..., "inventada", ...) -> root_cause inválida
propose_fix(..., "corto", ...)     -> evidence es obligatoria (mínimo 20 caracteres)
propose_fix("B-NO-EXISTE", ...)    -> El lote B-NO-EXISTE no existe en ops_pipeline_runs.
```

**Seguridad (prueba extra):** con el código de la guía, 4 consultas leían `ops_scenarios` (coma, alias, comillas invertidas, comentario). Con el control por `EXPLAIN`: 14/14 bloqueadas, 3/3 legítimas OK.

**Consumo:** ~10 llamadas de embeddings (9 runbooks en un solo pedido + consultas). **Tiempo:** 33–42 s por job.

## Fase 6 — Agente — PROBADO CON CAMBIOS

**Evidencia (salida real de `06b_test_agent`, recortada)**

```
late_data | ESCALATE_TO_HUMAN |
Evidencia: DQ_FAILED en build_silver debido a max_lag_days con metric=5.0 y threshold=2.0

databricks-gpt-oss-20b                 duplicates   -> duplicates     DEDUPLICATE_BATCH      pasos=3 tokens=3410 seg=3.7
databricks-gpt-oss-20b                 bad_type     -> bad_type       QUARANTINE_BAD_ROWS    pasos=3 tokens=3459 seg=64.02
databricks-gpt-oss-20b                 volume_drop  -> volume_drop    REQUEST_SOURCE_RESEND  pasos=5 tokens=6710 seg=64.87
databricks-qwen3-next-80b-a3b-instruct duplicates   -> unknown        ESCALATE_TO_HUMAN      pasos=4 tokens=9634 seg=5.51
databricks-qwen3-next-80b-a3b-instruct bad_type     -> unknown        ESCALATE_TO_HUMAN      pasos=4 tokens=9361 seg=65.49
databricks-qwen3-next-80b-a3b-instruct volume_drop  -> unknown        ESCALATE_TO_HUMAN      pasos=4 tokens=9276 seg=65.16
databricks-meta-llama-3-3-70b-instruct duplicates   -> duplicates     DEDUPLICATE_BATCH      pasos=4 tokens=8745 seg=10.5
databricks-meta-llama-3-3-70b-instruct bad_type     -> bad_type       QUARANTINE_BAD_ROWS    pasos=4 tokens=8738 seg=64.66
databricks-meta-llama-3-3-70b-instruct volume_drop  -> volume_drop    REQUEST_SOURCE_RESEND  pasos=4 tokens=8729 seg=74.12
```

Medido con 1 corrida por lote (no determinista; 3 lotes por modelo es una muestra chica). Los "seg≈64" incluyen ~60 s de espera de una sola llamada (ver ESTADO). Ojo: estos lotes se llaman `B-...-dup/bad/vol`, un nombre que delata la falla; la evaluación sin esa pista queda para la Fase 8 con los lotes `R-`.

**Consumo:** ~80 mil tokens de chat. **Tiempo:** 506 s el notebook completo.

## Fase 7 — Aprobación humana — PROBADO CON CAMBIOS

**Evidencia (`07a`, salida real)**

```
18 lotes fallados sin propuesta
B-20261117-sch -> schema_drift | REQUEST_SOURCE_RESEND | PROPOSED
B-20261118-dup -> duplicates | DEDUPLICATE_BATCH | PROPOSED
B-20261119-nul -> null_keys | QUARANTINE_BAD_ROWS | PROPOSED
B-20261120-lat -> late_data | REQUEST_SOURCE_RESEND | PROPOSED
B-20261121-vol -> volume_drop | REQUEST_SOURCE_RESEND | PROPOSED
B-20261122-bad -> bad_type | QUARANTINE_BAD_ROWS | PROPOSED
```

(18 y no 24 porque hubo una corrida previa no intencional que ya había investigado 6; ver ESTADO.)

**Aprobaciones** (valores de referencia de la guía reproducidos): duplicados → 1000 en silver; nulos → 970 + 30 en cuarentena; tipos → 900 + 100; reenvío → `ACKNOWLEDGED`; rechazo → no se ejecuta nada; re-aprobar → sin cambios.

**Consumo:** ~44 mil tokens (12 investigaciones). **Tiempo:** `07a` 103 s; verificación de aprobaciones 156 s.

## Fase 8 — Evaluación — PROBADO CON CAMBIOS

**Salida real (`08_eval`, 1.386 s):**

```
B-20261201-mis FAILED   (x4: los 4 lotes missing_file nuevos)
28 casos de evaluación
baseline: {'root_cause_correct': 0.857, 'action_correct': 0.857, 'used_evidence_tools': 1.0, 'proposed': 1.0, 'evidence_cites_signal': 0.714}
agente:   {'root_cause_correct': 1.0,   'action_correct': 0.893, 'used_evidence_tools': 1.0, 'proposed': 1.0, 'evidence_cites_signal': 0.964}
          {'avg_tokens': 3474, 'avg_seconds': 35.2, 'avg_tool_calls': 3.0}
Causa correcta: 1.0 | Acción correcta: 0.8928571428571429 | Umbral: 0.8
GATE OK
juez Guidelines: {}   <- falla silenciosa (ver abajo)
```

**Fallos del agente (leídos de las trazas):** los 3 son `late_data` con acción distinta de `ESCALATE_TO_HUMAN` (RESEND, QUARANTINE, RESEND).

**Candidatos (10 casos):** gpt-oss-20b causa 1,0 / acción 0,7 (~3,2 mil tokens); Llama 3.3 70B causa 1,0 / acción 1,0 (~8,8 mil tokens; consultó runbooks en 10/10).

**Juez:** `SCORER_ERROR: No module named 'databricks.agents'` en las 7 trazas. Con `model="databricks:/databricks-gpt-oss-20b"`: `{'evidence_quality/mean': 1.0}` en 3 casos (prueba aparte).

**Consumo:** ~250 mil tokens de chat en total. Sin 429 de cuota diaria.

## Fase 8b — Ids neutros y refuerzo — PROBADO

**Salida real (`08b_eval_neutral`, 1.125 s):**

```
SIN refuerzo: {'root_cause_correct': 1.0, 'action_correct': 0.917, 'used_runbooks': 0.083, 'avg_tokens': 3498}
CON refuerzo: {'root_cause_correct': 1.0, 'action_correct': 1.0,   'used_runbooks': 1.0,   'avg_tokens': 7836}
FALLA sin atraso_3d late_data/ESCALATE_TO_HUMAN -> late_data/REQUEST_SOURCE_RESEND | get_run_history,get_dq_results,propose_fix
OK    con atraso_3d late_data/ESCALATE_TO_HUMAN -> late_data/ESCALATE_TO_HUMAN | get_run_history,get_dq_results,propose_fix,search_runbooks,propose_fix
R-20261230-20 exigir_runbook = False -> duplicates QUARANTINE_BAD_ROWS
R-20261230-20 exigir_runbook = True  -> null_keys QUARANTINE_BAD_ROWS
```

**Consumo:** ~170 mil tokens. Sin 429 de cuota diaria.

## Fase 8c — Agente reforzado, 28 casos — PROBADO

```
agente: {'root_cause_correct': 1.0, 'action_correct': 0.929, 'used_evidence_tools': 1.0, 'proposed': 1.0, 'evidence_cites_signal': 1.0}
        {'avg_tokens': 7367, 'avg_seconds': 52.4, 'avg_tool_calls': 4.9}
GATE OK
```

## Fase 9 — Costo, latencia y dashboard — PROBADO CON CAMBIOS (dashboard REQUIERE UI)

**Salida real (celda 6):**

```
Investigaciones registradas: 12
Promedio de tokens de entrada: 3030
Promedio de tokens de salida : 475
Costo promedio por incidente (USD): 0.00035
```

Consultas del dashboard: las 4 devuelven datos (ver `docs/evidencia/fase9_metricas.json`). El dashboard no se armó (REQUIERE UI).

## Fase 10 — Job y compuerta — PROBADO CON CAMBIOS (10.3 REQUIERE UI, 10.4 NO PROBADO)

**Corrida normal:**
```
JOB: TERMINATED/SUCCESS  1191s
  run_pipeline_batches   SUCCESS       684s
  investigate_failures   SUCCESS       177s
  eval_gate              SUCCESS       321s
     salida: GATE OK (causa 1.000, acción 1.000); comparación de modelos omitida
```

**Con `GATE=1.01` (antes del arreglo de reintentos):**
```
JOB: INTERNAL_ERROR/FAILED  1548s
  run_pipeline_batches   SUCCESS       631s
  investigate_failures   SUCCESS       390s
  eval_gate              FAILED        279s   error: AssertionError: GATE FALLÓ: causa correcta = 1.0
  eval_gate              FAILED        232s   error: AssertionError: GATE FALLÓ: causa correcta = 1.0   <- reintento automático
```

**Con `disable_auto_optimization` (solo `eval_gate`):**
```
JOB: INTERNAL_ERROR/FAILED  180s
  eval_gate              FAILED        177s   error: AssertionError: GATE FALLÓ: causa correcta = 1.0
```

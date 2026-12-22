# Estado del proyecto

## Objetivo real (no perderlo de vista)

El entregable es **una sola guía, `PASO_A_PASO_v1.md`**, que Nahuel va a seguir paso a paso para construir el proyecto él mismo. Probar, medir y arreglar es el **medio**; la guía es el **fin**. La guía tiene que:
1. Ser **verdadera**: todo "resultado esperado" sale de una corrida real (si no, `NO PROBADO` con el motivo).
2. Enseñar el **por qué** de cada paso y de cada decisión (alternativas, por qué se eligió una), para aprender de verdad y poder defenderlo en entrevistas y en LinkedIn.
3. Incluir los **errores reales**, cómo se investigaron paso a paso y cómo se resolvieron, en el lugar de la guía donde aparecen.
4. Ser un **único archivo** autosuficiente: el material de `docs/DIARIO_DE_DECISIONES.md`, `CAMBIOS_RESPECTO_A_V2.md` y `REPORTE_DE_PRUEBAS.md` se integra dentro de cada fase.

Rama actual: `claude/laughing-bell-gq5yzq` (cierre del 22/12; contiene todo lo anterior). Rama previa: `claude/clever-wozniak-rmfcaq` (asignada por la sesión web; equivale a `guia-probada`). La sesión anterior trabajó en `claude/cool-ptolemy-34du2e`; de ahí se trajeron `docs/` y `CLAUDE.md`.
Catálogo/esquema de prueba: `workspace.andes_incident_test` (**creado** 2026-12-17; la tabla de humo `_humo` se borró en la Fase E).
Carpeta del workspace: `/Workspace/Users/<TU_CORREO>/andes-incident-agent-test/` (**creada**; tras la Fase E quedan solo los 17 notebooks principales de `notebooks/`; los de diagnóstico y verificación se borraron).
Método de ejecución de notebooks (**fijado**, probado OK): SDK de Python, `workspace.import_` (formato `SOURCE`, lenguaje `PYTHON`, `overwrite=True`) + `jobs.submit` con una `SubmitTask` con `notebook_task` y **sin cluster** (eso lo manda a serverless). Resultado con `jobs.get_run_output(run.tasks[0].run_id).notebook_output.result` (lo que el notebook devuelve con `dbutils.notebook.exit(...)`).

```python
import base64, datetime
from databricks.sdk import WorkspaceClient
from databricks.sdk.service import jobs, workspace as ws
w = WorkspaceClient()   # lee DATABRICKS_HOST y DATABRICKS_TOKEN
path = f"/Users/{w.current_user.me().user_name}/andes-incident-agent-test/00_humo"
w.workspace.import_(path=path, format=ws.ImportFormat.SOURCE, language=ws.Language.PYTHON,
                    content=base64.b64encode(open("notebooks/00_humo.py","rb").read()).decode(), overwrite=True)
run = w.jobs.submit(run_name="andes-humo",
    tasks=[jobs.SubmitTask(task_key="humo", notebook_task=jobs.NotebookTask(notebook_path=path))]
).result(timeout=datetime.timedelta(minutes=15))
print(run.state.result_state, w.jobs.get_run_output(run.tasks[0].run_id).notebook_output.result)
```

| Fase | Estado | Fecha | Consumo | Notas |
|---|---|---|---|---|
| A (acceso y humo) | PROBADO | 2026-12-17 | ~90 tokens LLM; 1 job serverless de 33 s | Token nuevo con `all-apis`: las 7 llamadas de humo OK. Esquema y carpeta creados. Notebook de humo en serverless: `SUCCESS`. Llama 3.3 70B responde; Llama 3.1 8B sigue deprecado. |
| B (preparar material) | PROBADO | 2026-12-17 | — | `tools/extraer_notebooks.py` sacó del Anexo E **15 notebooks, 82 celdas** (coincide con la guía) a `notebooks/`. Ejecutor reutilizable: `tools/run_notebook.py <nb.py> [deps.py ...]`. |
| 0 | PROBADO CON CAMBIOS | 2026-12-17 | ~16,8 mil tokens de chat (medición) + ~0,3 mil (00a); 7 jobs serverless | `00a_modelos` final: `SUCCESS` en 103 s. Cambios: celdas `%pip install -q openai httpx` + `restartPython()`; `MODEL=databricks-meta-llama-3-3-70b-instruct` (provisorio hasta la Fase 6); `EMB_MODEL=databricks-qwen3-embedding-0-6b` (medido). Cliente: `get_open_ai_client()`. |
| 1 | PROBADO CON CAMBIOS | 2026-12-17 | 0 tokens LLM; 4 jobs serverless (33–72 s) | `01_setup_tables` `SUCCESS` (42 s), idempotente. 5 tablas `ops_*` + volumen `landing` verificados por SDK. `00_config`: esquema `andes_incident_test`, modelos de la Fase 0 e instalación **condicional** de `openai`+`httpx` con reinicio (ver detalle). |
| 2 | PROBADO | 2026-12-17 | 0 tokens LLM; 2 corridas de 41–52 s + 2 verificaciones de 26 s | Sin cambios al notebook. 30 lotes (6 sanos + 4 por cada una de las 6 fallas), `ops_scenarios` con 30 filas. Fallas medidas = catálogo de la guía. Reproducible: 2ª corrida → mismos md5 en los 30 CSV y la tabla sigue en 30 filas. |
| 3 | PROBADO | 2026-12-17 | 0 tokens LLM; `03b_run_all` 598 s (~20 s por lote) + verificaciones | Sin cambios a `03_pipeline`/`03b_run_all`. `SUCCESS: 6 \| FAILED: 24`; los 30 lotes coinciden 1 a 1 con lo que promete la guía (estado por tarea y control en FAIL). Idempotencia verificada re-corriendo 4 lotes: conteos idénticos. |
| 3c (robustez, extra) | PROBADO CON CAMBIOS | 2026-12-17 | 0 tokens LLM; ~500 s | 21 lotes `R-` con ids neutros. 1ª corrida 20/21 (bug de columna extra). Arreglado `ingest_bronze` (opción A de Nahuel: tolerar y avisar) → **21/21**. Sin regresión en lotes `B-`. |
| 4 | PROBADO | 2026-12-17 | 0 tokens LLM; 42 s | Sin cambios. `ops_runbooks` = 9 filas, sin campos vacíos, todas las `safe_action` en la lista cerrada de 4. |
| 5 | PROBADO CON CAMBIOS | 2026-12-17 | ~10 llamadas de embeddings; jobs de 33–42 s | `05b_test_tools` reproduce todos los valores de referencia. **Agujero de seguridad** en `run_readonly_sql`: 4 formas de leer `ops_scenarios` (las respuestas). Arreglado con un control por plan de Spark (`EXPLAIN`). 14/14 intentos bloqueados; consultas legítimas OK. |
| 6 | PROBADO CON CAMBIOS | 2026-12-17 | ~80 mil tokens de chat (11 investigaciones + 1 de medición); `06b` 506 s | Agente funciona con modelo real. Comparación (3 lotes c/u): `gpt-oss-20b` 3/3 (3,4–6,7 mil tokens), `llama-3-3-70b` 3/3 (~8,7 mil), `qwen3-next-80b` 0/3 (escribe `propose_fix` como texto). ~60 s extra en 6/11 investigaciones, probable espera por 429. Cambios: MLflow 3 en `00_config`, `CANDIDATOS` completados. Elección de `MODEL`: pendiente de Nahuel. |
| 7 | PROBADO CON CAMBIOS | 2026-12-17 | ~44 mil tokens (12 investigaciones con gpt-oss-20b) | `MODEL = databricks-gpt-oss-20b` (decisión de Nahuel). `07a`: 12 propuestas reales; causa 12/12, acción 10/12 (falla `late_data`). Aprobaciones reproducen la guía: 1000 / 970+30 / 900+100; reenvío → ACKNOWLEDGED; rechazo → nada ejecutado; idempotente. `review()` ahora avisa si no cambió nada. |
| 8 | PROBADO CON CAMBIOS | 2026-12-17 | ~250 mil tokens de chat (28 + 10 + 10 + 7 investigaciones, + prueba del juez); `08_eval` 1.386 s (23 min) | **Diseño original, sin reforzar.** Baseline sin IA: causa 0,857 / acción 0,857 (falla los 4 `missing_file`). Agente gpt-oss-20b (28): causa **1,00** / acción **0,893** → **GATE OK**. Los 3 errores son `late_data` (acción). Candidatos (10): gpt-oss 1,00/0,70; Llama 3.3 1,00/**1,00** (usó `search_runbooks` 10/10; gpt-oss 1/28). Juez `Guidelines` falló en silencio (`databricks.agents` no instalado) → arreglado con `model="databricks:/databricks-gpt-oss-20b"`, probado en 3 casos. |
| 8b (ids neutros + refuerzo, extra) | PROBADO | 2026-12-17 | ~170 mil tokens (26 investigaciones evaluadas + 4 del caso combinado); 1.125 s | 12 lotes `R-` con ids neutros. **Sin refuerzo**: causa 1,00 / acción 0,917 / usó runbooks 0,083 (~3,5 mil tokens). **Con refuerzo** (`propose_fix` se rechaza si no se consultó `search_runbooks`): causa 1,00 / acción **1,00** / runbooks **1,00** (~7,8 mil tokens, ×2,2). El sufijo del id no inflaba la nota. |
| 8c (agente reforzado, 28 casos) | PROBADO | 2026-12-17 | ~215 mil tokens (29 investigaciones); 963 s | Mismo código que `08_eval` hasta el GATE (`tools/verificacion/v08_reforzado.py`), con `exigir_runbook=True`. Causa 1,00 / acción **0,929** (antes 0,893) / runbooks 29/29 / GATE OK. 2 errores: `B-20261117-sch` → QUARANTINE (nuevo) y `B-20261202-lat` → QUARANTINE, **aun habiendo leído el runbook**. ~7,4 mil tokens y 52 s por investigación. |
| 9 | PROBADO CON CAMBIOS (dashboard: REQUIERE UI) | 2026-12-17 | 0 tokens LLM; 2 corridas de 72 s | `09_metrics` corre sin errores. Cambio: precios oficiales cargados (gpt-oss-20b: 1,000 / 4,286 DBU por 1M tokens × 0,07 USD/DBU). Costo teórico medido: **0,00035 USD por incidente** (12 investigaciones reales de `07a`, sin refuerzo); con refuerzo ≈ 0,00074 (calculado con los tokens de 8c). Las 4 consultas del dashboard verificadas sin `%sql`. El dashboard y Genie quedan para Nahuel (REQUIERE UI). |
| D (guía única) | HECHO | 2026-12-17 | — | `PASO_A_PASO_v1.md` escrito: la v2 con el código real, resultados reales, "Qué probé y qué no", bloques 🧪 por fase (errores, investigación, opciones, decisión), fases nuevas 3c y 8b, Parte D con respuestas y números reales, Anexo generado desde `notebooks/` (verificado: los 17 notebooks coinciden byte a byte). Integra DIARIO, CAMBIOS y REPORTE. |
| 10 | PROBADO CON CAMBIOS (10.1 y 10.2); 10.3 REQUIERE UI; 10.4 NO PROBADO | 2026-12-17 | ~240 mil tokens (estimado: 12 investigaciones de `07a` + 11 casos evaluados con su repetición de validación, + 1 compuerta repetida); 3 corridas del Job (1.191 s, 1.548 s, 180 s) | Job `andes_incident_agent` creado con el SDK (`tools/crear_job.py`): 3 tareas en cadena, serverless, aviso por correo ante falla. Corrida normal: las 3 en verde, GATE OK. Con `GATE=1.01`: `eval_gate` en rojo (`AssertionError: GATE FALLÓ`). **Hallazgo:** serverless **reintenta** la tarea fallida por defecto → la compuerta corrió 2 veces; arreglado con `disable_auto_optimization` (verificado: 1 sola vez). Cambio en `08_eval`: parámetros `GATE`, `PASO`, `COMPARAR_MODELOS`. |
| E (cierre) | HECHO | 2026-12-17 | 0 tokens LLM | Repaso de principiante de `PASO_A_PASO_v1.md` (glosario: se sacaron 2 entradas duplicadas; los totales de celdas de las 15 tablas de estructura coinciden con los notebooks). `README.md` de portfolio con números reales. Limpieza en Databricks: borrados 25 notebooks de diagnóstico/verificación (`00_humo`, `00a_original`, `00b_*`, `d1`–`d8`, `v*`) y la tabla `_humo`. **Se conservan** a propósito: las tablas del esquema, los 17 notebooks principales, el Job `andes_incident_agent` y los experimentos de MLflow, porque Nahuel los necesita para los pasos `REQUIERE UI` (dashboard, Genie, correo de aviso, Job). Escaneo de secretos y de correos: limpio. |
| Comparación con la extensión "Fuentes reales" (Fases 11–16) | HECHO (análisis; la extensión NO se ejecutó) | 2026-12-17 | 0 tokens LLM; 2 tareas serverless de prueba de red (23 s y 13 s), notebooks borrados después | `docs/COMPARACION_EXTENSION_FUENTES_REALES.md`; original guardado en `docs/original/Proyecto_DE3_Fuentes_Reales.md`. **Medido:** desde serverless salen HTTPS (pypi, example.com, GitHub, Neon, Render, httpbin) y TCP al 5432; `requests` 2.31.0 viene instalado; `psycopg` no. Esto contradice la F2 de la extensión. **Bug seguro:** las 2 herramientas nuevas no se agregan a `funcs` en `06_agent`. **Riesgos:** ids `F*` que revelan la respuesta, reglas solo de prompt, `hard_delete` sin evidencia antes de la Fase 16, `source_schema_change` sin control que la detecte, `07a`/Job que no miran `ops_ingestion_runs`. |
| Hoja de ruta v1/v2/v3 | HECHO (plan) | 2026-12-18 | — | Decisiones de Nahuel: v2 = Neon real + API simulada en Databricks; una guía por versión (`PASO_A_PASO.md` renombrada a `PASO_A_PASO_v1.md`); v3 con los 4 pilares (ingeniería, datos empresa, robustez del agente, producto visible). Plan en `docs/ROADMAP_VERSIONES.md`. Próximo: v2 Fase 11 (necesita autorización para crear el proyecto de Neon). |
| v2 · 11 (Postgres en Neon) | PROBADO CON CAMBIOS | 2026-12-18 | 0 tokens LLM; 5 corridas serverless (63 + 63 + 61 + 61 + 63 s) + 11a (17 s); Neon plan gratuito | Proyecto Neon `andes-incident-source` (Postgres 17, aws-us-east-1, base `andes`) creado con el conector. Usuario `andes_ingest` (USAGE+CREATE en `public`). Scope de secretos `andes` (pg_host, pg_db, pg_user, pg_password). Contraseña rotada desde Databricks; la provisoria queda rechazada (auth). `11b`: 300 clientes, 1200 pedidos, 3000 ítems; `poblar` idempotente; `mutar(seed=1)` 40/40 altas, 30 cambios, 5 bajas lógicas → 1240 pedidos. Bug de la extensión confirmado (`count(*)`: 37 de 40 altas tras 3 bajas físicas) y arreglado con `max(id)`. `00_config` ahora instala `psycopg[binary]`. Guía: `PASO_A_PASO_v2.md` (Fase 11). Notebooks de verificación borrados del workspace. |
| v2 · 12 (API simulada) | PROBADO CON CAMBIOS | 2026-12-18 | 0 tokens LLM; 2 corridas de `12b` (71 s y 73 s) | `12_api_simulada`: clase `FuenteAPI` (imita `requests.Session`) sobre Neon; `/health`, `/orders`, `/customers`, `/counts`; 5 modos de falla con estado en `landing/_api/caos.json`; tokens `api_token` y `api_admin_token` en el scope `andes`. `12b_probar_api`: 18/18 (paginación 1240/1240 sin repetidos en 7 páginas; con sesión 0,48 s vs. 3,17 s sin sesión; 500×2 → [500,500,200]; 429 con Retry-After 2; 401 expirado → [401,200]; short_page 100 de 200 con has_more; timeout=3 → requests.Timeout a los 3,1 s; 403/400 en administración). |
| v2 · 13 (recolector + Bronze) | PROBADO CON CAMBIOS | 2026-12-18 | 0 tokens LLM; `13b` 243 s | `13_recolector` (reintentos, backoff, Retry-After, verificación del total; guarda todos los códigos HTTP), `13a_ingesta_bronze` (`ops_ingestion_runs` con `codigos_http`, `bronze_raw_api`, `bronze_orders_src`; carga solo SUCCESS). 7 escenarios: ok 1,9 s; 500×2 SUCCESS reint 2; 500×10 SOURCE_DOWN 15,9 s (orders y customers); 429×3 SUCCESS 7,8 s; 401 SOURCE_DOWN 0,3 s sin reintentar; short_page INCOMPLETE 1140/1240; timeout×2 SUCCESS 34,5 s. Bronze = fuente (1240 filas, suma 239970.46, 0 nulos, decimal/timestamp), idempotente. Lotes P13 borrados al final. **También:** Nahuel confirmó el mail de falla del Job (corridas GATE=1.01 del 17/12) → v1 10.3 aviso por correo PROBADO. |
| v2 · 14 (incremental + MERGE) | PROBADO CON CAMBIOS | 2026-12-18 | 0 tokens LLM; `14b` 200 s | `14_incremental`: watermark (`ops_source_watermarks`, lookback 10 min, nunca retrocede), `merge_silver_orders` (row_number + condición updated_at), `ciclo_incremental`; sesión en UTC. Prueba: inicial 1240 = fuente; mismo lote 0/0; sin cambios trae 72 (margen) 0/0; día 2: 40 ins/31 act → 1280 = fuente; lote viejo reaplicado 0 act; caída 500×10 → SKIPPED, watermark igual, lago 1280 vs fuente 1320; recupera → 1320 = fuente (suma 258594.71, 15 borrados); MERGE sin dedup → DELTA_MULTIPLE_SOURCE_ROW_MATCHING_TARGET_ROW_IN_MERGE (en tabla temporal borrada). Quedan en el lago: `silver_orders_src` (1320), `bronze_orders_src`/`bronze_raw_api`/`ops_ingestion_runs` lotes INC-001..005, watermark de orders. Fuente Neon: 1320 pedidos. |
| v2 · 15 (reconciliación + contrato) | PROBADO CON CAMBIOS | 2026-12-18 | 0 tokens LLM; `15b` 177 s | `15_reconciliacion`: `ops_reconciliation`, `reconciliar` contra `/counts` (vigentes vs vigentes), `claves_vigentes_fuente` + `candidatos_borrado` (LEFT ANTI JOIN) + `marcar_borrados_en_lago` (umbral 5 %), `CONTRATO_ORDERS` + `verificar_contrato` (→ `ops_dq_results`, `contrato_%`). `14_incremental`: `ciclo_incremental(..., controles=())` con orden recolectar → controles → Bronze (`BLOCKED_BY_CONTROL`); 14b no se re-corrió, el camino SUCCESS se ejercitó en INC-006/008. Prueba: inicial OK 1305; cálculo de la extensión +1165 falso; 3 borrados físicos → INC-006 0/0 y EXTRA_EN_LAGO +3; short_page → IngestaIncompleta, lista recortada → rechazada (23 %); resolver → 3 marcados, OK 1302; amount varchar → INC-007 BLOCKED, watermark y Silver sin cambios; sin contrato: cast 0 nulos y escritura Delta pasa (double); revertido a numeric; INC-008 SUCCESS 5 ins, OK 1307. Estado final: Neon 1322 pedidos (1307 vigentes), Silver 1325 (18 marcados), watermark 12:43:30.890591 UTC. Evidencia `docs/evidencia/fase15_resultados.json`. Nuevo `docs/contrato_datos.md`. |
| v2 · 16 (agente ampliado) | PROBADO CON CAMBIOS | 2026-12-18 | **623.054 tokens** (44 investigaciones en 2 rondas; estimado inicial 150–300k, excedido; Nahuel aprobó seguir) | `16_agente_fuentes` extiende la v1 sin tocarla (listas, `get_ingestion_history`/`get_source_state(batch_id)`, reglas 1b/1c, `propose_fix` en 3 tablas, `investigate` con assert TOOLS↔funcs, `_nombre_limpio`, `_faltantes` en un solo mensaje, `exigir_fuentes=False` por defecto, 15 runbooks, `lotes_pendientes`, `baseline_fuentes`). `16a` (220 s): 6 escenarios S-20261218-01..06, línea base 6/6, 11 pendientes. Ronda 1: sin 6/6, con 7/12 (4 NO_PROPOSAL; nombres rotos 5/23). Ronda 2 corregida: sin ×2 11/12 (error: schema→QUARANTINE por RB-06), con 5/6 (error: hard_delete→unknown por distractor `bronze_orders`), regresión v1 3/3, 0 sin propuesta. Estado: Neon 1404 pedidos (20 bajas lógicas), lago EXTRA +3 sin marcar (S-…-03), watermark 13:10:59 UTC. |
| v3 · 17 (Asset Bundle) | PROBADO | 2026-12-18 | 30.451 tokens (2 investigaciones del job); job 231 s | CLI v1.32.0 (zip directo: API de GitHub 403). `databricks.yml` (dev/prod, `root_path` dentro de la carpeta permitida, `warehouse_id` por lookup). `validate --strict` OK dev y prod (2 advertencias arregladas: patrón `.github/**` sin archivos, `development` obsoleto). `destroy` → 0 jobs; `deploy` 6 s. Job `ingesta → investigar` SUCCESS. Prod NO desplegado (crea `andes_incident_prod`, fuera del alcance: pendiente de aprobación). |
| v3 · 18 (pytest + CI) | PROBADO (deploy desde CI: REQUIERE UI) | 2026-12-18 | 0 tokens | `src/andes_agent` (sql_guard, reintentos, watermark, reconciliacion, contrato, diagnostico) + `app/aprobaciones.py`. 36 tests (51 al cerrar la Fase 23) en 0,1 s. Mutaciones: 1 y 2 fallas. Actions: `tests` success 22 s; `bundle_dev` skipped sin secretos. |
| v3 · 19 (pipeline declarativo) | PROBADO | 2026-12-18 | 0 tokens; 1.ª corrida 75 s; verificación 71 s | Auto Loader + expectativas + AUTO CDC SCD1 + vista materializada. `ldp_silver` = v2 (1410, 0 valores distintos; 3 `is_deleted` distintos = marcados a mano en la Fase 15). 279 filas rescatadas (INC-007 144, S-04 135). |
| v3 · 20 (SCD2 clientes) | PROBADO | 2026-12-18 | 0 tokens; 251 s | 300 → 305 (5 cerradas) → reintento 305 → 306; historia C00078 La Plata → Córdoba → Salta; vigente = fuente (300/300). Hallazgo: el margen del watermark re-trajo los 300 (todos creados a la misma hora); inofensivo porque AUTO CDC es idempotente. |
| v3 · 21 (contrato YAML) | PROBADO | 2026-12-18 | 0 tokens; 94 s | `contracts/orders.yml` usado por el pipeline y por `verificar_contrato`. INC-008 PASS (19 controles); S-04 e INC-007 FAIL tipo; fabricado FAIL valores y mínimo. |
| v3 · 22 (permisos, eval, monitoreo) | PROBADO CON CAMBIOS (identidad: ver fila 22a) | 2026-12-18 | **468.770 tokens** (eval v1 101.794 + v2 345.889 + job 21.087; estimado ~450k) | Prompt en registro MLflow (v1=1, v2=2). Caso S-07 (429 + cambio de tipo): BLOCKED_BY_CONTROL. Eval ×3: v1 7/9 (S-07 1/3); v2 25/27 (88,9–100 %; S-07 3/3, B-bad 3/3). **Adoptado v2** en `17_tarea_investigar` (job SUCCESS 164 s, `prompt_version` 2). Vista `ops_agent_monitoreo_diario`; alerta TRIGGERED real (0,583) y vuelta a diaria. |
| v3 · 23 (dashboard, Genie, App, README) | PROBADO (verlos: REQUIERE UI) | 2026-12-18 | 13.505 tokens (investigar S-03) + Genie 5 preguntas | Dashboard por bundle (7 consultas probadas, 15 widgets, publicado). Genie 5/5. App Streamlit (1.er deploy FAILED: streamlit no instalado → requirements; 2.º RUNNING, scope `sql` OBO). Prueba E2E con TEST-23C: reglas, 1 fila / 0 filas en carrera, job aplicar 61 s → ACKNOWLEDGED, limpieza OK. Propuesta real `f0c8d7b6` (S-03 RECONCILE_DELETES) esperando a Nahuel. |
| v3 · 22a (identidad técnica + prod) | PROBADO CON CAMBIOS | 2026-12-18 | 26.178 tokens (job dev como SP, 2 investigaciones); prod 0 | SP `andes-job-runner` (aprobado por Nahuel); `tools/permisos_minimos.py` (dev 24 órdenes, prod 13). Deploy 403 → rol `servicePrincipal.user`. Prueba `andes-probar-permisos` 9/9. Leer el registro de prompts exige CREATE FUNCTION+EXECUTE+MANAGE (medido: create→update) → copia `ops_prompt_publicado` (SELECT + hash) publicada por persona (`22e`). Job dev como SP SUCCESS ~4 min; aplicar como SP SUCCESS 61 s. **Prod** (aprobado): `17b` 112 s, deploy 14 recursos, job SUCCESS 145 s (1409 filas, reconciliación OK), pipeline COMPLETED, App RUNNING. |
| v3 · 23 (pruebas de interfaz de Nahuel) | PROBADO | 2026-12-19 | 0 tokens | Correo de la alerta recibido. Dashboard dev OK (15 widgets); prod: widgets de evaluación con error (falta `ops_eval_results`, pendiente). Genie: preguntas libres OK. App: motivo vacío rechazado; **f0c8d7b6 aprobada por Nahuel** → job aplicar como SP SUCCESS 92 s, 3 marcados, reconciliación **OK** 1389=1389, APPLIED. Pendiente: secretos de GitHub (CI). |
| v3 · 22a (arreglo prod) | PROBADO (ver dashboard: REQUIERE UI) | 2026-12-19 | 0 tokens; 17b 178 s | Prod: widgets de evaluación con error y **alerta de prod en ERROR** (8:07) por falta de `ops_eval_results` y `ops_agent_monitoreo_diario`. `17b` ahora los crea; permisos reaplicados (17 órdenes). Consulta de la alerta en prod: `problemas = 0`; consulta del widget de evaluaciones: OK, vacía. |
| Cierre (v1, v2 y v3) | HECHO | 2026-12-22 | 0 tokens; `15c` 158 s | v2: probados los 2 casos que faltaban del contrato (campo nuevo → BLOCKED_BY_CONTROL; alta con fecha vieja → FALTAN_EN_LAGO −1 → respaldo completo → OK); limpieza verificada con foto antes/después. Prod: alerta en **OK** (8:07 del 22/12); 7/7 consultas del dashboard OK en dev y prod. 51 tests en verde. El código de las guías v1 y v2 coincide con los notebooks, salvo los 2 cambios que la v3 hizo después (`00_config`, carga de runbooks en `16`). **Queda, solo de Nahuel:** secretos de GitHub (opcional), llevar la rama a `main`, y 25 propuestas de prueba en la App de dev (opcional). Rama: `claude/laughing-bell-gq5yzq`. |
| v3 · dashboard de prod (interfaz) | PROBADO | 2026-12-22 | 0 tokens | Nahuel lo recargó: los 2 widgets de evaluaciones dicen "No hay datos", sin errores; página Datos con ventas, ingesta SUCCESS y reconciliación OK 1389=1389. |

## Fase A — detalle (2026-12-17)

Entorno de la sesión:
- CLI `databricks`: **no instalado** en la sesión web. Se usa el SDK de Python `databricks-sdk` 0.178.0 (instalado por el setup script).
- `DATABRICKS_HOST` y `DATABRICKS_TOKEN`: definidas (se comprobó solo existencia y longitud).

Pruebas de humo (SDK):

| Prueba | Resultado |
|---|---|
| `current_user.me()` | OK (usuario activo) |
| `catalogs.list()` | `PermissionDenied: Provided access token does not have required scopes: unity-catalog` |
| `serving_endpoints.list()` | `PermissionDenied ... scopes: model-serving` |
| `workspace.list(...)` | `PermissionDenied ... scopes: workspace` |
| `jobs.list()` | `PermissionDenied ... scopes: jobs` |
| `warehouses.list()` | `PermissionDenied ... scopes: sql` |
| `experiments.list_experiments()` | `PermissionDenied ... scopes: mlflow` |

Causa: el PAT se generó con *scopes* (permisos por API). La guía web dice "si pide scopes, dejalos vacíos".
Arreglo: generar un PAT nuevo **sin scopes** (o con todos los anteriores) y reemplazarlo en el entorno de claude.ai/code; abrir sesión nueva.

### Segunda sesión (2026-12-17) — token regenerado con `all-apis`

| Prueba | Resultado |
|---|---|
| `current_user.me()` | OK (activo) |
| `catalogs.list()` | OK: `workspace`, `system`, `samples` |
| `schemas.list(workspace)` | OK: `default`, `information_schema` (antes de crear el de prueba) |
| `serving_endpoints.list()` | OK: 11 endpoints, coinciden con la lista de Nahuel (incluye el 3.1 8B deprecado) |
| `workspace.list(home)` | OK |
| `jobs.list()` | OK (0 jobs) |
| `warehouses.list()` | OK: `Serverless Starter Warehouse` (detenido) |
| `experiments.list_experiments()` | OK (0) |
| `schemas.create(workspace.andes_incident_test)` | OK |
| Notebook `00_humo` vía `jobs.submit` sin cluster | `TERMINATED / SUCCESS` en 33 s; creó e insertó en una tabla Delta del esquema de prueba (`filas_humo=1`) |
| `databricks-meta-llama-3-3-70b-instruct` (`max_tokens=10`) | `'hola'`, 44 tokens, 1.0 s |
| `databricks-meta-llama-3-1-8b-instruct` | `400 BAD_REQUEST ... is deprecated` (confirmado) |

Pendiente para la Fase 0: repetir `00a_modelos` (tool calling con 3–4 modelos) y elegir cliente (`get_open_ai_client()` vs `DatabricksOpenAI`).

## Fase 0 — detalle (2026-12-17)

1. **`00a_modelos` original** (modelos completados: Llama 3.3 70B y `qwen3-embedding-0-6b`) en job serverless: `FAILED` en 42 s, `ImportError: Open AI is not installed. Please install ... databricks-sdk[openai]` (causa: `ModuleNotFoundError: No module named 'openai'`). Confirma lo que Nahuel vio a mano: falta la celda `%pip install openai`.
2. **Medición dentro de un notebook** (`notebooks/00b_medicion_modelos.py`): quedó corriendo 25 min sin terminar; se canceló. No hay salida intermedia visible por API mientras corre. Causa más probable (ver punto 4): el cliente reintentaba en silencio los 429 con espera.
3. **`DATABRICKS_HOST` del entorno termina en `/?o=<id>`** (URL copiada del navegador). El SDK lo normaliza solo; el cliente `openai` armado a mano con ese host da `404` en todos los endpoints. Arreglo: tomar `WorkspaceClient().config.host`.
4. **Medición desde la sesión** (`tools/medir_modelos.py`, timeout 90 s, sin reintentos): las 3 primeras llamadas a `databricks-gpt-oss-20b` respondieron (0,3–0,7 s); la 4ª devolvió `429 REQUEST_LIMIT_EXCEEDED: Exceeded workspace QPS rate limit for databricks-gpt-oss-20b`. Es un **límite por segundo** del workspace Free Edition, no la cuota diaria. Se paró según `CLAUDE.md`.

Propuesta para seguir (requiere OK): repetir con **una pausa fija entre llamadas** (p. ej. 3–5 s) y, ante un 429, esperar 30 s una sola vez y si vuelve, saltar ese modelo. Esto también le importa al agente y a la evaluación de la Fase 8 (muchas llamadas seguidas).

### Medición de modelos (2026-12-17, `tools/medir_modelos.py`, 1 corrida por prueba, `temperature=0`, pausa 4 s)

Evidencia completa: `docs/evidencia/fase0_medicion.json`. Sin ningún 429 con las pausas. Total: 16.701 tokens de chat.

| Modelo | `max_tokens=10` | `tools` auto / `required` | `tool_choice` forzado a una función | Ida y vuelta (pide `consultar_lote`, recibe evidencia, responde) | Tokens por llamada con tools | Latencia típica |
|---|---|---|---|---|---|---|
| `gpt-oss-20b` | **vacío** (`finish=length`: gasta los tokens razonando) | OK / OK | OK | OK, `batch_id` correcto | ~180–260 | 0,3–2 s |
| `gpt-oss-120b` | **vacío** (igual) | OK / OK | OK | OK; paso 2 tardó 8,4 s | ~190–260 | 0,7–8 s |
| `meta-llama-3-3-70b-instruct` | OK | OK / OK | OK | OK | **~650–870** (el prompt de tools le agrega mucho) | 0,2–2 s |
| `llama-4-maverick` | OK | OK / OK | OK | OK | ~335–515 | 0,4–1,4 s |
| `qwen3-next-80b-a3b-instruct` | OK | OK / OK | **400** `Model output is not in expected format` | OK | ~170–320 | 0,2–0,6 s |
| `qwen35-122b-a10b` | razonamiento cortado | OK / OK | OK | OK, pero `content` viene como **lista de bloques** (`reasoning` + `text`), no texto | ~330–500 | 1,4–6,7 s |
| `gemma-3-12b` | OK | OK / OK | OK | OK | ~440–660 | 0,2–0,9 s |

Notas:
- Los 7 aceptan `tools` y `tool_choice="required"`. El agente de la guía (`06_agent`) **no** usa `tool_choice`, así que la falla de qwen3-next no lo afecta.
- Riesgo para la Fase 6: `_text()` en `06_agent` devuelve `""` si `content` es lista → con `qwen35-122b` se perdería el texto. Arreglar extrayendo los bloques `type == "text"` si se usa ese modelo.
- Elección **provisoria** de chat para `00_config`: se decide en la Fase 6 corriendo los mismos lotes con 3 candidatos (protocolo B2 de la guía). Candidatos: `gpt-oss-20b`, `qwen3-next-80b-a3b-instruct`, `meta-llama-3-3-70b-instruct`.

| Embeddings | Dimensión | Aciertos top-1 (5 consultas en español contra los 9 runbooks) | Detalle |
|---|---|---|---|
| `gte-large-en` | 1024 | 4/5 | Falla "cambiaron los nombres de las columnas" (da RB-05) |
| `bge-large-en` | 1024 | 4/5 | Falla "llegaron menos filas que siempre" (da RB-08) |
| `qwen3-embedding-0-6b` | 1024 | **5/5** | Mayor distancia entre 1º y 2º en casi todas → **elegido** |

Referencias de la guía reproducidas: `order_id repetidos` → RB-02 y `archivo no encontrado` → RB-09 con los tres modelos.

### Bloqueo: cliente `openai` dentro de un job serverless (3 intentos)

| Intento | Notebook | Resultado |
|---|---|---|
| 1 | `%pip install -q openai databricks-openai` + `restartPython()` + medición | Corriendo 25 min sin terminar; cancelado. |
| 2 | Igual, solo con las 2 llamadas de prueba de clientes (`notebooks/00b_clientes.py`) | Corriendo >10 min sin terminar; cancelado. → el cuelgue **no** es del modelo: está en instalar/reiniciar o en `DatabricksOpenAI()`. |
| 3 | `%pip install -q openai` + `restartPython()` + `get_open_ai_client()` | `FAILED` en 72 s: `ModuleNotFoundError: No module named 'httpx'` (lo importa `databricks/sdk/mixins/open_ai_client.py`). |

### Cierre de la Fase 0 (2026-12-17)

- **Intento 4 (opción A, aprobada por Nahuel):** `%pip install -q openai httpx` + `restartPython()` + `get_open_ai_client()` → `SUCCESS` en 42 s.
- Entorno base del job serverless (medido): Python 3.11.10, `openai` 3.72.0 y `httpx` 0.29.0 (recién instalados), **`databricks-sdk` 0.40.0**, **`mlflow` no instalado** (solo `mlflow-skinny` 2.11.4), `databricks-openai` no instalado.
- **Diferencia con el notebook interactivo:** a Nahuel le alcanzó `%pip install openai` en interactivo; en job también hace falta `httpx`. El entorno base de un job no es el mismo que el del notebook interactivo.
- **Decisión de cliente:** `w.serving_endpoints.get_open_ai_client()` con `openai` + `httpx`. `DatabricksOpenAI` (paquete `databricks-openai`) **no se adopta**: los dos jobs que lo instalaban quedaron colgados >10 min (sin poder ver dónde). Se eliminó `notebooks/00b_clientes.py`.
- `00a_modelos` final en job serverless: `SUCCESS` en 103 s. Salida por celda en `docs/evidencia/fase0_00a_modelos_salida.txt`. Coincide con la prueba manual de Nahuel (`hola`, 47 tokens; `obtener_hora` con `'{}'`).
- **Riesgo anotado para las fases 6–8:** `mlflow.genai.evaluate` y `Guidelines` necesitan MLflow 3; el job arranca con `mlflow-skinny` 2.11. Habrá que instalar `mlflow>=3` con `%pip` o fijar un entorno serverless más nuevo.
- Herramienta nueva: `tools/salidas_corrida.py <nombre>` muestra la salida real de cada celda de la última corrida.

## Fase 1 — detalle (2026-12-17)

| Intento | `00_config` | Resultado |
|---|---|---|
| 1 | Celda `%pip install -q openai httpx`, **sin** reinicio | `FAILED`: `ImportError: cannot import name 'Sentinel' from 'typing_extensions'` → `Open AI is not installed`. `%pip` sí corre dentro de un `%run`, pero `openai` actualiza `pydantic` y choca con el `typing_extensions` viejo ya cargado en memoria. |
| 2 | `%pip` + `dbutils.library.restartPython()` dentro de `00_config` | `SUCCESS` (72 s). El reinicio funciona aun dentro de un `%run`. |
| — | Problema previsto: los notebooks encadenan `%run` (p. ej. `08_eval` → `00_config`, `03_pipeline`, `05_tools`, `06_agent`, que a su vez corren `00_config`). Un reinicio en cada `%run` borraría lo definido antes. | |
| 3 | Instalación **condicional**: `importlib.util.find_spec` → si falta `openai` o `httpx`, `pip install` (por `subprocess`) + `restartPython()`; si ya están, no hace nada | Prueba de `%run` doble (`d3_run_anidado`): una variable y una función definidas entre los dos `%run` **sobreviven**; `SUCCESS` en 33 s. `01_setup_tables` con este `00_config`: `SUCCESS` en 42 s. |

Verificación (SDK, fuera del notebook): tablas `ops_agent_audit` (9 columnas), `ops_dq_results` (7), `ops_incident_proposals` (12), `ops_pipeline_runs` (9), `ops_runbooks` (5) y volumen `landing` en `workspace.andes_incident_test`.

Chequeo de compatibilidad serverless sobre los 15 notebooks (búsqueda de RDD, `sc.`, `.cache()`, `.persist()`, `spark.conf.set`, DBFS, streaming, Hive): **nada encontrado**. Solo quedan `mlflow` (fases 6–8) y los `%run` encadenados (resueltos con la instalación condicional).

Nota: `display()` en un job no deja la tabla en la exportación de la corrida; por eso la verificación se hace con el SDK.

## Fase 3 — detalle (2026-12-17)

- `03b_run_all` en job serverless: `TERMINATED/SUCCESS` en 598 s (30 lotes ≈ 20 s cada uno; muchas escrituras Delta chicas). La guía dice "varios minutos": correcto.
- Verificación lote por lote (`tools/verificacion/v03_pipeline.py`): 0 diferencias con la guía. `ops_pipeline_runs` = 90 filas (30 × 3 tareas), `ops_dq_results` = 130 (26 lotes × 5 controles; los `schema_drift` no llegan a los controles). Cada lote fallido falla **un solo** control, el que corresponde.
- Conteos: sano → bronze 1000, silver 1000, gold 8 (una fila por tienda); `duplicates` → bronze 1080, silver 0; `null_keys` → cuarentena 30; `bad_type` → cuarentena 100; `volume_drop` → bronze 40; `schema_drift` → nada escrito.
- Idempotencia (`tools/verificacion/v03_idempotencia.py`): re-correr `run_pipeline` sobre 4 lotes deja los 6 conteos iguales.
- Las celdas `%sql` (4 y 5) corren bien, pero su tabla no aparece en la exportación de la corrida (igual que `display`). Se verificó con el notebook de verificación.

### Riesgos detectados para fases siguientes (a raíz de una pregunta de Nahuel)

1. **El `batch_id` delata la respuesta.** Los ids terminan en `-dup`, `-nul`, `-bad`, `-lat`, `-vol`, `-sch`, `-ok`. El agente recibe el `batch_id`, así que un modelo podría "acertar" leyendo el sufijo sin investigar. La evaluación de la Fase 8 quedaría inflada. Propuesta: evaluar también con ids neutros.
2. **Cambiar solo la semilla prueba poco**: las tasas de falla son fijas (8 %, 3 %, 10 %, 40 filas, −5 días). Propuesta: un conjunto de robustez `R-...` con intensidades variables, casos en el borde de los umbrales (que **no** deben frenar el lote) e ids neutros, reutilizable como datos "nunca vistos" en la Fase 8. **Pendiente de OK de Nahuel.**

## Conjunto de robustez (`notebooks/03c_robustez.py`) — 2026-12-17

Pedido por Nahuel: comprobar que el pipeline no está "hecho a medida" de los 30 lotes de la guía.
Diseño: generador con **intensidad variable**, casos **en el borde** de los umbrales (no deben frenarse), ids **neutros** `R-AAAAMMDD-NN` (no delatan la falla), respuestas en `ops_scenarios_robustez` (tabla propia). Al final borra las filas `R-` de las tablas del pipeline para no mezclarlas con los 30 lotes (el agente investiga todo lote fallido).

| Grupo | Casos | Resultado |
|---|---|---|
| Sanos de otro tamaño | 750 y 1500 filas | SUCCESS (OK) |
| Borde (no deben frenarse) | dup 0,5 %, nulos 0,1 % (= umbral), tipos 0,8 %, atraso 2 días (= umbral), 520 filas | 5/5 SUCCESS (OK) |
| Fallas con otra intensidad | dup 2 % y 15 %, nulos 0,5 % y 5 %, tipos 2 % y 25 %, atraso 3 y 10 días, 450 y 100 filas | 10/10 FAILED con el control correcto (OK) |
| Esquema distinto al de la guía | falta `store_id`; `order_id` renombrado a `id_pedido` | 2/2 `SchemaError` con mensaje claro (OK) |
| Dos fallas juntas | dup 5 % + nulos 2 % | FAILED con `dup_rate` y `null_key_rate` (OK) |
| **Columna extra** (`channel`) | todas las esperadas + 1 | **FAILED** en `ingest_bronze`: `AnalysisException: [DELTA_METADATA_MISMATCH] ... A schema mismatch detected` (**DIFERENTE**) |

Resultado: **20/21**. Detalle: `docs/evidencia/fase3c_robustez.json`. Limpieza verificada (`tools/verificacion/v03c_limpieza.py`): 0 filas `R-` en las 6 tablas; lotes `B-` intactos (bronze 22.480, silver 6.000, cuarentena 520, gold 48, runs 90, dq 130).

**Bug en `03_pipeline.ingest_bronze`:** el control de esquema solo detecta columnas **faltantes**. Una columna **sobrante** pasa el control y rompe el `append` a Delta con un error técnico genérico, que el agente vería como `AnalysisException` y no como un cambio de esquema. Pendiente: decidir con Nahuel cómo corregirlo.

Pendiente para la Fase 8: definir causa/acción esperadas del caso combinado (hoy `NULL`).

## Arreglo del bug de columna extra (opción A, aprobada por Nahuel) — 2026-12-17

`03_pipeline.ingest_bronze`: después del control de columnas faltantes, las columnas **sobrantes** se ignoran (`df.select(*BRONZE_COLS)`, orden fijo) y se registran en `ops_dq_results` con `check_name = 'extra_columns'`, `status = 'WARN'`, `detail = "Columnas extra ignoradas: [...]"`. `log_dq` acepta un `status` opcional.
Pruebas: `03c_robustez` → 21/21 (`columna_extra` → `SUCCESS` con el aviso); re-proceso de 4 lotes `B-` → conteos idénticos.

## Fase 5 — detalle (2026-12-17)

- `05b_test_tools` (sin cambios): `SUCCESS` en 41 s. Reproduce los valores de referencia: rechaza `DELETE`, dos sentencias con `;` y `ops_incident_proposals`; `hay order_id repetidos` → RB-02 (0,679), `no se encontró el archivo del lote` → RB-09 (0,805); `propose_fix` rechaza causa inventada, evidencia corta y lote inexistente.
- **Agujero de seguridad** (`tools/verificacion/v05_seguridad_sql.py`): el control de tablas de la guía lee el texto con una expresión regular y toma solo el nombre que sigue a `FROM`/`JOIN`. Con el código original **pasaron y devolvieron las respuestas correctas de `ops_scenarios`**: `FROM bronze_orders, ops_scenarios` (coma), lo mismo con alias, `` FROM `ops_scenarios` `` (comillas invertidas) y `FROM /* x */ ops_scenarios` (comentario). Además, `workspace.default.bronze_orders` pasaba el control (solo mira la última parte del nombre).
- **Arreglo:** segundo control que pregunta a Spark las fuentes reales con `EXPLAIN EXTENDED` (analiza, no ejecuta) y exige que todas sean `workspace.andes_incident_test.<tabla permitida>`; cualquier fuente sin nombre (archivos vía `read_files`) o de otro esquema se rechaza. Si la consulta ni siquiera se puede analizar, se devuelve el error de Spark.
- Resultado: 14 intentos de evasión bloqueados (incluye `read_files` después de una coma y `samples.nyctaxi.trips`); 3 consultas legítimas (simple, `JOIN` entre permitidas, `SELECT 1`) siguen funcionando. `05b` re-corrido: mismos resultados. Evidencia: `docs/evidencia/fase5_seguridad_sql.json`.
- NO PROBADO: una tabla real con el mismo nombre en **otro** esquema (no se pueden crear objetos fuera del esquema de prueba). El control compara el nombre completo, así que debería bloquearla.

## Fase 6 — detalle (2026-12-17)

- **MLflow:** el job trae `mlflow-skinny` 2.11 (sin `@mlflow.trace`). Diagnóstico `d5_mlflow`: `%pip install "mlflow>=3"` → MLflow 3.18.2; `mlflow.openai.autolog()` OK, `@mlflow.trace` guarda trazas en el experimento del notebook (`/Users/<TU_CORREO>/andes-incident-agent-test/<notebook>`), `mlflow.genai.scorers` importa OK. Se sumó `mlflow>=3` a la instalación condicional de `00_config` (versión mayor < 3 → instala).
- **Una investigación medida** (Llama 3.3 70B, lote `B-20261111-sch`, `dry_run=True`): `get_run_history → get_dq_results → search_runbooks → propose_fix`; `schema_drift` / `REQUEST_SOURCE_RESEND`; evidencia `Columnas faltantes: ['amount']` + RB-01; 8.187 + 157 tokens; 8,7 s.
- **`06b_test_agent`** (con `CANDIDATOS` = `gpt-oss-20b`, `qwen3-next-80b-a3b-instruct`, `meta-llama-3-3-70b-instruct`): `SUCCESS` en 506 s.
  - Celda 1 (Llama, `schema_drift`): correcto, 4 pasos, 8.358 tokens.
  - Celda 2 (Llama, `late_data`): `late_data | ESCALATE_TO_HUMAN`, evidencia `max_lag_days con metric=5.0 y threshold=2.0`.
  - Comparación (1 corrida por lote, `temperature=0`):

| Modelo | duplicates | bad_type | volume_drop | Tokens por investigación | Pasos |
|---|---|---|---|---|---|
| `gpt-oss-20b` | ✅ | ✅ | ✅ | 3.410 / 3.459 / 6.710 | 3–5 |
| `qwen3-next-80b-a3b-instruct` | ❌ unknown | ❌ unknown | ❌ unknown | 9.276–9.634 | 4 |
| `meta-llama-3-3-70b-instruct` | ✅ | ✅ | ✅ | 8.729–8.745 | 4 |

- **Por qué falla qwen3** (trazas MLflow, `docs/evidencia/fase6_trazas_resumen.json`): investiga bien (usa las 4 herramientas, incluso una consulta SQL que encuentra ids repetidos) pero al final **escribe `propose_fix(...)` como texto** (`finish_reason=stop`) en vez de pedir la herramienta. El agente da un recordatorio, qwen3 repite el texto y el agente termina sin propuesta. Arreglo posible (no aplicado): en el recordatorio, pasar `tool_choice="required"` (que qwen3 sí aceptó en la Fase 0).
- **Tiempos de ~64 s:** en 6 de 11 investigaciones, **una** llamada al modelo tardó 60–71 s y el resto < 1 s. Causa probable: límite de pedidos del workspace → el cliente OpenAI espera lo que indica el servidor y reintenta (la traza no muestra el 429, así que no está confirmado). No es lentitud del modelo. Para la Fase 8 (28 casos) conviene espaciar las llamadas.
- Todas las corridas con `dry_run=True`: no se escribieron propuestas ni auditoría.

## Fase 7 — detalle (2026-12-17)

- `MODEL` cambiado a `databricks-gpt-oss-20b` en `00_config` (decisión de Nahuel tras la Fase 6).
- **`07a_investigate_pending` corrió dos veces** (18:55 y 19:00 UTC). La segunda es la lanzada a propósito (103 s); la primera no fue lanzada conscientemente (probable reintento de la herramienta de la sesión). Sin daño: la 2ª corrida imprimió `18 lotes fallados sin propuesta` y salteó los 6 que ya tenían propuesta (el diseño evita duplicados). Resultado: 12 propuestas `PENDING_APPROVAL` + 12 filas de auditoría.
- **Calidad medida de gpt-oss-20b** (12 investigaciones, lotes `B-` del 11 al 22/11): causa raíz 12/12; acción 10/12. Errores: `B-20261114-lat` → `QUARANTINE_BAD_ROWS` y `B-20261120-lat` → `REQUEST_SOURCE_RESEND` (correcta: `ESCALATE_TO_HUMAN`). **Solo 1 de 12 investigaciones usó `search_runbooks`**, aunque el prompt lo exige; RB-04 es justamente el que dice escalar. Tokens: 3.1–5,0 mil por investigación (2.747–4.426 de prompt). Dos investigaciones con ~66–72 s (misma espera de ~60 s que en la Fase 6).
- **`07b_review_and_apply`** (verificación `tools/verificacion/v07_aprobar.py`, propuestas reales):

| Propuesta | Decisión | Estado final | silver / cuarentena / gold |
|---|---|---|---|
| `B-20261112-dup` DEDUPLICATE_BATCH | APPROVED | APPLIED | 1000 / 0 / 8 |
| `B-20261113-nul` QUARANTINE_BAD_ROWS | APPROVED | APPLIED | 970 / 30 / 8 |
| `B-20261116-bad` QUARANTINE_BAD_ROWS | APPROVED | APPLIED | 900 / 100 / 8 |
| `B-20261111-sch` REQUEST_SOURCE_RESEND | APPROVED | ACKNOWLEDGED | 0 / 0 / 0 (no se toca nada) |
| `B-20261114-lat` QUARANTINE_BAD_ROWS (incorrecta) | REJECTED | REJECTED | 0 / 0 / 0 (no se ejecutó) |

  Idempotencia: re-aprobar una propuesta ya `APPLIED`, aprobar un id inexistente y re-aplicar → conteos idénticos. Evidencia: `docs/evidencia/fase7_aprobacion.json`.
- **Mejora a `review()`**: usa `num_affected_rows` del `UPDATE` e imprime `No se cambió nada: <id> no existe o ya no está PENDING_APPROVAL.` (en la guía, un id mal pegado no daba ningún aviso). Probado con la celda de ejemplo (`PEGÁ_ACÁ_UN_proposal_id`).
- Quedan 7 propuestas `PENDING_APPROVAL` (útiles para la Fase 9).

## Fase 8 — detalle (2026-12-17)

- Corrida: `andes-08_eval`, `SUCCESS` en 1.386 s (23 min). Sin 429 de cuota diaria. Evidencia: `docs/evidencia/fase8_08_eval_salida.txt` y `docs/evidencia/fase8_resultados.json` (salidas caso por caso leídas de las trazas MLflow con `tools/verificacion/v08_resultados.py`, porque `display()` no aparece en el export del job).
- Se corrió **tal cual el diseño de la guía, sin reforzar** (decisión de Nahuel: medir primero, reforzar después).

| Sistema | n | Causa | Acción | Usa herramientas de evidencia | Propone | Evidencia cita una señal |
|---|---|---|---|---|---|---|
| Baseline sin IA (regla fija) | 28 | 0,857 | 0,857 | 1,00 | 1,00 | 0,714 |
| Agente `gpt-oss-20b` | 28 | **1,000** | **0,893** | 1,00 | 1,00 | 0,964 |
| Candidato `gpt-oss-20b` (`eval_data[::3]`) | 10 | 1,000 | 0,700 | 1,00 | 1,00 | 1,00 |
| Candidato `llama-3-3-70b` (`eval_data[::3]`) | 10 | 1,000 | **1,000** | 1,00 | 1,00 | 0,60 |

- **Baseline**: falla exactamente los 4 `missing_file` (no hay control DQ que falle; el error está en el historial como `PATH_NOT_FOUND`, la regla no lo mira) → `unknown`/`ESCALATE`. Coincide con el ≈0,857 que anticipa la guía.
- **Agente gpt-oss-20b**: los 4 `missing_file` bien (lee el error del historial). Errores: `B-20261120-lat` → RESEND, `B-20261126-lat` → QUARANTINE, `B-20261202-lat` → RESEND (correcto: `ESCALATE_TO_HUMAN`). Acertó 1 de 4 `late_data`. Usó `search_runbooks` en 1 de 28 investigaciones.
- **Llama 3.3** usó `search_runbooks` en **10 de 10** y acertó todas las acciones (incluidos 3 `late_data`), a cambio de ~2,7× tokens (8.764 vs 3.200 promedio) y evidencia que cita menos señales (0,60).
- Tokens/tiempos medidos: gpt-oss 3.487 tokens promedio (1.997–5.279), 36 s promedio, 13 de 28 con >60 s (esperas por límite de pedidos); Llama 8.764 (8.340–9.668), 35 s.
- **Juez `Guidelines`**: métricas `{}` con el notebook en `SUCCESS`. Las trazas muestran `SCORER_ERROR: No module named 'databricks.agents'`. Arreglo (1 intento): `Guidelines(..., model="databricks:/databricks-gpt-oss-20b")` → 3/3 evaluados (`evidence_quality/mean = 1.0`, con justificación). Probado con `tools/verificacion/v08_juez_fix.py`; el `08_eval.py` completo **no** se re-corrió con el arreglo. Observación: el juez dio "yes" a un caso `late_data` con acción equivocada: mide calidad de la evidencia, no si la acción es correcta.
- Siguiente (pedido por Nahuel): evaluar en lotes `R-` (ids neutros) y luego reforzar el uso de runbooks y volver a medir.

## Fase 8b — detalle (2026-12-17)

- Notebook nuevo `notebooks/08b_eval_neutral.py`. Corre `run_pipeline` sobre los 13 lotes `R-` que deben fallar (los 13 `FAILED`, como en 03c). Evalúa 12 con nota (el caso combinado aparte, sin nota), primero con `exigir_runbook=False` y después con `True`. Evidencia: `docs/evidencia/fase8b_eval_neutral.json` y `fase8b_08b_salida.txt`.
- **Refuerzo** en `06_agent.investigate` (parámetro `exigir_runbook=True` por defecto): si el modelo llama a `propose_fix` sin haber llamado antes a `search_runbooks`, la herramienta no se ejecuta y vuelve un error que le pide consultar el runbook. Patrón observado con el refuerzo: `propose_fix` → rechazo → `search_runbooks` → `propose_fix` (en 11 de 12; en 1 caso ya lo consultó solo).

| | Causa | Acción | Usó runbooks | Tokens promedio |
|---|---|---|---|---|
| Sin refuerzo (12) | 1,000 | 0,917 | 0,083 | 3.498 |
| Con refuerzo (12) | 1,000 | **1,000** | **1,000** | 7.836 |

- Único error sin refuerzo: `atraso_3d` → `REQUEST_SOURCE_RESEND` (esperado `ESCALATE_TO_HUMAN`). Con refuerzo, bien.
- **Ids neutros:** los resultados sin refuerzo (1,00 / 0,917) son iguales o mejores que con ids `B-` (1,00 / 0,893). El sufijo `-dup`/`-lat` no estaba inflando la nota.
- **Caso combinado** (duplicados 5 % + nulos 2 %): sin refuerzo → `duplicates` / `QUARANTINE_BAD_ROWS` (causa y acción no se corresponden); con refuerzo → `null_keys` / `QUARANTINE_BAD_ROWS`. En las dos la evidencia menciona **las dos** fallas. Límite del diseño: `propose_fix` admite una sola causa; ninguno escaló a un humano.
- **Costo del refuerzo:** ×2,2 tokens (la ronda extra de rechazo + búsqueda). Un caso llegó a 17,2 mil. Alternativa más barata, **NO PROBADA**: buscar el runbook automáticamente desde el código después de `get_dq_results` y pasárselo al modelo (recuperación fija en vez de "que el modelo decida").
- **Rarezas observadas:** (1) en una investigación gpt-oss pidió la herramienta `propose_fix<|channel|>commentary` (se filtró un marcador interno de su formato). El agente respondió "Herramienta desconocida" y el modelo se corrigió solo en el siguiente paso. (2) `mlflow.genai.evaluate` corre **una vez de más el primer caso** para validar ("Testing model prediction with the first sample"): el store tiene 13 salidas para 12 casos. Las notas no cambian; los promedios de tokens incluyen esa corrida extra.
- Tiempos: 13 de 26 investigaciones con >60 s (esperas por límite de pedidos, igual que antes).
- Pendiente: re-correr `08_eval` completo con el agente reforzado (ahora `exigir_runbook=True` por defecto) para que la guía tenga números del notebook final. Estimado **~450 mil tokens** (28 + 10 + 10 + 7 investigaciones a ~7,8 mil c/u para gpt-oss y ~8,8 mil para Llama, más el juez).

## Fase 8c — agente reforzado sobre los 28 casos (2026-12-17)

- Nahuel eligió correr **solo** el agente (no los candidatos ni el juez) para ahorrar cuota. `tools/verificacion/v08_reforzado.py` = `08_eval.py` cortado antes de `CANDIDATOS`, más un `exit` con el detalle. Evidencia: `docs/evidencia/fase8_reforzado_28.json`.

| Agente gpt-oss-20b, 28 lotes `B-` | Causa | Acción | Runbooks consultados | Tokens prom. | Segundos prom. |
|---|---|---|---|---|---|
| Sin refuerzo (Fase 8) | 1,000 | 0,893 | 1 de 28 | 3.487 | 36 |
| Con refuerzo (8c) | 1,000 | 0,929 | 29 de 29 | 7.367 (4.960–9.898) | 52 |

- Errores con refuerzo: `B-20261117-sch` → `QUARANTINE_BAD_ROWS` (esperado `REQUEST_SOURCE_RESEND`; propuso, lo frenaron, consultó y aun así eligió mal) y `B-20261202-lat` → `QUARANTINE_BAD_ROWS` (consultó el runbook antes de proponer). Qué devolvió la búsqueda en esos dos casos: **no investigado** (habría que abrir las trazas).
- **Lectura honesta:** la mejora en los 28 es de +1 caso neto (3 errores → 2; arregló 2 `late_data` y apareció 1 error nuevo). Con 1 corrida por configuración, una diferencia de 1 caso está dentro de la variación de un modelo no determinista. Lo firme: el uso de runbooks pasa de 4 % a 100 % y los `late_data` mejoran (1/4 → 3/4 acá; 1/2 → 2/2 en los neutros). **Consultar el runbook no garantiza obedecerlo.**
- 19 de 29 investigaciones con >60 s (más llamadas por investigación → más esperas por límite de pedidos).

## Fase 9 — detalle (2026-12-17)

- `09_metrics` (8 celdas en el export: `%run` + 4 `%sql` + Python) `SUCCESS` 72 s. Las tablas `%sql` no aparecen en el export del job; se verificaron con `tools/verificacion/v09_metricas.py` (mismas consultas, sin `%sql`, como se pegan en el dashboard). Evidencia: `docs/evidencia/fase9_metricas.json`, `fase9_09_metrics_salida.txt`.
- Resultados: `consumo_por_dia` → 1 día, 12 incidentes, 16,8 s promedio (mediana 6,7 s), 3,1 herramientas, 42.069 tokens, 100 % con propuesta. `propuestas_por_estado` → 12 filas: 3 APPLIED, 1 ACKNOWLEDGED, 1 REJECTED, 7 PENDING_APPROVAL. `tiempo_revision` → 5,2–8,1 min (**artificial**: son las aprobaciones de la verificación de la Fase 7, hechas por script minutos después). `evaluaciones` → todo el historial (baseline, agente, candidatos, neutros, reforzado).
- Solo `07a` escribe en `ops_agent_audit` (las evaluaciones usan `dry_run`): el costo por incidente sale de 12 investigaciones **sin** refuerzo. 3.030 tokens de entrada y 475 de salida en promedio → 0,00035 USD (Free Edition: costo real 0).
- **Precios** (databricks.com/product/pricing/foundation-model-serving, consultada hoy): GPT-OSS-20B 1,000 DBU por 1M de entrada y 4,286 por 1M de salida; Llama 3.3 70B 7,143 y 21,429; 0,07 USD/DBU en la región base. Llama cuesta ~7× por token de entrada.
- **Dashboard y Genie: REQUIERE UI.** No se creó desde la sesión (la guía lo plantea como práctica de interfaz). Las 4 consultas están verificadas: Nahuel tiene que crear el dashboard siguiendo la guía y contar si los nombres de los botones coinciden.

## Fase 10 — detalle (2026-12-17)

- **Cómo se creó:** con el SDK (`tools/crear_job.py`), no con clics. Es lo mismo que los pasos 10.1.1–10.1.6: 3 tareas notebook en serverless (`run_pipeline_batches` → `investigate_failures` → `eval_gate`), aviso por correo `on_failure` al usuario actual (el correo no queda escrito en el repo) y `max_concurrent_runs=1`. Job id en el workspace: `285645930629542` (creado por mí; borrar en la Fase E si Nahuel lo aprueba).
- **Cambio en `08_eval` (widgets → "Job parameters"):** `GATE` (0.80), `PASO` (1 = los 28 casos) y `COMPARAR_MODELOS` ("si" a mano; el Job usa "no" por defecto). Por qué: (1) probar la compuerta pasando `GATE=1.01` al ejecutar, sin editar el notebook, así no hay riesgo de olvidarse de volverlo a 0.80; (2) la comparación de modelos es análisis, no compuerta, y costaría ~170 mil tokens en cada corrida; (3) `PASO` permite pruebas baratas.
- **Corrida 1 (normal, `PASO=4`):** `SUCCESS` en 1.191 s. `run_pipeline_batches` 684 s (`SUCCESS: 6 | FAILED: 28`). `investigate_failures` 177 s: "16 lotes fallados sin propuesta", investigó 6 (LIMITE), las 6 correctas, incluido `B-20261126-lat` → ESCALATE. `eval_gate` 321 s: 7 casos, causa 1,0 / acción 1,0, `GATE OK`, sale con `dbutils.notebook.exit` antes de los candidatos. En el export, las celdas posteriores al `exit` figuran como "error": es la forma en que se ven las celdas no ejecutadas; la tarea queda `SUCCESS`.
- **Corrida 2 (`GATE=1.01`, `PASO=7`):** Job `FAILED` (la API dice `INTERNAL_ERROR/FAILED`), 1.548 s. Pipeline y agente en verde (el agente investigó otros 6: 6/6 correctos, incluidos 2 `missing_file` y un `late_data`). `eval_gate` en rojo: `AssertionError: GATE FALLÓ: causa correcta = 1.0`. **La compuerta bloquea.**
- **Hallazgo: la compuerta corrió dos veces** (intento 0 y 1). La guía no lo menciona. Los `max_retries` estaban vacíos; la documentación de Databricks dice que en serverless los reintentos están "auto-optimizados" por defecto. Para una compuerta eso solo duplica tokens: el resultado no cambia. **Arreglo:** `disable_auto_optimization=True` en `investigate_failures` y `eval_gate` (en la UI: desactivar la auto-optimización/reintentos de la tarea; **REQUIERE UI** para confirmar el nombre exacto del control). Verificado con solo la tarea `eval_gate` (`only=["eval_gate"]`, `GATE=1.01`, `PASO=14`): falla en 177 s con **un** intento.
- **Correo de aviso:** configurado; si llegó: **REQUIERE UI** (Nahuel tiene que mirar su casilla: debería haber 2 avisos de falla del Job `andes_incident_agent`).
- **Efecto secundario a contar en la guía:** `03b_run_all` re-procesa los 34 lotes desde cero en cada corrida, así que los arreglos aprobados en la Fase 7 (silver con 1000 filas, etc.) se pisan. Las propuestas siguen `APPLIED`. En la guía ya figura "en producción procesaría solo los nuevos"; hay que avisar que también deshace los arreglos de la demo.
- **10.3 Git folder:** REQUIERE UI (token de GitHub de Nahuel; no lo puedo ni debo manejar). **10.4 Acciones de GitHub:** NO PROBADO (opcional; pide el trial de Azure).
- Propuestas totales ahora: 24 (12 de la Fase 7 + 12 del Job).

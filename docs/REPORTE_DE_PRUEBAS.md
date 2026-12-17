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

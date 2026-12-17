# Estado del proyecto

Rama de trabajo: `claude/clever-wozniak-rmfcaq` (asignada por la sesión web; equivale a `guia-probada`). La sesión anterior trabajó en `claude/cool-ptolemy-34du2e`; de ahí se trajeron `docs/` y `CLAUDE.md`.
Catálogo/esquema de prueba: `workspace.andes_incident_test` (**creado** 2026-12-17; contiene la tabla de humo `_humo`, creada por mí).
Carpeta del workspace: `/Workspace/Users/<TU_CORREO>/andes-incident-agent-test/` (**creada**; contiene el notebook `00_humo`).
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
| 0 | EN PAUSA (429) | 2026-12-17 | < 100 tokens hoy en la fase | Ver "Fase 0 — detalle". `00a` original reproduce el `ImportError` de `openai`. La medición de modelos frenó por límite de pedidos por segundo (429 QPS), no por cuota diaria. Esperando OK de Nahuel para reintentar con pausas. |
| 1 | PENDIENTE | | | |
| 2 | PENDIENTE | | | |
| 3 | PENDIENTE | | | |
| 4 | PENDIENTE | | | |
| 5 | PENDIENTE | | | |
| 6 | PENDIENTE | | | |
| 7 | PENDIENTE | | | |
| 8 | PENDIENTE | | | |
| 9 | PENDIENTE | | | |
| 10 | PENDIENTE | | | |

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

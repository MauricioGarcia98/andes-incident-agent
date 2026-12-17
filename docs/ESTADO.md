# Estado del proyecto

Rama de trabajo: `claude/cool-ptolemy-34du2e` (la que asignó la sesión web; equivale a `guia-probada`).
Catálogo/esquema de prueba: `workspace.andes_incident_test` (propuesto, **todavía no creado**).
Carpeta del workspace: `/Workspace/Users/<TU_CORREO>/andes-incident-agent-test/` (todavía no creada).
Método de ejecución de notebooks: **sin definir** (bloqueado por el token, ver Fase A).

| Fase | Estado | Fecha | Consumo | Notas |
|---|---|---|---|---|
| A (acceso y humo) | BLOQUEADO | 2026-12-17 | 0 tokens LLM | El token autentica (`current_user.me` OK) pero tiene *scopes* limitados: falla `unity-catalog`, `model-serving`, `workspace`, `jobs`, `sql`, `mlflow`. Hay que generar un token **sin scopes**. |
| B (preparar material) | BLOQUEADO | 2026-12-17 | — | Falta `docs/original/Proyecto_DE3_Agente_Incidentes_v2.md` en el repo (el Anexo E con los notebooks está ahí). |
| 0 | PENDIENTE | | | |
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

# Cambios respecto a la guía v2 y a las guías de acceso

Cada fila: qué decía la guía, qué pasó en la realidad, cómo se corrigió.

| # | Documento / fase | Qué decía | Qué pasó | Corrección |
|---|---|---|---|---|
| 1 | Guía web, paso 2.7 | "Si pide scopes, dejalos vacíos." | Un token con scopes autentica (`current_user.me` responde) pero falla en todo lo demás con `PermissionDenied: ... does not have required scopes: <scope>`. El síntoma engaña: parece que el acceso funciona. | Agregar a la guía: la prueba de humo tiene que incluir **una llamada a Unity Catalog** (`catalogs.list()`), no solo "quién soy". Si aparece `required scopes`, regenerar el token sin scopes. |
| 2 | Guía web, paso 3 / Paso 5 | Asume que puede haber CLI. | En la sesión web no hay CLI `databricks`; el SDK de Python sí está. | Todas las pruebas se hacen con `databricks-sdk`. |
| 3 | PROMPT_INICIAL, Fase A | Rama `guia-probada`. | La sesión web obliga a una rama asignada (`claude/...`). | Se trabaja en la rama asignada (CLAUDE.md lo permite). |
| 4 | Guía web, paso 2.7 | "Si pide scopes, dejalos vacíos." | La interfaz actual (dic-2026) **no deja generar** un token sin scopes: muestra "Se deben seleccionar los alcances de los tokens de acceso" y el botón Generar queda deshabilitado. | En **Alcance → Otras API → Añadir alcance**, elegir `all-apis`. Si no aparece, agregar uno por uno: `unity-catalog`, `model-serving`, `workspace`, `jobs`, `sql`, `mlflow` (y `files` si está, para Volumes). |
| 5 | Guía web, Paso 5 | Ejecutar un notebook en serverless (sin decir cómo). | Funciona con el SDK: `workspace.import_` + `jobs.submit` con `notebook_task` y **sin** `new_cluster`/`existing_cluster_id` → corre en serverless (33 s, `SUCCESS`). No hace falta CLI ni bundles. | Método único documentado en `docs/ESTADO.md`. |
| 6 | Fase 0, `00a_modelos` celda 2 | `client = w.serving_endpoints.get_open_ai_client()` sin instalar nada. | En job serverless: `ImportError: Open AI is not installed` (falta el paquete `openai`). | Celda inicial `%pip install openai` (+ reinicio de Python). Cliente definitivo: a decidir con la medición. |
| 7 | Guía web, Paso 3 (variables del entorno) | Pegar la URL del workspace como `DATABRICKS_HOST`. | Si se pega la URL del navegador queda `.../?o=<id>`. El SDK lo tolera, pero un cliente `openai` armado con ese host da `404`. | En la guía: pegar solo `https://<WORKSPACE_URL>` sin `/?o=...`. En código, usar `WorkspaceClient().config.host`. |
| 8 | B2 / Fase 0 / Fase 8 | No menciona límites por segundo; solo cuota diaria. | Free Edition devolvió `429 REQUEST_LIMIT_EXCEEDED ... workspace QPS rate limit` tras 3 llamadas seguidas a `gpt-oss-20b`. | Pendiente: pausas entre llamadas y manejo explícito del 429 en el agente y la evaluación. |

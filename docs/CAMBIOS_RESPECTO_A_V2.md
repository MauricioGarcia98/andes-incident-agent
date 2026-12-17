# Cambios respecto a la guía v2 y a las guías de acceso

Cada fila: qué decía la guía, qué pasó en la realidad, cómo se corrigió.

| # | Documento / fase | Qué decía | Qué pasó | Corrección |
|---|---|---|---|---|
| 1 | Guía web, paso 2.7 | "Si pide scopes, dejalos vacíos." | Un token con scopes autentica (`current_user.me` responde) pero falla en todo lo demás con `PermissionDenied: ... does not have required scopes: <scope>`. El síntoma engaña: parece que el acceso funciona. | Agregar a la guía: la prueba de humo tiene que incluir **una llamada a Unity Catalog** (`catalogs.list()`), no solo "quién soy". Si aparece `required scopes`, regenerar el token sin scopes. |
| 2 | Guía web, paso 3 / Paso 5 | Asume que puede haber CLI. | En la sesión web no hay CLI `databricks`; el SDK de Python sí está. | Todas las pruebas se hacen con `databricks-sdk`. |
| 3 | PROMPT_INICIAL, Fase A | Rama `guia-probada`. | La sesión web obliga a una rama asignada (`claude/...`). | Se trabaja en la rama asignada (CLAUDE.md lo permite). |

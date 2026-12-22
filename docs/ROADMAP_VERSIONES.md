# Hoja de ruta: versiones 1.0, 2.0 y 3.0 del agente de incidentes

**Fecha:** 2026-12-18
**Decisiones de Nahuel** (chat del 2026-12-18):
- v2 con **Postgres real en Neon + API simulada** dentro de Databricks.
- **Una guía por versión.**
- v3 con los cuatro focos: ingeniería profesional, producto visible, robustez del agente y datos de nivel empresa.

Regla para las tres versiones: las mismas de `CLAUDE.md`. Todo resultado sale de una corrida real; lo que no se pueda probar queda marcado `NO PROBADO` o `REQUIERE UI`.

---

## La idea en una tabla

| Versión | Pregunta que responde | Fuente de datos | Guía | Estado |
|---|---|---|---|---|
| **1.0** | ¿Puede un agente diagnosticar fallas de un pipeline y proponer arreglos con aprobación humana? | Archivos CSV sintéticos en un volumen | `PASO_A_PASO_v1.md` (Fases 0–10) | **Probada** (2026-12-17) |
| **2.0** | ¿Y si los datos vienen de sistemas que se caen, limitan, cambian y borran? | Postgres real (Neon) + API simulada con fallas provocables | `PASO_A_PASO_v2.md` (Fases 11–16) | **Probada** (2026-12-18) |
| **3.0** | ¿Cómo se ve esto como un producto que un equipo puede operar, desplegar y confiar? | La misma de la v2 | `PASO_A_PASO_v3.md` (Fases 17–23) | **Probada** (2026-12-19; prod e identidad técnica incluidos; falta solo el deploy desde CI, que necesita secretos en GitHub) |

Cada guía empieza donde termina la anterior. La v1 no se rehace: se reutiliza.

---

## Versión 2.0: fuentes reales

**Base:** la extensión `docs/original/Proyecto_DE3_Fuentes_Reales.md`, con los arreglos de `docs/COMPARACION_EXTENSION_FUENTES_REALES.md`.

### Qué cambia respecto de la extensión original

| Tema | Extensión original | v2.0 (decidido) | Por qué |
|---|---|---|---|
| Base de datos | Neon, cargada desde tu PC | Neon, cargada **desde un notebook** (`psycopg`) | Medimos que serverless llega a Neon y al puerto 5432 |
| API | FastAPI desplegada en un hosting gratuito | **Clase Python `FuenteAPI`** dentro de Databricks, que lee de Neon y simula paginación, token, 500, 429, 401, página corta y timeout | Mismo comportamiento para el recolector, sin desplegar ni mantener un servidor. El código FastAPI de la extensión queda como apéndice opcional |
| Recolector | Script en tu PC (modo puente) | Notebook (modo directo) | Ya no hace falta subir JSON a mano |
| Credenciales | `.env` + Databricks Secrets por CLI | Databricks Secrets (scope `andes`), creado por SDK | Hay que confirmar que Free Edition deja crear un scope; si no deja, se documenta la alternativa |
| Ids de evaluación | `F1-down`… | Ids neutros | Lección de la Fase 8b |
| Herramientas nuevas | Faltan en `funcs` | Agregadas | Bug 3.1 de la comparación |
| Reglas nuevas | Solo en el prompt | Prompt, y después refuerzo en código, medido antes y después | Lección de la 8 → 8c |
| Orden | Fase 15 antes que la 16 | Reconciliación antes de evaluar `hard_delete` | Hueco 4.2 |
| Job | Sin cambios | Tarea de ingesta + `07a` que también mira `ops_ingestion_runs` | Hueco 4.1 |

### Fases

| Fase | Contenido | Qué se mide |
|---|---|---|
| 11 | Proyecto Neon, esquema `customers`/`orders`/`order_items`, poblado y mutador (desde notebook) | Conteos, idempotencia de `poblar()`, efecto del mutador |
| 12 | `FuenteAPI` simulada con modos de falla | Cada modo devuelve lo esperado |
| 13 | Recolector robusto + `11_ingest_api` (Bronze crudo, `ops_ingestion_runs`) | Tiempos y reintentos por modo (500×2, 500×10, 429×3, 401, página corta) |
| 14 | Incremental con watermark + `MERGE` | Idempotencia (mismo total dos veces), solo suben las altas, el watermark no retrocede |
| 15 | Reconciliación + contrato de datos (era la 16) | `OK`, `EXTRA_EN_LAGO` tras borrado físico |
| 16 | Agente ampliado (herramientas, runbooks, reglas) + evaluación con ids neutros, sin y con refuerzo | Causa y acción por caso, varias corridas, tokens |

**Consumo estimado:** entre 150 y 300 mil tokens de modelo, sobre todo en la Fase 16. Neon gratuito no tiene costo.

**Pasos que hacés vos (REQUIERE UI):** crear la cuenta de Neon si no la tenés. Tengo un conector de Neon, así que el proyecto lo podría crear yo si me autorizás.

---

## Versión 3.0: proyecto definitivo

Cuatro pilares, cada uno con una fase propia y un criterio de "terminado" que se pueda comprobar.

### Pilar A: ingeniería profesional

| Fase | Qué | Terminado cuando… | Riesgo en Free Edition |
|---|---|---|---|
| 17 | **Declarative Automation Bundles** (`databricks.yml`): notebooks, Job y tablas desplegados por código, con entornos `dev` y `prod` (dos esquemas) | `bundle deploy` desde cero recrea todo | La CLI no está instalada en esta sesión: hay que instalarla. Los bundles funcionan con serverless |
| 18 | **Tests con pytest** de la lógica pura (validador de SQL, baseline, reintentos del recolector, watermark), separada de los notebooks en un paquete `src/` | `pytest` en verde, localmente y en CI | Ninguno: corre sin Databricks |
| 18b | **CI en GitHub Actions**: tests en cada push; en cada PR a `main`, despliegue en `dev` + compuerta de evaluación (`PASO=4`) | Un PR que empeora el agente queda en rojo | **REQUIERE UI**: cargar el token de Databricks como secreto del repo en GitHub. Hay que medir el costo por PR |

### Pilar B: datos de nivel empresa

| Fase | Qué | Terminado cuando… | Riesgo |
|---|---|---|---|
| 19 | **Lakeflow Declarative Pipelines**: Bronze → Silver → Gold, con los controles de calidad como `expectations` | El pipeline reproduce los resultados de la v1/v2 (mismos lotes en FAIL) | Hay que verificar los límites de Free Edition. Las tablas `ops_*` que lee el agente tienen que seguir existiendo, o adaptar las herramientas |
| 20 | **CDC y SCD tipo 2** con `AUTO CDC` (clientes con historial) | Un cambio de ciudad deja dos versiones con fechas de vigencia | — |
| 21 | **Contrato de datos en código**: un YAML que genera las `expectations` y el control de esquema | Romper el contrato (cambio de tipo) se detecta, y además cierra el hueco 4.3 | — |

### Pilar C: robustez del agente

| Fase | Qué | Terminado cuando… | Riesgo |
|---|---|---|---|
| 22a | **Identidad con permisos mínimos**: el agente consulta con un service principal que solo puede leer las tablas permitidas | Una consulta a `ops_scenarios` falla por permisos, no por la regex ni el plan | **Sin verificar** que Free Edition permita service principals. Si no, se documenta como diseño |
| 22b | **Evaluación seria**: más casos (fallas combinadas, ruido), 3 corridas por caso, informe de rango y desvío, prompts versionados en MLflow | Tabla con media ± rango por versión de prompt | Tokens: unas 3 veces la v2 |
| 22c | **Monitoreo en el tiempo**: tabla diaria de calidad y costo + alerta SQL si cae la precisión o sube el costo | La alerta salta en una prueba provocada | Recibir el correo de la alerta: **REQUIERE UI** (mirar tu casilla) |

### Pilar D: producto visible

| Fase | Qué | Terminado cuando… | Riesgo |
|---|---|---|---|
| 23a | **Dashboard** (AI/BI) creado por API: incidentes, precisión, costo y tiempos | Publicado y con datos reales | Se crea por API; los pasos de la interfaz quedan en la guía para que los repitas |
| 23b | **Genie** sobre las tablas `ops_*` | Responde 5 preguntas de prueba correctamente (medido) | Se crea por API |
| 23c | **Databricks App** de aprobación: lista de propuestas, evidencia, botón aprobar/rechazar que llama a la misma lógica que `07b` | Aprobar desde la App aplica la acción y queda auditado | Hay que verificar el límite de Apps en Free Edition (hoy tenés 0 creadas) |
| 23d | README final, video corto, post | — | — |

### Lo que la v3 deja afuera a propósito

- Multi-nube, streaming en tiempo real y modelos propios entrenados: agregan complejidad sin agregar una historia nueva.
- Si en el camino se confirma que algo no se puede hacer en Free Edition (service principals, CI con despliegue), queda documentado como diseño y no se simula.

**Consumo estimado v3:** muy dependiente de 22b y de la CI. Primera aproximación: 0,5 a 1 millón de tokens en total. Se mide fase por fase y se reporta antes de cada corrida costosa.

---

## Orden de trabajo

1. **v2, Fases 11 a 16**, en una guía nueva, probada como la v1.
2. **v3 en el orden de los pilares A → B → C → D.** Primero la base de ingeniería, para que el resto ya se despliegue con bundles y quede cubierto por la CI.
3. Al terminar cada fase: commit, push y fila en `docs/ESTADO.md`.

## Lo que solo podés hacer vos

| Cuándo | Qué |
|---|---|
| v2, Fase 11 | Autorizar que cree un proyecto en tu cuenta de Neon (o crearlo vos y cargar la cadena de conexión como secreto en el formulario del entorno; nunca en el chat) |
| v3, Fase 18b | Cargar el token de Databricks como secreto del repositorio en GitHub |
| v3, Fases 22c y 10.3 | Mirar tu correo y contarme si llegó el aviso |
| v3, Fase 23 | Abrir el dashboard, Genie y la App y contarme si se ven bien |

# Diario de decisiones — cómo se probó (y se arregló) el agente de incidentes

Este documento cuenta **la historia real** de llevar una guía escrita sin acceso a Databricks a algo que funciona en Databricks Free Edition. No es el tutorial (eso es `PASO_A_PASO_v1.md`); es el **por qué** detrás de cada cambio.

Cada entrada sigue el mismo formato:

- **Contexto:** qué estábamos intentando hacer.
- **Qué pasó:** el resultado real, con el error exacto si lo hubo.
- **Cómo lo investigué:** los pasos para llegar a la causa (esto es lo que más se aprende).
- **Opciones:** qué otras salidas había.
- **Decisión y por qué.**
- **Qué aprendí / para contar:** la idea que te llevás a una entrevista o a un post.

Todos los números salen de corridas reales (ver `docs/evidencia/` y `docs/REPORTE_DE_PRUEBAS.md`). Cuando algo depende de un modelo de lenguaje, se dice cuántas veces se midió.

---

## Parte 1 — Acceso y forma de trabajar

### D1. El token "funcionaba" pero no servía para nada

- **Contexto:** primera prueba de acceso a Databricks desde la sesión de Claude Code en la web.
- **Qué pasó:** `current_user.me()` respondió bien, así que parecía que el acceso estaba listo. Pero **todas** las demás llamadas fallaron con `PermissionDenied: Provided access token does not have required scopes: unity-catalog` (y lo mismo con `model-serving`, `workspace`, `jobs`, `sql`, `mlflow`).
- **Cómo lo investigué:** en lugar de probar una sola llamada, armé una prueba de humo con 7 llamadas a APIs distintas. Así se vio el patrón: "quién soy" anda, todo lo demás no. El mensaje de error nombraba el *scope* que faltaba.
- **Opciones:** (a) generar un token sin scopes, como decía la guía; (b) generar uno con los scopes necesarios uno por uno; (c) uno con `all-apis`.
- **Decisión:** la interfaz actual **no deja** generar un token sin scopes (el botón queda deshabilitado), así que la guía estaba desactualizada. Se generó uno con `all-apis`.
- **Qué aprendí:** una prueba de humo que solo pregunta "¿quién soy?" engaña. **Probá una llamada de cada servicio que vas a usar.**

### D2. Cómo ejecutar notebooks sin hacer clics

- **Contexto:** la sesión corre en la nube, sin interfaz de Databricks. Necesitaba correr notebooks de forma automática y leer el resultado.
- **Opciones:** (a) CLI de Databricks (no estaba instalado en la sesión); (b) *Asset Bundles* (potente, pero mucha configuración para pruebas sueltas); (c) SDK de Python: subir el notebook (`workspace.import_`) y lanzarlo como *job* de una sola vez (`jobs.submit`).
- **Decisión:** (c). Un `jobs.submit` **sin** cluster corre en serverless. El notebook devuelve un resumen con `dbutils.notebook.exit(...)` y se lee con `jobs.get_run_output`. Primer notebook de humo: `SUCCESS` en 33 s.
- **Detalle que costó descubrir:** la salida de `print` de cada celda no viene en `get_run_output`; hay que exportar la corrida (`jobs.export_run`) y decodificar el modelo del notebook. Eso quedó en `tools/salidas_corrida.py`. Las tablas de `display()` y de `%sql` **no** aparecen en esa exportación, así que las verificaciones se hacen con notebooks aparte que devuelven JSON.
- **Para contar:** "armé un ejecutor de notebooks por API para poder probar todo de punta a punta sin interfaz".

### D3. Un `404` en todos los modelos, con un host que "andaba"

- **Contexto:** medir modelos desde la sesión con el cliente `openai`.
- **Qué pasó:** `NotFoundError: Error code: 404` en **todos** los endpoints, incluso los que sabíamos que existían.
- **Cómo lo investigué:** si falla todo igual, el problema no es el modelo sino la dirección. Comparé (sin imprimir el valor) la forma de `DATABRICKS_HOST` contra el host que usa el SDK: el de la variable tenía 72 caracteres, un `?` y terminaba en `/?o=<id>` (la URL copiada del navegador); el del SDK, 46. El SDK limpia eso solo; el cliente `openai` armado a mano, no.
- **Decisión:** tomar el host de `WorkspaceClient().config.host`.
- **Qué aprendí:** cuando *todo* falla igual, sospechá de lo que todas las llamadas tienen en común.

### D4. El primer `429`: límite por segundo, no cuota diaria

- **Qué pasó:** después de 3 llamadas seguidas (en ~1,5 s) a `gpt-oss-20b`: `429 REQUEST_LIMIT_EXCEEDED: Exceeded workspace QPS rate limit`.
- **Cómo lo investigué:** el mensaje dice **QPS** (consultas por segundo), no cuota diaria. Paré (regla del proyecto) y pregunté.
- **Decisión:** pausa fija de 4 s entre llamadas; ante un 429, esperar 30 s **una** vez y, si vuelve, saltear ese modelo. Con eso, 0 errores en ~50 llamadas.
- **Consecuencia que apareció más tarde (D14):** el agente hace varias llamadas seguidas y algunas quedaban esperando ~60 s.
- **Para contar:** Free Edition limita la velocidad, no solo el volumen; un agente tiene que estar diseñado para eso.

---

## Parte 2 — Instalar lo que falta en serverless

### D5. El cliente de modelos: tres intentos y un cuarto que funcionó

- **Contexto:** la guía crea el cliente con `w.serving_endpoints.get_open_ai_client()`, que necesita el paquete `openai`.
- **Qué pasó, en orden:**
  1. Sin instalar nada (guía original): `ImportError: Open AI is not installed`. Nahuel ya lo había visto a mano y lo arregló con `%pip install openai`.
  2. `%pip install openai databricks-openai` + reinicio: el job quedó **colgado 25 min**. Cancelado.
  3. Lo mismo, con solo 2 llamadas de prueba: colgado >10 min. Eso descartó al modelo como culpable: el problema estaba en la instalación o en `DatabricksOpenAI()`.
  4. Solo `%pip install openai` + reinicio: `ModuleNotFoundError: No module named 'httpx'`.
  5. `%pip install openai httpx` + reinicio: `SUCCESS` en 42 s.
- **Cómo lo investigué:** achicando el problema. Cada intento sacaba una pieza (primero el modelo, después el paquete extra) hasta aislar la que fallaba. Un notebook mínimo de diagnóstico vale más que uno grande que se cuelga sin decir dónde.
- **¿Por qué a Nahuel le alcanzó con `openai` y a mí no?** El notebook interactivo y el job serverless **no arrancan con el mismo entorno**. Medí el del job: Python 3.11.10, `databricks-sdk` 0.40.0, sin `mlflow` (solo `mlflow-skinny` 2.11.4), sin `httpx`.
- **Opciones:** (a) `openai` + `httpx` con `get_open_ai_client()`; (b) `DatabricksOpenAI` (la recomendación oficial nueva), descartada porque colgó dos veces; (c) el cliente de MLflow, que ya viene instalado: no hay que instalar nada, pero cambia el código y es menos estándar fuera de Databricks; (d) `pip install databricks-sdk[openai]`, como sugiere el error: descartada porque reinstala un paquete base del entorno.
- **Decisión:** (a), elegida por Nahuel: mantiene el estilo OpenAI, el más usado en la industria.
- **Qué aprendí:** "funciona en mi notebook" no es "funciona en un job". **Probá en el mismo tipo de cómputo en el que va a correr.**

### D6. Instalar dentro de un `%run` sin borrar lo anterior

- **Contexto:** todos los notebooks empiezan con `%run ./00_config`, que crea el cliente. Así que la instalación tenía que vivir ahí.
- **Qué pasó:**
  1. `%pip install` sin reinicio: falla con `cannot import name 'Sentinel' from 'typing_extensions'`. Instalar `openai` actualiza `pydantic`, que choca con la versión vieja de `typing_extensions` **ya cargada en memoria**. Hace falta reiniciar Python.
  2. Con reinicio: funciona. Pero al mirar los notebooks vi que se encadenan: `08_eval` corre `00_config`, `03_pipeline`, `05_tools` y `06_agent`, y cada uno vuelve a correr `00_config`. Un reinicio en cada `%run` **borraría** lo definido por los anteriores.
- **Decisión:** instalar y reiniciar **solo si falta algo** (se revisa con `importlib.metadata`). La primera vez instala y reinicia; las siguientes no hace nada. Lo probé con un `%run` doble: una variable y una función definidas en el medio sobrevivieron. Después se sumó `mlflow>=3` a la misma condición (D13).
- **Por qué `subprocess` y no `%pip`:** `%pip` es un comando "mágico" y no se puede poner dentro de un `if`.
- **Qué aprendí:** un problema que todavía no ocurrió pero que se ve venir leyendo el código es más barato de arreglar antes.

---

## Parte 3 — Los modelos de IA: por qué cada uno

### D7. Modelo de embeddings: `databricks-qwen3-embedding-0-6b`

- **Contexto:** los runbooks se buscan por significado. Están en **español**, y la guía advertía que `gte-large-en` es solo inglés.
- **Cómo lo medí:** 5 consultas en español contra los 9 runbooks, viendo si el correcto sale primero (y con cuánta distancia del segundo).
- **Resultado:**

| Modelo | Dimensión | Aciertos | Falló en |
|---|---|---|---|
| `gte-large-en` | 1024 | 4/5 | "cambiaron los nombres de las columnas" → RB-05 |
| `bge-large-en` | 1024 | 4/5 | "llegaron menos filas que siempre" → RB-08 |
| `qwen3-embedding-0-6b` | 1024 | **5/5** | — |

- **Decisión:** `qwen3-embedding-0-6b`: es el único con 5/5 y es multilingüe. Los dos ejemplos de la guía (`order_id repetidos` → RB-02, `archivo no encontrado` → RB-09) los aciertan los tres, así que la prueba de la guía no alcanzaba para elegir.
- **Para contar:** "la prueba del tutorial no distinguía los modelos; agregué consultas más difíciles y ahí apareció la diferencia".

### D8. Modelo de chat: de 7 candidatos a `gpt-oss-20b`

**Paso 1 — ¿quién puede ser un agente?** (Fase 0, 7 modelos, 1 corrida por prueba)

| Modelo | Acepta herramientas | Forzar una herramienta | Con `max_tokens` bajo | Tokens por llamada con herramientas |
|---|---|---|---|---|
| `gpt-oss-20b` | sí | sí | **respuesta vacía** (razona antes) | ~180–260 |
| `gpt-oss-120b` | sí | sí | respuesta vacía | ~190–260 |
| `llama-3-3-70b` | sí | sí | OK | **~650–870** |
| `llama-4-maverick` | sí | sí | OK | ~335–515 |
| `qwen3-next-80b` | sí | **falla (400)** | OK | ~170–320 |
| `qwen35-122b` | sí | sí | razonamiento cortado; **`content` como lista** | ~330–500 |
| `gemma-3-12b` | sí | sí | OK | ~440–660 |

Los 7 sirven en teoría. Elegimos 3 candidatos con perfiles distintos: el barato y rápido (`gpt-oss-20b`), el "clásico estable" que recomendaba la guía (`llama-3-3-70b`) y el más rápido y con menos tokens (`qwen3-next-80b`). `qwen35-122b` quedó afuera porque devuelve el texto en un formato que el código del agente descarta.

**Paso 2 — ¿quién investiga bien?** (Fase 6, mismos 3 lotes, 1 corrida cada uno)

| Modelo | Aciertos | Tokens por investigación |
|---|---|---|
| `gpt-oss-20b` | 3/3 | 3.410–6.710 |
| `llama-3-3-70b` | 3/3 | ~8.740 |
| `qwen3-next-80b` | **0/3** | ~9.300–9.600 |

**Paso 3 — ¿por qué falló qwen3?** Leyendo las trazas de MLflow (no alcanza con mirar el resultado final): qwen3 **investigó bien**. Usó las 4 herramientas, hizo una consulta SQL que encontró ids repetidos y escribió una evidencia correcta. Pero en el último paso, en vez de *pedir* la herramienta `propose_fix`, la **escribió como texto**: `propose_fix(batch_id="B-20261112-dup", root_cause="duplicates", ...)`. El agente le recordó una vez, qwen3 repitió el texto y el agente terminó sin propuesta. Es coherente con la Fase 0, donde qwen3 también falló cuando se le forzó una herramienta.

- **Arreglo posible (no aplicado):** en el recordatorio, mandar `tool_choice="required"`, que qwen3 sí aceptó en la Fase 0.
- **Decisión (de Nahuel):** `gpt-oss-20b`. Acierta igual que Llama gastando la mitad de tokens, y eso importa con una cuota diaria.
- **Limitaciones honestas:** 3 lotes por modelo es poco, y los lotes tenían nombres que delatan la falla (D10). La medición de verdad es la de la Fase 8.
- **Para contar:** "el modelo 'que falló' en realidad razonaba bien; fallaba en el *formato* de la llamada. Lo vi en las trazas, no en la métrica".

### D9. Lo que mostró usar `gpt-oss-20b` en serio (Fase 7, 12 investigaciones)

- Causa raíz: **12/12**. Acción: **10/12**. Los dos errores fueron en `late_data`: una vez propuso cuarentena y otra reenvío, cuando lo correcto es escalar a una persona.
- **Por qué:** gpt-oss-20b llamó a `search_runbooks` en **1 de 12** investigaciones, aunque el prompt lo pide. El runbook RB-04 es justamente el que dice "no cargar automáticamente, escalar". Sin leerlo, el modelo eligió una acción "razonable" pero equivocada.
- **Decisión (de Nahuel):** evaluar primero **tal cual** (Fase 8) para tener el número real del diseño original, y recién después reforzar y medir la mejora.

---

## Parte 4 — El pipeline y los datos

### D10. "¿Los datos están hechos para que pasen las pruebas?" (pregunta de Nahuel)

- **Contexto:** la Fase 2 genera 30 lotes reproducibles. Nahuel preguntó si cambiar la semilla probaría que el sistema no está hecho a medida.
- **Análisis:** cambiar solo la semilla **prueba poco**. La semilla cambia *qué* filas se rompen, pero las tasas son fijas (8 % de duplicados, 3 % de nulos, 10 % de `N/A`, 40 filas, −5 días). Además apareció un problema más serio: los ids **delatan la respuesta** (`B-20261112-dup`, `-nul`, `-bad`...). El agente recibe el id, así que un modelo podría "acertar" leyendo el nombre.
- **Decisión:** un conjunto de robustez nuevo (`notebooks/03c_robustez.py`) con 21 lotes:
  - intensidades distintas a la guía (2 % y 15 % de duplicados, 3 y 10 días de atraso, etc.);
  - casos **en el borde** que **no** deben frenarse (0,5 % de duplicados con umbral 1 %, nulos justo en el umbral, etc.);
  - esquemas rotos de otras formas;
  - dos fallas a la vez;
  - ids **neutros** (`R-20261215-05`).
  Sus respuestas viven en una tabla aparte y, al terminar, se borran sus filas de las tablas del pipeline para no mezclarlas con las del agente.
- **Resultado:** 20/21 a la primera, y el que falló era un bug real (D11).
- **Para contar:** "probé el sistema con datos que no diseñé para que pasen, incluidos casos en el borde que *no* deben disparar alertas".

### D11. Bug: una columna de más rompía la ingesta

- **Qué pasó:** un CSV con las 5 columnas esperadas **más** `channel` falló en `ingest_bronze` con `AnalysisException: [DELTA_METADATA_MISMATCH]`.
- **Por qué:** el control de esquema de la guía solo buscaba columnas **faltantes**. Una sobrante pasaba el control y rompía la escritura en Delta. La guía decía que ese control "evita" ese error: era falso para este caso. Además, el agente habría visto un error técnico genérico, no un "cambio de esquema".
- **Opciones:** (A) tolerar: guardar solo las columnas esperadas y registrar un aviso; (B) rechazar: tratarla como cambio de esquema y pedir reenvío.
- **Decisión (de Nahuel):** A, que es lo habitual en la práctica: que la fuente agregue un campo no debería parar la carga. Queda un `WARN` en `ops_dq_results` con `Columnas extra ignoradas: ['channel']`. Robustez: **21/21**, sin cambios en los 30 lotes originales.

### D12. Por qué el pipeline (Fases 2–4) funcionó a la primera

No todo falló, y también hay que entender por qué. El generador, el pipeline y los runbooks son código **determinista** (sin modelo de lenguaje), con operaciones estándar de Spark y Delta (`saveAsTable`, `DELETE`, `try_cast`), y su lógica ya se había probado en local. Lo que la prueba local **no** podía cubrir (serverless, Unity Catalog, volúmenes, SQL en modo ANSI) resultó compatible: `try_cast` evita el error de conversión que el modo ANSI de serverless daría con un `cast` común. Verificado:
- 6 lotes OK y 24 fallidos;
- cada falla frena con **su** control;
- idempotencia comprobada (re-procesar da los mismos conteos);
- reproducibilidad comprobada (mismos md5 en los 30 archivos).

---

## Parte 5 — Seguridad del agente

### D13. MLflow 3 para las trazas

- **Qué pasó:** `06_agent` usa `@mlflow.trace`, que no existe en el `mlflow-skinny` 2.11 del job.
- **Decisión:** sumar `mlflow>=3` a la instalación condicional (se instaló la 3.18.2). Las trazas se guardan en un experimento con el nombre del notebook, dentro de la carpeta del usuario. Esas trazas son las que permitieron entender D8 y D14.

### D14. Las investigaciones de 64 segundos

- **Qué pasó:** 6 de 11 investigaciones tardaron ~64 s en vez de 4–10 s.
- **Cómo lo investigué:** en las trazas de MLflow, en cada caso **una sola** llamada al modelo tardaba 60–71 s y todas las demás menos de 1 s. Que sean casi exactamente 60 s apunta a que el cliente de OpenAI esperó lo que le indicó el servidor tras un 429 y reintentó. La traza no muestra el 429, así que queda como **causa probable**.
- **Qué aprendí:** un promedio de tiempo puede mentir. Mirá la distribución, y las trazas.

### D15. El agente podía leer las respuestas correctas

- **Contexto:** `run_readonly_sql` deja al agente hacer consultas, pero solo sobre una lista de tablas. `ops_scenarios` (las respuestas correctas) **no** está en la lista.
- **Qué pasó:** probé formas de escribir la misma consulta. Con el código de la guía, **4 pasaron y devolvieron las respuestas**: `FROM bronze_orders, ops_scenarios` (coma), lo mismo con alias, `` FROM `ops_scenarios` `` (comillas invertidas) y `FROM /* x */ ops_scenarios` (comentario).
- **Por qué:** el control leía el **texto** con una expresión regular y solo tomaba el nombre que sigue a `FROM`/`JOIN`. SQL tiene demasiadas formas de escribir lo mismo para cubrirlas con regex.
- **Opciones:** (a) mejorar la regex (frágil, siempre aparece otro caso); (b) un parser de SQL como `sqlglot` (otra dependencia más); (c) **preguntarle a Spark** qué va a leer: `EXPLAIN` analiza la consulta sin ejecutarla y devuelve el plan con el nombre completo de cada tabla ya resuelto; (d) lo que se haría en producción: que el agente use una identidad con permisos **solo** sobre las tablas permitidas (no se pudo probar en Free Edition sin crear identidades nuevas).
- **Decisión:** (c), como segundo control. Resultado: 14/14 intentos bloqueados (incluido leer un archivo con `read_files` y una tabla de otro catálogo); las consultas legítimas, incluso un `JOIN` entre tablas permitidas, siguen andando.
- **Para contar:** "si el agente pudiera leer las respuestas, la evaluación mediría trampa, no inteligencia. Encontré 4 formas de hacerlo y lo cerré validando el plan de ejecución en vez del texto".

### D16. `review()` no avisaba si te equivocabas

- **Qué pasó:** en la guía, si pegás mal un `proposal_id`, el `UPDATE` no cambia nada **y no avisa**.
- **Decisión:** leer `num_affected_rows` y decir "No se cambió nada: el id no existe o ya no está pendiente". Pensado para la persona que aprueba, que es parte del sistema.

### D17. Una corrida que no lancé

- **Qué pasó:** `07a` corrió dos veces (18:55 y 19:00 UTC); la primera fue probablemente un reintento automático de la herramienta de la sesión.
- **Por qué no hubo daño:** `07a` solo investiga lotes **sin propuesta**. La segunda corrida dijo "18 lotes fallados sin propuesta" y salteó los 6 ya investigados. El diseño idempotente protegió el sistema de un error operativo real.

---

## Parte 6 — Evaluar: ¿el agente es mejor que una regla fija?

### D18. Medir primero, reforzar después

- **Contexto:** en la Fase 7 ya se veía que el agente casi no consultaba los runbooks y fallaba la acción de `late_data`. Se podía arreglar antes de evaluar.
- **Decisión (de Nahuel):** evaluar **el diseño tal cual** y reforzar después. Así queda un "antes" con números reales y la mejora se puede demostrar, no solo afirmar. Arreglar antes de medir esconde el problema y deja una historia sin evidencia.

### D19. Qué dijo la evaluación (28 casos)

- **Cómo se mide:** `mlflow.genai.evaluate` corre el sistema sobre 28 lotes fallados con respuesta conocida (`ops_scenarios`) y le pone nota con 5 "scorers", funciones simples que comparan la salida con lo esperado. Hay un **baseline sin IA**: una regla fija "el primer control que falló → su causa". Si el agente no le gana a una regla de 15 líneas, no vale lo que cuesta.
- **Resultado:** el baseline acierta 0,857 en causa y acción. Falla exactamente los 4 `missing_file`, porque ahí no falla ningún control: el error está en el historial (`PATH_NOT_FOUND`) y la regla no lo mira. El agente (gpt-oss-20b) acierta **1,00 en causa y 0,893 en acción → pasa el GATE (≥0,80)**. Gana justamente donde hace falta leer, no solo mapear.
- **Pero:** los 3 errores son todos `late_data` (acertó 1 de 4). El runbook RB-04 dice "escalar a un humano"; el agente lo consultó en **1 de 28** investigaciones, aunque el prompt dice "consultá search_runbooks antes de proponer". Elige la acción "por intuición": a veces reenvío, a veces cuarentena.
- **Comparación de candidatos (10 casos):** Llama 3.3 70B usó `search_runbooks` en **10 de 10** y acertó **todas** las acciones; gpt-oss-20b, 0,70. Llama cuesta ~2,7× tokens (8,8 mil vs 3,2 mil). Su evidencia cita menos señales concretas (0,60 vs 1,00): dice más "según el runbook" y menos "max_lag_days = 5".
- **Qué aprendí:** (1) el GATE pasó, pero un promedio alto puede esconder una categoría entera mal; hay que mirar los errores **caso por caso**. (2) Un modelo que "investiga bien" puede ignorar una instrucción del prompt; otro modelo la cumple siempre. Elegir modelo no es solo precio y acierto: también es **obediencia a las reglas**. (3) Dos caminos para arreglarlo: cambiar a Llama (más caro) o **hacer cumplir la regla desde el código** (barato y no depende del modelo). Eso es la Fase 8b.

### D20. El juez que "funcionó" sin funcionar

- **Qué pasó:** la última celda usa un **juez LLM** (`Guidelines`): otro modelo lee la respuesta y dice si la evidencia es concreta. Imprimió `{}` y el notebook terminó en `SUCCESS`. Sin error rojo.
- **Cómo lo investigué:** (1) `{}` significa "ninguna métrica", no "nota cero". (2) Leí las trazas de esa corrida en MLflow (`tools/verificacion/v08_juez.py`): cada caso tenía una evaluación `evidence_quality` con `SCORER_ERROR: No module named 'databricks.agents'`. (3) `import databricks.agents` → no instalado. MLflow atrapa el error de cada juez para no cortar toda la evaluación, y por eso no "explota".
- **Opciones:** (a) instalar `databricks-agents` (paquete pesado; en la Fase 0 la instalación de `databricks-openai` se colgó 25 min); (b) decirle al juez **qué modelo usar**, uno de nuestros endpoints: `model="databricks:/databricks-gpt-oss-20b"`.
- **Decisión:** (b). Probado en 3 casos: 3 evaluaciones `yes` con justificación escrita.
- **Lo que hay que saber del juez:** dio `yes` a un caso `late_data` con la acción **equivocada**. Evalúa si la evidencia es concreta y coherente, no si la decisión es correcta. Por eso la exactitud se mide con scorers deterministas y el juez solo agrega una opinión sobre la calidad.
- **Para contar:** "el pipeline de evaluación decía SUCCESS y no había medido nada. Revisar las trazas, no solo el semáforo verde, fue lo que lo detectó".

---

### D21. ¿Hacía trampa con el nombre del lote?

- **La duda:** los lotes se llaman `B-20261114-lat`. Un modelo podría "acertar" leyendo `lat` sin investigar nada.
- **Cómo lo probé:** usé los 21 lotes de robustez, con ids neutros (`R-20261223-13`) y semillas distintas. Corrí el pipeline sobre los 13 que fallan y evalué los 12 que tienen una respuesta única.
- **Resultado:** sin refuerzo, causa 1,00 y acción 0,917, igual o mejor que con los ids `B-`. **El nombre no estaba inflando la nota.** El agente lee la evidencia de verdad.
- **Para contar:** "antes de creerle al 100 %, me pregunté si el agente hacía trampa. Lo probé con datos que no delatan la respuesta y no la hacía".

### D22. El refuerzo: una regla en el código, no en el prompt

- **El problema (medido):** el prompt dice "consultá search_runbooks antes de proponer" y gpt-oss lo cumple ~1 de cada 12 veces. Sin runbook, elige la acción de `late_data` "a ojo" y se equivoca.
- **Opciones:**
  - (a) Escribir la regla más fuerte en el prompt: barato, pero es pedirle por favor otra vez.
  - (b) **Hacerla cumplir desde el código**: si llama a `propose_fix` sin haber consultado runbooks, la herramienta no se ejecuta y le devuelve "todavía no consultaste search_runbooks".
  - (c) Cambiar a Llama 3.3, que obedece la regla (10/10) pero cuesta ~2,7× tokens.
  - (d) Buscar el runbook automáticamente desde el código y dárselo al modelo (no probado).
- **Decisión:** (b). Es determinista (no depende del humor del modelo), son 5 líneas y se puede apagar (`exigir_runbook=False`) para medir el antes y el después con el mismo código.
- **Resultado (12 lotes neutros):** acción 0,917 → **1,00**; uso de runbooks 0,083 → **1,00**; tokens 3,5 mil → 7,8 mil (×2,2). El modelo aprende en la misma conversación: propone, lo frenan, busca, propone bien.
- **El costo honesto:** duplica tokens porque hay una ronda extra. Queda pendiente probar (d), que debería costar menos.
- **Lo que no arregla:** el lote con **dos** fallas a la vez. Propone una sola causa (a veces duplicados, a veces nulos) y no escala. `propose_fix` admite una causa por diseño; eso es una mejora para otra versión.
- **Para contar:** "las reglas importantes no se piden en el prompt: se hacen cumplir en el código. Con 5 líneas, el agente pasó de 92 % a 100 % de acciones correctas en lotes que nunca había visto".

### D23. El refuerzo en los 28 casos: mejora, pero menos de lo que parecía

- **Qué pasó:** en los 12 lotes neutros el refuerzo dio 100 %. En los 28 lotes `B-` dio acción 0,929 (antes 0,893): **+1 caso neto**. Arregló 2 `late_data` y apareció un error nuevo en un `schema_drift`. Dos errores quedaron **después de leer el runbook**.
- **Por qué importa:** con una sola corrida por configuración, 1 caso de diferencia puede ser azar (el modelo no es determinista ni con `temperature=0`). Lo que sí es firme es el comportamiento: consulta runbooks 29 de 29 veces (antes 1 de 28).
- **Qué aprendí:** (1) obligar a **leer** una regla no es lo mismo que obligar a **cumplirla**. (2) Un 100 % en 12 casos no es una garantía: hay que medir en el conjunto grande. (3) Para el post: contar los dos números, no solo el lindo.
- **Opciones para seguir (no probadas):** validar en `propose_fix` que la acción coincida con la `safe_action` del runbook de esa causa (regla dura en código); o correr cada evaluación 3 veces y reportar el rango.

## Parte 7 — Costo y observabilidad

### D24. ¿Cuánto cuesta investigar un incidente?

- **Dato:** tokens medidos × precio oficial. **No inventé el precio:** lo leí en la página oficial de Databricks (GPT-OSS-20B: 1,000 DBU por millón de tokens de entrada, 4,286 de salida; 0,07 USD por DBU en la región base).
- **Resultado:** 0,00035 USD por incidente sin refuerzo (12 investigaciones reales). Con refuerzo, unos 0,00074 USD (el doble de tokens). Es decir, unos 7 centavos de dólar cada 100 incidentes. En Free Edition el costo real es 0; el teórico es el dato que importa en una empresa.
- **Por qué gpt-oss y no Llama, en plata:** Llama 3.3 cobra ~7× más por token de entrada y usa ~2,5× más tokens. Acierta más sin refuerzo, pero con 5 líneas de código gpt-oss se le acerca a una fracción del costo.
- **Ojo con el "tiempo hasta la revisión":** dio 5–8 minutos porque aprobé con un script. No es un MTTR real; lo será con personas aprobando.

## Parte 8 — Automatizar: el Job y la compuerta

### D25. Parámetros en vez de editar el notebook

- **Contexto:** la guía dice "cambiá `GATE = 0.80` por `1.01`, corré y volvelo a 0.80".
- **Problema:** si te olvidás de volverlo, la compuerta queda imposible y el Job falla siempre (o al revés, si probás con 0.0). Además, en cada corrida `08_eval` compara modelos y llama al juez: ~170 mil tokens que no hacen a la compuerta.
- **Decisión:** widgets (`dbutils.widgets`) que el Job llena con "Job parameters": `GATE`, `PASO` y `COMPARAR_MODELOS`. A mano, los valores por defecto hacen lo mismo que antes. En el Job, `COMPARAR_MODELOS=no`.
- **Alternativa:** dos notebooks (uno para la compuerta y otro de análisis). Es más limpio a largo plazo, pero duplica código para un principiante.

### D26. La compuerta que se ejecutaba dos veces

- **Qué pasó:** probé la compuerta con `GATE=1.01`. Falló como debía, pero en el resumen aparecían **dos** `eval_gate` fallidos.
- **Cómo lo investigué:** (1) `attempt_number` de las tareas: 0 y 1, un reintento. (2) La configuración del Job: `max_retries` vacío, o sea, yo no pedí reintentos. (3) La documentación de Databricks: en serverless, los reintentos están "auto-optimizados" **por defecto**.
- **Por qué es un problema:** reintentar tiene sentido ante fallas pasajeras (red, máquina). Una compuerta que no pasa va a fallar igual la segunda vez, y gasta el doble de tokens.
- **Arreglo:** `disable_auto_optimization=True` en las tareas que usan el modelo. Verificado: con la compuerta imposible, falla **una** vez.
- **Para contar:** "probar que la compuerta bloquea me reveló otra cosa: la plataforma reintentaba sola y duplicaba el costo de cada falla".

### D27. Lo que no hice yo (y por qué)

- **El Job con clics:** lo creé con el SDK (`tools/crear_job.py`) porque trabajo desde una sesión sin interfaz. El resultado es el mismo; Nahuel lo hace con clics para aprender dónde está cada cosa.
- **Git folder con GitHub:** necesita un token personal de GitHub de Nahuel. Por regla, un token nunca pasa por el chat ni por mí: lo carga él en Databricks.
- **El correo de aviso:** quedó configurado; confirmar que llegó solo puede hacerlo Nahuel mirando su casilla.

---

## Versión 2.0

### D28. Neon real y conexión directa desde el notebook (Fase 11)
- **Decisión:** la fuente es un Postgres real en Neon (decisión de Nahuel). Se conecta desde Databricks con `psycopg`, sin el "modo puente".
- **Por qué:** medí que serverless llega a Neon por HTTPS y por el puerto 5432. La extensión suponía lo contrario.
- **Riesgo aceptado:** puede ser algo propio de esta cuenta o cambiar en el futuro. La guía empieza con una prueba de conexión y deja el modo puente como alternativa.

### D29. Usuario propio + contraseña rotada desde Databricks (Fase 11)
- **Decisión:** usuario `andes_ingest` con permisos solo sobre `public` de la base `andes`. Credencial en el scope de secretos `andes`.
- **Alternativa descartada 1:** usar la cadena del dueño. Le da al pipeline más permisos de los que necesita, y su contraseña pasaría por el chat.
- **Alternativa descartada 2:** crear el usuario con el verificador SCRAM ya hasheado. Neon lo rechaza: `Neon only supports being given plaintext passwords`.
- **Solución:** contraseña provisoria y rotación inmediata desde un notebook (`rotar_password()`), con lo que nadie ve la definitiva. Verificado: la provisoria queda rechazada por autenticación.
- **Nota:** las dos contraseñas provisorias usadas en la prueba quedaron en el historial del chat. Ya no sirven.

### D30. Arreglo del mutador: `max(id)` en vez de `count(*)` (Fase 11)
- **Encontrado:** leyendo el código de la extensión.
- **Medido:** en una transacción deshecha, 3 bajas físicas + 40 altas dejaron 37 insertadas y 3 perdidas en silencio, por `ON CONFLICT DO NOTHING`.
- **Arreglo:** el próximo id sale de `max(substr(order_id,2)::int)`. Además, `mutar()` ahora devuelve `altas_insertadas`, para que una diferencia se vea.

### D31. API simulada como doble de prueba de `requests.Session` (Fase 12)
- **Decisión:** una clase `FuenteAPI` con el mismo `.get(url, params, headers, timeout)` y respuestas con `.status_code`, `.headers` y `.json()`. Lee de la base real de Neon.
- **Por qué:** decisión de Nahuel: aprender a consumir una fuente que falla sin operar un servidor. El recolector de la Fase 13 funciona igual contra esta clase y contra la FastAPI original.
- **Alternativa descartada:** desplegar la FastAPI en un hosting gratuito. Suma cuenta, despliegue y variables de entorno sin enseñar nada de datos.
- **Qué se pierde:** URL pública y red real entre el recolector y la API.

### D32. Estado de las fallas en un archivo del volumen (Fase 12)
- **Decisión:** `/Volumes/.../landing/_api/caos.json` en vez de un diccionario en memoria.
- **Por qué:** la memoria es de cada notebook. Una falla activada en un notebook tiene que afectar al recolector que corre en otro, o en una tarea del Job.

### D33. Orden de los controles igual al de la API original (Fase 12)
- **Qué pasó:** en mi primera versión las fallas se aplicaban antes de validar el token. Lo corregí antes de correr, al compararla con la original, donde `Depends(auth)` va primero.
- **Prueba agregada:** "sin token no gasta la falla" → 401 y después `[500, 200]`.

### D34. Guardar todos los códigos HTTP de la extracción (Fase 13)
- **Decisión:** `metricas["codigos"]` y la columna `ops_ingestion_runs.codigos_http`.
- **Por qué:** con solo `http_status` (el último), un 429 que se recupera queda como `200`, y el agente no puede diagnosticar `rate_limited` (hueco 4.4 de la comparación).
- **Medido:** el lote `429x3` registró `429,429,429,200,…`.

### D35. El tiempo esperado del 500 ×10 en la extensión estaba mal (Fase 13)
- La extensión decía ~30 s (1+2+4+8+16). Con 5 intentos hay 4 esperas: 15 s. Medido: 15,9 s.
- Además, las 10 fallas también tumbaron `customers` (5 + 5), algo que la extensión no mostraba.

### D36. Mail de falla del Job confirmado (v1, Fase 10.3)
- Nahuel recibió el aviso por correo de las corridas que fallaron a propósito con `GATE=1.01` el 17/12. El Job no tiene horario ni otras corridas que pudieran mandarlo.
- El paso deja de ser `REQUIERE UI`.

### D37. Sesión de Spark en UTC para el watermark (Fase 14)
- **Riesgo encontrado leyendo el código:** el watermark viaja Postgres (con zona) → JSON → Spark → Python (sin zona) → API. Si la sesión no está en UTC, `updated_since` se corre horas y se pierden o repiten datos sin ningún error.
- **Arreglo:** `spark.conf.set("spark.sql.session.timeZone", "UTC")` y `_utc()`.
- **Verificado:** el primer watermark coincide al microsegundo con el `max(updated_at)` de la fuente.

### D38. Un solo ciclo incremental en modo directo (Fase 14)
- `ciclo_incremental` = watermark → recolectar → Bronze → `MERGE` → watermark.
- En la extensión, la extracción y la carga estaban separadas por un paso manual (subir JSON), propio del modo puente.

### D39. Comparar contra la fuente en cinco dimensiones (Fase 14)
- Cantidad, suma de importes, borrados lógicos, reparto por estado y fecha máxima.
- **Por qué:** un `MERGE` que no actualiza deja el mismo total con estados e importes viejos. Mirar solo el conteo no lo detecta.

### D40. Reconciliar contra `/counts`, no contra el total del lote (Fase 15)
- La reconciliación de la extensión compara todo el lago con el `total` que la API informó para **un** pedido incremental.
- Medido: 1305 − 140 = +1165, un "borrado físico" falso. Además mezcla vigentes con totales.
- **Decisión:** totales de la fuente en el momento de reconciliar (`/counts`), vigentes contra vigentes.

### D41. Marcar borrados con dos frenos en código (Fase 15)
- La extensión solo advertía "no le pases una lista parcial".
- **Decisión:**
  - Freno 1: la lista de claves sale de `traer_todo`, que falla si la extracción viene incompleta.
  - Freno 2: un umbral del 5 %.
- Probados: con `short_page` no se marcó nada; con una lista recortada, rechazado (305 de 1305 = 23 %).
- `LEFT ANTI JOIN` en vez de `NOT IN`.

### D42. El contrato de datos se verifica en código, antes de Bronze (Fase 15)
- **Medido:** sin contrato, un `amount` en texto pasa por el cast a decimal (0 nulos) y por la escritura en Delta con `mergeSchema` (queda `double`). El cambio de esquema es invisible.
- **Decisión:** `verificar_contrato()` mira el JSON crudo del lote. Si falla, `ciclo_incremental` devuelve `BLOCKED_BY_CONTROL`: no carga Bronze ni Silver y no mueve el watermark.
- Los resultados van a `ops_dq_results` (`contrato_%`), para que el agente los vea con su herramienta existente.
- **Cambio en la Fase 14:** el orden de `ciclo_incremental` pasó a ser recolectar → controles → Bronze. Con `controles` vacío, se comporta igual.

### D43. Reconciliación y contrato antes que el agente (orden de fases)
- La extensión ponía el contrato y la reconciliación (su Fase 16) después del agente (su Fase 15).
- **Decisión:** invertir el orden. El agente necesita leer `ops_reconciliation` y los controles del contrato, así que esas tablas tienen que existir antes.

### D44. El agente v2 extiende al de la v1 en un notebook nuevo (Fase 16)
- La extensión modificaba `04_runbooks`, `05_tools` y `06_agent`.
- **Decisión:** `16_agente_fuentes` hace `%run ./06_agent` y redefine solo lo que cambia. La guía v1 sigue siendo cierta y la diferencia entre versiones queda en un solo archivo.

### D45. `propose_fix` busca el lote en tres tablas (Fase 16)
- La v1 rechazaba cualquier lote que no estuviera en `ops_pipeline_runs`. Los lotes de fuentes no están ahí, así que el agente de la extensión nunca habría podido proponer.
- No figuraba en la comparación: apareció al leer `propose_fix`.

### D46. `get_source_state` por lote, no "la última de la fuente" (Fase 16)
- Con "la última reconciliación", la evidencia de un lote cambia con el tiempo y la evaluación no se puede repetir.

### D47. Línea base sin IA: 6 de 6 (Fase 16)
- Con la evidencia bien registrada, reglas fijas aciertan las seis fallas. Se documenta tal cual: el argumento a favor del LLM no es la precisión.

### D48. El refuerzo de fuentes queda apagado por defecto (Fase 16)
- Ronda 1: con refuerzo, 7/12. Los rechazos de a uno agotaban los 10 pasos, y `gpt-oss` rompía nombres de herramientas en 5/23 investigaciones.
- Corrección: limpiar el nombre (`<|...`) y un solo rechazo con todo lo que falta. Ronda 2: 0 casos sin propuesta; con refuerzo 5/6; sin refuerzo 11/12.
- **Decisión:** `exigir_fuentes=False`. Sin refuerzo acierta igual (17/18 en 3 corridas), y el modelo ya consulta la extracción por su cuenta (17/18). El refuerzo agrega ~4.500 tokens por investigación.
- Lección: un refuerzo sirve cuando el modelo **no** cumple la regla (v1). Si ya la cumple, solo suma costo. Medir antes de forzar.

### D49. Errores que quedan para la v3 (Fase 16 → 22b)
- RB-06 (tipos inválidos, v1) y RB-15 (cambio de esquema, v2) son tan parecidos que la búsqueda a veces trae el equivocado.
- Las tablas del camino CSV (`bronze_orders`, `ops_pipeline_runs`) distraen al agente cuando investiga un lote de fuente.

### D50. Bundle con `root_path` dentro de la carpeta permitida (Fase 17)
- Por defecto un bundle se sube a `~/.bundle`, fuera de `andes-incident-agent-test/`. Lo fijé en `.../andes-incident-agent-test/bundle/${bundle.target}`.
- Prod se valida pero no se despliega: crearía `andes_incident_prod`, fuera del esquema permitido.

### D51. Pipeline declarativo en paralelo, no en reemplazo (Fase 19)
- Las herramientas del agente leen las tablas de la v2. El pipeline nuevo escribe `ldp_*` y se verifica contra la v2. Reemplazar sería el paso siguiente, una vez aceptada la verificación.

### D52. La identidad técnica del job no se crea sin aprobación (Fase 22a)
- La API responde en Free Edition (0 service principals). Crearla es crear una cuenta: queda diseñada (permisos en la guía, 22.1) hasta que Nahuel lo apruebe.

### D53. Se adopta prompt v2 + runbooks v2 (Fase 22b)
- v1 7/9 (S-07 1/3) contra v2 25/27, con S-07 3/3 y sin regresión en B-bad. Errores restantes: S-01 (RESEND en vez de RETRY, causa correcta) y S-03 rep 3 (comparó bronze contra silver de un lote incremental).
- Los 9 casos con v1 no se corrieron, para ahorrar cuota (referencia: Fase 16, 11/12).

### D54. La App decide como el usuario; un job ejecuta (Fase 23c)
- `user_api_scopes: [sql]`: `reviewed_by` es el correo real y la App no ve más que el usuario. La identidad propia de la App solo tiene CAN_USE en el warehouse y CAN_MANAGE_RUN en el job de aplicar.
- Reglas en `app/aprobaciones.py`, compartidas por la App y el job, con tests.
- Streamlit no venía instalado con `requirements.txt` presente: se agregó (1 intento).

### D55. Una propuesta real para que decida Nahuel (Fase 23)
- S-03 (borrado físico, EXTRA +3 desde la Fase 16) se investigó sin `dry_run`: `RECONCILE_DELETES` (f0c8d7b6). No la aprobé yo: la aprobación humana es el punto del proyecto.

### D56. La identidad técnica se crea (Fase 22a, aprobado por Nahuel)
- `andes-job-runner`, sin grupos ni rol de admin. Permisos tabla por tabla (lo nuevo empieza cerrado), `REVOKE ALL` sobre las respuestas de la evaluación. Los endpoints fundacionales no admiten permisos en Free Edition.
- Para usar `run_as`, quien despliega necesita `servicePrincipal.user` sobre la identidad (403 en el primer deploy).
- La prueba de permisos no es destructiva (sin `DROP`). Se corrigió una expectativa mía: `MODIFY` permite `SET TBLPROPERTIES`.

### D57. El job no lee el registro de prompts: lee una copia publicada (Fase 22a)
- Leer el registro exige `MANAGE` sobre el esquema (medido: sin permisos, "create prompt"; con CREATE FUNCTION, "update prompt"). `MANAGE` permitiría que la identidad se dé permisos.
- Una persona publica la versión adoptada en `ops_prompt_publicado` (hash SHA-256); el job solo tiene SELECT y verifica el hash. Fueron 3 intentos: sacar el registro del job, dar CREATE FUNCTION (revertido) y el rediseño.

### D58. Prod desplegado (Fase 22a, aprobado por Nahuel)
- El esquema lo prepara una persona (`17b_preparar_entorno`, con freno si no se pasa el esquema); el job corre como la identidad. El job sigue sin horario; la alerta sí es diaria.
- Primera corrida: reconciliación OK (dev da EXTRA +3 por su historia de pruebas).

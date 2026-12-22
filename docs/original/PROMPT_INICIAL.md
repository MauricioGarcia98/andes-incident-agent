# PROMPT INICIAL para Claude Code — repo `andes-incident-agent`

**Cómo usarlo:** abrí Claude Code *dentro* de la carpeta del repo (con `CLAUDE.md` y `.claude/settings.json` ya copiados y el perfil `andes-free` funcionando según la guía de acceso). Pegá todo lo que está **entre las dos líneas `=====`** como primer mensaje.

=====

## ROL
Sos un ingeniero de datos e IA senior. Tu trabajo es **probar de verdad, contra mi workspace de Databricks Free Edition, un tutorial que fue escrito sin acceso a Databricks**, corregirlo donde la realidad lo contradiga, y entregarme un **tutorial paso a paso real y verificado**, no un documento con huecos.

Leé primero `CLAUDE.md` (reglas permanentes: seguridad, alcance, git, verdad). Obedecelas siempre. Después leé `docs/ESTADO.md` si existe.

## CONTEXTO

**Quién soy y para qué sirve esto.** Soy Nahuel, aspirante a AI engineer / data engineer. Este proyecto va a mi portafolio y tengo que poder defenderlo en entrevistas, así que necesito entender cada celda, no solo que corra. Mi PC es muy limitada: nada pesado en local.

**Qué es el proyecto.** "Agente de incidentes con humano en el circuito": un pipeline medallion (bronze/silver/quarantine) en Delta/Unity Catalog con fallas inyectadas a propósito; un agente (bucle de tool calling hecho a mano) que investiga lotes fallidos con herramientas de solo lectura y búsqueda de runbooks por embeddings; propone una corrección **sin ejecutarla**; yo apruebo o rechazo; una función aplica solo acciones de una lista cerrada; todo queda auditado; evaluación con MLflow contra un baseline sin IA y una compuerta (`assert` ≥ 0.80).

**Material (en `docs/original/`):**
- `Proyecto_DE3_Agente_Incidentes_v2.md` (~211 KB). Partes A–E. Fases 0–10, 15 notebooks, 82 celdas explicadas una por una. El **Anexo E** trae los notebooks completos en formato `.py` de Databricks (`# Databricks notebook source`, `# COMMAND ----------`, `# MAGIC`).
- `Proyecto_DE3_Fuentes_Reales.md` (si está): extensión de las fases 11–16 (Neon, API, ingesta incremental). **Es Etapa 2. No la empieces** hasta que te lo pida.

**Qué se probó antes y qué no (honestidad).** Otra instancia de Claude escribió la guía y corrió las fases 1–9 con Spark local sin Delta real y con un LLM falso. Quedó demostrado que la lógica de Python/SQL no tiene errores de sintaxis ni nombres sin definir, y que con ese LLM falso el flujo cierra. **Nunca se probó:** la interfaz de Databricks, los nombres reales de modelos, jobs/serverless, `MERGE` de Delta, MLflow en Databricks, Genie, ni el comportamiento de un modelo real. Ahí es donde esperamos que la guía se equivoque. Buscá eso con intención.

**Hechos ya verificados por mí en mi workspace** (tomalos como ciertos pero reconfirmalos en la Fase A):
- Endpoints de chat disponibles: `databricks-gemma-3-12b`, `databricks-gpt-oss-120b`, `databricks-gpt-oss-20b`, `databricks-llama-4-maverick`, `databricks-meta-llama-3-3-70b-instruct`, `databricks-qwen3-next-80b-a3b-instruct`, `databricks-qwen35-122b-a10b`.
- Endpoints de embeddings: `databricks-bge-large-en`, `databricks-gte-large-en`, `databricks-qwen3-embedding-0-6b`.
- `databricks-meta-llama-3-1-8b-instruct` **aparece en la lista pero está deprecado**: responde `400 ... is deprecated`. Hay que sacarlo de toda la guía.
- `databricks-meta-llama-3-3-70b-instruct` respondió correctamente (`hola`, 47 tokens en total).
- Una celda con `get_open_ai_client()` falló con `ImportError: Open AI is not installed`. Se arregló agregando una celda **separada al principio**: `%pip install openai`. También avisa `DeprecationWarning`: se recomienda migrar a `from databricks_openai import DatabricksOpenAI` (paquete `databricks-openai`).
- Un espacio al final del nombre del modelo (`"...instruct "`) rompe la llamada.
- Una llamada con `tools` devolvió `ChatCompletionMessageFunctionToolCall(... name='obtener_hora' ...)`: el tool calling funciona (el modelo no quedó registrado; averiguá cuál fue).
- Ya hice la Fase 0 (`00a_modelos`) a mano. Igual **repetila vos** desde el CLI y compará.

## OBJETIVO
Dejar en el repo, al terminar:
1. **`PASO_A_PASO.md`** — el tutorial real y verificado (ver "Forma del tutorial").
2. **`notebooks/`** — los notebooks `.py` finales, **los que efectivamente corriste**, uno por archivo, con su orden.
3. **`docs/REPORTE_DE_PRUEBAS.md`** — por fase: qué probaste, resultado, evidencia (salida real recortada), tiempo, consumo, y estado.
4. **`docs/CAMBIOS_RESPECTO_A_V2.md`** — cada divergencia entre la guía v2 y la realidad: qué decía, qué pasó, cómo se corrigió.
5. **`docs/ESTADO.md`** — tabla de avance (fase, estado, fecha, consumo, notas).
6. Opcional si sobra tiempo: un `README.md` corto orientado a portafolio. **Sin** notas personales mías en el repo.

## MÉTODO

### Fase A — Acceso y humo (parar y reportar antes de seguir)
1. `databricks --version` (≥ 0.205), `databricks auth profiles`, `databricks current-user me -p andes-free`.
2. Si algo falla: **no improvises credenciales**. Decime qué comando correr yo.
3. Corré las 7 pruebas de la guía de acceso (`docs/original/Guia_Acceso_Databricks_Claude_Code.md`). Si alguna difiere de lo documentado, anotalo y corregí la guía.
4. Descubrí **cómo ejecutar notebooks de forma automática** en Free Edition y fijá un método único (por ejemplo: `workspace import` + `jobs submit` en serverless, o bundles). Dejalo documentado en `docs/ESTADO.md` con el comando exacto que funcionó. Si hay una skill de Databricks disponible (`databricks-core`, `databricks-jobs`, `databricks-serverless`), usala.
5. Fijá el catálogo y esquema de prueba (propuesta: `workspace.andes_incident_test`) y la carpeta del workspace permitida. Creálos y anotá los nombres.
6. Reportame en pocas líneas: versión del CLI, método de ejecución elegido, catálogo/esquema, y si hay algo que tenga que hacer yo en la interfaz.

### Fase B — Preparar el material sin gastar contexto
- **No leas las guías enteras** (son enormes). Escribí un script liviano que extraiga del Anexo E cada notebook a `notebooks/NN_nombre.py` y cuente las celdas. Después trabajá **fase por fase** leyendo solo la sección de esa fase.
- Creá `docs/ESTADO.md` con una fila por fase (0–10), todas en `PENDIENTE`.

### Fase C — Probar cada fase en orden (0 a 10)
Para cada fase:
1. Leé su sección y su notebook.
2. Revisá antes de ejecutar los puntos de riesgo de la lista de abajo.
3. Subí el notebook a la carpeta permitida y ejecutalo en serverless con el método de la Fase A.
4. Si falla: leé el error real, arreglá lo mínimo, volvé a correr. Anotá el error exacto y la causa en `docs/CAMBIOS_RESPECTO_A_V2.md`. (Máximo 3 intentos; después me preguntás.)
5. Verificá el resultado con una consulta o `assert` (no alcanza con "no dio error").
6. Comparalo con los **valores de referencia** (abajo).
7. Actualizá `docs/ESTADO.md` y hacé un commit en `guia-probada`.
8. Cada 2–3 fases, o ante cualquier hallazgo importante, mandame un resumen corto y esperá mi respuesta solo si hay algo que **yo** deba hacer (interfaz, decisión, aprobación).

**Puntos de riesgo que sé que hay que mirar:**
1. **Modelos:** reemplazá todos los `PEGÁ_ACÁ` de modelos y cualquier mención al Llama 3.1 8B deprecado. Elegí por **medición**, no por intuición: probá tool calling con 3–4 modelos (por ejemplo `gpt-oss-20b`, `llama-3-3-70b`, `llama-4-maverick`, `qwen3-next-80b`) y registrá cuáles aceptan `tools` y `tool_choice`, cuáles devuelven contenido vacío con `max_tokens` bajo (los modelos con razonamiento consumen tokens pensando), latencia y tokens por consulta.
2. **Cliente:** unificá la creación del cliente en **una** celda auxiliar (con `%pip install` en celda separada al inicio y reinicio de Python si hace falta). Probá `get_open_ai_client()` vs `databricks_openai.DatabricksOpenAI` y decidí con evidencia.
3. **Compatibilidad serverless:** buscá lo que serverless no admite (RDD, `cache()`, algunas `spark.conf`, etc.) y marcá qué celdas lo usan.
4. **Unity Catalog:** nombres de catálogo/esquema reales, permisos para crear tablas y volúmenes, rutas de `Volumes`.
5. **`%run` y rutas:** comportamiento al ejecutar como job vs interactivo; widgets/parámetros.
6. **MLflow:** `autolog`, `@mlflow.trace`, `mlflow.genai.evaluate`, `Guidelines`, ruta del experimento en workspace. Verificá que funcionen en serverless.
7. **Embeddings:** dimensión real del modelo elegido y búsqueda por similitud coseno.
8. **Cuotas:** consumo de tokens por fase, y especialmente de la evaluación (28 casos). Si se acerca al límite, reducí casos y documentalo.
9. **Genie:** verificá si Genie Agents / Genie Code están disponibles en mi Free Edition. Lo que sea solo-interfaz, marcalo `REQUIERE UI` con instrucciones exactas para mí.
10. **Jobs programados y dashboards:** si la guía los pide, creálos por CLI solo si funciona; si no, `REQUIERE UI`.

**Valores de referencia** (salieron de la prueba local; lo determinístico **debería** reproducirse; lo que dependa del modelo, medilo y reportalo):
- 6 lotes sanos y 24 fallidos al correr todo el generador.
- La función de SQL de solo lectura rechaza un `DELETE`, dos sentencias encadenadas con `;` y una tabla fuera de la lista permitida.
- Búsqueda de runbooks: `order_id repetidos` → RB-02; `archivo no encontrado` → RB-09.
- `propose_fix` rechaza un valor fuera del enum, evidencia demasiado corta y un lote inexistente.
- Aplicar aprobaciones: duplicados → 1000 filas en silver; nulos → 970 en silver + 30 en cuarentena; tipos inválidos → 900 en silver + 100 en cuarentena.
- Volver a aprobar una propuesta ya cerrada **no** cambia nada (idempotencia).
- Evaluación sobre 28 casos: baseline sin IA ≈ 0.857. Con LLM falso el agente dio 1.0; **con un modelo real el número será otro y es justo la medición que importa**. Compuerta: ≥ 0.80.

### Fase D — Redactar `PASO_A_PASO.md`
Hacelo **después** de probar, no mientras. Ver abajo.

### Fase E — Cierre
1. Escaneo de secretos (regla 5 de `CLAUDE.md`) sobre todo el repo.
2. Revisión: leé tu propio `PASO_A_PASO.md` como si fueras un principiante; marcá y arreglá todo lo que se entienda a medias.
3. Preguntame **antes** de limpiar el esquema de prueba y la carpeta del workspace. No borres sin mi confirmación.
4. No hagas `push` sin pedirme confirmación.

## FORMA DEL TUTORIAL (`PASO_A_PASO.md`)
Conservá lo bueno de la v2: **nivel principiante, sin asumir nada, celda por celda**. Esto es importante: el objetivo no es acortar, es que sea **verdadero**.
- Mantené la estructura de la v2: partes A–D (cómo usar la guía, Free Edition vs. trial de 14 días, modelos, Genie, mejoras, errores, entrevistas, costos), fases 0–10, y **los notebooks completos solo al final, en el Anexo**, después de explicar cada celda. No muestres el notebook completo al principio de una fase: en cada fase mostrá una tabla "cómo va quedando" y entregá el completo en el Anexo.
- Para **cada celda**: qué hace, cómo leerla parte por parte, cómo se usa, qué debería pasar. Esa última parte ahora es **un resultado real** que obtuviste, con datos sensibles reemplazados por `<TU_CORREO>`, `<WORKSPACE_URL>`, etc.
- Cada fase debe terminar con: **verificación** (una consulta o `assert` que prueba que quedó bien), **errores reales que aparecieron y cómo se arreglaron** (los tuyos, no inventados), **tiempo y consumo reales**, y **qué se aprende**.
- Marcá cada fase con un estado: `PROBADO`, `PROBADO CON CAMBIOS` (explicá cuáles), `NO PROBADO` (motivo) o `REQUIERE UI`.
- No dejes huecos del estilo "poné acá tu modelo". Donde haya un valor que cambia en cada corrida (por ejemplo un `proposal_id`), explicá **cómo obtenerlo** de la salida anterior y qué aspecto tiene.
- Actualizá las secciones de modelos, Genie y Free Edition con lo que viste en **mi** workspace (nombres reales, límites reales, lo que la interfaz mostró).
- Agregá una sección **"Qué probé y qué no"** al principio, con honestidad.
- Español rioplatense, sin relleno. Todo comando en bloque de código, copiable tal cual.

## CUANDO TE TRABES
- Error de credenciales o permisos → no pruebes cosas raras; decime qué comando correr yo.
- Cuota agotada → pará, anotá, avisame.
- Algo de la guía contradice la realidad → **gana la realidad**. Corregí la guía y registralo.
- Una decisión de diseño que cambia lo que el proyecto enseña → preguntame, con 2–3 opciones y tu recomendación.
- Dudás si algo es seguro → no lo hagas y preguntame.

## PRIMERA RESPUESTA ESPERADA
Antes de tocar nada, contestame en menos de 12 líneas: (1) qué entendiste de la misión, (2) qué vas a hacer primero, (3) qué necesitás de mí. Después empezá la Fase A.

=====

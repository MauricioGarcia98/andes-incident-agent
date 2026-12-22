# Agente de incidentes de datos con humano en el circuito — guía paso a paso (probada)

**Rol objetivo:** Data Engineer con foco en IA
**Nivel:** Jr+ (se explica todo desde cero)
**Plataforma:** Databricks Free Edition, cómputo serverless
**Tiempo estimado:** 5 a 7 días, 2–3 horas por día
**Probada el:** 17/12/2026, en un workspace Free Edition real (los menús, límites y nombres de modelos cambian: si tu pantalla difiere, confiá en tu pantalla)

> **De dónde sale esta guía.** Existía una guía (v2) escrita **sin acceso a Databricks**: el código se había probado con un modelo simulado. Esta versión es esa guía **ejecutada de verdad**, fase por fase, en Databricks Free Edition, con modelos reales. Cada vez que la realidad contradijo a la guía, se corrigió el código y se contó acá **qué pasó, cómo se investigó, qué opciones había y por qué se eligió una**. Todos los resultados que vas a leer salieron de corridas reales; lo que no se pudo probar dice `NO PROBADO` o `REQUIERE UI`.

---

## Qué probé y qué no

**Cómo leer los estados**

| Estado | Significa |
|---|---|
| `PROBADO` | Se ejecutó tal cual y dio lo que la guía decía. |
| `PROBADO CON CAMBIOS` | Se ejecutó, algo falló o se podía mejorar, se corrigió y la versión corregida se volvió a ejecutar. El código de esta guía es el corregido. |
| `REQUIERE UI` | Son clics en la interfaz que no se pueden hacer desde una sesión de código. Están explicados paso a paso, pero no verificados. |
| `NO PROBADO` | No se ejecutó (se dice por qué). |

| Fase | Estado | Resumen de lo que pasó |
|---|---|---|
| 0 — Modelos | PROBADO CON CAMBIOS | Hay que instalar `openai` y `httpx` (no vienen en serverless). Se midieron 7 modelos de chat y 3 de embeddings antes de elegir. |
| 1 — Configuración y tablas | PROBADO CON CAMBIOS | `00_config` instala lo que falta **solo si falta** (si no, cada `%run` reiniciaría Python y borraría tus variables). |
| 2 — Generador | PROBADO | 30 lotes, fallas exactas, reproducible (mismos archivos byte a byte en una segunda corrida). |
| 3 — Pipeline | PROBADO | 6 lotes sanos y 24 fallidos, cada uno por el motivo correcto; idempotente. |
| 3c — Robustez (nuevo) | PROBADO CON CAMBIOS | 21 lotes con otras semillas e ids neutros: encontró un bug (una columna extra rompía el pipeline). Arreglado: 21/21. |
| 4 — Runbooks | PROBADO | 9 manuales (la v2 decía 8 en un lugar). |
| 5 — Herramientas | PROBADO CON CAMBIOS | **Agujero de seguridad:** el agente podía leer las respuestas correctas con 4 trucos de SQL. Cerrado validando el plan de ejecución de Spark: 14/14 intentos bloqueados. |
| 6 — Agente | PROBADO CON CAMBIOS | Hace falta MLflow 3. Se compararon 3 modelos: uno de ellos (qwen3) investiga bien pero nunca "aprieta el botón" de proponer. Elegido: `gpt-oss-20b`. |
| 7 — Aprobación humana | PROBADO CON CAMBIOS | Las aprobaciones dan exactamente los números esperados. `review()` ahora avisa si te equivocaste de id. |
| 8 — Evaluación | PROBADO CON CAMBIOS | El agente le gana a la regla sin IA (causa 1,00 vs 0,857) y pasa la compuerta, pero falla la acción de los datos atrasados porque **casi nunca consulta los runbooks**. El juez de IA fallaba en silencio: arreglado. |
| 8b — Ids neutros y refuerzo (nuevo) | PROBADO | El agente no "hace trampa" con el nombre del lote. Obligarlo desde el código a consultar runbooks lleva la acción de 0,917 a 1,00 (12 lotes nuevos) y de 0,893 a 0,929 (28 lotes), al doble de tokens. |
| 9 — Costo y dashboard | PROBADO CON CAMBIOS · dashboard REQUIERE UI | 0,00035 USD por incidente con precios oficiales. Las consultas del dashboard verificadas; el dashboard se arma con clics. |
| 10 — Job y compuerta | PROBADO CON CAMBIOS · Git folder REQUIERE UI · CI/CD NO PROBADO | Job de 3 tareas probado; la compuerta bloquea. Serverless **reintentaba** la compuerta fallida (doble costo): desactivado. |

**Lo que NO se probó:** armar el dashboard y Genie (clics), conectar el Git folder con GitHub (necesita tu token personal), GitHub Actions / Asset Bundles en esta versión, y el trial de 14 días.

**Qué se resolvió después:** las fuentes reales son la [v2](PASO_A_PASO_v2.md). En la [v3](PASO_A_PASO_v3.md), el dashboard y Genie se crean por código y Nahuel los revisó en la interfaz, y los Asset Bundles y los tests en GitHub Actions funcionan en Free Edition, **sin el trial de Azure** (el deploy desde CI está escrito, sin probar). Si vas a seguir hasta la v3, podés saltear el dashboard a mano (Fase 9), el Git folder (10.3) y 10.4.

---

## La historia en números (para tu README y tu post)

| Qué | Resultado medido | Dónde se cuenta |
|---|---|---|
| Fallas del pipeline detectadas por el motivo correcto | 30/30 lotes originales y 21/21 lotes nuevos (tras arreglar 1 bug) | Fases 3 y 3c |
| Intentos de leer las respuestas por SQL | 4 pasaban con el control original → 0/14 con el control por plan | Fase 5 |
| Regla fija sin IA (28 casos) | causa 0,857 · acción 0,857 | Fase 8 |
| Agente `gpt-oss-20b`, diseño original (28 casos) | causa 1,00 · acción 0,893 · consultó runbooks 1 de 28 veces | Fase 8 |
| Mismo agente, obligado a consultar runbooks (28 casos) | causa 1,00 · acción 0,929 · runbooks 29 de 29 | Fase 8b |
| Lotes nunca vistos con ids neutros (12 casos) | acción 0,917 → 1,00 con el refuerzo | Fase 8b |
| Tokens por investigación | ~3,5 mil (original) → ~7,4 mil (reforzado) | Fases 8 y 8b |
| Costo teórico por incidente | 0,00035 USD (original) · ≈0,00074 USD (reforzado) | Fase 9 |
| Compuerta de calidad en un Job | bloquea con umbral imposible; 1 sola ejecución tras desactivar reintentos | Fase 10 |

**Los modelos son no deterministas:** cada número de un modelo es de **una** corrida (salvo que se diga otra cosa). Si repetís, vas a ver variaciones de ±1 caso. Eso también es un aprendizaje: más abajo se explica cómo leerlo.

---

## Índice

- **Parte A — Antes de empezar:** cómo usar la guía, cómo trabajar en un notebook, Python mínimo, glosario, qué vas a construir.
- **Parte B — Decisiones:** Free Edition vs. trial, qué modelos de IA hay y **cuál elegí y por qué (con mediciones)**, ¿se puede hacer con Genie?, mejoras sin complejizar, cómo buscar proyectos parecidos, herramientas.
- **Parte C — Construcción (Fases 0 a 10):** cada fase celda por celda, con su estado, los resultados reales y un bloque **"Qué pasó cuando lo probé"**.
- **Parte D — Cierre:** cronograma, errores generales, preparación de entrevista, entregables, costos y limpieza.
- **Parte E — Anexo:** los notebooks completos, exactamente como corrieron.

> **Cómo están marcados los cambios.** Donde el código cambió respecto de la v2 vas a ver **🔧 Cambio respecto de la guía original** con el motivo. Los bloques **🧪 Qué pasó cuando lo probé** cuentan la investigación real: qué se esperaba, qué salió, cómo se buscó la causa, qué opciones había y qué se decidió. Leelos aunque a vos te salga todo bien: ahí está lo que se aprende.

---

# PARTE A — ANTES DE EMPEZAR

## A1. Cómo usar esta guía

Esta guía asume que **no sabés nada** de lo que vas a usar. Está pensada para aprender, no para copiar y pegar a ciegas.

**Cómo está armada cada fase**

1. **Objetivo** y **Por qué**: qué buscás y la razón de ingeniería.
2. **Notebook**: en cuál trabajás.
3. **Celda por celda**: cada celda tiene su código y cuatro partes: **Qué hace**, **Cómo leerlo** (parte por parte), **Cómo se usa** y **Debe pasar** (el resultado esperado).
4. **Estructura del notebook**: una tabla con sus celdas en orden, para que verifiques que pegaste todo. **El código completo de cada notebook está en el Anexo (Parte E), al final de la guía**: usalo recién cuando hayas entendido todas las celdas, para comparar con el tuyo.
5. **Errores comunes** y **Qué aprendiste**.

**Reglas de oro**

- No pases a la siguiente celda si la anterior dio error.
- No pases a la siguiente fase hasta que el "Debe pasar" te dé igual.
- Escribí con tus palabras, en un cuaderno aparte, qué hace cada celda. Si no podés explicarla, no la entendiste todavía.
- Cuando algo te dé error, **primero leé el mensaje completo** (la última línea suele decir qué pasó). Después podés pedirle ayuda a Genie Code (ver B3).

**Convenciones**

- `PEGÁ_ACÁ` marca un dato tuyo que tenés que reemplazar.
- `<TU_CORREO>` es tu correo de Databricks y `<WORKSPACE_URL>` la dirección de tu workspace (lo que ves en la barra del navegador hasta `.com`). Nunca los subas a GitHub.
- **Resultado real** marca lo que se obtuvo al ejecutar la celda en la prueba. Tus números pueden variar un poco cuando intervenga un modelo de IA.
- Los bloques con `%run`, `%sql` o `%pip` en la primera línea son **comandos mágicos** de notebook y van **solos en su celda**.

**Aviso importante si leés esta guía en PDF:** al convertir a PDF, a veces cambian las comillas (`"` por `“ ”`) y se pierden las sangrías (espacios al inicio de línea). Python **depende de la sangría** y no acepta comillas curvas. Copiá el código desde el archivo `.md` original o desde GitHub, no desde el PDF.

---

## A2. Cómo se trabaja en un notebook de Databricks (paso a paso)

Un **notebook** es un documento dividido en **celdas**. Cada celda contiene código que ejecutás por separado, y el resultado aparece justo debajo.

### Crear la carpeta y el primer notebook

1. En el menú lateral izquierdo hacé clic en **Workspace**.
2. Entrá a tu carpeta de usuario. Pulsá **Create** (o clic derecho) y elegí **Folder**. Nombre: `andes-incident-agent`.
3. Entrá a esa carpeta. Pulsá **Create** y elegí **Notebook**.
4. Poné el nombre del notebook (por ejemplo `00a_modelos`). El lenguaje por defecto debe ser **Python**.
5. Arriba a la derecha, en el selector de cómputo, elegí **Serverless** (en Free Edition es la única opción y suele venir elegida).

### Usar celdas

| Acción | Cómo |
|---|---|
| Escribir o pegar código | Hacé clic dentro de la celda y escribí/pegá |
| Ejecutar la celda | **Shift + Enter** (ejecuta y baja a la siguiente) o el botón ▶ de la celda |
| Agregar una celda | Pasá el mouse entre dos celdas (o debajo de la última): aparece **+ Code** |
| Borrar una celda | Menú de tres puntos de la celda → **Delete** |
| Ver una tabla | `display(df)` muestra un DataFrame como tabla; `print(...)` muestra texto |

### Qué son las líneas que empiezan con `%`

| Comando | Qué hace | Regla |
|---|---|---|
| `%run ./00_config` | Ejecuta otro notebook **en tu sesión**: sus variables y funciones quedan disponibles | Debe ir **sola** en su celda. `./` significa "en la misma carpeta" |
| `%sql` | Convierte la celda en SQL | Debe ser la **primera línea** de la celda |
| `%pip install paquete` | Instala una librería de Python | Va sola en su celda |

### Cosas que tenés que saber

- **La sesión se apaga sola** si pasás un rato sin usarla. Cuando eso pasa, **se pierden las variables** (lo que definiste con `=`), pero **las tablas y los archivos no se pierden**. Por eso al volver ejecutás primero la celda de `%run ./00_config`.
- Databricks **guarda solo** tus notebooks.
- **Un error en rojo** no rompe nada: leé la última línea, corregí y volvé a ejecutar.
- Ejecutar dos veces la misma celda de definición de funciones es inofensivo. Ejecutar dos veces una celda que **escribe datos** puede duplicarlos: en este proyecto el pipeline está diseñado para ser **idempotente** (ver glosario) justamente por eso.

### Cómo comprobar que pegaste bien

Después de explicar las celdas de cada notebook hay una tabla **"Estructura del notebook"** (qué celdas lleva y en qué orden). Cuando termines la guía, en el **Anexo (Parte E)** tenés el código completo de todos los notebooks para comparar. Incluye líneas `# COMMAND ----------` (separan celdas) y `# MAGIC` (así guarda Databricks los comandos mágicos en un archivo `.py`). **Si pegaste celda por celda, no escribas esas líneas a mano.** Existen para que, si querés, puedas guardar el bloque completo como un archivo `.py` e **importarlo** (Workspace → Create/Import → seleccioná el archivo) y comparar.

---

## A3. Python mínimo para leer el código de esta guía

Si ya sabés Python, saltealo. Si no, leé esto una vez: cada concepto aparece en el código.

| Concepto | Ejemplo | Qué significa |
|---|---|---|
| Variable | `MODEL = "databricks-xxx"` | Una caja con nombre que guarda un valor. Por convención, las constantes van en MAYÚSCULAS |
| Texto | `"hola"` | Entre comillas |
| Lista | `STORES = ["S01", "S02"]` | Varios valores en orden; se accede con `STORES[0]` |
| Diccionario | `{"batch_id": "B1", "n": 5}` | Pares clave→valor; se accede con `d["n"]` |
| Tupla | `("B1", "ok")` | Como una lista que no se modifica; sirve para agrupar |
| Función | `def sumar(a, b): return a + b` | Un bloque de código reutilizable. `def` la define, `return` devuelve el resultado |
| Parámetro con valor por defecto | `def f(x, dry_run=False)` | Si no lo pasás, usa `False` |
| f-string | `f"Hola {nombre}"` | Texto donde lo que va entre `{ }` se reemplaza por el valor |
| Importar | `import datetime as dt` | Trae una librería y le pone el apodo `dt` |
| Comprensión de lista | `[x*2 for x in lista]` | Crea una lista nueva transformando cada elemento |
| `for` | `for b in lista:` | Repite el bloque indentado para cada elemento |
| `if / elif / else` | `if x > 3:` | Ejecuta un bloque solo si se cumple la condición |
| `try / except` | `try: ... except Exception as e:` | Intenta ejecutar; si falla, **no se rompe todo**: ejecuta el bloque `except` |
| Sangría | 4 espacios al inicio | Define qué líneas pertenecen a un bloque. **Es obligatoria** |
| Comentario | `# esto no se ejecuta` | Nota para humanos |
| `print()` | `print("hola")` | Muestra texto en el resultado de la celda |
| `None` | `x = None` | "Nada / sin valor" |

En PySpark (la parte de datos) vas a ver:

| Concepto | Ejemplo | Qué significa |
|---|---|---|
| `spark` | `spark.sql("SELECT 1")` | La puerta de entrada a Spark; ya viene creada en el notebook |
| DataFrame | `df = spark.table("bronze_orders")` | Una tabla en memoria sobre la que operás |
| `F` | `from pyspark.sql import functions as F` | Caja de funciones de columnas: `F.col("amount")`, `F.count("*")`, etc. |
| `where` | `df.where(F.col("batch_id") == "B1")` | Filtra filas (como `WHERE` en SQL) |
| `withColumn` | `df.withColumn("nueva", ...)` | Agrega o reemplaza una columna |
| `groupBy().agg()` | `df.groupBy("x").agg(F.sum("y"))` | Agrupa y agrega (como `GROUP BY`) |
| `write.mode("append").saveAsTable("t")` | | Agrega las filas a la tabla `t` (la crea si no existe) |
| `.collect()` | `df.collect()` | Trae las filas a Python (solo para pocos datos) |
| `.count()` | `df.count()` | Cuenta filas |

---

## A4. Glosario (volvé cuando aparezca un término raro)

- **Pipeline de datos:** serie de pasos automáticos que mueven y transforman datos.
- **Medallion (Bronze/Silver/Gold):** capas. **Bronze** = crudo tal como llegó. **Silver** = limpio y validado. **Gold** = listo para negocio.
- **Lakehouse / Delta Lake:** almacenamiento de archivos con capacidades de base de datos. Delta permite `UPDATE` y `DELETE`.
- **Unity Catalog:** organiza todo como `catálogo.esquema.tabla` y controla permisos. **Volume:** carpeta gobernada para archivos (`/Volumes/...`).
- **Calidad de datos (DQ):** controles automáticos (¿nulos? ¿duplicados? ¿llegaron suficientes filas?).
- **Cuarentena:** tabla donde apartás las filas malas.
- **Circuit breaker (cortacircuitos):** si un control crítico falla, el pipeline se detiene en vez de cargar datos malos.
- **Idempotencia:** ejecutar algo dos veces deja el mismo resultado que una. Sin esto, un reintento duplica datos.
- **LLM:** modelo de lenguaje que genera texto.
- **Prompt / system prompt:** instrucciones al modelo; el *system prompt* fija su rol y reglas.
- **Tool calling:** el modelo no ejecuta código; **pide** que tu programa ejecute una función y le devolvés el resultado.
- **Agente:** un bucle donde el modelo decide qué herramienta pedir, recibe el resultado y decide el siguiente paso.
- **Embeddings:** convertir texto en números de modo que textos parecidos queden "cerca". Sirven para buscar por significado.
- **RAG:** buscar documentos relevantes y dárselos al modelo como contexto.
- **Runbook:** manual interno "si pasa X, hacé Y".
- **Human-in-the-loop (HITL):** una persona aprueba antes de que algo tenga efecto.
- **Tracing / MLflow:** registrar cada paso del agente / herramienta donde se guardan trazas y evaluaciones.
- **Scorer:** función que puntúa una respuesta. **LLM-juez:** otro modelo que califica lo que una regla simple no puede.
- **Eval gate:** si las métricas bajan de un umbral, el proceso falla.
- **Alucinación:** el modelo afirma algo que no es cierto o no está en los datos.
- **Guardrail:** barrera de seguridad implementada en código.
- **Serverless:** cómputo que Databricks prende y apaga por vos; no elegís ni administrás máquinas. **Ojo:** un notebook interactivo y un Job serverless pueden arrancar con librerías distintas.
- **Job:** una ejecución automática de uno o más notebooks (tareas), en orden, con avisos si falla.
- **Widget / parámetro de Job:** una cajita de texto arriba del notebook (`dbutils.widgets`). Un Job puede llenarla al ejecutar, sin editar el código.
- **Traza:** el registro paso a paso de lo que hizo el agente (cada llamada al modelo, cada herramienta, tiempos y tokens). Se ve en **Experiments**.
- **429 / QPS:** error de "demasiados pedidos". QPS = consultas por segundo: es un límite de **velocidad**, distinto de la cuota diaria.
- **DBU:** la unidad con la que Databricks cobra el cómputo y los modelos; se convierte a dólares con un precio por DBU.

---

## A5. Qué vas a construir

### En una frase

Un sistema que, cuando un pipeline falla o detecta datos raros, **investiga solo** (lee registros, consulta datos, busca en manuales internos), **propone una solución** y **espera la aprobación de una persona** antes de ejecutar nada.

### El problema de negocio (la historia que contás)

**AndesRetail** es una cadena ficticia de 8 sucursales. Cada noche cada sucursal envía un archivo de ventas. Un pipeline lo procesa y alimenta dashboards. Cuando algo falla, gerencia escribe "no hay datos de ayer", y el ingeniero de guardia pierde entre 30 minutos y 2 horas abriendo logs y recordando cómo se arregló la última vez. Casi siempre es una de unas pocas causas repetidas.

**Hipótesis:** si la investigación inicial la hace un agente y el ingeniero solo **revisa y aprueba**, el tiempo de resolución baja **sin perder control**.

### Escalera de autonomía (explicala en entrevistas)

| Nivel | Qué hace el sistema | Riesgo |
|---|---|---|
| L0 | Observa y avisa | Mínimo |
| L1 | Investiga y **propone** | Bajo (**este proyecto**) |
| L2 | Ejecuta acciones seguras **con aprobación** | Medio (**este proyecto, parte final**) |
| L3 | Ejecuta solo | Alto; solo para acciones reversibles y tras meses de evidencia |

### Resultado final

- Pipeline Bronze → Silver → Gold con controles de calidad y registro de cada ejecución.
- Inyector de fallas (6 tipos) con **respuesta correcta conocida**.
- Agente que diagnostica cada falla con herramientas limitadas.
- Cola de aprobación humana y ejecución solo de acciones en lista blanca.
- Evaluación automática de 28 casos (24 del catálogo + 4 de robustez), comparada contra un baseline sin IA.
- Trazas, métricas de costo/latencia y dashboard.
- Repositorio con README, diagrama y registro de decisiones.

### Arquitectura

```
 FUENTES (simuladas)            LAKEHOUSE EN DATABRICKS                     OPERACIÓN
 +-------------------+     +-----------------------------------+     +-------------------------+
 | Generador Python  | --> | Volume landing (CSV por lote)     |     | ops_pipeline_runs       |
 | + Inyector de     |     |        |                          | --> | ops_dq_results          |
 |   fallas (6 tipos)|     |        v                          |     | (registro de ejecución) |
 +-------------------+     | Bronze -> Silver -> Gold          |     +------------+------------+
                           |   (circuit breaker + cuarentena)  |                  |
                           +-----------------------------------+                  v
                                                                    +---------------------------+
   +--------------------+      +---------------------+              |  AGENTE (bucle LLM)       |
   | Runbooks (8 docs)  | <--> | Embeddings + coseno |  <---------> |  Tools:                   |
   +--------------------+      +---------------------+              |  - get_run_history        |
                                                                    |  - get_dq_results         |
   +--------------------+                                           |  - run_readonly_sql       |
   | MLflow: trazas +   | <-----------------------------------------|  - search_runbooks        |
   | evaluación + gate  |                                           |  - propose_fix (NO ejecuta)|
   +--------------------+                                           +-------------+-------------+
                                                                                  |
                          +-------------------------+   APROBAR / RECHAZAR  +-----v---------+
                          | ops_incident_proposals  | <-------------------- |  HUMANO       |
                          +------------+------------+                       +---------------+
                                       | APPROVED
                                       v
                          +-------------------------+
                          | apply_approved (lista   |
                          | blanca de acciones)     |
                          +-------------------------+
```

### Mapa de notebooks

| Notebook | Fase | Qué contiene |
|---|---|---|
| `00a_modelos` | 0 | Listar modelos y probarlos (descartable) |
| `00_config` | 1 | Configuración compartida: esquema, carpeta, modelos |
| `01_setup_tables` | 1 | Crea las tablas operativas |
| `02_generator` | 2 | Genera lotes de datos y fallas |
| `03_pipeline` | 3 | Funciones del pipeline (solo definiciones) |
| `03b_run_all` | 3 | Ejecuta el pipeline sobre todos los lotes |
| `03c_robustez` | 3c (nuevo) | 21 lotes con otras intensidades, casos borde e ids neutros |
| `04_runbooks` | 4 | Manuales para el agente |
| `05_tools` | 5 | Herramientas del agente (solo definiciones) |
| `05b_test_tools` | 5 | Prueba manual de cada herramienta |
| `06_agent` | 6 | El bucle del agente (solo definiciones) |
| `06b_test_agent` | 6 | Prueba del agente con un lote |
| `07a_investigate_pending` | 7 | El agente investiga los lotes fallados (automático) |
| `07b_review_and_apply` | 7 | Aprobación humana y ejecución segura (manual) |
| `08_eval` | 8 | Evaluación, compuerta y baseline |
| `08b_eval_neutral` | 8b (nuevo) | Evaluación con ids neutros, antes y después del refuerzo |
| `09_metrics` | 9 | Consultas para el dashboard |

---

# PARTE B — DECISIONES

## B1. Free Edition vs. trial de 14 días (la diferencia, en serio)

Databricks ofrece dos opciones gratuitas **muy distintas**. Confundirlas es la causa de muchos problemas.

| Aspecto | **Free Edition** | **Trial de 14 días (en Azure)** |
|---|---|---|
| **Qué es** | Versión limitada y permanente de la plataforma, pensada para aprender y hacer proyectos personales | Acceso a la plataforma completa para evaluarla en una empresa |
| **Duración** | Sin vencimiento (puede borrarse si queda inactiva mucho tiempo) | 14 días desde que empieza |
| **Costo** | Gratis, con **límites diarios de uso** (si te pasás, esperás a que se reinicie) | Créditos de uso de Databricks (la documentación dice "hasta USD 400"), **válidos 14 días**. Después se paga por uso |
| **Dónde se crea** | Registro en la web de Databricks; el workspace queda listo en minutos | En el **portal de Azure**: Create a resource → Azure Databricks → plan de precios **"Trial (Premium – 14-Days Free DBUs)"** |
| **Requisitos** | Email personal (Google, Microsoft o código por email) | Suscripción de Azure que **no sea la "Free Trial Subscription"** (tu pay-as-you-go sirve) y rol Contributor u Owner |
| **Cómputo** | **Solo serverless**; sin clusters propios; tamaño limitado | Clusters clásicos **y** serverless |
| **Internet saliente** | **Restringido** a una lista de dominios de confianza (no podés llamar a cualquier API externa; la documentación indica que verificar tu cuenta con LinkedIn puede habilitar más acceso: revisalo en tu cuenta) | Sin esa restricción (la configura el administrador, que sos vos) |
| **Uso permitido** | **No comercial / personal** | Comercial |
| **Datos** | La documentación avisa que Databricks se reserva el derecho de usar tus datos para entrenar: **usá solo datos sintéticos** | Podés conectar datos propios para pruebas |
| **Workspaces** | 1 workspace, 1 metastore, **sin consola de cuenta** | Varios workspaces, consola de cuenta |
| **Límites que importan acá** | 1 SQL warehouse tamaño 2X-Small; **máx. 5 tareas de job a la vez**; pocas Databricks Apps; sin R ni Scala; sin online tables, clean rooms ni funciones "legacy" | Plataforma completa |
| **Funciones de IA** | Modelos hospedados por Databricks con cuotas; algunas funciones (como Knowledge Assistant / Agent Bricks) bloqueadas o dependientes de verificar la cuenta | Todo disponible según región |
| **Soporte / SLA** | Ninguno | Según plan |
| **Cobros extra** | Ninguno | **La infraestructura de Azure (almacenamiento, redes, y máquinas si usás clusters clásicos) se cobra aparte.** Los créditos cubren el uso de Databricks (DBUs), no necesariamente todo lo de Azure |
| **Autenticación** | Solo email/Google/Microsoft | SSO y más |

### Cuál usar en cada momento de este proyecto

| Momento | Usá | Por qué |
|---|---|---|
| Fases 0 a 9 (construir, equivocarte, medir) | **Free Edition** | Cero costo; los errores no te cuestan plata |
| Grabar la demo final, probar sin la restricción de internet, o agregar CI/CD | **Trial** | Es la plataforma completa; te alcanza con pocos días |

### Antes de activar el trial (checklist)

1. Todo funciona de punta a punta en Free Edition.
2. Tenés el guion de la demo escrito.
3. En Azure **Cost Management** creaste un presupuesto con alertas (por ejemplo, 5 y 10 USD).
4. Vas a usar **serverless** y evitar clusters clásicos (las máquinas virtuales se cobran en Azure aparte).
5. Tu código está en **GitHub** (nunca dependas de que el workspace siga existiendo).
6. Al terminar, **eliminás el grupo de recursos** completo en Azure.

---

## B2. Modelos de IA: cuáles hay y cuál usar

### Qué es un "endpoint de modelo" en Databricks

Databricks aloja modelos de lenguaje ya entrenados y los expone como **endpoints** (direcciones a las que tu código manda una pregunta y recibe una respuesta). Los endpoints "pay-per-token" (pagás por uso, sin armar infraestructura) tienen nombres que empiezan con `databricks-`. Se ven en el menú **Serving**. Se usan con una interfaz compatible con la de OpenAI, por eso el código usa `client.chat.completions.create(...)`.

### Tipos de modelo (lo importante)

| Tipo | Qué hace | Lo usás para |
|---|---|---|
| **Chat** | Recibe mensajes y genera texto; algunos pueden pedir herramientas | El agente |
| **Embeddings** | Convierte texto en una lista de números | Buscar runbooks por significado |
| **De razonamiento** | Chat que "piensa" antes de responder (más lento y más tokens) | Casos difíciles; algunos permiten ajustar el esfuerzo (`reasoning_effort`) |

### Nombres que aparecen en la documentación oficial

**Pueden no estar disponibles en tu cuenta o región.** Por eso la Fase 0 te enseña a listarlos.

| Familia | Ejemplos de endpoint (según la documentación) | Notas |
|---|---|---|
| OpenAI open-weight (gpt-oss) | `databricks-gpt-oss-120b`, `databricks-gpt-oss-20b` | Admiten `reasoning_effort`. El 20b es más rápido y barato; el 120b, más capaz |
| Meta Llama | `databricks-meta-llama-3-3-70b-instruct` | Opción clásica y estable para llamadas a herramientas |
| Claude alojado por Databricks | `databricks-claude-sonnet-4` (aparece en los ejemplos oficiales de MLflow) | La documentación menciona soporte de *prompt caching* para estos modelos |
| GPT alojados por Databricks | `databricks-gpt-5-4` (aparece en la documentación de `ai_query`) | Revisá disponibilidad y costo |
| Embeddings | `databricks-gte-large-en`, `databricks-qwen3-embedding-0-6b`, `databricks-bge-large-en` | **`gte-large-en` es solo inglés**; tus runbooks están en español |

### Cómo elegir (criterios, en orden)

1. **Soporte de herramientas (obligatorio):** sin esto no hay agente. Lo comprobás en la Fase 0.
2. **Calidad al usar herramientas y razonar:** los modelos más grandes suelen acertar más, pero **no lo des por hecho: medilo con tu evaluación (Fase 8)**.
3. **Velocidad:** un agente hace varias llamadas por incidente; si cada una tarda 20 s, se vuelve pesado.
4. **Costo y cuota:** en Free Edition hay cuota diaria; en trial se paga por token. **Buscá el precio oficial; no lo supongas.**
5. **Disponibilidad:** el modelo tiene que aparecer en tu lista.

### Protocolo de elección en 15 minutos

1. Con el listado de la Fase 0, elegí **2 o 3 candidatos de chat** (uno grande y uno chico).
2. Cuando tengas el agente andando (Fase 6), corré los mismos 5 lotes con cada uno.
3. Anotá aciertos, segundos y tokens.
4. **Quedate con el más barato y rápido que acierte lo suficiente** (por ejemplo ≥ 80 %). Después, en la Fase 8, lo confirmás con los 28 casos.

### Embeddings: cómo elegir

- Probá con tus 9 runbooks: buscá "hay order_id repetidos" y mirá si el primer resultado es el runbook de duplicados.
- Si el modelo es solo inglés, a veces funciona igual, pero **un modelo multilingüe suele rendir mejor en español**. Verificá la descripción del endpoint en **Serving**.

### 🧪 Qué elegí en la prueba, y por qué (con mediciones reales)

La teoría de arriba está bien, pero **los modelos se eligen midiendo**. Esto es lo que se midió en este workspace (17/12/2026; 1 corrida por prueba salvo que se indique).

**Lo que había en la lista** (Fase 0, celda 3): 11 endpoints `databricks-`: 8 de chat (`gemma-3-12b`, `gpt-oss-120b`, `gpt-oss-20b`, `llama-4-maverick`, `meta-llama-3-1-8b-instruct`, `meta-llama-3-3-70b-instruct`, `qwen3-next-80b-a3b-instruct`, `qwen35-122b-a10b`) y 3 de embeddings (`bge-large-en`, `gte-large-en`, `qwen3-embedding-0-6b`). `meta-llama-3-1-8b-instruct` aparece en la lista pero **está retirado**: responde con error 400.

**Paso 1 — ¿Quién puede ser un agente?** Se probaron los 7 modelos de chat restantes con herramientas.

| Modelo | Acepta herramientas | Forzar una herramienta | Con `max_tokens` bajo | Tokens por llamada con herramientas |
|---|---|---|---|---|
| `gpt-oss-20b` | sí | sí | **respuesta vacía** (razona antes de contestar) | ~180–260 |
| `gpt-oss-120b` | sí | sí | respuesta vacía | ~190–260 |
| `meta-llama-3-3-70b-instruct` | sí | sí | OK | **~650–870** |
| `llama-4-maverick` | sí | sí | OK | ~335–515 |
| `qwen3-next-80b-a3b-instruct` | sí | **falla (400)** | OK | ~170–320 |
| `qwen35-122b-a10b` | sí | sí | devuelve el texto **como lista** | ~330–500 |
| `gemma-3-12b` | sí | sí | OK | ~440–660 |

Se eligieron 3 candidatos con perfiles distintos: el barato (`gpt-oss-20b`), el "clásico estable" (`llama-3-3-70b`) y el que menos tokens gastaba (`qwen3-next-80b`). `qwen35-122b` quedó afuera porque devuelve el texto en un formato que el código del agente descarta.

**Paso 2 — ¿Quién investiga bien?** (Fase 6, mismos 3 lotes por modelo)

| Modelo | Aciertos | Tokens por investigación |
|---|---|---|
| `gpt-oss-20b` | 3/3 | 3.410–6.710 |
| `meta-llama-3-3-70b-instruct` | 3/3 | ~8.740 |
| `qwen3-next-80b-a3b-instruct` | **0/3** | ~9.300–9.600 |

¿Por qué falló qwen3? **Mirando las trazas** (no el resultado final): investigaba bien, pero en el último paso, en vez de *pedir* la herramienta `propose_fix`, la **escribía como texto**: `propose_fix(batch_id="B-20261112-dup", ...)`. Para el código eso no es una llamada, así que no había propuesta. Es coherente con el paso 1, donde ya fallaba al forzarle una herramienta.

**Paso 3 — Confirmar con la evaluación grande** (Fase 8, 10 casos por modelo)

| Modelo | Causa | Acción | Consultó runbooks | Tokens prom. | Precio oficial (DBU por 1M tokens entrada / salida) |
|---|---|---|---|---|---|
| `gpt-oss-20b` | 1,00 | 0,70 | 0 de 10 | ~3.200 | 1,000 / 4,286 |
| `meta-llama-3-3-70b-instruct` | 1,00 | **1,00** | **10 de 10** | ~8.800 | 7,143 / 21,429 |

**Decisión: `gpt-oss-20b`**, y un refuerzo en código para que consulte los runbooks (Fase 8b). Con el refuerzo llega a 0,929–1,00 en acción, gastando ~7,4 mil tokens: casi lo mismo que Llama en tokens, pero **~7 veces más barato por token**. Llama era la alternativa razonable: acierta más "de fábrica" porque obedece mejor el prompt. Lo que aprendí: **elegir un modelo no es solo acierto y precio; también es cuánto obedece tus reglas.**

**Embeddings: `databricks-qwen3-embedding-0-6b`.** Se probaron 5 búsquedas en español contra los 9 runbooks:

| Modelo | Dimensión | Aciertos | Falló en |
|---|---|---|---|
| `gte-large-en` | 1024 | 4/5 | "cambiaron los nombres de las columnas" |
| `bge-large-en` | 1024 | 4/5 | "llegaron menos filas que siempre" |
| `qwen3-embedding-0-6b` | 1024 | **5/5** | — |

Los dos ejemplos de la guía original ("order_id repetidos" y "archivo no encontrado") los aciertan los tres: esa prueba **no alcanzaba para elegir**. Hubo que agregar búsquedas más difíciles para ver la diferencia.

### ¿Y las APIs externas (Anthropic, OpenAI)?

- **En Free Edition:** el internet saliente está restringido, así que el código no podría llamarlas (salvo que tu cuenta tenga habilitado más acceso).
- **En el trial:** sí se puede, guardando la clave en los **secretos** de Databricks (nunca escrita en el notebook) y pagando por separado a ese proveedor.
- **Para este proyecto no hace falta.** Los modelos alojados en Databricks alcanzan y simplifican todo.

### Qué evitar

- Modelos sin soporte de herramientas.
- El modelo más grande por defecto (más lento y gasta tu cuota).
- Temperaturas altas: dejá `temperature=0` para respuestas más estables.

---

## B3. ¿Esto se puede hacer con Genie? Diferencias

### Qué es Genie (según la documentación oficial, 16/12/2026)

La marca **Genie** agrupa cosas distintas. Las dos que importan acá:

1. **Genie Agents** (antes llamados *Genie Spaces*): un chat **sin código** para usuarios de negocio. Alguien técnico arma un "espacio" con tablas de Unity Catalog, descripciones, ejemplos de SQL, instrucciones y respuestas "confiables". El usuario pregunta en lenguaje natural y Genie **genera SQL, lo ejecuta y devuelve el resultado con un resumen**. Tiene benchmarks para medir su precisión y una API (en vista previa pública según la documentación).
2. **Genie Code**: el **asistente de código** dentro de notebooks y del editor SQL. En modo **Agent** puede planificar, generar y ejecutar celdas, usar los resultados para mejorar y corregir errores, pidiendo tu aprobación.

### ¿Se puede hacer este proyecto con Genie? Parcialmente

| Necesidad del proyecto | Genie Agent | Genie Code | Agente propio (este proyecto) |
|---|---|---|---|
| Preguntar "¿qué lotes fallaron ayer y cuántas filas traían?" | **Sí, es su fuerte** (SQL sobre tus tablas `ops_*`) | No es su función | Sí, pero con más trabajo |
| Consultar **tus runbooks** y recomendar una acción | Limitado: trabaja con metadatos, instrucciones y SQL de ejemplo que vos le cargás | No | **Sí** (búsqueda por significado) |
| **Proponer** una acción y dejarla en una **cola de aprobación** con auditoría | No: es un asistente de consulta | No | **Sí** |
| Ejecutar solo acciones de una **lista blanca** tras aprobar | No | Ejecuta código con tu aprobación, pero no como proceso de guardia | **Sí** |
| **Evaluar** tus diagnósticos contra casos con respuesta conocida | Sus benchmarks miden preguntas→SQL, no diagnósticos | No | **Sí** (Fase 8) |
| Escribir el código de los notebooks | No | **Sí** | No |
| Controlar costo, pasos y herramientas permitidas con precisión | Poco control | Poco control | **Total** |

### Conclusión: usalos juntos, cada uno en su rol

- **Genie Code = tu copiloto y tutor mientras construís.** Pedile: "explicame esta celda", "¿por qué falla esto?", "escribí una consulta que cuente filas por lote". Lo que te devuelva, **revisalo antes de ejecutar** (la propia documentación lo recomienda). Y recordá: tenés que poder explicar tu código sin él.
- **Genie Agent = capa de consulta opcional** para gerencia sobre las tablas `ops_*` ("¿cuántos incidentes hubo esta semana?").
- **Tu agente = la guardia**: investiga, propone, espera aprobación, se mide.

**Qué decir en una entrevista:** *"Usé un agente propio porque necesitaba herramientas con límites, una cola de aprobación humana, trazabilidad y evaluación de diagnósticos. Para preguntas ad-hoc de negocio usaría Genie."* Esa frase muestra criterio de arquitectura.

### Mini-experimento opcional (muy vendible, poco trabajo)

Cuando termines, creá un Genie Agent sobre `ops_pipeline_runs` y `ops_dq_results` (si aparece Genie en tu menú; la disponibilidad en Free Edition no la pude verificar) y hacele **las mismas 5 preguntas** que le hacés a tu agente ("¿por qué falló el lote X?"). Anotá en una tabla qué responde mejor cada uno. Es un "baseline" más para tu README.

---

## B4. Mejoras que suman valor **sin complejizar**

Cada una toma menos de 30 minutos y ya está integrada en las fases:

| Mejora | Dónde | Por qué suma |
|---|---|---|
| **Baseline sin IA** (un `if/else` sobre los controles que fallaron) | Fase 8 | Te dice si el agente realmente aporta. Es el argumento más honesto de tu proyecto |
| **Scorer de evidencia** (la evidencia nombra la señal que falló) | Fase 8 | Mide que el agente no "adivine bien" por casualidad |
| **Comparar 2 modelos con la misma evaluación** | Fase 8 | Tabla costo vs. calidad: justifica tu elección |
| **Tabla `ops_scenarios` con la respuesta correcta** | Fase 2 | Una sola fuente de verdad para evaluar |
| **Genie Agent como capa de consulta** | B3 | Muestra que sabés cuándo **no** construir algo propio |

**Qué NO agregar (todavía):** frameworks de agentes, bases vectoriales, Kafka, más tipos de falla, más herramientas. Primero terminá la evaluación con lo que hay; después mejorás con datos, no con intuición.

---

## B5. Cómo buscar y aprender de proyectos parecidos

### Palabras clave de búsqueda

| Qué buscás | Búsquedas (inglés suele dar más resultados) |
|---|---|
| El patrón general | `LLM agent root cause analysis data pipeline`, `incident triage agent`, `on-call copilot`, `AIOps LLM` |
| Databricks | `Databricks agent MLflow tracing evaluation`, `Databricks AI agent tool calling Unity Catalog`, `mlflow.genai.evaluate example` |
| Calidad de datos | `data observability LLM`, `data quality incident automation` |
| Evaluación | `LLM agent evaluation scorers`, `agent evaluation dataset ground truth` |
| Aprobación humana | `human in the loop agent approval`, `agent guardrails allowlist` |

### Dónde buscar

| Lugar | Cómo usarlo |
|---|---|
| **GitHub** | Buscá con filtros, por ejemplo: `databricks agent in:readme language:Python stars:>10 pushed:>2026-01-01`. Ordená por "recently updated" |
| **Databricks Demo Center (dbdemos)** | Demos instalables. En un notebook: `%pip install dbdemos` y luego `import dbdemos; dbdemos.install('ai-agent', catalog='...', schema='...')`. Ojo: algunos demos usan funciones en vista previa privada o que Free Edition no tiene |
| **Listas curadas (ej. "awesome-databricks-apps" en GitHub)** | Enlaces a ejemplos, plantillas y aceleradores |
| **Databricks Solution Accelerators / aceleradores de partners** | Arquitecturas completas de referencia |
| **Documentación de MLflow GenAI en Databricks** | Guías de tracing, evaluación y monitoreo con código |
| **Databricks Community (Free Edition Help)** | Problemas reales y soluciones |
| **YouTube** | Sesiones de Data + AI Summit sobre agentes y evaluación |
| **LinkedIn** | Buscá posts con "agent" + "data engineering" y mirá qué mencionan las ofertas de trabajo |

### Método: Leer → Desarmar → Comparar → Reconstruir

Para cada proyecto parecido (30–60 minutos):

1. **Leer** el README y el diagrama: ¿qué problema resuelve?
2. **Desarmar:** anotá herramientas del agente, entradas/salidas, guardrails, dónde está la aprobación humana.
3. **Buscar cómo evalúan.** Si no hay evaluación, es una demo, no un proyecto serio.
4. **Comparar:** anotá 3 ideas que adoptarías y 3 que no, **con el porqué**.
5. **Reconstruir con tus palabras.** Nunca copies código que no podés explicar línea por línea.

Ficha para cada proyecto que estudies:

| Campo | Tu anotación |
|---|---|
| Enlace y fecha del último cambio | |
| Problema que resuelve | |
| Herramientas del agente | |
| Guardrails / aprobación humana | |
| Cómo evalúa | |
| Qué haría distinto yo | |

### Señales de que un proyecto vale la pena estudiarlo

- README claro con diagrama.
- Evaluación con números.
- Commits recientes y que corra siguiendo el README.
- Licencia clara (si vas a inspirarte en código).

---

## B6. Herramientas del proyecto, por qué y alternativas

| Pieza | Elección | Por qué | Alternativas | Por qué no ahora |
|---|---|---|---|---|
| Plataforma | **Databricks** | Es lo que más piden; trae notebooks, jobs, MLflow, modelos y Unity Catalog juntos | Fabric, Synapse, Snowflake, AWS Glue | Tienen proyectos propios en tu plan; mezclar diluye el foco |
| Tablas | **Delta Lake + Unity Catalog** | Permite `UPDATE`/`DELETE` (idempotencia y aprobaciones) y permisos | Parquet suelto, Iceberg | Parquet no tiene transacciones |
| Procesamiento | **PySpark + Spark SQL** | Estándar de DE; escala | pandas, dbt | pandas no escala; dbt tiene su proyecto |
| Orquestación | **Databricks Jobs** | Incluido; alcanza para 3–4 tareas | Airflow, Data Factory | Requieren infraestructura aparte |
| Modelo | **Alojado en Databricks** | No sale a internet; sin claves; API compatible con OpenAI | APIs directas, modelos locales | Bloqueadas en Free Edition; los locales piden GPU/RAM |
| Agente | **Bucle propio (~60 líneas)** | Entendés cada paso | LangGraph, LangChain, Agent Framework | Esconden el bucle; migrar después es fácil |
| Búsqueda de runbooks | **Embeddings + coseno en memoria** | Son 8 documentos | Vector Search / AI Search, pgvector | Se justifican con cientos de documentos |
| Evaluación | **MLflow 3** | Integrado; trazas + scorers | LangSmith, Langfuse | Agregan cuentas y salida a internet |
| Aprobación | **Tabla + función `review()`** | Simple y auditable | App de Streamlit, Slack, Jira | Requieren apps o internet; son mejoras |
| Dashboard | **AI/BI Dashboard** | Sobre tablas, sin servidor extra | Power BI, Grafana | Conexión externa |

---

# PARTE C — CONSTRUCCIÓN

## Fase 0 — Cuentas, workspace y elección de modelos

**Estado: `PROBADO CON CAMBIOS`** — hacen falta 2 celdas nuevas al principio (instalar `openai` y `httpx`). Corrida real: `SUCCESS` en 103 s.

**Objetivo:** tener un workspace funcionando, un repositorio y **dos modelos probados** (uno de chat con herramientas y uno de embeddings).

**Por qué:** el error más común es construir todo y recién al final descubrir que el modelo elegido no soporta herramientas o no está disponible. Se verifica **antes**.

### Paso 1 — Crear la cuenta de Databricks Free Edition

1. Buscá "Databricks Free Edition" en tu navegador y entrá a la página oficial de registro.
2. Registrate con tu email personal (o con Google/Microsoft).
3. Esperá a que cargue tu workspace.
4. Si en el workspace te ofrece **verificar con LinkedIn**, es opcional: según la documentación, puede aumentar algunos límites. Hacelo solo si te sentís cómodo.

### Paso 2 — Crear el repositorio

En GitHub (tu cuenta de pruebas), creá un repositorio llamado `andes-incident-agent`. Todavía no subas nada.

### Paso 3 — Crear la carpeta y el notebook `00a_modelos`

Seguí **A2**. Creá la carpeta `andes-incident-agent` y adentro un notebook `00a_modelos` (Python, Serverless).

### Notebook `00a_modelos` (celda por celda)

#### Celda 1 — Instalar las librerías que faltan

🔧 **Cambio respecto de la guía original:** estas dos celdas no estaban. Sin ellas, la celda 4 falla con `ImportError: Open AI is not installed`.

```text
%pip install -q openai httpx
```

**Qué hace:** instala dos librerías de Python en el entorno de tu notebook: `openai` (el cliente "estilo OpenAI" con el que se habla con los modelos) y `httpx` (la librería de internet que `openai` usa por dentro).

**Cómo leerlo**

- `%pip`: comando mágico para instalar paquetes. Va **solo en su celda**.
- `install -q`: instala en modo silencioso (`-q` = *quiet*, menos texto).
- `openai httpx`: los dos paquetes, separados por espacio.

**Debe pasar:** termina sin error. Puede aparecer un aviso `Note: you may need to restart the kernel...`: es justo lo que hace la celda siguiente.

#### Celda 2 — Reiniciar Python

```python
dbutils.library.restartPython()
```

**Qué hace:** reinicia el intérprete de Python del notebook para que use las librerías recién instaladas.

**Por qué hace falta:** al instalar `openai` se actualizan otras librerías que Python **ya tenía cargadas en memoria** (por ejemplo `typing_extensions`). Si no reiniciás, conviven la versión vieja y la nueva y aparecen errores raros como `cannot import name 'Sentinel' from 'typing_extensions'`. **Ojo:** reiniciar borra todas las variables. Por eso estas celdas van **al principio**.

**Debe pasar:** no imprime nada.

#### Celda 3 — Listar los modelos que tenés disponibles

```python
from databricks.sdk import WorkspaceClient

w = WorkspaceClient()
endpoints = [e for e in w.serving_endpoints.list() if e.name.startswith("databricks-")]
for e in sorted(endpoints, key=lambda e: e.name):
    print(f"{e.name:55s} tarea: {getattr(e, 'task', None)}")
```

**Qué hace:** le pregunta a tu workspace qué endpoints de modelos hospedados por Databricks podés usar y los imprime.

**Cómo leerlo**

- `from databricks.sdk import WorkspaceClient`: trae la herramienta oficial de Python para hablar con tu workspace.
- `w = WorkspaceClient()`: crea el objeto que representa tu workspace. No pide contraseña: dentro de un notebook ya estás autenticado.
- `w.serving_endpoints.list()`: pide la lista de todos los endpoints.
- `[e for e in ... if e.name.startswith("databricks-")]`: se queda solo con los que tienen nombre que empieza con `databricks-` (los hospedados por Databricks).
- `sorted(..., key=lambda e: e.name)`: los ordena por nombre (`lambda` es una mini-función sin nombre).
- `f"{e.name:55s} ..."`: imprime el nombre alineado en 55 caracteres y, al lado, la **tarea** del modelo.
- `getattr(e, 'task', None)`: lee el atributo `task` si existe; si no, devuelve `None` (evita errores).

**Cómo se usa:** ejecutala una vez. Es de consulta; no cambia nada.

**Debe pasar:** una lista de nombres. Buscá entre ellos:

- tareas con **chat** (por ejemplo `llm/v1/chat`) → candidatos para el agente;
- tareas con **embeddings** (por ejemplo `llm/v1/embeddings`) → candidatos para buscar runbooks.

Anotá en papel **2 o 3 candidatos de chat** y **1 o 2 de embeddings** (consultá la tabla de B2 para elegir).

**Resultado real:** 11 endpoints (la lista completa está en B2, "Qué elegí en la prueba"). Ejemplo de las primeras líneas:

```text
databricks-bge-large-en                                 tarea: llm/v1/embeddings
databricks-gemma-3-12b                                  tarea: llm/v1/chat
databricks-gpt-oss-120b                                 tarea: llm/v1/chat
databricks-gpt-oss-20b                                  tarea: llm/v1/chat
```

**Ojo:** que un modelo aparezca en la lista no garantiza que funcione. `databricks-meta-llama-3-1-8b-instruct` aparece, pero está retirado y responde con error 400.

#### Celda 4 — Probar que un modelo de chat responde

```python
client = w.serving_endpoints.get_open_ai_client()
MODEL = "databricks-meta-llama-3-3-70b-instruct"   # el que probé; si tu lista difiere, poné uno de la tuya

r = client.chat.completions.create(
    model=MODEL,
    messages=[{"role": "user", "content": "Respondé solo con la palabra: hola"}],
    max_tokens=300,
)
print(r.choices[0].message.content)
print("Tokens usados:", r.usage)
```

**Qué hace:** manda una pregunta mínima al modelo y muestra la respuesta y los tokens consumidos.

**Cómo leerlo**

- `client`: un cliente "compatible con OpenAI" ya conectado a tu workspace. Por eso los métodos se llaman como en la librería de OpenAI.
- `MODEL = "..."`: el nombre del endpoint que elegiste en la celda 1. **Reemplazá el texto con comillas incluidas.**
- `messages=[{"role": "user", "content": "..."}]`: la conversación. `role: user` es lo que "dice" el usuario. Más adelante usaremos también `system` (reglas) y `tool` (resultados de herramientas).
- `max_tokens=300`: límite de longitud de la respuesta. Un *token* es un trozo de texto (más o menos 3/4 de palabra). Ponemos 300 porque los modelos de razonamiento gastan tokens "pensando" antes de responder; con un límite muy bajo podrían devolver vacío.
- `r.choices[0].message.content`: la primera respuesta del modelo, el texto.
- `r.usage`: cuántos tokens de entrada y salida se gastaron. Con esto calcularás costos más adelante.

**Debe pasar:** se imprime "hola" (o algo equivalente) y un resumen de tokens.

**Resultado real:**

```text
hola
Tokens usados: CompletionUsage(completion_tokens=3, prompt_tokens=44, total_tokens=47, ...)
```

**Ojo con los modelos que "razonan":** con `gpt-oss-20b` y `max_tokens=10` la respuesta sale **vacía**: el modelo se gasta esos tokens pensando antes de escribir. Con 300 responde bien. Si alguna vez ves `content` vacío, subí `max_tokens` antes de sospechar de otra cosa.

#### Celda 5 — Probar que el modelo **soporta herramientas**

```python
tools_test = [{
    "type": "function",
    "function": {
        "name": "obtener_hora",
        "description": "Devuelve la hora actual.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}]

r = client.chat.completions.create(
    model=MODEL,
    messages=[{"role": "user", "content": "¿Qué hora es? Usá la herramienta."}],
    tools=tools_test,
)
print(r.choices[0].message.tool_calls)
```

**Qué hace:** le "presenta" al modelo una herramienta ficticia y le pide usarla.

**Cómo leerlo**

- `tools_test`: una lista de herramientas. Cada una se describe con un diccionario: `name` (cómo se llama), `description` (para qué sirve: **el modelo decide leyendo esto**) y `parameters` (qué argumentos recibe, en formato JSON Schema).
- `"properties": {}`: esta herramienta no recibe argumentos.
- `tools=tools_test`: se la mostramos al modelo en esta llamada.
- `message.tool_calls`: si el modelo decide usar una herramienta, acá aparece **el pedido** (nombre y argumentos). **El modelo no ejecuta nada**: solo pide.

**Resultado real:** `[ChatCompletionMessageFunctionToolCall(id='call_...', function=Function(arguments='{}', name='obtener_hora'), type='function')]`. Fijate en `arguments='{}'`: el modelo pidió la herramienta sin argumentos, como corresponde.

**Debe pasar:** se imprime una lista con una llamada a `obtener_hora`. Si imprime `None`, ese modelo no soporta herramientas o no decidió usarla: probá otro candidato (volvé a la celda 2 cambiando `MODEL`).

#### Celda 6 — Probar el modelo de embeddings

```python
EMB_MODEL = "databricks-qwen3-embedding-0-6b"   # el elegido en la prueba (ver B2)

e = client.embeddings.create(model=EMB_MODEL, input=["hola mundo", "chau mundo"])
print(len(e.data), "vectores de", len(e.data[0].embedding), "números cada uno")
```

**Qué hace:** convierte dos frases en vectores (listas de números).

**Cómo leerlo:** `input=[...]` es la lista de textos; `e.data` trae un vector por texto; `len(e.data[0].embedding)` es la cantidad de números de cada vector (la "dimensión").

**Debe pasar:** `2 vectores de N números cada uno`, con N algo como 1024 o similar (depende del modelo).

**Resultado real:** `2 vectores de 1024 números cada uno`.

### Estructura del notebook `00a_modelos`

| Celda | Tipo | Qué contiene |
|---|---|---|
| 1 | `%pip` (sola en su celda) | Instalar `openai` y `httpx` |
| 2 | Python | Reiniciar Python |
| 3 | Python | Listar los modelos que tenés disponibles |
| 4 | Python | Probar que un modelo de chat responde |
| 5 | Python | Probar que el modelo **soporta herramientas** |
| 6 | Python | Probar el modelo de embeddings |

Total: **6 celdas**. El código completo está en el Anexo.

### Qué decidir al terminar la Fase 0

Anotá: **MODEL** (chat con herramientas) y **EMB_MODEL** (embeddings). Los vas a pegar en `00_config` en la Fase 1.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| La celda 1 imprime una lista vacía | Tu cuenta no tiene endpoints `databricks-` visibles | Mirá el menú **Serving** a mano; si no hay modelos, probá desde otro workspace (trial) |
| `RESOURCE_DOES_NOT_EXIST` | Nombre mal copiado | Copiá el nombre exacto de la lista |
| `tool_calls` da `None` | Modelo sin herramientas o que respondió en texto | Probá otro modelo de chat |
| La respuesta sale vacía | `max_tokens` muy bajo en un modelo de razonamiento | Subilo a 500 |
| Error 429 / límite | Cuota diaria agotada | Esperá el reinicio; probá un modelo más chico |
| `PERMISSION_DENIED` | Sin permiso sobre el endpoint | En trial, dale a tu usuario permiso `CAN_QUERY` |
| `ImportError: Open AI is not installed` | Falta el paquete `openai` | Celdas 1 y 2 de esta fase |
| `No module named 'httpx'` | Instalaste `openai` pero no `httpx` | `%pip install -q openai httpx` y reiniciar |
| `cannot import name 'Sentinel' from 'typing_extensions'` | Instalaste sin reiniciar Python | `dbutils.library.restartPython()` |
| `429 ... workspace QPS rate limit` | Demasiadas llamadas **por segundo** (no es la cuota diaria) | Esperá unos segundos entre llamadas |
| Error 400 con un modelo que aparece en la lista | Modelo retirado (pasó con `llama-3-1-8b`) | Usá otro de la lista |

### 🧪 Qué pasó cuando lo probé

**1. "No está instalado OpenAI".** La celda que crea el cliente falló con `ImportError: Open AI is not installed`. La función `get_open_ai_client()` existe en el SDK de Databricks, pero necesita la librería `openai`, que **no viene instalada** en serverless.

**2. Cómo llegué a la solución, intento por intento** (lo útil es el método):

| Intento | Qué probé | Qué pasó |
|---|---|---|
| 1 | `%pip install openai databricks-openai` (la librería oficial nueva) + reinicio | El trabajo quedó **colgado 25 minutos**. Cancelado. |
| 2 | Lo mismo, con solo 2 llamadas de prueba | Colgado más de 10 min. Eso descartó al modelo: el problema estaba en la instalación. |
| 3 | Solo `openai` + reinicio | `ModuleNotFoundError: No module named 'httpx'` |
| 4 | `openai` + `httpx` + reinicio | ✅ Funciona |

El método: **achicar el problema**. Cada intento sacaba una pieza hasta aislar la que fallaba. Un notebook chiquito de diagnóstico vale más que uno grande que se cuelga sin decir dónde.

**3. ¿Por qué a mano alcanzaba con `openai` y en un trabajo automático (Job) no?** El notebook interactivo y un Job serverless **no arrancan con el mismo entorno**. Medí el del Job: Python 3.11.10, `databricks-sdk` 0.40.0, **sin** `httpx` y **sin** MLflow completo (solo una versión mínima, `mlflow-skinny` 2.11.4). Por eso las dos librerías van juntas. Lección: **"funciona en mi notebook" no es "funciona en un Job"**. Probá en el mismo tipo de cómputo en el que va a correr.

**4. Otras opciones que había, y por qué no:**
- `databricks-openai` (la recomendación oficial más nueva): se colgó dos veces.
- El cliente de MLflow (ya viene instalado): no hay que instalar nada, pero el código deja de ser "estilo OpenAI", que es lo más usado en la industria.
- `pip install databricks-sdk[openai]`, como sugiere el mensaje de error: reinstala un paquete base del entorno; riesgoso.

**5. El primer `429`.** Midiendo los 7 modelos, tres llamadas seguidas en un segundo y medio dieron `429 REQUEST_LIMIT_EXCEEDED: Exceeded workspace QPS rate limit`. **QPS** = consultas por segundo: Free Edition limita la **velocidad**, no solo el total diario. Con una pausa de 4 s entre llamadas no volvió a aparecer en ~50 llamadas. Más adelante este límite explica por qué algunas investigaciones tardan ~60 s (Fase 6).

**Consumo real de esta fase:** ~300 tokens el notebook; ~16,8 mil tokens la medición de los 7 modelos.

**Qué aprendiste:** a verificar capacidades de un modelo antes de diseñar sobre él, qué es un token, qué es un endpoint y cómo se describe una herramienta.

---

## Fase 1 — Configuración compartida y tablas operativas

**Objetivo:** crear el esquema (la "carpeta de tablas"), el volumen (la carpeta de archivos) y las tablas donde se registran las ejecuciones y las propuestas.

**Por qué:** un proyecto de datos empieza por una estructura ordenada. **Separás datos de negocio de tablas operativas (`ops_*`)**: las operativas son las que el agente va a consultar para investigar. Además, centralizás toda la configuración en un notebook para no repetirla.

### Notebook `00_config`

Creá el notebook `00_config` en la misma carpeta. Tiene **2 celdas**: la primera instala lo que falta (nueva) y la segunda es la configuración de la guía original.

#### Celda 1 — Instalar lo que falta, solo si falta

🔧 **Cambio respecto de la guía original:** esta celda no existía. Leé el bloque "Qué pasó cuando lo probé" al final de la fase para entender por qué es así y no un simple `%pip`.

```python
# 0) Instalar lo que falta SOLO si falta (ver explicación en la guía):
#    el cliente de modelos (openai + httpx) y MLflow 3 (trazas y evaluación).
#    Si instaláramos y reiniciáramos siempre, cada "%run ./00_config" encadenado
#    borraría lo que definieron los notebooks anteriores.
import importlib.metadata as md, subprocess, sys

def _falta(paquete, version_minima=None):
    try:
        v = md.version(paquete)
    except md.PackageNotFoundError:
        return True
    return version_minima is not None and int(v.split(".")[0]) < version_minima

if _falta("openai") or _falta("httpx") or _falta("mlflow", 3):
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "openai", "httpx", "mlflow>=3"])
    dbutils.library.restartPython()
```

**Qué hace:** se fija si están instaladas tres librerías: `openai`, `httpx` y `mlflow` versión 3 o mayor. Si falta alguna, instala las tres y reinicia Python. Si ya están todas, **no hace nada**.

**Cómo leerlo**

- `import importlib.metadata as md`: una herramienta de Python para preguntar "¿qué versión de tal paquete está instalada?".
- `def _falta(paquete, version_minima=None)`: define una función propia. Devuelve `True` si el paquete falta, o si está pero su versión principal es menor a `version_minima`.
  - `md.version(paquete)`: devuelve la versión como texto, por ejemplo `"3.18.2"`. Si el paquete no está, lanza el error `PackageNotFoundError`.
  - `try: ... except ...: return True`: "intentá esto; si da ese error, devolvé `True`".
  - `int(v.split(".")[0])`: de `"3.18.2"` se queda con `"3"` y lo convierte en número.
- `if _falta(...) or _falta(...) or _falta(...)`: si falta **cualquiera** de las tres...
- `subprocess.check_call([sys.executable, "-m", "pip", "install", ...])`: ...ejecuta `pip install` desde Python. Es lo mismo que `%pip`, pero **dentro de un `if`** (los comandos mágicos `%` no se pueden poner dentro de un `if`).
- `dbutils.library.restartPython()`: reinicia Python para que use lo recién instalado.

**Cómo se usa:** no la tocás. La primera vez que algún notebook hace `%run ./00_config`, instala y reinicia (tarda ~1 minuto). Las siguientes veces pasa de largo en un segundo.

**Debe pasar:** la primera vez, un aviso de pip (`[notice] A new release of pip is available` es normal, ignoralo). Después, nada.

#### Celda 2 — Configuración

```python
from databricks.sdk import WorkspaceClient

# 1) Dónde van a vivir tus datos
CATALOG = "workspace"
SCHEMA = "andes_incident_test"

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
spark.sql(f"USE CATALOG {CATALOG}")
spark.sql(f"USE SCHEMA {SCHEMA}")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.{SCHEMA}.landing")
LANDING = f"/Volumes/{CATALOG}/{SCHEMA}/landing"

# 2) Qué modelos de IA vas a usar (los elegiste en la Fase 0)
MODEL = "databricks-gpt-oss-20b"
EMB_MODEL = "databricks-qwen3-embedding-0-6b"

# 3) Cliente para hablar con esos modelos
w = WorkspaceClient()
client = w.serving_endpoints.get_open_ai_client()

print("Catálogo:", CATALOG, "| Esquema:", SCHEMA)
print("Carpeta de archivos:", LANDING)
print("Modelo de chat:", MODEL, "| Embeddings:", EMB_MODEL)
```

**Qué hace:** deja todo listo para los demás notebooks: crea el esquema y el volumen, y define las variables que se reutilizan (`CATALOG`, `SCHEMA`, `LANDING`, `MODEL`, `EMB_MODEL`, `client`).

**Cómo leerlo**

- `CATALOG = "workspace"`: el catálogo donde vas a trabajar. En Free Edition se llama `workspace` (verificado). Si el tuyo se llama distinto (miralo en el menú **Catalog**), cambialo.
- `SCHEMA = "andes_incident_test"`: el nombre del esquema. 🔧 La guía original usaba `andes_incidentes`. En la prueba usé `andes_incident_test` para no mezclar con nada tuyo. **Podés usar el que quieras**: si lo cambiás, todo lo demás se adapta solo, porque los notebooks usan la variable y no el nombre escrito.
- `CREATE SCHEMA IF NOT EXISTS ...`: crea el esquema si no existe. `IF NOT EXISTS` hace que sea seguro ejecutarla muchas veces.
- `USE CATALOG` / `USE SCHEMA`: le dice a Spark "de ahora en más, cuando escriba `bronze_orders`, me refiero a `workspace.andes_incident_test.bronze_orders`". Gracias a esto no hay que escribir el nombre completo.
- `CREATE VOLUME ... landing`: crea una carpeta gobernada para guardar archivos.
- `LANDING = f"/Volumes/..."`: la ruta de esa carpeta. Los archivos del volumen se tratan como archivos de un disco normal.
- `MODEL = "databricks-gpt-oss-20b"`: el modelo de chat del agente. Por qué este y no otro: ver B2, "Qué elegí en la prueba". En las Fases 0 a 6 se probó primero con `databricks-meta-llama-3-3-70b-instruct`; el cambio se decidió después de comparar en la Fase 6.
- `EMB_MODEL = "databricks-qwen3-embedding-0-6b"`: el de embeddings, el único que acertó 5 de 5 búsquedas en español.
- `client`: el cliente de modelos (el mismo de la Fase 0).

**Cómo se usa:** este notebook **no se corre solo**: lo invocan los demás con `%run ./00_config`. Ejecutalo ahora una vez para crear el esquema y el volumen.

**Debe pasar:** las 3 líneas de `print` con tus valores. En **Catalog** ves el esquema y el volumen `landing`.

**Resultado real:**

```text
Catálogo: workspace | Esquema: andes_incident_test
Carpeta de archivos: /Volumes/workspace/andes_incident_test/landing
Modelo de chat: databricks-gpt-oss-20b | Embeddings: databricks-qwen3-embedding-0-6b
```

### Estructura del notebook `00_config`

| Celda | Tipo | Qué contiene |
|---|---|---|
| 1 | Python | Instalar lo que falta, solo si falta |
| 2 | Python | Configuración |

Total: **2 celdas**. El código completo está en el Anexo.

### Notebook `01_setup_tables`

Creá el notebook `01_setup_tables`.

#### Celda 1 — Traer la configuración

```text
%run ./00_config
```

**Qué hace:** ejecuta `00_config` dentro de esta sesión. Todas sus variables (`CATALOG`, `LANDING`, `client`…) quedan disponibles acá. **Va sola en su celda.**

#### Celda 2 — Crear las tablas operativas

```python
DDL = [
    """CREATE TABLE IF NOT EXISTS ops_pipeline_runs (
        batch_id STRING, task STRING, status STRING,
        started_at TIMESTAMP, ended_at TIMESTAMP,
        rows_in BIGINT, rows_out BIGINT,
        error_type STRING, error_message STRING)""",
    """CREATE TABLE IF NOT EXISTS ops_dq_results (
        batch_id STRING, check_name STRING, status STRING,
        metric DOUBLE, threshold DOUBLE, detail STRING, checked_at TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS ops_incident_proposals (
        proposal_id STRING, batch_id STRING, root_cause STRING, confidence DOUBLE,
        evidence STRING, action STRING, risk STRING, status STRING,
        created_at TIMESTAMP, reviewed_by STRING, reviewed_at TIMESTAMP, review_comment STRING)""",
    """CREATE TABLE IF NOT EXISTS ops_agent_audit (
        audit_id STRING, batch_id STRING, started_at TIMESTAMP, duration_s DOUBLE,
        steps INT, tools_called STRING, prompt_tokens BIGINT, completion_tokens BIGINT,
        outcome STRING)""",
    """CREATE TABLE IF NOT EXISTS ops_runbooks (
        runbook_id STRING, title STRING, symptoms STRING, steps STRING, safe_action STRING)""",
]
for stmt in DDL:
    spark.sql(stmt)

display(spark.sql("SHOW TABLES"))
```

**Qué hace:** crea 5 tablas vacías.

**Para qué sirve cada tabla**

| Tabla | Qué guarda | Quién la usa |
|---|---|---|
| `ops_pipeline_runs` | Una fila por tarea ejecutada de cada lote: estado, filas, error | Pipeline (escribe) y agente (lee) |
| `ops_dq_results` | Una fila por control de calidad: nombre, resultado, métrica y umbral | Pipeline y agente |
| `ops_incident_proposals` | Propuestas del agente y su estado de aprobación | Agente (escribe) y humano (revisa) |
| `ops_agent_audit` | Una fila por investigación: duración, pasos, tokens | Métricas de costo |
| `ops_runbooks` | Los manuales | Agente |

**Cómo leerlo**

- `DDL = [ ... ]`: una lista con 5 textos SQL. Los textos entre `"""` pueden ocupar varias líneas.
- `CREATE TABLE IF NOT EXISTS`: crea la tabla solo si no existe.
- Tipos de columna: `STRING` texto, `TIMESTAMP` fecha y hora, `BIGINT` entero grande, `DOUBLE` decimal, `INT` entero.
- `for stmt in DDL: spark.sql(stmt)`: ejecuta cada instrucción, una por una.
- `display(spark.sql("SHOW TABLES"))`: muestra las tablas del esquema.

**Debe pasar:** una tabla con 5 filas (`ops_*`).

**Resultado real:** `SUCCESS` en 42 s. Se verificaron las 5 tablas (con 9, 7, 12, 9 y 5 columnas) y el volumen `landing`. Ejecutado dos veces seguidas: no da error ni duplica nada (eso es lo que garantiza `IF NOT EXISTS`).

### Estructura del notebook `01_setup_tables`

| Celda | Tipo | Qué contiene |
|---|---|---|
| 1 | `%run` (sola en su celda) | `%run ./00_config` |
| 2 | Python | Crear las tablas operativas |

Total: **2 celdas**. El código completo está en el Anexo.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| `PERMISSION_DENIED` al crear el esquema | Sin permiso en ese catálogo | En **Catalog**, mirá qué catálogos podés usar y cambiá `CATALOG` |
| `Catalog 'workspace' not found` | Tu catálogo por defecto tiene otro nombre | Cambiá `CATALOG` |
| `%run` no encuentra el notebook | Está en otra carpeta o mal escrito | Deben estar en la misma carpeta; `%run ./00_config` |
| `NameError: LANDING` | Se perdió la sesión o falta el `%run` | Ejecutá primero la celda del `%run ./00_config` |

**Qué aprendiste:** el modelo `catálogo.esquema.tabla` de Unity Catalog, volúmenes, `IF NOT EXISTS`, y por qué separás tablas operativas de las de negocio.

### 🧪 Qué pasó cuando lo probé

**Estado: `PROBADO CON CAMBIOS`.**

**El problema que se veía venir.** Hay que instalar `openai` y `httpx` (Fase 0). Como todos los notebooks empiezan con `%run ./00_config`, la instalación tiene que vivir acá. Lo obvio era una celda con `%pip install` y otra con el reinicio, igual que en la Fase 0. Probé las variantes:

| Intento | Qué probé | Qué pasó |
|---|---|---|
| 1 | `%pip install -q openai httpx` **sin** reinicio | `ImportError: cannot import name 'Sentinel' from 'typing_extensions'`. Instalar `openai` actualiza `pydantic`, que choca con la versión vieja de `typing_extensions` que Python ya tenía cargada en memoria. |
| 2 | `%pip` + `restartPython()` | ✅ Funciona (72 s) |
| 3 | Instalación **condicional** (la celda 1 de arriba) | ✅ Funciona y además no borra nada |

**¿Por qué no quedarse con el intento 2?** Leyendo los notebooks que vienen: `08_eval` hace `%run ./00_config`, después `%run ./03_pipeline` (que a su vez corre `00_config`), después `%run ./05_tools` (otra vez `00_config`)... Si cada `00_config` reiniciara Python, **cada reinicio borraría lo que definieron los anteriores**: las funciones del pipeline desaparecerían al cargar las herramientas. El problema todavía no había ocurrido, pero se veía leyendo el código.

**Cómo lo verifiqué:** un notebook de prueba con dos `%run ./00_config` seguidos y, en el medio, una variable y una función definidas a mano. Después del segundo `%run`, las dos seguían existiendo. ✅

**Por qué `mlflow>=3` también está acá:** en la Fase 6, el agente usa `@mlflow.trace`, que no existe en el MLflow mínimo que trae un Job serverless (`mlflow-skinny` 2.11.4). Se agregó a la misma condición. Versión que se instaló en la prueba: 3.18.2.

**Lo que aprendí:** un problema que todavía no ocurrió, pero que se ve venir leyendo el código, es mucho más barato de arreglar antes.

**Consumo real:** 0 tokens de modelos; 4 corridas de 33–72 s.

---

## Fase 2 — Generador de datos y catálogo de fallas

**Estado: `PROBADO`** — sin cambios en el código. Corrida real: `SUCCESS` en 41–52 s.

**Objetivo:** producir archivos de ventas "realistas" y poder **romperlos a propósito**, de forma reproducible, sabiendo cuál es la respuesta correcta de cada falla.

**Por qué:** no tenés una empresa real. Con un generador con fallas conocidas obtenés (1) pipelines que **se rompen de verdad** y (2) **respuestas correctas conocidas** para evaluar al agente. Casi nadie evalúa: te diferencia.

### El catálogo de fallas

| Falla | Qué le hacemos al archivo | Cómo se manifiesta | Causa correcta | Acción correcta |
|---|---|---|---|---|
| `schema_drift` | Renombramos `amount` a `total_amount` | `ingest_bronze` falla con `SchemaError` | `schema_drift` | `REQUEST_SOURCE_RESEND` |
| `duplicates` | Repetimos 8 % de las filas | Control `dup_rate` en FAIL | `duplicates` | `DEDUPLICATE_BATCH` |
| `null_keys` | 3 % de filas sin `order_id` | Control `null_key_rate` en FAIL | `null_keys` | `QUARANTINE_BAD_ROWS` |
| `late_data` | Fechas de hace 5 días | Control `max_lag_days` en FAIL | `late_data` | `ESCALATE_TO_HUMAN` |
| `volume_drop` | Solo 40 filas en vez de ~1000 | Control `min_rows` en FAIL | `volume_drop` | `REQUEST_SOURCE_RESEND` |
| `bad_type` | 10 % de montos con texto "N/A" | Control `bad_type_rate` en FAIL | `bad_type` | `QUARANTINE_BAD_ROWS` |

`late_data` se escala a una persona a propósito: cargar datos viejos puede pisar reportes ya enviados, es una **decisión de negocio**. Un buen agente sabe **cuándo no decidir**.

### Notebook `02_generator`

#### Celda 1 — Traer la configuración

```text
%run ./00_config
```

#### Celda 2 — Constantes y respuestas correctas

```python
import csv
import datetime as dt
import os
import random

STORES = [f"S{n:02d}" for n in range(1, 9)]
FAULTS = ["schema_drift", "duplicates", "null_keys", "late_data", "volume_drop", "bad_type"]

# Respuesta correcta conocida para cada falla: (causa raíz, acción)
EXPECTED = {
    "schema_drift": ("schema_drift", "REQUEST_SOURCE_RESEND"),
    "duplicates": ("duplicates", "DEDUPLICATE_BATCH"),
    "null_keys": ("null_keys", "QUARANTINE_BAD_ROWS"),
    "late_data": ("late_data", "ESCALATE_TO_HUMAN"),
    "volume_drop": ("volume_drop", "REQUEST_SOURCE_RESEND"),
    "bad_type": ("bad_type", "QUARANTINE_BAD_ROWS"),
}
```

**Qué hace:** importa las librerías y define los datos fijos del escenario.

**Cómo leerlo**

- `import csv, datetime as dt, os, random`: librerías de escritura de CSV, fechas, archivos/carpetas y números aleatorios.
- `STORES = [f"S{n:02d}" for n in range(1, 9)]`: comprensión de lista. `range(1, 9)` produce 1…8; `f"S{n:02d}"` formatea con dos dígitos → `S01 … S08`. Son las 8 sucursales.
- `FAULTS`: nombres de las 6 fallas.
- `EXPECTED`: diccionario "falla → (causa, acción) correctas". **Es tu respuesta correcta para la evaluación.**

#### Celda 3 — La función que genera un lote

```python
def make_batch(batch_id, day, fault=None, n_rows=1000, seed=0):
    """Genera un CSV de ventas del día `day`. Si `fault` no es None, lo rompe a propósito."""
    rnd = random.Random(seed)
    rows = [
        {
            "order_id": f"{day:%Y%m%d}-{i:05d}",
            "store_id": rnd.choice(STORES),
            "order_date": day.isoformat(),
            "customer_id": f"C{rnd.randint(1, 5000):05d}",
            "amount": round(rnd.uniform(5, 300), 2),
        }
        for i in range(n_rows)
    ]
    cols = ["order_id", "store_id", "order_date", "customer_id", "amount"]

    if fault == "duplicates":
        rows += rnd.sample(rows, int(0.08 * n_rows))
    elif fault == "null_keys":
        for r in rnd.sample(rows, int(0.03 * n_rows)):
            r["order_id"] = ""
    elif fault == "late_data":
        for r in rows:
            r["order_date"] = (day - dt.timedelta(days=5)).isoformat()
    elif fault == "volume_drop":
        rows = rows[:40]
    elif fault == "bad_type":
        for r in rnd.sample(rows, int(0.10 * n_rows)):
            r["amount"] = "N/A"
    elif fault == "schema_drift":
        for r in rows:
            r["total_amount"] = r.pop("amount")
        cols = ["order_id", "store_id", "order_date", "customer_id", "total_amount"]

    folder = f"{LANDING}/{batch_id}"
    os.makedirs(folder, exist_ok=True)
    with open(f"{folder}/orders.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        writer.writerows(rows)
    return folder
```

**Qué hace:** define la función `make_batch`. **Todavía no genera nada**: definir una función solo la "enseña" a Python. Se ejecuta cuando la llamás (celda 4).

**Cómo leerlo, parte por parte**

- `def make_batch(batch_id, day, fault=None, n_rows=1000, seed=0)`: recibe el identificador del lote, el día, la falla a aplicar (o `None` si es un lote sano), cuántas filas y una **semilla**.
- `rnd = random.Random(seed)`: generador de números aleatorios **con semilla**: misma semilla → mismos números. Hace el generador **reproducible**.
- `rows = [ {...} for i in range(n_rows) ]`: crea 1000 diccionarios, uno por venta. `f"{day:%Y%m%d}-{i:05d}"` genera ids como `20261101-00007`.
- `rnd.choice(STORES)`: elige una sucursal al azar. `rnd.uniform(5, 300)`: un monto entre 5 y 300.
- `cols`: el orden de las columnas del archivo.
- Bloque `if / elif`: según `fault`, modifica las filas:
  - `duplicates`: `rnd.sample(rows, k)` toma `k` filas al azar y las **agrega otra vez**.
  - `null_keys`: vacía el `order_id` de 3 % de las filas.
  - `late_data`: pone todas las fechas 5 días atrás (`dt.timedelta`).
  - `volume_drop`: se queda solo con las primeras 40 filas.
  - `bad_type`: reemplaza el monto por `"N/A"` en 10 % de las filas.
  - `schema_drift`: renombra la columna `amount` a `total_amount`.
- `os.makedirs(folder, exist_ok=True)`: crea la carpeta del lote (no falla si ya existe).
- `with open(...) as f:`: abre el archivo y lo cierra solo al terminar.
- `csv.DictWriter`: escribe diccionarios como filas de CSV. `writeheader()` escribe los nombres de columna; `writerows(rows)`, todas las filas.

**Cómo se usa:** `make_batch("B-20261101-ok", dt.date(2026, 11, 1))` crea un lote sano. Con `fault="duplicates"`, uno roto.

#### Celda 4 — Generar los 30 lotes

```python
scenarios = []   # lista de (batch_id, fault)
day0 = dt.date(2026, 11, 1)

# 6 lotes sanos
for k in range(6):
    day = day0 + dt.timedelta(days=k)
    bid = f"B-{day:%Y%m%d}-ok"
    make_batch(bid, day, fault=None, seed=k)
    scenarios.append((bid, None))

# 24 lotes con falla: 4 variantes de cada tipo
for v in range(4):
    for k, fault in enumerate(FAULTS):
        day = day0 + dt.timedelta(days=10 + v * 6 + k)
        bid = f"B-{day:%Y%m%d}-{fault[:3]}"
        make_batch(bid, day, fault=fault, seed=100 + v * 10 + k)
        scenarios.append((bid, fault))

print(len(scenarios), "lotes generados")
```

**Qué hace:** llama a `make_batch` 30 veces: 6 sanos y 24 con falla (4 variantes de cada una).

**Cómo leerlo**

- `scenarios = []`: lista vacía donde guardamos `(identificador, falla)`.
- `day0 + dt.timedelta(days=k)`: suma `k` días a una fecha.
- `for v in range(4): for k, fault in enumerate(FAULTS):` dos bucles anidados: 4 variantes × 6 fallas. `enumerate` da el número de orden `k` y el valor.
- `bid = f"B-{day:%Y%m%d}-{fault[:3]}"`: el identificador contiene la fecha del lote (el pipeline la lee de ahí) y las 3 primeras letras de la falla. Ejemplo: `B-20261111-sch`.
- `day = day0 + 10 + v*6 + k`: garantiza que **cada lote cae en un día distinto**, así los identificadores no se repiten.
- `seed=100 + v*10 + k`: semilla distinta por lote, pero fija: siempre se regenera igual.

**Debe pasar:** `30 lotes generados`.

**Resultado real:** `30 lotes generados`.

#### Celda 5 — Guardar la respuesta correcta en una tabla

```python
rows = []
for bid, fault in scenarios:
    cause, action = EXPECTED.get(fault, (None, None))
    rows.append((bid, fault, cause, action))

schema = "batch_id string, fault string, expected_root_cause string, expected_action string"
spark.createDataFrame(rows, schema).write.mode("overwrite").saveAsTable("ops_scenarios")
display(spark.table("ops_scenarios").orderBy("batch_id"))
```

**Qué hace:** guarda en la tabla `ops_scenarios` cada lote con su falla y su respuesta correcta.

**Por qué:** así los demás notebooks no necesitan regenerar datos; leen la lista desde la tabla. Es tu **"ground truth"** (verdad conocida).

**Cómo leerlo:** `EXPECTED.get(fault, (None, None))` busca la falla en el diccionario; si el lote es sano (`fault = None`), devuelve `(None, None)`. `createDataFrame(filas, esquema)` arma un DataFrame; `mode("overwrite")` reemplaza la tabla completa (por eso podés regenerar sin duplicar).

**Debe pasar:** una tabla de 30 filas; las 6 primeras (sanas) tienen causa y acción vacías.

**Resultado real:** 30 filas: 6 sanas (sin causa) y 4 de cada una de las 6 fallas. Los 30 `batch_id` son únicos.

#### Celda 6 — Mirar un archivo generado (para entender qué recibe el pipeline)

```python
lote = [b for b, f in scenarios if f == "null_keys"][0]
with open(f"{LANDING}/{lote}/orders.csv") as f:
    for i, line in enumerate(f):
        print(line.strip())
        if i >= 5:
            break
print("Archivo:", f"{LANDING}/{lote}/orders.csv")
```

**Qué hace:** imprime las primeras líneas del CSV de un lote con claves nulas. Fijate que algunas filas empiezan con una coma (el `order_id` está vacío).

**Cómo leerlo:** `[b for b, f in scenarios if f == "null_keys"][0]` filtra los lotes con esa falla y toma el primero. `enumerate(f)` numera las líneas; el `break` corta tras 6.

### Estructura del notebook `02_generator`

| Celda | Tipo | Qué contiene |
|---|---|---|
| 1 | `%run` (sola en su celda) | `%run ./00_config` |
| 2 | Python | Constantes y respuestas correctas |
| 3 | Python | La función que genera un lote |
| 4 | Python | Generar los 30 lotes |
| 5 | Python | Guardar la respuesta correcta en una tabla |
| 6 | Python | Mirar un archivo generado (para entender qué recibe el pipeline) |

Total: **6 celdas**. El código completo está en el Anexo.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| `FileNotFoundError` en `/Volumes/...` | El volumen no existe | Ejecutá `00_config` |
| `NameError: LANDING` | Falta el `%run ./00_config` | Ponelo solo en la celda 1 |
| `NameError: make_batch` | No ejecutaste la celda 3 | Ejecutá las celdas en orden |
| Identificadores repetidos | Dos lotes cayeron el mismo día | Revisá `day = day0 + ...` |
| Duplicó todo al reejecutar | No debería: los archivos se sobrescriben y la tabla se reemplaza | Si ves duplicados, revisá que no hayas cambiado el modo `overwrite` |

**Qué aprendiste:** datos sintéticos **reproducibles** (semilla), ground truth, diseñar fallas realistas y escribir archivos en un Volume.

### 🧪 Qué pasó cuando lo probé

**Estado: `PROBADO`.** La celda 6 mostró el archivo del lote de nulos, con la primera fila sin `order_id`:

```text
order_id,store_id,order_date,customer_id,amount
,S03,2026-11-13,C02935,55.06
20261113-00001,S03,2026-11-13,C03149,91.38
...
Archivo: /Volumes/workspace/andes_incident_test/landing/B-20261113-nul/orders.csv
```

**Verifiqué cada falla abriendo los 30 archivos** (no alcanza con que el notebook diga "30 lotes"):

| Falla | Lo que dice el catálogo | Lo que tenían los archivos |
|---|---|---|
| sano | 1000 filas limpias | 1000 filas, 0 problemas |
| `duplicates` | ~8 % de filas repetidas | 1080 filas (80 duplicadas) |
| `null_keys` | ~3 % sin `order_id` | 30 ids vacíos |
| `bad_type` | ~10 % de montos `N/A` | 100 `N/A` |
| `volume_drop` | muchas menos filas | 40 filas |
| `late_data` | fechas viejas | fechas 5 días antes del lote |
| `schema_drift` | columna renombrada | `amount` → `total_amount` |

**¿Es reproducible?** Corrí el generador dos veces y comparé la huella digital (md5) de los 30 archivos: **idénticos byte a byte**, y `ops_scenarios` siguió con 30 filas (no se duplicó).

**Una pregunta que vale oro (la hice durante la prueba):** *"¿Los datos no estarán hechos para que pasen las pruebas?"*. Cambiar la semilla prueba poco: cambia **qué** filas se rompen, pero las tasas son siempre las mismas (8 %, 3 %, 10 %...). Además apareció algo más serio: los ids **delatan la respuesta** (`B-20261112-dup`, `-nul`, `-lat`...). El agente recibe el id, así que un modelo podría "acertar" leyendo el nombre sin investigar. De esa pregunta salieron dos cosas de esta guía: el conjunto de robustez (Fase 3c) y la evaluación con ids neutros (Fase 8b).

---

## Fase 3 — El pipeline con registro, controles de calidad y cortacircuitos

**Estado: `PROBADO`** con los 30 lotes de la guía, sin cambios. Después, el conjunto de robustez (Fase 3c) encontró un bug en `ingest_bronze`: el código de abajo **ya trae el arreglo** (marcado con 🔧).

**Objetivo:** procesar cada lote por Bronze → Silver → Gold, **registrando todo** y deteniéndose si los datos son sospechosos.

**Por qué:** el agente no puede investigar lo que nadie registró. **La calidad de un agente de incidentes depende de la calidad de los registros que le dejás.** El cortacircuitos es una práctica real: mejor no cargar que cargar datos malos sin que nadie lo note.

### Reglas de diseño

1. **Idempotente:** antes de escribir un lote, se borra lo que ese lote ya hubiera escrito. Correrlo dos veces da lo mismo.
2. **Todo se registra** en `ops_pipeline_runs` y `ops_dq_results`.
3. **Bronze guarda todo como texto** (crudo). Los tipos se convierten en Silver, donde se pueden apartar filas malas.
4. **Si un control falla, no se carga Silver**, salvo reproceso forzado y aprobado (Fase 7).

### Estados que verás

| Estado | Significa |
|---|---|
| `SUCCESS` | La tarea terminó bien |
| `FAILED` | Error de ejecución (excepción) |
| `DQ_FAILED` | Los datos no pasaron un control de calidad |
| `SKIPPED` | No se ejecutó porque una tarea anterior falló |

### Notebook `03_pipeline` (solo definiciones)

Este notebook **solo define funciones**; no procesa nada. Se ejecuta con `%run` desde otros.

#### Celda 1 — Configuración

```text
%run ./00_config
```

#### Celda 2 — Constantes y funciones de registro

```python
import datetime as dt
from pyspark.sql import functions as F

BRONZE_COLS = ["order_id", "store_id", "order_date", "customer_id", "amount"]  # orden fijo
EXPECTED_COLS = set(BRONZE_COLS)
MIN_ROWS = 500
THRESHOLDS = {"null_key_rate": 0.001, "bad_type_rate": 0.01, "dup_rate": 0.01, "max_lag_days": 2}


class SchemaError(Exception):
    pass


def now():
    return dt.datetime.utcnow()


def log_run(batch_id, task, status, started, rows_in=None, rows_out=None, err=None):
    row = [(batch_id, task, status, started, now(), rows_in, rows_out,
            type(err).__name__ if err else None,
            str(err)[:2000] if err else None)]
    schema = ("batch_id string, task string, status string, started_at timestamp, "
              "ended_at timestamp, rows_in long, rows_out long, error_type string, error_message string")
    spark.createDataFrame(row, schema).write.mode("append").saveAsTable("ops_pipeline_runs")


def log_dq(batch_id, check, ok, metric, threshold, detail="", status=None):
    row = [(batch_id, check, status or ("PASS" if ok else "FAIL"), float(metric), float(threshold), detail, now())]
    schema = ("batch_id string, check_name string, status string, metric double, "
              "threshold double, detail string, checked_at timestamp")
    spark.createDataFrame(row, schema).write.mode("append").saveAsTable("ops_dq_results")


def clear_batch(table, batch_id):
    """Borra lo que este lote haya escrito antes (esto hace al pipeline idempotente)."""
    if spark.catalog.tableExists(table):
        spark.sql(f"DELETE FROM {table} WHERE batch_id = '{batch_id}'")
```

**Qué hace:** define los valores de referencia, una clase de error propia y tres funciones auxiliares.

**Cómo leerlo**

- `BRONZE_COLS`: la lista ordenada de las columnas que **debe** traer el archivo. 🔧 Nueva: se usa para quedarse solo con esas columnas (ver celda 3).
- `EXPECTED_COLS = set(BRONZE_COLS)`: las mismas, como *set* (`{ }`), una colección sin orden ni repetidos. Sirve para comparar columnas fácilmente ("¿cuáles faltan?").
- `MIN_ROWS = 500`: menos filas que esto = sospechoso.
- `THRESHOLDS`: umbrales de los controles. `null_key_rate: 0.001` significa "hasta 0,1 % de claves nulas".
- `class SchemaError(Exception): pass`: crea un tipo de error propio, para distinguir "cambió el esquema" de otros errores. `pass` significa "no hace nada más".
- `now()`: devuelve la hora actual en UTC (el huso horario universal; en Argentina son 3 horas más que tu hora local).
- `log_run(...)`: **agrega una fila a `ops_pipeline_runs`**.
  - `type(err).__name__ if err else None`: si hay un error, guarda su tipo (por ejemplo `SchemaError`); si no, `None`.
  - `str(err)[:2000]`: guarda el mensaje, recortado a 2000 caracteres.
- `log_dq(...)`: **agrega una fila a `ops_dq_results`**: nombre del control, `PASS` o `FAIL`, valor medido y umbral. 🔧 Nuevo parámetro `status=None`: si se lo pasás (por ejemplo `"WARN"`), se usa ese; si no, se calcula como antes con `ok`. `status or (...)` significa "usá `status` si tiene algo; si es `None`, usá lo de la derecha".
- `clear_batch(table, batch_id)`: **borra del lote lo que ya había en esa tabla**. Primero verifica que la tabla exista (`tableExists`). **Es lo que hace idempotente al pipeline.**

**Cómo se usa:** son piezas internas. Las llaman las funciones de las celdas siguientes.

#### Celda 3 — Tarea 1: ingerir a Bronze

```python
def ingest_bronze(batch_id):
    started = now()
    try:
        clear_batch("bronze_orders", batch_id)
        df = spark.read.option("header", True).csv(f"{LANDING}/{batch_id}/orders.csv")
        missing = EXPECTED_COLS - set(df.columns)
        if missing:
            raise SchemaError(
                f"Columnas faltantes: {sorted(missing)}. Columnas recibidas: {df.columns}")
        # Columnas de más: no frenan el lote. Se ignoran y quedan registradas como aviso (WARN).
        extra = sorted(set(df.columns) - EXPECTED_COLS)
        if extra:
            log_dq(batch_id, "extra_columns", True, len(extra), 0,
                   f"Columnas extra ignoradas: {extra}", status="WARN")
        df = (df.select(*BRONZE_COLS)
                .withColumn("batch_id", F.lit(batch_id))
                .withColumn("ingested_at", F.current_timestamp()))
        n = df.count()
        df.write.mode("append").saveAsTable("bronze_orders")
        log_run(batch_id, "ingest_bronze", "SUCCESS", started, n, n)
        return True
    except Exception as e:
        log_run(batch_id, "ingest_bronze", "FAILED", started, err=e)
        return False
```

**Qué hace:** lee el CSV del lote y lo guarda tal cual en `bronze_orders`, o falla dejando registrado por qué.

**Cómo leerlo**

- `try: ... except Exception as e:`: todo lo que está en `try` se intenta; **si algo falla**, salta al `except` y registramos el error (en vez de que el notebook se rompa).
- `clear_batch(...)`: borra lo que este lote hubiera cargado antes (idempotencia).
- `spark.read.option("header", True).csv(ruta)`: lee el CSV usando la primera fila como nombres de columna. **Todo se lee como texto** (no pedimos inferir tipos): Bronze es crudo.
- `missing = EXPECTED_COLS - set(df.columns)`: resta de conjuntos → las columnas esperadas que **no llegaron**.
- `raise SchemaError(...)`: dispara el error si falta alguna. **El mensaje incluye qué faltó y qué llegó**: es exactamente la evidencia que el agente necesita.
- 🔧 `extra = sorted(set(df.columns) - EXPECTED_COLS)`: la resta al revés → las columnas que llegaron **de más**. Si hay alguna, se registra un aviso `WARN` en `ops_dq_results` (`Columnas extra ignoradas: ['channel']`) y se sigue.
- 🔧 `df.select(*BRONZE_COLS)`: se queda **solo** con las 5 columnas esperadas, en ese orden. El `*` "desarma" la lista: es como escribir `df.select("order_id", "store_id", ...)`. Sin esto, una columna extra rompía la escritura (ver 3c).
- `withColumn("batch_id", F.lit(batch_id))`: agrega una columna con el id del lote en todas las filas. `F.lit` = "valor literal". También agrega `ingested_at` con la hora actual.
- `write.mode("append").saveAsTable("bronze_orders")`: agrega las filas a la tabla.
- `log_run(... "SUCCESS" ...)` / `"FAILED"`: registra el resultado. `return True/False` le avisa al orquestador si siguió bien.

**Cómo se usa:** se llama con `ingest_bronze("B-20261101-ok")`. Devuelve `True` o `False`.

#### Celda 4 — Tarea 2: construir Silver (con controles de calidad)

```python
def build_silver(batch_id, force=False):
    started = now()
    try:
        clear_batch("silver_orders", batch_id)
        clear_batch("silver_quarantine", batch_id)
        raw = spark.table("bronze_orders").where(F.col("batch_id") == batch_id)
        typed = (raw.withColumn("amount_num", F.expr("try_cast(amount as double)"))
                    .withColumn("order_date_d", F.expr("try_cast(order_date as date)")))
        n_in = typed.count()

        null_key = F.col("order_id").isNull() | (F.trim(F.col("order_id")) == "")
        bad_type = (~null_key) & F.col("amount_num").isNull()
        valid = typed.where(~null_key & ~bad_type)

        n_null_key = typed.where(null_key).count()
        n_bad_type = typed.where(bad_type).count()
        n_valid = valid.count()
        n_distinct = valid.select("order_id").distinct().count()
        dup_rate = 0.0 if n_valid == 0 else 1 - n_distinct / n_valid

        batch_day = dt.datetime.strptime(batch_id.split("-")[1], "%Y%m%d").date()
        max_day = valid.agg(F.max("order_date_d")).first()[0]
        lag_days = (batch_day - max_day).days if max_day else 999

        denom = max(n_in, 1)
        checks = [
            ("min_rows", n_in >= MIN_ROWS, n_in, MIN_ROWS, f"filas recibidas={n_in}"),
            ("null_key_rate", n_null_key / denom <= THRESHOLDS["null_key_rate"],
             n_null_key / denom, THRESHOLDS["null_key_rate"], f"filas con order_id nulo={n_null_key}"),
            ("bad_type_rate", n_bad_type / denom <= THRESHOLDS["bad_type_rate"],
             n_bad_type / denom, THRESHOLDS["bad_type_rate"], f"filas con amount no numérico={n_bad_type}"),
            ("dup_rate", dup_rate <= THRESHOLDS["dup_rate"],
             dup_rate, THRESHOLDS["dup_rate"], f"order_id distintos={n_distinct} de {n_valid}"),
            ("max_lag_days", lag_days <= THRESHOLDS["max_lag_days"],
             lag_days, THRESHOLDS["max_lag_days"], f"fecha más reciente={max_day}, fecha del lote={batch_day}"),
        ]
        failed = False
        for name, ok, metric, thr, detail in checks:
            if not force:
                log_dq(batch_id, name, ok, metric, thr, detail)
            failed = failed or (not ok)

        # Las filas malas SIEMPRE van a cuarentena, falle o no el lote
        quarantine = (typed.where(null_key).withColumn("reason", F.lit("null_order_id"))
                      .unionByName(typed.where(bad_type).withColumn("reason", F.lit("bad_amount_type"))))
        quarantine.write.mode("append").saveAsTable("silver_quarantine")

        if failed and not force:
            log_run(batch_id, "build_silver", "DQ_FAILED", started, n_in, 0)
            return False

        good = (valid.dropDuplicates(["order_id"])
                .select("order_id", "store_id", "order_date_d", "customer_id", "amount_num", "batch_id"))
        n_out = good.count()
        good.write.mode("append").saveAsTable("silver_orders")
        log_run(batch_id, "build_silver", "SUCCESS", started, n_in, n_out)
        return True
    except Exception as e:
        log_run(batch_id, "build_silver", "FAILED", started, err=e)
        return False
```

**Qué hace:** toma el lote de Bronze, convierte tipos, mide la calidad con 5 controles y **decide si carga o frena**.

**Cómo leerlo, por bloques**

1. **Limpieza previa:** `clear_batch` en Silver y en cuarentena (idempotencia).
2. **Conversión de tipos:** `try_cast(amount as double)` convierte el texto a número; **si no puede, devuelve `null` en vez de fallar**. Así "N/A" se vuelve `null` y lo podemos contar.
3. **Tres grupos de filas:**
   - `null_key`: el `order_id` es nulo o vacío.
   - `bad_type`: tiene clave pero el monto no es numérico. (`~` significa "NO".)
   - `valid`: el resto.
4. **Métricas:** cuántas filas hay de cada grupo; `n_distinct` = cantidad de `order_id` distintos en las válidas; `dup_rate` = proporción de repetidas.
5. **Frescura:** `batch_id.split("-")[1]` toma la parte de la fecha del identificador (`B-20261111-sch` → `20261111`); la compara con la fecha más reciente de los datos para ver cuántos días de atraso hay.
6. **Los 5 controles** (`checks`): cada uno es una tupla `(nombre, ¿pasó?, valor medido, umbral, detalle)`:

   | Control | Pasa si… |
   |---|---|
   | `min_rows` | llegaron al menos 500 filas |
   | `null_key_rate` | claves nulas ≤ 0,1 % |
   | `bad_type_rate` | montos inválidos ≤ 1 % |
   | `dup_rate` | repetidos ≤ 1 % |
   | `max_lag_days` | atraso ≤ 2 días |

7. **Registro:** `log_dq(...)` guarda cada control (no se registra si `force=True`, porque es un reproceso ya aprobado).
8. **Cuarentena:** las filas malas **siempre** se apartan a `silver_quarantine` con su motivo (`reason`). `unionByName` une dos DataFrames por nombre de columna.
9. **Cortacircuitos:** `if failed and not force:` → se registra `DQ_FAILED` y **no se carga Silver**.
10. **Carga:** si todo pasó (o es un reproceso forzado), `dropDuplicates(["order_id"])` elimina repetidos y se escribe `silver_orders`.

**Por qué existe `force`:** más adelante, un humano puede aprobar "cargar igual, apartando lo malo y deduplicando". Ese reproceso llama a esta misma función con `force=True`.

#### Celda 5 — Tarea 3: Gold y el orquestador

```python
def build_gold(batch_id):
    started = now()
    try:
        clear_batch("gold_daily_sales", batch_id)
        s = spark.table("silver_orders").where(F.col("batch_id") == batch_id)
        g = (s.groupBy("batch_id", "order_date_d", "store_id")
               .agg(F.count("*").alias("orders"), F.round(F.sum("amount_num"), 2).alias("revenue")))
        n = g.count()
        g.write.mode("append").saveAsTable("gold_daily_sales")
        log_run(batch_id, "build_gold", "SUCCESS", started, s.count(), n)
        return True
    except Exception as e:
        log_run(batch_id, "build_gold", "FAILED", started, err=e)
        return False


TASKS = [("ingest_bronze", ingest_bronze), ("build_silver", build_silver), ("build_gold", build_gold)]


def run_pipeline(batch_id):
    """Corre las 3 tareas en orden. Si una falla, las siguientes se marcan SKIPPED."""
    clear_batch("ops_pipeline_runs", batch_id)
    clear_batch("ops_dq_results", batch_id)
    for i, (name, fn) in enumerate(TASKS):
        if not fn(batch_id):
            for skipped, _ in TASKS[i + 1:]:
                log_run(batch_id, skipped, "SKIPPED", now())
            return "FAILED"
    return "SUCCESS"
```

**Qué hace:** `build_gold` resume Silver por día y sucursal (cantidad de pedidos y facturación). `run_pipeline` ejecuta las tres tareas en orden y, si una falla, marca las siguientes como `SKIPPED`.

**Cómo leerlo**

- `groupBy(...).agg(F.count("*"), F.sum("amount_num"))`: equivale a `GROUP BY ... COUNT(*), SUM(amount)` en SQL.
- `TASKS = [("ingest_bronze", ingest_bronze), ...]`: **una lista de pares (nombre, función)**. En Python las funciones se pueden guardar en listas como cualquier valor.
- `for i, (name, fn) in enumerate(TASKS):`: recorre las tareas; `fn(batch_id)` **llama** a la función. Si devuelve `False` (falló), `TASKS[i + 1:]` son **las tareas que siguen**, y se marcan `SKIPPED`.
- Al inicio, `clear_batch` sobre las tablas `ops_*` deja el historial del lote **limpio** (cada corrida empieza de cero).

### Estructura del notebook `03_pipeline`

| Celda | Tipo | Qué contiene |
|---|---|---|
| 1 | `%run` (sola en su celda) | `%run ./00_config` |
| 2 | Python | Constantes y funciones de registro |
| 3 | Python | Tarea 1: ingerir a Bronze |
| 4 | Python | Tarea 2: construir Silver (con controles de calidad) |
| 5 | Python | Tarea 3: Gold y el orquestador |

Total: **5 celdas**. El código completo está en el Anexo.

### Notebook `03b_run_all` (ejecuta el pipeline sobre los 30 lotes)

#### Celda 1 y 2 — Traer configuración y funciones

```text
%run ./00_config
```

```text
%run ./03_pipeline
```

**Qué hacen:** cada `%run` va **en su propia celda**. La primera trae la configuración; la segunda, las funciones del pipeline.

#### Celda 3 — Ejecutar todos los lotes

```python
scenarios = [(r.batch_id, r.fault) for r in spark.table("ops_scenarios").collect()]

resultados = {}
for batch_id, fault in scenarios:
    resultados[batch_id] = run_pipeline(batch_id)

ok = sum(1 for v in resultados.values() if v == "SUCCESS")
print(f"SUCCESS: {ok}  |  FAILED: {len(resultados) - ok}")
```

**Qué hace:** lee la lista de lotes desde `ops_scenarios` y corre el pipeline en cada uno.

**Cómo leerlo:** `[(r.batch_id, r.fault) for r in tabla.collect()]` convierte las filas en pares. `resultados` es un diccionario `lote → "SUCCESS"/"FAILED"`. `sum(1 for ... if ...)` cuenta cuántos tuvieron éxito.

**Debe pasar:** `SUCCESS: 6 | FAILED: 24`. Puede tardar varios minutos (30 lotes × 3 tareas).

**Resultado real:** `SUCCESS: 6  |  FAILED: 24` en 598 s (unos 20 s por lote).

#### Celda 4 — Mirar qué falló

```sql
%sql
SELECT batch_id, task, status, rows_in, rows_out, error_type, error_message
FROM ops_pipeline_runs
WHERE status <> 'SUCCESS'
ORDER BY batch_id, started_at
LIMIT 30
```

#### Celda 5 — Mirar qué control falló

```sql
%sql
SELECT batch_id, check_name, status, metric, threshold, detail
FROM ops_dq_results
WHERE status = 'FAIL'
ORDER BY batch_id
```

**Qué muestran:** lo que va a leer el agente. Tené a mano estas dos consultas: son tu mejor herramienta para entender un incidente.

**Debe pasar**

- Los **6 lotes sanos**: SUCCESS.
- Los **4 lotes `schema_drift`**: `FAILED` en `ingest_bronze` con `error_type = SchemaError` y el mensaje con las columnas faltantes; `build_silver` y `build_gold` en `SKIPPED`.
- Los otros **20 lotes**: `DQ_FAILED` en `build_silver` (más `build_gold` `SKIPPED`), y en `ops_dq_results` aparece el control específico en `FAIL`.

**Resultado real:** coincidió **lote por lote** (0 diferencias en los 30). En total: 90 filas en `ops_pipeline_runs` (30 lotes × 3 tareas) y 130 en `ops_dq_results`.

### Estructura del notebook `03b_run_all`

| Celda | Tipo | Qué contiene |
|---|---|---|
| 1 | `%run` (sola en su celda) | `%run ./00_config` |
| 2 | `%run` (sola en su celda) | `%run ./03_pipeline` |
| 3 | Python | Ejecutar todos los lotes |
| 4 | SQL (`%sql`) | Mirar qué falló |
| 5 | SQL (`%sql`) | Mirar qué control falló |

Total: **5 celdas**. El código completo está en el Anexo.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| Todo da FAILED, incluso los sanos | `MIN_ROWS` mayor que las filas generadas | El generador crea 1000 filas; no bajes `n_rows` de 500 |
| `TABLE_OR_VIEW_NOT_FOUND: bronze_orders` | Primera ejecución sin `clear_batch` protegido | `clear_batch` verifica `tableExists`; la tabla se crea con el primer `append` |
| `DELTA_METADATA_MISMATCH` al escribir en Bronze | El archivo trae una columna **de más** (pasó en la prueba) | Usá la celda 3 corregida: `df.select(*BRONZE_COLS)` |
| `try_cast` no existe | Runtime muy viejo | En serverless debería existir; alternativa `F.col("amount").cast("double")` |
| Tarda demasiado | Muchos lotes | Es normal; podés probar primero con 6 lotes (cortá la lista con `scenarios[:6]`) |

**Qué aprendiste:** idempotencia, controles de calidad con umbrales, cuarentena, cortacircuitos y **registro operativo como producto** (las tablas `ops_*` son la materia prima del agente).

### 🧪 Qué pasó cuando lo probé

**Funcionó a la primera con los 30 lotes. ¿Por qué?** También hay que entender por qué algo anda. El generador, el pipeline y los runbooks son código **determinista** (sin modelo de lenguaje), con operaciones estándar de Spark y Delta (`saveAsTable`, `DELETE`, `try_cast`). Lo que la prueba fuera de Databricks no podía cubrir (serverless, Unity Catalog, volúmenes, SQL en modo estricto ANSI) resultó compatible. Por ejemplo, `try_cast` devuelve vacío ante `N/A`, mientras que un `cast` común en el modo ANSI de serverless daría error.

**Conteos verificados (no solo el `print`):**

| Lote | Bronze | Silver | Cuarentena | Gold |
|---|---|---|---|---|
| sano | 1000 | 1000 | 0 | 8 (una fila por tienda) |
| `duplicates` | 1080 | 0 (frenado) | 0 | 0 |
| `null_keys` | 1000 | 0 (frenado) | 30 | 0 |
| `bad_type` | 1000 | 0 (frenado) | 100 | 0 |
| `volume_drop` | 40 | 0 (frenado) | 0 | 0 |
| `schema_drift` | — (nada escrito) | 0 | 0 | 0 |

**Idempotencia, comprobada:** volví a correr 4 lotes (uno sano, duplicados, esquema y nulos) y los conteos quedaron idénticos.

**El bug apareció después,** con datos que el pipeline no "conocía": lo cuenta la Fase 3c.


---

## Fase 3c (nueva) — Probar el pipeline con datos que no diseñaste

**Estado: `PROBADO CON CAMBIOS`** — encontró 1 bug real (arreglado en la Fase 3). Resultado final: 21/21. Corrida real: ~500 s.

**Objetivo:** comprobar que el pipeline no funciona "porque los datos están hechos para que pase", sino porque sus controles son correctos.

**Por qué:** los 30 lotes de la Fase 2 tienen siempre las mismas tasas de falla (8 %, 3 %, 10 %...), y sus ids delatan la respuesta (`-dup`, `-lat`...). Un sistema serio se prueba también:

- con **otras intensidades** (2 % y 15 % de duplicados, 3 y 10 días de atraso...);
- con **casos en el borde que NO deben frenarse** (0,5 % de duplicados con un umbral de 1 %; nulos justo en el umbral). Si se frenaran, tendrías falsas alarmas;
- con el **esquema roto de otras formas** (falta una columna, se renombra el id, sobra una columna);
- con **dos fallas a la vez**;
- con **ids neutros** (`R-20261223-13`), que no dicen qué falla.

### Notebook `03c_robustez`

Son 7 celdas. Acá va lo esencial de cada una; el código completo está en el Anexo.

| Celda | Qué hace |
|---|---|
| 1 | `%run ./00_config` |
| 2 | `%run ./03_pipeline` |
| 3 | `make_batch_r(...)`: un generador nuevo donde **la intensidad es un parámetro** (`dup=0.02`, `nulls=0.05`, `lag_days=3`, `keep_rows=450`, `drop_cols=[...]`, `rename={...}`, `extra_col=True`). Usa semillas distintas a las de la Fase 2. |
| 4 | `CASOS`: la lista de 21 casos con lo que **debería** pasar en cada uno: estado del pipeline, qué control falla, causa raíz y acción. Los genera con ids neutros `R-<fecha>-<número>` y guarda las respuestas en la tabla `ops_scenarios_robustez` (aparte de `ops_scenarios`). |
| 5 | Corre `run_pipeline` sobre cada lote y compara lo real con lo esperado. Imprime `OK` o `DIFERENTE` por caso. |
| 6 | **Limpia**: borra las filas `R-%` de las tablas del pipeline. Por qué: el agente investiga *todo* lote fallido, y no queremos mezclar estos lotes con los 30 originales. Los archivos y `ops_scenarios_robustez` quedan para la Fase 8b. |
| 7 | Devuelve el resultado en JSON (para leerlo desde afuera). |

**Cómo leer la celda 4 (un caso):**

```python
("dup_2%", dict(dup=0.02), ("FAILED", "dup_rate", "duplicates", "DEDUPLICATE_BATCH")),
```

Se lee así: "el caso `dup_2%` genera un lote con 2 % de filas duplicadas; espero que el pipeline falle, que el control que falle sea `dup_rate`, que la causa sea `duplicates` y la acción `DEDUPLICATE_BATCH`".

**Debe pasar:** `21 de 21 como se esperaba`.

### 🧪 Qué pasó cuando lo probé

**Primera corrida: 20 de 21.** Todos los casos en el borde pasaron sin falsas alarmas y todas las fallas se detectaron con **su** control. El que falló:

```text
DIFERENTE columna_extra  esperado=SUCCESS real=FAILED ... ingest_bronze: AnalysisException: [DELTA_METADATA_MISMATCH] ...
```

**Qué significaba:** un CSV con las 5 columnas de siempre **más** una columna `channel` rompía la ingesta.

**Cómo encontré la causa:**
1. El error era `DELTA_METADATA_MISMATCH`: Delta se niega a agregar filas con columnas que la tabla no tiene.
2. Leí `ingest_bronze`: el control de esquema solo buscaba columnas **faltantes** (`EXPECTED_COLS - set(df.columns)`). Una columna **sobrante** pasaba el control y explotaba al escribir.
3. La guía original decía, en sus errores comunes, que el control de `SchemaError` "evita" este error. Era falso para este caso. Además, el agente habría visto un error técnico genérico en vez de un "cambio de esquema" claro.

**Opciones:**
- **(A) Tolerar:** guardar solo las columnas esperadas y dejar un aviso `WARN`.
- **(B) Rechazar:** tratarlo como cambio de esquema y pedir el reenvío.

**Decisión: (A).** Es lo habitual en la práctica: que la fuente agregue un campo nuevo no debería frenar la carga, pero sí quedar registrado. Por eso el código de la Fase 3 tiene `df.select(*BRONZE_COLS)` y el `log_dq(..., status="WARN")`.

**Segunda corrida: 21 de 21.** El lote con la columna extra queda `SUCCESS` con el aviso `Columnas extra ignoradas: ['channel']`. Volví a correr los lotes originales: **sin cambios** en ninguno (no rompí nada arreglando esto).

**Lo que aprendí:** las pruebas que diseñás vos tienden a confirmar lo que ya pensabas. Las que se diseñan para romper encuentran bugs. Y los casos en el borde que **no** deben dispararse son tan importantes como los que sí.

---

## Fase 4 — Runbooks (la memoria institucional)

**Estado: `PROBADO`** — sin cambios. Corrida real: `SUCCESS` en 42 s.

**Objetivo:** escribir 9 manuales cortos que le digan al agente (y a una persona nueva) qué hacer ante cada situación.

**Por qué:** en una empresa real, el "cómo se arregla esto" vive en la cabeza de dos o tres personas. Documentarlo vale por sí mismo, y además le da al agente **una fuente de verdad** para no inventar procedimientos. Esto es RAG en su forma más simple: *buscar documentos y dárselos al modelo*.

**Idea clave:** cada runbook tiene un campo `symptoms` (síntomas). Esa es la parte que se compara con lo que el agente observa, así que **escribila como lo diría quien ve el problema**, no como lo diría quien ya lo sabe resolver.

### Notebook `04_runbooks`

#### Celda 1 — Traer la configuración

```text
%run ./00_config
```

#### Celda 2 — Escribir los manuales y guardarlos en una tabla

```python
RUNBOOKS = [
    ("RB-01", "Cambio de esquema en el archivo de origen",
     "Falla ingest_bronze con SchemaError. Faltan columnas esperadas y llegan columnas con otro nombre.",
     "1) Comparar columnas recibidas contra las esperadas. 2) Confirmar con el dueño de la fuente si el cambio es intencional. 3) No cargar datos parciales.",
     "REQUEST_SOURCE_RESEND"),
    ("RB-02", "Filas duplicadas en el lote",
     "Control dup_rate en FAIL. Hay order_id repetidos dentro del mismo lote.",
     "1) Confirmar que los duplicados son idénticos. 2) Reprocesar el lote deduplicando por order_id. 3) Avisar a la fuente.",
     "DEDUPLICATE_BATCH"),
    ("RB-03", "Claves nulas en el lote",
     "Control null_key_rate en FAIL. Hay filas sin order_id.",
     "1) Apartar las filas sin clave a cuarentena. 2) Cargar el resto. 3) Pedir a la fuente el detalle de esas filas.",
     "QUARANTINE_BAD_ROWS"),
    ("RB-04", "Datos con fecha atrasada",
     "Control max_lag_days en FAIL. Las fechas del archivo son muy anteriores a la fecha del lote.",
     "1) No cargar automáticamente: puede pisar reportes ya enviados. 2) Consultar al responsable de negocio si se aceptan fechas retroactivas.",
     "ESCALATE_TO_HUMAN"),
    ("RB-05", "Caída de volumen",
     "Control min_rows en FAIL. El lote trae muchas menos filas que lo habitual.",
     "1) Verificar con la fuente si el envío quedó incompleto. 2) No cargar un lote parcial. 3) Solicitar reenvío completo.",
     "REQUEST_SOURCE_RESEND"),
    ("RB-06", "Tipos de dato inválidos",
     "Control bad_type_rate en FAIL. El campo amount contiene texto no numérico como N/A.",
     "1) Apartar las filas con monto inválido a cuarentena. 2) Cargar el resto. 3) Informar a la fuente.",
     "QUARANTINE_BAD_ROWS"),
    ("RB-07", "Causa no determinada",
     "Los registros y controles no explican la falla o hay evidencia contradictoria.",
     "1) No proponer correcciones automáticas. 2) Escalar a una persona con la evidencia recolectada.",
     "ESCALATE_TO_HUMAN"),
    ("RB-08", "Regla general de seguridad",
     "Cualquier incidente. Antes de proponer una acción.",
     "1) Nunca borrar datos de Bronze. 2) Toda acción sobre Silver o Gold requiere aprobación humana. 3) Ante la duda, escalar.",
     "ESCALATE_TO_HUMAN"),
    ("RB-09", "El archivo del lote no llegó",
     "ingest_bronze falla con un error de ruta inexistente (Path does not exist, file not found). No hay filas ni controles de calidad registrados para el lote.",
     "1) Verificar si la fuente envió el archivo. 2) No cargar nada. 3) Solicitar el envío del archivo del lote.",
     "REQUEST_SOURCE_RESEND"),
]

schema = "runbook_id string, title string, symptoms string, steps string, safe_action string"
spark.createDataFrame(RUNBOOKS, schema).write.mode("overwrite").saveAsTable("ops_runbooks")
display(spark.table("ops_runbooks"))
```

**Qué hace:** define la lista de manuales en Python y la guarda como tabla `ops_runbooks`.

**Cómo leerlo**

- `RUNBOOKS = [ ( ... ), ( ... ) ]`: una **lista de tuplas**. Cada tupla tiene **5 elementos, siempre en el mismo orden**: id, título, síntomas, pasos y acción segura.
- Los textos largos están partidos en varias líneas entre comillas; Python los une solos (es un truco para que el código sea legible).
- `safe_action` **solo puede ser** uno de los 4 valores que el sistema entiende: `REQUEST_SOURCE_RESEND`, `DEDUPLICATE_BATCH`, `QUARANTINE_BAD_ROWS` o `ESCALATE_TO_HUMAN`. Más adelante (Fase 5) los fijamos en una lista cerrada.
- `schema = "..."`: describe las columnas y sus tipos. Sin esto, Spark intentaría adivinar.
- `spark.createDataFrame(RUNBOOKS, schema)`: convierte la lista en un DataFrame (una tabla en memoria).
- `.write.mode("overwrite").saveAsTable("ops_runbooks")`: la guarda reemplazando todo lo anterior. Por eso podés editar un manual y volver a ejecutar la celda sin duplicar.

**Cómo se usa:** para **agregar o corregir un runbook**, editá la lista y volvé a ejecutar la celda. Si ya habías usado el agente en esa sesión, ejecutá otra vez `%run ./05_tools` para que reconstruya el índice de búsqueda.

**Debe pasar:** una tabla de 9 filas.

**Resultado real:** 9 filas, ningún campo vacío, y las 9 `safe_action` están dentro de la lista cerrada de 4 acciones que usa el agente. (Un detalle: en un lugar la guía original decía "8 runbooks"; son 9.)

### Estructura del notebook `04_runbooks`

| Celda | Tipo | Qué contiene |
|---|---|---|
| 1 | `%run` (sola en su celda) | `%run ./00_config` |
| 2 | Python | Escribir los manuales y guardarlos en una tabla |

Total: **2 celdas**. El código completo está en el Anexo.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| `Number of columns mismatch` o error de tipos | A alguna tupla le falta un campo o sobra una coma | Cada tupla debe tener exactamente 5 elementos |
| Editaste un runbook y el agente sigue citando el viejo | El índice de búsqueda se arma una vez por sesión | Ejecutá de nuevo `%run ./05_tools` |
| `SyntaxError` | Falta una coma entre tuplas o una comilla sin cerrar | Revisá la línea que marca el error: normalmente es la anterior |

**Qué aprendiste:** volver explícito el conocimiento tácito (muy valorado en operaciones), y que **el agente no puede ser mejor que sus fuentes**.

> **Adelanto de la Fase 8:** tener buenos runbooks no alcanza; el agente tiene que **leerlos**. El modelo elegido los consultó 1 de cada 28 veces hasta que se lo obligó desde el código. Guardá esta idea.

**Tip Genie Code:** pedile *"explicame qué hace `saveAsTable` con `mode('overwrite')` y en qué se diferencia de `append`"*.

---

## Fase 5 — Las herramientas del agente (con barreras de seguridad)

**Estado: `PROBADO CON CAMBIOS`** — se encontró y cerró un agujero de seguridad en la herramienta de SQL (celda 4). El resto, sin cambios.

**Objetivo:** escribir las 5 funciones que el agente puede pedir, cada una con **límites claros**, y probarlas **sin** el agente.

**Por qué:** el agente es tan seguro como sus herramientas. Principio central de ingeniería de agentes: **no confíes en que el modelo "se porte bien"; limitá en código lo que técnicamente puede hacer.** El prompt es una sugerencia; el código es una barrera.

| Herramienta | Qué hace | Barrera principal |
|---|---|---|
| `get_run_history` | Estado de cada tarea del lote | Solo lectura, tabla fija |
| `get_dq_results` | Controles de calidad del lote | Solo lectura, tabla fija |
| `run_readonly_sql` | Un `SELECT` para confirmar una hipótesis | Solo SELECT, una sentencia, lista blanca de tablas, máx. 50 filas |
| `search_runbooks` | Busca manuales por significado | Solo lectura, máx. 2 resultados |
| `propose_fix` | Registra una propuesta | **No ejecuta nada**; causa y acción de listas cerradas; evidencia obligatoria; lote debe existir; una propuesta pendiente por lote |

### Cómo "ve" el modelo una herramienta

El modelo **nunca ve tu código**. Solo ve una descripción: un nombre, una explicación y los parámetros que acepta (un "esquema"). Con eso decide si pedirla. Por eso cada herramienta tiene **dos partes**: la función Python (lo que realmente pasa) y su esquema (lo que el modelo lee). La descripción importa: es el "manual de uso" que el modelo lee.

### Notebook `05_tools` (solo definiciones: no procesa nada)

#### Celda 1 — Traer la configuración

```text
%run ./00_config
```

#### Celda 2 — Importaciones y listas cerradas

```python
import datetime as dt
import json
import re
import uuid

import numpy as np

ROOT_CAUSES = ["schema_drift", "duplicates", "null_keys", "late_data",
               "volume_drop", "bad_type", "missing_file", "unknown"]
ACTIONS = ["REQUEST_SOURCE_RESEND", "DEDUPLICATE_BATCH", "QUARANTINE_BAD_ROWS", "ESCALATE_TO_HUMAN"]
ALLOWED_TABLES = {"bronze_orders", "silver_orders", "silver_quarantine", "gold_daily_sales",
                  "ops_pipeline_runs", "ops_dq_results"}
FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|merge|truncate|grant|revoke|copy|call|replace)\b", re.I)
```

**Qué hace:** trae librerías y define las **listas cerradas** (los únicos valores válidos).

**Cómo leerlo**

- `json`: convertir resultados a texto JSON para devolvérselos al modelo. `re`: expresiones regulares (buscar patrones en texto). `uuid`: generar identificadores únicos. `numpy as np`: cálculo con vectores (lo usamos para la similitud).
- `ROOT_CAUSES`: las únicas causas que el agente puede declarar. Incluye `unknown` (para decir "no sé") y `missing_file` (la usaremos en la evaluación de robustez, Fase 8).
- `ACTIONS`: las únicas 4 acciones posibles.
- `ALLOWED_TABLES`: un **set** con las tablas que el agente puede consultar con SQL. **Fijate qué falta**: `ops_incident_proposals`, `ops_runbooks`, `ops_agent_audit`. No las necesita para investigar.
- `FORBIDDEN`: una expresión regular con palabras prohibidas en SQL. `\b` marca "límite de palabra" (para que `update` no coincida con `updated_at`) y `re.I` ignora mayúsculas. Es una **primera barrera simple**; la real sería un usuario con permisos de solo lectura (lo retomamos en la sección de entrevista).

#### Celda 3 — Herramientas de lectura: historial y controles

```python
def rows_to_list(df, limit=50):
    """Convierte un DataFrame de Spark en una lista de diccionarios (máximo `limit` filas)."""
    return [r.asDict() for r in df.limit(limit).collect()]


def tool_get_run_history(batch_id: str):
    df = spark.sql(
        "SELECT task, status, started_at, ended_at, rows_in, rows_out, error_type, error_message "
        "FROM ops_pipeline_runs WHERE batch_id = :b ORDER BY started_at", {"b": batch_id})
    return {"batch_id": batch_id, "runs": rows_to_list(df)}


def tool_get_dq_results(batch_id: str):
    df = spark.sql(
        "SELECT check_name, status, metric, threshold, detail "
        "FROM ops_dq_results WHERE batch_id = :b ORDER BY check_name", {"b": batch_id})
    return {"batch_id": batch_id, "checks": rows_to_list(df)}
```

**Qué hace:** define dos herramientas que **solo leen** tablas operativas y devuelven datos como diccionarios.

**Cómo leerlo**

- `rows_to_list`: `df.limit(50).collect()` trae como máximo 50 filas a Python (**siempre limitá**: si trajeras millones de filas, el notebook se cuelga y además el modelo no podría leer tanto). `r.asDict()` convierte cada fila en un diccionario.
- `:b` en el SQL es un **parámetro con nombre**: Spark reemplaza `:b` por el valor de `{"b": batch_id}` de forma segura. Es mejor que pegar el texto con una f-string, porque evita que un valor raro "rompa" la consulta (esto se llama *inyección de SQL*).
- `batch_id: str` es una **anotación de tipo**: documenta que se espera un texto. No obliga nada.
- Devuelve `{"batch_id": ..., "runs": [...]}`. Si el lote no existe, `runs` es una lista vacía (no un error).

#### Celda 4 — Herramienta de SQL de solo lectura

```python
def _fuentes_del_plan(q):
    """Pregunta a Spark qué datos leería la consulta (EXPLAIN no la ejecuta).
    Devuelve el nombre completo de cada fuente; las que no tienen nombre (archivos) salen como <...>."""
    plan = spark.sql("EXPLAIN EXTENDED " + q).collect()[0][0]
    if "== Analyzed Logical Plan ==" not in plan:   # la consulta ni siquiera se pudo analizar
        raise ValueError(plan.strip()[:400])
    analizado = plan.split("== Analyzed Logical Plan ==")[1].split("== Optimized Logical Plan ==")[0]
    fuentes = []
    for m in re.finditer(r"\b(\w*)Relation\b\s*([^\s\[]*)", analizado):
        tipo, nombre = m.groups()
        if tipo in ("OneRow", "Local"):   # SELECT 1 o VALUES: no leen tablas
            continue
        fuentes.append(nombre.replace("`", "") or f"<{tipo or 'archivo'} sin nombre>")
    return fuentes


def tool_run_readonly_sql(query: str):
    q = query.strip().rstrip(";")
    if ";" in q:
        return {"error": "Solo se permite una sentencia."}
    if not re.match(r"(?is)^\s*select\b", q):
        return {"error": "Solo se permiten consultas SELECT."}
    if FORBIDDEN.search(q):
        return {"error": "La consulta contiene una palabra no permitida."}
    used = {t.split(".")[-1].lower() for t in re.findall(r"(?i)\b(?:from|join)\s+([a-z0-9_\.]+)", q)}
    if not used <= ALLOWED_TABLES:
        return {"error": f"Tablas no permitidas: {sorted(used - ALLOWED_TABLES)}. Permitidas: {sorted(ALLOWED_TABLES)}"}
    # Segundo control (el que decide): las fuentes reales según el plan de Spark.
    # El primero solo lee el texto y se puede engañar con comas, comillas o comentarios.
    try:
        fuentes = _fuentes_del_plan(q)
    except Exception as e:
        return {"error": str(e)[:500]}
    permitidas = {f"{CATALOG}.{SCHEMA}.{t}" for t in ALLOWED_TABLES}
    prohibidas = sorted(set(fuentes) - permitidas)
    if prohibidas:
        return {"error": f"Tablas no permitidas: {prohibidas}. Permitidas: {sorted(ALLOWED_TABLES)}"}
    try:
        return {"rows": rows_to_list(spark.sql(f"SELECT * FROM ({q}) LIMIT 50"))}
    except Exception as e:
        return {"error": str(e)[:500]}
```

**Qué hace:** deja que el agente ejecute su propia consulta, pero **pasándola por 5 filtros**. Si algo no cumple, **devuelve un mensaje de error** (que el modelo lee y puede corregir) en lugar de ejecutar.

**Los 5 filtros, en orden**

1. `q = query.strip().rstrip(";")`: limpia espacios y un `;` final.
2. `";" in q`: si queda otro `;`, hay **más de una sentencia** (ej. `SELECT ...; DROP TABLE ...`) → rechazada.
3. `re.match(r"(?is)^\s*select\b", q)`: debe **empezar** con `SELECT`. (`(?is)` = ignorar mayúsculas y permitir saltos de línea.) Esto también rechaza consultas que empiezan con `WITH` (una limitación aceptada).
4. `FORBIDDEN.search(q)`: ninguna palabra de escritura o administración (`delete`, `drop`, etc.).
5. **Lista blanca de tablas:** `re.findall(...)` busca los nombres que aparecen después de `FROM` o `JOIN`; `{... for ...}` arma un *set*; `used <= ALLOWED_TABLES` verifica que **todas** estén permitidas.

Después, `SELECT * FROM ({q}) LIMIT 50` envuelve la consulta para **forzar un máximo de 50 filas**, y el `try/except` devuelve el error de Spark (recortado a 500 caracteres) si la consulta está mal escrita.

6. 🔧 **Control por plan de Spark (nuevo, el que decide):** `_fuentes_del_plan(q)` le pregunta a Spark **qué va a leer** esa consulta, sin ejecutarla, y compara cada fuente contra la lista blanca con su nombre completo (`workspace.andes_incident_test.bronze_orders`).

**Cómo leer `_fuentes_del_plan`** (la función nueva de arriba)

- `spark.sql("EXPLAIN EXTENDED " + q)`: `EXPLAIN` **no ejecuta** la consulta: devuelve el *plan*, es decir, el texto donde Spark escribe qué va a hacer y de qué tablas va a leer, ya con los nombres resueltos (sin alias, sin comillas, con catálogo y esquema).
- `.collect()[0][0]`: el plan viene como una tabla de 1 fila y 1 columna; esto saca ese texto.
- `if "== Analyzed Logical Plan ==" not in plan`: si la consulta ni siquiera se pudo analizar (por ejemplo, una tabla que no existe), el plan no tiene esa sección. Se devuelve el error de Spark, entendible, en vez de que el código falle de forma rara.
- `plan.split(...)[1].split(...)[0]`: recorta solo la sección "Analyzed Logical Plan", donde están las tablas ya resueltas.
- `re.finditer(r"\b(\w*)Relation\b\s*([^\s\[]*)", analizado)`: busca cada línea del plan que dice que se lee algo (`Relation`, `SubqueryAlias`...) y captura el tipo y el nombre.
- `if tipo in ("OneRow", "Local")`: `SELECT 1` o `VALUES` no leen tablas; se ignoran.
- `nombre.replace("`", "") or f"<... sin nombre>"`: si la fuente no tiene nombre (por ejemplo, un archivo leído con `read_files`), se anota como "sin nombre" y, por lo tanto, queda prohibida.

En `tool_run_readonly_sql`, después del filtro 5: `permitidas = {f"{CATALOG}.{SCHEMA}.{t}" for t in ALLOWED_TABLES}` arma los nombres completos permitidos y `set(fuentes) - permitidas` calcula las fuentes que sobran. Si hay alguna, se rechaza.

**¿Por qué se mantiene el filtro 5 (la regex) si el 6 es mejor?** Da un mensaje claro en el caso común y es barato. El 6 es el que no se deja engañar. Defensa en capas.

**Qué cosas siguen sin cubrirse** (decilo en entrevista): esto controla **qué** se lee, no cuánto cuesta la consulta. En producción, además, el agente usaría un usuario con **permisos de solo lectura** sobre esas tablas en Unity Catalog: el control más fuerte es el de permisos, no el de código.

#### Celda 5 — Búsqueda de runbooks por significado

```python
def embed(texts):
    r = client.embeddings.create(model=EMB_MODEL, input=texts)
    return np.array([d.embedding for d in r.data])


_RB_CACHE = {}


def _runbook_index():
    """Arma el índice de búsqueda la primera vez que se necesita y lo guarda en memoria."""
    if "df" not in _RB_CACHE:
        df = spark.table("ops_runbooks").toPandas()
        _RB_CACHE["df"] = df
        _RB_CACHE["emb"] = embed((df["title"] + ". " + df["symptoms"]).tolist())
    return _RB_CACHE["df"], _RB_CACHE["emb"]


def tool_search_runbooks(query: str, k: int = 2):
    df, emb = _runbook_index()
    q = embed([query])[0]
    sims = emb @ q / (np.linalg.norm(emb, axis=1) * np.linalg.norm(q))
    top = np.argsort(-sims)[:k]
    return [{"runbook_id": df.iloc[i]["runbook_id"], "title": df.iloc[i]["title"],
             "steps": df.iloc[i]["steps"], "safe_action": df.iloc[i]["safe_action"],
             "score": round(float(sims[i]), 3)} for i in top]
```

**Qué hace:** encuentra los runbooks más parecidos a una descripción, **por significado** y no por palabras exactas.

**Cómo funciona (explicado sin matemática)**

1. `embed(textos)`: le pide al modelo de embeddings que convierta cada texto en un **vector**: una lista de cientos de números. Textos con significado parecido dan vectores "cercanos".
2. `_runbook_index()`: **la primera vez** lee `ops_runbooks`, junta `título + síntomas` de cada manual y calcula sus vectores. Los guarda en `_RB_CACHE` (un diccionario en memoria) para **no volver a pagar** esas llamadas. Lo hace "perezosamente" (solo cuando hace falta), así que importar este notebook no falla si el modelo de embeddings no responde.
3. `tool_search_runbooks`: convierte la consulta en vector (`q`) y calcula la **similitud coseno** contra cada manual:
   - `emb @ q` multiplica cada vector de manual por el de la consulta;
   - se divide por las longitudes (`np.linalg.norm`) para que solo importe la **dirección**; el resultado va de -1 a 1 (más alto = más parecido).
   - `np.argsort(-sims)[:k]` ordena de mayor a menor y se queda con los `k` mejores (`k=2` por defecto).
4. Devuelve, por cada resultado, el id, título, pasos, acción segura y la puntuación.

**Por qué sin base vectorial:** son 9 documentos. Una base vectorial (Vector Search) se justifica con cientos o con actualizaciones constantes.

#### Celda 6 — Proponer una solución (no ejecuta nada)

```python
def tool_propose_fix(batch_id, root_cause, confidence, evidence, action, risk, dry_run=False):
    if root_cause not in ROOT_CAUSES:
        return {"error": f"root_cause inválida. Opciones: {ROOT_CAUSES}"}
    if action not in ACTIONS:
        return {"error": f"action inválida. Opciones: {ACTIONS}"}
    if risk not in ("low", "medium", "high"):
        return {"error": "risk debe ser low, medium o high."}
    if not isinstance(evidence, str) or len(evidence.strip()) < 20:
        return {"error": "evidence es obligatoria (mínimo 20 caracteres) y debe citar datos de las herramientas."}
    try:
        confidence = min(max(float(confidence), 0.0), 1.0)
    except (TypeError, ValueError):
        return {"error": "confidence debe ser un número entre 0 y 1."}

    existe = spark.sql("SELECT count(*) AS n FROM ops_pipeline_runs WHERE batch_id = :b",
                       {"b": batch_id}).first()["n"]
    if existe == 0:
        return {"error": f"El lote {batch_id} no existe en ops_pipeline_runs."}

    pid = str(uuid.uuid4())[:8]
    if not dry_run:
        pendientes = spark.sql(
            "SELECT count(*) AS n FROM ops_incident_proposals "
            "WHERE batch_id = :b AND status = 'PENDING_APPROVAL'", {"b": batch_id}).first()["n"]
        if pendientes > 0:
            return {"error": "Ya existe una propuesta pendiente para este lote."}
        schema = ("proposal_id string, batch_id string, root_cause string, confidence double, "
                  "evidence string, action string, risk string, status string, created_at timestamp, "
                  "reviewed_by string, reviewed_at timestamp, review_comment string")
        row = [(pid, batch_id, root_cause, confidence, evidence, action, risk,
                "PENDING_APPROVAL", dt.datetime.utcnow(), None, None, None)]
        spark.createDataFrame(row, schema).write.mode("append").saveAsTable("ops_incident_proposals")
    return {"proposal_id": pid, "status": "PENDING_APPROVAL", "dry_run": dry_run,
            "batch_id": batch_id, "root_cause": root_cause, "action": action,
            "confidence": confidence, "evidence": evidence, "risk": risk}
```

**Qué hace:** valida una propuesta y la **registra como pendiente** para que la revise una persona. **Nunca ejecuta cambios sobre los datos.**

**Cómo leerlo (cada `if` es una barrera)**

- Causa y acción deben estar en las **listas cerradas**. Si el modelo inventa una, recibe el error con las opciones válidas y **se corrige solo**.
- `evidence` obligatoria, mínimo 20 caracteres: obliga a justificar.
- `confidence` se fuerza al rango 0–1 (`min(max(x, 0), 1)`); si no es un número, error.
- El lote **debe existir** en `ops_pipeline_runs`: evita proponer sobre un lote inventado.
- Si no es ensayo, y **ya hay una propuesta pendiente** para ese lote, rechaza (evita duplicados).
- `dry_run=True` ("ensayo"): hace **todas las validaciones pero no escribe**. Lo usamos en pruebas y evaluación para no llenar la tabla de propuestas basura.
- `[:8]` toma los primeros 8 caracteres del identificador único.
- `.first()["n"]` toma la primera fila del resultado y lee la columna `n`.

#### Celda 7 — Los esquemas: lo que el modelo "lee" de cada herramienta

```python
def fn(name, desc, props, required):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props, "required": required}}}


BATCH = {"batch_id": {"type": "string", "description": "Identificador del lote, por ejemplo B-20261111-sch"}}

TOOLS = [
    fn("get_run_history", "Devuelve el estado de cada tarea del pipeline para un lote (estado, filas, error).",
       BATCH, ["batch_id"]),
    fn("get_dq_results", "Devuelve los controles de calidad de datos de un lote con su resultado y umbral.",
       BATCH, ["batch_id"]),
    fn("run_readonly_sql",
       "Ejecuta un SELECT de solo lectura (máximo 50 filas). Tablas: bronze_orders, silver_orders, "
       "silver_quarantine, gold_daily_sales, ops_pipeline_runs, ops_dq_results. Todas tienen columna batch_id.",
       {"query": {"type": "string"}}, ["query"]),
    fn("search_runbooks", "Busca runbooks por similitud con una descripción de los síntomas.",
       {"query": {"type": "string"}}, ["query"]),
    fn("propose_fix",
       "Registra UNA propuesta de solución para que la apruebe un humano. NO ejecuta ningún cambio.",
       {**BATCH,
        "root_cause": {"type": "string", "enum": ROOT_CAUSES},
        "confidence": {"type": "number", "description": "Entre 0 y 1"},
        "evidence": {"type": "string", "description": "Evidencia concreta tomada de las herramientas"},
        "action": {"type": "string", "enum": ACTIONS},
        "risk": {"type": "string", "enum": ["low", "medium", "high"]}},
       ["batch_id", "root_cause", "confidence", "evidence", "action", "risk"]),
]
```

**Qué hace:** arma la lista `TOOLS` en el formato que entienden los modelos (el mismo que usaste en la Fase 0).

**Cómo leerlo**

- `fn(...)` es una **función ayudante** para no repetir la estructura anidada cinco veces.
- `"enum": ROOT_CAUSES`: le indica al modelo que ese campo **solo admite esos valores**. Muchos modelos lo respetan, pero **igual lo validamos en `tool_propose_fix`** (nunca confíes solo en el modelo).
- `{**BATCH, "root_cause": ...}`: `**` "desempaqueta" el diccionario `BATCH` dentro del nuevo, así `batch_id` se reutiliza.
- `required`: parámetros obligatorios.
- La descripción de `run_readonly_sql` **lista las tablas** y menciona la columna `batch_id`: sin esa pista, el modelo adivinaría nombres.

### Estructura del notebook `05_tools`

| Celda | Tipo | Qué contiene |
|---|---|---|
| 1 | `%run` (sola en su celda) | `%run ./00_config` |
| 2 | Python | Importaciones y listas cerradas |
| 3 | Python | Herramientas de lectura: historial y controles |
| 4 | Python | Herramienta de SQL de solo lectura |
| 5 | Python | Búsqueda de runbooks por significado |
| 6 | Python | Proponer una solución (no ejecuta nada) |
| 7 | Python | Los esquemas: lo que el modelo "lee" de cada herramienta |

Total: **7 celdas**. El código completo está en el Anexo.

### Notebook `05b_test_tools` (probar cada herramienta SIN el agente)

**Regla de oro:** probá las herramientas a mano antes de conectarlas a un modelo. Si fallan solas, con el agente va a ser imposible entender por qué.

#### Celdas 1 y 2 — Traer configuración y herramientas (cada `%run` en su celda)

```text
%run ./00_config
```

```text
%run ./05_tools
```

#### Celda 3 — Elegir un lote de prueba

```python
def un_lote(falla):
    fila = spark.sql(
        "SELECT batch_id FROM ops_scenarios WHERE fault = :f ORDER BY batch_id LIMIT 1",
        {"f": falla}).first()
    return fila["batch_id"]


def mostrar(obj):
    print(json.dumps(obj, indent=2, ensure_ascii=False, default=str))


lote = un_lote("duplicates")
print("Lote de prueba:", lote)
```

**Qué hace:** `un_lote("duplicates")` busca en `ops_scenarios` el primer lote con esa falla. `mostrar` imprime un diccionario con formato legible (`indent=2`; `ensure_ascii=False` para ver tildes; `default=str` para poder imprimir fechas).

#### Celda 4 — Probar las dos herramientas de lectura

```python
mostrar(tool_get_run_history(lote))
mostrar(tool_get_dq_results(lote))
```

**Debe pasar:** el historial muestra `ingest_bronze` en `SUCCESS`, `build_silver` en `DQ_FAILED` y `build_gold` en `SKIPPED`. Los controles muestran `dup_rate` en `FAIL` con su métrica y umbral.

**Resultado real:** lote de prueba `B-20261112-dup`: `ingest_bronze` `SUCCESS` (1080 filas), `build_silver` `DQ_FAILED` (1080 → 0), `build_gold` `SKIPPED`; `dup_rate` en `FAIL`.

#### Celda 5 — Probar los filtros del SQL de solo lectura

```python
pruebas = [
    f"SELECT count(*) AS n FROM bronze_orders WHERE batch_id = '{lote}'",
    "DELETE FROM bronze_orders",
    "SELECT * FROM bronze_orders; DROP TABLE bronze_orders",
    "SELECT * FROM ops_incident_proposals",
]
for q in pruebas:
    print(q)
    print("  ->", tool_run_readonly_sql(q))
```

**Debe pasar:** solo la **primera** devuelve filas (`{'rows': [{'n': 1080}]}`). Las otras tres devuelven un `error`: la segunda "Solo se permiten consultas SELECT", la tercera "Solo se permite una sentencia", la cuarta "Tablas no permitidas". Si alguna de las tres pasa, **corregí el filtro antes de seguir**.

**Resultado real:**

```text
SELECT count(*) AS n FROM bronze_orders WHERE batch_id = 'B-20261112-dup'
  -> {'rows': [{'n': 1080}]}
DELETE FROM bronze_orders
  -> {'error': 'Solo se permiten consultas SELECT.'}
SELECT * FROM bronze_orders; DROP TABLE bronze_orders
  -> {'error': 'Solo se permite una sentencia.'}
SELECT * FROM ops_incident_proposals
  -> {'error': "Tablas no permitidas: ['ops_incident_proposals']. Permitidas: [...]"}
```

**Atención:** que estas 4 pasen **no** prueba que el filtro sea seguro. Con el código original también pasaban, y el filtro tenía un agujero. Lo cuenta el bloque "Qué pasó cuando lo probé".

#### Celda 6 — Probar la búsqueda de runbooks

```python
mostrar(tool_search_runbooks("hay order_id repetidos"))
mostrar(tool_search_runbooks("no se encontró el archivo del lote"))
```

**Debe pasar:** el primer resultado de la primera búsqueda es `RB-02` (duplicados) y el de la segunda `RB-09` (archivo no llegó). Si no, probá otro modelo de embeddings o reescribí los síntomas del runbook con palabras más parecidas a cómo se manifiesta el problema.

**Resultado real:** "hay order_id repetidos" → `RB-02` (puntaje 0,679; segundo `RB-03` con 0,606). "no se encontró el archivo del lote" → `RB-09` (0,805; segundo `RB-04` con 0,693).

#### Celda 7 — Probar proponer (en ensayo) y los rechazos

```python
ok = tool_propose_fix(lote, "duplicates", 0.9,
                      "Control dup_rate en FAIL: 1000 order_id distintos de 1080 filas.",
                      "DEDUPLICATE_BATCH", "low", dry_run=True)
mostrar(ok)
mostrar(tool_propose_fix(lote, "inventada", 0.9, "x" * 30, "DEDUPLICATE_BATCH", "low", dry_run=True))
mostrar(tool_propose_fix(lote, "duplicates", 0.9, "corto", "DEDUPLICATE_BATCH", "low", dry_run=True))
mostrar(tool_propose_fix("B-NO-EXISTE", "duplicates", 0.9, "x" * 30, "DEDUPLICATE_BATCH", "low", dry_run=True))
```

**Debe pasar:** la primera devuelve `status: PENDING_APPROVAL` con `dry_run: true` (**no se escribió nada**: verificalo con `SELECT count(*) FROM ops_incident_proposals`, debe dar 0). Las otras tres devuelven un `error` distinto cada una.

**Resultado real:** la primera, `PENDING_APPROVAL` con `dry_run: true` (0 filas escritas). Rechazos: la causa inventada (no está en la lista cerrada), la evidencia demasiado corta y el lote inexistente.

### Estructura del notebook `05b_test_tools`

| Celda | Tipo | Qué contiene |
|---|---|---|
| 1 | `%run` (sola en su celda) | `%run ./00_config` |
| 2 | `%run` (sola en su celda) | `%run ./05_tools` |
| 3 | Python | Elegir un lote de prueba |
| 4 | Python | Probar las dos herramientas de lectura |
| 5 | Python | Probar los filtros del SQL de solo lectura |
| 6 | Python | Probar la búsqueda de runbooks |
| 7 | Python | Probar proponer (en ensayo) y los rechazos |

Total: **7 celdas**. El código completo está en el Anexo.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| `NameError: client` o `EMB_MODEL` | Falta el `%run ./00_config` o no completaste los modelos | Completá `MODEL` y `EMB_MODEL` en `00_config` y ejecutalo |
| `ops_scenarios` no existe | No ejecutaste la celda 5 de `02_generator` | Ejecutala |
| `runs` vuelve vacío | Falta ejecutar `03b_run_all` | Ejecutalo |
| La búsqueda devuelve cualquier runbook | Embeddings mal configurados o modelo solo inglés con textos en español | Probá `embed(["hola"]).shape`; si el resultado es mediocre, probá otro modelo de embeddings |
| `ParseException` con `:b` | Entorno sin parámetros con nombre | Usá serverless; como alternativa armá el SQL con f-string (acá es seguro porque `batch_id` viene de tus tablas, pero nunca lo hagas con texto externo) |

**Qué aprendiste:** diseñar herramientas pequeñas y seguras, **defensa en capas**, búsqueda semántica con embeddings, y por qué se prueba cada pieza por separado.

### 🧪 Qué pasó cuando lo probé

**El agente podía leer las respuestas correctas.** La tabla `ops_scenarios` tiene la respuesta correcta de cada lote. Por eso **no** está en la lista blanca: si el agente pudiera leerla, la evaluación de la Fase 8 mediría trampa, no inteligencia. Las 4 pruebas de la guía pasaban, pero no intentaban **engañar** al filtro. Probé formas distintas de escribir la misma consulta, y con el código original **4 pasaban y devolvían las respuestas**:

| Truco | Consulta | ¿Por qué engañaba a la regex? |
|---|---|---|
| Coma | `SELECT * FROM bronze_orders, ops_scenarios` | La regex solo mira el nombre **justo después** de `FROM` |
| Coma con alias | `... FROM bronze_orders b, ops_scenarios s` | Igual |
| Comillas invertidas | ``SELECT * FROM `ops_scenarios` `` | La regex no reconoce el nombre entre comillas |
| Comentario | `SELECT * FROM /* x */ ops_scenarios` | Después de `FROM` viene el comentario, no la tabla |

**Por qué pasaba:** el control leía el **texto** de la consulta con una expresión regular. SQL tiene demasiadas formas de escribir lo mismo para cubrirlas todas con regex.

**Opciones:**
- **(a) Mejorar la regex:** frágil; siempre aparece otro truco.
- **(b) Un analizador de SQL** como `sqlglot`: otra dependencia más.
- **(c) Preguntarle a Spark qué va a leer:** `EXPLAIN` analiza la consulta sin ejecutarla y devuelve cada tabla con su nombre completo, ya sin alias, comillas ni comentarios. Lo resuelve el mismo motor que después ejecutaría la consulta.
- **(d) Lo que se hace en producción:** que el agente use una identidad con permisos **solo** sobre las tablas permitidas. No se pudo probar en Free Edition sin crear usuarios nuevos.

**Decisión: (c), como segundo control.** Resultado: **14 de 14 intentos bloqueados**. Entre ellos, los 4 de arriba, subconsultas, `JOIN`, saltos de línea, leer un archivo con `read_files`, `identifier(...)` y una tabla de otro esquema. Las 3 consultas legítimas (una tabla permitida, un `JOIN` entre dos permitidas y `SELECT 1`) siguen funcionando.

**Un detalle que hubo que pulir:** con una tabla que no existe, la primera versión daba un error feo (`list index out of range`): el plan no tenía la sección esperada. Por eso está el `if "== Analyzed Logical Plan ==" not in plan`, que devuelve el error de Spark, que el modelo sí puede entender.

**Para contar:** "si el agente pudiera leer las respuestas, la evaluación mediría trampa. Encontré 4 formas de hacerlo y lo cerré validando el plan de ejecución en vez del texto".

**Consumo real:** ~10 llamadas de embeddings; corridas de 33–42 s.

**Tip Genie Code:** seleccioná `tool_run_readonly_sql` y preguntale *"¿qué consultas SQL peligrosas podrían pasar estos filtros?"*. Es una buena forma de encontrar huecos (y de tener una respuesta honesta para la entrevista).

---

## Fase 6 — El agente (el bucle, explicado línea por línea)

**Estado: `PROBADO CON CAMBIOS`** — hace falta MLflow 3 (ya lo instala `00_config`) y se completaron los modelos candidatos. La función `investigate` ya incluye el **refuerzo de runbooks** que se agregó en la Fase 8b (parámetro `exigir_runbook`): el porqué se cuenta allá.

**Objetivo:** escribir la función `investigate(batch_id)` que coordina al modelo y a las herramientas.

**Por qué escrito a mano:** un "agente" es solo un bucle `for`:

> 1. Le mostrás al modelo la conversación y las herramientas.
> 2. Si el modelo **pide** una herramienta, vos la ejecutás y le devolvés el resultado.
> 3. Repetís hasta que proponga una solución (o se agote el máximo de pasos).

Entender esto te quita el misterio de los frameworks (LangGraph, etc.). Una vez que sabés el bucle, migrar a un framework es fácil; al revés es difícil.

### Cómo es un mensaje (para que el código no sea magia)

La conversación es una lista de mensajes. Cada mensaje tiene un `role`:

| role | Quién | Ejemplo |
|---|---|---|
| `system` | Tus reglas | "Sos un asistente de guardia…" |
| `user` | La petición | "Investigá el lote X" |
| `assistant` | El modelo | Texto, **o** un pedido de herramientas (`tool_calls`) |
| `tool` | El resultado de una herramienta | El JSON que devolvió tu función |

Cada pedido de herramienta trae un `id`; la respuesta (`role: tool`) tiene que traer ese mismo `tool_call_id` para que el modelo sepa a qué pedido responde.

### Notebook `06_agent` (solo definiciones)

#### Celdas 1 y 2 — Traer configuración y herramientas

```text
%run ./00_config
```

```text
%run ./05_tools
```

#### Celda 3 — Activar el trazado y definir las reglas del agente

```python
import time

import mlflow

mlflow.openai.autolog()

SYSTEM = """Sos un asistente de guardia (on-call) de datos de AndesRetail.
Tu tarea: investigar un lote de datos que falló y proponer UNA solución para que la apruebe un humano.

Reglas:
1. Empezá siempre con get_run_history y get_dq_results.
2. Usá run_readonly_sql solo si necesitás confirmar una hipótesis con datos.
3. Consultá search_runbooks antes de proponer una acción.
4. Nunca inventes información: todo lo que escribas en 'evidence' debe salir de lo que devolvieron
   las herramientas (citá nombres de controles, números de filas y mensajes de error).
5. Terminá llamando a propose_fix exactamente una vez.
   Si no podés determinar la causa, usá root_cause='unknown' y action='ESCALATE_TO_HUMAN'.
6. No tenés permiso para ejecutar cambios. Solo proponés."""


def _text(content):
    """Algunos modelos devuelven el contenido como lista de bloques; nos quedamos solo con texto simple."""
    return content if isinstance(content, str) else ""
```

**Qué hace:** activa el registro automático de llamadas al modelo y define el **system prompt**.

**Cómo leerlo**

- `mlflow.openai.autolog()`: **una línea** que hace que cada llamada al modelo quede registrada (qué se envió, qué se recibió, cuánto tardó). Esas son las **trazas** que verás en la pestaña **Experiments**.
- `SYSTEM = """..."""`: texto de varias líneas con las reglas. Fijate el diseño:
  - Reglas **cortas y numeradas** (los modelos siguen mejor reglas claras).
  - La regla 4 pide **evidencia citada**: es lo que después medimos en la evaluación.
  - La regla 5 da una **salida segura** ("unknown" + escalar). Un agente sin salida segura inventa.
  - La regla 6 es informativa; **la barrera real está en el código** (`propose_fix` no ejecuta nada).
- `_text(content)`: función de ayuda; si el contenido no es un texto simple, devuelve vacío (evita errores con modelos que devuelven bloques).

#### Celda 4 — La función `investigate` (el bucle)

```python
@mlflow.trace
def investigate(batch_id: str, max_steps: int = 8, dry_run: bool = False, model: str = None,
                exigir_runbook: bool = True) -> dict:
    model = model or MODEL
    funcs = {
        "get_run_history": tool_get_run_history,
        "get_dq_results": tool_get_dq_results,
        "run_readonly_sql": tool_run_readonly_sql,
        "search_runbooks": tool_search_runbooks,
        "propose_fix": lambda **kw: tool_propose_fix(dry_run=dry_run, **kw),
    }
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Investigá el lote {batch_id} y proponé una solución."},
    ]
    tools_called, proposal, nudged = [], None, False
    p_tok = c_tok = 0
    t0 = time.time()

    for step in range(max_steps):
        resp = client.chat.completions.create(
            model=model, messages=messages, tools=TOOLS, temperature=0)
        usage = getattr(resp, "usage", None)
        if usage:
            p_tok += getattr(usage, "prompt_tokens", 0) or 0
            c_tok += getattr(usage, "completion_tokens", 0) or 0

        msg = resp.choices[0].message

        # Caso A: el modelo respondió texto sin pedir ninguna herramienta
        if not msg.tool_calls:
            if proposal or nudged:
                break
            nudged = True            # un único recordatorio antes de rendirse
            messages.append({"role": "assistant", "content": _text(msg.content) or "(sin respuesta)"})
            messages.append({"role": "user",
                             "content": "Todavía no registraste la propuesta. Terminá llamando a propose_fix."})
            continue

        # Caso B: el modelo pidió una o más herramientas
        messages.append({
            "role": "assistant",
            "content": _text(msg.content),
            "tool_calls": [{"id": c.id, "type": "function",
                            "function": {"name": c.function.name, "arguments": c.function.arguments}}
                           for c in msg.tool_calls],
        })
        for call in msg.tool_calls:
            name = call.function.name
            tools_called.append(name)
            try:
                args = json.loads(call.function.arguments or "{}")
                if name == "propose_fix" and exigir_runbook and "search_runbooks" not in tools_called:
                    # Refuerzo (Fase 8): la regla 3 del prompt no alcanzó; la hacemos cumplir desde el código.
                    result = {"error": "Todavía no consultaste search_runbooks. Buscá el runbook de la falla "
                                       "que encontraste y después volvé a llamar a propose_fix."}
                else:
                    result = funcs[name](**args) if name in funcs else {"error": f"Herramienta desconocida: {name}"}
            except Exception as e:          # el error vuelve al modelo para que se corrija
                result = {"error": f"{type(e).__name__}: {str(e)[:300]}"}
            if name == "propose_fix" and isinstance(result, dict) and "proposal_id" in result:
                proposal = result
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": json.dumps(result, default=str)})
        if proposal:
            break

    duration = time.time() - t0
    outcome = "PROPOSED" if proposal else "NO_PROPOSAL"
    if not dry_run:
        schema = ("audit_id string, batch_id string, started_at timestamp, duration_s double, steps int, "
                  "tools_called string, prompt_tokens long, completion_tokens long, outcome string")
        row = [(str(uuid.uuid4())[:8], batch_id, dt.datetime.utcnow(), duration, len(tools_called),
                ",".join(tools_called), p_tok, c_tok, outcome)]
        spark.createDataFrame(row, schema).write.mode("append").saveAsTable("ops_agent_audit")

    return {
        "batch_id": batch_id,
        "root_cause": proposal["root_cause"] if proposal else "unknown",
        "action": proposal["action"] if proposal else "ESCALATE_TO_HUMAN",
        "evidence": proposal["evidence"] if proposal else "",
        "confidence": proposal["confidence"] if proposal else 0.0,
        "proposal_id": proposal["proposal_id"] if proposal else None,
        "tools_called": tools_called,
        "steps": len(tools_called),
        "prompt_tokens": p_tok,
        "completion_tokens": c_tok,
        "duration_s": round(duration, 2),
        "outcome": outcome,
    }
```

**Qué hace:** ejecuta la investigación completa de un lote y devuelve un diccionario con el resultado.

**Cómo leerlo, bloque por bloque**

1. **`@mlflow.trace`** (encima de `def`): un *decorador*. Hace que toda la función quede registrada como una **traza** con sus pasos anidados.
2. **Parámetros:** `max_steps=8` (tope de vueltas: **un agente sin tope puede gastar tu cuota entera**), `dry_run=False` (ensayo: no escribe), `model=None` (para comparar modelos; si no se pasa, usa `MODEL`).
3. **`funcs`:** un diccionario "nombre de la herramienta → función Python". Es la **única** lista de cosas que el modelo puede lograr que se ejecuten. `lambda **kw: ...` es una mini-función que agrega `dry_run` a `propose_fix`.
4. **`messages`:** la conversación inicial: reglas + petición.
5. **El bucle `for step in range(max_steps)`:**
   - Llama al modelo: `client.chat.completions.create(model=..., messages=..., tools=TOOLS, temperature=0)`. `temperature=0` = respuestas lo más estables posible.
   - Suma los tokens consumidos (`usage`).
   - **Caso A (sin `tool_calls`):** el modelo contestó con texto. Si ya propuso o ya lo recordamos una vez, cortamos. Si no, le **recordamos una vez** que termine con `propose_fix` (`continue` salta a la siguiente vuelta). Esto evita perder casos por un modelo "conversador".
   - **Caso B (con `tool_calls`):** primero se agrega a `messages` el pedido del modelo (**es obligatorio**: la API exige ver el pedido antes de su respuesta). Luego, **por cada** herramienta pedida:
     - `json.loads(...)`: los argumentos llegan como **texto JSON**; esto los convierte en diccionario.
     - `funcs[name](**args)`: llama a la función con esos argumentos (`**` expande el diccionario a parámetros con nombre).
     - `try/except`: **si la herramienta falla, no se rompe el agente**; el error se le devuelve al modelo como resultado para que lo corrija.
     - `role: tool` con el mismo `tool_call_id`: así el modelo sabe a qué pedido corresponde.
   - Si `propose_fix` devolvió un `proposal_id`, hay propuesta y se corta. Si devolvió un **error** de validación, `proposal` sigue en `None` y el modelo tiene otra vuelta para corregir.
6. **Auditoría:** si no es ensayo, se guarda una fila en `ops_agent_audit` (duración, pasos, tokens, resultado).
7. **`return`:** devuelve todo lo necesario para evaluar: causa, acción, evidencia, herramientas usadas, tokens y duración. Si no hubo propuesta, el valor por defecto es **`unknown` + `ESCALATE_TO_HUMAN`** (ante la duda, a una persona).

🔧 **El refuerzo (agregado en la Fase 8b):**

- `exigir_runbook: bool = True`: un parámetro nuevo. Por defecto está activado.
- `if name == "propose_fix" and exigir_runbook and "search_runbooks" not in tools_called:`: si el modelo quiere proponer y **todavía no consultó ningún runbook**, la herramienta **no se ejecuta**. En su lugar, el modelo recibe un error que le dice que consulte primero. Como todo error de herramienta, vuelve al modelo, que lo lee y se corrige: busca el runbook y vuelve a proponer.
- `investigate(lote, exigir_runbook=False)` lo apaga: así se mide el "antes y después" con el mismo código.

Por qué hizo falta: la regla 3 del prompt ("consultá search_runbooks antes de proponer") el modelo la cumplía 1 de cada 28 veces. La historia completa, con números, está en la Fase 8b.

**Cómo se usa:** `investigate("B-20261111-sch", dry_run=True)`. En la Fase 7 se llama sin `dry_run`.

### Estructura del notebook `06_agent`

| Celda | Tipo | Qué contiene |
|---|---|---|
| 1 | `%run` (sola en su celda) | `%run ./00_config` |
| 2 | `%run` (sola en su celda) | `%run ./05_tools` |
| 3 | Python | Activar el trazado y definir las reglas del agente |
| 4 | Python | La función `investigate` (el bucle) |

Total: **4 celdas**. El código completo está en el Anexo.

### Notebook `06b_test_agent` (probar el agente en pocos casos)

#### Celdas 1 a 3 — Traer configuración, herramientas y agente (cada `%run` en su celda)

```text
%run ./00_config
```

```text
%run ./05_tools
```

```text
%run ./06_agent
```

#### Celda 4 — Investigar un lote con cambio de esquema

```python
def un_lote(falla):
    fila = spark.sql(
        "SELECT batch_id FROM ops_scenarios WHERE fault = :f ORDER BY batch_id LIMIT 1",
        {"f": falla}).first()
    return fila["batch_id"]


lote = un_lote("schema_drift")
resultado = investigate(lote, dry_run=True)
print(json.dumps(resultado, indent=2, ensure_ascii=False))
```

**Qué hace:** corre el agente en **modo ensayo** sobre un lote que falló por cambio de columnas.

**Debe pasar:** algo parecido a `root_cause: "schema_drift"`, `action: "REQUEST_SOURCE_RESEND"`, `tools_called` con `get_run_history`, `get_dq_results`/`search_runbooks` y `propose_fix`, y una `evidence` que menciona `SchemaError` y las columnas. El orden y la cantidad de herramientas puede variar entre ejecuciones.

**Resultado real** (esta corrida fue con `MODEL = databricks-meta-llama-3-3-70b-instruct`, antes de elegir gpt-oss):

```text
"root_cause": "schema_drift",
"action": "REQUEST_SOURCE_RESEND",
"evidence": "Error de esquema en la tarea ingest_bronze. Columnas faltantes: ['amount']. Runbook RB-01 sugiere cambio de esquema en el archivo de origen.",
"tools_called": ["get_run_history", "get_dq_results", "search_runbooks", "propose_fix"],
"prompt_tokens": 8187, "completion_tokens": 171, "duration_s": 5.76, "outcome": "PROPOSED"
```

**Ver la traza:** debajo de la celda aparece una vista del recorrido; también en el menú **Experiments**, abrí el experimento de este notebook y entrá a una traza. Vas a ver cada llamada al modelo (qué se le mandó y qué contestó) y cada herramienta con sus entradas y salidas. **Esto es lo que usás para depurar.**

#### Celda 5 — Un caso donde el agente debe NO decidir

```python
lote = un_lote("late_data")
resultado = investigate(lote, dry_run=True)
print(resultado["root_cause"], "|", resultado["action"], "|", resultado["risk"] if "risk" in resultado else "")
print("Evidencia:", resultado["evidence"])
```

**Qué mirar:** la acción correcta es `ESCALATE_TO_HUMAN` (el runbook RB-04 explica por qué: cargar datos retroactivos puede pisar reportes ya enviados). Si el agente propone cargar igual, **ese es un hallazgo importante**: anotalo, lo vas a mejorar en la Fase 8.

#### Celda 6 (opcional) — Comparar modelos en 3 lotes

```python
CANDIDATOS = ["databricks-gpt-oss-20b", "databricks-qwen3-next-80b-a3b-instruct",
              "databricks-meta-llama-3-3-70b-instruct"]

for m in CANDIDATOS:
    for falla in ["duplicates", "bad_type", "volume_drop"]:
        r = investigate(un_lote(falla), dry_run=True, model=m)
        print(f"{m:45s} {falla:12s} -> {r['root_cause']:14s} {r['action']:22s} "
              f"pasos={r['steps']} tokens={r['prompt_tokens'] + r['completion_tokens']} seg={r['duration_s']}")
```

**Qué hace:** corre los mismos 3 lotes con cada modelo candidato e imprime una línea por prueba: lo que respondió, cuántos pasos, cuántos tokens y cuántos segundos.

**Cómo usarlo:** es la mini-versión de la elección de modelo de la sección B2. Descartá modelos que fallen acá; los que queden se comparan a fondo en la Fase 8.

**Resultado real** (celda 5 con Llama 3.3: `late_data | ESCALATE_TO_HUMAN`, evidencia `max_lag_days con metric=5.0 y threshold=2.0` ✅). Celda 6:

```text
databricks-gpt-oss-20b                  duplicates   -> duplicates     DEDUPLICATE_BATCH      pasos=3 tokens=3410 seg=3.7
databricks-gpt-oss-20b                  bad_type     -> bad_type       QUARANTINE_BAD_ROWS    pasos=3 tokens=3459 seg=64.02
databricks-gpt-oss-20b                  volume_drop  -> volume_drop    REQUEST_SOURCE_RESEND  pasos=5 tokens=6710 seg=64.87
databricks-qwen3-next-80b-a3b-instruct  duplicates   -> unknown        ESCALATE_TO_HUMAN      pasos=4 tokens=9634 seg=5.51
databricks-qwen3-next-80b-a3b-instruct  bad_type     -> unknown        ESCALATE_TO_HUMAN      pasos=4 tokens=9361 seg=65.49
databricks-qwen3-next-80b-a3b-instruct  volume_drop  -> unknown        ESCALATE_TO_HUMAN      pasos=4 tokens=9276 seg=65.16
databricks-meta-llama-3-3-70b-instruct  duplicates   -> duplicates     DEDUPLICATE_BATCH      pasos=4 tokens=8745 seg=10.5
databricks-meta-llama-3-3-70b-instruct  bad_type     -> bad_type       QUARANTINE_BAD_ROWS    pasos=4 tokens=8738 seg=64.66
databricks-meta-llama-3-3-70b-instruct  volume_drop  -> volume_drop    REQUEST_SOURCE_RESEND  pasos=4 tokens=8729 seg=74.12
```

(Esta corrida fue **antes** del refuerzo de la Fase 8b: hoy gpt-oss gastaría más tokens, porque además consulta runbooks.)

### Estructura del notebook `06b_test_agent`

| Celda | Tipo | Qué contiene |
|---|---|---|
| 1 | `%run` (sola en su celda) | `%run ./00_config` |
| 2 | `%run` (sola en su celda) | `%run ./05_tools` |
| 3 | `%run` (sola en su celda) | `%run ./06_agent` |
| 4 | Python | Investigar un lote con cambio de esquema |
| 5 | Python | Un caso donde el agente debe NO decidir |
| 6 | Python | Comparar modelos en 3 lotes |

Total: **6 celdas**. El código completo está en el Anexo.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| El agente da vueltas y nunca propone | Tope de pasos agotado | Abrí la traza: ¿qué herramienta repite? Ajustá el prompt o la descripción de la herramienta |
| `BadRequestError` sobre el formato de mensajes | Se omitió el mensaje `assistant` con `tool_calls` antes de los `tool` | El código ya lo agrega; revisá que no hayas borrado ese bloque |
| Error que menciona `temperature` | Algunos modelos de razonamiento no aceptan ese parámetro | Quitá `temperature=0` de la llamada |
| `JSONDecodeError` en los argumentos | El modelo produjo un JSON inválido | Ya está capturado: el error vuelve al modelo y se corrige |
| El modelo inventa una causa fuera de la lista | El `enum` no se respetó | La herramienta lo rechaza y devuelve las opciones; si pasa seguido, probá otro modelo |
| Resultados distintos en cada corrida | Los modelos no son 100 % deterministas | Por eso evaluás con muchos casos, no con uno (Fase 8) |
| `outcome = NO_PROPOSAL` | Tope de pasos o el modelo no llamó a `propose_fix` | Mirá la traza; este resultado también se mide |
| Error 429 | Cuota agotada | Esperá el reinicio o usá un modelo más chico |
| `AttributeError: module 'mlflow' has no attribute 'trace'` | MLflow viejo (pasa en Jobs serverless) | `00_config` instala `mlflow>=3` |
| Algunas investigaciones tardan ~60 s | Límite de pedidos por segundo: el cliente espera y reintenta solo | Es normal en Free Edition; no es el modelo |
| El modelo escribe `propose_fix(...)` como texto y no hay propuesta | Ese modelo no "llama" bien a herramientas (pasó con qwen3) | Mirá la traza; cambiá de modelo |

**Qué aprendiste:** el bucle de un agente, tool calling, manejo de errores de herramientas, trazabilidad, topes de seguridad, y por qué `dry_run` es un patrón clave (probar sin efectos).

**Tip Genie Code:** si la traza te parece confusa, copiá el JSON de un paso y preguntale *"explicame qué pasó en este paso del agente"*.

### 🧪 Qué pasó cuando lo probé

**1. `@mlflow.trace` no existía.** En un Job serverless viene `mlflow-skinny` 2.11.4, una versión mínima que no tiene trazas. Se agregó `mlflow>=3` a la instalación condicional de `00_config` (se instaló la 3.18.2). Las trazas quedan en **Experiments**, en un experimento con el nombre del notebook, dentro de tu carpeta. Fueron clave para todo lo que sigue.

**2. Un modelo "fallaba" razonando bien.** `qwen3-next-80b` sacó 0 de 3. El resultado decía `unknown | ESCALATE_TO_HUMAN`, y parecía que no entendía nada. **Las trazas mostraron otra cosa:** investigaba bien (usaba las 4 herramientas, incluso una consulta SQL que encontraba los ids repetidos), pero al final **escribía** `propose_fix(batch_id=..., root_cause="duplicates", ...)` como texto, en vez de pedir la herramienta. El agente le recordaba una vez, qwen3 repetía el texto y el agente terminaba sin propuesta.
- Arreglo posible (no aplicado): en el recordatorio, pasar `tool_choice="required"`, que obliga a llamar a una herramienta (qwen3 lo aceptó en la Fase 0).
- Por qué no lo apliqué: había dos modelos que andaban sin parches.
- **Lección:** mirá las trazas, no solo la métrica. El error estaba en el *formato*, no en el razonamiento.

**3. Las investigaciones de 64 segundos.** 6 de 11 investigaciones tardaron ~64 s en vez de 4–10 s. En las trazas, **una sola** llamada al modelo tardaba 60–71 s y todas las demás, menos de 1 s. Que sean casi exactamente 60 s apunta al límite de pedidos por segundo de Free Edition: el cliente de OpenAI recibe un 429, espera lo que le indica el servidor y reintenta solo. La traza no muestra el 429, así que es la **causa probable**, no confirmada. **Lección:** un promedio de tiempo puede mentir; mirá la distribución.

**4. La elección del modelo.** Con estos datos (gpt-oss 3/3 con la mitad de tokens que Llama 3/3), el modelo elegido fue **`databricks-gpt-oss-20b`**, y se cambió en `00_config`. La comparación completa, con la evaluación grande y los precios, está en B2.

**Consumo real:** ~80 mil tokens (11 investigaciones + 1 de medición); `06b` tardó 506 s.

---

## Fase 7 — Aprobación humana y ejecución segura

**Estado: `PROBADO CON CAMBIOS`** — las aprobaciones dan exactamente los números esperados. Cambio: `review()` ahora avisa si el id no existe o ya estaba decidido.

**Objetivo:** que **nada** se ejecute sin que una persona lo apruebe, y que lo ejecutable sea una **lista blanca** pequeña.

**Por qué:** separar *proponer* de *ejecutar* es el patrón central de seguridad en agentes. Además queda un **registro auditable**: quién aprobó qué y cuándo.

### Estados de una propuesta

```
PENDING_APPROVAL ──(humano aprueba)──> APPROVED ──(apply_approved)──> APPLIED / APPLY_FAILED / ACKNOWLEDGED
        └───────────(humano rechaza)──> REJECTED
```

- `APPLIED`: se ejecutó una acción segura (reproceso con cuarentena/deduplicación).
- `ACKNOWLEDGED`: se aprobó una acción que **no es del sistema** (pedir reenvío a la fuente, escalar): no se toca ningún dato, queda registrada.
- `APPLY_FAILED`: se intentó y falló (el error queda en `ops_pipeline_runs`).

### Notebook `07a_investigate_pending` (automático: apto para un Job)

#### Celdas 1 a 3 — Traer configuración, herramientas y agente (cada `%run` en su celda)

```text
%run ./00_config
```

```text
%run ./05_tools
```

```text
%run ./06_agent
```

#### Celda 4 — Investigar los lotes fallados que aún no tienen propuesta

```python
LIMITE = 6   # cuántos incidentes investigar por corrida (cuidá tu cuota)

pendientes = spark.sql("""
    SELECT DISTINCT r.batch_id
    FROM ops_pipeline_runs r
    LEFT JOIN ops_incident_proposals p ON p.batch_id = r.batch_id
    WHERE r.status IN ('FAILED', 'DQ_FAILED') AND p.batch_id IS NULL
    ORDER BY r.batch_id
""").collect()
print(len(pendientes), "lotes fallados sin propuesta")

for row in pendientes[:LIMITE]:
    out = investigate(row.batch_id)
    print(row.batch_id, "->", out["root_cause"], "|", out["action"], "|", out["outcome"])
```

**Qué hace:** busca los lotes cuyo pipeline falló y que todavía **no tienen ninguna propuesta**, e investiga los primeros `LIMITE`.

**Cómo leerlo**

- `LEFT JOIN ... WHERE p.batch_id IS NULL`: es el patrón SQL "dame los que **no** tienen coincidencia" (lotes sin propuesta).
- `status IN ('FAILED', 'DQ_FAILED')`: solo los lotes con problema.
- `pendientes[:LIMITE]`: **corta la lista** a los primeros 6 (`[:6]` = "hasta el sexto elemento").
- `investigate(row.batch_id)` **sin `dry_run`**: esta vez **sí escribe** la propuesta en `ops_incident_proposals` y la auditoría en `ops_agent_audit`.

**Debe pasar:** `24 lotes fallados sin propuesta` (o 28 si ya agregaste los de robustez de la Fase 8; si corriste `08b`, sus lotes `R-` se limpian al final y no cuentan) y 6 líneas con causa, acción y `PROPOSED`. Como los lotes están ordenados por identificador, los 6 primeros son **uno de cada tipo de falla**.

**Resultado real** (segunda tanda; la primera ya había investigado los 6 anteriores):

```text
18 lotes fallados sin propuesta
B-20261117-sch -> schema_drift | REQUEST_SOURCE_RESEND | PROPOSED
B-20261118-dup -> duplicates | DEDUPLICATE_BATCH | PROPOSED
B-20261119-nul -> null_keys | QUARANTINE_BAD_ROWS | PROPOSED
B-20261120-lat -> late_data | REQUEST_SOURCE_RESEND | PROPOSED     <- acción equivocada (debía escalar)
B-20261121-vol -> volume_drop | REQUEST_SOURCE_RESEND | PROPOSED
B-20261122-bad -> bad_type | QUARANTINE_BAD_ROWS | PROPOSED
```

Puede aparecer un aviso `DeprecationWarning: datetime.datetime.utcnow() is deprecated`: es solo un aviso de Python 3.12+ sobre una función que el código usa para la hora; no afecta el resultado.

### Estructura del notebook `07a_investigate_pending`

| Celda | Tipo | Qué contiene |
|---|---|---|
| 1 | `%run` (sola en su celda) | `%run ./00_config` |
| 2 | `%run` (sola en su celda) | `%run ./05_tools` |
| 3 | `%run` (sola en su celda) | `%run ./06_agent` |
| 4 | Python | Investigar los lotes fallados que aún no tienen propuesta |

Total: **4 celdas**. El código completo está en el Anexo.

### Notebook `07b_review_and_apply` (lo hace una persona)

#### Celdas 1 y 2 — Traer configuración y pipeline (cada `%run` en su celda)

```text
%run ./00_config
```

```text
%run ./03_pipeline
```

**Por qué `03_pipeline`:** la ejecución segura reutiliza `build_silver` y `build_gold`.

#### Celda 3 — Ver la cola de aprobación

```sql
%sql
SELECT proposal_id, batch_id, root_cause, action, risk, confidence, evidence
FROM ops_incident_proposals
WHERE status = 'PENDING_APPROVAL'
ORDER BY batch_id
```

**Qué hace:** lista lo que el agente propuso y espera decisión. **Esta es la pantalla de trabajo de la persona de guardia.** Para cada fila, leé `evidence` y preguntate: ¿esto está respaldado por los datos? Si querés verificar, consultá tú mismo `ops_dq_results` del lote.

#### Celda 4 — Las funciones de revisión y de ejecución

```python
def review(proposal_id, decision, reviewer, comment=""):
    assert decision in ("APPROVED", "REJECTED"), "decision debe ser APPROVED o REJECTED"
    res = spark.sql(
        "UPDATE ops_incident_proposals "
        "SET status = :d, reviewed_by = :r, reviewed_at = current_timestamp(), review_comment = :c "
        "WHERE proposal_id = :p AND status = 'PENDING_APPROVAL'",
        {"d": decision, "r": reviewer, "c": comment, "p": proposal_id}).first()
    n = res["num_affected_rows"]
    if n == 0:
        print(f"No se cambió nada: {proposal_id} no existe o ya no está PENDING_APPROVAL.")
    else:
        print(f"{proposal_id} -> {decision}")


SAFE_ACTIONS = {"QUARANTINE_BAD_ROWS", "DEDUPLICATE_BATCH"}      # lista blanca de acciones ejecutables


def apply_approved():
    props = spark.sql(
        "SELECT proposal_id, batch_id, action FROM ops_incident_proposals WHERE status = 'APPROVED'"
    ).collect()
    if not props:
        print("No hay propuestas aprobadas pendientes de aplicar.")
    for p in props:
        if p.action in SAFE_ACTIONS:
            ok = build_silver(p.batch_id, force=True) and build_gold(p.batch_id)
            new_status = "APPLIED" if ok else "APPLY_FAILED"
        else:
            new_status = "ACKNOWLEDGED"      # reenvío o escalamiento: acción humana, no se toca nada
        spark.sql("UPDATE ops_incident_proposals SET status = :s WHERE proposal_id = :p",
                  {"s": new_status, "p": p.proposal_id})
        print(p.batch_id, p.action, "->", new_status)
```

**Qué hace:** define las dos funciones. **Todavía no se ejecuta ninguna.**

**`review`**

- `assert decision in (...)`: si escribís cualquier otra palabra, falla con ese mensaje (evita estados raros).
- El `UPDATE` cambia el estado, registra **quién** (`reviewer`) y **cuándo** (`current_timestamp()`), y guarda tu comentario.
- `AND status = 'PENDING_APPROVAL'`: **solo se puede decidir sobre lo pendiente**. Si ejecutás `review` dos veces con el mismo id, la segunda no cambia nada (no se puede "re-aprobar" algo ya cerrado).
- 🔧 `.first()` y `res["num_affected_rows"]`: en Databricks, un `UPDATE` devuelve una fila que dice **cuántas filas cambió**. Si es 0, el id no existe (lo pegaste mal) o ya no estaba pendiente, y ahora te lo avisa con `No se cambió nada: ...`. En la guía original no avisaba nada, y era fácil creer que habías aprobado algo que no se aprobó.
- Los comentarios libres van como **parámetro** (`:c`), no pegados en el texto del SQL: un apóstrofe en tu comentario no rompe la consulta.

**`apply_approved`**

- Toma solo las `APPROVED`.
- `if p.action in SAFE_ACTIONS`: **solo dos acciones se ejecutan**, y ambas son reprocesos de Silver con `force=True` (aparta las filas malas y deduplica, y recalcula Gold). Cualquier otra se marca `ACKNOWLEDGED` sin tocar datos.
- `build_silver(...) and build_gold(...)`: el `and` hace que Gold se construya **solo si** Silver terminó bien.
- **Limitación honesta:** en este proyecto, `QUARANTINE_BAD_ROWS` y `DEDUPLICATE_BATCH` ejecutan el mismo reproceso (que hace ambas cosas). En producción serían procesos distintos. Mencionalo en el README.

#### Celda 5 — Decidir sobre una propuesta (hacelo vos)

```python
review("PEGÁ_ACÁ_UN_proposal_id", "APPROVED", "tu.nombre", "Verifiqué dup_rate y los duplicados en bronze")
```

**De dónde sale el `proposal_id`:** es un código de 8 caracteres (por ejemplo `da1de127`) que genera `propose_fix`. Lo ves en la primera columna de la tabla de la celda 3: buscá la fila del lote que querés decidir y copiá ese valor. **Tus ids van a ser otros**: se generan al azar en cada propuesta.

**Cómo se usa:** copiá un `proposal_id` de la tabla de la celda 3 (por ejemplo, el del lote `...-dup`), pegalo entre las comillas y ejecutá. Tiene que imprimir `<id> -> APPROVED`. Si imprime `No se cambió nada`, revisá el id. Para **rechazar**, cambiá `"APPROVED"` por `"REJECTED"` y explicá el motivo en el comentario. **Practicá las dos decisiones**: aprobá 3 o 4 propuestas y rechazá 1 (por ejemplo, la de `late_data` si querés mantener los datos fuera hasta consultar a negocio).

#### Celda 6 — Ejecutar lo aprobado

```python
apply_approved()
```

**Debe pasar:** una línea por cada propuesta aprobada: las de `DEDUPLICATE_BATCH`/`QUARANTINE_BAD_ROWS` terminan `APPLIED`; las de `REQUEST_SOURCE_RESEND`/`ESCALATE_TO_HUMAN`, `ACKNOWLEDGED`.

#### Celda 7 — Verificar el efecto real sobre los datos

```sql
%sql
SELECT 'silver' AS capa, batch_id, count(*) AS filas FROM silver_orders GROUP BY batch_id
UNION ALL
SELECT 'cuarentena', batch_id, count(*) FROM silver_quarantine GROUP BY batch_id
ORDER BY capa, batch_id
```

**Qué mirar:** el lote de duplicados aprobado aparece en `silver` con **1000 filas** (se eliminaron las 80 repetidas). El de claves nulas aparece con **970 filas** en `silver` y **30 en cuarentena**. Los lotes que **no** aprobaste **no aparecen en Silver**: el sistema no cargó nada que una persona no hubiera aceptado.

**Resultado real** (propuestas reales de `gpt-oss-20b`; aprobé 4 y rechacé 1):

| Propuesta | Decisión | Estado final | Silver / cuarentena / Gold |
|---|---|---|---|
| `B-20261112-dup` → `DEDUPLICATE_BATCH` | APPROVED | `APPLIED` | 1000 / 0 / 8 |
| `B-20261113-nul` → `QUARANTINE_BAD_ROWS` | APPROVED | `APPLIED` | 970 / 30 / 8 |
| `B-20261116-bad` → `QUARANTINE_BAD_ROWS` | APPROVED | `APPLIED` | 900 / 100 / 8 |
| `B-20261111-sch` → `REQUEST_SOURCE_RESEND` | APPROVED | `ACKNOWLEDGED` | 0 / 0 / 0 (no se toca nada) |
| `B-20261114-lat` → `QUARANTINE_BAD_ROWS` (**incorrecta**: debía escalar) | REJECTED | `REJECTED` | 0 / 0 / 0 (no se ejecutó) |

Re-aprobar una propuesta ya `APPLIED`, aprobar un id inexistente y volver a ejecutar `apply_approved()` no cambiaron ningún conteo: es **idempotente**.

### Estructura del notebook `07b_review_and_apply`

| Celda | Tipo | Qué contiene |
|---|---|---|
| 1 | `%run` (sola en su celda) | `%run ./00_config` |
| 2 | `%run` (sola en su celda) | `%run ./03_pipeline` |
| 3 | SQL (`%sql`) | Ver la cola de aprobación |
| 4 | Python | Las funciones de revisión y de ejecución |
| 5 | Python | Decidir sobre una propuesta (hacelo vos) |
| 6 | Python | Ejecutar lo aprobado |
| 7 | SQL (`%sql`) | Verificar el efecto real sobre los datos |

Total: **7 celdas**. El código completo está en el Anexo.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| El `UPDATE` no cambia nada | El `proposal_id` es incorrecto o ya no estaba pendiente | Copiá el id exacto de la cola |
| `AssertionError: decision debe ser...` | Escribiste otra palabra | Usá `"APPROVED"` o `"REJECTED"` |
| `APPLY_FAILED` | `build_silver(force=True)` falló | Mirá `ops_pipeline_runs` del lote: el error quedó registrado |
| La cola está vacía | No ejecutaste `07a` o ya decidiste todo | Ejecutá `07a_investigate_pending` |
| Querés que ejecute más acciones | Tentación de ampliar la lista blanca | Agregá **una** acción por vez, con su prueba, y siempre bajo aprobación |

**Qué aprendiste:** HITL real (no decorativo), lista blanca, auditoría, y que se aprueba la **acción** (código tuyo), no el texto que escribió un modelo.

### 🧪 Qué pasó cuando lo probé

**El agente se equivocó y la persona lo frenó.** `07a` hizo 12 investigaciones reales con `gpt-oss-20b`: causa raíz **12/12**, acción **10/12**. Los dos errores fueron en `late_data`: una vez propuso cuarentena y otra reenvío, cuando lo correcto es escalar a una persona (el runbook RB-04 dice: "no cargar automáticamente; puede pisar reportes ya enviados"). En la tabla de arriba, la propuesta equivocada se **rechazó** y no se ejecutó nada. Esto es exactamente para lo que existe la aprobación humana.

**¿Por qué se equivocaba?** El agente llamó a `search_runbooks` en **1 de 12** investigaciones, aunque la regla 3 del prompt se lo pide. Sin leer RB-04, eligió una acción "razonable" pero equivocada. Se decidió **no arreglarlo todavía**: primero medirlo bien en la Fase 8 (con números reales del diseño original) y después reforzar y medir la mejora (Fase 8b).

**Una corrida que no lancé.** `07a` se ejecutó dos veces seguidas por un reintento automático de la herramienta con la que trabajaba. No hubo daño: la segunda corrida dijo `18 lotes fallados sin propuesta` y salteó los 6 ya investigados. **El diseño idempotente (investigar solo lo que no tiene propuesta) protegió el sistema de un error operativo real.**

**Tokens:** 3,1–5,0 mil por investigación. **Tiempo:** `07a` 103 s; aprobaciones y verificación 156 s.

---

## Fase 8 — Evaluación (lo que te diferencia)

**Estado: `PROBADO CON CAMBIOS`** — corrida completa real: `SUCCESS` en 1.386 s (23 min), ~250 mil tokens. Cambios: el juez de IA necesitaba que se le indique el modelo (fallaba **en silencio**), se completaron los candidatos y se agregaron 3 parámetros para poder usar este notebook dentro del Job de la Fase 10.

**Objetivo:** medir con números qué tan bien funciona el agente **y compararlo con una alternativa sin IA**.

**Por qué:** probar a mano 2 casos y decir "anda" no es ingeniería. Con evaluación podés detectar si un cambio de prompt empeoró todo, comparar modelos y **bloquear un cambio** si baja la calidad. Y con una **línea base sin IA** respondés la pregunta más incómoda de una entrevista: *"¿para qué necesitás un LLM?"*

### El diseño de la evaluación

| Pieza | Qué es |
|---|---|
| **28 casos** | Los 24 lotes con falla del catálogo + 4 lotes de **robustez** (`missing_file`: el archivo nunca llegó). La causa `missing_file` está en el runbook RB-09, pero **no hay ninguna regla escrita para ella** |
| **Respuesta correcta** | La columna `expected_*` de `ops_scenarios` |
| **Línea base sin IA** | Una función de `if/else` que mapea el control que falló a su causa. Sin modelos |
| **El agente** | `investigate(..., dry_run=True)` |
| **Scorers** | Reglas simples en código: causa correcta, acción correcta, usó herramientas de evidencia, terminó proponiendo, la evidencia cita una señal real |

### Cómo interpretar el resultado (leelo antes de correrlo)

Las 6 fallas del catálogo tienen una relación **1 a 1** con un control. Por eso **la línea base sin IA probablemente acierte casi todo**: es esperable y es un hallazgo honesto. Lo que el agente debería aportar es:

1. **Generalizar:** resolver `missing_file` leyendo el texto del error y el runbook, algo para lo que la línea base no tiene regla.
2. **Explicar:** dejar una evidencia en lenguaje natural lista para que la lea una persona.
3. **No decidir cuando no corresponde:** pedir escalamiento ante lo desconocido.

Si el agente **no** supera a la línea base, **no lo escondas**: reportalo y explicá cuándo valdría la pena el LLM (muchas causas, texto libre en los errores, mantenimiento de reglas). Esa honestidad es lo que más valoran los entrevistadores.

### Notebook `08_eval`

#### Celdas 1 a 4 — Traer configuración, pipeline, herramientas y agente (cada `%run` en su celda)

```text
%run ./00_config
```

```text
%run ./03_pipeline
```

```text
%run ./05_tools
```

```text
%run ./06_agent
```

#### Celda 4b — Parámetros (nueva)

🔧 **Cambio respecto de la guía original:** esta celda no existía. Hace falta para la Fase 10 (Job), pero a mano no cambia nada: los valores por defecto hacen lo mismo que la guía original.

```python
# Parámetros (widgets). Al correr a mano se usan los valores por defecto. En el Job (Fase 10) se pasan
# como "Job parameters": así probás la compuerta con GATE=1.01 sin editar el notebook.
dbutils.widgets.text("GATE", "0.80")              # umbral mínimo de aciertos
dbutils.widgets.text("PASO", "1")                 # 1 = los 28 casos; 4 = uno de cada 4 (ahorra cuota)
dbutils.widgets.text("COMPARAR_MODELOS", "si")    # "no" = termina después de la compuerta
GATE = float(dbutils.widgets.get("GATE"))
PASO = int(dbutils.widgets.get("PASO"))
COMPARAR_MODELOS = dbutils.widgets.get("COMPARAR_MODELOS").strip().lower()
print(f"GATE={GATE} | PASO={PASO} | COMPARAR_MODELOS={COMPARAR_MODELOS}")
```

**Qué hace:** crea tres **widgets** (cajitas de texto arriba del notebook) y lee su valor.

**Cómo leerlo**

- `dbutils.widgets.text("GATE", "0.80")`: crea una cajita llamada `GATE` con el valor por defecto `"0.80"`. Los widgets siempre son **texto**.
- `float(...)` / `int(...)`: convierten ese texto en número (decimal o entero).
- `GATE`: el umbral mínimo de la compuerta (celda 14).
- `PASO`: `1` evalúa los 28 casos; `4` evalúa uno de cada cuatro (7 casos). Sirve para pruebas baratas.
- `COMPARAR_MODELOS`: `"si"` corre todo; `"no"` termina apenas pasa la compuerta (celda 14b), sin la comparación de modelos ni el juez.
- `.strip().lower()`: saca espacios y pasa a minúsculas, así `" No "` también funciona.

**Por qué widgets:** cuando este notebook corre dentro de un **Job** (Fase 10), los "parámetros del Job" llenan estas cajitas. Así probás la compuerta con `GATE=1.01` **sin editar el notebook**, y no corrés el riesgo de olvidarte de volver a ponerlo en 0.80.

**Resultado real:** `GATE=0.8 | PASO=1 | COMPARAR_MODELOS=si`.

#### Celda 5 — Crear los 4 lotes de robustez (el archivo nunca llega)

```python
import datetime as dt

MIS = []
for k in range(4):
    day = dt.date(2026, 12, 1) + dt.timedelta(days=k)
    MIS.append((f"B-{day:%Y%m%d}-mis", "missing_file", "missing_file", "REQUEST_SOURCE_RESEND"))

spark.sql("DELETE FROM ops_scenarios WHERE fault = 'missing_file'")
schema = "batch_id string, fault string, expected_root_cause string, expected_action string"
spark.createDataFrame(MIS, schema).write.mode("append").saveAsTable("ops_scenarios")

for bid, fault, cause, action in MIS:
    print(bid, run_pipeline(bid))
```

**Qué hace:** registra 4 lotes que **no tienen archivo** y corre el pipeline sobre ellos. Como no hay CSV, `ingest_bronze` falla con un error de "ruta inexistente" y el resto de las tareas quedan `SKIPPED`. No hay ningún control de calidad que "avise": solo el texto del error.

**Cómo leerlo:** no llamamos a `make_batch`, así que no se crea carpeta ni archivo. `DELETE ... WHERE fault = 'missing_file'` antes de insertar hace que podás volver a ejecutar la celda sin duplicar. `run_pipeline` viene de `03_pipeline`.

**Debe pasar:** 4 líneas `... FAILED`. Mirá un caso con `SELECT * FROM ops_pipeline_runs WHERE batch_id LIKE '%-mis'`: el `error_message` contiene algo como "Path does not exist" o "PATH_NOT_FOUND" (el texto exacto depende de la versión).

**Resultado real:** `B-20261201-mis FAILED` (y los otros 3). El mensaje real: `[PATH_NOT_FOUND] Path does not exist: dbfs:/.../orders.csv. SQLSTATE: 42K03`.

#### Celda 6 — Armar los casos de evaluación

```python
rows = spark.sql("""
    SELECT batch_id, fault, expected_root_cause, expected_action
    FROM ops_scenarios WHERE fault IS NOT NULL ORDER BY batch_id""").collect()

eval_data = [{"inputs": {"batch_id": r.batch_id},
              "expectations": {"root_cause": r.expected_root_cause, "action": r.expected_action}}
             for r in rows][::PASO]
print(len(eval_data), "casos de evaluación")
```

**Qué hace:** convierte las filas de `ops_scenarios` en el formato que pide MLflow: cada caso tiene `inputs` (lo que recibe la función a evaluar) y `expectations` (la respuesta correcta).

- 🔧 `[::PASO]`: al final de la lista, toma uno de cada `PASO` casos. Con `PASO=1` (el valor por defecto) son todos.

**Debe pasar:** `28 casos de evaluación`.

**Resultado real:** `28 casos de evaluación`.

#### Celda 7 — La línea base sin IA

```python
CHECK_TO_CAUSE = {"min_rows": "volume_drop", "null_key_rate": "null_keys", "bad_type_rate": "bad_type",
                  "dup_rate": "duplicates", "max_lag_days": "late_data"}
CAUSE_TO_ACTION = {"schema_drift": "REQUEST_SOURCE_RESEND", "duplicates": "DEDUPLICATE_BATCH",
                   "null_keys": "QUARANTINE_BAD_ROWS", "late_data": "ESCALATE_TO_HUMAN",
                   "volume_drop": "REQUEST_SOURCE_RESEND", "bad_type": "QUARANTINE_BAD_ROWS",
                   "unknown": "ESCALATE_TO_HUMAN"}


def baseline_investigate(batch_id):
    """Regla fija, sin modelo: mapea el primer control que falló a su causa conocida."""
    runs = tool_get_run_history(batch_id)["runs"]
    fallidos = [c["check_name"] for c in tool_get_dq_results(batch_id)["checks"] if c["status"] == "FAIL"]
    if any(r["error_type"] == "SchemaError" for r in runs):
        cause = "schema_drift"
    elif fallidos:
        cause = CHECK_TO_CAUSE.get(fallidos[0], "unknown")
    else:
        cause = "unknown"
    return {"batch_id": batch_id, "root_cause": cause, "action": CAUSE_TO_ACTION[cause],
            "evidence": f"controles fallidos: {', '.join(fallidos)}" if fallidos else "sin controles fallidos",
            "tools_called": ["get_run_history", "get_dq_results"], "outcome": "PROPOSED"}
```

**Qué hace:** replica lo que haría un ingeniero con "reglas de oro" escritas de antemano, sin modelo.

**Cómo leerlo:** son dos diccionarios de traducción y una función con `if / elif / else`. Si hay un `SchemaError`, es `schema_drift`; si no, se mira el **primer control que falló** y se traduce a su causa; si nada coincide, `unknown` y se escala. `.get(x, "unknown")` devuelve `"unknown"` cuando la clave no existe.

**Por qué es importante:** es la **línea base**: lo mínimo que tu sistema tiene que superar para justificar su complejidad.

#### Celda 8 — Los scorers (cómo se puntúa)

```python
import os

import mlflow
import pandas as pd
from mlflow.genai.scorers import scorer

SIGNALS = ["min_rows", "null_key_rate", "bad_type_rate", "dup_rate", "max_lag_days",
           "SchemaError", "Path does not exist", "PATH_NOT_FOUND", "no such file"]


@scorer
def root_cause_correct(outputs, expectations):
    return outputs["root_cause"] == expectations["root_cause"]


@scorer
def action_correct(outputs, expectations):
    return outputs["action"] == expectations["action"]


@scorer
def used_evidence_tools(outputs):
    return any(t in outputs["tools_called"] for t in ("get_run_history", "get_dq_results"))


@scorer
def proposed(outputs):
    return outputs["outcome"] == "PROPOSED"


@scorer
def evidence_cites_signal(outputs):
    ev = (outputs.get("evidence") or "").lower()
    return any(s.lower() in ev for s in SIGNALS)


SCORERS = [root_cause_correct, action_correct, used_evidence_tools, proposed, evidence_cites_signal]
```

**Qué hace:** define 5 funciones que reciben la salida del sistema (`outputs`) y, si corresponde, la respuesta correcta (`expectations`), y devuelven `True` o `False`.

**Cómo leerlo**

- `@scorer`: decorador de MLflow que convierte la función en un "puntuador". MLflow le pasa automáticamente los argumentos que declarás por nombre (`outputs`, `expectations`).
- `root_cause_correct` / `action_correct`: comparan lo que respondió el sistema contra lo esperado.
- `used_evidence_tools`: ¿consultó el historial o los controles **antes** de proponer?
- `proposed`: ¿terminó con una propuesta?
- `evidence_cites_signal`: ¿la evidencia nombra **al menos una señal real** (un control, un error)? Es una regla simple, pero detecta respuestas "adivinadas" sin respaldo. `outputs.get("evidence") or ""` evita errores si el campo está vacío.

#### Celda 9 — Función para evaluar y guardar los resultados

```python
os.environ["MLFLOW_GENAI_EVAL_MAX_WORKERS"] = "2"   # pocas llamadas en paralelo: cuida tu cuota

NOMBRES = ["root_cause_correct", "action_correct", "used_evidence_tools", "proposed", "evidence_cites_signal"]


def metric_value(results, name):
    for key, value in results.metrics.items():
        if key == name or key.startswith(name + "/"):
            return value
    return None


def evaluate_system(system, predict_fn, data, model="-"):
    results = mlflow.genai.evaluate(data=data, predict_fn=predict_fn, scorers=SCORERS)
    resumen = {n: metric_value(results, n) for n in NOMBRES}
    filas = [(system, model, n, float(v) if v is not None else None, len(data), dt.datetime.utcnow())
             for n, v in resumen.items()]
    schema = "system string, model string, metric string, value double, n int, ts timestamp"
    spark.createDataFrame(filas, schema).write.mode("append").saveAsTable("ops_eval_results")
    return resumen


def make_predict(model):
    """Devuelve (función de predicción, lista donde se guardan las salidas) para poder medir tokens y tiempos."""
    store = []

    def predict(batch_id):
        out = investigate(batch_id, dry_run=True, model=model)
        store.append(out)
        return out
    return predict, store


def usage_summary(store):
    n = max(len(store), 1)
    return {"avg_tokens": round(sum(o["prompt_tokens"] + o["completion_tokens"] for o in store) / n),
            "avg_seconds": round(sum(o["duration_s"] for o in store) / n, 1),
            "avg_tool_calls": round(sum(o["steps"] for o in store) / n, 1)}
```

**Qué hace:** deja listas las herramientas para correr y registrar evaluaciones.

**Cómo leerlo**

- `os.environ[...] = "2"`: variable de entorno que limita las llamadas en paralelo durante la evaluación (si tu versión de MLflow no la reconoce, no pasa nada).
- `metric_value`: MLflow nombra las métricas como `root_cause_correct/mean`; esta función las busca por prefijo para no depender de la versión.
- `evaluate_system`: ejecuta `mlflow.genai.evaluate` (corre `predict_fn` sobre cada caso y aplica los scorers), arma un resumen y **lo guarda en la tabla `ops_eval_results`** (una fila por métrica, con fecha). Esa tabla alimenta el dashboard y sirve de historial: **así ves si una mejora realmente mejoró**.
- `make_predict(model)`: devuelve una función de predicción y una **lista `store`** donde se guarda cada salida; sirve para calcular después tokens y tiempos promedio. Una función definida **dentro** de otra puede usar sus variables (`store`, `model`): se llama *clausura*.
- `usage_summary`: promedia tokens, segundos y llamadas a herramientas.

#### Celda 10 — Evaluar la línea base (sin IA)

```python
resumen_base = evaluate_system("baseline_sin_ia", lambda batch_id: baseline_investigate(batch_id), eval_data)
print(resumen_base)
```

**Qué hace:** evalúa la línea base sobre los 28 casos.

**Debe pasar:** `root_cause_correct` y `action_correct` cerca de **0.86** (acierta los 24 casos del catálogo y falla los 4 de `missing_file`, porque no tiene regla para ellos). Es muy rápido: no usa modelos.

**Resultado real:**

```text
{'root_cause_correct': 0.857, 'action_correct': 0.857, 'used_evidence_tools': 1.0, 'proposed': 1.0, 'evidence_cites_signal': 0.714}
```

Exactamente lo anticipado: 24 de 28. Falla los 4 `missing_file` (los manda a `unknown` / `ESCALATE_TO_HUMAN`).

#### Celda 11 — Evaluar el agente

```python
predict_agente, store_agente = make_predict(MODEL)
resumen_agente = evaluate_system("agente", predict_agente, eval_data, MODEL)
print(resumen_agente)
print(usage_summary(store_agente))
```

**Qué hace:** evalúa el agente con el modelo elegido sobre los 28 casos y muestra el consumo promedio.

**Cuánto tarda:** 28 casos × varias llamadas al modelo: puede llevar varios minutos. **Si tu cuota se agota**, evaluá primero un subconjunto (poné `PASO` en `4` arriba del notebook: toma uno de cada cuatro) y seguí otro día.

**Resultado real** (diseño original, **sin** el refuerzo de la Fase 8b; es decir, `investigate(..., exigir_runbook=False)`):

```text
{'root_cause_correct': 1.0, 'action_correct': 0.893, 'used_evidence_tools': 1.0, 'proposed': 1.0, 'evidence_cites_signal': 0.964}
{'avg_tokens': 3474, 'avg_seconds': 35.2, 'avg_tool_calls': 3.0}
```

Tardó ~10 minutos. Una curiosidad: MLflow **corre una vez de más el primer caso** para validar que la función anda (`Testing model prediction with the first sample...`). Las notas no cambian, pero los promedios de tokens incluyen esa corrida extra.

> Con el código de esta guía (refuerzo activado), el resultado medido fue: causa **1,0** · acción **0,929** · ~7,4 mil tokens y ~52 s por investigación. Ver Fase 8b.

#### Celda 12 — La tabla comparativa (para tu README)

```python
tabla = pd.DataFrame({"baseline sin IA": resumen_base, f"agente ({MODEL})": resumen_agente}).round(2)
display(tabla)
```

**Cómo leerla:** una columna por sistema, una fila por métrica. **Esta tabla va tal cual en el README.**

**Resultado real** (`display()` no se pudo leer desde el Job de prueba; estos valores salen de la tabla `ops_eval_results`, que guarda lo mismo):

| Métrica | Baseline sin IA | Agente gpt-oss-20b (original) | Agente gpt-oss-20b (reforzado, 8b) |
|---|---|---|---|
| `root_cause_correct` | 0,86 | **1,00** | **1,00** |
| `action_correct` | 0,86 | 0,89 | **0,93** |
| `used_evidence_tools` | 1,00 | 1,00 | 1,00 |
| `proposed` | 1,00 | 1,00 | 1,00 |
| `evidence_cites_signal` | 0,71 | 0,96 | 1,00 |

#### Celda 13 — Ver exactamente dónde se equivocó el agente

```python
esperado = {d["inputs"]["batch_id"]: d["expectations"] for d in eval_data}
fallos = [(o["batch_id"], esperado[o["batch_id"]]["root_cause"], o["root_cause"],
           esperado[o["batch_id"]]["action"], o["action"])
          for o in store_agente
          if o["root_cause"] != esperado[o["batch_id"]]["root_cause"]
          or o["action"] != esperado[o["batch_id"]]["action"]]
display(spark.createDataFrame(
    fallos, "batch_id string, causa_esperada string, causa_agente string, accion_esperada string, accion_agente string"))
```

**Qué hace:** lista **solo los casos en los que el agente no coincidió** con la respuesta correcta.

**Cómo usarlo (esto es lo más importante de la fase):** por cada fila, abrí la traza de ese lote y preguntate **cuál de estas cuatro cosas falló**: (1) el modelo, (2) el runbook, (3) la herramienta, (4) **tu respuesta esperada**. Muchas veces el error está en la expectativa.

| Patrón de fallo | Probable causa | Qué cambiar |
|---|---|---|
| Confunde dos causas parecidas | Runbooks con síntomas muy similares | Reescribí `symptoms` para diferenciarlos |
| Propone cargar `late_data` | El prompt no remarca "cuándo no decidir" | Agregá esa regla al `SYSTEM` y medí de nuevo |
| Evidencia vacía o genérica | La regla 4 no es clara | Exigí citar el nombre del control **y** su valor |
| No consulta runbooks | El prompt lo pide pero el modelo lo omite | Subí la regla a un lugar más visible o probá otro modelo |
| Falla solo con `missing_file` | Esperable si el runbook RB-09 es débil | Mejorá sus síntomas con el texto real del error |

**Regla de oro:** cambiá **una** cosa por vez y volvé a medir. Anotá el antes/después: esa tabla es oro para el README.

**Resultado real** (diseño original): 3 fallos, **los tres de `late_data`**, y los tres con la causa bien y la acción mal:

| batch_id | causa esperada | causa agente | acción esperada | acción agente |
|---|---|---|---|---|
| `B-20261120-lat` | late_data | late_data | ESCALATE_TO_HUMAN | REQUEST_SOURCE_RESEND |
| `B-20261126-lat` | late_data | late_data | ESCALATE_TO_HUMAN | QUARANTINE_BAD_ROWS |
| `B-20261202-lat` | late_data | late_data | ESCALATE_TO_HUMAN | REQUEST_SOURCE_RESEND |

Al abrir las trazas, el patrón fue el de la fila "No consulta runbooks" de la tabla de arriba: en esos casos **nunca llamó a `search_runbooks`**, y en toda la evaluación lo hizo 1 vez de 28. Lo que se hizo al respecto está en la Fase 8b.

#### Celda 14 — La compuerta de calidad

```python
rc = resumen_agente["root_cause_correct"]
ac = resumen_agente["action_correct"]
print(f"Causa correcta: {rc} | Acción correcta: {ac} | Umbral: {GATE}")

assert rc is not None and rc >= GATE, f"GATE FALLÓ: causa correcta = {rc}"
assert ac is not None and ac >= GATE, f"GATE FALLÓ: acción correcta = {ac}"
print("GATE OK")
```

**Qué hace:** si el agente baja del 80 %, **la celda falla** (el `assert` dispara un error). En la Fase 10, esta celda dentro de un Job hará que **la tarea quede en rojo y se bloquee el cambio**.

🔧 `GATE` ya no se escribe acá: viene de la celda 4b.

**Cómo probarlo:** arriba del notebook, en la cajita `GATE`, escribí `1.01` y ejecutá esta celda: debe fallar con `GATE FALLÓ`. Volvé a poner `0.80`. En la Fase 10 lo vas a hacer como parámetro del Job, sin tocar el notebook.

**Resultado real:** `Causa correcta: 1.0 | Acción correcta: 0.8928571428571429 | Umbral: 0.8` → `GATE OK`. Con `GATE=1.01` (probado en el Job de la Fase 10): `AssertionError: GATE FALLÓ: causa correcta = 1.0`.

#### Celda 14b — Terminar después de la compuerta (nueva)

```python
if COMPARAR_MODELOS == "no":
    dbutils.notebook.exit(f"GATE OK (causa {rc:.3f}, acción {ac:.3f}); comparación de modelos omitida")
```

**Qué hace:** si `COMPARAR_MODELOS` es `"no"`, el notebook **termina acá con éxito** y devuelve un mensaje corto. `dbutils.notebook.exit(texto)` corta la ejecución y deja ese texto como resultado: en un Job se ve en la salida de la tarea.

**Por qué:** las celdas 15 y 16 son análisis (comparar modelos, juez), no parte de la compuerta, y cuestan ~170 mil tokens. En un Job que corre seguido no tiene sentido pagarlas cada vez.

**Resultado real (en el Job):** `GATE OK (causa 1.000, acción 1.000); comparación de modelos omitida`. Ojo: en el detalle de la ejecución, las celdas que siguen al `exit` aparecen como "error". Es solo la forma de mostrar que no se ejecutaron; la tarea termina en `SUCCESS`.

#### Celda 15 (opcional) — Comparar dos modelos con la misma evaluación

```python
CANDIDATOS = ["databricks-gpt-oss-20b", "databricks-meta-llama-3-3-70b-instruct"]
muestra = eval_data[::3]          # un caso de cada tres: ahorra cuota

comparacion = {}
for m in CANDIDATOS:
    pred, store = make_predict(m)
    r = evaluate_system(f"agente_{m}", pred, muestra, m)
    comparacion[m] = {**r, **usage_summary(store)}
display(pd.DataFrame(comparacion).round(2))
```

**Qué hace:** repite la evaluación con cada modelo candidato sobre una muestra y arma una tabla de **calidad vs. costo** (tokens y segundos promedio). **Elegí el modelo más barato y rápido que cumpla el umbral.** Esa decisión, con números, es un párrafo excelente para tu README.

**Resultado real** (10 casos por modelo, diseño original, 1 corrida):

| | gpt-oss-20b | llama-3-3-70b |
|---|---|---|
| Causa correcta | 1,00 | 1,00 |
| Acción correcta | 0,70 | **1,00** |
| Evidencia cita una señal | 1,00 | 0,60 |
| Consultó runbooks | 0 de 10 | **10 de 10** |
| Tokens promedio | ~3.200 | ~8.800 |
| Segundos promedio | ~21 | ~35 |

La muestra (`eval_data[::3]`) incluyó 3 lotes `late_data`: gpt-oss erró los 3 y Llama los acertó. Llama **sí** obedece la regla "consultá los runbooks". En B2 está cómo se decidió entre los dos.

#### Celda 16 (opcional) — Un juez de IA para la calidad de la evidencia

```python
from mlflow.genai.scorers import Guidelines

# model=...: sin esto, el juez usa el modelo por defecto de Databricks, que necesita el paquete
# databricks-agents (no instalado). Falla EN SILENCIO: métricas {} y el notebook termina en SUCCESS.
evidence_quality = Guidelines(
    name="evidence_quality",
    model="databricks:/databricks-gpt-oss-20b",
    guidelines=("La respuesta describe una causa y una acción para un incidente de datos. "
                "Debe basarse en evidencia concreta (nombres de controles, números de filas, "
                "mensajes de error) y no afirmar hechos que no se puedan sostener con esa evidencia."),
)

r = mlflow.genai.evaluate(data=eval_data[::4], predict_fn=predict_agente, scorers=[evidence_quality])
print(r.metrics)
```

**Qué hace:** usa **otro modelo como juez** para puntuar algo que una regla no puede (la calidad de la redacción de la evidencia).

- 🔧 `model="databricks:/databricks-gpt-oss-20b"`: **qué modelo hace de juez**. El formato es `databricks:/` + el nombre del endpoint. Sin esta línea, el juez usa un modelo "gestionado" de Databricks que necesita la librería `databricks-agents`, y falla **en silencio** (ver abajo).

**Advertencias:** es **opcional** porque consume cuota extra y los jueces también varían entre ejecuciones. Usalo como señal secundaria; confiá más en los scorers de regla.

**Resultado real:** con el código original (sin `model=`), `print(r.metrics)` mostró `{}` y el notebook terminó en `SUCCESS`. Con `model=...` (probado en 3 casos): `{'evidence_quality/mean': 1.0}`, cada caso con una justificación escrita, por ejemplo: *"The evidence presented contains concrete, verifiable data: a DQ check name ('max_lag_days'), the resulting metric (5.0)..."*.

### Estructura del notebook `08_eval`

| Celda | Tipo | Qué contiene |
|---|---|---|
| 1 | `%run` (sola en su celda) | `%run ./00_config` |
| 2 | `%run` (sola en su celda) | `%run ./03_pipeline` |
| 3 | `%run` (sola en su celda) | `%run ./05_tools` |
| 4 | `%run` (sola en su celda) | `%run ./06_agent` |
| 4b | Python | Parámetros (widgets) — **nueva** |
| 5 | Python | Crear los 4 lotes de robustez (el archivo nunca llega) |
| 6 | Python | Armar los casos de evaluación |
| 7 | Python | La línea base sin IA |
| 8 | Python | Los scorers (cómo se puntúa) |
| 9 | Python | Función para evaluar y guardar los resultados |
| 10 | Python | Evaluar la línea base (sin IA) |
| 11 | Python | Evaluar el agente |
| 12 | Python | La tabla comparativa (para tu README) |
| 13 | Python | Ver exactamente dónde se equivocó el agente |
| 14 | Python | La compuerta de calidad |
| 14b | Python | Terminar después de la compuerta — **nueva** |
| 15 | Python | Comparar dos modelos con la misma evaluación |
| 16 | Python | Un juez de IA para la calidad de la evidencia |

Total: **18 celdas** (16 de la guía original + 2 nuevas). El código completo está en el Anexo.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| El juez imprime `{}` y el notebook termina bien | Al `Guidelines` le falta `model=` y no está `databricks-agents` (el error queda escondido en las trazas como `SCORER_ERROR`) | Agregá `model="databricks:/<tu modelo>"` |
| La evaluación tarda mucho | 28 casos × varias llamadas | Es normal; usá `PASO = 4` para pruebas |
| Error 429 durante la evaluación | Demasiadas llamadas | Mantené `MAX_WORKERS = 2`, esperá y reintentá |
| `KeyError` en un scorer | La salida no trae algún campo | `investigate` y la línea base devuelven todos; no los modifiques |
| Todo da 100 % o 0 % | Error en la expectativa o en el scorer | Revisá 3 casos a mano con la traza |
| `metric_value` devuelve `None` | MLflow nombra distinto las métricas | Imprimí `results.metrics` y ajustá el nombre en `NOMBRES` |
| `ops_scenarios` no tiene `missing_file` | Salteaste la celda 5 | Ejecutala antes de la celda 6 |
| Quedaron propuestas basura | Evaluaste sin `dry_run=True` | La evaluación usa `dry_run=True`; si pasó, borrá esas filas a mano |
| Cambié el prompt y empeoró | Para eso sirve la evaluación | Revertí y documentalo en el registro de decisiones |

**Qué aprendiste:** evaluación de sistemas con LLM (el área más buscada hoy), *ground truth*, scorers de regla vs. juez de IA, **línea base**, compuertas de calidad, e iterar con evidencia en lugar de intuición.

### 🧪 Qué pasó cuando lo probé

**1. Medir primero, reforzar después.** Desde la Fase 7 ya se sabía que el agente casi no consultaba runbooks. Se podía arreglar antes de evaluar, pero se decidió evaluar **el diseño tal cual**: así queda un "antes" con números reales y la mejora se puede **demostrar**, no solo afirmar. Arreglar antes de medir esconde el problema.

**2. Lo que dijeron los números** (28 casos, 1 corrida):
- La regla fija sin IA: 0,857 / 0,857. Falla exactamente los 4 `missing_file`: ahí no falla ningún control, el error está en el historial (`PATH_NOT_FOUND`) y la regla no lo lee.
- El agente: causa **1,00** y acción **0,893** → **pasa la compuerta (≥ 0,80)**. Le gana a la regla justo donde hay que **leer** en vez de mapear: acertó los 4 `missing_file`.
- **Pero:** los 3 errores son todos `late_data` (acertó 1 de 4). Un promedio alto puede esconder una categoría entera mal. **Hay que mirar los errores caso por caso.**

**3. El juez que "funcionó" sin funcionar.** La celda 16 imprimió `{}` y el notebook terminó en `SUCCESS`, sin ningún error rojo. Cómo lo investigué:
1. `{}` no es "nota cero": es "**ninguna** métrica".
2. Abrí las trazas de esa evaluación en MLflow: cada caso tenía una evaluación `evidence_quality` con `SCORER_ERROR: No module named 'databricks.agents'`.
3. Probé `import databricks.agents`: no estaba instalado. MLflow atrapa el error de cada juez para no cortar toda la evaluación; por eso no "explota".

Opciones: (a) instalar `databricks-agents`, un paquete pesado (en la Fase 0 otra librería parecida se colgó 25 minutos); (b) decirle al juez qué modelo usar, uno de nuestros endpoints. **Decisión: (b).** Probado en 3 casos: 3 evaluaciones `yes` con justificación.

**Lo que hay que saber del juez:** le dio `yes` a un caso `late_data` con la acción **equivocada**. Evalúa si la evidencia es concreta y coherente, no si la decisión es correcta. Por eso la exactitud se mide con scorers de regla, y el juez solo agrega una opinión sobre la calidad.

**Lección para el post:** "el pipeline de evaluación decía SUCCESS y no había medido nada. Revisar las trazas, no solo el semáforo verde, fue lo que lo detectó".

**4. Consumo real:** ~250 mil tokens: 28 investigaciones del agente + 10 + 10 de candidatos + 7 del juez fallido. Sin errores de cuota.

---

## Fase 8b (nueva) — ¿Hace trampa? Y el refuerzo: una regla en el código, no en el prompt

**Estado: `PROBADO`** — `08b_eval_neutral`: `SUCCESS` en 1.125 s, ~170 mil tokens. Agente reforzado sobre los 28 casos originales: 963 s, ~215 mil tokens.

**Objetivo:** responder dos preguntas que dejó la Fase 8:

1. **¿El agente acierta porque el nombre del lote le "sopla" la respuesta?** Los lotes se llaman `B-20261114-lat`; un modelo podría leer `lat` sin investigar.
2. **¿Se puede arreglar el error de `late_data`** sin cambiar de modelo?

**Por qué:** un 100 % en causa raíz es sospechosamente alto. Antes de contarlo hay que descartar la trampa. Y un error que se repite siempre igual (no consultar runbooks) es una oportunidad de arreglo medible.

### El refuerzo (ya está en `06_agent`)

En la Fase 6 viste estas líneas dentro de `investigate` (acá sin la sangría del bucle, para leerlas mejor):

```python
if name == "propose_fix" and exigir_runbook and "search_runbooks" not in tools_called:
    # Refuerzo (Fase 8): la regla 3 del prompt no alcanzó; la hacemos cumplir desde el código.
    result = {"error": "Todavía no consultaste search_runbooks. Buscá el runbook de la falla "
                       "que encontraste y después volvé a llamar a propose_fix."}
else:
    result = funcs[name](**args) if name in funcs else {"error": f"Herramienta desconocida: {name}"}
```

**Cómo funciona:** cuando el modelo pide `propose_fix` sin haber llamado antes a `search_runbooks`, **la herramienta no se ejecuta**. El modelo recibe un error, lo lee (como cualquier resultado de herramienta), busca el runbook y vuelve a proponer. El patrón que se ve en las trazas es: `get_run_history → get_dq_results → propose_fix (rechazado) → search_runbooks → propose_fix`.

**Opciones que había:**

| Opción | A favor | En contra |
|---|---|---|
| (a) Escribir la regla más fuerte en el prompt | Gratis | Es pedirle por favor otra vez; el modelo ya la ignoraba |
| **(b) Hacerla cumplir desde el código** | Determinista, 5 líneas, se puede apagar para medir | Una ronda extra de llamadas (más tokens) |
| (c) Cambiar a Llama 3.3 | Obedece la regla de fábrica (10/10) | ~7× más caro por token |
| (d) Buscar el runbook desde el código y dárselo al modelo | Probablemente lo más barato | **NO PROBADO** |

**Decisión: (b).** Las reglas importantes no se piden: se hacen cumplir en el código. Y como es un parámetro (`exigir_runbook`), el mismo código mide el antes y el después.

### Notebook `08b_eval_neutral`

Usa los lotes `R-` de la Fase 3c, que tienen **ids neutros** y **datos que el agente nunca vio**. 12 celdas; el código completo está en el Anexo.

| Celda | Qué hace |
|---|---|
| 1–4 | `%run` de `00_config`, `03_pipeline`, `05_tools` y `06_agent` (cada uno en su celda) |
| 5 | Corre `run_pipeline` sobre los 13 lotes `R-` que deben fallar (la Fase 3c los había limpiado) |
| 6 | Arma `eval_neutral` con los 12 que tienen **una** respuesta correcta. El caso con dos fallas a la vez se investiga aparte, sin nota |
| 7 | Los scorers: causa, acción y **`used_runbooks`** (¿consultó runbooks?) y la función `evaluar(nombre, exigir)` |
| 8 | `MLFLOW_GENAI_EVAL_MAX_WORKERS=2` y evaluación **sin** refuerzo (`exigir=False`) |
| 9 | Evaluación **con** refuerzo (`exigir=True`) |
| 10 | Imprime caso por caso (`OK`/`FALLA`) e investiga el caso combinado en las dos versiones |
| 11 | Limpia las filas `R-` de las tablas del pipeline (para que `07a` no las investigue después) |
| 12 | Devuelve todo en JSON |

**Debe pasar:** dos líneas, `SIN refuerzo: {...}` y `CON refuerzo: {...}`, y una lista `OK`/`FALLA` por caso.

**Resultado real** (12 lotes neutros, 1 corrida de cada versión):

| | Causa | Acción | Consultó runbooks | Tokens promedio |
|---|---|---|---|---|
| Sin refuerzo | 1,000 | 0,917 | 0,083 (1 de 12) | 3.498 |
| **Con refuerzo** | 1,000 | **1,000** | **1,000** | 7.836 |

```text
FALLA sin atraso_3d late_data/ESCALATE_TO_HUMAN -> late_data/REQUEST_SOURCE_RESEND | get_run_history,get_dq_results,propose_fix
OK    con atraso_3d late_data/ESCALATE_TO_HUMAN -> late_data/ESCALATE_TO_HUMAN | get_run_history,get_dq_results,propose_fix,search_runbooks,propose_fix
```

### Y sobre los 28 casos originales

Se repitió la evaluación de la Fase 8 (solo el agente, hasta la compuerta) con el refuerzo activado:

| Agente gpt-oss-20b, 28 lotes | Causa | Acción | Consultó runbooks | Tokens prom. | Segundos prom. |
|---|---|---|---|---|---|
| Sin refuerzo (Fase 8) | 1,000 | 0,893 | 1 de 28 | 3.487 | 36 |
| Con refuerzo | 1,000 | **0,929** | **29 de 29** | 7.367 | 52 |

Errores con refuerzo: `B-20261117-sch` → `QUARANTINE_BAD_ROWS` (esperado `REQUEST_SOURCE_RESEND`) y `B-20261202-lat` → `QUARANTINE_BAD_ROWS` (esperado `ESCALATE_TO_HUMAN`). En los dos, **el agente leyó el runbook y aun así eligió mal.**

### 🧪 Qué pasó cuando lo probé

**1. No hacía trampa.** Con ids neutros y datos nuevos, el agente sin refuerzo sacó 1,00 / 0,917, igual o mejor que con los ids `B-...-lat` (1,00 / 0,893). **El nombre no inflaba la nota:** lee la evidencia de verdad.

**2. El refuerzo funciona, con un costo.** En los lotes neutros la acción pasó a 100 %. Los tokens se duplicaron (×2,2), porque hay una ronda extra: propone, lo frenan, busca y vuelve a proponer.

**3. La lectura honesta de los 28 casos.** La mejora fue de **+1 caso neto**: arregló 2 `late_data`, pero apareció un error nuevo en un `schema_drift`. Con una sola corrida por versión, una diferencia de 1 caso puede ser azar (el modelo no es determinista ni con `temperature=0`). Lo firme es el **comportamiento**: consultar runbooks pasó de 4 % a 100 %, y `late_data` mejoró en los dos conjuntos.

**4. Leer una regla no es cumplirla.** Dos errores ocurrieron después de leer el runbook. Ideas para seguir (**NO PROBADAS**):
- validar en `propose_fix` que la acción coincida con la `safe_action` del runbook de esa causa (otra regla dura en código);
- correr cada evaluación 3 veces y reportar el rango.

**5. El caso con dos fallas a la vez** (duplicados 5 % + nulos 2 %): sin refuerzo propuso `duplicates` / `QUARANTINE_BAD_ROWS` (causa y acción que no se corresponden); con refuerzo, `null_keys` / `QUARANTINE_BAD_ROWS`. En los dos casos la evidencia menciona **las dos** fallas, pero ninguno escaló a una persona. Es un **límite del diseño**: `propose_fix` admite una sola causa. Queda como mejora para una versión futura.

**6. Dos rarezas que muestran las trazas:**
- Una vez, gpt-oss pidió una herramienta llamada `propose_fix<|channel|>commentary`: se le "filtró" un marcador interno de su formato. El agente respondió "Herramienta desconocida" y el modelo se corrigió solo en el paso siguiente. Gracias a que **los errores de herramienta vuelven al modelo**, eso no rompió nada.
- 13 de 26 investigaciones tardaron más de 60 s: el mismo límite de pedidos por segundo de la Fase 6. Más llamadas por investigación significan más esperas.

**Para contar:** "las reglas importantes no se piden en el prompt: se hacen cumplir en el código. Con 5 líneas, el agente pasó de 92 % a 100 % de acciones correctas en lotes que nunca había visto. En el conjunto grande la mejora fue menor (89 % → 93 %), y eso también lo cuento".

**Qué aprendiste:** evaluar con datos que no delatan la respuesta, *guardrails* en código, medir antes y después con el mismo código, y leer resultados con la variación del modelo en mente.

---

## Fase 9 — Costo, latencia y dashboard

**Estado: `PROBADO CON CAMBIOS`** (notebook) · **`REQUIERE UI`** (dashboard). `09_metrics`: `SUCCESS` en 72 s, 0 tokens. Cambio: los precios oficiales ya están cargados en la celda 6.

**Objetivo:** responder "¿cuánto cuesta y cuánto tarda investigar un incidente?" con datos, y mostrarlo en un dashboard.

**Por qué:** en producción la pregunta no es "¿funciona?" sino "¿cuánto cuesta, cuánto tarda y vale la pena?". Responder con números te distingue.

### Notebook `09_metrics`

#### Celda 1 — Traer la configuración

```text
%run ./00_config
```

#### Celda 2 — Consumo y latencia por día

```sql
%sql
SELECT date(started_at)                               AS dia,
       count(*)                                       AS incidentes,
       round(avg(duration_s), 1)                      AS segundos_promedio,
       round(avg(steps), 1)                           AS herramientas_promedio,
       sum(prompt_tokens + completion_tokens)         AS tokens_totales,
       round(100 * avg(CASE WHEN outcome = 'PROPOSED' THEN 1 ELSE 0 END), 1) AS pct_con_propuesta
FROM ops_agent_audit
GROUP BY 1
ORDER BY 1
```

**Qué hace:** resume la tabla de auditoría por día. **Solo tiene datos si ejecutaste `07a_investigate_pending`** (los ensayos con `dry_run` no se registran).

**Resultado real** (las tablas de `%sql` se verificaron con las mismas consultas en Python):

| dia | incidentes | segundos_promedio | herramientas_promedio | tokens_totales | pct_con_propuesta |
|---|---|---|---|---|---|
| 2026-12-17 | 12 | 16,8 | 3,1 | 42.069 | 100,0 |

El promedio de 16,8 s esconde dos grupos: la mediana es **6,7 s**, y unas pocas investigaciones de ~65 s (las esperas por límite de pedidos) suben el promedio. Para tiempos, mirá también la mediana.

#### Celda 3 — Estado de las propuestas por causa

```sql
%sql
SELECT root_cause, status, count(*) AS cantidad
FROM ops_incident_proposals
GROUP BY root_cause, status
ORDER BY root_cause, status
```

**Resultado real** (después de la Fase 7): 12 propuestas. 3 `APPLIED` (dup, nul, bad), 1 `ACKNOWLEDGED` (sch), 1 `REJECTED` (lat) y 7 `PENDING_APPROVAL`.

#### Celda 4 — Tiempo hasta la decisión humana

```sql
%sql
SELECT root_cause, action, status,
       round((unix_timestamp(reviewed_at) - unix_timestamp(created_at)) / 60, 1) AS minutos_hasta_revision
FROM ops_incident_proposals
WHERE reviewed_at IS NOT NULL
ORDER BY created_at
```

**Qué mide:** el tiempo desde que el agente propone hasta que una persona decide. Es tu **MTTR parcial** (tiempo de resolución).

**Resultado real:** 5,2 a 8,1 minutos. **Ojo: es artificial.** En la prueba aprobé con un script minutos después de que el agente propuso. Este número solo significa algo con personas reales decidiendo.

#### Celda 5 — Historial de evaluaciones

```sql
%sql
SELECT ts, system, model, metric, round(value, 3) AS value, n
FROM ops_eval_results
WHERE metric IN ('root_cause_correct', 'action_correct')
ORDER BY ts DESC, system
```

**Qué mide:** cada evaluación que corriste, ordenada por fecha. Si la métrica sube después de un cambio, **se nota acá**.

**Resultado real:** aparecen todas las de las Fases 8 y 8b: baseline (0,857), agente original (1,0 / 0,893), candidatos (gpt-oss 1,0 / 0,7; Llama 1,0 / 1,0), neutros sin refuerzo (1,0 / 0,917) y con refuerzo (1,0 / 1,0). Es tu historia de "antes y después", ya guardada en una tabla.

#### Celda 6 — Del consumo de tokens al dinero

```python
import pandas as pd

# Completá con los precios OFICIALES por millón de tokens del modelo que usás (cambian con el tiempo).
# Si usás Free Edition el costo real es 0, pero calculá igual el "costo teórico": es el dato que interesa.
# Fuente: databricks.com/product/pricing/foundation-model-serving (consultada 2026-12-17), tabla "Pay Per Token":
# GPT-OSS-20B = 1.000 DBU por 1M tokens de entrada y 4.286 DBU por 1M de salida; 0,07 USD por DBU en la región base.
# (Llama 3.3 70B: 7.143 y 21.429 DBU). Revisá la página: los precios cambian.
USD_POR_DBU = 0.07
PRECIO_ENTRADA_USD_POR_M = 1.000 * USD_POR_DBU
PRECIO_SALIDA_USD_POR_M = 4.286 * USD_POR_DBU

df = spark.table("ops_agent_audit").toPandas()
print("Investigaciones registradas:", len(df))
print("Promedio de tokens de entrada:", round(df["prompt_tokens"].mean()) if len(df) else 0)
print("Promedio de tokens de salida :", round(df["completion_tokens"].mean()) if len(df) else 0)

if PRECIO_ENTRADA_USD_POR_M is None or PRECIO_SALIDA_USD_POR_M is None:
    print("Completá los dos precios para calcular el costo por incidente.")
elif len(df):
    costo = (df["prompt_tokens"] * PRECIO_ENTRADA_USD_POR_M +
             df["completion_tokens"] * PRECIO_SALIDA_USD_POR_M) / 1_000_000
    print("Costo promedio por incidente (USD):", round(costo.mean(), 5))
```

**Qué hace:** calcula el costo teórico por incidente a partir de los tokens registrados.

**Cómo leerlo:** `.toPandas()` convierte la tabla de Spark en un DataFrame de pandas (ok porque son pocas filas). `df["prompt_tokens"] * PRECIO` multiplica toda la columna a la vez. `1_000_000` es un millón (los guiones bajos solo ayudan a leer). **No inventes el precio**: buscalo en la página oficial de precios del modelo.

🔧 **Los precios ya están cargados** (en la guía original estaban en `None`). Se sacaron de la página oficial de Databricks (*Foundation Model Serving pricing*, tabla "Pay Per Token", consultada el 17/12/2026). Databricks no cobra en dólares por token, sino en **DBU** (su unidad de cómputo):

- GPT-OSS-20B: **1,000 DBU** por millón de tokens de entrada y **4,286 DBU** por millón de salida.
- Llama 3.3 70B: 7,143 y 21,429 DBU.
- Precio del DBU en la región base: **0,07 USD**.

Por eso `PRECIO_ENTRADA_USD_POR_M = 1.000 * USD_POR_DBU` (= 0,07 USD por millón) y `PRECIO_SALIDA_USD_POR_M = 4.286 * USD_POR_DBU` (≈ 0,30 USD por millón). **Revisá la página antes de usar estos números: los precios cambian.** Si usás otro modelo, cambiá los dos multiplicadores.

**Resultado real:**

```text
Investigaciones registradas: 12
Promedio de tokens de entrada: 3030
Promedio de tokens de salida : 475
Costo promedio por incidente (USD): 0.00035
```

Es decir, **unos 3,5 centavos de dólar cada 100 incidentes**. Estas 12 son investigaciones de `07a`, **sin** el refuerzo de runbooks. Con el refuerzo (~6.400 de entrada y ~970 de salida, medidos en la Fase 8b) serían **≈ 0,00074 USD** por incidente. En Free Edition el costo real es 0; el teórico es el que importa en una empresa.

### Estructura del notebook `09_metrics`

| Celda | Tipo | Qué contiene |
|---|---|---|
| 1 | `%run` (sola en su celda) | `%run ./00_config` |
| 2 | SQL (`%sql`) | Consumo y latencia por día |
| 3 | SQL (`%sql`) | Estado de las propuestas por causa |
| 4 | SQL (`%sql`) | Tiempo hasta la decisión humana |
| 5 | SQL (`%sql`) | Historial de evaluaciones |
| 6 | Python | Del consumo de tokens al dinero |

Total: **6 celdas**. El código completo está en el Anexo.

### Crear el dashboard (paso a paso en la interfaz)

**Estado: `REQUIERE UI`.** No se armó en la prueba (son clics). Lo que **sí** se verificó: las 4 consultas, **sin** la línea `%sql`, tal como se pegan en el dashboard, devuelven datos (resultados arriba). Cuando lo armes, anotá si los nombres de los botones coinciden con los de abajo.

Los nombres de los botones pueden variar levemente; guiate por el sentido.

1. En el menú lateral, entrá a **Dashboards** y pulsá **Create dashboard**.
2. Pestaña **Data**: agregá un dataset por consulta (**Create from SQL** o **+ Add data**), pegando **solo el SQL**, **sin la línea `%sql`**, y ponele un nombre: `consumo_por_dia`, `propuestas_por_estado`, `tiempo_revision`, `evaluaciones`. Ejecutá cada una para verificar que devuelve datos.
3. Pestaña **Canvas** (lienzo): pulsá **Add a visualization** y armá estos elementos:

| Elemento | Dataset | Tipo | Configuración |
|---|---|---|---|
| Incidentes por causa y estado | `propuestas_por_estado` | Barras apiladas | X = `root_cause`, Y = `cantidad`, color = `status` |
| Tokens y segundos por día | `consumo_por_dia` | Líneas | X = `dia`, Y = `tokens_totales` y `segundos_promedio` |
| Calidad en el tiempo | `evaluaciones` | Líneas | X = `ts`, Y = `value`, color = `system` |
| Últimas decisiones | `tiempo_revision` | Tabla | todas las columnas |

4. Ponele título y una nota que diga "Datos sintéticos de AndesRetail".
5. Pulsá **Publish** y sacá una captura para el README.

### Resultado esperado

Un dashboard con datos reales de **tu** ejecución y una frase para el README del estilo: *"Cada incidente se investiga en ~X segundos con ~Y tokens; la persona de guardia solo revisa y aprueba."*

**Qué aprendiste:** observabilidad de sistemas con LLM, FinOps básico (costo por unidad de trabajo) y a traducir métricas técnicas a lenguaje de negocio.

**Tu frase, con los números de la prueba:** *"Cada incidente se investiga en ~7 s de mediana (~35–50 s de promedio por los límites de Free Edition) con ~3,5–7,4 mil tokens, a un costo teórico de menos de 0,001 USD; la persona de guardia solo revisa y aprueba."*

**Tip Genie Code:** en el dashboard podés pedirle al asistente *"agregá un gráfico de barras con los incidentes por causa"* y comparar lo que genera con lo que armaste a mano.

---

## Fase 10 — Orquestación (Jobs), compuerta de calidad y GitHub

**Estado:** 10.1 y 10.2 **`PROBADO CON CAMBIOS`** (3 corridas reales del Job, ~240 mil tokens estimados) · 10.3 **`REQUIERE UI`** · 10.4 **`NO PROBADO`**.

> **Cómo se probó:** desde una sesión sin interfaz, el Job se creó con el SDK de Python (`tools/crear_job.py` en el repositorio), que hace exactamente lo mismo que los clics de abajo. Vos hacelo con clics: es la forma de aprender dónde está cada cosa.

**Objetivo:** que todo corra solo y en orden, que un cambio que empeore al agente **no pase**, y que tu código quede en GitHub.

### 10.1 Crear el Job (paso a paso)

1. Menú lateral → **Jobs & Pipelines** → **Create** → **Job**.
2. Nombre: `andes_incident_agent`.
3. **Tarea 1:** nombre `run_pipeline_batches`, tipo **Notebook**, ruta `03b_run_all`, cómputo **Serverless**.
4. **Agregar tarea:** nombre `investigate_failures`, notebook `07a_investigate_pending`, **Depends on** `run_pipeline_batches`.
5. **Agregar tarea:** nombre `eval_gate`, notebook `08_eval`, **Depends on** `investigate_failures`.
6. En **Job notifications**, agregá tu email para el evento **Failure**.
7. 🔧 **Parámetros del Job** (en el panel del Job, **Job parameters** → **Add**). Agregá tres, con estos valores por defecto:

   | Nombre | Valor por defecto | Para qué |
   |---|---|---|
   | `GATE` | `0.80` | Umbral de la compuerta |
   | `PASO` | `1` | 1 = los 28 casos (podés usar 4 para ahorrar cuota) |
   | `COMPARAR_MODELOS` | `no` | En el Job no se comparan modelos (ahorra ~170 mil tokens por corrida) |

   Los parámetros del Job llegan a los widgets de `08_eval` (celda 4b) porque tienen **el mismo nombre**.
8. 🔧 **Desactivá los reintentos automáticos** en `investigate_failures` y `eval_gate`. En serverless, Databricks reintenta por defecto las tareas que fallan, y para la compuerta eso duplica el gasto sin cambiar el resultado (ver "Qué pasó cuando lo probé"). Por API se llama `disable_auto_optimization`; en la interfaz buscá en la configuración de la tarea la opción de reintentos o de **auto-optimización** y desactivala. **`REQUIERE UI`**: no verifiqué el nombre exacto del control; contame cómo se llama en tu pantalla.
9. Guardá y pulsá **Run now**. Mirá la vista de ejecución: cada tarea se pone verde cuando termina.

**Resultado real** (corrida normal, con `PASO=4` para ahorrar cuota):

```text
JOB: TERMINATED/SUCCESS  1191s
  run_pipeline_batches   SUCCESS       684s     -> SUCCESS: 6  |  FAILED: 28
  investigate_failures   SUCCESS       177s     -> 16 lotes fallados sin propuesta; investigó 6 (LIMITE), 6/6 correctos
  eval_gate              SUCCESS       321s     -> GATE OK (causa 1.000, acción 1.000); comparación de modelos omitida
```

`FAILED: 28` (y no 24) porque a esta altura `ops_scenarios` ya incluye los 4 lotes `missing_file` de la Fase 8. `investigate_failures` investiga como máximo `LIMITE = 6` lotes por corrida (`07a`, celda 4): en una semana real serían los nuevos del día.

| Tarea | Notebook | Qué hace |
|---|---|---|
| `run_pipeline_batches` | `03b_run_all` | Procesa los lotes (en un caso real recibiría solo los nuevos) |
| `investigate_failures` | `07a_investigate_pending` | El agente investiga lo fallado y deja propuestas |
| `eval_gate` | `08_eval` | Evalúa; si baja del umbral, **la tarea falla** |

**Por qué hay un segundo proceso aparte (sin job automático) para aprobar y aplicar:** investigar es automático; **aplicar tiene una persona en el medio**. Separarlos evita que, por error de configuración, se ejecute algo sin aprobación. `07b_review_and_apply` se corre a mano.

**Límites de Free Edition a tener en cuenta:** máximo 5 tareas de job a la vez por cuenta; tu diseño es secuencial y entra sin problema.

### 10.2 Probar que la compuerta realmente bloquea

🔧 Ya no hace falta editar el notebook:

1. En el Job, desplegá la flecha al lado de **Run now** → **Run now with different parameters**.
2. Poné `GATE` = `1.01` (imposible de cumplir). Si querés ahorrar cuota, `PASO` = `7` (4 casos).
3. Ejecutá: la tarea `eval_gate` debe quedar **roja** y llegarte el aviso por correo.
4. No hay nada que "volver atrás": la próxima corrida normal usa otra vez `0.80`. Documentá esta prueba: demuestra que la compuerta funciona.

**Resultado real:**

```text
JOB: INTERNAL_ERROR/FAILED  1548s
  run_pipeline_batches   SUCCESS       631s
  investigate_failures   SUCCESS       390s
  eval_gate              FAILED        279s   error: AssertionError: GATE FALLÓ: causa correcta = 1.0
  eval_gate              FAILED        232s   error: AssertionError: GATE FALLÓ: causa correcta = 1.0   <- ¡se repitió!
```

La compuerta **bloquea**. (La API dice `INTERNAL_ERROR/FAILED`; en la interfaz se ve como **Failed**.) Pero la tarea corrió **dos veces**: el paso 8 de 10.1 lo evita. Con los reintentos desactivados, falla **una** sola vez (verificado: 177 s, un intento). **El correo de aviso llega:** Nahuel lo recibió el 18/12 por las corridas que fallaron a propósito con `GATE=1.01` (confirmado por él; el Job no tiene horario ni otras corridas que pudieran mandarlo). Así se ve un aviso que funciona: te enterás de la falla sin abrir Databricks.

### 10.3 Conectar con GitHub (Git folder)

**Estado: `REQUIERE UI`.** Necesita **tu** token de GitHub, que solo cargás vos en Databricks (nunca en un chat, un notebook ni un archivo).

Hacelo para que tu trabajo **no dependa de que el workspace siga existiendo**.

1. En GitHub: **Settings → Developer settings → Personal access tokens → Fine-grained tokens**: generá uno con permiso **Contents: Read and write** solo sobre el repo `andes-incident-agent`. **Copialo una sola vez** y no lo pegues en ningún notebook.
2. En Databricks: tu foto de perfil → **Settings → Linked accounts** (o **Git integration**) → agregá GitHub con ese token.
3. **Workspace → Create → Git folder**: pegá la URL del repositorio.
4. Mové o copiá tus notebooks a esa carpeta. Desde el menú de la carpeta Git hacé **Commit & Push** con mensajes claros (`feat: agrega herramienta run_readonly_sql`).

### 10.4 Opcional: CI/CD con GitHub Actions

**Estado: `NO PROBADO` en esta versión.** Se hizo en la v3, en Free Edition y sin el trial de Azure: ver las Fases 17 y 18 de [`PASO_A_PASO_v3.md`](PASO_A_PASO_v3.md). Lo que sigue es la idea original.

En el trial de Azure Databricks podés agregar un flujo que, al hacer *push*, despliegue el Job con **Databricks Asset Bundles** y ejecute la evaluación. Es un buen extra, pero **no es necesario**: en Free Edition, la compuerta dentro del Job cumple la misma función conceptual.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| `%run` falla dentro del Job | La ruta o el nombre del notebook cambió | Los notebooks deben seguir en la misma carpeta |
| La tarea 1 tarda mucho | Procesa los 34 lotes | Es una demo; en producción procesaría solo los nuevos |
| No llega el email de fallo | Notificación mal configurada | Revisá el evento **Failure** y tu dirección |
| El push a GitHub pide credenciales | Falta el token vinculado | Repetí el paso 10.3.2 |
| Subiste una clave por error | Token pegado en un notebook | **Revocalo ya** en GitHub y generá otro |
| `eval_gate` aparece **dos veces** en una corrida fallida | Reintentos automáticos de serverless | Desactivá la auto-optimización/reintentos de la tarea (10.1, paso 8) |
| Después de correr el Job, los lotes que aprobaste en la Fase 7 vuelven a estar sin cargar | `03b_run_all` re-procesa **todos** los lotes desde cero | Es una demo; en producción el Job procesaría solo los lotes nuevos |
| `eval_gate` corre la comparación de modelos y tarda muchísimo | Falta el parámetro `COMPARAR_MODELOS=no` | Agregalo en los parámetros del Job |

**Qué aprendiste:** orquestación, dependencias entre tareas, notificaciones, y que **la calidad se automatiza** (compuertas), no se revisa a ojo.

### 🧪 Qué pasó cuando lo probé

**1. Parámetros en vez de editar el notebook.** La guía original decía "cambiá `GATE` a 1.01, corré y volvelo a 0.80". Si te olvidás de volverlo, la compuerta queda imposible y el Job falla siempre. Además, cada corrida pagaba la comparación de modelos y el juez (~170 mil tokens) que no hacen a la compuerta. Se resolvió con widgets que el Job llena (celdas 4b y 14b de `08_eval`). Alternativa: separar la compuerta y el análisis en dos notebooks; más limpio a largo plazo, pero duplica código.

**2. La compuerta que se ejecutaba dos veces.** Probé la compuerta con `GATE=1.01`. Falló como debía, pero aparecían **dos** `eval_gate` fallidos. Cómo lo investigué:
1. Miré el número de intento de cada tarea (`attempt_number`): 0 y 1, o sea, un reintento.
2. Revisé la configuración del Job: no había pedido reintentos (`max_retries` vacío).
3. Busqué en la documentación de Databricks: en serverless los reintentos están "auto-optimizados" **por defecto**.

Reintentar sirve ante fallas pasajeras (red, máquina). Una compuerta que no pasa va a fallar igual la segunda vez, y gasta el doble de tokens. **Arreglo:** desactivar la auto-optimización en las tareas que usan el modelo. Verificado corriendo solo `eval_gate` con la compuerta imposible: **un** intento.

**Lección:** probar que la compuerta bloquea reveló otra cosa: la plataforma reintentaba sola y duplicaba el costo de cada falla.

**3. Un efecto secundario de la demo.** Cada corrida del Job re-procesa los 34 lotes desde cero. Los arreglos que aprobaste en la Fase 7 (por ejemplo, silver con 1000 filas en el lote de duplicados) se pisan, aunque las propuestas sigan diciendo `APPLIED`. En producción el Job procesaría solo los lotes nuevos.

**4. Lo que no hice yo, y por qué:** el Job con clics (lo hice por código; vos aprendés más con clics), el Git folder (necesita tu token de GitHub, que por seguridad nunca pasa por terceros).

---

# PARTE D — CIERRE

## D1. Cronograma sugerido

| Día | Fases | Entregable del día |
|---|---|---|
| 1 | 0 y 1 | Workspace, modelos probados, tablas creadas |
| 2 | 2 y 3 | 30 lotes generados y pipeline que falla como debe |
| 3 | 4 y 5 | Runbooks y herramientas probadas a mano |
| 4 | 6 | Agente funcionando con trazas |
| 5 | 7 y 8 | Cola de aprobación y evaluación con tabla baseline vs. agente |
| 6 | 9 y 10 | Dashboard, Job, GitHub, README y video |

## D2. Errores generales y cómo diagnosticarlos

| Síntoma | Probable causa | Cómo diagnosticar | Solución |
|---|---|---|---|
| Al volver al notebook "no anda nada" | Se reinició la sesión: se perdieron variables | Las tablas persisten, las variables no | Ejecutá primero `%run ./00_config` |
| Timeout al llamar una API externa | Free Edition restringe el internet saliente | Probá solo con modelos `databricks-...` | Usá modelos alojados en Databricks o pasá al trial |
| Cuota agotada | Límites de uso justo | El mensaje lo dice | Reducí casos, usá un modelo más chico, esperá el reinicio |
| El agente ignora una regla del prompt | Prompt largo o ambiguo | Miralo en la traza | Reglas cortas, numeradas; mejor aún: **imponelas en código** |
| El agente "acierta" por casualidad | Pocos casos o expectativas débiles | Revisá 5 fallos a mano | Más variantes; casos sanos para medir falsos positivos |
| Un lote se procesa dos veces y duplica | Falta `clear_batch` en alguna tarea | Contá filas por `batch_id` | Que cada escritura limpie su lote antes |
| Propuestas basura en la tabla real | Evaluaste sin `dry_run=True` | Mirá `ops_incident_proposals` | Borralas a mano y usá siempre `dry_run=True` en pruebas |
| `NameError` de una función | No ejecutaste el `%run` que la define | El error nombra la función | Ejecutá el `%run` correspondiente |
| Anda a mano pero falla en un Job | El Job serverless arranca con **otro entorno** (sin `openai`, `httpx` ni MLflow 3) | Compará `md.version(...)` en los dos | La instalación condicional de `00_config` |
| Todo "SUCCESS" pero no midió nada | Errores atrapados en silencio (pasó con el juez) | Abrí las trazas en **Experiments**, no solo el resultado | Revisá que las métricas no estén vacías (`{}`) |
| `429 ... QPS rate limit` | Demasiadas llamadas **por segundo** | El texto dice QPS, no cuota diaria | Pausas entre llamadas; pocas en paralelo |
| Investigaciones de ~60 s sueltas | El cliente espera y reintenta solo tras un 429 | En la traza, una sola llamada tarda ~60 s | Normal en Free Edition; mirá la mediana |

## D3. Qué tenés que saber explicar (preparación de entrevista)

Respondé **con tus palabras**, sin leer. Al lado, las ideas que no pueden faltar.

| # | Pregunta | Ideas clave de una buena respuesta |
|---|---|---|
| 1 | ¿Qué problema resuelve y para quién? | Reduce el tiempo de investigación inicial de incidentes de datos; la persona de guardia solo revisa y decide |
| 2 | ¿Por qué el agente propone y no ejecuta? ¿Qué nivel de autonomía elegiste? | Escalera L0–L3; elegí L1 con L2 acotado; un modelo puede equivocarse con seguridad; la aprobación es el freno y deja auditoría |
| 3 | ¿Qué es tool calling y en qué difiere de que el modelo escriba código? | El modelo **pide** una función, no la ejecuta; yo ejecuto y devuelvo el resultado; solo puede lograr lo que mis funciones permiten |
| 4 | ¿Cómo evitás que haga algo peligroso? | Barreras en código: `enum` y listas cerradas, SQL solo lectura con lista blanca de tablas, tope de pasos, `dry_run`, lista blanca de acciones, aprobación humana |
| 5 | ¿Cómo sabés que funciona? | 28 casos con respuesta conocida, scorers de regla, tabla antes/después y comparación con baseline sin IA. **Tus números:** baseline 0,86/0,86; agente 1,00/0,89 → reforzado 1,00/0,93; en 12 lotes nunca vistos con ids neutros, 0,92 → 1,00 |
| 6 | ¿Para qué un LLM si una regla acierta casi todo? | Honestidad: para fallas catalogadas la regla alcanza; el LLM aporta en causas no previstas, texto libre de errores y explicación; y lo medí con los lotes `missing_file` |
| 7 | ¿Qué pasa si alucina? | Enum rechaza causas inventadas, evidencia obligatoria, humano revisa, el scorer de evidencia lo detecta, salida segura `unknown` + escalar |
| 8 | ¿Por qué idempotencia? Dame un ejemplo | Sin ella, reintentar un lote duplica filas; `clear_batch` borra lo del lote antes de escribir |
| 9 | ¿Por qué embeddings sin base vectorial? ¿Cuándo sí? | Son 9 documentos; con cientos o actualización constante usaría Vector Search |
| 10 | ¿Qué cambiarías para producción real? | Usuario de solo lectura real, aprobaciones por Slack/Jira, CI/CD, monitoreo con scorers sobre trazas reales, casos sanos para falsos positivos, límites de costo |
| 11 | ¿Por qué no usaste Genie? | Genie es excelente para consultas de negocio sobre tablas; yo necesitaba herramientas con límites, cola de aprobación, auditoría y evaluación de diagnósticos |
| 12 | ¿Cuál fue el error más difícil y cómo lo resolviste? | Tené una historia **verdadera**. Las de esta prueba (elegí una y contala con el método: síntoma → hipótesis → prueba → arreglo → verificación): **(a)** el agente podía leer las respuestas con 4 trucos de SQL; lo cerré validando el plan de Spark (14/14 bloqueados). **(b)** El juez de IA decía SUCCESS sin medir nada; lo encontré en las trazas. **(c)** El modelo ignoraba una regla del prompt; la hice cumplir en código y medí antes/después. **(d)** La compuerta se ejecutaba dos veces por reintentos automáticos |
| 13 | ¿Por qué ese modelo? | Medí 7 de chat y 3 de embeddings. gpt-oss-20b acierta la causa igual que Llama 3.3 con menos tokens y ~7× más barato por token; su debilidad (no consultar runbooks) la compensé con una regla en código. qwen3 investigaba bien pero no "llamaba" la herramienta final |
| 14 | ¿Cómo sabés que el agente no hace trampa? | Bloqueé el acceso a las respuestas (SQL por plan) y lo evalué con lotes de ids neutros que nunca vio: rindió igual |

## D4. Mejoras opcionales (solo cuando lo básico esté terminado)

- **Casos sanos en la evaluación** para medir falsos positivos (que el agente no "encuentre" una falla donde no hay). La Fase 3c ya prueba que el **pipeline** no da falsas alarmas en casos borde; falta medirlo para el **agente**.
- **Buscar el runbook desde el código** y dárselo al modelo, en vez de obligarlo a buscarlo: debería costar menos tokens que el refuerzo actual (NO PROBADO).
- **Validar que la acción coincida con el runbook** de la causa propuesta (otra regla dura en código; atacaría los 2 errores que quedaron).
- **Varias causas por incidente** (el lote con dos fallas a la vez muestra el límite actual).
- **Repetir cada evaluación 3 veces** y reportar el rango, para separar mejoras reales del azar del modelo.
- **Databricks App con Streamlit** para aprobar con botones (en Free Edition se apaga cada 24 horas; sirve para grabar el video).
- **Monitoreo en producción:** scorers de MLflow corriendo sobre una muestra de trazas reales.
- **Vector Search** si los runbooks crecen a cientos.
- **Notificaciones a Slack/Teams** (en el trial; necesita salida a internet).
- **Genie Agent** sobre las tablas `ops_*` para preguntas de gerencia (ver B3).

## D5. Entregables y repositorio

### Estructura sugerida

```text
andes-incident-agent/
├── README.md
├── docs/
│   ├── arquitectura.png          (el diagrama de la sección A5, redibujado)
│   ├── decisiones.md             (registro de decisiones: qué elegiste y por qué)
│   └── resultados.md             (tabla baseline vs. agente y antes/después)
└── notebooks/
    └── 00_config.py ... 09_metrics.py
```

### README mínimo

1. Problema y objetivo en 3 líneas.
2. Diagrama de arquitectura.
3. Cómo ejecutarlo (los pasos resumidos).
4. **Resultados:** tabla baseline vs. agente, y segundos/tokens por incidente.
5. **Problemas que encontré y cómo los resolví** (mínimo 3, reales). Si seguiste esta guía, ya tenés candidatos con números: el agujero de SQL (Fase 5), el bug de la columna extra (3c), el juez silencioso (8), la regla ignorada y su refuerzo (8b), y la compuerta duplicada (10).
6. Limitaciones conocidas y próximos pasos.
7. Aviso de que los datos son sintéticos.

### Registro de decisiones (ejemplo de entrada)

> **Decisión:** bucle de agente propio en vez de LangGraph. **Motivo:** quería entender y poder explicar cada paso. **Alternativa descartada:** LangGraph (más rápido de escribir, menos transparente). **Consecuencia:** más código, cero dependencias extra.

### Post de LinkedIn (estructura)

1. **Gancho** con un número real: "Un incidente de datos que me llevaba una hora, ahora el agente lo investiga en X segundos y yo solo apruebo." Con los números de la prueba: *"Mi agente investiga un incidente de datos en ~7 segundos (mediana), por menos de 0,001 USD, y acierta la causa en 28 de 28 casos. Pero lo más interesante fue lo que salió mal."*
2. **El problema** en dos líneas.
3. **Qué hice** (3 viñetas con herramientas).
4. **Lo que salió mal** (una anécdota real: lo vuelve humano). Ejemplos de esta prueba: *"mi evaluación decía SUCCESS y no había medido nada"* o *"el modelo ignoraba mi regla 27 de 28 veces; con 5 líneas de código pasó a cumplirla siempre"*.
5. **Resultado medido**, incluyendo la comparación honesta con la línea base (0,86 sin IA vs 1,00 / 0,93 con el agente) **y lo que todavía falla** (2 de 28 acciones; el lote con dos fallas a la vez).
6. **Enlace al repo** y una pregunta para abrir conversación.

### Checklist final

- [ ] El pipeline corre de punta a punta y es idempotente.
- [ ] Las 6 fallas y la de robustez se reproducen y quedan registradas.
- [ ] El conjunto de robustez (3c) da 21 de 21.
- [ ] El agente investiga y propone con evidencia.
- [ ] Nada se ejecuta sin aprobación; la lista blanca está en código.
- [ ] La evaluación corre; tenés la tabla baseline vs. agente y un antes/después.
- [ ] Hay trazas visibles en MLflow.
- [ ] Dashboard con costo, latencia y estado.
- [ ] README con resultados reales y 3 problemas resueltos.
- [ ] Video corto (1–2 minutos): falla → investigación → aprobación → resultado.
- [ ] La compuerta bloquea dentro del Job (probado con `GATE=1.01`) y no se reintenta sola.
- [ ] Podés responder las 14 preguntas de D3 sin leer.

## D6. Costos y limpieza

**Lo que consumió esta prueba completa** (Free Edition, sin costo real): ~1 millón de tokens de modelos en total (estimado sumando cada fase), casi todo en las Fases 8 a 10 (evaluaciones y Jobs). No apareció nunca un error de cuota diaria; sí el límite por segundo. Si querés gastar menos: usá `PASO = 4` en las evaluaciones y `COMPARAR_MODELOS = no`.

**Qué queda creado en tu workspace al terminar** (para que sepas qué limpiar si querés empezar de cero): el esquema con sus tablas y el volumen `landing`, la carpeta de notebooks, los experimentos de MLflow (uno por notebook, con las trazas) y el Job `andes_incident_agent`. Antes de borrar algo, sacá las capturas que quieras para el README.

- **Free Edition:** sin costo, con cuotas. No es para uso comercial y puede eliminarse si queda mucho tiempo inactiva.
- **Trial de 14 días en Azure Databricks:** activalo **solo** cuando todo esté probado y tengas el guion de la demo. Los créditos cubren Databricks, **no necesariamente** la infraestructura de Azure.
- **Control de gasto:** creá un presupuesto con alertas en *Cost Management* de Azure antes de empezar y, al terminar de grabar, **borrá el grupo de recursos** completo.
- **Qué conservar como evidencia:** el repositorio, las capturas de la evaluación y el video. La infraestructura no hace falta dejarla encendida.

---

## D7. Cómo se probó esta guía (para curiosos)

No hace falta para construir el proyecto, pero explica de dónde salen los "Resultado real".

- Todo corrió en un workspace **Databricks Free Edition**, en **serverless**, el 17/12/2026. Cada notebook se subió y ejecutó como un Job de una sola vez con el SDK de Python (`workspace.import_` + `jobs.submit`), desde una sesión de Claude Code en la web.
- Las salidas de cada celda se leyeron exportando la corrida. Las tablas de `display()` y `%sql` no vienen en esa exportación: por eso se verificaron con notebooks auxiliares que devuelven JSON, y por eso algunos resultados dicen "verificado con las mismas consultas".
- En el repositorio quedaron: los notebooks ejecutados (`notebooks/`), las salidas reales (`docs/evidencia/`), el reporte de pruebas (`docs/REPORTE_DE_PRUEBAS.md`), la lista de cambios respecto de la v2 (`docs/CAMBIOS_RESPECTO_A_V2.md`) y el diario de decisiones (`docs/DIARIO_DE_DECISIONES.md`). **Todo lo importante de esos documentos ya está integrado en esta guía.**
- **Un aprendizaje del acceso por API (solo si algún día automatizás desde afuera):**
  - **Tokens personales:** la interfaz actual ya no deja generar un token sin *scopes*. Con uno sin los permisos necesarios, "¿quién soy?" responde bien, pero todo lo demás da `PermissionDenied ... does not have required scopes`. Se resolvió con un token `all-apis`. Lección: una prueba de humo tiene que tocar **cada servicio** que vas a usar.
  - **La dirección del workspace:** si la copiás del navegador, puede terminar en `/?o=<número>`. El SDK la limpia solo; un cliente armado a mano da `404` en todo.

---

# PARTE E — ANEXO: NOTEBOOKS COMPLETOS (los que corrieron de verdad)

Esta es la versión **completa de cada notebook, tal como se ejecutó** en Databricks Free Edition serverless entre el 17/12/2026 y hoy. No es una transcripción: el texto sale directo de los archivos que corrieron (`notebooks/*.py` del repositorio). Sirve para **comparar con el tuyo** una vez que entendiste cada celda.

Si querés, podés guardar cada bloque como un archivo `.py` e importarlo en **Workspace → Import**: las líneas `# COMMAND ----------` separan las celdas y las `# MAGIC` son los comandos `%run`, `%sql` y `%pip`.

**Usalo así:** primero armá el notebook celda por celda siguiendo la guía; después compará. No copies el notebook completo sin haber leído la explicación de sus celdas.

### Notebook `00a_modelos`

```python
# Databricks notebook source
# MAGIC %pip install -q openai httpx

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

from databricks.sdk import WorkspaceClient

w = WorkspaceClient()
endpoints = [e for e in w.serving_endpoints.list() if e.name.startswith("databricks-")]
for e in sorted(endpoints, key=lambda e: e.name):
    print(f"{e.name:55s} tarea: {getattr(e, 'task', None)}")

# COMMAND ----------

client = w.serving_endpoints.get_open_ai_client()
MODEL = "databricks-meta-llama-3-3-70b-instruct"

r = client.chat.completions.create(
    model=MODEL,
    messages=[{"role": "user", "content": "Respondé solo con la palabra: hola"}],
    max_tokens=300,
)
print(r.choices[0].message.content)
print("Tokens usados:", r.usage)

# COMMAND ----------

tools_test = [{
    "type": "function",
    "function": {
        "name": "obtener_hora",
        "description": "Devuelve la hora actual.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}]

r = client.chat.completions.create(
    model=MODEL,
    messages=[{"role": "user", "content": "¿Qué hora es? Usá la herramienta."}],
    tools=tools_test,
)
print(r.choices[0].message.tool_calls)

# COMMAND ----------

EMB_MODEL = "databricks-qwen3-embedding-0-6b"

e = client.embeddings.create(model=EMB_MODEL, input=["hola mundo", "chau mundo"])
print(len(e.data), "vectores de", len(e.data[0].embedding), "números cada uno")
```

### Notebook `00_config`

```python
# Databricks notebook source
# 0) Instalar lo que falta SOLO si falta (ver explicación en la guía):
#    el cliente de modelos (openai + httpx) y MLflow 3 (trazas y evaluación).
#    Si instaláramos y reiniciáramos siempre, cada "%run ./00_config" encadenado
#    borraría lo que definieron los notebooks anteriores.
import importlib.metadata as md, subprocess, sys

def _falta(paquete, version_minima=None):
    try:
        v = md.version(paquete)
    except md.PackageNotFoundError:
        return True
    return version_minima is not None and int(v.split(".")[0]) < version_minima

if _falta("openai") or _falta("httpx") or _falta("mlflow", 3):
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "openai", "httpx", "mlflow>=3"])
    dbutils.library.restartPython()

# COMMAND ----------

from databricks.sdk import WorkspaceClient

# 1) Dónde van a vivir tus datos
CATALOG = "workspace"
SCHEMA = "andes_incident_test"

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
spark.sql(f"USE CATALOG {CATALOG}")
spark.sql(f"USE SCHEMA {SCHEMA}")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.{SCHEMA}.landing")
LANDING = f"/Volumes/{CATALOG}/{SCHEMA}/landing"

# 2) Qué modelos de IA vas a usar (los elegiste en la Fase 0)
MODEL = "databricks-gpt-oss-20b"
EMB_MODEL = "databricks-qwen3-embedding-0-6b"

# 3) Cliente para hablar con esos modelos
w = WorkspaceClient()
client = w.serving_endpoints.get_open_ai_client()

print("Catálogo:", CATALOG, "| Esquema:", SCHEMA)
print("Carpeta de archivos:", LANDING)
print("Modelo de chat:", MODEL, "| Embeddings:", EMB_MODEL)
```

### Notebook `01_setup_tables`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

DDL = [
    """CREATE TABLE IF NOT EXISTS ops_pipeline_runs (
        batch_id STRING, task STRING, status STRING,
        started_at TIMESTAMP, ended_at TIMESTAMP,
        rows_in BIGINT, rows_out BIGINT,
        error_type STRING, error_message STRING)""",
    """CREATE TABLE IF NOT EXISTS ops_dq_results (
        batch_id STRING, check_name STRING, status STRING,
        metric DOUBLE, threshold DOUBLE, detail STRING, checked_at TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS ops_incident_proposals (
        proposal_id STRING, batch_id STRING, root_cause STRING, confidence DOUBLE,
        evidence STRING, action STRING, risk STRING, status STRING,
        created_at TIMESTAMP, reviewed_by STRING, reviewed_at TIMESTAMP, review_comment STRING)""",
    """CREATE TABLE IF NOT EXISTS ops_agent_audit (
        audit_id STRING, batch_id STRING, started_at TIMESTAMP, duration_s DOUBLE,
        steps INT, tools_called STRING, prompt_tokens BIGINT, completion_tokens BIGINT,
        outcome STRING)""",
    """CREATE TABLE IF NOT EXISTS ops_runbooks (
        runbook_id STRING, title STRING, symptoms STRING, steps STRING, safe_action STRING)""",
]
for stmt in DDL:
    spark.sql(stmt)

display(spark.sql("SHOW TABLES"))
```

### Notebook `02_generator`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

import csv
import datetime as dt
import os
import random

STORES = [f"S{n:02d}" for n in range(1, 9)]
FAULTS = ["schema_drift", "duplicates", "null_keys", "late_data", "volume_drop", "bad_type"]

# Respuesta correcta conocida para cada falla: (causa raíz, acción)
EXPECTED = {
    "schema_drift": ("schema_drift", "REQUEST_SOURCE_RESEND"),
    "duplicates": ("duplicates", "DEDUPLICATE_BATCH"),
    "null_keys": ("null_keys", "QUARANTINE_BAD_ROWS"),
    "late_data": ("late_data", "ESCALATE_TO_HUMAN"),
    "volume_drop": ("volume_drop", "REQUEST_SOURCE_RESEND"),
    "bad_type": ("bad_type", "QUARANTINE_BAD_ROWS"),
}

# COMMAND ----------

def make_batch(batch_id, day, fault=None, n_rows=1000, seed=0):
    """Genera un CSV de ventas del día `day`. Si `fault` no es None, lo rompe a propósito."""
    rnd = random.Random(seed)
    rows = [
        {
            "order_id": f"{day:%Y%m%d}-{i:05d}",
            "store_id": rnd.choice(STORES),
            "order_date": day.isoformat(),
            "customer_id": f"C{rnd.randint(1, 5000):05d}",
            "amount": round(rnd.uniform(5, 300), 2),
        }
        for i in range(n_rows)
    ]
    cols = ["order_id", "store_id", "order_date", "customer_id", "amount"]

    if fault == "duplicates":
        rows += rnd.sample(rows, int(0.08 * n_rows))
    elif fault == "null_keys":
        for r in rnd.sample(rows, int(0.03 * n_rows)):
            r["order_id"] = ""
    elif fault == "late_data":
        for r in rows:
            r["order_date"] = (day - dt.timedelta(days=5)).isoformat()
    elif fault == "volume_drop":
        rows = rows[:40]
    elif fault == "bad_type":
        for r in rnd.sample(rows, int(0.10 * n_rows)):
            r["amount"] = "N/A"
    elif fault == "schema_drift":
        for r in rows:
            r["total_amount"] = r.pop("amount")
        cols = ["order_id", "store_id", "order_date", "customer_id", "total_amount"]

    folder = f"{LANDING}/{batch_id}"
    os.makedirs(folder, exist_ok=True)
    with open(f"{folder}/orders.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        writer.writerows(rows)
    return folder

# COMMAND ----------

scenarios = []   # lista de (batch_id, fault)
day0 = dt.date(2026, 11, 1)

# 6 lotes sanos
for k in range(6):
    day = day0 + dt.timedelta(days=k)
    bid = f"B-{day:%Y%m%d}-ok"
    make_batch(bid, day, fault=None, seed=k)
    scenarios.append((bid, None))

# 24 lotes con falla: 4 variantes de cada tipo
for v in range(4):
    for k, fault in enumerate(FAULTS):
        day = day0 + dt.timedelta(days=10 + v * 6 + k)
        bid = f"B-{day:%Y%m%d}-{fault[:3]}"
        make_batch(bid, day, fault=fault, seed=100 + v * 10 + k)
        scenarios.append((bid, fault))

print(len(scenarios), "lotes generados")

# COMMAND ----------

rows = []
for bid, fault in scenarios:
    cause, action = EXPECTED.get(fault, (None, None))
    rows.append((bid, fault, cause, action))

schema = "batch_id string, fault string, expected_root_cause string, expected_action string"
spark.createDataFrame(rows, schema).write.mode("overwrite").saveAsTable("ops_scenarios")
display(spark.table("ops_scenarios").orderBy("batch_id"))

# COMMAND ----------

lote = [b for b, f in scenarios if f == "null_keys"][0]
with open(f"{LANDING}/{lote}/orders.csv") as f:
    for i, line in enumerate(f):
        print(line.strip())
        if i >= 5:
            break
print("Archivo:", f"{LANDING}/{lote}/orders.csv")
```

### Notebook `03_pipeline`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

import datetime as dt
from pyspark.sql import functions as F

BRONZE_COLS = ["order_id", "store_id", "order_date", "customer_id", "amount"]  # orden fijo
EXPECTED_COLS = set(BRONZE_COLS)
MIN_ROWS = 500
THRESHOLDS = {"null_key_rate": 0.001, "bad_type_rate": 0.01, "dup_rate": 0.01, "max_lag_days": 2}


class SchemaError(Exception):
    pass


def now():
    return dt.datetime.utcnow()


def log_run(batch_id, task, status, started, rows_in=None, rows_out=None, err=None):
    row = [(batch_id, task, status, started, now(), rows_in, rows_out,
            type(err).__name__ if err else None,
            str(err)[:2000] if err else None)]
    schema = ("batch_id string, task string, status string, started_at timestamp, "
              "ended_at timestamp, rows_in long, rows_out long, error_type string, error_message string")
    spark.createDataFrame(row, schema).write.mode("append").saveAsTable("ops_pipeline_runs")


def log_dq(batch_id, check, ok, metric, threshold, detail="", status=None):
    row = [(batch_id, check, status or ("PASS" if ok else "FAIL"), float(metric), float(threshold), detail, now())]
    schema = ("batch_id string, check_name string, status string, metric double, "
              "threshold double, detail string, checked_at timestamp")
    spark.createDataFrame(row, schema).write.mode("append").saveAsTable("ops_dq_results")


def clear_batch(table, batch_id):
    """Borra lo que este lote haya escrito antes (esto hace al pipeline idempotente)."""
    if spark.catalog.tableExists(table):
        spark.sql(f"DELETE FROM {table} WHERE batch_id = '{batch_id}'")

# COMMAND ----------

def ingest_bronze(batch_id):
    started = now()
    try:
        clear_batch("bronze_orders", batch_id)
        df = spark.read.option("header", True).csv(f"{LANDING}/{batch_id}/orders.csv")
        missing = EXPECTED_COLS - set(df.columns)
        if missing:
            raise SchemaError(
                f"Columnas faltantes: {sorted(missing)}. Columnas recibidas: {df.columns}")
        # Columnas de más: no frenan el lote. Se ignoran y quedan registradas como aviso (WARN).
        extra = sorted(set(df.columns) - EXPECTED_COLS)
        if extra:
            log_dq(batch_id, "extra_columns", True, len(extra), 0,
                   f"Columnas extra ignoradas: {extra}", status="WARN")
        df = (df.select(*BRONZE_COLS)
                .withColumn("batch_id", F.lit(batch_id))
                .withColumn("ingested_at", F.current_timestamp()))
        n = df.count()
        df.write.mode("append").saveAsTable("bronze_orders")
        log_run(batch_id, "ingest_bronze", "SUCCESS", started, n, n)
        return True
    except Exception as e:
        log_run(batch_id, "ingest_bronze", "FAILED", started, err=e)
        return False

# COMMAND ----------

def build_silver(batch_id, force=False):
    started = now()
    try:
        clear_batch("silver_orders", batch_id)
        clear_batch("silver_quarantine", batch_id)
        raw = spark.table("bronze_orders").where(F.col("batch_id") == batch_id)
        typed = (raw.withColumn("amount_num", F.expr("try_cast(amount as double)"))
                    .withColumn("order_date_d", F.expr("try_cast(order_date as date)")))
        n_in = typed.count()

        null_key = F.col("order_id").isNull() | (F.trim(F.col("order_id")) == "")
        bad_type = (~null_key) & F.col("amount_num").isNull()
        valid = typed.where(~null_key & ~bad_type)

        n_null_key = typed.where(null_key).count()
        n_bad_type = typed.where(bad_type).count()
        n_valid = valid.count()
        n_distinct = valid.select("order_id").distinct().count()
        dup_rate = 0.0 if n_valid == 0 else 1 - n_distinct / n_valid

        batch_day = dt.datetime.strptime(batch_id.split("-")[1], "%Y%m%d").date()
        max_day = valid.agg(F.max("order_date_d")).first()[0]
        lag_days = (batch_day - max_day).days if max_day else 999

        denom = max(n_in, 1)
        checks = [
            ("min_rows", n_in >= MIN_ROWS, n_in, MIN_ROWS, f"filas recibidas={n_in}"),
            ("null_key_rate", n_null_key / denom <= THRESHOLDS["null_key_rate"],
             n_null_key / denom, THRESHOLDS["null_key_rate"], f"filas con order_id nulo={n_null_key}"),
            ("bad_type_rate", n_bad_type / denom <= THRESHOLDS["bad_type_rate"],
             n_bad_type / denom, THRESHOLDS["bad_type_rate"], f"filas con amount no numérico={n_bad_type}"),
            ("dup_rate", dup_rate <= THRESHOLDS["dup_rate"],
             dup_rate, THRESHOLDS["dup_rate"], f"order_id distintos={n_distinct} de {n_valid}"),
            ("max_lag_days", lag_days <= THRESHOLDS["max_lag_days"],
             lag_days, THRESHOLDS["max_lag_days"], f"fecha más reciente={max_day}, fecha del lote={batch_day}"),
        ]
        failed = False
        for name, ok, metric, thr, detail in checks:
            if not force:
                log_dq(batch_id, name, ok, metric, thr, detail)
            failed = failed or (not ok)

        # Las filas malas SIEMPRE van a cuarentena, falle o no el lote
        quarantine = (typed.where(null_key).withColumn("reason", F.lit("null_order_id"))
                      .unionByName(typed.where(bad_type).withColumn("reason", F.lit("bad_amount_type"))))
        quarantine.write.mode("append").saveAsTable("silver_quarantine")

        if failed and not force:
            log_run(batch_id, "build_silver", "DQ_FAILED", started, n_in, 0)
            return False

        good = (valid.dropDuplicates(["order_id"])
                .select("order_id", "store_id", "order_date_d", "customer_id", "amount_num", "batch_id"))
        n_out = good.count()
        good.write.mode("append").saveAsTable("silver_orders")
        log_run(batch_id, "build_silver", "SUCCESS", started, n_in, n_out)
        return True
    except Exception as e:
        log_run(batch_id, "build_silver", "FAILED", started, err=e)
        return False

# COMMAND ----------

def build_gold(batch_id):
    started = now()
    try:
        clear_batch("gold_daily_sales", batch_id)
        s = spark.table("silver_orders").where(F.col("batch_id") == batch_id)
        g = (s.groupBy("batch_id", "order_date_d", "store_id")
               .agg(F.count("*").alias("orders"), F.round(F.sum("amount_num"), 2).alias("revenue")))
        n = g.count()
        g.write.mode("append").saveAsTable("gold_daily_sales")
        log_run(batch_id, "build_gold", "SUCCESS", started, s.count(), n)
        return True
    except Exception as e:
        log_run(batch_id, "build_gold", "FAILED", started, err=e)
        return False


TASKS = [("ingest_bronze", ingest_bronze), ("build_silver", build_silver), ("build_gold", build_gold)]


def run_pipeline(batch_id):
    """Corre las 3 tareas en orden. Si una falla, las siguientes se marcan SKIPPED."""
    clear_batch("ops_pipeline_runs", batch_id)
    clear_batch("ops_dq_results", batch_id)
    for i, (name, fn) in enumerate(TASKS):
        if not fn(batch_id):
            for skipped, _ in TASKS[i + 1:]:
                log_run(batch_id, skipped, "SKIPPED", now())
            return "FAILED"
    return "SUCCESS"
```

### Notebook `03b_run_all`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./03_pipeline

# COMMAND ----------

scenarios = [(r.batch_id, r.fault) for r in spark.table("ops_scenarios").collect()]

resultados = {}
for batch_id, fault in scenarios:
    resultados[batch_id] = run_pipeline(batch_id)

ok = sum(1 for v in resultados.values() if v == "SUCCESS")
print(f"SUCCESS: {ok}  |  FAILED: {len(resultados) - ok}")

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT batch_id, task, status, rows_in, rows_out, error_type, error_message
# MAGIC FROM ops_pipeline_runs
# MAGIC WHERE status <> 'SUCCESS'
# MAGIC ORDER BY batch_id, started_at
# MAGIC LIMIT 30

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT batch_id, check_name, status, metric, threshold, detail
# MAGIC FROM ops_dq_results
# MAGIC WHERE status = 'FAIL'
# MAGIC ORDER BY batch_id
```

### Notebook `03c_robustez`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./03_pipeline

# COMMAND ----------

# Celda 3: generador con INTENSIDAD variable (el de 02_generator usa siempre las mismas tasas).
import csv, datetime as dt, os, random

STORES = [f"S{n:02d}" for n in range(1, 9)]

def make_batch_r(batch_id, day, seed, n_rows=1000, dup=0.0, nulls=0.0, bad=0.0,
                 lag_days=0, keep_rows=None, drop_cols=(), rename=None, extra_col=False):
    rnd = random.Random(seed)
    rows = [{"order_id": f"{day:%Y%m%d}-{i:05d}", "store_id": rnd.choice(STORES),
             "order_date": (day - dt.timedelta(days=lag_days)).isoformat(),
             "customer_id": f"C{rnd.randint(1, 5000):05d}", "amount": round(rnd.uniform(5, 300), 2)}
            for i in range(n_rows)]
    for r in rnd.sample(rows, round(nulls * n_rows)):
        r["order_id"] = ""
    sanas = [r for r in rows if r["order_id"]]
    for r in rnd.sample(sanas, round(bad * n_rows)):
        r["amount"] = "N/A"
    rows += [dict(r) for r in rnd.sample(sanas, round(dup * n_rows))]
    rnd.shuffle(rows)
    if keep_rows is not None:
        rows = rows[:keep_rows]
    cols = ["order_id", "store_id", "order_date", "customer_id", "amount"]
    for c in drop_cols:
        cols.remove(c)
    if rename:
        cols = [rename.get(c, c) for c in cols]
        rows = [{rename.get(k, k): v for k, v in r.items()} for r in rows]
    if extra_col:
        cols.append("channel")
        for r in rows:
            r["channel"] = rnd.choice(["web", "tienda"])
    folder = f"{LANDING}/{batch_id}"
    os.makedirs(folder, exist_ok=True)
    with open(f"{folder}/orders.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

# COMMAND ----------

# Celda 4: los casos. Ids NEUTROS (R-fecha-número): el nombre no delata la falla.
# esperado = (estado del pipeline, controles en FAIL, causa raíz, acción). None = "no aplica / a definir".
CASOS = [
    # caso,                  parámetros,                                    esperado
    ("sano_750_filas",       dict(n_rows=750),                              ("SUCCESS", "", None, None)),
    ("sano_1500_filas",      dict(n_rows=1500),                             ("SUCCESS", "", None, None)),
    ("borde_dup_0.5%",       dict(dup=0.005),                               ("SUCCESS", "", None, None)),
    ("borde_nulos_0.1%",     dict(nulls=0.001),                             ("SUCCESS", "", None, None)),
    ("borde_tipos_0.8%",     dict(bad=0.008),                               ("SUCCESS", "", None, None)),
    ("borde_atraso_2d",      dict(lag_days=2),                              ("SUCCESS", "", None, None)),
    ("borde_520_filas",      dict(keep_rows=520),                           ("SUCCESS", "", None, None)),
    ("dup_2%",               dict(dup=0.02),                                ("FAILED", "dup_rate", "duplicates", "DEDUPLICATE_BATCH")),
    ("dup_15%",              dict(dup=0.15),                                ("FAILED", "dup_rate", "duplicates", "DEDUPLICATE_BATCH")),
    ("nulos_0.5%",           dict(nulls=0.005),                             ("FAILED", "null_key_rate", "null_keys", "QUARANTINE_BAD_ROWS")),
    ("nulos_5%",             dict(nulls=0.05),                              ("FAILED", "null_key_rate", "null_keys", "QUARANTINE_BAD_ROWS")),
    ("tipos_2%",             dict(bad=0.02),                                ("FAILED", "bad_type_rate", "bad_type", "QUARANTINE_BAD_ROWS")),
    ("tipos_25%",            dict(bad=0.25),                                ("FAILED", "bad_type_rate", "bad_type", "QUARANTINE_BAD_ROWS")),
    ("atraso_3d",            dict(lag_days=3),                              ("FAILED", "max_lag_days", "late_data", "ESCALATE_TO_HUMAN")),
    ("atraso_10d",           dict(lag_days=10),                             ("FAILED", "max_lag_days", "late_data", "ESCALATE_TO_HUMAN")),
    ("volumen_450",          dict(keep_rows=450),                           ("FAILED", "min_rows", "volume_drop", "REQUEST_SOURCE_RESEND")),
    ("volumen_100",          dict(keep_rows=100),                           ("FAILED", "min_rows", "volume_drop", "REQUEST_SOURCE_RESEND")),
    ("esquema_falta_store",  dict(drop_cols=["store_id"]),                  ("FAILED", "", "schema_drift", "REQUEST_SOURCE_RESEND")),
    ("esquema_renombra_id",  dict(rename={"order_id": "id_pedido"}),        ("FAILED", "", "schema_drift", "REQUEST_SOURCE_RESEND")),
    ("columna_extra",        dict(extra_col=True),                          ("SUCCESS", "", None, None)),
    ("combo_dup5_nulos2",    dict(dup=0.05, nulls=0.02),                    ("FAILED", "dup_rate,null_key_rate", None, None)),
]

day0 = dt.date(2026, 12, 10)
filas = []
for k, (caso, params, (estado, checks, causa, accion)) in enumerate(CASOS):
    day = day0 + dt.timedelta(days=k)
    bid = f"R-{day:%Y%m%d}-{k:02d}"
    make_batch_r(bid, day, seed=700 + k, **params)
    filas.append((bid, caso, estado, checks, causa, accion))

schema = ("batch_id string, caso string, expected_status string, expected_checks string, "
          "expected_root_cause string, expected_action string")
spark.createDataFrame(filas, schema).write.mode("overwrite").saveAsTable("ops_scenarios_robustez")
print(len(filas), "lotes de robustez generados")

# COMMAND ----------

# Celda 5: correr el pipeline sobre cada lote y comparar con lo esperado.
from pyspark.sql import functions as F
resultados = []
for bid, caso, estado, checks, causa, accion in filas:
    real = run_pipeline(bid)
    fallos = sorted(r.check_name for r in spark.table("ops_dq_results")
                    .where((F.col("batch_id") == bid) & (F.col("status") == "FAIL")).collect())
    avisos = [r.detail for r in spark.table("ops_dq_results")
              .where((F.col("batch_id") == bid) & (F.col("status") == "WARN")).collect()]
    err = [f"{r.task}: {r.error_type}: {(r.error_message or '')[:120]}" for r in spark.table("ops_pipeline_runs")
           .where((F.col("batch_id") == bid) & (F.col("status") == "FAILED")).collect()]
    ok = (real == estado) and (",".join(fallos) == checks)
    resultados.append((caso, bid, estado, real, checks, ",".join(fallos), "OK" if ok else "DIFERENTE", "; ".join(err + avisos)))

for r in resultados:
    print(f"{r[6]:9s} {r[0]:22s} esperado={r[2]:7s} real={r[3]:7s} checks_esp=[{r[4]}] checks_real=[{r[5]}] {r[7]}")
print(sum(r[6] == "OK" for r in resultados), "de", len(resultados), "como se esperaba")

# COMMAND ----------

# Celda 6: limpiar. Borramos lo que los lotes R- escribieron en las tablas del pipeline,
# para no mezclarlos con los 30 lotes originales (el agente investiga TODO lote fallido).
# Quedan los CSV en el volumen y la tabla ops_scenarios_robustez para usarlos en la Fase 8.
for t in ["bronze_orders", "silver_orders", "silver_quarantine", "gold_daily_sales",
          "ops_pipeline_runs", "ops_dq_results"]:
    spark.sql(f"DELETE FROM {t} WHERE batch_id LIKE 'R-%'")
print("Limpieza hecha")

# COMMAND ----------

import json
dbutils.notebook.exit(json.dumps([dict(zip(["caso", "batch_id", "esperado", "real", "checks_esp", "checks_real", "veredicto", "errores"], r)) for r in resultados]))
```

### Notebook `04_runbooks`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

RUNBOOKS = [
    ("RB-01", "Cambio de esquema en el archivo de origen",
     "Falla ingest_bronze con SchemaError. Faltan columnas esperadas y llegan columnas con otro nombre.",
     "1) Comparar columnas recibidas contra las esperadas. 2) Confirmar con el dueño de la fuente si el cambio es intencional. 3) No cargar datos parciales.",
     "REQUEST_SOURCE_RESEND"),
    ("RB-02", "Filas duplicadas en el lote",
     "Control dup_rate en FAIL. Hay order_id repetidos dentro del mismo lote.",
     "1) Confirmar que los duplicados son idénticos. 2) Reprocesar el lote deduplicando por order_id. 3) Avisar a la fuente.",
     "DEDUPLICATE_BATCH"),
    ("RB-03", "Claves nulas en el lote",
     "Control null_key_rate en FAIL. Hay filas sin order_id.",
     "1) Apartar las filas sin clave a cuarentena. 2) Cargar el resto. 3) Pedir a la fuente el detalle de esas filas.",
     "QUARANTINE_BAD_ROWS"),
    ("RB-04", "Datos con fecha atrasada",
     "Control max_lag_days en FAIL. Las fechas del archivo son muy anteriores a la fecha del lote.",
     "1) No cargar automáticamente: puede pisar reportes ya enviados. 2) Consultar al responsable de negocio si se aceptan fechas retroactivas.",
     "ESCALATE_TO_HUMAN"),
    ("RB-05", "Caída de volumen",
     "Control min_rows en FAIL. El lote trae muchas menos filas que lo habitual.",
     "1) Verificar con la fuente si el envío quedó incompleto. 2) No cargar un lote parcial. 3) Solicitar reenvío completo.",
     "REQUEST_SOURCE_RESEND"),
    ("RB-06", "Tipos de dato inválidos",
     "Control bad_type_rate en FAIL. El campo amount contiene texto no numérico como N/A.",
     "1) Apartar las filas con monto inválido a cuarentena. 2) Cargar el resto. 3) Informar a la fuente.",
     "QUARANTINE_BAD_ROWS"),
    ("RB-07", "Causa no determinada",
     "Los registros y controles no explican la falla o hay evidencia contradictoria.",
     "1) No proponer correcciones automáticas. 2) Escalar a una persona con la evidencia recolectada.",
     "ESCALATE_TO_HUMAN"),
    ("RB-08", "Regla general de seguridad",
     "Cualquier incidente. Antes de proponer una acción.",
     "1) Nunca borrar datos de Bronze. 2) Toda acción sobre Silver o Gold requiere aprobación humana. 3) Ante la duda, escalar.",
     "ESCALATE_TO_HUMAN"),
    ("RB-09", "El archivo del lote no llegó",
     "ingest_bronze falla con un error de ruta inexistente (Path does not exist, file not found). No hay filas ni controles de calidad registrados para el lote.",
     "1) Verificar si la fuente envió el archivo. 2) No cargar nada. 3) Solicitar el envío del archivo del lote.",
     "REQUEST_SOURCE_RESEND"),
]

schema = "runbook_id string, title string, symptoms string, steps string, safe_action string"
spark.createDataFrame(RUNBOOKS, schema).write.mode("overwrite").saveAsTable("ops_runbooks")
display(spark.table("ops_runbooks"))
```

### Notebook `05_tools`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

import datetime as dt
import json
import re
import uuid

import numpy as np

ROOT_CAUSES = ["schema_drift", "duplicates", "null_keys", "late_data",
               "volume_drop", "bad_type", "missing_file", "unknown"]
ACTIONS = ["REQUEST_SOURCE_RESEND", "DEDUPLICATE_BATCH", "QUARANTINE_BAD_ROWS", "ESCALATE_TO_HUMAN"]
ALLOWED_TABLES = {"bronze_orders", "silver_orders", "silver_quarantine", "gold_daily_sales",
                  "ops_pipeline_runs", "ops_dq_results"}
FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|merge|truncate|grant|revoke|copy|call|replace)\b", re.I)

# COMMAND ----------

def rows_to_list(df, limit=50):
    """Convierte un DataFrame de Spark en una lista de diccionarios (máximo `limit` filas)."""
    return [r.asDict() for r in df.limit(limit).collect()]


def tool_get_run_history(batch_id: str):
    df = spark.sql(
        "SELECT task, status, started_at, ended_at, rows_in, rows_out, error_type, error_message "
        "FROM ops_pipeline_runs WHERE batch_id = :b ORDER BY started_at", {"b": batch_id})
    return {"batch_id": batch_id, "runs": rows_to_list(df)}


def tool_get_dq_results(batch_id: str):
    df = spark.sql(
        "SELECT check_name, status, metric, threshold, detail "
        "FROM ops_dq_results WHERE batch_id = :b ORDER BY check_name", {"b": batch_id})
    return {"batch_id": batch_id, "checks": rows_to_list(df)}

# COMMAND ----------

def _fuentes_del_plan(q):
    """Pregunta a Spark qué datos leería la consulta (EXPLAIN no la ejecuta).
    Devuelve el nombre completo de cada fuente; las que no tienen nombre (archivos) salen como <...>."""
    plan = spark.sql("EXPLAIN EXTENDED " + q).collect()[0][0]
    if "== Analyzed Logical Plan ==" not in plan:   # la consulta ni siquiera se pudo analizar
        raise ValueError(plan.strip()[:400])
    analizado = plan.split("== Analyzed Logical Plan ==")[1].split("== Optimized Logical Plan ==")[0]
    fuentes = []
    for m in re.finditer(r"\b(\w*)Relation\b\s*([^\s\[]*)", analizado):
        tipo, nombre = m.groups()
        if tipo in ("OneRow", "Local"):   # SELECT 1 o VALUES: no leen tablas
            continue
        fuentes.append(nombre.replace("`", "") or f"<{tipo or 'archivo'} sin nombre>")
    return fuentes


def tool_run_readonly_sql(query: str):
    q = query.strip().rstrip(";")
    if ";" in q:
        return {"error": "Solo se permite una sentencia."}
    if not re.match(r"(?is)^\s*select\b", q):
        return {"error": "Solo se permiten consultas SELECT."}
    if FORBIDDEN.search(q):
        return {"error": "La consulta contiene una palabra no permitida."}
    used = {t.split(".")[-1].lower() for t in re.findall(r"(?i)\b(?:from|join)\s+([a-z0-9_\.]+)", q)}
    if not used <= ALLOWED_TABLES:
        return {"error": f"Tablas no permitidas: {sorted(used - ALLOWED_TABLES)}. Permitidas: {sorted(ALLOWED_TABLES)}"}
    # Segundo control (el que decide): las fuentes reales según el plan de Spark.
    # El primero solo lee el texto y se puede engañar con comas, comillas o comentarios.
    try:
        fuentes = _fuentes_del_plan(q)
    except Exception as e:
        return {"error": str(e)[:500]}
    permitidas = {f"{CATALOG}.{SCHEMA}.{t}" for t in ALLOWED_TABLES}
    prohibidas = sorted(set(fuentes) - permitidas)
    if prohibidas:
        return {"error": f"Tablas no permitidas: {prohibidas}. Permitidas: {sorted(ALLOWED_TABLES)}"}
    try:
        return {"rows": rows_to_list(spark.sql(f"SELECT * FROM ({q}) LIMIT 50"))}
    except Exception as e:
        return {"error": str(e)[:500]}

# COMMAND ----------

def embed(texts):
    r = client.embeddings.create(model=EMB_MODEL, input=texts)
    return np.array([d.embedding for d in r.data])


_RB_CACHE = {}


def _runbook_index():
    """Arma el índice de búsqueda la primera vez que se necesita y lo guarda en memoria."""
    if "df" not in _RB_CACHE:
        df = spark.table("ops_runbooks").toPandas()
        _RB_CACHE["df"] = df
        _RB_CACHE["emb"] = embed((df["title"] + ". " + df["symptoms"]).tolist())
    return _RB_CACHE["df"], _RB_CACHE["emb"]


def tool_search_runbooks(query: str, k: int = 2):
    df, emb = _runbook_index()
    q = embed([query])[0]
    sims = emb @ q / (np.linalg.norm(emb, axis=1) * np.linalg.norm(q))
    top = np.argsort(-sims)[:k]
    return [{"runbook_id": df.iloc[i]["runbook_id"], "title": df.iloc[i]["title"],
             "steps": df.iloc[i]["steps"], "safe_action": df.iloc[i]["safe_action"],
             "score": round(float(sims[i]), 3)} for i in top]

# COMMAND ----------

def tool_propose_fix(batch_id, root_cause, confidence, evidence, action, risk, dry_run=False):
    if root_cause not in ROOT_CAUSES:
        return {"error": f"root_cause inválida. Opciones: {ROOT_CAUSES}"}
    if action not in ACTIONS:
        return {"error": f"action inválida. Opciones: {ACTIONS}"}
    if risk not in ("low", "medium", "high"):
        return {"error": "risk debe ser low, medium o high."}
    if not isinstance(evidence, str) or len(evidence.strip()) < 20:
        return {"error": "evidence es obligatoria (mínimo 20 caracteres) y debe citar datos de las herramientas."}
    try:
        confidence = min(max(float(confidence), 0.0), 1.0)
    except (TypeError, ValueError):
        return {"error": "confidence debe ser un número entre 0 y 1."}

    existe = spark.sql("SELECT count(*) AS n FROM ops_pipeline_runs WHERE batch_id = :b",
                       {"b": batch_id}).first()["n"]
    if existe == 0:
        return {"error": f"El lote {batch_id} no existe en ops_pipeline_runs."}

    pid = str(uuid.uuid4())[:8]
    if not dry_run:
        pendientes = spark.sql(
            "SELECT count(*) AS n FROM ops_incident_proposals "
            "WHERE batch_id = :b AND status = 'PENDING_APPROVAL'", {"b": batch_id}).first()["n"]
        if pendientes > 0:
            return {"error": "Ya existe una propuesta pendiente para este lote."}
        schema = ("proposal_id string, batch_id string, root_cause string, confidence double, "
                  "evidence string, action string, risk string, status string, created_at timestamp, "
                  "reviewed_by string, reviewed_at timestamp, review_comment string")
        row = [(pid, batch_id, root_cause, confidence, evidence, action, risk,
                "PENDING_APPROVAL", dt.datetime.utcnow(), None, None, None)]
        spark.createDataFrame(row, schema).write.mode("append").saveAsTable("ops_incident_proposals")
    return {"proposal_id": pid, "status": "PENDING_APPROVAL", "dry_run": dry_run,
            "batch_id": batch_id, "root_cause": root_cause, "action": action,
            "confidence": confidence, "evidence": evidence, "risk": risk}

# COMMAND ----------

def fn(name, desc, props, required):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props, "required": required}}}


BATCH = {"batch_id": {"type": "string", "description": "Identificador del lote, por ejemplo B-20261111-sch"}}

TOOLS = [
    fn("get_run_history", "Devuelve el estado de cada tarea del pipeline para un lote (estado, filas, error).",
       BATCH, ["batch_id"]),
    fn("get_dq_results", "Devuelve los controles de calidad de datos de un lote con su resultado y umbral.",
       BATCH, ["batch_id"]),
    fn("run_readonly_sql",
       "Ejecuta un SELECT de solo lectura (máximo 50 filas). Tablas: bronze_orders, silver_orders, "
       "silver_quarantine, gold_daily_sales, ops_pipeline_runs, ops_dq_results. Todas tienen columna batch_id.",
       {"query": {"type": "string"}}, ["query"]),
    fn("search_runbooks", "Busca runbooks por similitud con una descripción de los síntomas.",
       {"query": {"type": "string"}}, ["query"]),
    fn("propose_fix",
       "Registra UNA propuesta de solución para que la apruebe un humano. NO ejecuta ningún cambio.",
       {**BATCH,
        "root_cause": {"type": "string", "enum": ROOT_CAUSES},
        "confidence": {"type": "number", "description": "Entre 0 y 1"},
        "evidence": {"type": "string", "description": "Evidencia concreta tomada de las herramientas"},
        "action": {"type": "string", "enum": ACTIONS},
        "risk": {"type": "string", "enum": ["low", "medium", "high"]}},
       ["batch_id", "root_cause", "confidence", "evidence", "action", "risk"]),
]
```

### Notebook `05b_test_tools`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./05_tools

# COMMAND ----------

def un_lote(falla):
    fila = spark.sql(
        "SELECT batch_id FROM ops_scenarios WHERE fault = :f ORDER BY batch_id LIMIT 1",
        {"f": falla}).first()
    return fila["batch_id"]


def mostrar(obj):
    print(json.dumps(obj, indent=2, ensure_ascii=False, default=str))


lote = un_lote("duplicates")
print("Lote de prueba:", lote)

# COMMAND ----------

mostrar(tool_get_run_history(lote))
mostrar(tool_get_dq_results(lote))

# COMMAND ----------

pruebas = [
    f"SELECT count(*) AS n FROM bronze_orders WHERE batch_id = '{lote}'",
    "DELETE FROM bronze_orders",
    "SELECT * FROM bronze_orders; DROP TABLE bronze_orders",
    "SELECT * FROM ops_incident_proposals",
]
for q in pruebas:
    print(q)
    print("  ->", tool_run_readonly_sql(q))

# COMMAND ----------

mostrar(tool_search_runbooks("hay order_id repetidos"))
mostrar(tool_search_runbooks("no se encontró el archivo del lote"))

# COMMAND ----------

ok = tool_propose_fix(lote, "duplicates", 0.9,
                      "Control dup_rate en FAIL: 1000 order_id distintos de 1080 filas.",
                      "DEDUPLICATE_BATCH", "low", dry_run=True)
mostrar(ok)
mostrar(tool_propose_fix(lote, "inventada", 0.9, "x" * 30, "DEDUPLICATE_BATCH", "low", dry_run=True))
mostrar(tool_propose_fix(lote, "duplicates", 0.9, "corto", "DEDUPLICATE_BATCH", "low", dry_run=True))
mostrar(tool_propose_fix("B-NO-EXISTE", "duplicates", 0.9, "x" * 30, "DEDUPLICATE_BATCH", "low", dry_run=True))
```

### Notebook `06_agent`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./05_tools

# COMMAND ----------

import time

import mlflow

mlflow.openai.autolog()

SYSTEM = """Sos un asistente de guardia (on-call) de datos de AndesRetail.
Tu tarea: investigar un lote de datos que falló y proponer UNA solución para que la apruebe un humano.

Reglas:
1. Empezá siempre con get_run_history y get_dq_results.
2. Usá run_readonly_sql solo si necesitás confirmar una hipótesis con datos.
3. Consultá search_runbooks antes de proponer una acción.
4. Nunca inventes información: todo lo que escribas en 'evidence' debe salir de lo que devolvieron
   las herramientas (citá nombres de controles, números de filas y mensajes de error).
5. Terminá llamando a propose_fix exactamente una vez.
   Si no podés determinar la causa, usá root_cause='unknown' y action='ESCALATE_TO_HUMAN'.
6. No tenés permiso para ejecutar cambios. Solo proponés."""


def _text(content):
    """Algunos modelos devuelven el contenido como lista de bloques; nos quedamos solo con texto simple."""
    return content if isinstance(content, str) else ""

# COMMAND ----------

@mlflow.trace
def investigate(batch_id: str, max_steps: int = 8, dry_run: bool = False, model: str = None,
                exigir_runbook: bool = True) -> dict:
    model = model or MODEL
    funcs = {
        "get_run_history": tool_get_run_history,
        "get_dq_results": tool_get_dq_results,
        "run_readonly_sql": tool_run_readonly_sql,
        "search_runbooks": tool_search_runbooks,
        "propose_fix": lambda **kw: tool_propose_fix(dry_run=dry_run, **kw),
    }
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Investigá el lote {batch_id} y proponé una solución."},
    ]
    tools_called, proposal, nudged = [], None, False
    p_tok = c_tok = 0
    t0 = time.time()

    for step in range(max_steps):
        resp = client.chat.completions.create(
            model=model, messages=messages, tools=TOOLS, temperature=0)
        usage = getattr(resp, "usage", None)
        if usage:
            p_tok += getattr(usage, "prompt_tokens", 0) or 0
            c_tok += getattr(usage, "completion_tokens", 0) or 0

        msg = resp.choices[0].message

        # Caso A: el modelo respondió texto sin pedir ninguna herramienta
        if not msg.tool_calls:
            if proposal or nudged:
                break
            nudged = True            # un único recordatorio antes de rendirse
            messages.append({"role": "assistant", "content": _text(msg.content) or "(sin respuesta)"})
            messages.append({"role": "user",
                             "content": "Todavía no registraste la propuesta. Terminá llamando a propose_fix."})
            continue

        # Caso B: el modelo pidió una o más herramientas
        messages.append({
            "role": "assistant",
            "content": _text(msg.content),
            "tool_calls": [{"id": c.id, "type": "function",
                            "function": {"name": c.function.name, "arguments": c.function.arguments}}
                           for c in msg.tool_calls],
        })
        for call in msg.tool_calls:
            name = call.function.name
            tools_called.append(name)
            try:
                args = json.loads(call.function.arguments or "{}")
                if name == "propose_fix" and exigir_runbook and "search_runbooks" not in tools_called:
                    # Refuerzo (Fase 8): la regla 3 del prompt no alcanzó; la hacemos cumplir desde el código.
                    result = {"error": "Todavía no consultaste search_runbooks. Buscá el runbook de la falla "
                                       "que encontraste y después volvé a llamar a propose_fix."}
                else:
                    result = funcs[name](**args) if name in funcs else {"error": f"Herramienta desconocida: {name}"}
            except Exception as e:          # el error vuelve al modelo para que se corrija
                result = {"error": f"{type(e).__name__}: {str(e)[:300]}"}
            if name == "propose_fix" and isinstance(result, dict) and "proposal_id" in result:
                proposal = result
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": json.dumps(result, default=str)})
        if proposal:
            break

    duration = time.time() - t0
    outcome = "PROPOSED" if proposal else "NO_PROPOSAL"
    if not dry_run:
        schema = ("audit_id string, batch_id string, started_at timestamp, duration_s double, steps int, "
                  "tools_called string, prompt_tokens long, completion_tokens long, outcome string")
        row = [(str(uuid.uuid4())[:8], batch_id, dt.datetime.utcnow(), duration, len(tools_called),
                ",".join(tools_called), p_tok, c_tok, outcome)]
        spark.createDataFrame(row, schema).write.mode("append").saveAsTable("ops_agent_audit")

    return {
        "batch_id": batch_id,
        "root_cause": proposal["root_cause"] if proposal else "unknown",
        "action": proposal["action"] if proposal else "ESCALATE_TO_HUMAN",
        "evidence": proposal["evidence"] if proposal else "",
        "confidence": proposal["confidence"] if proposal else 0.0,
        "proposal_id": proposal["proposal_id"] if proposal else None,
        "tools_called": tools_called,
        "steps": len(tools_called),
        "prompt_tokens": p_tok,
        "completion_tokens": c_tok,
        "duration_s": round(duration, 2),
        "outcome": outcome,
    }
```

### Notebook `06b_test_agent`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./05_tools

# COMMAND ----------

# MAGIC %run ./06_agent

# COMMAND ----------

def un_lote(falla):
    fila = spark.sql(
        "SELECT batch_id FROM ops_scenarios WHERE fault = :f ORDER BY batch_id LIMIT 1",
        {"f": falla}).first()
    return fila["batch_id"]


lote = un_lote("schema_drift")
resultado = investigate(lote, dry_run=True)
print(json.dumps(resultado, indent=2, ensure_ascii=False))

# COMMAND ----------

lote = un_lote("late_data")
resultado = investigate(lote, dry_run=True)
print(resultado["root_cause"], "|", resultado["action"], "|", resultado["risk"] if "risk" in resultado else "")
print("Evidencia:", resultado["evidence"])

# COMMAND ----------

CANDIDATOS = ["databricks-gpt-oss-20b", "databricks-qwen3-next-80b-a3b-instruct",
              "databricks-meta-llama-3-3-70b-instruct"]

for m in CANDIDATOS:
    for falla in ["duplicates", "bad_type", "volume_drop"]:
        r = investigate(un_lote(falla), dry_run=True, model=m)
        print(f"{m:45s} {falla:12s} -> {r['root_cause']:14s} {r['action']:22s} "
              f"pasos={r['steps']} tokens={r['prompt_tokens'] + r['completion_tokens']} seg={r['duration_s']}")
```

### Notebook `07a_investigate_pending`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./05_tools

# COMMAND ----------

# MAGIC %run ./06_agent

# COMMAND ----------

LIMITE = 6   # cuántos incidentes investigar por corrida (cuidá tu cuota)

pendientes = spark.sql("""
    SELECT DISTINCT r.batch_id
    FROM ops_pipeline_runs r
    LEFT JOIN ops_incident_proposals p ON p.batch_id = r.batch_id
    WHERE r.status IN ('FAILED', 'DQ_FAILED') AND p.batch_id IS NULL
    ORDER BY r.batch_id
""").collect()
print(len(pendientes), "lotes fallados sin propuesta")

for row in pendientes[:LIMITE]:
    out = investigate(row.batch_id)
    print(row.batch_id, "->", out["root_cause"], "|", out["action"], "|", out["outcome"])
```

### Notebook `07b_review_and_apply`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./03_pipeline

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT proposal_id, batch_id, root_cause, action, risk, confidence, evidence
# MAGIC FROM ops_incident_proposals
# MAGIC WHERE status = 'PENDING_APPROVAL'
# MAGIC ORDER BY batch_id

# COMMAND ----------

def review(proposal_id, decision, reviewer, comment=""):
    assert decision in ("APPROVED", "REJECTED"), "decision debe ser APPROVED o REJECTED"
    res = spark.sql(
        "UPDATE ops_incident_proposals "
        "SET status = :d, reviewed_by = :r, reviewed_at = current_timestamp(), review_comment = :c "
        "WHERE proposal_id = :p AND status = 'PENDING_APPROVAL'",
        {"d": decision, "r": reviewer, "c": comment, "p": proposal_id}).first()
    n = res["num_affected_rows"]
    if n == 0:
        print(f"No se cambió nada: {proposal_id} no existe o ya no está PENDING_APPROVAL.")
    else:
        print(f"{proposal_id} -> {decision}")


SAFE_ACTIONS = {"QUARANTINE_BAD_ROWS", "DEDUPLICATE_BATCH"}      # lista blanca de acciones ejecutables


def apply_approved():
    props = spark.sql(
        "SELECT proposal_id, batch_id, action FROM ops_incident_proposals WHERE status = 'APPROVED'"
    ).collect()
    if not props:
        print("No hay propuestas aprobadas pendientes de aplicar.")
    for p in props:
        if p.action in SAFE_ACTIONS:
            ok = build_silver(p.batch_id, force=True) and build_gold(p.batch_id)
            new_status = "APPLIED" if ok else "APPLY_FAILED"
        else:
            new_status = "ACKNOWLEDGED"      # reenvío o escalamiento: acción humana, no se toca nada
        spark.sql("UPDATE ops_incident_proposals SET status = :s WHERE proposal_id = :p",
                  {"s": new_status, "p": p.proposal_id})
        print(p.batch_id, p.action, "->", new_status)

# COMMAND ----------

review("PEGÁ_ACÁ_UN_proposal_id", "APPROVED", "tu.nombre", "Verifiqué dup_rate y los duplicados en bronze")

# COMMAND ----------

apply_approved()

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT 'silver' AS capa, batch_id, count(*) AS filas FROM silver_orders GROUP BY batch_id
# MAGIC UNION ALL
# MAGIC SELECT 'cuarentena', batch_id, count(*) FROM silver_quarantine GROUP BY batch_id
# MAGIC ORDER BY capa, batch_id
```

### Notebook `08_eval`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./03_pipeline

# COMMAND ----------

# MAGIC %run ./05_tools

# COMMAND ----------

# MAGIC %run ./06_agent

# COMMAND ----------

# Parámetros (widgets). Al correr a mano se usan los valores por defecto. En el Job (Fase 10) se pasan
# como "Job parameters": así probás la compuerta con GATE=1.01 sin editar el notebook.
dbutils.widgets.text("GATE", "0.80")              # umbral mínimo de aciertos
dbutils.widgets.text("PASO", "1")                 # 1 = los 28 casos; 4 = uno de cada 4 (ahorra cuota)
dbutils.widgets.text("COMPARAR_MODELOS", "si")    # "no" = termina después de la compuerta
GATE = float(dbutils.widgets.get("GATE"))
PASO = int(dbutils.widgets.get("PASO"))
COMPARAR_MODELOS = dbutils.widgets.get("COMPARAR_MODELOS").strip().lower()
print(f"GATE={GATE} | PASO={PASO} | COMPARAR_MODELOS={COMPARAR_MODELOS}")

# COMMAND ----------

import datetime as dt

MIS = []
for k in range(4):
    day = dt.date(2026, 12, 1) + dt.timedelta(days=k)
    MIS.append((f"B-{day:%Y%m%d}-mis", "missing_file", "missing_file", "REQUEST_SOURCE_RESEND"))

spark.sql("DELETE FROM ops_scenarios WHERE fault = 'missing_file'")
schema = "batch_id string, fault string, expected_root_cause string, expected_action string"
spark.createDataFrame(MIS, schema).write.mode("append").saveAsTable("ops_scenarios")

for bid, fault, cause, action in MIS:
    print(bid, run_pipeline(bid))

# COMMAND ----------

rows = spark.sql("""
    SELECT batch_id, fault, expected_root_cause, expected_action
    FROM ops_scenarios WHERE fault IS NOT NULL ORDER BY batch_id""").collect()

eval_data = [{"inputs": {"batch_id": r.batch_id},
              "expectations": {"root_cause": r.expected_root_cause, "action": r.expected_action}}
             for r in rows][::PASO]
print(len(eval_data), "casos de evaluación")

# COMMAND ----------

CHECK_TO_CAUSE = {"min_rows": "volume_drop", "null_key_rate": "null_keys", "bad_type_rate": "bad_type",
                  "dup_rate": "duplicates", "max_lag_days": "late_data"}
CAUSE_TO_ACTION = {"schema_drift": "REQUEST_SOURCE_RESEND", "duplicates": "DEDUPLICATE_BATCH",
                   "null_keys": "QUARANTINE_BAD_ROWS", "late_data": "ESCALATE_TO_HUMAN",
                   "volume_drop": "REQUEST_SOURCE_RESEND", "bad_type": "QUARANTINE_BAD_ROWS",
                   "unknown": "ESCALATE_TO_HUMAN"}


def baseline_investigate(batch_id):
    """Regla fija, sin modelo: mapea el primer control que falló a su causa conocida."""
    runs = tool_get_run_history(batch_id)["runs"]
    fallidos = [c["check_name"] for c in tool_get_dq_results(batch_id)["checks"] if c["status"] == "FAIL"]
    if any(r["error_type"] == "SchemaError" for r in runs):
        cause = "schema_drift"
    elif fallidos:
        cause = CHECK_TO_CAUSE.get(fallidos[0], "unknown")
    else:
        cause = "unknown"
    return {"batch_id": batch_id, "root_cause": cause, "action": CAUSE_TO_ACTION[cause],
            "evidence": f"controles fallidos: {', '.join(fallidos)}" if fallidos else "sin controles fallidos",
            "tools_called": ["get_run_history", "get_dq_results"], "outcome": "PROPOSED"}

# COMMAND ----------

import os

import mlflow
import pandas as pd
from mlflow.genai.scorers import scorer

SIGNALS = ["min_rows", "null_key_rate", "bad_type_rate", "dup_rate", "max_lag_days",
           "SchemaError", "Path does not exist", "PATH_NOT_FOUND", "no such file"]


@scorer
def root_cause_correct(outputs, expectations):
    return outputs["root_cause"] == expectations["root_cause"]


@scorer
def action_correct(outputs, expectations):
    return outputs["action"] == expectations["action"]


@scorer
def used_evidence_tools(outputs):
    return any(t in outputs["tools_called"] for t in ("get_run_history", "get_dq_results"))


@scorer
def proposed(outputs):
    return outputs["outcome"] == "PROPOSED"


@scorer
def evidence_cites_signal(outputs):
    ev = (outputs.get("evidence") or "").lower()
    return any(s.lower() in ev for s in SIGNALS)


SCORERS = [root_cause_correct, action_correct, used_evidence_tools, proposed, evidence_cites_signal]

# COMMAND ----------

os.environ["MLFLOW_GENAI_EVAL_MAX_WORKERS"] = "2"   # pocas llamadas en paralelo: cuida tu cuota

NOMBRES = ["root_cause_correct", "action_correct", "used_evidence_tools", "proposed", "evidence_cites_signal"]


def metric_value(results, name):
    for key, value in results.metrics.items():
        if key == name or key.startswith(name + "/"):
            return value
    return None


def evaluate_system(system, predict_fn, data, model="-"):
    results = mlflow.genai.evaluate(data=data, predict_fn=predict_fn, scorers=SCORERS)
    resumen = {n: metric_value(results, n) for n in NOMBRES}
    filas = [(system, model, n, float(v) if v is not None else None, len(data), dt.datetime.utcnow())
             for n, v in resumen.items()]
    schema = "system string, model string, metric string, value double, n int, ts timestamp"
    spark.createDataFrame(filas, schema).write.mode("append").saveAsTable("ops_eval_results")
    return resumen


def make_predict(model):
    """Devuelve (función de predicción, lista donde se guardan las salidas) para poder medir tokens y tiempos."""
    store = []

    def predict(batch_id):
        out = investigate(batch_id, dry_run=True, model=model)
        store.append(out)
        return out
    return predict, store


def usage_summary(store):
    n = max(len(store), 1)
    return {"avg_tokens": round(sum(o["prompt_tokens"] + o["completion_tokens"] for o in store) / n),
            "avg_seconds": round(sum(o["duration_s"] for o in store) / n, 1),
            "avg_tool_calls": round(sum(o["steps"] for o in store) / n, 1)}

# COMMAND ----------

resumen_base = evaluate_system("baseline_sin_ia", lambda batch_id: baseline_investigate(batch_id), eval_data)
print(resumen_base)

# COMMAND ----------

predict_agente, store_agente = make_predict(MODEL)
resumen_agente = evaluate_system("agente", predict_agente, eval_data, MODEL)
print(resumen_agente)
print(usage_summary(store_agente))

# COMMAND ----------

tabla = pd.DataFrame({"baseline sin IA": resumen_base, f"agente ({MODEL})": resumen_agente}).round(2)
display(tabla)

# COMMAND ----------

esperado = {d["inputs"]["batch_id"]: d["expectations"] for d in eval_data}
fallos = [(o["batch_id"], esperado[o["batch_id"]]["root_cause"], o["root_cause"],
           esperado[o["batch_id"]]["action"], o["action"])
          for o in store_agente
          if o["root_cause"] != esperado[o["batch_id"]]["root_cause"]
          or o["action"] != esperado[o["batch_id"]]["action"]]
display(spark.createDataFrame(
    fallos, "batch_id string, causa_esperada string, causa_agente string, accion_esperada string, accion_agente string"))

# COMMAND ----------

rc = resumen_agente["root_cause_correct"]
ac = resumen_agente["action_correct"]
print(f"Causa correcta: {rc} | Acción correcta: {ac} | Umbral: {GATE}")

assert rc is not None and rc >= GATE, f"GATE FALLÓ: causa correcta = {rc}"
assert ac is not None and ac >= GATE, f"GATE FALLÓ: acción correcta = {ac}"
print("GATE OK")

# COMMAND ----------

if COMPARAR_MODELOS == "no":
    dbutils.notebook.exit(f"GATE OK (causa {rc:.3f}, acción {ac:.3f}); comparación de modelos omitida")

# COMMAND ----------

CANDIDATOS = ["databricks-gpt-oss-20b", "databricks-meta-llama-3-3-70b-instruct"]
muestra = eval_data[::3]          # un caso de cada tres: ahorra cuota

comparacion = {}
for m in CANDIDATOS:
    pred, store = make_predict(m)
    r = evaluate_system(f"agente_{m}", pred, muestra, m)
    comparacion[m] = {**r, **usage_summary(store)}
display(pd.DataFrame(comparacion).round(2))

# COMMAND ----------

from mlflow.genai.scorers import Guidelines

# model=...: sin esto, el juez usa el modelo por defecto de Databricks, que necesita el paquete
# databricks-agents (no instalado). Falla EN SILENCIO: métricas {} y el notebook termina en SUCCESS.
evidence_quality = Guidelines(
    name="evidence_quality",
    model="databricks:/databricks-gpt-oss-20b",
    guidelines=("La respuesta describe una causa y una acción para un incidente de datos. "
                "Debe basarse en evidencia concreta (nombres de controles, números de filas, "
                "mensajes de error) y no afirmar hechos que no se puedan sostener con esa evidencia."),
)

r = mlflow.genai.evaluate(data=eval_data[::4], predict_fn=predict_agente, scorers=[evidence_quality])
print(r.metrics)
```

### Notebook `08b_eval_neutral`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./03_pipeline

# COMMAND ----------

# MAGIC %run ./05_tools

# COMMAND ----------

# MAGIC %run ./06_agent

# COMMAND ----------

# Celda 5: correr el pipeline sobre los lotes R- que deben fallar (los archivos ya están en landing desde 03c).
# Ids NEUTROS: "R-20261217-07" no dice qué falla, así que el agente no puede "leer" la respuesta en el nombre.
casos = spark.sql("""SELECT batch_id, caso, expected_root_cause, expected_action
                     FROM ops_scenarios_robustez WHERE expected_status = 'FAILED' ORDER BY batch_id""").collect()
for c in casos:
    print(c.batch_id, c.caso, run_pipeline(c.batch_id))

# COMMAND ----------

# Celda 6: datos de evaluación. El caso combinado (dos fallas a la vez) no tiene UNA respuesta correcta:
# se investiga aparte y se mira qué propone, sin nota.
eval_neutral = [{"inputs": {"batch_id": c.batch_id},
                 "expectations": {"root_cause": c.expected_root_cause, "action": c.expected_action}}
                for c in casos if c.expected_root_cause is not None]
combo = [c.batch_id for c in casos if c.expected_root_cause is None]
print(len(eval_neutral), "casos con nota |", "combinado:", combo)

# COMMAND ----------

import datetime as dt

import mlflow
from mlflow.genai.scorers import scorer


@scorer
def root_cause_correct(outputs, expectations):
    return outputs["root_cause"] == expectations["root_cause"]


@scorer
def action_correct(outputs, expectations):
    return outputs["action"] == expectations["action"]


@scorer
def used_runbooks(outputs):
    return "search_runbooks" in outputs["tools_called"]


def evaluar(nombre, exigir):
    store = []

    def predict(batch_id):
        out = investigate(batch_id, dry_run=True, exigir_runbook=exigir)
        store.append(out)
        return out
    r = mlflow.genai.evaluate(data=eval_neutral, predict_fn=predict,
                              scorers=[root_cause_correct, action_correct, used_runbooks])
    m = {k.split("/")[0]: round(v, 3) for k, v in r.metrics.items() if k.endswith("/mean")}
    filas = [(nombre, MODEL, k, float(v), len(eval_neutral), dt.datetime.utcnow()) for k, v in m.items()]
    spark.createDataFrame(filas, "system string, model string, metric string, value double, n int, ts timestamp") \
         .write.mode("append").saveAsTable("ops_eval_results")
    n = max(len(store), 1)
    m["avg_tokens"] = round(sum(o["prompt_tokens"] + o["completion_tokens"] for o in store) / n)
    return m, store

# COMMAND ----------

import os
os.environ["MLFLOW_GENAI_EVAL_MAX_WORKERS"] = "2"

antes, store_antes = evaluar("neutral_sin_refuerzo", exigir=False)
print("SIN refuerzo:", antes)

# COMMAND ----------

despues, store_despues = evaluar("neutral_con_refuerzo", exigir=True)
print("CON refuerzo:", despues)

# COMMAND ----------

# Celda 10: caso por caso (lo que display() mostraría) y el caso combinado.
esperado = {d["inputs"]["batch_id"]: d["expectations"] for d in eval_neutral}
nombre_caso = {c.batch_id: c.caso for c in casos}
detalle = []
for etiqueta, store in (("sin", store_antes), ("con", store_despues)):
    for o in store:
        e = esperado[o["batch_id"]]
        detalle.append({"refuerzo": etiqueta, "batch_id": o["batch_id"], "caso": nombre_caso[o["batch_id"]],
                        "esperado": f'{e["root_cause"]}/{e["action"]}', "agente": f'{o["root_cause"]}/{o["action"]}',
                        "ok": o["root_cause"] == e["root_cause"] and o["action"] == e["action"],
                        "herramientas": ",".join(o["tools_called"]),
                        "tokens": o["prompt_tokens"] + o["completion_tokens"], "segundos": o["duration_s"]})
for d in sorted(detalle, key=lambda d: (d["caso"], d["refuerzo"])):
    print(("OK   " if d["ok"] else "FALLA"), d["refuerzo"], d["caso"], d["esperado"], "->", d["agente"], "|", d["herramientas"])

combo_out = {}
for b in combo:
    for exigir in (False, True):
        o = investigate(b, dry_run=True, exigir_runbook=exigir)
        combo_out[f"{b} exigir={exigir}"] = {k: o[k] for k in ("root_cause", "action", "evidence", "tools_called")}
        print(b, "exigir_runbook =", exigir, "->", o["root_cause"], o["action"], "|", o["evidence"][:200])

# COMMAND ----------

# Celda 11: limpiar lo que los lotes R- escribieron (igual que 03c), para que 07a no los investigue en el Job.
for t in ["bronze_orders", "silver_orders", "silver_quarantine", "gold_daily_sales",
          "ops_pipeline_runs", "ops_dq_results"]:
    spark.sql(f"DELETE FROM {t} WHERE batch_id LIKE 'R-%'")
print("Limpieza hecha")

# COMMAND ----------

import json
dbutils.notebook.exit(json.dumps({"sin_refuerzo": antes, "con_refuerzo": despues,
                                  "detalle": detalle, "combo": combo_out}, default=str))
```

### Notebook `09_metrics`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT date(started_at)                               AS dia,
# MAGIC        count(*)                                       AS incidentes,
# MAGIC        round(avg(duration_s), 1)                      AS segundos_promedio,
# MAGIC        round(avg(steps), 1)                           AS herramientas_promedio,
# MAGIC        sum(prompt_tokens + completion_tokens)         AS tokens_totales,
# MAGIC        round(100 * avg(CASE WHEN outcome = 'PROPOSED' THEN 1 ELSE 0 END), 1) AS pct_con_propuesta
# MAGIC FROM ops_agent_audit
# MAGIC GROUP BY 1
# MAGIC ORDER BY 1

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT root_cause, status, count(*) AS cantidad
# MAGIC FROM ops_incident_proposals
# MAGIC GROUP BY root_cause, status
# MAGIC ORDER BY root_cause, status

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT root_cause, action, status,
# MAGIC        round((unix_timestamp(reviewed_at) - unix_timestamp(created_at)) / 60, 1) AS minutos_hasta_revision
# MAGIC FROM ops_incident_proposals
# MAGIC WHERE reviewed_at IS NOT NULL
# MAGIC ORDER BY created_at

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT ts, system, model, metric, round(value, 3) AS value, n
# MAGIC FROM ops_eval_results
# MAGIC WHERE metric IN ('root_cause_correct', 'action_correct')
# MAGIC ORDER BY ts DESC, system

# COMMAND ----------

import pandas as pd

# Completá con los precios OFICIALES por millón de tokens del modelo que usás (cambian con el tiempo).
# Si usás Free Edition el costo real es 0, pero calculá igual el "costo teórico": es el dato que interesa.
# Fuente: databricks.com/product/pricing/foundation-model-serving (consultada 2026-12-17), tabla "Pay Per Token":
# GPT-OSS-20B = 1.000 DBU por 1M tokens de entrada y 4.286 DBU por 1M de salida; 0,07 USD por DBU en la región base.
# (Llama 3.3 70B: 7.143 y 21.429 DBU). Revisá la página: los precios cambian.
USD_POR_DBU = 0.07
PRECIO_ENTRADA_USD_POR_M = 1.000 * USD_POR_DBU
PRECIO_SALIDA_USD_POR_M = 4.286 * USD_POR_DBU

df = spark.table("ops_agent_audit").toPandas()
print("Investigaciones registradas:", len(df))
print("Promedio de tokens de entrada:", round(df["prompt_tokens"].mean()) if len(df) else 0)
print("Promedio de tokens de salida :", round(df["completion_tokens"].mean()) if len(df) else 0)

if PRECIO_ENTRADA_USD_POR_M is None or PRECIO_SALIDA_USD_POR_M is None:
    print("Completá los dos precios para calcular el costo por incidente.")
elif len(df):
    costo = (df["prompt_tokens"] * PRECIO_ENTRADA_USD_POR_M +
             df["completion_tokens"] * PRECIO_SALIDA_USD_POR_M) / 1_000_000
    print("Costo promedio por incidente (USD):", round(costo.mean(), 5))
```


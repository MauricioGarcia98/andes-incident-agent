# Comparación: guía probada (`PASO_A_PASO_v1.md`) vs. extensión "Fuentes reales" (Fases 11–16)

**Fecha:** 2026-12-17
**Documentos comparados:**

| Documento | Qué cubre | Estado |
|---|---|---|
| `PASO_A_PASO_v1.md` | Fases 0 a 10 (la v2, probada celda por celda en Free Edition) | **Probado** |
| `docs/original/Proyecto_DE3_Fuentes_Reales.md` | Fases 11 a 16: pasar de CSV a una base Postgres (Neon) y una API propia | **No probado en Databricks**. Su autor dice que probó la base, la API y el recolector fuera de Databricks |

La extensión dice: *"Hacé primero las fases 0 a 10 de la guía v2"*. Pero esas fases **cambiaron** al probarlas, así que esta comparación responde dos preguntas:

1. **¿La extensión encaja con lo que realmente construiste?** Se apoya en `05_tools`, `06_agent`, `04_runbooks`, `ops_scenarios` y `08_eval`, y esos notebooks ya no son exactamente los de la v2.
2. **¿Lo que la extensión afirma sobre Databricks es cierto en tu workspace?** Para la afirmación más importante, la de la red, hice una medición real.

No ejecuté ninguna fase de la extensión. Lo único que corrí fueron 2 tareas serverless de prueba de red (23 s y 13 s, 0 tokens de modelo). Borré los notebooks de prueba después.

---

## Resumen en 6 líneas

1. **La decisión central de la extensión (F2) no se cumple en tu workspace.** Supone que Free Edition no deja salir a internet. Lo medí: desde serverless salen HTTPS (puerto 443) y TCP al puerto 5432, que es el de Postgres, y Neon responde. El "modo puente" deja de ser obligatorio: el recolector puede correr en un notebook.
2. **Hay un bug que rompe la Fase 15 tal como está escrita.** Agrega dos herramientas a `TOOLS`, pero no las agrega al diccionario `funcs` de `investigate`. El modelo las va a pedir y va a recibir `Herramienta desconocida`.
3. **Repite el error que encontramos en la Fase 8b.** Los ids de lote (`F3-auth`, `F5-delete`…) **dicen la respuesta**, y así la evaluación mide si el modelo lee el nombre, no si diagnostica.
4. **Confía solo en reglas del prompt** (1b y 1c) para que el agente use las herramientas nuevas. En la prueba, el modelo ignoró una regla así 27 de 28 veces. Lo que funcionó fue hacerla cumplir desde el código.
5. **Dos fallas de las seis probablemente no se puedan observar como están diseñadas:** `source_schema_change` (no hay control de calidad en el camino nuevo) y `hard_delete` (el agente no lo ve si no corrés antes la reconciliación). Son inferencias leyendo el código; **no probado**.
6. **Lo demás encaja:** el esquema de `ops_scenarios` (4 columnas), los runbooks (9 + 6 = 15), `ROOT_CAUSES`/`ACTIONS` en la celda 2 de `05_tools`, `LANDING`, la lectura de `/Volumes` con `open()` y el validador de SQL por plan, que lee `ALLOWED_TABLES` al momento de ejecutarse.

---

## 1. Lo que medí hoy: la red saliente desde serverless

**Qué dice la extensión (F2):** *"En Free Edition, lo más probable es que un notebook no pueda conectarse a tu Postgres externo ni a tu API."* Por eso propone construir todo con un "modo puente" (un script en tu PC) y dejar el modo directo para el trial de 14 días.

**Qué hice:** un notebook mínimo, lanzado como tarea serverless igual que en el resto de la prueba, que intenta conectarse a varios destinos.

| Destino | Resultado |
|---|---|
| `https://pypi.org/simple/` (control: ya sabíamos que anda) | OK 200 |
| `https://example.com/` | OK 200 |
| `https://api.github.com/` | OK 200 |
| `https://neon.tech/` y `https://console.neon.tech/` | OK 200 |
| `https://render.com/` (un hosting gratuito de los que nombra la guía) | OK 200 |
| `https://httpbin.org/get` | OK 200 |
| TCP a `portquiz.net:5432` (el puerto de Postgres) | OK (0,1 s) |
| TCP a `portquiz.net:8080` | OK |

Además medí esto:
- `requests` 2.31.0 **ya viene instalado**.
- `psycopg` no viene, pero `pip` funciona, porque PyPI es accesible.
- La API de secretos responde (0 scopes, sin error).
- La API de conexiones de Unity Catalog responde (0 conexiones, sin error).

**Qué significa:**
- En **tu** workspace, hoy, el notebook **sí** puede llamar a tu API y abrir una conexión a Neon.
- El "modo directo" en Python (`requests` para la API, `psycopg` para la base) es posible **en Free Edition**, sin gastar el trial.
- El `collector.py` de la extensión ya fue pensado para correr también dentro de un notebook (lo dice la Fase 13.2).

**Lo que esto NO prueba (NO PROBADO):**
- **Lakehouse Federation.** No ejecuté `CREATE CONNECTION`: crearía un objeto fuera del esquema permitido. La extensión dice que en Free Edition faltan permisos de metastore, y es probable.
- **`spark.read.format("jdbc")` en serverless.** Serverless no expone la JVM (lo confirmé: `spark._jvm` da error). No sé si el driver de Postgres está disponible.
- **Por qué hay salida.** Puede ser una política de la plataforma o algo propio de tu cuenta (la guía menciona la verificación con LinkedIn). No lo puedo distinguir desde acá. Puede cambiar en el futuro, así que vale la regla de oro de la extensión: si una llamada a la red falla, primero sospechá de la red.

**Cómo cambia el plan:** el orden de la F2 se puede invertir.
1. Construí en **modo directo dentro de Databricks**: la Fase 13 sale más corta, sin subir JSON a mano.
2. Dejá el modo puente como **alternativa documentada**, por si la red se cierra.
3. El trial queda solo para la federación, si la querés mostrar.

---

## 2. Comparación fase por fase

| Fase de la extensión | De qué depende en la guía probada | ¿Encaja? | Qué hay que ajustar |
|---|---|---|---|
| F2 Red | — | **No** (medido) | Ver sección 1 |
| 11 Postgres en Neon | Nada de Databricks | Sí | Nada. Corre en tu PC o, ahora, también desde un notebook (`%pip install psycopg[binary]`) |
| 12 API FastAPI | Nada de Databricks | Sí | Nada |
| 13.2 Recolector | `LANDING` (`00_config`) | Sí | Puede correr en un notebook. `requests` ya está instalado |
| 13.4 `11_ingest_api` | `%run ./00_config`, `LANDING`, `open()` sobre `/Volumes` | Sí | `open()` sobre volúmenes ya se usa en `02_generator` y anda. El `00_config` probado instala `openai`/`httpx`/`mlflow` y reinicia Python la primera vez: es normal que la primera celda tarde |
| 13.5 Federación / JDBC | — | NO PROBADO | Ver sección 1 |
| 14 Watermark + MERGE | Nada de lo probado | Sí (no probado) | `MERGE` de Delta no se probó en esta guía; es estándar. Ver el detalle 4.6 |
| 15.2 Listas cerradas | Celda 2 de `05_tools` | **Sí** | `ROOT_CAUSES`/`ACTIONS` están en la celda 2 y `TOOLS` se arma después, así que el `enum` de `propose_fix` toma las listas nuevas. El validador de SQL lee `ALLOWED_TABLES` en cada llamada (`notebooks/05_tools.py:76`). Falta actualizar la **descripción** de `run_readonly_sql` (ver 3.4) |
| 15.3 Herramientas nuevas | `rows_to_list`, `fn`, `BATCH`, `TOOLS` (`05_tools`) y `funcs` (`06_agent`) | **No** | **Bug 3.1** |
| 15.4 Runbooks | `RUNBOOKS` y su esquema de 5 columnas (`04_runbooks`) | **Sí** | Queda `9 + 6 = 15`, como dice la guía. Hay que volver a correr `%run ./05_tools`, porque el índice de runbooks se guarda en `_RB_CACHE` |
| 15.5 Reglas del agente | `SYSTEM` de `06_agent` | Parcial | El `SYSTEM` probado tiene 6 reglas y el refuerzo `exigir_runbook=True`. Las reglas 1b y 1c solo en el prompt probablemente no alcanzan (ver 3.3) |
| 15.6 Investigar los 6 lotes | `investigate(bid, dry_run=True)` y su diccionario de salida | Sí | La firma y las claves (`root_cause`, `action`, `evidence`) coinciden con la versión probada |
| 15.7 Evaluación | `ops_scenarios` (4 columnas) y `08_eval` | Sí, con cuidado | Ids que revelan la respuesta (3.2). `02_generator` escribe `ops_scenarios` con `overwrite`: si lo volvés a correr, **borra** los casos `F`. Costo: ver sección 5 |
| 16 Reconciliación y contrato | Nada de lo probado | Sí (no probado) | Ver 4.2 sobre cómo se conecta con el agente |
| F17 Preguntas de entrevista | D3 de la guía | Numeración | La extensión dice "sumá a las 12" y numera 13–22. La guía probada ya tiene **14** (agregué la 13 y la 14): numerá 15–24 |
| F18 Costos | — | Una fila | "Free Edition: salida a internet restringida" no se cumple hoy en tu workspace (sección 1) |
| Job (Fase 10, probado) | `andes_incident_agent`: 3 tareas | **No lo toca** | Ver 4.1 |

---

## 3. Problemas que hay que corregir antes de seguir la extensión

### 3.1 Las herramientas nuevas no se pueden ejecutar (bug seguro, verificado en el código)

**Qué dice la extensión (15.3):** definí `tool_get_ingestion_history` y `tool_get_source_state`, y después `TOOLS = TOOLS + TOOLS_SRC`.

**Qué pasa:**
- `TOOLS` solo le **describe** las herramientas al modelo.
- Quien las **ejecuta** es el diccionario `funcs` dentro de `investigate` (`notebooks/06_agent.py:40-46`). Tiene solo las 5 originales.
- Cuando el modelo pida `get_ingestion_history`, el bucle devuelve `{"error": "Herramienta desconocida: get_ingestion_history"}` (`notebooks/06_agent.py:93`).
- El agente no ve nunca los datos de la extracción, y las 4 fallas que se diagnostican con esos datos (`source_down`, `rate_limited`, `auth_expired`, `partial_page`) quedan sin evidencia.

**Arreglo:** en `06_agent`, agregar las dos entradas al diccionario.

```python
    funcs = {
        "get_run_history": tool_get_run_history,
        "get_dq_results": tool_get_dq_results,
        "run_readonly_sql": tool_run_readonly_sql,
        "search_runbooks": tool_search_runbooks,
        "get_ingestion_history": tool_get_ingestion_history,   # Fase 15
        "get_source_state": tool_get_source_state,             # Fase 15
        "propose_fix": lambda **kw: tool_propose_fix(dry_run=dry_run, **kw),
    }
```

**Cómo lo vas a notar si no lo arreglás:**
- En la traza de MLflow aparece la herramienta pedida y la respuesta con `error`.
- El agente termina proponiendo `unknown` / `ESCALATE_TO_HUMAN`, o adivina por el nombre del lote (3.2).

> ✅ **Aplicado en la v2, Fase 16:** `funcs` incluye las herramientas nuevas, y un `assert` compara `TOOLS` con `funcs`. Al hacerlo apareció un segundo bloqueo, que no estaba en esta lista: `propose_fix` rechazaba los lotes que no estuvieran en `ops_pipeline_runs`, así que **ningún** lote de fuente podía recibir propuesta.

### 3.2 Los ids de lote dicen la respuesta (la misma trampa de la Fase 8b)

**Qué dice la extensión (15.6 y 15.7):** lotes `F1-down`, `F2-rate`, `F3-auth`, `F4-partial`, `F5-delete`, `F6-schema`.

**Qué aprendimos probando:**
- En la Fase 8 original los ids también llevaban la falla (`B-...-sch`, `B-...-dup`). No había forma de saber si el agente diagnosticaba o leía el nombre.
- En la Fase 8b armé lotes con ids neutros (`R-...`) y medí: el agente rindió igual, y recién ahí la afirmación "diagnostica" quedó respaldada.
- Con `F3-auth` un modelo puede acertar `auth_expired` **sin llamar a ninguna herramienta**. Con el bug 3.1, eso es justo lo que pasaría: la evaluación saldría bien con el agente roto.

**Arreglo:** usá ids neutros (por ejemplo `S-20261220-01` … `-06`) y guardá la correspondencia lote → falla solo en `ops_scenarios`, que el agente no puede leer porque no está en `ALLOWED_TABLES`.

### 3.3 Las reglas nuevas solo en el prompt probablemente se ignoren (riesgo medido en un caso parecido)

**Qué dice la extensión (15.5):** agregá las reglas 1b ("consultá también `get_ingestion_history`") y 1c al `SYSTEM`.

**Qué aprendimos probando:**
- La regla 3 ("Consultá `search_runbooks` antes de proponer") se cumplió **1 de 28** veces con `gpt-oss-20b` (Fase 8).
- Con 5 líneas de código que rechazan `propose_fix` si no se consultó el runbook (`exigir_runbook=True`), pasó a **29 de 29** (Fase 8c).
- Costo: el doble de tokens por investigación (~3,5 mil → ~7,4 mil).

**Arreglo sugerido:** igual que el refuerzo de runbooks. Si `ops_ingestion_runs` tiene filas para el lote y el agente no llamó a `get_ingestion_history`, se rechaza `propose_fix` con un mensaje que le diga qué falta. Medilo primero **sin** refuerzo y después **con** refuerzo, como en 8b: da la misma narrativa de antes/después para el README.

### 3.4 El agente no sabe que existen las tablas nuevas para SQL (seguro, de bajo impacto)

- La extensión agrega tablas a `ALLOWED_TABLES`, pero la **descripción** de `run_readonly_sql` tiene la lista escrita a mano (`notebooks/05_tools.py:167`).
- El modelo solo ve la descripción, así que no va a saber que puede consultar `ops_ingestion_runs`.

**Arreglo:** armar la descripción a partir del conjunto: `"Tablas: " + ", ".join(sorted(ALLOWED_TABLES))`.

**Detalle relacionado:**
- El runbook RB-15 dice que el síntoma "aparece en `bronze_raw_api`", pero esa tabla **no** está en `ALLOWED_TABLES`: el agente no puede mirar ahí.
- O se agrega a la lista, o se cambia el síntoma.

### 3.5 La reconciliación compara contra el total de UN lote (encontrado al hacer la Fase 15)

- `reconciliar(batch_id, total_fuente)` recibe `total_fuente` de `orders_meta.json`, es decir, el `total` que informó la API **para ese pedido**. Ese pedido es `updated_since = watermark`: en carga incremental, solo lo que cambió.
- Lo compara con **todo** Silver vigente. Resultado medido: lote `INC-005` = 140 filas, lago = 1305 vigentes → **+1165**, "borrado físico" falso en cada corrida.
- Aun en carga completa, ese `total` incluye las bajas lógicas y el lago cuenta solo vigentes. Con esta fuente sería 1305 − 1320 = **−15**.

**Arreglo (aplicado en la v2):** pedir los totales a `/counts` en el momento de reconciliar, y comparar vigentes contra vigentes (`orders_total − orders_deleted`).

---

> 📏 **Medido en la v2, Fase 16 (3.3):** el pronóstico no se cumplió. Sin refuerzo, el agente consultó la extracción 17 de 18 veces y acertó 17/18. Con refuerzo en código, la primera versión bajó a 7/12: los rechazos agotaban los pasos. Corregida, dio 5/6. Quedó apagado por defecto. Ver `PASO_A_PASO_v2.md`, Fase 16.

## 4. Huecos de diseño (inferidos leyendo el código; NO PROBADO)

### 4.1 El Job probado no investiga fallas de ingesta

- `07a_investigate_pending` busca lotes en `ops_pipeline_runs` con estado `FAILED`/`DQ_FAILED` y sin propuesta (`notebooks/07a_investigate_pending.py:18-20`).
- Las fallas de la extensión quedan en **otra** tabla, `ops_ingestion_runs`. Además, `run_incremental` devuelve `SKIPPED_BY_INGESTION` sin escribir en `ops_pipeline_runs`.
- Resultado: el Job de la Fase 10 **nunca** va a investigar un `SOURCE_DOWN` por su cuenta. Solo funciona el bucle manual de la 15.6.

**Arreglo:**
- Sumar a la consulta de `07a` los lotes con `estado <> 'SUCCESS'` en `ops_ingestion_runs`, y los `EXTRA_EN_LAGO`/`FALTAN_EN_LAGO` de `ops_reconciliation`.
- Agregar al Job una tarea de ingesta antes de `run_pipeline_batches`.

### 4.2 `hard_delete`: el agente no ve nada si no corriste antes la reconciliación

- Un borrado físico no deja **ningún** rastro en `ops_ingestion_runs`: la ingesta sale `SUCCESS`.
- La única señal es la fila de `ops_reconciliation` (Fase 16). Pero la extensión investiga los 6 lotes en la **Fase 15**, antes de construir la reconciliación.
- Si seguís el orden de la guía, `F5-delete` no tiene evidencia y solo se acierta adivinando por el nombre del lote (3.2).

**Arreglo:** construí la reconciliación (16.1) antes de evaluar la 15.6, o mové `hard_delete` a la evaluación de la Fase 16.

### 4.3 `source_schema_change` probablemente no dispare ningún control

**Qué dice la extensión:** cambiás `amount` a `varchar(20)` en Postgres, y "el control `bad_type_rate` falla".

**Por qué dudo:**
1. **Ningún control mira el camino nuevo.** Los controles de calidad viven en `03_pipeline` y miran `bronze_orders`, que es el camino del CSV. El camino nuevo (`bronze_orders_from_api` → `merge_silver_orders`) no corre ningún control.
2. **El valor convierte bien.** Un `varchar` con `"123.45"` se convierte sin problema con `cast("decimal(12,2)")`. El lote probablemente pase limpio.

**Arreglo sugerido:**
- Hacer que la falla sea visible, por ejemplo cambiando el tipo **y** metiendo algunos valores no numéricos.
- Agregar al camino nuevo un control que compare el esquema crudo contra el contrato de datos de la Fase 16.

Esto hay que comprobarlo corriéndolo.

> ✅ **Comprobado en la v2, Fase 15 (2026-12-18):** la sospecha era correcta, y es peor de lo que parecía.
> - Con `amount` como `varchar(20)`, Spark lee el campo como `string`.
> - El cast a `decimal(12,2)` dio **0 nulos en 144 filas**.
> - Hasta la escritura con `mergeSchema` en una tabla con `amount double` **pasó**: Delta convirtió el texto en silencio.
> - **Ningún control se entera.**
>
> Se resolvió con `verificar_contrato()`, que compara el JSON crudo contra el contrato **antes** de Bronze. Esa corrida quedó en `BLOCKED_BY_CONTROL`. Ver `PASO_A_PASO_v2.md`, Fase 15.

### 4.4 `rate_limited` y su evidencia

- El recolector guarda **un** `http_status` final. En el caso de rate limit termina en 200 (`SUCCESS ... reintentos=3 http=200`, según la tabla de la 13.3).
- Pero el runbook RB-11 y la regla 1c dicen "http_status 429 pero la ingesta terminó en SUCCESS". El 429 no queda guardado en ningún lado: el agente solo ve `reintentos ≥ 3` y que tardó.
- Probablemente lo diagnostique igual, pero la regla describe una evidencia que no existe.

**Arreglo:**
- Guardar en el resumen los códigos de los intentos fallidos (por ejemplo `codigos_reintento: [429, 429, 429]`).
- Alternativa: reescribir la regla y el runbook con la evidencia real.

### 4.5 `dt.datetime.utcnow()`

- Aparece en `log_ingestion`, `set_watermark` y `reconciliar`.
- En la prueba ya vimos que imprime `DeprecationWarning` (en `07a`, dentro del Job). No rompe nada, pero ensucia las salidas.
- Si querés evitarlo: `dt.datetime.now(dt.timezone.utc)`, que es lo que la propia extensión recomienda en la Fase 11.

### 4.6 Detalles menores del código de la extensión

- `12_incremental`, celda 4: usa `Window` y lo importa recién en la celda 5. Funciona, porque la función se llama después, pero la propia guía dice que va "en la celda de importaciones". Mejor ponelo en la celda 4.
- `11_ingest_api`: arma el `DELETE` con f-string (`WHERE batch_id = '{batch_id}'`). La guía probada usa parámetros (`:b`) en el pipeline. Para mantener el criterio de seguridad, usá `spark.sql("DELETE ... WHERE batch_id = :b", {"b": batch_id})`.

---

## 5. Costo si seguís la extensión (estimado con lo medido)

| Paso | Estimación | Base de la estimación |
|---|---|---|
| 15.6: 6 investigaciones | ~45 mil tokens | ~7,4 mil por investigación con el refuerzo (Fase 8c) |
| 15.7: volver a correr la Fase 8 con 34 casos (28 + 6), agente reforzado, `COMPARAR_MODELOS=no` | ~260 mil tokens y ~20 min | 34 × ~7,4 mil, más la repetición de validación del primer caso. La 8c tardó 963 s con 28 casos |
| Ídem, con `COMPARAR_MODELOS=si` | ~420 mil tokens | Más 10 casos con gpt-oss (~7,4 mil c/u) y 10 con Llama (~8,8 mil c/u) |
| Ídem, con `PASO=2` y sin comparación | ~130 mil tokens | La mitad de los casos |

En la prueba nunca apareció el límite diario: solo el límite por segundo (429), que el cliente reintenta solo. Para iterar, recomiendo `PASO=2` y `COMPARAR_MODELOS=no`, y la corrida completa una sola vez al final.

---

## 6. Lecciones de la guía probada que la extensión debería heredar

| Lección (fase donde apareció) | Cómo aplica a la extensión |
|---|---|
| Ids neutros para evaluar (8b) | Lotes `F` con nombres neutros (3.2) |
| Las reglas del prompt no alcanzan; reforzar en código (8 → 8c) | Reglas 1b y 1c (3.3) |
| Un juez que falla en silencio da SUCCESS sin medir (8) | Si agregás un juez para las fallas nuevas, usá `model="databricks:/databricks-gpt-oss-20b"` y revisá que las métricas no salgan vacías |
| Medir varias corridas, no una (LLM no determinista) | Con 6 casos, un acierto o un error es 17 puntos. Corré la 15.6 al menos 2 o 3 veces y anotá el rango |
| El reintento automático de serverless repite tareas (10) | Si sumás la ingesta al Job, desactivale el reintento (`disable_auto_optimization=True`): un reintento automático contra una fuente caída es justo lo que el runbook RB-10 pide evitar |
| La lista blanca de SQL se valida sobre el plan (5) | Ya cubre las tablas nuevas, solo hay que actualizar la descripción (3.4) |
| Probar con datos que no viste (3c) | El mutador de la Fase 11 ya varía la fuente; usá otra semilla para la evaluación final |

---

## 7. Recomendación de orden si vas a hacer la extensión

1. Fases 11 y 12 como están (Postgres y API).
2. Fase 13 en **modo directo** desde un notebook. Antes, una celda de prueba de red contra **tu** API y **tu** Neon, porque la medición de hoy usó otros destinos.
3. Fase 14 tal cual, más el detalle 4.6.
4. **Fase 16.1 (reconciliación) antes que la 15**, para que `hard_delete` tenga evidencia.
5. Fase 15 con los arreglos 3.1, 3.4, 4.3 y 4.4, ids neutros (3.2) y medición sin refuerzo → con refuerzo (3.3).
6. Ajustar `07a` y el Job (4.1).
7. Evaluación final con `PASO` completo, una vez.

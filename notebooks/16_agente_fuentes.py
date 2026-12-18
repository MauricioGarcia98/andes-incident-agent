# Databricks notebook source
# MAGIC %run ./15_reconciliacion

# COMMAND ----------

# MAGIC %run ./06_agent

# COMMAND ----------

# Ampliar las listas cerradas. Se modifican EN EL LUGAR (extend/update): los esquemas de TOOLS
# apuntan a estas mismas listas, así que el modelo ve las opciones nuevas sin rehacer nada.
ROOT_CAUSES[:] = [c for c in ROOT_CAUSES if c != "unknown"] + [
    "source_down", "rate_limited", "auth_expired", "partial_page", "hard_delete", "source_schema_change", "unknown"]
ACTIONS.extend(a for a in ["RETRY_INGESTION", "REDUCE_INGESTION_RATE", "ROTATE_CREDENTIALS", "RECONCILE_DELETES"]
               if a not in ACTIONS)
ALLOWED_TABLES.update({"bronze_orders_src", "silver_orders_src", "ops_ingestion_runs",
                       "ops_source_watermarks", "ops_reconciliation"})

# Tablas donde puede aparecer un lote: la v1 solo miraba ops_pipeline_runs.
TABLAS_DE_LOTES = ["ops_pipeline_runs", "ops_ingestion_runs", "ops_reconciliation"]

# COMMAND ----------

# Las dos herramientas nuevas. Las dos reciben el LOTE: así la respuesta no cambia con el tiempo.
def tool_get_ingestion_history(batch_id: str):
    """Cómo salió la EXTRACCIÓN desde las fuentes para este lote."""
    df = spark.sql(
        "SELECT fuente, estado, filas, paginas, reintentos, http_status, codigos_http, error_message, segundos "
        "FROM ops_ingestion_runs WHERE batch_id = :b ORDER BY fuente", {"b": batch_id})
    return {"batch_id": batch_id, "ingestas": rows_to_list(df)}


def tool_get_source_state(batch_id: str):
    """Reconciliación de este lote contra la fuente y watermark actual de la fuente."""
    rec = spark.sql(
        "SELECT fuente, total_fuente, total_lago, diferencia, estado, detalle "
        "FROM ops_reconciliation WHERE batch_id = :b ORDER BY verificado_en", {"b": batch_id})
    wm = spark.sql("SELECT fuente, watermark, batch_id AS lote_que_lo_movio FROM ops_source_watermarks")
    return {"batch_id": batch_id, "reconciliaciones": rows_to_list(rec), "watermarks": rows_to_list(wm)}


def _descripcion_sql():
    """La descripción de run_readonly_sql sale del conjunto permitido: no se puede desincronizar."""
    return ("Ejecuta un SELECT de solo lectura (máximo 50 filas). Tablas: "
            + ", ".join(sorted(ALLOWED_TABLES)) + ". Todas tienen columna batch_id salvo ops_source_watermarks.")


TOOLS[:] = [t for t in TOOLS if t["function"]["name"] not in ("get_ingestion_history", "get_source_state")]
for t in TOOLS:
    if t["function"]["name"] == "run_readonly_sql":
        t["function"]["description"] = _descripcion_sql()
TOOLS[2:2] = [
    fn("get_ingestion_history",
       "Devuelve cómo salió la extracción desde las fuentes externas (API, base de datos) para un lote: "
       "estado (SUCCESS, INCOMPLETE, SOURCE_DOWN), filas, páginas, reintentos, último código HTTP, "
       "todos los códigos HTTP recibidos (codigos_http) y el mensaje de error.",
       BATCH, ["batch_id"]),
    fn("get_source_state",
       "Devuelve la reconciliación del lote contra los totales de la fuente (pedidos vigentes en la fuente "
       "vs. en el lago) y el watermark actual de cada fuente.",
       BATCH, ["batch_id"]),
]

# COMMAND ----------

SYSTEM_V1 = SYSTEM
SYSTEM = SYSTEM_V1.replace(
    "2. Usá run_readonly_sql",
    """1b. Si el lote viene de una fuente externa (API o base de datos), consultá también get_ingestion_history y
    get_source_state: ahí están la extracción y la reconciliación con la fuente.
1c. Distinguí con cuidado estos casos, que se parecen:
    - estado SOURCE_DOWN con códigos 500/502/503/504 y reintentos agotados -> la fuente está caída (source_down).
    - estado SUCCESS pero con códigos 429 entre los intentos -> nos están limitando (rate_limited).
    - estado SOURCE_DOWN con código 401/403 y cero reintentos -> la credencial venció (auth_expired);
      la fuente está sana: NO corresponde reintentar.
    - estado INCOMPLETE con totales que no coinciden -> extracción parcial (partial_page).
    - reconciliación con el lago con MÁS pedidos vigentes que la fuente -> borrado físico (hard_delete).
    - controles contrato_* en FAIL en get_dq_results -> la fuente cambió el esquema (source_schema_change).
2. Usá run_readonly_sql""")
assert SYSTEM != SYSTEM_V1, "no se encontró el punto de inserción en el SYSTEM de la v1"

# COMMAND ----------

def tool_propose_fix(batch_id, root_cause, confidence, evidence, action, risk, dry_run=False):
    """Igual que la v1, salvo una línea: el lote puede existir en cualquiera de TABLAS_DE_LOTES
    (la v1 lo buscaba solo en ops_pipeline_runs y rechazaba todo lote que viniera de una fuente)."""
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

    if not lote_existe(batch_id):
        return {"error": f"El lote {batch_id} no existe en {TABLAS_DE_LOTES}."}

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
                "PENDING_APPROVAL", dt.datetime.now(dt.timezone.utc), None, None, None)]
        spark.createDataFrame(row, schema).write.mode("append").saveAsTable("ops_incident_proposals")
    return {"proposal_id": pid, "status": "PENDING_APPROVAL", "dry_run": dry_run,
            "batch_id": batch_id, "root_cause": root_cause, "action": action,
            "confidence": confidence, "evidence": evidence, "risk": risk}


def lote_existe(batch_id):
    return any(spark.sql(f"SELECT 1 FROM {t} WHERE batch_id = :b LIMIT 1", {"b": batch_id}).first()
               for t in TABLAS_DE_LOTES)

# COMMAND ----------

def _faltantes(batch_id, tools_called, exigir_runbook, exigir_fuentes):
    """Refuerzos en código: qué herramientas tendría que haber consultado el agente antes de proponer.
    Devuelve UN solo mensaje con TODO lo que falta (la primera versión pedía de a una y agotaba los pasos)."""
    faltan = []
    if exigir_fuentes:
        hay_ingesta = spark.sql("SELECT 1 FROM ops_ingestion_runs WHERE batch_id = :b LIMIT 1",
                                {"b": batch_id}).first()
        if hay_ingesta:
            faltan += [t for t in ("get_ingestion_history", "get_source_state") if t not in tools_called]
    if exigir_runbook and "search_runbooks" not in tools_called:
        faltan.append("search_runbooks")
    if not faltan:
        return None
    return (f"Antes de proponer te falta consultar: {', '.join(faltan)}. Llamalas (podés pedir varias a la vez) "
            "y después volvé a llamar a propose_fix.")


def _nombre_limpio(nombre):
    """gpt-oss a veces filtra su formato interno en el nombre: 'get_dq_results<|channel|>commentary'.
    Nos quedamos con lo anterior a '<|'. Medido en la Fase 16: pasó en 5 de 23 investigaciones."""
    return (nombre or "").split("<|")[0].strip()


@mlflow.trace
def investigate(batch_id: str, max_steps: int = 10, dry_run: bool = False, model: str = None,
                exigir_runbook: bool = True, exigir_fuentes: bool = False) -> dict:
    """El bucle de la v1 con tres cambios: `funcs` incluye las herramientas nuevas (en la extensión faltaban:
    bug 3.1), los refuerzos se juntan en _faltantes() y los nombres rotos se limpian con _nombre_limpio()."""
    model = model or MODEL
    funcs = {
        "get_run_history": tool_get_run_history,
        "get_dq_results": tool_get_dq_results,
        "get_ingestion_history": tool_get_ingestion_history,
        "get_source_state": tool_get_source_state,
        "run_readonly_sql": tool_run_readonly_sql,
        "search_runbooks": tool_search_runbooks,
        "propose_fix": lambda **kw: tool_propose_fix(dry_run=dry_run, **kw),
    }
    faltan_en_funcs = {t["function"]["name"] for t in TOOLS} - set(funcs)
    assert not faltan_en_funcs, f"herramientas descritas al modelo pero sin función: {faltan_en_funcs}"

    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Investigá el lote {batch_id} y proponé una solución."},
    ]
    tools_called, proposal, nudged, rechazos, nombres_rotos = [], None, False, 0, 0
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

        if not msg.tool_calls:
            if proposal or nudged:
                break
            nudged = True
            messages.append({"role": "assistant", "content": _text(msg.content) or "(sin respuesta)"})
            messages.append({"role": "user",
                             "content": "Todavía no registraste la propuesta. Terminá llamando a propose_fix."})
            continue

        messages.append({
            "role": "assistant",
            "content": _text(msg.content),
            "tool_calls": [{"id": c.id, "type": "function",
                            "function": {"name": _nombre_limpio(c.function.name), "arguments": c.function.arguments}}
                           for c in msg.tool_calls],
        })
        for call in msg.tool_calls:
            name = _nombre_limpio(call.function.name)
            if name != call.function.name:
                nombres_rotos += 1
            tools_called.append(name)
            try:
                args = json.loads(call.function.arguments or "{}")
                falta = (_faltantes(batch_id, tools_called, exigir_runbook, exigir_fuentes)
                         if name == "propose_fix" else None)
                if falta:
                    rechazos += 1
                    result = {"error": falta}
                else:
                    result = funcs[name](**args) if name in funcs else {"error": f"Herramienta desconocida: {name}"}
            except Exception as e:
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
        row = [(str(uuid.uuid4())[:8], batch_id, dt.datetime.now(dt.timezone.utc), duration, len(tools_called),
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
        "rechazos": rechazos,
        "nombres_rotos": nombres_rotos,
        "prompt_tokens": p_tok,
        "completion_tokens": c_tok,
        "duration_s": round(duration, 2),
        "outcome": outcome,
    }

# COMMAND ----------

# Los seis runbooks nuevos. `symptoms` se escribe como lo ve quien mira los registros (con los nombres reales
# de columnas y estados de ESTA implementación, no los de la extensión).
RUNBOOKS_SRC = [
    ("RB-10", "La fuente no responde",
     "ops_ingestion_runs con estado SOURCE_DOWN y códigos HTTP 500, 502, 503 o 504 en codigos_http. Hubo varios "
     "reintentos y ninguno funcionó. No se cargó ninguna fila de ese lote.",
     "1) Verificar el estado del servicio de la fuente. 2) No cargar nada. 3) Reintentar la extracción más tarde; "
     "si persiste, avisar al dueño de la fuente.",
     "RETRY_INGESTION"),
    ("RB-11", "La fuente nos está limitando (rate limit)",
     "La ingesta terminó con estado SUCCESS pero codigos_http muestra respuestas 429 antes del 200, con reintentos. "
     "La corrida tardó bastante más de lo habitual.",
     "1) Bajar el tamaño de página o la frecuencia. 2) Respetar el encabezado Retry-After. "
     "3) Si hace falta más volumen, pedir a la fuente un límite mayor.",
     "REDUCE_INGESTION_RATE"),
    ("RB-12", "Credencial vencida o inválida",
     "ops_ingestion_runs con estado SOURCE_DOWN y código HTTP 401 o 403, con cero reintentos porque el error no "
     "es reintentable. La fuente está disponible.",
     "1) No reintentar: no se arregla solo. 2) Rotar el token o la contraseña en el gestor de secretos. "
     "3) Volver a ejecutar la extracción después de rotarla.",
     "ROTATE_CREDENTIALS"),
    ("RB-13", "Extracción incompleta (paginación)",
     "ops_ingestion_runs con estado INCOMPLETE. El mensaje de error compara el total informado por la fuente con "
     "la cantidad de filas recibidas y no coinciden.",
     "1) No cargar un lote incompleto. 2) Reintentar la extracción completa. 3) Si se repite, revisar la "
     "paginación y el orden de la consulta en la fuente.",
     "RETRY_INGESTION"),
    ("RB-14", "Filas borradas físicamente en la fuente",
     "La reconciliación (ops_reconciliation) da EXTRA_EN_LAGO: el lago tiene MÁS pedidos vigentes que la fuente. "
     "La ingesta terminó en SUCCESS y no hay controles en FAIL. La ingesta incremental no puede ver borrados físicos.",
     "1) No borrar nada por cuenta propia. 2) Obtener la lista completa de claves vigentes en la fuente y marcar "
     "en el lago las que ya no existen. 3) Pedir a la fuente que use borrado lógico.",
     "RECONCILE_DELETES"),
    ("RB-15", "Cambio de tipo o de esquema en la base de origen",
     "Controles del contrato de datos (check_name contrato_...) en FAIL en ops_dq_results: un campo llegó con otro "
     "tipo o aparecieron campos nuevos. La extracción fue exitosa pero el lote no se cargó.",
     "1) Comparar el esquema recibido con el contrato de datos. 2) No forzar conversiones silenciosas. "
     "3) Confirmar el cambio con el dueño de la fuente y pedir que reenvíe con el esquema acordado.",
     "REQUEST_SOURCE_RESEND"),
]


def cargar_runbooks_fuentes():
    """Deja en ops_runbooks los 9 de la v1 más estos 6 (idempotente) y fuerza a rearmar el índice de búsqueda."""
    v1 = [tuple(r) for r in spark.table("ops_runbooks").where("runbook_id < 'RB-10'")
          .select("runbook_id", "title", "symptoms", "steps", "safe_action").collect()]
    schema = "runbook_id string, title string, symptoms string, steps string, safe_action string"
    # v3 (Fase 22a): INSERT OVERWRITE en vez de reemplazar la tabla. Reemplazarla exige ser DUEÑO;
    # sobrescribir el contenido alcanza con permiso de escritura (MODIFY), que es lo que tiene el job.
    spark.createDataFrame(v1 + RUNBOOKS_SRC, schema).write.insertInto("ops_runbooks", overwrite=True)
    _RB_CACHE.clear()
    return spark.table("ops_runbooks").count()

# COMMAND ----------

def lotes_pendientes():
    """Lotes con problema y sin propuesta: los del pipeline de la v1 Y los de las fuentes (hueco 4.1)."""
    return [r["batch_id"] for r in spark.sql("""
        WITH con_problema AS (
            SELECT batch_id FROM ops_pipeline_runs WHERE status IN ('FAILED', 'DQ_FAILED')
            UNION SELECT batch_id FROM ops_ingestion_runs WHERE estado <> 'SUCCESS'
            UNION SELECT batch_id FROM (SELECT batch_id, estado, row_number() OVER (
                    PARTITION BY batch_id ORDER BY verificado_en DESC) AS rn FROM ops_reconciliation)
                  WHERE rn = 1 AND estado <> 'OK'          -- cuenta la ÚLTIMA reconciliación del lote
            UNION SELECT batch_id FROM ops_dq_results WHERE status = 'FAIL' AND check_name LIKE 'contrato_%')
        SELECT DISTINCT c.batch_id FROM con_problema c
        LEFT ANTI JOIN ops_incident_proposals p ON p.batch_id = c.batch_id
        ORDER BY c.batch_id""").collect()]

# COMMAND ----------

def baseline_fuentes(batch_id):
    """Línea base SIN IA: reglas fijas sobre las mismas tablas que mira el agente."""
    ing = tool_get_ingestion_history(batch_id)["ingestas"]
    o = next((i for i in ing if i["fuente"] == "orders"), None)
    codigos = (o or {}).get("codigos_http") or ""
    if o and o["estado"] == "SOURCE_DOWN" and ("401" in codigos or "403" in codigos):
        return "auth_expired", "ROTATE_CREDENTIALS"
    if o and o["estado"] == "SOURCE_DOWN":
        return "source_down", "RETRY_INGESTION"
    if o and o["estado"] == "INCOMPLETE":
        return "partial_page", "RETRY_INGESTION"
    if any(c["status"] == "FAIL" and c["check_name"].startswith("contrato_")
           for c in tool_get_dq_results(batch_id)["checks"]):
        return "source_schema_change", "REQUEST_SOURCE_RESEND"
    if any(r["estado"] == "EXTRA_EN_LAGO" for r in tool_get_source_state(batch_id)["reconciliaciones"]):
        return "hard_delete", "RECONCILE_DELETES"
    if o and "429" in codigos:
        return "rate_limited", "REDUCE_INGESTION_RATE"
    return "unknown", "ESCALATE_TO_HUMAN"

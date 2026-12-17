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

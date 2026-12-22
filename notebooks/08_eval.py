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

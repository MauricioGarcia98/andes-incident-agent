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

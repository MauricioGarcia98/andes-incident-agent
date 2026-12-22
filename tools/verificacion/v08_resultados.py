# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# Verificación Fase 8: lee lo que display() no deja ver en el export del job.
# 1) ops_eval_results  2) por cada corrida de evaluación del experimento de 08_eval, las salidas caso por caso.
import json, mlflow

res = {}
res["ops_eval_results"] = [r.asDict() for r in spark.sql(
    "SELECT system, model, metric, round(value,3) v, n, cast(ts as string) ts FROM workspace.andes_incident_test.ops_eval_results ORDER BY ts, system, metric").collect()]

user = spark.sql("SELECT current_user()").first()[0]
exp = mlflow.get_experiment_by_name(f"/Users/{user}/andes-incident-agent-test/08_eval")
runs = mlflow.search_runs([exp.experiment_id], order_by=["start_time ASC"])
res["runs"] = []
for _, run in runs.iterrows():
    rid = run["run_id"]
    metricas = {k[8:]: v for k, v in run.items() if k.startswith("metrics.") and v == v}
    casos = []
    try:
        tr = mlflow.search_traces(experiment_ids=[exp.experiment_id], run_id=rid, max_results=200)
        for _, t in tr.iterrows():
            out = t.get("response")
            if isinstance(out, str):
                try: out = json.loads(out)
                except Exception: pass
            req = t.get("request")
            if isinstance(req, str):
                try: req = json.loads(req)
                except Exception: pass
            if isinstance(out, dict):
                casos.append({"req": req, "root_cause": out.get("root_cause"), "action": out.get("action"),
                              "tools": out.get("tools_called"), "tok": (out.get("prompt_tokens") or 0) + (out.get("completion_tokens") or 0),
                              "s": out.get("duration_s"), "evidence": (out.get("evidence") or "")[:160]})
            else:
                casos.append({"req": req, "out": str(out)[:200]})
    except Exception as e:
        casos = [{"error": f"{type(e).__name__}: {str(e)[:300]}"}]
    res["runs"].append({"run_id": rid, "name": run.get("tags.mlflow.runName"), "metricas": metricas, "casos": casos})

esperado = {r.batch_id: (r.expected_root_cause, r.expected_action) for r in spark.sql(
    "SELECT * FROM workspace.andes_incident_test.ops_scenarios WHERE fault IS NOT NULL").collect()}
res["esperado"] = esperado
dbutils.notebook.exit(json.dumps(res, default=str))

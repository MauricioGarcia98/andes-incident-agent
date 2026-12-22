# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# Verificación Fase 8: ¿qué pasó con el juez Guidelines (métricas vacías)? Lee las evaluaciones de cada traza.
import json, mlflow
user = spark.sql("SELECT current_user()").first()[0]
exp = mlflow.get_experiment_by_name(f"/Users/{user}/andes-incident-agent-test/08_eval")
runs = mlflow.search_runs([exp.experiment_id], order_by=["start_time DESC"], max_results=1)
rid = runs.iloc[0]["run_id"]
tr = mlflow.search_traces(experiment_ids=[exp.experiment_id], run_id=rid, max_results=50, return_type="list")
out = {"run": runs.iloc[0].get("tags.mlflow.runName"), "n_trazas": len(tr), "assessments": []}
for t in tr:
    for a in (t.info.assessments or []):
        fb = getattr(a, "feedback", None)
        out["assessments"].append({"name": a.name, "value": str(getattr(fb, "value", None)),
                                   "error": str(getattr(fb, "error", None))[:400],
                                   "rationale": (a.rationale or "")[:300]})
out["mlflow"] = mlflow.__version__
try:
    import databricks.agents; out["databricks_agents"] = "instalado"
except Exception as e:
    out["databricks_agents"] = f"{type(e).__name__}: {e}"[:200]
dbutils.notebook.exit(json.dumps(out, default=str))

# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./03_pipeline

# COMMAND ----------

# MAGIC %run ./05_tools

# COMMAND ----------

# MAGIC %run ./06_agent

# COMMAND ----------

# Prueba del arreglo del juez: Guidelines con un modelo explícito de nuestros endpoints (3 casos).
import json, mlflow
from mlflow.genai.scorers import Guidelines
casos = ["B-20261112-dup", "B-20261114-lat", "B-20261201-mis"]
data = [{"inputs": {"batch_id": b}} for b in casos]
res = {}
for juez in ["databricks:/databricks-gpt-oss-20b", "databricks:/databricks-meta-llama-3-3-70b-instruct"]:
    g = Guidelines(name="evidence_quality", model=juez,
                   guidelines=("La respuesta describe una causa y una acción para un incidente de datos. "
                               "Debe basarse en evidencia concreta (nombres de controles, números de filas, "
                               "mensajes de error) y no afirmar hechos que no se puedan sostener con esa evidencia."))
    try:
        r = mlflow.genai.evaluate(data=data, predict_fn=lambda batch_id: investigate(batch_id, dry_run=True), scorers=[g])
        tr = mlflow.search_traces(run_id=r.run_id, return_type="list")
        det = []
        for t in tr:
            for a in (t.info.assessments or []):
                if a.name == "evidence_quality":
                    fb = a.feedback
                    det.append({"value": str(fb.value), "error": str(fb.error)[:300] if fb.error else None,
                                "rationale": (a.rationale or "")[:300]})
        res[juez] = {"metrics": r.metrics, "detalle": det}
    except Exception as e:
        res[juez] = {"error": f"{type(e).__name__}: {str(e)[:500]}"}
    if "error" not in res[juez] and res[juez]["metrics"]:
        break   # con el primero que funcione alcanza
dbutils.notebook.exit(json.dumps(res, default=str))

# Databricks notebook source
# MAGIC %pip install -q openai databricks-openai

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

# Celda 3 (la medición de modelos se hace con tools/medir_modelos.py): los dos clientes posibles. ¿Cuál funciona y qué avisa cada uno?
import json, time, warnings, importlib.metadata as md
from databricks.sdk import WorkspaceClient

RESULT = {"versiones": {p: md.version(p) for p in ["openai", "databricks-openai", "databricks-sdk", "mlflow"]
                         if p in {d.metadata["Name"] for d in md.distributions()}}}

clientes = {}
for nombre, fabrica in [
    ("sdk.get_open_ai_client", lambda: WorkspaceClient().serving_endpoints.get_open_ai_client()),
    ("databricks_openai.DatabricksOpenAI", lambda: __import__("databricks_openai").DatabricksOpenAI()),
]:
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        try:
            c = fabrica()
            r = c.chat.completions.create(model="databricks-meta-llama-3-3-70b-instruct",
                                          messages=[{"role": "user", "content": "Respondé solo: hola"}],
                                          max_tokens=10, temperature=0)
            clientes[nombre] = c
            estado = f"OK: {r.choices[0].message.content!r}"
        except Exception as e:
            estado = f"FALLA: {type(e).__name__}: {str(e)[:200]}"
    RESULT.setdefault("clientes", {})[nombre] = {
        "estado": estado, "avisos": sorted({f"{a.category.__name__}: {str(a.message)[:160]}" for a in avisos})}
print(json.dumps(RESULT, indent=2, ensure_ascii=False))

# COMMAND ----------

dbutils.notebook.exit(json.dumps(RESULT, ensure_ascii=False))

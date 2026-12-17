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

# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./05_tools

# COMMAND ----------

# MAGIC %run ./06_agent

# COMMAND ----------

LIMITE = 6   # cuántos incidentes investigar por corrida (cuidá tu cuota)

pendientes = spark.sql("""
    SELECT DISTINCT r.batch_id
    FROM ops_pipeline_runs r
    LEFT JOIN ops_incident_proposals p ON p.batch_id = r.batch_id
    WHERE r.status IN ('FAILED', 'DQ_FAILED') AND p.batch_id IS NULL
    ORDER BY r.batch_id
""").collect()
print(len(pendientes), "lotes fallados sin propuesta")

for row in pendientes[:LIMITE]:
    out = investigate(row.batch_id)
    print(row.batch_id, "->", out["root_cause"], "|", out["action"], "|", out["outcome"])

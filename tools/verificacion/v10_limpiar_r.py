# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# Misma limpieza que la celda 11 de 08b_eval_neutral (agregada después de correrlo): borra filas de lotes R-.
import json
antes = spark.sql("SELECT count(*) FROM ops_pipeline_runs WHERE batch_id LIKE 'R-%'").first()[0]
for t in ["bronze_orders", "silver_orders", "silver_quarantine", "gold_daily_sales",
          "ops_pipeline_runs", "ops_dq_results"]:
    spark.sql(f"DELETE FROM {t} WHERE batch_id LIKE 'R-%'")
print("Limpieza hecha")
pend = spark.sql("""SELECT DISTINCT r.batch_id FROM ops_pipeline_runs r
    LEFT JOIN ops_incident_proposals p ON p.batch_id = r.batch_id
    WHERE r.status IN ('FAILED', 'DQ_FAILED') AND p.batch_id IS NULL ORDER BY r.batch_id""").collect()
dbutils.notebook.exit(json.dumps({"filas_R_en_runs_antes": antes, "pendientes_sin_propuesta": [r.batch_id for r in pend]}))

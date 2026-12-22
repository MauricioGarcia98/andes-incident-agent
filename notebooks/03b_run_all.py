# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./03_pipeline

# COMMAND ----------

scenarios = [(r.batch_id, r.fault) for r in spark.table("ops_scenarios").collect()]

resultados = {}
for batch_id, fault in scenarios:
    resultados[batch_id] = run_pipeline(batch_id)

ok = sum(1 for v in resultados.values() if v == "SUCCESS")
print(f"SUCCESS: {ok}  |  FAILED: {len(resultados) - ok}")

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT batch_id, task, status, rows_in, rows_out, error_type, error_message
# MAGIC FROM ops_pipeline_runs
# MAGIC WHERE status <> 'SUCCESS'
# MAGIC ORDER BY batch_id, started_at
# MAGIC LIMIT 30

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT batch_id, check_name, status, metric, threshold, detail
# MAGIC FROM ops_dq_results
# MAGIC WHERE status = 'FAIL'
# MAGIC ORDER BY batch_id

# Databricks notebook source
# MAGIC %run ./03_pipeline

# COMMAND ----------

# Verificación de idempotencia (no es parte del tutorial): re-corre 3 lotes y compara conteos.
import json
LOTES = ["B-20261101-ok", "B-20261112-dup", "B-20261111-sch", "B-20261113-nul"]
TABLAS = ["bronze_orders", "silver_orders", "silver_quarantine", "gold_daily_sales", "ops_pipeline_runs", "ops_dq_results"]
def conteos():
    return {t: spark.table(t).where(F.col("batch_id").isin(LOTES)).count() for t in TABLAS}
antes = conteos()
resultado = {b: run_pipeline(b) for b in LOTES}
despues = conteos()
dbutils.notebook.exit(json.dumps({"resultado": resultado, "antes": antes, "despues": despues, "iguales": antes == despues}))

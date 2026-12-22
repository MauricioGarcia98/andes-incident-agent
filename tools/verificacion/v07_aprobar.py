# Databricks notebook source
# MAGIC %run ./07b_review_and_apply

# COMMAND ----------

# Verificación de la Fase 7 (no es parte del tutorial): aprueba/rechaza propuestas reales
# del agente y comprueba los conteos de referencia de la guía y la idempotencia.
import json
def pid(lote):
    return spark.sql("SELECT proposal_id FROM ops_incident_proposals WHERE batch_id = :b", {"b": lote}).first()[0]
def capas(lote):
    return {"silver": spark.table("silver_orders").where(F.col("batch_id") == lote).count(),
            "cuarentena": spark.table("silver_quarantine").where(F.col("batch_id") == lote).count(),
            "gold": spark.table("gold_daily_sales").where(F.col("batch_id") == lote).count()}
LOTES = ["B-20261112-dup", "B-20261113-nul", "B-20261116-bad", "B-20261111-sch", "B-20261114-lat"]
out = {"antes": {l: capas(l) for l in LOTES}}
review(pid("B-20261112-dup"), "APPROVED", "verificacion", "dup_rate FAIL, 1000 distintos de 1080")
review(pid("B-20261113-nul"), "APPROVED", "verificacion", "30 order_id nulos")
review(pid("B-20261116-bad"), "APPROVED", "verificacion", "100 montos N/A")
review(pid("B-20261111-sch"), "APPROVED", "verificacion", "falta amount: pedir reenvío")
review(pid("B-20261114-lat"), "REJECTED", "verificacion", "Datos atrasados: RB-04 dice escalar, no cuarentena")
apply_approved()
out["despues"] = {l: capas(l) for l in LOTES}
out["estados"] = {r.batch_id: r.status for r in spark.sql(
    "SELECT batch_id, status FROM ops_incident_proposals WHERE batch_id IN ('B-20261112-dup','B-20261113-nul','B-20261116-bad','B-20261111-sch','B-20261114-lat')").collect()}
# Idempotencia: volver a aprobar una propuesta cerrada y volver a aplicar no cambia nada
review(pid("B-20261112-dup"), "APPROVED", "verificacion", "segunda vez")
review("NO-EXISTE", "APPROVED", "verificacion")
apply_approved()
out["despues_2"] = {l: capas(l) for l in LOTES}
out["idempotente"] = out["despues"] == out["despues_2"]
out["runs_forzados"] = [r.asDict() for r in spark.sql(
    "SELECT batch_id, task, status, rows_in, rows_out FROM ops_pipeline_runs WHERE batch_id IN ('B-20261112-dup','B-20261113-nul','B-20261116-bad') AND task IN ('build_silver','build_gold') AND status = 'SUCCESS' ORDER BY batch_id, task").collect()]
dbutils.notebook.exit(json.dumps(out, default=str))

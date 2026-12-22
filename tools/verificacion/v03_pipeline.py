# Databricks notebook source
# Verificación de la Fase 3 (no es parte del tutorial). Devuelve un JSON con lo medido.
import json
S = "workspace.andes_incident_test"
sc = {r.batch_id: r.fault for r in spark.table(f"{S}.ops_scenarios").collect()}
runs = spark.table(f"{S}.ops_pipeline_runs").collect()
dq = spark.table(f"{S}.ops_dq_results").collect()
cuenta = lambda t: {r.batch_id: r.n for r in spark.sql(f"SELECT batch_id, count(*) n FROM {S}.{t} GROUP BY batch_id").collect()}
bronze, silver, quar, gold = cuenta("bronze_orders"), cuenta("silver_orders"), cuenta("silver_quarantine"), cuenta("gold_daily_sales")

# Lo que la guía dice que debe pasar
CHECK = {"duplicates": "dup_rate", "null_keys": "null_key_rate", "late_data": "max_lag_days",
         "volume_drop": "min_rows", "bad_type": "bad_type_rate"}
problemas, lotes = [], {}
for b, f in sorted(sc.items()):
    est = {r.task: r.status for r in runs if r.batch_id == b}
    fallidos = sorted(r.check_name for r in dq if r.batch_id == b and r.status == "FAIL")
    filas_run = sum(r.batch_id == b for r in runs)
    if f is None:
        esperado = {"ingest_bronze": "SUCCESS", "build_silver": "SUCCESS", "build_gold": "SUCCESS"}
        dq_esp = []
    elif f == "schema_drift":
        esperado = {"ingest_bronze": "FAILED", "build_silver": "SKIPPED", "build_gold": "SKIPPED"}
        dq_esp = []
    else:
        esperado = {"ingest_bronze": "SUCCESS", "build_silver": "DQ_FAILED", "build_gold": "SKIPPED"}
        dq_esp = [CHECK[f]]
    if est != esperado or fallidos != dq_esp or filas_run != 3:
        problemas.append({"lote": b, "fault": f, "estados": est, "dq_fail": fallidos, "filas_run": filas_run})
    lotes[b] = {"fault": f, "estados": est, "dq_fail": fallidos, "bronze": bronze.get(b, 0),
                "silver": silver.get(b, 0), "cuarentena": quar.get(b, 0), "gold": gold.get(b, 0)}
err_schema = [r.error_type + ": " + r.error_message for r in runs if r.status == "FAILED"][:1]
res = {"filas_ops_pipeline_runs": len(runs), "filas_ops_dq_results": len(dq),
       "lotes_ok": sum(l["estados"].get("build_gold") == "SUCCESS" for l in lotes.values()),
       "problemas_vs_guia": problemas, "ejemplo_error_schema": err_schema, "lotes": lotes}
dbutils.notebook.exit(json.dumps(res, default=str))

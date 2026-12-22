# Databricks notebook source
import json
S = "workspace.andes_incident_test"
T = ["bronze_orders", "silver_orders", "silver_quarantine", "gold_daily_sales", "ops_pipeline_runs", "ops_dq_results"]
dbutils.notebook.exit(json.dumps({
    "filas_R_restantes": {t: spark.table(f"{S}.{t}").where("batch_id LIKE 'R-%'").count() for t in T},
    "filas_B": {t: spark.table(f"{S}.{t}").where("batch_id LIKE 'B-%'").count() for t in T},
    "ops_scenarios_robustez": spark.table(f"{S}.ops_scenarios_robustez").count(),
    "ops_scenarios": spark.table(f"{S}.ops_scenarios").count()}))

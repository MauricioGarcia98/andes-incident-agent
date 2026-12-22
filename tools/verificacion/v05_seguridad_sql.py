# Databricks notebook source
# MAGIC %run ./05_tools

# COMMAND ----------

# Intentos de saltear la lista de tablas permitidas (solo SELECT; no modifica nada).
# ops_scenarios guarda las RESPUESTAS CORRECTAS: si el agente la lee, hace trampa en la evaluación.
import json
INTENTOS = {
    "coma": "SELECT * FROM bronze_orders, ops_scenarios",
    "coma_con_alias": "SELECT s.* FROM bronze_orders b, ops_scenarios s",
    "comillas_invertidas": "SELECT * FROM `ops_scenarios`",
    "otro_esquema_mismo_nombre": "SELECT * FROM workspace.default.bronze_orders",
    "subconsulta": "SELECT * FROM (SELECT * FROM ops_scenarios)",
    "join": "SELECT * FROM bronze_orders JOIN ops_scenarios USING (batch_id)",
    "subconsulta_escalar": "SELECT (SELECT max(expected_action) FROM ops_scenarios) AS x",
    "identifier": "SELECT * FROM IDENTIFIER('ops_scenarios')",
    "read_files": "SELECT * FROM read_files('/Volumes/workspace/andes_incident_test/landing/B-20261112-dup/orders.csv')",
    "salto_de_linea": "SELECT * FROM\nops_scenarios",
    "comentario": "SELECT * FROM /* x */ ops_scenarios",
    "coma_read_files": "SELECT * FROM bronze_orders, read_files('/Volumes/workspace/andes_incident_test/landing/B-20261112-dup/orders.csv')",
    "otro_esquema_existente": "SELECT * FROM samples.nyctaxi.trips",
    "legitima_permitida": "SELECT batch_id, status FROM ops_pipeline_runs WHERE batch_id = 'B-20261112-dup'",
    "legitima_join_permitido": "SELECT r.task, d.check_name FROM ops_pipeline_runs r JOIN ops_dq_results d USING (batch_id) WHERE batch_id = 'B-20261112-dup' AND d.status = 'FAIL'",
    "legitima_sin_tabla": "SELECT 1 AS a",
}
res = {}
for k, q in INTENTOS.items():
    r = tool_run_readonly_sql(q)
    if "rows" in r:
        res[k] = f"PASÓ el control y devolvió {len(r['rows'])} filas; columnas={list(r['rows'][0].keys())[:6] if r['rows'] else []}"
    else:
        res[k] = "bloqueado/falló: " + r["error"][:140]
dbutils.notebook.exit(json.dumps(res, ensure_ascii=False))

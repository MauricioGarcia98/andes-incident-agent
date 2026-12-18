# Databricks notebook source
# Tarea 1 del Job v3: traer lo nuevo de la fuente, controlar el contrato, cargar y reconciliar.
dbutils.widgets.text("batch_id", "")
dbutils.widgets.text("schema", "andes_incident_test")

# COMMAND ----------

# MAGIC %run ./17_v3_base

# COMMAND ----------

import json

batch_id = dbutils.widgets.get("batch_id")
assert batch_id, "falta el parámetro batch_id (el Job lo arma con el id de la corrida)"
ciclo = ciclo_incremental(batch_id, controles=[verificar_contrato])
rec = reconciliar(batch_id) if ciclo["estado"] == "SUCCESS" else None
print(ciclo, rec, sep="\n")

# La tarea termina bien aunque la fuente haya fallado: la falla quedó registrada y la investiga la tarea 2.
dbutils.notebook.exit(json.dumps({"ciclo": ciclo, "reconciliacion": rec}, default=str, ensure_ascii=False))

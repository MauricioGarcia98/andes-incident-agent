# Databricks notebook source
# Tarea 2 del Job v3: investigar con el agente los lotes con problema que todavía no tienen propuesta.
dbutils.widgets.text("limite", "2")        # cuántos por corrida: cada investigación cuesta ~13 mil tokens
dbutils.widgets.text("schema", "andes_incident_test")

# COMMAND ----------

# MAGIC %run ./17_v3_base

# COMMAND ----------

import json

LIMITE = int(dbutils.widgets.get("limite"))
pendientes = lotes_pendientes()
print(len(pendientes), "lotes con problema y sin propuesta:", pendientes)

resultados = []
for b in pendientes[:LIMITE]:
    o = investigate(b)                       # NO es dry_run: deja la propuesta PENDING_APPROVAL para un humano
    resultados.append({k: o[k] for k in ("batch_id", "root_cause", "action", "outcome", "proposal_id",
                                         "prompt_tokens", "completion_tokens", "nombres_rotos")})
    print(resultados[-1])

dbutils.notebook.exit(json.dumps({"pendientes": len(pendientes), "investigados": resultados}, default=str))

# Databricks notebook source
# Fase 23: investigar UN lote puntual con la versión adoptada del agente (prompt v2 + runbooks v2).
# NO es dry_run: deja la propuesta PENDING_APPROVAL para que un humano la decida en la App.
dbutils.widgets.text("batch_id", "")
dbutils.widgets.text("schema", "andes_incident_test")
dbutils.widgets.text("prompt_version", "2")

# COMMAND ----------

# MAGIC %run ./22_agente_v3

# COMMAND ----------

import json

LOTE = dbutils.widgets.get("batch_id").strip()
assert LOTE, "Completá el widget batch_id"
version = int(dbutils.widgets.get("prompt_version"))     # solo cargar: registrar lo hace 22b
usar_prompt(version)
usar_runbooks("v2")
o = investigate(LOTE)
salida = {k: o[k] for k in ("batch_id", "root_cause", "action", "outcome", "proposal_id", "evidence",
                            "prompt_tokens", "completion_tokens", "nombres_rotos")}
salida["prompt_version"] = version
print(salida)
dbutils.notebook.exit(json.dumps(salida, default=str, ensure_ascii=False))

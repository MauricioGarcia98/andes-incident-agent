# Databricks notebook source
# Tarea 2 del Job v3: investigar con el agente los lotes con problema que todavía no tienen propuesta.
dbutils.widgets.text("limite", "2")        # cuántos por corrida: cada investigación cuesta ~13 mil tokens
dbutils.widgets.text("schema", "andes_incident_test")
dbutils.widgets.text("prompt_version", "2")  # versión del prompt en el registro de MLflow (adoptada en la Fase 22b)

# COMMAND ----------

# MAGIC %run ./22_agente_v3

# COMMAND ----------

import json

# Fase 22b: versión ADOPTADA tras la evaluación con repeticiones (prompt v2 + runbooks v2: 25/27 contra 7/9
# de v1 en los casos comparables). El número de versión de MLflow queda impreso en la salida de la corrida.
# Solo CARGA la versión adoptada, y desde la copia PUBLICADA (ops_prompt_publicado), no del registro:
# leer el registro de prompts exige MANAGE sobre el esquema, y la identidad técnica no debe tenerlo (Fase 22a).
VERSION_PROMPT = int(dbutils.widgets.get("prompt_version"))
usar_prompt(VERSION_PROMPT, fuente="publicado")
usar_runbooks("v2")
print("prompt MLflow versión", VERSION_PROMPT, "| runbooks v2")

LIMITE = int(dbutils.widgets.get("limite"))
pendientes = lotes_pendientes()
print(len(pendientes), "lotes con problema y sin propuesta:", pendientes)

resultados = []
for b in pendientes[:LIMITE]:
    o = investigate(b)                       # NO es dry_run: deja la propuesta PENDING_APPROVAL para un humano
    resultados.append({k: o[k] for k in ("batch_id", "root_cause", "action", "outcome", "proposal_id",
                                         "prompt_tokens", "completion_tokens", "nombres_rotos")})
    print(resultados[-1])

dbutils.notebook.exit(json.dumps({"prompt_version": VERSION_PROMPT, "pendientes": len(pendientes),
                                  "investigados": resultados}, default=str))

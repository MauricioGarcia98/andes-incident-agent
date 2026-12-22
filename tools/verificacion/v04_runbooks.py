# Databricks notebook source
# Verificación de la Fase 4 (no es parte del tutorial).
import json
rb = spark.table("workspace.andes_incident_test.ops_runbooks").orderBy("runbook_id").collect()
PERMITIDAS = {"REQUEST_SOURCE_RESEND", "DEDUPLICATE_BATCH", "QUARANTINE_BAD_ROWS", "ESCALATE_TO_HUMAN"}
dbutils.notebook.exit(json.dumps({
    "filas": len(rb), "ids": [r.runbook_id for r in rb],
    "acciones_fuera_de_lista": [r.runbook_id for r in rb if r.safe_action not in PERMITIDAS],
    "vacios": [r.runbook_id for r in rb if not all([r.title, r.symptoms, r.steps, r.safe_action])],
    "accion_por_runbook": {r.runbook_id: r.safe_action for r in rb}}))

# Databricks notebook source
# Fase 23c: ejecuta las propuestas que un HUMANO aprobó en la App (status = APPROVED).
# La App decide; este job ejecuta. Las reglas (qué hace cada acción) están en app/aprobaciones.py,
# el MISMO archivo que usa la App para explicarle al revisor qué va a pasar.
dbutils.widgets.text("schema", "andes_incident_test")

# COMMAND ----------

# MAGIC %run ./17_v3_base

# COMMAND ----------

# MAGIC %run ./03_pipeline

# COMMAND ----------

import json

if f"{RAIZ}/app" not in sys.path:
    sys.path.insert(0, f"{RAIZ}/app")
from aprobaciones import estado_final, que_hara_el_job

aprobadas = spark.sql("SELECT proposal_id, batch_id, action FROM ops_incident_proposals "
                      "WHERE status = 'APPROVED' ORDER BY reviewed_at").collect()
print(len(aprobadas), "propuestas aprobadas para aplicar")

resultados = []
for p in aprobadas:
    tipo, _ = que_hara_el_job(p.action)
    detalle = None
    try:
        if tipo == "rehacer":
            ok = bool(build_silver(p.batch_id, force=True) and build_gold(p.batch_id))
        elif tipo == "marcar":
            # Lista COMPLETA de la fuente (si sale incompleta, lanza error y no marca nada).
            detalle = marcar_borrados_en_lago(claves_vigentes_fuente())
            ok = "rechazado" not in detalle
            detalle["reconciliacion_despues"] = reconciliar(p.batch_id)
        else:
            ok = True
    except Exception as e:                    # noqa: BLE001 - queremos registrar CUALQUIER falla
        ok, detalle = False, {"error": f"{type(e).__name__}: {e}"[:500]}
    nuevo = estado_final(p.action, ok)
    spark.sql("UPDATE ops_incident_proposals SET status = :s WHERE proposal_id = :p AND status = 'APPROVED'",
              {"s": nuevo, "p": p.proposal_id})
    resultados.append({"proposal_id": p.proposal_id, "batch_id": p.batch_id, "action": p.action,
                       "nuevo_estado": nuevo, "detalle": detalle})
    print(resultados[-1])

dbutils.notebook.exit(json.dumps({"aplicadas": resultados}, default=str))

# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./03_pipeline

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT proposal_id, batch_id, root_cause, action, risk, confidence, evidence
# MAGIC FROM ops_incident_proposals
# MAGIC WHERE status = 'PENDING_APPROVAL'
# MAGIC ORDER BY batch_id

# COMMAND ----------

def review(proposal_id, decision, reviewer, comment=""):
    assert decision in ("APPROVED", "REJECTED"), "decision debe ser APPROVED o REJECTED"
    res = spark.sql(
        "UPDATE ops_incident_proposals "
        "SET status = :d, reviewed_by = :r, reviewed_at = current_timestamp(), review_comment = :c "
        "WHERE proposal_id = :p AND status = 'PENDING_APPROVAL'",
        {"d": decision, "r": reviewer, "c": comment, "p": proposal_id}).first()
    n = res["num_affected_rows"]
    if n == 0:
        print(f"No se cambió nada: {proposal_id} no existe o ya no está PENDING_APPROVAL.")
    else:
        print(f"{proposal_id} -> {decision}")


SAFE_ACTIONS = {"QUARANTINE_BAD_ROWS", "DEDUPLICATE_BATCH"}      # lista blanca de acciones ejecutables


def apply_approved():
    props = spark.sql(
        "SELECT proposal_id, batch_id, action FROM ops_incident_proposals WHERE status = 'APPROVED'"
    ).collect()
    if not props:
        print("No hay propuestas aprobadas pendientes de aplicar.")
    for p in props:
        if p.action in SAFE_ACTIONS:
            ok = build_silver(p.batch_id, force=True) and build_gold(p.batch_id)
            new_status = "APPLIED" if ok else "APPLY_FAILED"
        else:
            new_status = "ACKNOWLEDGED"      # reenvío o escalamiento: acción humana, no se toca nada
        spark.sql("UPDATE ops_incident_proposals SET status = :s WHERE proposal_id = :p",
                  {"s": new_status, "p": p.proposal_id})
        print(p.batch_id, p.action, "->", new_status)

# COMMAND ----------

review("PEGÁ_ACÁ_UN_proposal_id", "APPROVED", "tu.nombre", "Verifiqué dup_rate y los duplicados en bronze")

# COMMAND ----------

apply_approved()

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT 'silver' AS capa, batch_id, count(*) AS filas FROM silver_orders GROUP BY batch_id
# MAGIC UNION ALL
# MAGIC SELECT 'cuarentena', batch_id, count(*) FROM silver_quarantine GROUP BY batch_id
# MAGIC ORDER BY capa, batch_id

# Databricks notebook source
# MAGIC %run ./17_v3_base

# COMMAND ----------

# Fase 22b: un caso NUEVO para la evaluación, con dos fallas a la vez: la fuente limita (429) Y cambió el tipo
# de amount. La que bloquea la carga es el cambio de esquema: esa es la causa que hay que atender primero.
ADMIN = dbutils.secrets.get(SCOPE, "api_admin_token")
LOTE = "S-20261218-07"
activar_caos("off", admin_token=ADMIN)
for t in ("bronze_orders_src", "bronze_raw_api", "ops_ingestion_runs", "ops_reconciliation", "ops_dq_results"):
    spark.sql(f"DELETE FROM {t} WHERE batch_id = :b", {"b": LOTE})
spark.sql("DELETE FROM ops_scenarios_fuentes WHERE batch_id = :b", {"b": LOTE})


def tipo_amount():
    with conectar() as con:
        return con.execute("SELECT data_type FROM information_schema.columns "
                           "WHERE table_name = 'orders' AND column_name = 'amount'").fetchone()[0]


try:
    with conectar() as con:
        con.execute("ALTER TABLE orders ALTER COLUMN amount TYPE varchar(20)")
    altas = mutar(altas=5, cambios=0, bajas_logicas=0, seed=22)
    activar_caos("rate_limit", veces=2, admin_token=ADMIN)
    ciclo = ciclo_incremental(LOTE, controles=[verificar_contrato])
finally:
    activar_caos("off", admin_token=ADMIN)
    with conectar() as con:
        if tipo_amount() != "numeric":
            con.execute("ALTER TABLE orders ALTER COLUMN amount TYPE numeric(12,2) USING amount::numeric(12,2)")

spark.createDataFrame([(LOTE, "rate_limited+source_schema_change", "source_schema_change", "REQUEST_SOURCE_RESEND")],
                      "batch_id string, fault string, expected_root_cause string, expected_action string") \
     .write.mode("append").saveAsTable("ops_scenarios_fuentes")

ing = tool_get_ingestion_history(LOTE)["ingestas"]
checks = tool_get_dq_results(LOTE)["checks"]
recs = tool_get_source_state(LOTE)["reconciliaciones"]
salida = {"altas": altas, "ciclo": ciclo, "tipo_restaurado": tipo_amount(),
          "ingesta": [{k: i[k] for k in ("estado", "reintentos", "codigos_http")} for i in ing],
          "contrato_fail": [c["check_name"] for c in checks if c["status"] == "FAIL"],
          "baseline": diagnostico.baseline_fuentes(ing, checks, recs)}
print(salida)
dbutils.notebook.exit(json.dumps(salida, default=str, ensure_ascii=False))

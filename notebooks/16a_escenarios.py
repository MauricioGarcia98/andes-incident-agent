# Databricks notebook source
# MAGIC %run ./16_agente_fuentes

# COMMAND ----------

# 0) Arranque limpio de lo que crea esta prueba. No usa el modelo de lenguaje.
import random

ADMIN = dbutils.secrets.get(SCOPE, "api_admin_token")
activar_caos("off", admin_token=ADMIN)


def restaurar_amount():
    with conectar() as con:
        tipo = con.execute("SELECT data_type FROM information_schema.columns "
                           "WHERE table_name = 'orders' AND column_name = 'amount'").fetchone()[0]
        if tipo != "numeric":
            con.execute("ALTER TABLE orders ALTER COLUMN amount TYPE numeric(12,2) USING amount::numeric(12,2)")
    return tipo


restaurar_amount()
PREFIJO = "S-20261218-"
for t in ("bronze_orders_src", "bronze_raw_api", "ops_ingestion_runs", "ops_reconciliation",
          "ops_dq_results", "ops_incident_proposals"):
    spark.sql(f"DELETE FROM {t} WHERE batch_id LIKE :p", {"p": PREFIJO + "%"})
for f in dbutils.fs.ls(RAW):
    if f.name.startswith(PREFIJO):
        dbutils.fs.rm(f.path, True)
spark.sql("""CREATE TABLE IF NOT EXISTS ops_scenarios_fuentes (
    batch_id STRING, fault STRING, expected_root_cause STRING, expected_action STRING)""")
spark.sql("DELETE FROM ops_scenarios_fuentes")

salida = {"runbooks": cargar_runbooks_fuentes(),
          "actividad_previa": mutar(altas=80, cambios=60, bajas_logicas=5, seed=11)}
print(salida)

# COMMAND ----------

# 1) Ids NEUTROS: el número del lote no dice qué falla (lección de la Fase 8b). Se reparten al azar.
FALLAS = [  # (falla, causa esperada, acción esperada) en el orden en que se provocan
    ("source_down", "source_down", "RETRY_INGESTION"),
    ("auth_expired", "auth_expired", "ROTATE_CREDENTIALS"),
    ("partial_page", "partial_page", "RETRY_INGESTION"),
    ("rate_limited", "rate_limited", "REDUCE_INGESTION_RATE"),
    ("source_schema_change", "source_schema_change", "REQUEST_SOURCE_RESEND"),
    ("hard_delete", "hard_delete", "RECONCILE_DELETES"),
]
numeros = [f"{n:02d}" for n in range(1, 7)]
random.Random(16).shuffle(numeros)
LOTE = {f[0]: PREFIJO + n for f, n in zip(FALLAS, numeros)}


def provocar(falla, caos=None, veces=1, antes=None):
    """Prepara la falla, corre el ciclo incremental normal (con el contrato) y, si cargó, reconcilia."""
    bid = LOTE[falla]
    extra = antes() if antes else None
    if caos:
        activar_caos(caos, veces=veces, admin_token=ADMIN)
    try:
        ciclo = ciclo_incremental(bid, controles=[verificar_contrato])
    finally:
        activar_caos("off", admin_token=ADMIN)
    rec = reconciliar(bid) if ciclo["estado"] == "SUCCESS" else None
    return {"batch_id": bid, "preparacion": extra, "ciclo_estado": ciclo["estado"],
            "ciclo": {k: v for k, v in ciclo.items() if k in ("extraccion", "control", "detalle", "filas_traidas",
                                                             "insertadas", "actualizadas")},
            "reconciliacion": rec}


esc = {}
esc["source_down"] = provocar("source_down", "server_error", veces=10)
esc["auth_expired"] = provocar("auth_expired", "expired_token", veces=5)
esc["partial_page"] = provocar("partial_page", "short_page", veces=1)
esc["rate_limited"] = provocar("rate_limited", "rate_limit", veces=3)
for k, v in esc.items():
    print(k, v)

# COMMAND ----------

# 2) Cambio de esquema: amount pasa a texto. Pase lo que pase, la columna vuelve a numeric.
def _alter_y_altas():
    with conectar() as con:
        con.execute("ALTER TABLE orders ALTER COLUMN amount TYPE varchar(20)")
    return mutar(altas=5, cambios=0, bajas_logicas=0, seed=12)


try:
    esc["source_schema_change"] = provocar("source_schema_change", antes=_alter_y_altas)
finally:
    esc["source_schema_change_tipo_antes_de_restaurar"] = restaurar_amount()

# 3) Borrado físico: 3 DELETE de verdad en la fuente.
esc["hard_delete"] = provocar("hard_delete", antes=lambda: mutar(altas=0, cambios=0, bajas_logicas=0,
                                                                  bajas_fisicas=3, seed=13))
print(esc["source_schema_change"], esc["hard_delete"], sep="\n")

spark.createDataFrame([(LOTE[f], f, c, a) for f, c, a in FALLAS],
                      "batch_id string, fault string, expected_root_cause string, expected_action string") \
     .write.mode("append").saveAsTable("ops_scenarios_fuentes")

# COMMAND ----------

# 4) Lo que va a ver el agente en cada lote (lo mismo que devuelven sus herramientas).
evidencia = {}
for falla, _, _ in FALLAS:
    b = LOTE[falla]
    evidencia[b] = {
        "falla": falla,
        "ingesta": [{k: i[k] for k in ("fuente", "estado", "filas", "reintentos", "http_status", "codigos_http",
                                       "error_message")} for i in tool_get_ingestion_history(b)["ingestas"]],
        "reconciliacion": [{k: r[k] for k in ("estado", "diferencia")}
                           for r in tool_get_source_state(b)["reconciliaciones"]],
        "contrato_fail": [c["check_name"] for c in tool_get_dq_results(b)["checks"] if c["status"] == "FAIL"],
        "run_history": len(tool_get_run_history(b)["runs"]),
    }
    print(b, evidencia[b])

# 5) Línea base SIN IA, con reglas escritas para estas seis fallas.
base = {LOTE[f]: baseline_fuentes(LOTE[f]) for f, _, _ in FALLAS}
aciertos = sum(base[LOTE[f]] == (c, a) for f, c, a in FALLAS)
print("Línea base:", aciertos, "de", len(FALLAS))

# 6) ¿Qué investigaría el Job? (hueco 4.1: antes solo miraba ops_pipeline_runs)
pend = lotes_pendientes()
print("Pendientes:", pend)

salida.update({"lotes": LOTE, "escenarios": esc, "evidencia": evidencia,
               "baseline": {b: list(v) for b, v in base.items()}, "baseline_aciertos": aciertos,
               "pendientes": pend,
               "pendientes_S": sorted(p for p in pend if p.startswith(PREFIJO)),
               "estado_fuente": estado_fuente(), "watermark": str(leer_watermark("orders"))})

# COMMAND ----------

dbutils.notebook.exit(json.dumps(salida, default=str, ensure_ascii=False))

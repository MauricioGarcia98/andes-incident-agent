# Databricks notebook source
# MAGIC %run ./15_reconciliacion

# COMMAND ----------

# 0) Arranque: sin fallas activas, la columna amount en su tipo correcto y sin restos de una corrida anterior.
ADMIN = dbutils.secrets.get(SCOPE, "api_admin_token")
activar_caos("off", admin_token=ADMIN)


def tipo_amount():
    with conectar() as con:
        return con.execute("SELECT data_type FROM information_schema.columns "
                           "WHERE table_name = 'orders' AND column_name = 'amount'").fetchone()[0]


def restaurar_amount():
    """Vuelve amount a numeric(12,2) si quedó como texto (por ejemplo, si esta prueba se cortó a la mitad)."""
    if tipo_amount() != "numeric":
        with conectar() as con:
            con.execute("ALTER TABLE orders ALTER COLUMN amount TYPE numeric(12,2) USING amount::numeric(12,2)")
    return tipo_amount()


restaurar_amount()
spark.sql("DELETE FROM ops_reconciliation WHERE batch_id LIKE 'INC-%'")
spark.sql("DELETE FROM ops_dq_results WHERE batch_id LIKE 'INC-%' AND check_name LIKE 'contrato_%'")
for t in ("bronze_orders_src", "bronze_raw_api", "ops_ingestion_runs"):
    spark.sql(f"DELETE FROM {t} WHERE batch_id IN ('INC-006', 'INC-007', 'INC-008')")
for f in dbutils.fs.ls(RAW):
    if f.name.rstrip("/") in ("INC-006", "INC-007", "INC-008"):
        dbutils.fs.rm(f.path, True)


def vigentes_lago():
    return spark.sql("SELECT count(*) AS n FROM silver_orders_src WHERE NOT is_deleted").first()["n"]


pasos = {"amount_al_empezar": tipo_amount(), "watermark_al_empezar": str(leer_watermark("orders"))}

# COMMAND ----------

# 1) Punto de partida: después de la Fase 14 la fuente y el lago deberían coincidir.
pasos["1_reconciliar_inicial"] = reconciliar("INC-005")
print(pasos["1_reconciliar_inicial"])

# 2) El cálculo de la extensión: compara TODO el lago contra el "total" de UN lote incremental.
ultimo = spark.sql("SELECT filas FROM ops_ingestion_runs WHERE batch_id = 'INC-005' AND fuente = 'orders'").first()["filas"]
lago = spark.table("silver_orders_src").count()
pasos["2_calculo_extension"] = {"total_lago": lago, "total_del_lote_INC-005": ultimo, "diferencia": lago - ultimo,
                                "diagnostico_que_daria": "EXTRA_EN_LAGO" if lago > ultimo else "FALTAN_EN_LAGO"}
print(pasos["2_calculo_extension"])

# COMMAND ----------

# 3) Borrado físico en la fuente: la ingesta incremental no lo ve; la reconciliación sí.
vig_antes = {r["order_id"] for r in spark.sql("SELECT order_id FROM silver_orders_src WHERE NOT is_deleted").collect()}
m = mutar(altas=0, cambios=0, bajas_logicas=0, bajas_fisicas=3, seed=4)
borrados_vigentes = sorted(set(m["bajas_fisicas"]) & vig_antes)
ciclo = ciclo_incremental("INC-006", controles=[verificar_contrato])
pasos["3_borrado_fisico"] = {"mutar": m, "eran_vigentes_en_lago": borrados_vigentes, "ciclo": ciclo,
                             "reconciliar": reconciliar("INC-006")}
print(pasos["3_borrado_fisico"])

# COMMAND ----------

# 4) Frenos de seguridad antes de marcar nada.
marcados_antes = spark.sql("SELECT count(*) AS n FROM silver_orders_src WHERE is_deleted").first()["n"]

#  a) La extracción de claves sale incompleta (página corta) -> no se marca nada.
activar_caos("short_page", veces=1, admin_token=ADMIN)
try:
    marcar_borrados_en_lago(claves_vigentes_fuente())
    freno_a = "se marcó con una lista incompleta (MAL)"
except IngestaIncompleta as e:
    freno_a = f"IngestaIncompleta: {e}"[:200]
activar_caos("off", admin_token=ADMIN)

#  b) Alguien pasa una lista recortada (solo 1000 claves) -> el umbral del 5 % lo frena.
claves = claves_vigentes_fuente()
freno_b = marcar_borrados_en_lago(claves[:1000])

pasos["4_frenos"] = {"a_lista_incompleta": freno_a, "b_lista_recortada": freno_b,
                     "borrados_en_lago_antes": marcados_antes,
                     "borrados_en_lago_despues": spark.sql(
                         "SELECT count(*) AS n FROM silver_orders_src WHERE is_deleted").first()["n"]}
print(pasos["4_frenos"])

# COMMAND ----------

# 5) Resolver: con la lista completa, los candidatos son exactamente los borrados físicos.
candidatos = sorted(candidatos_borrado(claves))
pasos["5_resolver"] = {"candidatos": candidatos, "coinciden_con_los_borrados": candidatos == borrados_vigentes,
                       "marcar": marcar_borrados_en_lago(claves), "reconciliar": reconciliar("INC-006")}
print(pasos["5_resolver"])

# COMMAND ----------

# 6) Contrato de datos: la fuente cambia el tipo de amount (numérico -> texto) sin avisar.
wm_antes = str(leer_watermark("orders"))
silver_antes = spark.table("silver_orders_src").count()
try:
    with conectar() as con:
        con.execute("ALTER TABLE orders ALTER COLUMN amount TYPE varchar(20)")
    cambio = {"tipo_en_fuente": tipo_amount(), "mutar": mutar(altas=5, cambios=0, bajas_logicas=0, seed=5)}
    cambio["ciclo_con_contrato"] = ciclo_incremental("INC-007", controles=[verificar_contrato])
    cambio["watermark_antes"], cambio["watermark_despues"] = wm_antes, str(leer_watermark("orders"))
    cambio["silver_antes"], cambio["silver_despues"] = silver_antes, spark.table("silver_orders_src").count()
    cambio["dq_results"] = [r.asDict() for r in spark.sql(
        "SELECT check_name, status, detail FROM ops_dq_results "
        "WHERE batch_id = 'INC-007' AND status = 'FAIL'").collect()]

    # ¿Qué habría pasado SIN contrato? (a) el cast de Bronze, (b) la escritura en bronze_raw_api.
    crudo = spark.read.option("multiLine", True).json(f"{RAW}/INC-007/orders.json")
    cambio["sin_contrato_tipo_leido"] = dict(crudo.dtypes)["amount"]
    cambio["sin_contrato_cast_decimal"] = crudo.select(
        F.count("*").alias("filas"),
        F.sum(F.col("amount").cast("decimal(12,2)").isNull().cast("int")).alias("nulos_tras_cast")).first().asDict()
    spark.sql("DROP TABLE IF EXISTS _tmp_raw_prueba")
    spark.sql("CREATE TABLE _tmp_raw_prueba AS SELECT * FROM bronze_raw_api WHERE batch_id = 'INC-005' LIMIT 5")
    try:
        (crudo.withColumn("batch_id", F.lit("INC-007")).withColumn("fuente", F.lit("orders"))
              .withColumn("ingested_at", F.current_timestamp())
              .write.mode("append").option("mergeSchema", "true").saveAsTable("_tmp_raw_prueba"))
        cambio["sin_contrato_escritura_bronze"] = ("pasó; amount quedó como "
                                                   + dict(spark.table("_tmp_raw_prueba").dtypes)["amount"])
    except Exception as e:
        cambio["sin_contrato_escritura_bronze"] = f"{type(e).__name__}: " + str(e).split("\n")[0][:220]
    spark.sql("DROP TABLE IF EXISTS _tmp_raw_prueba")
finally:
    cambio_revertido = restaurar_amount()          # pase lo que pase, la fuente vuelve a numeric

cambio["tipo_restaurado"] = cambio_revertido
pasos["6_contrato"] = cambio
print(cambio)

# COMMAND ----------

# 7) Arreglada la fuente, la corrida siguiente trae lo que quedó pendiente y todo vuelve a cerrar.
pasos["7_recuperacion"] = {"ciclo": ciclo_incremental("INC-008", controles=[verificar_contrato]),
                           "contrato": spark.sql("SELECT count(*) AS n FROM ops_dq_results WHERE batch_id = 'INC-008' "
                                                 "AND check_name LIKE 'contrato_%' AND status = 'PASS'").first()["n"],
                           "reconciliar": reconciliar("INC-008"), "vigentes_lago": vigentes_lago()}
print(pasos["7_recuperacion"])
pasos["historial_reconciliacion"] = [r.asDict() for r in spark.sql(
    "SELECT batch_id, total_fuente, total_lago, diferencia, estado FROM ops_reconciliation "
    "ORDER BY verificado_en").collect()]

# COMMAND ----------

dbutils.notebook.exit(json.dumps(pasos, default=str, ensure_ascii=False))

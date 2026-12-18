# Databricks notebook source
# MAGIC %run ./14_incremental

# COMMAND ----------

# 0) Arranque limpio de lo que crea esta fase (no toca nada de la v1).
ADMIN = dbutils.secrets.get(SCOPE, "api_admin_token")
activar_caos("off", admin_token=ADMIN)
spark.sql("DELETE FROM ops_source_watermarks WHERE fuente = 'orders'")
spark.sql("DROP TABLE IF EXISTS silver_orders_src")
for t in ("bronze_orders_src", "bronze_raw_api", "ops_ingestion_runs"):
    spark.sql(f"DELETE FROM {t} WHERE batch_id LIKE 'INC-%'")
os.makedirs(RAW, exist_ok=True)
for f in dbutils.fs.ls(RAW):                      # solo los lotes INC de una corrida anterior de esta prueba
    if f.name.startswith("INC-"):
        dbutils.fs.rm(f.path, True)
print("zona horaria de la sesión:", spark.conf.get("spark.sql.session.timeZone"))


def comparar_con_fuente():
    """¿Silver dice lo mismo que la base? Cantidad, suma de importes, borrados lógicos, estados y fecha máxima."""
    with conectar() as con:
        n, suma, borr, maxi = con.execute(
            "SELECT count(*), sum(amount), count(*) FILTER (WHERE is_deleted), max(updated_at) FROM orders").fetchone()
        est = dict(con.execute("SELECT status, count(*) FROM orders GROUP BY status").fetchall())
    s = spark.table("silver_orders_src")
    a = s.agg(F.count("*").alias("n"), F.sum("amount").alias("suma"),
              F.sum(F.col("is_deleted").cast("int")).alias("borr"), F.max("updated_at").alias("maxi")).first()
    est_l = {r["status"]: r["count"] for r in s.groupBy("status").count().collect()}
    fuente = {"filas": n, "suma": str(suma), "borrados": borr, "estados": est}
    lago = {"filas": a["n"], "suma": str(a["suma"]), "borrados": a["borr"], "estados": est_l}
    return {"iguales": fuente == lago, "fuente": fuente, "lago": lago,
            "max_fuente": maxi.isoformat(), "watermark": str(leer_watermark("orders"))}


pasos = {}

# COMMAND ----------

# 1) Carga inicial: sin watermark, trae todo.
pasos["1_inicial"] = {"ciclo": ciclo_incremental("INC-001"), "control": comparar_con_fuente()}
print(pasos["1_inicial"])

# COMMAND ----------

# 2) Reintentos: (a) exactamente el mismo lote otra vez; (b) otra corrida sin cambios en la fuente.
total_antes = spark.table("silver_orders_src").count()
re_merge = merge_silver_orders("INC-001")
pasos["2a_mismo_lote"] = {"merge": re_merge, "total_antes": total_antes,
                          "total_despues": spark.table("silver_orders_src").count()}
pasos["2b_sin_cambios"] = {"ciclo": ciclo_incremental("INC-002"), "control": comparar_con_fuente()}
print(pasos["2a_mismo_lote"], pasos["2b_sin_cambios"]["ciclo"])

# COMMAND ----------

# 3) Un día de actividad en la fuente y la corrida incremental que lo trae.
pasos["3_dia"] = {"mutar": mutar(seed=2), "ciclo": ciclo_incremental("INC-003"), "control": comparar_con_fuente()}
print(pasos["3_dia"])

# COMMAND ----------

# 4) Datos viejos no pisan nuevos: volver a aplicar el lote INICIAL (versiones viejas) después del día 2.
pasos["4_viejos"] = {"merge": merge_silver_orders("INC-001"), "control": comparar_con_fuente()}
print(pasos["4_viejos"])

# COMMAND ----------

# 5) Fuente caída: la carga se saltea y el watermark NO avanza. La corrida siguiente se pone al día.
wm_antes = str(leer_watermark("orders"))
m5 = mutar(seed=3)
activar_caos("server_error", 10, admin_token=ADMIN)
caida = ciclo_incremental("INC-004")
activar_caos("off", admin_token=ADMIN)
atrasado = comparar_con_fuente()
pasos["5_caida"] = {"mutar": m5, "ciclo": caida, "watermark_antes": wm_antes,
                    "watermark_despues": str(leer_watermark("orders")),
                    "lago_atrasado": {"iguales": atrasado["iguales"], "filas_fuente": atrasado["fuente"]["filas"],
                                      "filas_lago": atrasado["lago"]["filas"]}}
pasos["5_recupera"] = {"ciclo": ciclo_incremental("INC-005"), "control": comparar_con_fuente()}
print(pasos["5_caida"], pasos["5_recupera"])

# COMMAND ----------

# 6) ¿Para qué el row_number()? Un MERGE con el mismo pedido dos veces en el origen, sin deduplicar.
#    Se prueba en una tabla temporal que se borra al final: silver_orders_src no se toca.
spark.sql("DROP TABLE IF EXISTS _tmp_merge_prueba")
spark.sql("CREATE TABLE _tmp_merge_prueba AS SELECT * FROM silver_orders_src LIMIT 5")
una = spark.table("_tmp_merge_prueba").limit(1)
(una.withColumn("updated_at", F.col("updated_at") + F.expr("INTERVAL 1 MINUTE"))
    .unionByName(una.withColumn("updated_at", F.col("updated_at") + F.expr("INTERVAL 2 MINUTES")))
    .createOrReplaceTempView("origen_duplicado"))
try:
    spark.sql("""MERGE INTO _tmp_merge_prueba d USING origen_duplicado o ON d.order_id = o.order_id
                 WHEN MATCHED THEN UPDATE SET d.updated_at = o.updated_at""").collect()
    sin_dedup = "el MERGE pasó (inesperado)"
except Exception as e:
    sin_dedup = f"{type(e).__name__}: " + str(e).split("\n")[0][:220]
spark.sql("DROP TABLE IF EXISTS _tmp_merge_prueba")
pasos["6_sin_dedup"] = sin_dedup
print(sin_dedup)

# COMMAND ----------

dbutils.notebook.exit(json.dumps(pasos, default=str, ensure_ascii=False))

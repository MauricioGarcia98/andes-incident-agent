# Databricks notebook source
# MAGIC %run ./11_fuente_postgres

# COMMAND ----------

# Verificación del pipeline declarativo (Fase 19): ¿reproduce lo que hacía a mano la v2?
import json

from pyspark.sql import functions as F


def foto(tabla):
    a = spark.table(tabla).agg(F.count("*").alias("filas"), F.sum("amount").alias("suma"),
                               F.sum(F.col("is_deleted").cast("int")).alias("borrados"),
                               F.max("updated_at").alias("max_updated")).first().asDict()
    a["estados"] = {r["status"]: r["count"] for r in spark.table(tabla).groupBy("status").count().collect()}
    return {k: str(v) if k in ("suma", "max_updated") else v for k, v in a.items()}


with conectar() as con:
    n, suma, borr = con.execute("SELECT count(*), sum(amount), count(*) FILTER (WHERE is_deleted) FROM orders").fetchone()

ldp, v2 = foto("ldp_silver_orders"), foto("silver_orders_src")
solo_v2 = [r["order_id"] for r in spark.sql(
    "SELECT order_id FROM silver_orders_src EXCEPT SELECT order_id FROM ldp_silver_orders").collect()]
distintos = spark.sql("""SELECT count(*) AS n FROM silver_orders_src s JOIN ldp_silver_orders l USING (order_id)
                         WHERE s.amount <> l.amount OR s.status <> l.status OR s.updated_at <> l.updated_at""").first()["n"]
borrado_distinto = [r.asDict() for r in spark.sql("""SELECT order_id, s.is_deleted AS v2, l.is_deleted AS ldp
                         FROM silver_orders_src s JOIN ldp_silver_orders l USING (order_id)
                         WHERE s.is_deleted <> l.is_deleted ORDER BY order_id""").collect()]

# Qué hizo el contrato: filas de Bronze que no encajaron en el esquema, por lote.
rescatadas = [r.asDict() for r in spark.sql("""SELECT batch_id, count(*) AS filas,
                         count_if(_rescued_data IS NOT NULL) AS fuera_de_contrato,
                         first(_rescued_data, true) AS ejemplo
                         FROM ldp_bronze_orders GROUP BY batch_id HAVING fuera_de_contrato > 0 ORDER BY batch_id""").collect()]
bronze = spark.table("ldp_bronze_orders").agg(F.count("*").alias("filas"),
                                              F.countDistinct("batch_id").alias("lotes")).first().asDict()

# Las métricas de las expectations, del registro de eventos del pipeline.
exp = spark.sql("""
    SELECT explode(from_json(details:flow_progress.data_quality.expectations,
                   'array<struct<name:string,dataset:string,passed_records:long,failed_records:long>>')) AS e
    FROM event_log(TABLE(ldp_silver_orders))
    WHERE event_type = 'flow_progress' AND details:flow_progress.data_quality.expectations IS NOT NULL""")
expectations = [r.asDict() for r in exp.groupBy("e.name").agg(F.sum("e.passed_records").alias("pasaron"),
                                                              F.sum("e.failed_records").alias("fallaron")).collect()]

gold = spark.sql("""SELECT sum(pedidos) AS pedidos, sum(ventas) AS ventas FROM ldp_gold_ventas_diarias""").first().asDict()
gold_v2 = spark.sql("""SELECT count(*) AS pedidos, sum(amount) AS ventas FROM silver_orders_src WHERE NOT is_deleted""").first().asDict()

salida = {"fuente_neon": {"filas": n, "suma": str(suma), "borrados": borr}, "ldp_silver": ldp, "v2_silver": v2,
          "solo_en_v2": solo_v2, "filas_con_valores_distintos": distintos, "is_deleted_distinto": borrado_distinto,
          "bronze": bronze, "fuera_de_contrato_por_lote": rescatadas, "expectations": expectations,
          "gold_ldp": {k: str(v) for k, v in gold.items()}, "gold_desde_v2": {k: str(v) for k, v in gold_v2.items()}}
print(json.dumps(salida, indent=1, default=str, ensure_ascii=False))
dbutils.notebook.exit(json.dumps(salida, default=str, ensure_ascii=False))

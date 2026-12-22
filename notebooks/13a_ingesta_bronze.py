# Databricks notebook source
# MAGIC %run ./13_recolector

# COMMAND ----------

# Registrar cómo salió cada extracción. Es, para las fuentes, lo que ops_pipeline_runs es para el pipeline:
# la materia prima del agente cuando la causa de un incidente está en la extracción.
from pyspark.sql import functions as F

spark.sql("""CREATE TABLE IF NOT EXISTS ops_ingestion_runs (
    batch_id STRING, fuente STRING, estado STRING, filas BIGINT, paginas INT, reintentos INT,
    http_status INT, codigos_http STRING, error_message STRING, segundos DOUBLE, registrado_en TIMESTAMP)""")


def cargar_resumen_ingesta(batch_id):
    """Lee ingestion_runs.json del recolector y lo registra en ops_ingestion_runs (idempotente por lote)."""
    with open(f"{RAW}/{batch_id}/ingestion_runs.json") as f:
        resumen = json.load(f)
    spark.sql("DELETE FROM ops_ingestion_runs WHERE batch_id = :b", {"b": batch_id})
    ahora = dt.datetime.now(dt.timezone.utc)
    filas = [(batch_id, fuente, r["estado"], int(r.get("filas") or 0), int(r.get("paginas") or 0),
              int(r.get("reintentos") or 0), r.get("http_status"), ",".join(str(c) for c in r.get("codigos", [])),
              r.get("error"), float(r["segundos"]), ahora) for fuente, r in resumen.items()]
    schema = ("batch_id string, fuente string, estado string, filas long, paginas int, reintentos int, "
              "http_status int, codigos_http string, error_message string, segundos double, registrado_en timestamp")
    spark.createDataFrame(filas, schema).write.mode("append").saveAsTable("ops_ingestion_runs")
    return resumen

# COMMAND ----------

def ingest_api_raw(batch_id, fuente="orders"):
    """Lee el JSON crudo del volumen y lo guarda en bronze_raw_api sin interpretarlo."""
    ruta = f"{RAW}/{batch_id}/{fuente}.json"
    df = (spark.read.option("multiLine", True).json(ruta)
          .withColumn("batch_id", F.lit(batch_id))
          .withColumn("fuente", F.lit(fuente))
          .withColumn("ingested_at", F.current_timestamp()))
    if spark.catalog.tableExists("bronze_raw_api"):
        spark.sql("DELETE FROM bronze_raw_api WHERE batch_id = :b AND fuente = :f", {"b": batch_id, "f": fuente})
    df.write.mode("append").option("mergeSchema", "true").saveAsTable("bronze_raw_api")
    return df.count()

# COMMAND ----------

def bronze_orders_from_api(batch_id):
    """Convierte el JSON crudo de pedidos en filas tipadas de bronze_orders_src."""
    raw = spark.table("bronze_raw_api").where((F.col("batch_id") == F.lit(batch_id)) & (F.col("fuente") == F.lit("orders")))
    df = (raw.select(
            F.col("order_id").cast("string").alias("order_id"),
            F.col("customer_id").cast("string").alias("customer_id"),
            F.col("store_id").cast("string").alias("store_id"),
            F.to_timestamp("order_ts").alias("order_ts"),
            F.col("status").cast("string").alias("status"),
            F.col("amount").cast("decimal(12,2)").alias("amount"),
            F.col("is_deleted").cast("boolean").alias("is_deleted"),
            F.to_timestamp("updated_at").alias("updated_at"))
          .withColumn("batch_id", F.lit(batch_id))
          .withColumn("ingested_at", F.current_timestamp()))
    if spark.catalog.tableExists("bronze_orders_src"):
        spark.sql("DELETE FROM bronze_orders_src WHERE batch_id = :b", {"b": batch_id})
    df.write.mode("append").saveAsTable("bronze_orders_src")
    return df.count()


def ingestar_lote(batch_id):
    """Del volumen a Bronze: registra la extracción y, solo si salió bien, carga los datos."""
    resumen = cargar_resumen_ingesta(batch_id)
    cargado = {}
    for fuente, r in resumen.items():
        if r["estado"] == "SUCCESS":
            cargado[fuente] = ingest_api_raw(batch_id, fuente)
    if "orders" in cargado:
        cargado["bronze_orders_src"] = bronze_orders_from_api(batch_id)
    return {"estados": {f: r["estado"] for f, r in resumen.items()}, "filas_cargadas": cargado}

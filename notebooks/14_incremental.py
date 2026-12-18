# Databricks notebook source
# MAGIC %run ./13a_ingesta_bronze

# COMMAND ----------

# Las marcas de tiempo vuelven de Spark a Python SIN zona horaria, en la zona de la sesión.
# Fijamos UTC para que el watermark que le pasamos a la API signifique lo mismo que en la fuente.
spark.conf.set("spark.sql.session.timeZone", "UTC")

spark.sql("""CREATE TABLE IF NOT EXISTS ops_source_watermarks (
    fuente STRING, watermark TIMESTAMP, batch_id STRING, actualizado_en TIMESTAMP)""")

LOOKBACK_MIN = 10          # margen de seguridad: se pide desde (watermark - 10 minutos)
ORIGEN = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)


def _utc(valor):
    """Spark devuelve datetime sin zona (en la zona de la sesión, que fijamos en UTC): le ponemos la zona."""
    return valor.replace(tzinfo=dt.timezone.utc) if valor.tzinfo is None else valor


def leer_watermark(fuente):
    """El watermark tal cual está guardado (o None si nunca se cargó)."""
    fila = spark.sql("SELECT watermark FROM ops_source_watermarks WHERE fuente = :f", {"f": fuente}).first()
    return _utc(fila["watermark"]) if fila and fila["watermark"] is not None else None


def get_watermark(fuente):
    """Desde dónde pedir: el watermark menos el margen. Sin watermark, desde el origen (carga inicial)."""
    wm = leer_watermark(fuente)
    return ORIGEN if wm is None else wm - dt.timedelta(minutes=LOOKBACK_MIN)


def set_watermark(fuente, nuevo, batch_id):
    """Avanza el watermark. Nunca lo retrocede."""
    actual = leer_watermark(fuente)
    nuevo = _utc(nuevo)
    if actual is not None and nuevo <= actual:
        return f"watermark de {fuente} sin cambios ({actual.isoformat()})"
    spark.sql("DELETE FROM ops_source_watermarks WHERE fuente = :f", {"f": fuente})
    spark.createDataFrame([(fuente, nuevo, batch_id, dt.datetime.now(dt.timezone.utc))],
                          "fuente string, watermark timestamp, batch_id string, actualizado_en timestamp") \
        .write.mode("append").saveAsTable("ops_source_watermarks")
    return f"watermark de {fuente} -> {nuevo.isoformat()}"

# COMMAND ----------

from pyspark.sql.window import Window


def merge_silver_orders(batch_id):
    """Inserta o actualiza silver_orders_src por clave primaria. Repetir el mismo lote NO duplica,
    y una versión vieja NO pisa una más nueva."""
    spark.sql("""CREATE TABLE IF NOT EXISTS silver_orders_src (
        order_id STRING, customer_id STRING, store_id STRING, order_ts TIMESTAMP,
        status STRING, amount DECIMAL(12,2), is_deleted BOOLEAN, updated_at TIMESTAMP,
        batch_id STRING, merged_at TIMESTAMP)""")

    # Si el mismo pedido viene dos veces en el lote, nos quedamos con su versión más reciente.
    (spark.table("bronze_orders_src").where(F.col("batch_id") == F.lit(batch_id))
        .withColumn("_rn", F.row_number().over(Window.partitionBy("order_id").orderBy(F.col("updated_at").desc())))
        .where(F.col("_rn") == 1).drop("_rn")
        .createOrReplaceTempView("cambios"))

    m = spark.sql("""
        MERGE INTO silver_orders_src AS destino
        USING cambios AS origen
          ON destino.order_id = origen.order_id
        WHEN MATCHED AND origen.updated_at > destino.updated_at THEN UPDATE SET
          destino.customer_id = origen.customer_id, destino.store_id = origen.store_id,
          destino.order_ts = origen.order_ts, destino.status = origen.status,
          destino.amount = origen.amount, destino.is_deleted = origen.is_deleted,
          destino.updated_at = origen.updated_at, destino.batch_id = origen.batch_id,
          destino.merged_at = current_timestamp()
        WHEN NOT MATCHED THEN INSERT (order_id, customer_id, store_id, order_ts, status,
                                      amount, is_deleted, updated_at, batch_id, merged_at)
          VALUES (origen.order_id, origen.customer_id, origen.store_id, origen.order_ts,
                  origen.status, origen.amount, origen.is_deleted, origen.updated_at,
                  origen.batch_id, current_timestamp())
    """).first()
    return {"actualizadas": m["num_updated_rows"], "insertadas": m["num_inserted_rows"]}

# COMMAND ----------

def ciclo_incremental(batch_id, fuente="orders", controles=()):
    """Un ciclo completo: watermark -> recolectar lo nuevo -> controles -> Bronze -> MERGE en Silver -> avanzar el watermark.
    Si la extracción no salió bien, o falla un control, NO carga Silver y el watermark NO avanza
    (la próxima corrida vuelve a pedir lo mismo). `controles`: funciones (batch_id) -> (ok, detalle)
    que miran el JSON crudo ANTES de Bronze; ver Fase 15."""
    desde = get_watermark(fuente)
    resumen = recolectar(batch_id, updated_since=desde.isoformat(), fuentes=((fuente, f"/{fuente}"),))
    estado = resumen[fuente]["estado"]
    if estado == "SUCCESS":
        for control in controles:
            ok, detalle = control(batch_id)
            if not ok:
                cargar_resumen_ingesta(batch_id)   # la extracción queda registrada, pero nada entra a Bronze
                return {"batch_id": batch_id, "estado": "BLOCKED_BY_CONTROL", "control": control.__name__,
                        "detalle": detalle, "desde": desde.isoformat(), "watermark": str(leer_watermark(fuente))}

    carga = ingestar_lote(batch_id)
    if estado != "SUCCESS":
        return {"batch_id": batch_id, "estado": "SKIPPED_BY_INGESTION", "extraccion": estado,
                "desde": desde.isoformat(), "watermark": str(leer_watermark(fuente))}

    merge = merge_silver_orders(batch_id)
    maximo = spark.sql("SELECT max(updated_at) AS m FROM bronze_orders_src WHERE batch_id = :b",
                       {"b": batch_id}).first()["m"]
    mensaje = set_watermark(fuente, maximo, batch_id) if maximo is not None else "lote vacío: watermark sin cambios"
    return {"batch_id": batch_id, "estado": "SUCCESS", "desde": desde.isoformat(),
            "filas_traidas": carga["filas_cargadas"].get("bronze_orders_src", 0), **merge,
            "silver_total": spark.table("silver_orders_src").count(), "watermark": mensaje}

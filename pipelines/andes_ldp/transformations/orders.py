# Pipeline declarativo de la v3 (Fase 19): Bronze -> Silver -> Gold de PEDIDOS, desde los JSON crudos
# que deja el recolector de la v2 en el volumen (raw/<lote>/orders.json).
# Lo declarativo: decís QUÉ tabla querés y con qué reglas; Lakeflow decide el orden, el estado y los reintentos.
import sys

from pyspark import pipelines as dp
from pyspark.sql import functions as F

# La lógica pura (contrato en YAML) vive en src/: el bundle pasa la raíz del repo como configuración.
RAIZ = spark.conf.get("andes.raiz")
sys.path.insert(0, f"{RAIZ}/src")
from andes_agent.contrato import cargar, reglas_de_valores  # noqa: E402

CONTRATO = cargar(f"{RAIZ}/contracts/orders.yml")
RAW = spark.conf.get("andes.raw")

# Esquema EXPLÍCITO, sacado del contrato: el tipo "de verdad" de cada campo. Lo que no encaje
# (por ejemplo amount como texto) no se convierte en silencio: va a la columna _rescued_data.
_SPARK = {"string": "string", "double": "double", "boolean": "boolean"}
ESQUEMA = ", ".join(f"{c} {_SPARK[r['tipos_json'][0]]}" for c, r in CONTRATO["campos"].items())

# Las reglas del contrato como expectations. La de tipos usa _rescued_data.
REGLAS = {"contrato_tipos": "_rescued_data IS NULL", **reglas_de_valores(CONTRATO)}


@dp.table(name="ldp_bronze_orders",
          comment="Pedidos tal como llegaron de la API, con el lote y el archivo de origen. Incremental (Auto Loader).")
def ldp_bronze_orders():
    return (spark.readStream.format("cloudFiles")
            .option("cloudFiles.format", "json")
            .option("multiLine", "true")
            .option("rescuedDataColumn", "_rescued_data")
            .schema(ESQUEMA)
            .load(f"{RAW}/*/orders.json")
            .withColumn("archivo", F.col("_metadata.file_path"))
            .withColumn("batch_id", F.regexp_extract("archivo", r"/raw/([^/]+)/orders\.json$", 1))
            .withColumn("ingested_at", F.current_timestamp()))


@dp.temporary_view(name="ldp_orders_validos")
@dp.expect_all_or_drop(REGLAS)
def ldp_orders_validos():
    """Solo lo que cumple el contrato sigue a Silver. Lo descartado queda contado en el registro de eventos."""
    return (spark.readStream.table("ldp_bronze_orders")
            .withColumn("order_ts", F.to_timestamp("order_ts"))
            .withColumn("updated_at", F.to_timestamp("updated_at"))
            .withColumn("amount", F.col("amount").cast("decimal(12,2)")))


# Silver: una fila por pedido, la versión más nueva (SCD tipo 1). AUTO CDC hace lo mismo que el MERGE
# de la Fase 14 (dedup + "solo si es más nuevo"), pero declarado en 5 líneas.
dp.create_streaming_table("ldp_silver_orders", comment="Un pedido por fila, versión más reciente (SCD1).")
dp.create_auto_cdc_flow(
    target="ldp_silver_orders",
    source="ldp_orders_validos",
    keys=["order_id"],
    sequence_by=F.col("updated_at"),
    except_column_list=["_rescued_data", "archivo", "ingested_at"],
    stored_as_scd_type=1,
)


@dp.materialized_view(name="ldp_gold_ventas_diarias", comment="Ventas por día y tienda, solo pedidos vigentes.")
def ldp_gold_ventas_diarias():
    return (spark.read.table("ldp_silver_orders").where(~F.col("is_deleted"))
            .groupBy(F.to_date("order_ts").alias("fecha"), "store_id")
            .agg(F.count("*").alias("pedidos"), F.sum("amount").alias("ventas")))

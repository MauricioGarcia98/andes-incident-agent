# Fase 20: clientes con HISTORIAL (SCD tipo 2). Si un cliente se muda, no se pisa la ciudad vieja:
# se cierra su versión (__END_AT) y se abre una nueva. Así un reporte de "ventas por ciudad del cliente
# al momento de la compra" sigue dando lo mismo aunque el cliente se mude después.
from pyspark import pipelines as dp
from pyspark.sql import functions as F

RAW = spark.conf.get("andes.raw")


@dp.table(name="ldp_bronze_customers", comment="Clientes tal como llegaron de la API, con el lote de origen.")
def ldp_bronze_customers():
    return (spark.readStream.format("cloudFiles")
            .option("cloudFiles.format", "json")
            .option("multiLine", "true")
            .option("rescuedDataColumn", "_rescued_data")
            .schema("customer_id string, email string, city string, is_deleted boolean, updated_at string")
            .load(f"{RAW}/*/customers.json")
            .withColumn("batch_id", F.regexp_extract(F.col("_metadata.file_path"), r"/raw/([^/]+)/customers\.json$", 1))
            .withColumn("updated_at", F.to_timestamp("updated_at")))


@dp.temporary_view(name="ldp_customers_validos")
@dp.expect_all_or_drop({"customer_id_no_nulo": "customer_id IS NOT NULL", "tipos": "_rescued_data IS NULL",
                        "updated_at_no_nulo": "updated_at IS NOT NULL"})
def ldp_customers_validos():
    return spark.readStream.table("ldp_bronze_customers")


dp.create_streaming_table("ldp_dim_customers",
                          comment="Dimensión de clientes con historial (SCD2): una fila por versión, con __START_AT y __END_AT.")
dp.create_auto_cdc_flow(
    target="ldp_dim_customers",
    source="ldp_customers_validos",
    keys=["customer_id"],
    sequence_by=F.col("updated_at"),
    except_column_list=["_rescued_data", "batch_id"],
    stored_as_scd_type=2,
    track_history_column_list=["city", "email", "is_deleted"],   # cambiar SOLO updated_at no abre versión nueva
)

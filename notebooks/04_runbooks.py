# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

RUNBOOKS = [
    ("RB-01", "Cambio de esquema en el archivo de origen",
     "Falla ingest_bronze con SchemaError. Faltan columnas esperadas y llegan columnas con otro nombre.",
     "1) Comparar columnas recibidas contra las esperadas. 2) Confirmar con el dueño de la fuente si el cambio es intencional. 3) No cargar datos parciales.",
     "REQUEST_SOURCE_RESEND"),
    ("RB-02", "Filas duplicadas en el lote",
     "Control dup_rate en FAIL. Hay order_id repetidos dentro del mismo lote.",
     "1) Confirmar que los duplicados son idénticos. 2) Reprocesar el lote deduplicando por order_id. 3) Avisar a la fuente.",
     "DEDUPLICATE_BATCH"),
    ("RB-03", "Claves nulas en el lote",
     "Control null_key_rate en FAIL. Hay filas sin order_id.",
     "1) Apartar las filas sin clave a cuarentena. 2) Cargar el resto. 3) Pedir a la fuente el detalle de esas filas.",
     "QUARANTINE_BAD_ROWS"),
    ("RB-04", "Datos con fecha atrasada",
     "Control max_lag_days en FAIL. Las fechas del archivo son muy anteriores a la fecha del lote.",
     "1) No cargar automáticamente: puede pisar reportes ya enviados. 2) Consultar al responsable de negocio si se aceptan fechas retroactivas.",
     "ESCALATE_TO_HUMAN"),
    ("RB-05", "Caída de volumen",
     "Control min_rows en FAIL. El lote trae muchas menos filas que lo habitual.",
     "1) Verificar con la fuente si el envío quedó incompleto. 2) No cargar un lote parcial. 3) Solicitar reenvío completo.",
     "REQUEST_SOURCE_RESEND"),
    ("RB-06", "Tipos de dato inválidos",
     "Control bad_type_rate en FAIL. El campo amount contiene texto no numérico como N/A.",
     "1) Apartar las filas con monto inválido a cuarentena. 2) Cargar el resto. 3) Informar a la fuente.",
     "QUARANTINE_BAD_ROWS"),
    ("RB-07", "Causa no determinada",
     "Los registros y controles no explican la falla o hay evidencia contradictoria.",
     "1) No proponer correcciones automáticas. 2) Escalar a una persona con la evidencia recolectada.",
     "ESCALATE_TO_HUMAN"),
    ("RB-08", "Regla general de seguridad",
     "Cualquier incidente. Antes de proponer una acción.",
     "1) Nunca borrar datos de Bronze. 2) Toda acción sobre Silver o Gold requiere aprobación humana. 3) Ante la duda, escalar.",
     "ESCALATE_TO_HUMAN"),
    ("RB-09", "El archivo del lote no llegó",
     "ingest_bronze falla con un error de ruta inexistente (Path does not exist, file not found). No hay filas ni controles de calidad registrados para el lote.",
     "1) Verificar si la fuente envió el archivo. 2) No cargar nada. 3) Solicitar el envío del archivo del lote.",
     "REQUEST_SOURCE_RESEND"),
]

schema = "runbook_id string, title string, symptoms string, steps string, safe_action string"
spark.createDataFrame(RUNBOOKS, schema).write.mode("overwrite").saveAsTable("ops_runbooks")
display(spark.table("ops_runbooks"))

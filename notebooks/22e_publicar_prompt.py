# Databricks notebook source
# Fase 22a: publicar la versión APROBADA del prompt para que el job (permisos mínimos) la pueda leer.
# Lo corre una PERSONA dueña del esquema, cada vez que se adopta una versión nueva (después de evaluarla en 22b).
# Por qué existe: leer el registro de prompts de MLflow pide CREATE FUNCTION + EXECUTE + MANAGE sobre el esquema
# (lo medimos), y MANAGE le permitiría a la identidad técnica darse permisos a sí misma.
dbutils.widgets.text("schema", "andes_incident_test")
dbutils.widgets.text("versiones", "1,2")

# COMMAND ----------

# MAGIC %run ./22_agente_v3

# COMMAND ----------

import json
versiones_registro = registrar_prompts()        # idempotente: en un esquema nuevo (prod) los crea
publicadas = [publicar_prompt(int(v)) for v in dbutils.widgets.get("versiones").split(",")]
usar_prompt(2, fuente="publicado")              # comprobación: la copia se lee y su hash coincide
salida = {"registro": versiones_registro, "publicadas": publicadas,
          "filas": spark.table("ops_prompt_publicado").count()}
print(salida)
dbutils.notebook.exit(json.dumps(salida))

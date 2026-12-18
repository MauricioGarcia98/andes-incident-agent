# Databricks notebook source
# Fase 17b: preparar un entorno NUEVO desde cero (por ejemplo prod: andes_incident_prod).
# Lo corre una PERSONA (dueña del esquema), una sola vez. Después, los jobs corren con la identidad técnica,
# que solo puede leer y escribir: no crear esquemas ni volúmenes.
# Freno: el esquema hay que pasarlo explícito. Con la cajita vacía no hace nada (así no pisás dev por error).
dbutils.widgets.text("schema", "")
assert dbutils.widgets.get("schema").strip(), "Pasá el esquema explícito en el widget 'schema' (ej.: andes_incident_prod)"

# COMMAND ----------

# MAGIC %run ./01_setup_tables

# COMMAND ----------

# MAGIC %run ./04_runbooks

# COMMAND ----------

# MAGIC %run ./22_agente_v3

# COMMAND ----------

import json

assert SCHEMA == dbutils.widgets.get("schema").strip(), f"00_config tomó {SCHEMA}: no sigo"
n_runbooks = cargar_runbooks_fuentes()            # los 9 de la v1 + los 6 de fuentes
usar_runbooks("v2")                               # la versión adoptada en la Fase 22b
registrar_prompts()                               # el prompt v1 y v2 en el registro de ESTE esquema
publicados = [publicar_prompt(v) for v in (1, 2)] # y su copia para el job (Fase 22a)
tablas = sorted(r.tableName for r in spark.sql(f"SHOW TABLES IN {CATALOG}.{SCHEMA}").collect())
salida = {"esquema": f"{CATALOG}.{SCHEMA}", "runbooks": n_runbooks, "prompts_publicados": publicados, "tablas": tablas,
          "volumen_landing": "landing" in [r[1] for r in spark.sql(f"SHOW VOLUMES IN {CATALOG}.{SCHEMA}").collect()]}
print(salida)
dbutils.notebook.exit(json.dumps(salida))

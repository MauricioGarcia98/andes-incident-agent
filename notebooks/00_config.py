# Databricks notebook source
# 0) Instalar el cliente de modelos SOLO si falta (ver explicación en la guía).
#    Si instaláramos y reiniciáramos siempre, cada "%run ./00_config" encadenado
#    borraría lo que definieron los notebooks anteriores.
import importlib.util, subprocess, sys
if importlib.util.find_spec("openai") is None or importlib.util.find_spec("httpx") is None:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "openai", "httpx"])
    dbutils.library.restartPython()

# COMMAND ----------

from databricks.sdk import WorkspaceClient

# 1) Dónde van a vivir tus datos
CATALOG = "workspace"
SCHEMA = "andes_incident_test"

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
spark.sql(f"USE CATALOG {CATALOG}")
spark.sql(f"USE SCHEMA {SCHEMA}")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.{SCHEMA}.landing")
LANDING = f"/Volumes/{CATALOG}/{SCHEMA}/landing"

# 2) Qué modelos de IA vas a usar (los elegiste en la Fase 0)
MODEL = "databricks-meta-llama-3-3-70b-instruct"
EMB_MODEL = "databricks-qwen3-embedding-0-6b"

# 3) Cliente para hablar con esos modelos
w = WorkspaceClient()
client = w.serving_endpoints.get_open_ai_client()

print("Catálogo:", CATALOG, "| Esquema:", SCHEMA)
print("Carpeta de archivos:", LANDING)
print("Modelo de chat:", MODEL, "| Embeddings:", EMB_MODEL)

# Databricks notebook source
# 0) Instalar lo que falta SOLO si falta (ver explicación en la guía):
#    el cliente de modelos (openai + httpx), MLflow 3 (trazas y evaluación)
#    y, desde la v2, psycopg (el cliente de PostgreSQL para la fuente en Neon).
#    Si instaláramos y reiniciáramos siempre, cada "%run ./00_config" encadenado
#    borraría lo que definieron los notebooks anteriores.
import importlib.metadata as md, subprocess, sys

def _falta(paquete, version_minima=None):
    try:
        v = md.version(paquete)
    except md.PackageNotFoundError:
        return True
    return version_minima is not None and int(v.split(".")[0]) < version_minima

if _falta("openai") or _falta("httpx") or _falta("mlflow", 3) or _falta("psycopg"):
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q",
                           "openai", "httpx", "mlflow>=3", "psycopg[binary]"])
    dbutils.library.restartPython()

# COMMAND ----------

from databricks.sdk import WorkspaceClient

# 1) Dónde van a vivir tus datos
CATALOG = "workspace"
SCHEMA = "andes_incident_test"
# v3: un Job desplegado con el bundle puede pasar otro esquema como parámetro "schema" (entorno dev/prod).
# Sin ese parámetro (v1, v2, o corriendo a mano) queda el de siempre.
try:
    SCHEMA = dbutils.widgets.get("schema") or SCHEMA
except Exception:
    pass

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
spark.sql(f"USE CATALOG {CATALOG}")
spark.sql(f"USE SCHEMA {SCHEMA}")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.{SCHEMA}.landing")
LANDING = f"/Volumes/{CATALOG}/{SCHEMA}/landing"

# 2) Qué modelos de IA vas a usar (los elegiste en la Fase 0)
MODEL = "databricks-gpt-oss-20b"
EMB_MODEL = "databricks-qwen3-embedding-0-6b"

# 3) Cliente para hablar con esos modelos
w = WorkspaceClient()
client = w.serving_endpoints.get_open_ai_client()

print("Catálogo:", CATALOG, "| Esquema:", SCHEMA)
print("Carpeta de archivos:", LANDING)
print("Modelo de chat:", MODEL, "| Embeddings:", EMB_MODEL)

# Databricks notebook source
from databricks.sdk import WorkspaceClient

# 1) Dónde van a vivir tus datos
CATALOG = "workspace"
SCHEMA = "andes_incidentes"

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
spark.sql(f"USE CATALOG {CATALOG}")
spark.sql(f"USE SCHEMA {SCHEMA}")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.{SCHEMA}.landing")
LANDING = f"/Volumes/{CATALOG}/{SCHEMA}/landing"

# 2) Qué modelos de IA vas a usar (los elegiste en la Fase 0)
MODEL = "PEGÁ_ACÁ_EL_NOMBRE_DEL_MODELO_DE_CHAT"
EMB_MODEL = "PEGÁ_ACÁ_EL_NOMBRE_DEL_MODELO_DE_EMBEDDINGS"

# 3) Cliente para hablar con esos modelos
w = WorkspaceClient()
client = w.serving_endpoints.get_open_ai_client()

print("Catálogo:", CATALOG, "| Esquema:", SCHEMA)
print("Carpeta de archivos:", LANDING)
print("Modelo de chat:", MODEL, "| Embeddings:", EMB_MODEL)

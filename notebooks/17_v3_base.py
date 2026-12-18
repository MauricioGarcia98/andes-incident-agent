# Databricks notebook source
# MAGIC %run ./16_agente_fuentes

# COMMAND ----------

# v3: la lógica pura vive en src/andes_agent (probada con pytest, Fase 18). Acá la hacemos importable.
# El bundle sube el repo así:  <raíz>/notebooks/este_notebook  y  <raíz>/src/andes_agent/...
import os
import sys


def _raiz_del_repo():
    ruta = dbutils.notebook.entry_point.getDbutils().notebook().getContext().notebookPath().get()
    return "/Workspace" + os.path.dirname(os.path.dirname(ruta))


RAIZ = _raiz_del_repo()
if f"{RAIZ}/src" not in sys.path:
    sys.path.insert(0, f"{RAIZ}/src")

import andes_agent
from andes_agent import contrato as contrato_lib, diagnostico, reconciliacion as rec_lib, sql_guard, watermark as wm_lib

print("andes_agent", andes_agent.__version__, "desde", RAIZ, "| esquema", SCHEMA)

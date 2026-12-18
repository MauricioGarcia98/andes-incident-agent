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

# COMMAND ----------

# Fase 21: el contrato sale del YAML (contracts/orders.yml), el MISMO que usa el pipeline declarativo.
# Reemplaza al CONTRATO_ORDERS escrito en Python de la Fase 15: una sola definición, dos usos.
CONTRATO = contrato_lib.cargar(f"{RAIZ}/contracts/orders.yml")


def verificar_contrato(batch_id):
    """Igual que en la Fase 15 (mismo nombre, misma salida), pero las reglas vienen del YAML."""
    df = spark.read.option("multiLine", True).json(f"{RAW}/{batch_id}/orders.json")
    if not df.columns:
        return True, "lote vacío: nada que verificar"
    filas = contrato_lib.verificar_esquema(dict(df.dtypes), CONTRATO)
    # Las reglas de valores solo tienen sentido si el tipo está bien (si amount es texto, ">= 0" no aplica).
    tipos_ok = all(f[1] == "PASS" for f in filas)
    if tipos_ok:
        for nombre, expr in contrato_lib.reglas_de_valores(CONTRATO).items():
            fuera = df.where(f"NOT ({expr}) OR ({expr}) IS NULL").count()
            filas.append((f"contrato_{nombre}", "PASS" if fuera == 0 else "FAIL", float(fuera), 0.0,
                          f"{fuera} filas no cumplen: {expr}"))
    spark.sql("DELETE FROM ops_dq_results WHERE batch_id = :b AND check_name LIKE 'contrato_%'", {"b": batch_id})
    ahora = dt.datetime.now(dt.timezone.utc)
    spark.createDataFrame([(batch_id, *f, ahora) for f in filas],
                          "batch_id string, check_name string, status string, metric double, threshold double, "
                          "detail string, checked_at timestamp").write.mode("append").saveAsTable("ops_dq_results")
    fallas = [f"{f[0]}: {f[4]}" for f in filas if f[1] == "FAIL"]
    return (not fallas), ("; ".join(fallas) if fallas else f"{len(filas)} controles en PASS (contrato v{CONTRATO['version']})")

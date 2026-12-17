# Databricks notebook source
# Verificación de la Fase 2 (no es parte del tutorial). Devuelve un JSON con lo medido.
import csv, json, hashlib
LANDING = "/Volumes/workspace/andes_incident_test/landing"
sc = spark.table("workspace.andes_incident_test.ops_scenarios").collect()
res = {"filas_ops_scenarios": len(sc),
       "sanos": sum(r.fault is None for r in sc),
       "por_falla": {}, "ids_unicos": len({r.batch_id for r in sc}) == len(sc), "lotes": {}}
for r in sc:
    res["por_falla"][str(r.fault)] = res["por_falla"].get(str(r.fault), 0) + 1
for r in sorted(sc, key=lambda r: r.batch_id):
    with open(f"{LANDING}/{r.batch_id}/orders.csv") as f:
        datos = f.read()
    filas = list(csv.DictReader(datos.splitlines()))
    cols = list(filas[0].keys())
    amount = "amount" if "amount" in cols else "total_amount"
    res["lotes"][r.batch_id] = {
        "fault": r.fault, "filas": len(filas), "cols": ",".join(cols),
        "ids_vacios": sum(not x["order_id"] for x in filas),
        "duplicados": len(filas) - len({tuple(x.values()) for x in filas}),
        "na": sum(x[amount] == "N/A" for x in filas),
        "fechas": sorted({x["order_date"] for x in filas})[:2],
        "md5": hashlib.md5(datos.encode()).hexdigest()[:10],
    }
dbutils.notebook.exit(json.dumps(res))

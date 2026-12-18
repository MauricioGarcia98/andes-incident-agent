# Databricks notebook source
# MAGIC %run ./17_v3_base

# COMMAND ----------

# Fase 21: el contrato YAML contra lotes REALES que ya conocemos (sin modelo, sin tocar la fuente).
# Se verifica sobre copias del lote con otro id, para no pisar los resultados de los lotes originales.
import json
import shutil

casos = {"INC-008": "sano (Fase 15)", "S-20261218-04": "amount como texto (Fase 16)", "INC-007": "amount como texto (Fase 15)"}
resultado = {}
for lote, que in casos.items():
    copia = f"V3C-{lote}"
    os.makedirs(f"{RAW}/{copia}", exist_ok=True)
    shutil.copy(f"{RAW}/{lote}/orders.json", f"{RAW}/{copia}/orders.json")
    ok, detalle = verificar_contrato(copia)
    resultado[lote] = {"que_es": que, "ok": ok, "detalle": detalle}

# Un lote fabricado con un valor fuera de la lista de estados y un importe negativo.
filas = json.load(open(f"{RAW}/INC-008/orders.json"))[:20]
filas[0]["status"], filas[1]["amount"] = "refunded", -5.0
os.makedirs(f"{RAW}/V3C-valores", exist_ok=True)
json.dump(filas, open(f"{RAW}/V3C-valores/orders.json", "w"))
ok, detalle = verificar_contrato("V3C-valores")
resultado["valores_fabricados"] = {"que_es": "status 'refunded' y amount -5", "ok": ok, "detalle": detalle}

# Limpieza: estos lotes son solo de la prueba.
for f in dbutils.fs.ls(RAW):
    if f.name.startswith("V3C-"):
        dbutils.fs.rm(f.path, True)
spark.sql("DELETE FROM ops_dq_results WHERE batch_id LIKE 'V3C-%'")
print(json.dumps(resultado, indent=1, ensure_ascii=False))
dbutils.notebook.exit(json.dumps(resultado, ensure_ascii=False))

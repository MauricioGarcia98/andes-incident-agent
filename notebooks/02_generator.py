# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

import csv
import datetime as dt
import os
import random

STORES = [f"S{n:02d}" for n in range(1, 9)]
FAULTS = ["schema_drift", "duplicates", "null_keys", "late_data", "volume_drop", "bad_type"]

# Respuesta correcta conocida para cada falla: (causa raíz, acción)
EXPECTED = {
    "schema_drift": ("schema_drift", "REQUEST_SOURCE_RESEND"),
    "duplicates": ("duplicates", "DEDUPLICATE_BATCH"),
    "null_keys": ("null_keys", "QUARANTINE_BAD_ROWS"),
    "late_data": ("late_data", "ESCALATE_TO_HUMAN"),
    "volume_drop": ("volume_drop", "REQUEST_SOURCE_RESEND"),
    "bad_type": ("bad_type", "QUARANTINE_BAD_ROWS"),
}

# COMMAND ----------

def make_batch(batch_id, day, fault=None, n_rows=1000, seed=0):
    """Genera un CSV de ventas del día `day`. Si `fault` no es None, lo rompe a propósito."""
    rnd = random.Random(seed)
    rows = [
        {
            "order_id": f"{day:%Y%m%d}-{i:05d}",
            "store_id": rnd.choice(STORES),
            "order_date": day.isoformat(),
            "customer_id": f"C{rnd.randint(1, 5000):05d}",
            "amount": round(rnd.uniform(5, 300), 2),
        }
        for i in range(n_rows)
    ]
    cols = ["order_id", "store_id", "order_date", "customer_id", "amount"]

    if fault == "duplicates":
        rows += rnd.sample(rows, int(0.08 * n_rows))
    elif fault == "null_keys":
        for r in rnd.sample(rows, int(0.03 * n_rows)):
            r["order_id"] = ""
    elif fault == "late_data":
        for r in rows:
            r["order_date"] = (day - dt.timedelta(days=5)).isoformat()
    elif fault == "volume_drop":
        rows = rows[:40]
    elif fault == "bad_type":
        for r in rnd.sample(rows, int(0.10 * n_rows)):
            r["amount"] = "N/A"
    elif fault == "schema_drift":
        for r in rows:
            r["total_amount"] = r.pop("amount")
        cols = ["order_id", "store_id", "order_date", "customer_id", "total_amount"]

    folder = f"{LANDING}/{batch_id}"
    os.makedirs(folder, exist_ok=True)
    with open(f"{folder}/orders.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        writer.writerows(rows)
    return folder

# COMMAND ----------

scenarios = []   # lista de (batch_id, fault)
day0 = dt.date(2026, 11, 1)

# 6 lotes sanos
for k in range(6):
    day = day0 + dt.timedelta(days=k)
    bid = f"B-{day:%Y%m%d}-ok"
    make_batch(bid, day, fault=None, seed=k)
    scenarios.append((bid, None))

# 24 lotes con falla: 4 variantes de cada tipo
for v in range(4):
    for k, fault in enumerate(FAULTS):
        day = day0 + dt.timedelta(days=10 + v * 6 + k)
        bid = f"B-{day:%Y%m%d}-{fault[:3]}"
        make_batch(bid, day, fault=fault, seed=100 + v * 10 + k)
        scenarios.append((bid, fault))

print(len(scenarios), "lotes generados")

# COMMAND ----------

rows = []
for bid, fault in scenarios:
    cause, action = EXPECTED.get(fault, (None, None))
    rows.append((bid, fault, cause, action))

schema = "batch_id string, fault string, expected_root_cause string, expected_action string"
spark.createDataFrame(rows, schema).write.mode("overwrite").saveAsTable("ops_scenarios")
display(spark.table("ops_scenarios").orderBy("batch_id"))

# COMMAND ----------

lote = [b for b, f in scenarios if f == "null_keys"][0]
with open(f"{LANDING}/{lote}/orders.csv") as f:
    for i, line in enumerate(f):
        print(line.strip())
        if i >= 5:
            break
print("Archivo:", f"{LANDING}/{lote}/orders.csv")

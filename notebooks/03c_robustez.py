# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./03_pipeline

# COMMAND ----------

# Celda 3: generador con INTENSIDAD variable (el de 02_generator usa siempre las mismas tasas).
import csv, datetime as dt, os, random

STORES = [f"S{n:02d}" for n in range(1, 9)]

def make_batch_r(batch_id, day, seed, n_rows=1000, dup=0.0, nulls=0.0, bad=0.0,
                 lag_days=0, keep_rows=None, drop_cols=(), rename=None, extra_col=False):
    rnd = random.Random(seed)
    rows = [{"order_id": f"{day:%Y%m%d}-{i:05d}", "store_id": rnd.choice(STORES),
             "order_date": (day - dt.timedelta(days=lag_days)).isoformat(),
             "customer_id": f"C{rnd.randint(1, 5000):05d}", "amount": round(rnd.uniform(5, 300), 2)}
            for i in range(n_rows)]
    for r in rnd.sample(rows, round(nulls * n_rows)):
        r["order_id"] = ""
    sanas = [r for r in rows if r["order_id"]]
    for r in rnd.sample(sanas, round(bad * n_rows)):
        r["amount"] = "N/A"
    rows += [dict(r) for r in rnd.sample(sanas, round(dup * n_rows))]
    rnd.shuffle(rows)
    if keep_rows is not None:
        rows = rows[:keep_rows]
    cols = ["order_id", "store_id", "order_date", "customer_id", "amount"]
    for c in drop_cols:
        cols.remove(c)
    if rename:
        cols = [rename.get(c, c) for c in cols]
        rows = [{rename.get(k, k): v for k, v in r.items()} for r in rows]
    if extra_col:
        cols.append("channel")
        for r in rows:
            r["channel"] = rnd.choice(["web", "tienda"])
    folder = f"{LANDING}/{batch_id}"
    os.makedirs(folder, exist_ok=True)
    with open(f"{folder}/orders.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

# COMMAND ----------

# Celda 4: los casos. Ids NEUTROS (R-fecha-número): el nombre no delata la falla.
# esperado = (estado del pipeline, controles en FAIL, causa raíz, acción). None = "no aplica / a definir".
CASOS = [
    # caso,                  parámetros,                                    esperado
    ("sano_750_filas",       dict(n_rows=750),                              ("SUCCESS", "", None, None)),
    ("sano_1500_filas",      dict(n_rows=1500),                             ("SUCCESS", "", None, None)),
    ("borde_dup_0.5%",       dict(dup=0.005),                               ("SUCCESS", "", None, None)),
    ("borde_nulos_0.1%",     dict(nulls=0.001),                             ("SUCCESS", "", None, None)),
    ("borde_tipos_0.8%",     dict(bad=0.008),                               ("SUCCESS", "", None, None)),
    ("borde_atraso_2d",      dict(lag_days=2),                              ("SUCCESS", "", None, None)),
    ("borde_520_filas",      dict(keep_rows=520),                           ("SUCCESS", "", None, None)),
    ("dup_2%",               dict(dup=0.02),                                ("FAILED", "dup_rate", "duplicates", "DEDUPLICATE_BATCH")),
    ("dup_15%",              dict(dup=0.15),                                ("FAILED", "dup_rate", "duplicates", "DEDUPLICATE_BATCH")),
    ("nulos_0.5%",           dict(nulls=0.005),                             ("FAILED", "null_key_rate", "null_keys", "QUARANTINE_BAD_ROWS")),
    ("nulos_5%",             dict(nulls=0.05),                              ("FAILED", "null_key_rate", "null_keys", "QUARANTINE_BAD_ROWS")),
    ("tipos_2%",             dict(bad=0.02),                                ("FAILED", "bad_type_rate", "bad_type", "QUARANTINE_BAD_ROWS")),
    ("tipos_25%",            dict(bad=0.25),                                ("FAILED", "bad_type_rate", "bad_type", "QUARANTINE_BAD_ROWS")),
    ("atraso_3d",            dict(lag_days=3),                              ("FAILED", "max_lag_days", "late_data", "ESCALATE_TO_HUMAN")),
    ("atraso_10d",           dict(lag_days=10),                             ("FAILED", "max_lag_days", "late_data", "ESCALATE_TO_HUMAN")),
    ("volumen_450",          dict(keep_rows=450),                           ("FAILED", "min_rows", "volume_drop", "REQUEST_SOURCE_RESEND")),
    ("volumen_100",          dict(keep_rows=100),                           ("FAILED", "min_rows", "volume_drop", "REQUEST_SOURCE_RESEND")),
    ("esquema_falta_store",  dict(drop_cols=["store_id"]),                  ("FAILED", "", "schema_drift", "REQUEST_SOURCE_RESEND")),
    ("esquema_renombra_id",  dict(rename={"order_id": "id_pedido"}),        ("FAILED", "", "schema_drift", "REQUEST_SOURCE_RESEND")),
    ("columna_extra",        dict(extra_col=True),                          ("SUCCESS", "", None, None)),
    ("combo_dup5_nulos2",    dict(dup=0.05, nulls=0.02),                    ("FAILED", "dup_rate,null_key_rate", None, None)),
]

day0 = dt.date(2026, 12, 10)
filas = []
for k, (caso, params, (estado, checks, causa, accion)) in enumerate(CASOS):
    day = day0 + dt.timedelta(days=k)
    bid = f"R-{day:%Y%m%d}-{k:02d}"
    make_batch_r(bid, day, seed=700 + k, **params)
    filas.append((bid, caso, estado, checks, causa, accion))

schema = ("batch_id string, caso string, expected_status string, expected_checks string, "
          "expected_root_cause string, expected_action string")
spark.createDataFrame(filas, schema).write.mode("overwrite").saveAsTable("ops_scenarios_robustez")
print(len(filas), "lotes de robustez generados")

# COMMAND ----------

# Celda 5: correr el pipeline sobre cada lote y comparar con lo esperado.
from pyspark.sql import functions as F
resultados = []
for bid, caso, estado, checks, causa, accion in filas:
    real = run_pipeline(bid)
    fallos = sorted(r.check_name for r in spark.table("ops_dq_results")
                    .where((F.col("batch_id") == bid) & (F.col("status") == "FAIL")).collect())
    avisos = [r.detail for r in spark.table("ops_dq_results")
              .where((F.col("batch_id") == bid) & (F.col("status") == "WARN")).collect()]
    err = [f"{r.task}: {r.error_type}: {(r.error_message or '')[:120]}" for r in spark.table("ops_pipeline_runs")
           .where((F.col("batch_id") == bid) & (F.col("status") == "FAILED")).collect()]
    ok = (real == estado) and (",".join(fallos) == checks)
    resultados.append((caso, bid, estado, real, checks, ",".join(fallos), "OK" if ok else "DIFERENTE", "; ".join(err + avisos)))

for r in resultados:
    print(f"{r[6]:9s} {r[0]:22s} esperado={r[2]:7s} real={r[3]:7s} checks_esp=[{r[4]}] checks_real=[{r[5]}] {r[7]}")
print(sum(r[6] == "OK" for r in resultados), "de", len(resultados), "como se esperaba")

# COMMAND ----------

# Celda 6: limpiar. Borramos lo que los lotes R- escribieron en las tablas del pipeline,
# para no mezclarlos con los 30 lotes originales (el agente investiga TODO lote fallido).
# Quedan los CSV en el volumen y la tabla ops_scenarios_robustez para usarlos en la Fase 8.
for t in ["bronze_orders", "silver_orders", "silver_quarantine", "gold_daily_sales",
          "ops_pipeline_runs", "ops_dq_results"]:
    spark.sql(f"DELETE FROM {t} WHERE batch_id LIKE 'R-%'")
print("Limpieza hecha")

# COMMAND ----------

import json
dbutils.notebook.exit(json.dumps([dict(zip(["caso", "batch_id", "esperado", "real", "checks_esp", "checks_real", "veredicto", "errores"], r)) for r in resultados]))

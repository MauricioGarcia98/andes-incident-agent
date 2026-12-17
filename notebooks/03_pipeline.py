# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

import datetime as dt
from pyspark.sql import functions as F

BRONZE_COLS = ["order_id", "store_id", "order_date", "customer_id", "amount"]  # orden fijo
EXPECTED_COLS = set(BRONZE_COLS)
MIN_ROWS = 500
THRESHOLDS = {"null_key_rate": 0.001, "bad_type_rate": 0.01, "dup_rate": 0.01, "max_lag_days": 2}


class SchemaError(Exception):
    pass


def now():
    return dt.datetime.utcnow()


def log_run(batch_id, task, status, started, rows_in=None, rows_out=None, err=None):
    row = [(batch_id, task, status, started, now(), rows_in, rows_out,
            type(err).__name__ if err else None,
            str(err)[:2000] if err else None)]
    schema = ("batch_id string, task string, status string, started_at timestamp, "
              "ended_at timestamp, rows_in long, rows_out long, error_type string, error_message string")
    spark.createDataFrame(row, schema).write.mode("append").saveAsTable("ops_pipeline_runs")


def log_dq(batch_id, check, ok, metric, threshold, detail="", status=None):
    row = [(batch_id, check, status or ("PASS" if ok else "FAIL"), float(metric), float(threshold), detail, now())]
    schema = ("batch_id string, check_name string, status string, metric double, "
              "threshold double, detail string, checked_at timestamp")
    spark.createDataFrame(row, schema).write.mode("append").saveAsTable("ops_dq_results")


def clear_batch(table, batch_id):
    """Borra lo que este lote haya escrito antes (esto hace al pipeline idempotente)."""
    if spark.catalog.tableExists(table):
        spark.sql(f"DELETE FROM {table} WHERE batch_id = '{batch_id}'")

# COMMAND ----------

def ingest_bronze(batch_id):
    started = now()
    try:
        clear_batch("bronze_orders", batch_id)
        df = spark.read.option("header", True).csv(f"{LANDING}/{batch_id}/orders.csv")
        missing = EXPECTED_COLS - set(df.columns)
        if missing:
            raise SchemaError(
                f"Columnas faltantes: {sorted(missing)}. Columnas recibidas: {df.columns}")
        # Columnas de más: no frenan el lote. Se ignoran y quedan registradas como aviso (WARN).
        extra = sorted(set(df.columns) - EXPECTED_COLS)
        if extra:
            log_dq(batch_id, "extra_columns", True, len(extra), 0,
                   f"Columnas extra ignoradas: {extra}", status="WARN")
        df = (df.select(*BRONZE_COLS)
                .withColumn("batch_id", F.lit(batch_id))
                .withColumn("ingested_at", F.current_timestamp()))
        n = df.count()
        df.write.mode("append").saveAsTable("bronze_orders")
        log_run(batch_id, "ingest_bronze", "SUCCESS", started, n, n)
        return True
    except Exception as e:
        log_run(batch_id, "ingest_bronze", "FAILED", started, err=e)
        return False

# COMMAND ----------

def build_silver(batch_id, force=False):
    started = now()
    try:
        clear_batch("silver_orders", batch_id)
        clear_batch("silver_quarantine", batch_id)
        raw = spark.table("bronze_orders").where(F.col("batch_id") == batch_id)
        typed = (raw.withColumn("amount_num", F.expr("try_cast(amount as double)"))
                    .withColumn("order_date_d", F.expr("try_cast(order_date as date)")))
        n_in = typed.count()

        null_key = F.col("order_id").isNull() | (F.trim(F.col("order_id")) == "")
        bad_type = (~null_key) & F.col("amount_num").isNull()
        valid = typed.where(~null_key & ~bad_type)

        n_null_key = typed.where(null_key).count()
        n_bad_type = typed.where(bad_type).count()
        n_valid = valid.count()
        n_distinct = valid.select("order_id").distinct().count()
        dup_rate = 0.0 if n_valid == 0 else 1 - n_distinct / n_valid

        batch_day = dt.datetime.strptime(batch_id.split("-")[1], "%Y%m%d").date()
        max_day = valid.agg(F.max("order_date_d")).first()[0]
        lag_days = (batch_day - max_day).days if max_day else 999

        denom = max(n_in, 1)
        checks = [
            ("min_rows", n_in >= MIN_ROWS, n_in, MIN_ROWS, f"filas recibidas={n_in}"),
            ("null_key_rate", n_null_key / denom <= THRESHOLDS["null_key_rate"],
             n_null_key / denom, THRESHOLDS["null_key_rate"], f"filas con order_id nulo={n_null_key}"),
            ("bad_type_rate", n_bad_type / denom <= THRESHOLDS["bad_type_rate"],
             n_bad_type / denom, THRESHOLDS["bad_type_rate"], f"filas con amount no numérico={n_bad_type}"),
            ("dup_rate", dup_rate <= THRESHOLDS["dup_rate"],
             dup_rate, THRESHOLDS["dup_rate"], f"order_id distintos={n_distinct} de {n_valid}"),
            ("max_lag_days", lag_days <= THRESHOLDS["max_lag_days"],
             lag_days, THRESHOLDS["max_lag_days"], f"fecha más reciente={max_day}, fecha del lote={batch_day}"),
        ]
        failed = False
        for name, ok, metric, thr, detail in checks:
            if not force:
                log_dq(batch_id, name, ok, metric, thr, detail)
            failed = failed or (not ok)

        # Las filas malas SIEMPRE van a cuarentena, falle o no el lote
        quarantine = (typed.where(null_key).withColumn("reason", F.lit("null_order_id"))
                      .unionByName(typed.where(bad_type).withColumn("reason", F.lit("bad_amount_type"))))
        quarantine.write.mode("append").saveAsTable("silver_quarantine")

        if failed and not force:
            log_run(batch_id, "build_silver", "DQ_FAILED", started, n_in, 0)
            return False

        good = (valid.dropDuplicates(["order_id"])
                .select("order_id", "store_id", "order_date_d", "customer_id", "amount_num", "batch_id"))
        n_out = good.count()
        good.write.mode("append").saveAsTable("silver_orders")
        log_run(batch_id, "build_silver", "SUCCESS", started, n_in, n_out)
        return True
    except Exception as e:
        log_run(batch_id, "build_silver", "FAILED", started, err=e)
        return False

# COMMAND ----------

def build_gold(batch_id):
    started = now()
    try:
        clear_batch("gold_daily_sales", batch_id)
        s = spark.table("silver_orders").where(F.col("batch_id") == batch_id)
        g = (s.groupBy("batch_id", "order_date_d", "store_id")
               .agg(F.count("*").alias("orders"), F.round(F.sum("amount_num"), 2).alias("revenue")))
        n = g.count()
        g.write.mode("append").saveAsTable("gold_daily_sales")
        log_run(batch_id, "build_gold", "SUCCESS", started, s.count(), n)
        return True
    except Exception as e:
        log_run(batch_id, "build_gold", "FAILED", started, err=e)
        return False


TASKS = [("ingest_bronze", ingest_bronze), ("build_silver", build_silver), ("build_gold", build_gold)]


def run_pipeline(batch_id):
    """Corre las 3 tareas en orden. Si una falla, las siguientes se marcan SKIPPED."""
    clear_batch("ops_pipeline_runs", batch_id)
    clear_batch("ops_dq_results", batch_id)
    for i, (name, fn) in enumerate(TASKS):
        if not fn(batch_id):
            for skipped, _ in TASKS[i + 1:]:
                log_run(batch_id, skipped, "SKIPPED", now())
            return "FAILED"
    return "SUCCESS"

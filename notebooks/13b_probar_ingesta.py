# Databricks notebook source
# MAGIC %run ./13a_ingesta_bronze

# COMMAND ----------

# 1) El recolector contra cada modo de falla. Cada escenario es un lote de prueba "P13-...".
ADMIN = dbutils.secrets.get(SCOPE, "api_admin_token")
ESCENARIOS = [("P13-ok", "off", 0), ("P13-500x2", "server_error", 2), ("P13-500x10", "server_error", 10),
              ("P13-429x3", "rate_limit", 3), ("P13-401", "expired_token", 1), ("P13-corta", "short_page", 1),
              ("P13-timeoutx2", "timeout", 2)]
resultados = {}
for bid, modo, veces in ESCENARIOS:
    activar_caos(modo, veces, admin_token=ADMIN)
    print(f"--- {bid}: {modo} x{veces}")
    r = recolectar(bid)
    resultados[bid] = {f: {k: v[k] for k in ("estado", "filas", "paginas", "reintentos", "http_status",
                                            "codigos", "segundos", "error")} for f, v in r.items()}
    resultados[bid]["caos_restante"] = _leer_caos()["remaining"]
    activar_caos("off", admin_token=ADMIN)

# COMMAND ----------

# 2) Del volumen a Bronze. Solo se cargan las fuentes que salieron SUCCESS.
carga = {bid: ingestar_lote(bid) for bid, _, _ in ESCENARIOS}
for bid, c in carga.items():
    print(bid, c)

# COMMAND ----------

# 3) ¿Lo cargado coincide con la fuente? Tipos, nulos e importes.
b = spark.table("bronze_orders_src").where("batch_id = 'P13-ok'")
with conectar() as con:
    suma_fuente, n_fuente = con.execute("SELECT sum(amount), count(*) FROM orders").fetchone()
fila = b.agg(F.count("*").alias("n"), F.sum("amount").alias("suma"),
             F.sum(F.col("order_ts").isNull().cast("int")).alias("order_ts_nulos"),
             F.sum(F.col("updated_at").isNull().cast("int")).alias("updated_at_nulos")).first()
control = {"filas_lago": fila["n"], "filas_fuente": n_fuente,
           "suma_lago": str(fila["suma"]), "suma_fuente": str(suma_fuente),
           "order_ts_nulos": fila["order_ts_nulos"], "updated_at_nulos": fila["updated_at_nulos"],
           "tipo_amount": dict(b.dtypes)["amount"], "tipo_order_ts": dict(b.dtypes)["order_ts"],
           "raw_orders": spark.table("bronze_raw_api").where("batch_id='P13-ok' AND fuente='orders'").count(),
           "raw_customers": spark.table("bronze_raw_api").where("batch_id='P13-ok' AND fuente='customers'").count()}

# Idempotencia: cargar el mismo lote otra vez no duplica.
ingestar_lote("P13-ok")
control["filas_lago_tras_repetir"] = spark.table("bronze_orders_src").where("batch_id = 'P13-ok'").count()
control["runs_tras_repetir"] = spark.table("ops_ingestion_runs").where("batch_id = 'P13-ok'").count()
print(control)

# COMMAND ----------

# 4) Lo que va a leer el agente: ops_ingestion_runs.
registro = [r.asDict() for r in spark.sql("""
    SELECT batch_id, fuente, estado, filas, reintentos, http_status, codigos_http, segundos
    FROM ops_ingestion_runs WHERE batch_id LIKE 'P13-%' ORDER BY batch_id, fuente""").collect()]
for r in registro:
    print(r)

# COMMAND ----------

# 5) Limpieza: los lotes de prueba no deben quedar para el agente ni para las fases siguientes.
for t in ("ops_ingestion_runs", "bronze_raw_api", "bronze_orders_src"):
    spark.sql(f"DELETE FROM {t} WHERE batch_id LIKE 'P13-%'")
for bid, _, _ in ESCENARIOS:
    dbutils.fs.rm(f"{RAW}/{bid}", True)

dbutils.notebook.exit(json.dumps({"recolector": resultados, "carga": carga, "control": control,
                                  "ops_ingestion_runs": registro}, default=str, ensure_ascii=False))

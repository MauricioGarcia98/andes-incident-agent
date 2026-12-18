# Databricks notebook source
dbutils.widgets.text("pipeline_id", "")

# COMMAND ----------

# MAGIC %run ./20_clientes

# COMMAND ----------

# 0) Arranque limpio de lo que crea esta prueba (lotes CLI-*, watermark de customers).
PIPELINE = dbutils.widgets.get("pipeline_id")
assert PIPELINE, "falta el id del pipeline (bundle summary)"
spark.sql("DELETE FROM ops_source_watermarks WHERE fuente = 'customers'")
spark.sql("DELETE FROM ops_ingestion_runs WHERE batch_id LIKE 'CLI-%'")
for f in dbutils.fs.ls(RAW):
    if f.name.startswith("CLI-"):
        dbutils.fs.rm(f.path, True)


def versiones(cid):
    return [{k: str(v) for k, v in r.asDict().items()} for r in spark.sql(
        "SELECT city, __START_AT, __END_AT FROM ldp_dim_customers WHERE customer_id = :c ORDER BY __START_AT",
        {"c": cid}).collect()]


def resumen_dim():
    return spark.sql("""SELECT count(*) AS filas, count(DISTINCT customer_id) AS clientes,
                               count_if(__END_AT IS NULL) AS vigentes, count_if(__END_AT IS NOT NULL) AS cerradas
                        FROM ldp_dim_customers""").first().asDict()


pasos = {}

# COMMAND ----------

# 1) Carga inicial: todos los clientes.
pasos["1_inicial"] = {"recolectar": recolectar_clientes("CLI-001"), "pipeline": correr_pipeline(PIPELINE),
                      "dim": resumen_dim()}
print(pasos["1_inicial"])

# 2) Cinco clientes se mudan.
mud = mutar_clientes(5, seed=20)
pasos["2_mudanzas"] = {"mudanzas": mud, "recolectar": recolectar_clientes("CLI-002"),
                       "pipeline": correr_pipeline(PIPELINE), "dim": resumen_dim(),
                       "historial_ejemplo": versiones(mud[0]["customer_id"])}
print(pasos["2_mudanzas"])

# COMMAND ----------

# 3) Reintento sin cambios: el margen de 10 minutos vuelve a traer las 5 mudanzas. No tiene que abrir versiones nuevas.
pasos["3_reintento"] = {"recolectar": recolectar_clientes("CLI-003"), "pipeline": correr_pipeline(PIPELINE),
                        "dim": resumen_dim()}

# 4) El mismo cliente se muda otra vez: tiene que quedar una tercera versión.
cid = mud[0]["customer_id"]
with conectar() as con:
    actual = con.execute("SELECT city FROM customers WHERE customer_id = %s", (cid,)).fetchone()[0]
    nueva = "Salta" if actual != "Salta" else "Mendoza"
    con.execute("UPDATE customers SET city = %s, updated_at = now() WHERE customer_id = %s", (nueva, cid))
pasos["4_segunda_mudanza"] = {"cliente": cid, "de": actual, "a": nueva, "recolectar": recolectar_clientes("CLI-004"),
                              "pipeline": correr_pipeline(PIPELINE), "dim": resumen_dim(),
                              "historial": versiones(cid)}
print(pasos["3_reintento"], pasos["4_segunda_mudanza"], sep="\n")

# COMMAND ----------

# 5) ¿La versión vigente coincide con la fuente para TODOS los clientes?
with conectar() as con:
    fuente = dict(con.execute("SELECT customer_id, city FROM customers").fetchall())
vig = {r["customer_id"]: r["city"] for r in spark.sql(
    "SELECT customer_id, city FROM ldp_dim_customers WHERE __END_AT IS NULL").collect()}
pasos["5_vigente_igual_a_fuente"] = {"clientes_fuente": len(fuente), "clientes_dim": len(vig),
                                     "distintos": sorted(k for k in fuente if fuente[k] != vig.get(k))}
print(pasos["5_vigente_igual_a_fuente"])

# COMMAND ----------

dbutils.notebook.exit(json.dumps(pasos, default=str, ensure_ascii=False))

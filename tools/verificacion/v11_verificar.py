# Databricks notebook source
# MAGIC %run ./11_fuente_postgres

# COMMAND ----------

import json
res = {}
PROVISORIA = "<PROVISORIA>"   # se reemplaza solo en una copia local al ejecutar; no se commitea

# 1) La contraseña provisoria (la que quedó visible en el chat) ya no debe servir.
cfg = _cfg()
try:
    psycopg.connect(host=cfg["host"], dbname=cfg["dbname"], user=cfg["user"],
                    password=PROVISORIA,
                    sslmode="require", connect_timeout=15).close()
    res["provisoria"] = "TODAVÍA FUNCIONA (mal)"
except Exception as e:
    res["provisoria"] = f"rechazada: {type(e).__name__}: {str(e).strip().splitlines()[-1][:120]}"

# 2) Databricks oculta el valor de un secreto si se intenta imprimir.
res["print_secreto"] = str(dbutils.secrets.get(SCOPE, "pg_password"))

# 3) El bug del mutador original (próximo id = count(*)), probado dentro de una transacción
#    que después se deshace: la fuente no cambia.
with psycopg.connect(**_cfg(), sslmode="require", connect_timeout=15) as con:   # autocommit=False
    antes = con.execute("SELECT count(*) FROM orders").fetchone()[0]
    borrados = [r[0] for r in con.execute(
        "SELECT order_id FROM orders ORDER BY random() LIMIT 3").fetchall()]
    con.execute("DELETE FROM order_items WHERE order_id = ANY(%s)", (borrados,))
    con.execute("DELETE FROM orders WHERE order_id = ANY(%s)", (borrados,))
    n = con.execute("SELECT count(*) FROM orders").fetchone()[0]          # como la extensión
    ahora = dt.datetime.now(dt.timezone.utc)
    nuevos = [(f"O{k:06d}", "C00001", "S01", ahora, "created", 10.0, ahora) for k in range(n + 1, n + 41)]
    cur = con.cursor()
    cur.executemany("INSERT INTO orders (order_id, customer_id, store_id, order_ts, status, amount, updated_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (order_id) DO NOTHING", nuevos)
    res["bug_count"] = {"pedidos_antes": antes, "tras_3_bajas_fisicas": n, "altas_pedidas": 40,
                        "altas_insertadas_con_count": cur.rowcount}
    con.rollback()
res["pedidos_despues_del_rollback"] = estado_fuente()["pedidos"]

dbutils.notebook.exit(json.dumps(res, default=str))

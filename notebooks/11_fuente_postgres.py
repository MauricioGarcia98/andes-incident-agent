# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# Conexión a la fuente: un PostgreSQL real en Neon. La credencial vive en el scope de secretos "andes";
# acá solo se LEE (nunca se imprime). Así este notebook se puede subir a Git sin exponer nada.
import datetime as dt
import random
import secrets as _secrets
import time

import psycopg
from psycopg import sql

SCOPE = "andes"


def _cfg():
    g = lambda k: dbutils.secrets.get(SCOPE, k)
    return dict(host=g("pg_host"), dbname=g("pg_db"), user=g("pg_user"), password=g("pg_password"))


def conectar(intentos=3):
    """Abre la conexión. Reintenta: la base gratuita de Neon 'duerme' y la primera conexión puede tardar."""
    ultimo = None
    for i in range(intentos):
        try:
            return psycopg.connect(**_cfg(), sslmode="require", connect_timeout=15, autocommit=True)
        except psycopg.OperationalError as e:
            ultimo = e
            time.sleep(2 ** i)
    raise ultimo


def rotar_password():
    """Cambia la contraseña del usuario de ingesta por una nueva al azar y la guarda en el secreto.
    La contraseña nueva no se imprime en ningún momento."""
    nueva = _secrets.token_urlsafe(32)
    usuario = _cfg()["user"]
    with conectar() as con:
        con.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(usuario), sql.Literal(nueva)))
    WorkspaceClient().secrets.put_secret(scope=SCOPE, key="pg_password", string_value=nueva)
    with conectar() as con:                       # prueba que la nueva funciona
        con.execute("SELECT 1")
    return len(nueva)

# COMMAND ----------

DDL = """
CREATE TABLE IF NOT EXISTS customers (
    customer_id   TEXT PRIMARY KEY,
    email         TEXT NOT NULL,
    city          TEXT,
    is_deleted    BOOLEAN     NOT NULL DEFAULT FALSE,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS orders (
    order_id      TEXT PRIMARY KEY,
    customer_id   TEXT REFERENCES customers(customer_id),
    store_id      TEXT        NOT NULL,
    order_ts      TIMESTAMPTZ NOT NULL,
    status        TEXT        NOT NULL,
    amount        NUMERIC(12,2) NOT NULL,
    is_deleted    BOOLEAN     NOT NULL DEFAULT FALSE,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS order_items (
    item_id       TEXT PRIMARY KEY,
    order_id      TEXT REFERENCES orders(order_id),
    sku           TEXT        NOT NULL,
    qty           INTEGER     NOT NULL,
    unit_price    NUMERIC(12,2) NOT NULL,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_orders_updated  ON orders(updated_at);
CREATE INDEX IF NOT EXISTS ix_customers_upd   ON customers(updated_at);
CREATE INDEX IF NOT EXISTS ix_items_updated   ON order_items(updated_at);
"""


def crear_esquema():
    with conectar() as con:
        con.execute(DDL)
    return "Esquema creado o ya existente."

# COMMAND ----------

STORES = [f"S{n:02d}" for n in range(1, 9)]
CITIES = ["La Matanza", "Córdoba", "Rosario", "Mendoza", "La Plata", "Salta"]
SKUS = [f"SKU-{n:04d}" for n in range(1, 60)]
STATUSES = ["created", "paid", "shipped", "delivered", "cancelled"]


def poblar(n_customers=300, n_orders=1200, dias=14, seed=7):
    """Carga datos iniciales repartidos en los últimos `dias` días. Idempotente (ON CONFLICT DO NOTHING)."""
    rnd = random.Random(seed)
    ahora = dt.datetime.now(dt.timezone.utc)

    clientes = [(f"C{n:05d}", f"cliente{n}@ejemplo.com", rnd.choice(CITIES)) for n in range(1, n_customers + 1)]
    pedidos, items = [], []
    for n in range(1, n_orders + 1):
        oid = f"O{n:06d}"
        ts = ahora - dt.timedelta(days=rnd.uniform(0, dias))
        pedidos.append((oid, f"C{rnd.randint(1, n_customers):05d}", rnd.choice(STORES),
                        ts, rnd.choice(STATUSES), round(rnd.uniform(5, 400), 2), ts))
        for k in range(rnd.randint(1, 4)):
            items.append((f"{oid}-{k}", oid, rnd.choice(SKUS), rnd.randint(1, 5),
                          round(rnd.uniform(2, 150), 2)))

    with conectar() as con:
        con.cursor().executemany(
            "INSERT INTO customers (customer_id, email, city) VALUES (%s, %s, %s) "
            "ON CONFLICT (customer_id) DO NOTHING", clientes)
        con.cursor().executemany(
            "INSERT INTO orders (order_id, customer_id, store_id, order_ts, status, amount, updated_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (order_id) DO NOTHING", pedidos)
        con.cursor().executemany(
            "INSERT INTO order_items (item_id, order_id, sku, qty, unit_price) "
            "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (item_id) DO NOTHING", items)
    return {"clientes": len(clientes), "pedidos": len(pedidos), "items": len(items)}

# COMMAND ----------

def mutar(altas=40, cambios=30, bajas_logicas=5, bajas_fisicas=0, seed=None):
    """Simula un día de actividad: altas, modificaciones y bajas.
    - bajas_logicas: marca is_deleted = TRUE (la ingesta incremental SÍ se entera).
    - bajas_fisicas: DELETE de verdad (la ingesta incremental NO se entera: falla a propósito)."""
    rnd = random.Random(seed)
    ahora = dt.datetime.now(dt.timezone.utc)
    with conectar() as con:
        # 🔧 Cambio respecto de la extensión: el próximo id sale del MÁXIMO id, no de count(*).
        # Con count(*), después de una baja física el número se repite y ON CONFLICT DO NOTHING
        # descarta altas en silencio.
        maximo = con.execute("SELECT coalesce(max(substr(order_id, 2)::int), 0) FROM orders").fetchone()[0]

        nuevos = []
        for n in range(maximo + 1, maximo + 1 + altas):
            nuevos.append((f"O{n:06d}", f"C{rnd.randint(1, 300):05d}", rnd.choice(STORES),
                           ahora, "created", round(rnd.uniform(5, 400), 2), ahora))
        cur = con.cursor()
        cur.executemany(
            "INSERT INTO orders (order_id, customer_id, store_id, order_ts, status, amount, updated_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (order_id) DO NOTHING", nuevos)
        insertadas = cur.rowcount

        cambiadas = con.execute(
            "UPDATE orders SET status = 'paid', updated_at = now() "
            "WHERE order_id IN (SELECT order_id FROM orders WHERE status = 'created' "
            "ORDER BY random() LIMIT %s)", (cambios,)).rowcount

        marcadas = con.execute(
            "UPDATE orders SET is_deleted = TRUE, updated_at = now() "
            "WHERE order_id IN (SELECT order_id FROM orders WHERE is_deleted = FALSE "
            "ORDER BY random() LIMIT %s)", (bajas_logicas,)).rowcount

        ids = []
        if bajas_fisicas:
            ids = [r[0] for r in con.execute(
                "SELECT order_id FROM orders ORDER BY random() LIMIT %s", (bajas_fisicas,)).fetchall()]
            con.cursor().executemany("DELETE FROM order_items WHERE order_id = %s", [(i,) for i in ids])
            con.cursor().executemany("DELETE FROM orders WHERE order_id = %s", [(i,) for i in ids])

    return {"altas_pedidas": altas, "altas_insertadas": insertadas, "cambios": cambiadas,
            "bajas_logicas": marcadas, "bajas_fisicas": ids}

# COMMAND ----------

def estado_fuente():
    """Foto de la fuente: lo mismo que consultarías en el editor SQL de Neon."""
    with conectar() as con:
        r = con.execute("""
            SELECT (SELECT count(*) FROM customers),
                   (SELECT count(*) FROM orders),
                   (SELECT count(*) FROM orders WHERE is_deleted),
                   (SELECT count(*) FROM order_items),
                   (SELECT max(updated_at) FROM orders)""").fetchone()
        por_estado = dict(con.execute(
            "SELECT status, count(*) FROM orders GROUP BY status ORDER BY status").fetchall())
    return {"clientes": r[0], "pedidos": r[1], "pedidos_borrados_logicos": r[2], "items": r[3],
            "ultimo_cambio": str(r[4]), "por_estado": por_estado}

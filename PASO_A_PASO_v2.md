# Proyecto DE-3 · Versión 2.0 — El agente de incidentes con fuentes reales

**Guía paso a paso, probada en Databricks Free Edition.**
**Continúa a `PASO_A_PASO_v1.md`.** Hacé primero la v1 completa (Fases 0 a 10): esta guía usa su lakehouse, sus tablas `ops_*`, el agente y la evaluación.

| | |
|---|---|
| **Qué agrega** | Los datos dejan de venir de archivos CSV y pasan a venir de una **base PostgreSQL real** (Neon) y de una **API** con fallas que podés provocar |
| **Nivel** | Jr+ / mid |
| **Base** | La extensión `docs/original/Proyecto_DE3_Fuentes_Reales.md`, **corregida** con lo que encontré al compararla y al probarla (`docs/COMPARACION_EXTENSION_FUENTES_REALES.md`) |
| **Plataforma probada** | Databricks Free Edition (serverless) + Neon (plan gratuito), diciembre de 2026 |

> **Cómo están marcados los cambios.** Igual que en la v1:
> - **🔧 Cambio respecto de la extensión** marca dónde el código difiere del documento original, y por qué.
> - **🧪 Qué pasó cuando lo probé** cuenta lo que salió de verdad.
> - **Resultado real** son números de una corrida, no estimaciones.

---

## Qué probé y qué no

| Fase | Estado | Resumen |
|---|---|---|
| 11 — Base PostgreSQL en Neon | **PROBADO CON CAMBIOS** | Postgres 17 en Neon, usuario propio con permisos mínimos y credencial en secretos de Databricks, rotada para que nadie la vea. Encontré y arreglé un bug del mutador (perdía altas en silencio). |
| 12 — API simulada con fallas | Pendiente | |
| 13 — Ingesta robusta | Pendiente | |
| 14 — Incremental con watermark | Pendiente | |
| 15 — Reconciliación y contrato de datos | Pendiente | |
| 16 — Agente ampliado y evaluación | Pendiente | |

---

## V2-A. Qué cambia respecto de la v1 y de la extensión original

**Lo que cambia respecto de la v1:**
- **Solo la primera milla**, es decir, de dónde salen los datos.
- Bronze, Silver, Gold, las tablas `ops_*`, el agente, la aprobación humana y la evaluación **siguen igual**.
- Eso es a propósito: así se ve que una buena arquitectura aguanta un cambio de fuente.

**Lo que cambia respecto de la extensión original** (el documento que te dieron antes de esta prueba):

| Tema | Extensión original | Esta guía | Por qué |
|---|---|---|---|
| Red | "Probablemente Free Edition no pueda conectarse a tu base ni a tu API" | Se conecta directo desde el notebook | **Lo medí** (ver abajo) |
| Dónde corren los scripts de la fuente | En tu PC, con `.env` | En notebooks de Databricks, con secretos | No necesitás instalar nada en tu PC |
| API | FastAPI desplegada en un hosting gratuito | Una clase Python que simula la API dentro de Databricks (Fase 12) | Mismo comportamiento para el recolector, sin desplegar ni mantener un servidor. Decisión de Nahuel |
| Credencial | El usuario dueño de la base, en `.env` | Un usuario propio con permisos mínimos y contraseña rotada | Es más seguro y enseña la rotación de credenciales |
| Próximo id en el mutador | `count(*)` | `max(id)` | Bug: perdía altas en silencio (medido en la Fase 11) |

### 🧪 La medición que cambió el plan: ¿Free Edition sale a internet?

**Qué decía la extensión:** que Free Edition restringe la salida a internet y que, por eso, había que traer los datos con un script en tu PC (el "modo puente").

**Qué hice:** un notebook mínimo que intenta conectarse a varios destinos, ejecutado en serverless como todo lo demás.

| Destino | Resultado |
|---|---|
| `pypi.org`, `example.com`, `api.github.com`, `neon.tech`, `render.com`, `httpbin.org` (HTTPS) | Todos respondieron 200 |
| Puerto 5432 (el de PostgreSQL) en un servidor público de prueba | Conecta en 0,1 s |

**Conclusión:** en este workspace, en diciembre de 2026, un notebook **sí** puede hablar con Neon.

**Ojo:** no sé si es una política general de Free Edition o algo de esta cuenta, y puede cambiar. Por eso la primera celda de la Fase 11 es una **prueba de conexión**. Si a vos te falla con un timeout, no es tu código: es la red. En ese caso, el "modo puente" de la extensión original sigue siendo la alternativa.

---

# Fase 11 — La base de datos PostgreSQL en Neon

**Objetivo:** tener una base de datos de verdad que **cambia sola**: altas, modificaciones y bajas, como pasaría en una empresa.

**Por qué:** un archivo es una foto; una base de datos es una película. Todo lo difícil de la ingeniería de datos aparece recién cuando la fuente se mueve:
- ¿qué cambió?
- ¿desde cuándo?
- ¿qué se borró?

**Qué vas a crear:**

| Pieza | Dónde |
|---|---|
| Proyecto `andes-incident-source` con la base `andes` | Neon |
| Usuario `andes_ingest` (solo puede tocar la base `andes`) | Neon |
| Scope de secretos `andes` con 4 secretos | Databricks |
| Notebooks `11a_secretos`, `11_fuente_postgres`, `11b_crear_fuente` | Tu carpeta del workspace, junto a los de la v1 |
| Tablas `customers`, `orders`, `order_items` | Neon (no en Databricks) |

## 11.1 Crear el proyecto en Neon — REQUIERE UI

En la prueba el proyecto lo creé con el conector de Neon, que hace lo mismo que la consola. Vos lo hacés desde la página:

1. Entrá a la consola de Neon y creá una cuenta gratuita (podés entrar con GitHub o Google).
2. Creá un proyecto con estos valores:

| Campo | Valor | Por qué |
|---|---|---|
| Nombre | `andes-incident-source` | Para reconocerlo |
| Versión de Postgres | 17 | La que se probó |
| Región | AWS US East 1 (N. Virginia) | Es la más cercana a Free Edition, que suele estar en la costa este de EE. UU. Si tu workspace está en otra región, elegí la más cercana a él, no a vos: la que conversa con la base es Databricks |
| Nombre de la base | `andes` | Lo usan los notebooks |

3. Anotá el **host** de la conexión. Lo encontrás en **Connect** / **Connection details**. Tiene la forma `ep-<palabras>-<código>.<algo>.us-east-1.aws.neon.tech`.
   **No** copies la cadena completa con la contraseña a ningún archivo: solo el host.

> Los nombres exactos de los botones de Neon **no los verifiqué** (lo hice por conector). Si algo no coincide, buscá "Create project" y "Connection details".

**Qué es el host:** la dirección de tu servidor. Si la base fuera una casa, sería la calle y el número; la contraseña sería la llave.

## 11.2 Un usuario propio para la ingesta (en Neon)

Abrí el **SQL Editor** de Neon, elegí la base `andes` y ejecutá estas dos sentencias, **una por vez**. Inventá una contraseña cualquiera en lugar de `<PROVISORIA>`, por ejemplo `provisoria_` seguido de números al azar.

```sql
CREATE ROLE andes_ingest LOGIN PASSWORD '<PROVISORIA>';
```

```sql
GRANT USAGE, CREATE ON SCHEMA public TO andes_ingest;
```

**Qué hace cada una:**
- `CREATE ROLE ... LOGIN PASSWORD`: crea un usuario que puede iniciar sesión.
- `GRANT USAGE, CREATE ON SCHEMA public`: lo deja usar y crear tablas en el esquema `public` de **esta** base. Nada más.

**Por qué no usar el usuario dueño que crea Neon:** el dueño puede hacer **todo** (borrar la base, crear usuarios). El pipeline solo necesita crear y leer sus tres tablas. Darle a cada programa los permisos mínimos que necesita se llama **principio de mínimo privilegio**, y es una de las primeras cosas que mira un equipo de seguridad.

### 🔧 Cambio respecto de la extensión: por qué la contraseña es "provisoria"

**Qué hacía la extensión:** copiar la cadena de conexión del dueño (con su contraseña) a un archivo `.env` en tu PC.

**El problema:** cualquier contraseña que escribís a mano termina en algún lado: el portapapeles, el historial, una captura, un chat.

**La solución que usa esta guía:**
1. Creás el usuario con una contraseña provisoria.
2. El primer notebook que se conecta la **rota**: genera una contraseña nueva al azar, se la asigna al usuario en Neon y la guarda en el secreto de Databricks.
3. La nueva no la ve nadie: ni vos, ni el notebook, ni yo.
4. La provisoria deja de servir en el acto.

### 🧪 Qué pasó cuando lo probé

**Primer intento: hashear la contraseña.** Quise evitar del todo el texto plano: Postgres acepta crear usuarios con la contraseña ya "hasheada" (un verificador SCRAM, que sirve para comprobarla pero no para entrar). Neon lo rechazó: `Neon only supports being given plaintext passwords`. Neon guarda las contraseñas en su propio plano de control y necesita recibirlas en texto.

**Solución:** la rotación descripta arriba. La comprobé intentando conectarme con la provisoria **después** de rotar:

| Contraseña | Resultado real |
|---|---|
| La provisoria | Rechazada: `password authentication failed` |
| La del secreto (rotada) | Conecta |

## 11.3 Guardar la conexión como secreto de Databricks

**Qué es un secreto:** un valor que Databricks guarda cifrado y que un notebook puede **usar** sin mostrarlo. Si lo imprimís, Databricks muestra `[REDACTED]` (lo comprobé).

**Qué es un scope:** una carpeta de secretos con nombre. Acá se llama `andes`.

**Por qué un notebook y no la interfaz:** en Free Edition **no hay pantalla** para cargar secretos; se hace por la API o por la CLI. Este notebook usa la API desde adentro de Databricks, así no necesitás instalar nada.

Creá el notebook **`11a_secretos`** en tu carpeta del proyecto (la misma de la v1).

### Celda 1 — Las cajitas (widgets)

```python
# Se ejecuta UNA vez. Guarda la conexión a Neon en el scope de secretos "andes".
# Completá las cuatro cajitas de arriba (widgets) y ejecutá las dos celdas.
# La contraseña que pongas acá es PROVISORIA: el notebook 11b la cambia por una al azar
# que nadie ve, así que aunque quede escrita en la cajita deja de servir enseguida.
dbutils.widgets.text("PG_HOST", "")
dbutils.widgets.text("PG_DB", "andes")
dbutils.widgets.text("PG_USER", "andes_ingest")
dbutils.widgets.text("PG_PASSWORD_PROVISORIA", "")
```

**Qué hace:** crea cuatro cajitas de texto arriba del notebook (los widgets de la v1, Fase 10).

**Qué hacés vos:**
1. Ejecutá la celda: aparecen las cajitas.
2. Completá `PG_HOST` con el host del paso 11.1 y `PG_PASSWORD_PROVISORIA` con la contraseña del 11.2.
3. `PG_DB` y `PG_USER` ya vienen bien.

### Celda 2 — Guardar los secretos

```python
from databricks.sdk import WorkspaceClient

w = WorkspaceClient()
SCOPE = "andes"
if SCOPE not in [s.name for s in w.secrets.list_scopes()]:
    w.secrets.create_scope(scope=SCOPE)

valores = {"pg_host": dbutils.widgets.get("PG_HOST").strip(),
           "pg_db": dbutils.widgets.get("PG_DB").strip(),
           "pg_user": dbutils.widgets.get("PG_USER").strip(),
           "pg_password": dbutils.widgets.get("PG_PASSWORD_PROVISORIA").strip()}
faltan = [k for k, v in valores.items() if not v]
assert not faltan, f"Completá las cajitas: {faltan}"

for clave, valor in valores.items():
    w.secrets.put_secret(scope=SCOPE, key=clave, string_value=valor)

# Solo mostramos QUÉ se guardó y cuánto mide, nunca el contenido.
print({s.key: len(valores[s.key]) for s in w.secrets.list_secrets(SCOPE) if s.key in valores})
dbutils.notebook.exit("secretos guardados: " + ", ".join(sorted(valores)))
```

**Cómo leerla:**
- `w.secrets.list_scopes()` y `create_scope`: si el scope no existe, lo crea. Así la celda se puede volver a correr.
- `assert not faltan`: si dejaste una cajita vacía, **frena** con un mensaje claro en vez de guardar un secreto vacío.
- `put_secret`: guarda cada valor.
- El `print` muestra **solo los nombres y el largo** de cada valor, nunca el contenido. Es la misma regla que usamos con el token de Databricks: para saber si algo está, alcanza con su largo.

**Resultado real** (16,7 s):

```text
secretos guardados: pg_db, pg_host, pg_password, pg_user
```

> **Ojo:** el host y la contraseña provisoria quedan escritos en las cajitas. El host no es secreto y la provisoria deja de servir en el paso 11.5. Igual, cuando termines, podés borrar las cajitas con `dbutils.widgets.removeAll()`.

**Estructura del notebook `11a_secretos`:** 2 celdas (widgets · guardar). Se ejecuta **una sola vez**.

## 11.4 El notebook de la fuente: `11_fuente_postgres`

Este notebook **solo define funciones**, igual que `05_tools` en la v1: conectarse, crear las tablas, cargarlas y modificarlas. No ejecuta nada por sí mismo. Lo van a usar con `%run` los notebooks de las fases siguientes.

### 🔧 Cambio en `00_config`: instalar `psycopg`

`psycopg` es la librería de Python que habla con PostgreSQL, y serverless **no la trae**. La agregamos a la instalación condicional de la primera celda de `00_config`: así se instala sola la primera vez y no se reinstala en cada `%run`. Reemplazá la primera celda de `00_config` por esta:

```python
# 0) Instalar lo que falta SOLO si falta (ver explicación en la guía):
#    el cliente de modelos (openai + httpx), MLflow 3 (trazas y evaluación)
#    y, desde la v2, psycopg (el cliente de PostgreSQL para la fuente en Neon).
#    Si instaláramos y reiniciáramos siempre, cada "%run ./00_config" encadenado
#    borraría lo que definieron los notebooks anteriores.
import importlib.metadata as md, subprocess, sys

def _falta(paquete, version_minima=None):
    try:
        v = md.version(paquete)
    except md.PackageNotFoundError:
        return True
    return version_minima is not None and int(v.split(".")[0]) < version_minima

if _falta("openai") or _falta("httpx") or _falta("mlflow", 3) or _falta("psycopg"):
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q",
                           "openai", "httpx", "mlflow>=3", "psycopg[binary]"])
    dbutils.library.restartPython()
```

**Qué cambió respecto de la v1:** solo se agregó `or _falta("psycopg")` y `"psycopg[binary]"` a la lista. `[binary]` trae la versión ya compilada, que se instala sin necesitar compiladores.

### Celda 1

```text
%run ./00_config
```

### Celda 2 — Conectarse sin escribir la contraseña

```python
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
```

**Cómo leerla:**
- `_cfg()` arma los datos de conexión leyendo los 4 secretos. El guion bajo al principio del nombre es una convención de Python para decir "función interna, no la uses de afuera".
- `sslmode="require"`: obliga a cifrar la conexión. Neon no acepta conexiones sin cifrar.
- `connect_timeout=15`: si en 15 s no conecta, falla, en vez de quedarse colgado.
- `autocommit=True`: cada sentencia se confirma sola, sin tener que llamar a `commit()`.
- **El bucle de `intentos`:** si la conexión falla, espera 1 s, después 2 s, y reintenta. Esto se llama **backoff exponencial**, y lo vas a ver en grande en la Fase 13.
  - ¿Por qué acá? Porque la base gratuita de Neon se **suspende** cuando no se usa, y la primera conexión puede tardar o fallar.
- `rotar_password()`:
  - Genera una contraseña de 43 caracteres al azar (`secrets.token_urlsafe(32)`).
  - Se la asigna al usuario con `ALTER ROLE`.
  - La guarda en el secreto.
  - Prueba que la nueva funcione.
  - `sql.Identifier` y `sql.Literal` arman el SQL de forma segura (el equivalente de los parámetros `:b` de la v1): evitan que un valor raro rompa la sentencia.
  - **Devuelve solo el largo.**

### Celda 3 — El esquema de la fuente

```python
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
```

Tres tablas relacionadas, como en cualquier sistema de ventas:

| Tabla | Qué guarda | Columnas clave |
|---|---|---|
| `customers` | Clientes | `customer_id` (clave primaria), `email`, `city`, `updated_at`, `is_deleted` |
| `orders` | Cabecera de pedido | `order_id` (clave primaria), `customer_id` (clave foránea), `store_id`, `order_ts`, `status`, `amount`, `updated_at`, `is_deleted` |
| `order_items` | Líneas del pedido | `item_id` (clave primaria), `order_id` (clave foránea), `sku`, `qty`, `unit_price` |

**Las tres decisiones de diseño que te van a preguntar en una entrevista:**
1. **`updated_at` en cada tabla.** Es lo que permite la ingesta **incremental** (Fase 14): "traeme lo que cambió después de la última vez". Sin esta columna, hay que traer todo siempre.
2. **`is_deleted` en vez de borrar de verdad (borrado lógico).** Si una fila se borra físicamente, la ingesta incremental **nunca se entera**. Marcarla es lo que permite propagar la baja. En la Fase 15 vas a provocar los dos casos.
3. **`TIMESTAMPTZ` (marca de tiempo con zona horaria) y `NUMERIC(12,2)` para dinero.** La zona horaria evita errores de un día entero. `NUMERIC` es un decimal exacto: con `float` los centavos se redondean mal y los errores se acumulan.

**Otras piezas:**
- `REFERENCES customers(customer_id)` es una **clave foránea**: la base impide crear un pedido de un cliente que no existe. Un CSV no puede garantizar eso.
- `CREATE INDEX ... ON orders(updated_at)`: un índice sobre la columna por la que vas a filtrar en cada ingesta. Sin él, cada consulta recorre la tabla entera.
- `IF NOT EXISTS` en todo: la celda se puede correr dos veces sin error.

### Celda 4 — Cargar los datos iniciales

```python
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
```

**Cómo leerla:**
- `random.Random(seed)`: un generador de números al azar con **semilla fija**. Con la misma semilla salen siempre los mismos datos, así tus números van a coincidir con los de esta guía.
- `ahora - dt.timedelta(days=rnd.uniform(0, dias))`: reparte los pedidos en los últimos 14 días.
- `executemany(sql, lista)`: inserta muchas filas en una sola llamada, mucho más rápido que de a una.
- `%s` son **marcadores de parámetro**: los valores viajan aparte del SQL. Así se evita la inyección de SQL.
- `ON CONFLICT (...) DO NOTHING`: si la fila ya existe, la saltea en vez de fallar. Eso hace que `poblar()` sea **idempotente**: correrla dos veces no duplica nada (lo comprobamos en el 11.5).

### Celda 5 — El mutador: lo que hace "viva" a la fuente

```python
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
```

**Qué hace:** cada vez que la ejecutás, la fuente cambia como cambiaría de un día para otro.

| Movimiento | Qué hace | ¿La ingesta incremental se entera? |
|---|---|---|
| Altas | Crea pedidos nuevos con `updated_at = ahora` | Sí |
| Cambios | Pasa pedidos de `created` a `paid` **y actualiza `updated_at`** | Sí (si te olvidás de tocar `updated_at`, **no**: es un error real y silencioso) |
| Bajas lógicas | Marca `is_deleted = TRUE` y toca `updated_at` | Sí, la ve como un cambio |
| Bajas físicas | `DELETE` de verdad | **No**: no queda ninguna fila que lo avise. Por eso existe la reconciliación (Fase 15) |

- `.rowcount` dice cuántas filas afectó cada sentencia. Lo devolvemos para comprobar que el mutador hizo lo que dijo.
- La función **devuelve** un resumen en vez de imprimirlo: así el notebook que la llama puede guardarlo o compararlo.

### 🔧 Cambio respecto de la extensión: el bug de las altas perdidas

**Qué hacía la extensión:** calculaba el número del próximo pedido así:

```python
maximo = con.execute("SELECT count(*) FROM orders").fetchone()[0]
```

**Por qué está mal:** `count(*)` cuenta filas, no dice cuál es el número más alto.
1. Hay 1240 pedidos: el último es `O001240`.
2. Una baja física borra 3 pedidos: ahora `count(*)` da 1237.
3. El mutador cree que el próximo es `O001238`, **pero ese ya existe**.
4. Como el `INSERT` tiene `ON CONFLICT DO NOTHING`, la fila **se descarta en silencio**. Sin error, sin aviso.

### 🧪 Qué pasó cuando lo probé

Lo encontré leyendo el código. Para no afirmarlo sin pruebas, lo medí:
- Dentro de una **transacción** borré 3 pedidos e inserté 40 altas calculando el id con `count(*)`.
- Después **deshice** todo con `rollback()`. Una transacción es un paquete de cambios que se confirma o se deshace entero; así la fuente quedó intacta.

| Paso | Resultado real |
|---|---|
| Pedidos antes | 1240 |
| `count(*)` tras 3 bajas físicas | 1237 |
| Altas pedidas | 40 |
| **Altas insertadas de verdad** | **37** |
| Pedidos después del `rollback()` | 1240 (la fuente no cambió) |

**El arreglo:** el próximo id sale del **máximo** número de pedido. `substr(order_id, 2)::int` saca la `O` y convierte el resto en número, y `coalesce(..., 0)` cubre la tabla vacía.

**La lección, que va más allá de este bug:** `ON CONFLICT DO NOTHING` es cómodo, pero **esconde** errores. Por eso el mutador ahora devuelve `altas_insertadas` además de `altas_pedidas`: si no coinciden, lo ves.

### Celda 6 — Una foto de la fuente

```python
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
```

Devuelve los mismos números que verías consultando la base desde el SQL Editor de Neon. La usamos para comprobar cada paso.

**Estructura del notebook `11_fuente_postgres`:** 6 celdas (`%run` · conexión y rotación · esquema · `poblar` · `mutar` · foto). Solo define funciones.

## 11.5 Ejecutarlo: `11b_crear_fuente`

Creá el notebook **`11b_crear_fuente`**. Este sí ejecuta.

### Celda 1

```text
%run ./11_fuente_postgres
```

### Celda 2 — ¿Llegamos a la base?

```python
# 1) ¿Llegamos a la base? Medimos cuánto tarda la primera conexión (puede estar "dormida").
t0 = time.time()
with conectar() as con:
    version = con.execute("SELECT version()").fetchone()[0]
primera = round(time.time() - t0, 2)
t0 = time.time()
with conectar() as con:
    con.execute("SELECT 1")
segunda = round(time.time() - t0, 2)
print(version.split(",")[0], "| primera conexión:", primera, "s | segunda:", segunda, "s")
```

Se conecta dos veces y mide cuánto tarda cada una. Si la base estaba "dormida", la primera tarda más.

**Si falla con timeout:** es la red, no tu código. Mirá la sección "La medición que cambió el plan" al principio de esta guía.

### Celda 3 — Rotar la contraseña provisoria

```python
# 2) Rotar la contraseña provisoria por una al azar que nadie vio.
print("Contraseña rotada; largo de la nueva:", rotar_password())
```

Después de esta celda, la contraseña que escribiste en el SQL Editor y en la cajita **ya no sirve**.

### Celda 4 — Esquema y carga inicial, dos veces

```python
# 3) Esquema y carga inicial. poblar() se corre DOS veces: la segunda no debe cambiar nada.
print(crear_esquema())
print("poblar():", poblar())
foto_1 = estado_fuente()
poblar()
foto_2 = estado_fuente()
idempotente = (foto_1["pedidos"], foto_1["items"], foto_1["clientes"]) == \
              (foto_2["pedidos"], foto_2["items"], foto_2["clientes"])
print("Después de poblar:", foto_1)
print("¿Idempotente?", idempotente)
```

`poblar()` se ejecuta **dos veces a propósito**: si es idempotente, la segunda no cambia nada.

### Celda 5 — Un día de actividad

```python
# 4) Un día de actividad en la fuente.
resumen_mutar = mutar(seed=1)
foto_3 = estado_fuente()
print("mutar():", resumen_mutar)
print("Después de mutar:", foto_3)
```

### Celda 6 — Resumen

```python
import json
dbutils.notebook.exit(json.dumps({
    "version": version.split(",")[0], "primera_conexion_s": primera, "segunda_conexion_s": segunda,
    "foto_poblar": foto_1, "idempotente": idempotente, "mutar": resumen_mutar, "foto_mutar": foto_3,
}, default=str))
```

**Estructura del notebook `11b_crear_fuente`:** 6 celdas (`%run` · prueba de conexión · rotación · esquema y carga ×2 · mutar · resumen).

### Resultado real (63 s en serverless)

| Comprobación | Resultado |
|---|---|
| Versión | PostgreSQL 17.12 |
| Primera conexión / segunda | 0,51 s / 0,21 s |
| Después de `poblar()` | 300 clientes, 1200 pedidos, 3000 ítems |
| Reparto por estado | cancelled 233 · created 242 · delivered 211 · paid 260 · shipped 254 |
| ¿Idempotente? (segunda `poblar()`) | `True` |
| `mutar(seed=1)` | 40 altas pedidas y **40 insertadas**, 30 cambios, 5 bajas lógicas |
| Después de mutar | 1240 pedidos, 5 borrados lógicos; `created` 252 (242 + 40 − 30), `paid` 290 (260 + 30) |

**Cómo comprobar que tus números están bien:**
- Con `seed=7` en `poblar()` tenés que ver **exactamente** 1200 pedidos y 3000 ítems, y el mismo reparto por estado.
- Después de `mutar(seed=1)`, `created` tiene que subir 10 (40 altas menos 30 que pasaron a `paid`), y `paid` tiene que subir 30.

> **Si volvés a correr `11b`:** `poblar()` no cambia nada (es idempotente), pero `mutar()` **agrega otro día** de actividad (40 altas más). Es lo esperado: la fuente es una película, no una foto.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| `ModuleNotFoundError: psycopg` | `00_config` sin el cambio de esta fase | Reemplazá su primera celda (11.4) |
| `Secret does not exist with scope: andes` | No corriste `11a_secretos` | Corrélo con las cuatro cajitas completas |
| `password authentication failed` | Contraseña provisoria distinta en Neon y en la cajita, o ya rotada | Volvé a ponerle una provisoria en el SQL Editor (`ALTER ROLE andes_ingest PASSWORD '...'`), cargala de nuevo con `11a` y corré `11b` |
| El mensaje también dice `Network is unreachable` con una dirección `2600:...` | Serverless no tiene salida IPv6, y `psycopg` prueba todas las direcciones del host | **No es el problema**: mirá la línea de las direcciones IPv4. En la prueba aparecía aunque la causa real era la contraseña |
| `permission denied for schema public` | Falta el `GRANT` del 11.2 | Ejecutalo en el SQL Editor de Neon |
| Timeout al conectar | Red del workspace, o la base dormida | La función reintenta 3 veces. Si sigue, probá el host desde tu PC |
| El host sale como `[REDACTED]` en los errores | Databricks tapa **cualquier** valor que salió de un secreto, también el host | Es normal. Si necesitás ver el host, está en la consola de Neon |

**Qué aprendiste:**
- Modelar una fuente transaccional: claves primarias y foráneas, `TIMESTAMPTZ`, `NUMERIC` para dinero, índices.
- La diferencia entre borrado lógico y físico.
- Inserciones idempotentes con `ON CONFLICT`, y el peligro de que escondan errores.
- Mínimo privilegio, secretos de Databricks y rotación de credenciales.
- Usar transacciones con `rollback()` para probar algo sin dejar rastro.

---

*Continúa en la Fase 12 (en preparación).*

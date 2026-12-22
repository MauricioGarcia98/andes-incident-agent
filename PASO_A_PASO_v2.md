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
| 12 — API simulada con fallas | **PROBADO CON CAMBIOS** | Clase `FuenteAPI` que imita a `requests.Session` sobre la base de Neon: paginación, token, 5 modos de falla. 18/18 pruebas en dos corridas. Las fallas se guardan en un archivo del volumen (no en memoria) para que las vea cualquier notebook. |
| 13 — Ingesta robusta | **PROBADO CON CAMBIOS** | Recolector con reintentos, backoff, `Retry-After` y verificación del total, contra los 5 modos de falla (7 escenarios). Bronze cuadra con la fuente (1240 filas, suma de importes idéntica) y es idempotente. Guarda todos los códigos HTTP (la extensión guardaba solo el último). |
| 14 — Incremental con watermark | **PROBADO CON CAMBIOS** | Watermark con margen de 10 min + `MERGE` con deduplicación y condición de fecha. Silver idéntico a la fuente (cantidad, suma, borrados, estados) en carga inicial, reintento, día de cambios y recuperación tras una caída (el watermark no se movió). Cambio clave: sesión en UTC. |
| 15 — Reconciliación y contrato de datos | **PROBADO CON CAMBIOS** | Reconciliación contra `/counts` (vigentes contra vigentes) en vez del total del lote: la de la extensión daba +1165 falso. Borrado físico detectado (+3), frenos ante listas parciales, resuelto marcando. Contrato en código antes de Bronze: el cambio de tipo de `amount` quedó bloqueado. Sin contrato, Spark y Delta lo absorbían en silencio. También probados el campo nuevo sin aviso y las altas con fecha vieja (`FALTAN_EN_LAGO`). |
| 16 — Agente ampliado y evaluación | **PROBADO CON CAMBIOS** | 6 fallas reales con ids neutros. Línea base sin IA: 6/6. Agente sin refuerzo: 17/18 en 3 corridas; con refuerzo de fuentes, versión 1: 7/12 (se quedaba sin pasos); corregido: 5/6. Se arreglaron `funcs`, `propose_fix` para lotes de fuentes y los nombres rotos de `gpt-oss`. 623 mil tokens en total. |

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

# Fase 12 — La API de la fuente, simulada, con fallas que podés provocar

**Objetivo:** tener una API que sirva los datos de la base de Neon con todo lo que tiene una API real (paginación, token, límites de velocidad) y que **falle cuando vos querés**.

**Por qué una API, si ya tenemos la base:** en una empresa casi nunca te dan acceso directo a la base de otro equipo; te dan una API. Y una API agrega problemas que una base no tiene:
- te devuelve los datos de a páginas;
- te pide un token que vence;
- te frena si pedís demasiado rápido;
- se cae.

**Por qué que falle a propósito:** para probar que tu recolector (Fase 13) aguanta. Con una API de terceros no podés provocar un 429 o un token vencido cuando querés; con esta, sí, cuantas veces quieras.

### 🔧 Cambio respecto de la extensión: simulada dentro de Databricks

**Qué hacía la extensión:** una API con FastAPI que había que desplegar en un hosting gratuito (con cuenta, despliegue y variables de entorno).

**Qué hace esta guía:** una clase de Python, `FuenteAPI`, que **se comporta igual** que esa API y vive en un notebook. Igual que la original:
- lee de la misma base de Neon;
- usa las mismas rutas, los mismos parámetros y los mismos códigos de error;
- tiene los mismos 5 modos de falla.

**Por qué (decisión de Nahuel):** el objetivo de la v2 es aprender a **consumir** una fuente que falla, no a operar un servidor. Desplegar y mantener un hosting suma piezas que se rompen sin enseñar nada de ingeniería de datos.

**Qué se pierde, con honestidad:**
- La API no tiene una URL pública, así que no la podés abrir desde el navegador.
- No hay red de por medio entre el recolector y la API: las fallas de red se **simulan**. La conexión a Neon, en cambio, sí es real.

Si más adelante querés la API "de verdad", el código FastAPI completo está en la Fase 12 de `docs/original/Proyecto_DE3_Fuentes_Reales.md`. Las rutas y respuestas son las mismas, así que el recolector funciona contra las dos.

**El truco que lo hace posible:** la clase imita a `requests.Session`, la herramienta estándar de Python para hablar con APIs. Tiene el mismo método `.get(url, params=..., headers=..., timeout=...)` y devuelve un objeto con `.status_code`, `.headers` y `.json()`. El recolector de la Fase 13 no sabe si del otro lado hay un servidor o una clase. Este patrón se llama **doble de prueba** (*test double*), y es lo mismo que se hace en los tests profesionales para no depender de servicios externos.

## 12.1 Qué expone la API

| Ruta | Qué devuelve | Detalles |
|---|---|---|
| `/health` | Estado del servicio | Sin token. Sirve para monitoreo |
| `/orders` | Pedidos, de a páginas | Parámetros: `updated_since`, `page`, `page_size` (1 a 1000). Requiere token |
| `/customers` | Clientes, de a páginas | Igual que `/orders` |
| `/counts` | Totales de la fuente | Para la reconciliación (Fase 15). Requiere token. **No sufre fallas**: es la ruta de control |
| `activar_caos(modo, veces)` | Activa una falla | Equivale a `POST /admin/chaos`. Requiere el token de **administración**, que es otro |

**Los 5 modos de falla:**

| Modo | Qué devuelve | Qué simula |
|---|---|---|
| `server_error` | 500 | El servidor se rompió por dentro |
| `rate_limit` | 429 con el encabezado `Retry-After: 2` | "Pediste demasiado rápido: esperá 2 segundos" |
| `expired_token` | 401 `Token expired` | Tu credencial venció. Reintentar no lo arregla |
| `short_page` | Media página, pero `has_more` sigue en verdadero | La falla más traicionera: no hay error, solo faltan filas |
| `timeout` | No contesta | El servidor está colgado. Para el cliente es un *timeout*, que es distinto de un error |

**Qué significan los códigos HTTP:** son números de 3 cifras que resumen cómo salió una petición.
- **2xx** = bien.
- **4xx** = el problema es tuyo (token, parámetros).
- **5xx** = el problema es del servidor.

La diferencia importa: **un 5xx puede arreglarse solo** si esperás, **un 4xx no**.

## 12.2 El notebook `12_api_simulada`

Creá el notebook **`12_api_simulada`**. Solo define cosas.

### Celda 1

```text
%run ./11_fuente_postgres
```

Trae la conexión a Neon (y, a través de ella, `00_config`).

### Celda 2 — Tokens y constantes

```python
# Los tokens de la API viven en el mismo scope de secretos que la base. Se crean una sola vez,
# al azar, y nunca se imprimen.
import json
import os
import urllib.parse
from decimal import Decimal

import requests


def asegurar_tokens_api():
    """Crea los tokens de la API si todavía no existen. Devuelve qué claves hay (no sus valores)."""
    existentes = {s.key for s in w.secrets.list_secrets(SCOPE)}
    for clave in ("api_token", "api_admin_token"):
        if clave not in existentes:
            w.secrets.put_secret(scope=SCOPE, key=clave, string_value=_secrets.token_urlsafe(32))
    return sorted(k for k in {s.key for s in w.secrets.list_secrets(SCOPE)} if k.startswith("api_"))


API_BASE = "sim://andes-api"        # en una API real sería https://... ; acá solo identifica la fuente
CAOS_ARCHIVO = f"{LANDING}/_api/caos.json"
MODOS = ("off", "server_error", "rate_limit", "timeout", "expired_token", "short_page")
RETARDO_TIMEOUT_S = 30              # cuánto "tarda" la API colgada: más que cualquier timeout razonable
```

**Cómo leerla:**
- **Dos tokens distintos:** `api_token` sirve para **leer** datos y `api_admin_token` para **cambiar el comportamiento** del servicio (activar fallas). Nunca se usa el mismo para las dos cosas: si se filtra el de lectura, nadie puede romper el servicio con él.
- `asegurar_tokens_api()`: los crea **solo si no existen**, con 43 caracteres al azar, y los guarda en el mismo scope `andes` de la Fase 11. Devuelve los **nombres**, nunca los valores.
- `API_BASE = "sim://andes-api"`: en una API real sería `https://...`. Acá solo identifica de dónde vienen los datos.
- `CAOS_ARCHIVO`: dónde se guarda qué falla está activa (ver la celda 3).
- `RETARDO_TIMEOUT_S = 30`: cuánto "tarda" la API cuando está colgada.

### Celda 3 — Respuestas y estado de las fallas

```python
class Respuesta:
    """Lo mínimo de requests.Response que usa un cliente: código, encabezados, cuerpo."""

    def __init__(self, status_code, cuerpo, headers=None):
        self.status_code = status_code
        self.headers = headers or {}
        self._cuerpo = cuerpo
        self.text = json.dumps(cuerpo, ensure_ascii=False)

    def json(self):
        return json.loads(self.text)


def _leer_caos():
    try:
        with open(CAOS_ARCHIVO) as f:
            return json.load(f)
    except FileNotFoundError:
        return {"mode": "off", "remaining": 0}


def _guardar_caos(caos):
    os.makedirs(os.path.dirname(CAOS_ARCHIVO), exist_ok=True)
    with open(CAOS_ARCHIVO, "w") as f:
        json.dump(caos, f)


def _a_json(valor):
    """Convierte lo que devuelve Postgres a algo que JSON entiende."""
    if isinstance(valor, (dt.datetime, dt.date)):
        return valor.isoformat()
    if isinstance(valor, Decimal):
        return float(valor)
    return valor
```

**Cómo leerla:**
- `class Respuesta`: imita lo que devuelve `requests` (`status_code`, `headers`, `text`, `.json()`).
  - `.json()` **vuelve a leer** el texto en vez de devolver el diccionario original. Así nadie puede modificar la respuesta por accidente, igual que con una API real.
- `_leer_caos()` / `_guardar_caos()`: la falla activa se guarda en un **archivo JSON del volumen**. Si el archivo no existe todavía, significa "sin fallas".
- `_a_json()`: Postgres devuelve fechas (`datetime`) y decimales (`Decimal`), que JSON no sabe escribir. Las fechas se pasan a texto ISO (`2026-12-18T02:59:34+00:00`) y los decimales a número.

### 🔧 Cambio respecto de la extensión: las fallas se guardan en un archivo, no en memoria

**En la extensión:** las fallas vivían en un diccionario de Python (`CHAOS = {...}`) dentro del servidor.

**Por qué no alcanza acá:** la memoria de Python es **de cada notebook**. Si activás una falla en un notebook y el recolector corre en otro (o en una tarea del Job), el recolector no la vería.

**Con el archivo en el volumen:** la falla es visible para cualquier notebook, como un servidor real que es el mismo para todos los clientes. Además, si un notebook se reinicia a la mitad, la falla sigue activa.

### Celda 4 — La API

```python
class FuenteAPI:
    """API REST simulada de la fuente AndesRetail. Se usa como un requests.Session:

        with FuenteAPI() as sesion:
            r = sesion.get(f"{API_BASE}/orders", params={...},
                           headers={"Authorization": f"Bearer {token}"}, timeout=15)

    Rutas: /health, /orders, /customers, /counts. Las fallas se activan con activar_caos()."""

    def __init__(self):
        self._con = None
        self.peticiones = 0

    # --- como requests.Session: se puede usar con "with" y reutiliza la conexión ---
    def __enter__(self):
        self._con = conectar()
        return self

    def __exit__(self, *exc):
        if self._con is not None:
            self._con.close()
            self._con = None

    def _consultar(self, sql_texto, params=()):
        if self._con is not None:
            return self._con.execute(sql_texto, params)
        with conectar() as con:                      # fuera de "with": una conexión por petición
            return con.execute(sql_texto, params).fetchall()

    def _filas(self, sql_texto, params=()):
        r = self._consultar(sql_texto, params)
        return r.fetchall() if hasattr(r, "fetchall") else r

    # --- la puerta de entrada: el equivalente a recibir una petición HTTP ---
    def get(self, url, params=None, headers=None, timeout=None):
        self.peticiones += 1
        ruta = urllib.parse.urlparse(url).path or url
        params, headers = params or {}, headers or {}

        if ruta == "/health":                          # sin autenticación
            return Respuesta(200, {"status": "ok", "chaos": _leer_caos()["mode"],
                                   "served_requests": self.peticiones})

        caos = _leer_caos()
        activo = caos["mode"] if caos["remaining"] > 0 else "off"

        def consumir():                                 # cada falla activada se "gasta" una vez
            caos["remaining"] -= 1
            _guardar_caos(caos)

        # 1) Autenticación (como el Depends(auth) de FastAPI): va primero.
        if activo == "expired_token":
            consumir()
            return Respuesta(401, {"detail": "Token expired"})
        if headers.get("Authorization") != f"Bearer {dbutils.secrets.get(SCOPE, 'api_token')}":
            return Respuesta(401, {"detail": "Invalid or missing token"})

        # 2) /counts no sufre fallas: es la ruta de control para reconciliar (Fase 15).
        if ruta == "/counts":
            r = self._filas("SELECT count(*), count(*) FILTER (WHERE is_deleted), max(updated_at) FROM orders")[0]
            return Respuesta(200, {"orders_total": r[0], "orders_deleted": r[1],
                                   "max_updated_at": _a_json(r[2])})
        if ruta not in ("/orders", "/customers"):
            return Respuesta(404, {"detail": f"Ruta desconocida: {ruta}"})

        # 3) Fallas del servidor.
        if activo == "server_error":
            consumir()
            return Respuesta(500, {"detail": "Internal server error"})
        if activo == "rate_limit":
            consumir()
            return Respuesta(429, {"detail": "Too many requests"}, {"Retry-After": "2"})
        if activo == "timeout":
            consumir()
            espera = RETARDO_TIMEOUT_S if timeout is None else min(timeout, RETARDO_TIMEOUT_S)
            time.sleep(espera)
            if timeout is not None and timeout < RETARDO_TIMEOUT_S:
                raise requests.Timeout(f"la API no respondió en {timeout}s")

        # 4) short_page: solo en /orders, devuelve media página sin avisar.
        media_pagina = activo == "short_page" and ruta == "/orders"
        if media_pagina:
            consumir()
        return self._paginado(ruta, params, media_pagina)

    def _paginado(self, ruta, params, media_pagina):
        try:
            desde = dt.datetime.fromisoformat(
                str(params.get("updated_since", "1970-01-01T00:00:00Z")).replace("Z", "+00:00"))
            pagina, tamano = int(params.get("page", 1)), int(params.get("page_size", 200))
        except ValueError:
            return Respuesta(400, {"detail": "updated_since debe ser ISO 8601; page y page_size, enteros"})
        if pagina < 1 or not 1 <= tamano <= 1000:
            return Respuesta(400, {"detail": "page >= 1 y 1 <= page_size <= 1000"})

        tabla, clave, columnas = (
            ("orders", "order_id",
             ["order_id", "customer_id", "store_id", "order_ts", "status", "amount", "is_deleted", "updated_at"])
            if ruta == "/orders" else
            ("customers", "customer_id", ["customer_id", "email", "city", "is_deleted", "updated_at"]))

        total = self._filas(f"SELECT count(*) FROM {tabla} WHERE updated_at > %s", (desde,))[0][0]
        limite = max(1, tamano // 2) if media_pagina else tamano   # short_page: media página, sin avisar
        filas = self._filas(
            f"SELECT {', '.join(columnas)} FROM {tabla} WHERE updated_at > %s "
            f"ORDER BY updated_at, {clave} LIMIT %s OFFSET %s",
            (desde, limite, (pagina - 1) * tamano))
        return Respuesta(200, {"page": pagina, "page_size": tamano, "total": total,
                               "has_more": pagina * tamano < total,
                               "data": [{c: _a_json(v) for c, v in zip(columnas, f)} for f in filas]})
```

**Cómo leerla, por partes:**

1. **`__enter__` / `__exit__`:** permiten usar la clase con `with FuenteAPI() as sesion:`. Al entrar abre **una** conexión a Neon y la reutiliza en todas las peticiones; al salir la cierra. Es lo que hace `requests.Session()` con las conexiones HTTP. Sin `with`, cada petición abre y cierra su propia conexión. Medido en 12.3: **6,6 veces más lento**.
2. **`get()` y el orden de los controles.** Copia el orden de la API original:
   1. `/health` responde siempre, sin token.
   2. **Autenticación:** primero el modo `expired_token` y después el token. Un pedido sin token recibe 401 **sin gastar** una falla activada.
   3. `/counts` responde sin fallas.
   4. Las fallas del servidor (`server_error`, `rate_limit`, `timeout`).
   5. `short_page`, solo en `/orders`.
3. **`consumir()`:** cada falla activada se "gasta" en una petición. Que sean **finitas** es la clave: así podés probar que el cliente **se recupera** después de N fallas.
4. **El timeout:** la API "se cuelga" `RETARDO_TIMEOUT_S` segundos. Si el cliente dijo que espera menos (`timeout=15`), a los 15 s recibe `requests.Timeout`: la misma excepción que le daría `requests` con un servidor real.
5. **`_paginado()`:**
   - `ORDER BY updated_at, {clave}`: al paginar, **ordenar es obligatorio**. Sin un orden estable, dos páginas pueden repetir una fila o saltearse otra. Se ordena por la fecha **y** por la clave primaria para desempatar.
   - `LIMIT ... OFFSET ...`: la "ventana" de la página. La página 3 de a 200 son las filas 401 a 600.
   - `total` y `has_more`: el cliente **tiene que seguir pidiendo mientras `has_more` sea verdadero**. Si corta antes, se lleva media tabla **sin ningún error**.
   - `short_page` devuelve `tamano // 2` filas, pero **calcula `has_more` con el tamaño pedido**: por eso un cliente que corta "cuando la página viene incompleta" pierde datos.
   - `{tabla}` va dentro del SQL con f-string, pero **solo** puede valer `orders` o `customers` (lo decide el código, nunca el usuario). Los valores del usuario van siempre como parámetros (`%s`).

### Celda 5 — El panel de administración

```python
def activar_caos(modo, veces=1, admin_token=None):
    """El equivalente a POST /admin/chaos: la API falla de esta forma en las próximas `veces` peticiones."""
    if admin_token != dbutils.secrets.get(SCOPE, "api_admin_token"):
        return Respuesta(403, {"detail": "Forbidden"})
    if modo not in MODOS:
        return Respuesta(400, {"detail": f"mode debe ser uno de {MODOS}"})
    caos = {"mode": modo, "remaining": 0 if modo == "off" else int(veces)}
    _guardar_caos(caos)
    return Respuesta(200, {"chaos": caos})
```

Activa una falla para las próximas `veces` peticiones. Exige el token de administración (403 si no es) y un modo válido (400 si no es). `activar_caos("off")` apaga todo.

**Estructura del notebook `12_api_simulada`:** 5 celdas (`%run` · tokens y constantes · respuestas y estado · la API · administración). Solo define.

## 12.3 Probarla: `12b_probar_api`

Creá el notebook **`12b_probar_api`**. Prueba cada comportamiento y anota si salió como se esperaba.

### Celda 1

```text
%run ./12_api_simulada
```

### Celda 2 — Preparar

```python
# 1) Tokens de la API (una sola vez) y dejar la API sin fallas activas.
print("Tokens en el scope:", asegurar_tokens_api())
TOKEN = dbutils.secrets.get(SCOPE, "api_token")
ADMIN = dbutils.secrets.get(SCOPE, "api_admin_token")
AUTH = {"Authorization": f"Bearer {TOKEN}"}
activar_caos("off", admin_token=ADMIN)

pruebas = []


def probar(nombre, ok, detalle):
    pruebas.append({"prueba": nombre, "ok": bool(ok), "detalle": detalle})
    print(("OK   " if ok else "FALLA"), nombre, "|", detalle)
```

Crea los tokens (solo la primera vez), los lee del secreto **sin imprimirlos**, arma el encabezado `Authorization: Bearer <token>` y apaga cualquier falla que haya quedado activa. `probar()` anota cada resultado.

**Qué es `Bearer`:** la forma estándar de mandar un token en HTTP. Significa "al portador": quien tenga el token, entra. Por eso un token se cuida como una contraseña.

### Celda 3 — Lo básico

```python
# 2) Lo básico: salud, paginación, autenticación, conteos.
api = FuenteAPI()

r = api.get(f"{API_BASE}/health")
probar("health sin token", r.status_code == 200 and r.json()["status"] == "ok", r.json())

r = api.get(f"{API_BASE}/orders", params={"page_size": 2}, headers=AUTH)
c = r.json()
probar("orders page_size=2", r.status_code == 200 and len(c["data"]) == 2 and c["has_more"],
       {"filas": len(c["data"]), "total": c["total"], "has_more": c["has_more"], "primera": c["data"][0]})

r = api.get(f"{API_BASE}/orders")
probar("orders sin token -> 401", r.status_code == 401, r.json())

r = api.get(f"{API_BASE}/orders", headers={"Authorization": "Bearer cualquiera"})
probar("orders token inválido -> 401", r.status_code == 401, r.json())

r = api.get(f"{API_BASE}/orders", params={"updated_since": "ayer"}, headers=AUTH)
probar("updated_since inválido -> 400", r.status_code == 400, r.json())

r = api.get(f"{API_BASE}/counts", headers=AUTH)
probar("counts", r.status_code == 200, r.json())
TOTAL = r.json()["orders_total"]
```

### Celda 4 — Paginación completa y filtro incremental

```python
# 3) Paginación completa: recorrer todas las páginas trae TODAS las filas, sin repetir.
ids, pagina, paginas = [], 1, 0
with FuenteAPI() as sesion:                       # reutiliza la conexión, como requests.Session
    t0 = time.time()
    while True:
        c = sesion.get(f"{API_BASE}/orders", params={"page": pagina, "page_size": 200}, headers=AUTH).json()
        ids += [f["order_id"] for f in c["data"]]
        paginas += 1
        if not c["has_more"]:
            break
        pagina += 1
    seg = round(time.time() - t0, 2)
probar("paginación completa", len(ids) == TOTAL and len(set(ids)) == len(ids),
       {"filas": len(ids), "distintas": len(set(ids)), "total_counts": TOTAL, "paginas": paginas, "segundos": seg})

# La misma paginación SIN "with": cada petición abre y cierra su propia conexión a Neon.
t0 = time.time()
n = sum(len(api.get(f"{API_BASE}/orders", params={"page": k, "page_size": 200}, headers=AUTH).json()["data"])
        for k in range(1, paginas + 1))
probar("paginación sin reutilizar conexión", n == TOTAL,
       {"filas": n, "segundos": round(time.time() - t0, 2), "con_sesion_segundos": seg})

# 4) Filtro incremental: solo lo cambiado después de una fecha.
corte = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).isoformat()
c = api.get(f"{API_BASE}/orders", params={"updated_since": corte, "page_size": 1000}, headers=AUTH).json()
probar("updated_since (último día)", c["total"] < TOTAL and all(f["updated_at"] > corte for f in c["data"]),
       {"desde": corte[:19], "total": c["total"], "devueltas": len(c["data"])})
```

**Las tres comprobaciones:**
- Recorrer todas las páginas trae **exactamente** el total que informa `/counts`, **sin repetidos**: eso prueba que el orden estable funciona.
- Hacer lo mismo sin `with` mide cuánto cuesta abrir una conexión por petición.
- `updated_since` con la fecha de ayer trae solo lo que cambió en el último día. Esa es la base de la ingesta incremental de la Fase 14.

### Celda 5 — Los cinco modos de falla

```python
# 5) Los cinco modos de falla.
def codigos(n, **kw):
    return [api.get(f"{API_BASE}/orders", headers=AUTH, **kw).status_code for _ in range(n)]

activar_caos("server_error", 2, admin_token=ADMIN)
s = codigos(3)
probar("server_error x2 -> 500, 500, 200", s == [500, 500, 200], s)

activar_caos("rate_limit", 1, admin_token=ADMIN)
r = api.get(f"{API_BASE}/orders", headers=AUTH)
probar("rate_limit -> 429 con Retry-After", r.status_code == 429 and r.headers.get("Retry-After") == "2",
       {"codigo": r.status_code, "Retry-After": r.headers.get("Retry-After"), "siguiente": codigos(1)})

activar_caos("expired_token", 1, admin_token=ADMIN)
s = codigos(2)
probar("expired_token x1 -> 401, 200", s == [401, 200], s)

activar_caos("server_error", 1, admin_token=ADMIN)
r = api.get(f"{API_BASE}/orders")                                  # sin token, con falla activa
s = codigos(2)
probar("sin token no gasta la falla", r.status_code == 401 and s == [500, 200], {"sin_token": r.status_code, "despues": s})

activar_caos("short_page", 1, admin_token=ADMIN)
c = api.get(f"{API_BASE}/orders", params={"page_size": 200}, headers=AUTH).json()
probar("short_page -> media página y has_more", len(c["data"]) == 100 and c["has_more"],
       {"filas": len(c["data"]), "page_size": c["page_size"], "has_more": c["has_more"], "total": c["total"]})

activar_caos("timeout", 1, admin_token=ADMIN)
t0 = time.time()
try:
    api.get(f"{API_BASE}/orders", headers=AUTH, timeout=3)
    resultado = "respondió (mal)"
except requests.Timeout as e:
    resultado = f"requests.Timeout: {e}"
probar("timeout=3 -> requests.Timeout a los ~3 s", resultado.startswith("requests.Timeout"),
       {"resultado": resultado, "segundos": round(time.time() - t0, 1), "siguiente": codigos(1)})

# 6) El panel de administración.
probar("activar_caos con token equivocado -> 403", activar_caos("server_error", 1, admin_token=TOKEN).status_code == 403, "403")
probar("modo inválido -> 400", activar_caos("explotar", 1, admin_token=ADMIN).status_code == 400, "400")
activar_caos("off", admin_token=ADMIN)
probar("estado final sin fallas", api.get(f"{API_BASE}/health").json()["chaos"] == "off", api.get(f"{API_BASE}/health").json())
```

### Celda 6 — Resumen

```python
dbutils.notebook.exit(json.dumps({"aprobadas": sum(p["ok"] for p in pruebas), "total": len(pruebas),
                                  "pruebas": pruebas}, default=str, ensure_ascii=False))
```

**Estructura del notebook `12b_probar_api`:** 6 celdas (`%run` · preparar · básico · paginación · fallas · resumen).

### Resultado real

Dos corridas: 71 s (17 pruebas) y 73 s (18, con la medición sin sesión agregada). **Todas aprobadas en las dos.**

| Prueba | Resultado real |
|---|---|
| `/health` sin token | 200, `chaos: off` |
| `/orders?page_size=2` | 2 filas, `total` 1240, `has_more: true`. `amount` llega como número (399.31) y las fechas como texto ISO |
| Sin token / token inválido | 401 `Invalid or missing token` |
| `updated_since=ayer` (texto no válido) | 400 |
| `/counts` | 1240 pedidos, 5 borrados lógicos |
| Paginación completa, con sesión | 1240 filas, 1240 distintas, 7 páginas, **0,48 s** |
| Paginación completa, sin sesión | 1240 filas, **3,17 s** (6,6 veces más lento) |
| `updated_since` = hace 24 h | 157 pedidos: los 40 nuevos, los 30 cambiados y los 5 borrados de `mutar()`, más los pedidos originales cuya fecha cae en esas 24 h |
| `server_error` ×2 | `[500, 500, 200]`: dos fallas y se recupera |
| `rate_limit` ×1 | 429 con `Retry-After: 2`; la siguiente, 200 |
| `expired_token` ×1 | `[401, 200]` |
| Sin token con `server_error` activo | 401, y la falla **no se gasta**: después `[500, 200]` |
| `short_page` ×1 | 100 filas de 200 pedidas, `has_more: true`, sin ningún error |
| `timeout` con `timeout=3` | `requests.Timeout` a los 3,1 s; la siguiente, 200 |
| Token equivocado en `activar_caos` / modo inválido | 403 / 400 |

> **Tus números de la fila de 157** van a depender de cuándo corriste `11b` (el filtro es "las últimas 24 horas"). Lo que no puede fallar: todas las filas devueltas tienen `updated_at` posterior al corte.

### 🧪 Qué pasó cuando lo probé

- **Salió todo al primer intento.** El único ajuste fue de diseño, antes de correr: en mi primera versión las fallas se aplicaban **antes** de mirar el token. Al compararla con la API original vi que ahí la autenticación va primero (`Depends(auth)`) y lo corregí. Para eso está la prueba "sin token no gasta la falla".
- **La medición de la sesión salió de una duda:** la extensión dice que reutilizar la conexión es "mucho más rápido", pero no da un número. Ahora lo hay: 0,48 s contra 3,17 s para 7 páginas.
  - **Por qué tanta diferencia:** cada conexión nueva lee 4 secretos y negocia el cifrado (TLS) con Neon desde cero.
  - Con 1240 filas no importa; con 500 páginas serían 3,5 minutos contra 35 segundos.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| Todas las peticiones dan 401 `Token expired` | Quedó activo `expired_token` | `activar_caos("off", admin_token=ADMIN)` |
| `FileNotFoundError` con `/Volumes/...` | La carpeta `landing` no existe | Corré `00_config` (crea el volumen) |
| `Secret does not exist ... api_token` | No se ejecutó `asegurar_tokens_api()` | Es la celda 2 de `12b` |
| 403 al activar una falla | Usaste el token de lectura en vez del de administración | `admin_token=dbutils.secrets.get("andes", "api_admin_token")` |
| La paginación trae filas repetidas | Falta el `ORDER BY` o no incluye la clave primaria | Revisá `_paginado` |
| `Object of type Decimal is not JSON serializable` | Falta `_a_json` | Es lo que convierte `Decimal` y fechas |

**Qué aprendiste:**
- Qué es una API REST: rutas, parámetros, token `Bearer` y códigos 2xx, 4xx y 5xx.
- Por qué paginar exige un orden estable, y cómo `has_more` y `total` protegen de llevarse datos a medias.
- `Retry-After`, y la diferencia entre un error y un timeout.
- Separar el token de lectura del de administración.
- Qué es un doble de prueba, y por qué reutilizar la conexión importa (medido: 6,6 veces).

---

# Fase 13 — El recolector robusto y la carga a Bronze

**Objetivo:** traer los datos de la API con un cliente que **aguanta que la fuente falle** y que, cuando no puede, **deja registrado por qué**. Después, cargar lo traído a Bronze.

**Por qué:** esta es la diferencia entre "leí un archivo" y "ingerí de un sistema". Un cliente ingenuo pierde datos **sin dar error**, que es la peor forma de fallar.

**Las cuatro reglas del cliente** (todo el código de esta fase sale de acá):
1. **Reintentar solo lo que tiene sentido reintentar.**
   - Un 500, un 429 o un timeout son temporales: se reintentan.
   - Un 401 (token inválido) o un 400 (pedido mal armado) **no se arreglan reintentando**: se falla rápido y se avisa.
2. **Esperar cada vez más (backoff exponencial):** 1 s, 2 s, 4 s, 8 s. Si todos los clientes reintentan de inmediato, terminan de tumbar al servicio que ya estaba sufriendo.
3. **Respetar `Retry-After`:** si la API dice cuántos segundos esperar, se espera eso.
4. **No creerle a la última página:** se sigue mientras `has_more` sea verdadero y al final se **compara lo recibido con el `total`** que informó la fuente. Si no coinciden, el lote está incompleto y **no se carga**.

### 🔧 Cambios respecto de la extensión

| Tema | Extensión | Esta guía | Por qué |
|---|---|---|---|
| Dónde corre | Script en tu PC (`collector.py`) | Notebook `13_recolector` | La red de Databricks llega a la fuente (V2-A) |
| Contra qué | `requests.Session()` y una URL | `ABRIR_SESION = FuenteAPI` | La API simulada de la Fase 12. Para una API real se cambia **una línea** |
| Token | `.env` | Secreto `api_token` | Igual que la base |
| Códigos HTTP | Guardaba **solo el último** (`http_status`) | Guarda **todos**, en orden (`codigos`) | Con el último solo, un 429 que se recuperó queda como `http=200` y el agente no puede ver que hubo límite de velocidad (hueco 4.4 de la comparación) |
| SQL de borrado por lote | Con f-string (`'{batch_id}'`) | Con parámetros (`:b`) | El mismo criterio de seguridad que la v1 |
| Carga a Bronze | Siempre que hubiera archivo | Solo las fuentes con estado `SUCCESS` (`ingestar_lote`) | Un lote incompleto **no** se carga |

## 13.1 El notebook `13_recolector`

### Celda 1

```text
%run ./12_api_simulada
```

### Celda 2 — Configuración y errores propios

```python
# Recolector: trae datos de la API con reintentos, backoff y paginación completa, y deja el JSON
# crudo en el volumen. Contra la API real, alcanza con cambiar ABRIR_SESION por requests.Session
# y API_BASE por la URL https://... : el resto del código es el mismo.
REINTENTABLES = {429, 500, 502, 503, 504}
MAX_INTENTOS = 5
TIMEOUT_S = 15
ABRIR_SESION = FuenteAPI            # contra una API real: requests.Session
RAW = f"{LANDING}/raw"


class ErrorDeIngesta(Exception):
    """Error de ingesta que transporta las métricas de lo que pasó (la evidencia para el agente)."""

    def __init__(self, mensaje, metricas=None):
        super().__init__(mensaje)
        self.metricas = metricas or {}


class IngestaIncompleta(ErrorDeIngesta):
    """La fuente respondió bien pero faltaron filas: no se debe cargar como válido."""


class FuenteCaida(ErrorDeIngesta):
    """La fuente no respondió después de todos los reintentos, o el error no se arregla reintentando."""
```

**Cómo leerla:**
- `REINTENTABLES = {429, 500, 502, 503, 504}`: la regla 1 escrita **como dato**, no enterrada en un `if`. Así se ve y se discute.
- `TIMEOUT_S = 15`: **el valor más importante de todo el recolector.** Sin timeout, una petición puede quedarse esperando para siempre y el Job se cuelga sin error.
- `ABRIR_SESION = FuenteAPI`: con qué se habla. Contra una API real sería `requests.Session`, y `API_BASE` sería `https://...`.
- **Errores propios que llevan la evidencia adentro.** `FuenteCaida` e `IngestaIncompleta` heredan de `ErrorDeIngesta`, que guarda el diccionario `metricas` (`e.metricas`).
  - **Por qué importa:** si al fallar se pierden los reintentos y el código HTTP, el agente no puede distinguir un 401 de un 500, que es justo lo que le vamos a pedir en la Fase 16.
  - La regla general: **cuando algo falla, el error tiene que llevar la evidencia, no solo el mensaje.**

### Celda 3 — Una petición con reintentos

```python
def pedir(ruta, params, sesion, metricas):
    """Una petición con reintentos. Devuelve el JSON o lanza una excepción con las métricas."""
    token = dbutils.secrets.get(SCOPE, "api_token")
    espera = 1.0
    for intento in range(1, MAX_INTENTOS + 1):
        try:
            r = sesion.get(f"{API_BASE}{ruta}", params=params,
                           headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT_S)
        except requests.Timeout:
            metricas["timeouts"] += 1
            metricas["codigos"].append("timeout")
            metricas["ultimo_error"] = f"timeout tras {TIMEOUT_S}s"
            if intento == MAX_INTENTOS:
                raise FuenteCaida(f"timeout en {ruta} tras {MAX_INTENTOS} intentos", metricas)
            time.sleep(espera); espera *= 2; metricas["reintentos"] += 1
            continue
        except requests.ConnectionError as e:
            metricas["codigos"].append("sin_conexion")
            metricas["ultimo_error"] = f"conexión: {str(e)[:200]}"
            if intento == MAX_INTENTOS:
                raise FuenteCaida(f"sin conexión con {API_BASE}: {str(e)[:200]}", metricas)
            time.sleep(espera); espera *= 2; metricas["reintentos"] += 1
            continue

        metricas["http_status"] = r.status_code
        metricas["codigos"].append(r.status_code)
        if r.status_code == 200:
            return r.json()

        if r.status_code in REINTENTABLES:
            metricas["ultimo_error"] = f"HTTP {r.status_code}"
            if intento == MAX_INTENTOS:
                raise FuenteCaida(f"HTTP {r.status_code} en {ruta} tras {MAX_INTENTOS} intentos", metricas)
            retry_after = r.headers.get("Retry-After")
            pausa = float(retry_after) if retry_after and retry_after.isdigit() else espera
            time.sleep(pausa); espera *= 2; metricas["reintentos"] += 1
            continue

        # 401, 403, 400, 404: no se arreglan reintentando
        raise FuenteCaida(f"HTTP {r.status_code} no reintentable en {ruta}: {r.text[:200]}", metricas)

    raise FuenteCaida("se agotaron los intentos", metricas)
```

**Cómo leerla, por caminos:**

| Qué pasó | Qué hace | Por qué |
|---|---|---|
| `requests.Timeout` | Anota `timeout`, espera y reintenta | El servidor no contestó; quizás después sí |
| `requests.ConnectionError` | Anota `sin_conexion`, espera y reintenta | No se pudo ni conectar (red, DNS) |
| 200 | Devuelve el cuerpo | Salió bien |
| 429 / 5xx | Espera `Retry-After` si vino, si no su propio backoff, y reintenta | Es temporal |
| 401, 403, 400, 404 | **Falla de inmediato** | Reintentar no lo arregla: solo gasta tiempo y puede bloquearte la cuenta |

- `espera *= 2` es el backoff exponencial.
- `metricas["codigos"].append(...)` anota **cada** intento. Es el cambio respecto de la extensión.
- Al llegar a `MAX_INTENTOS` (5) se rinde con `FuenteCaida`: 5 intentos son **4 esperas** (1 + 2 + 4 + 8 = 15 s).

### Celda 4 — Todas las páginas, verificadas

```python
def traer_todo(ruta, updated_since, page_size=200, max_paginas=200):
    """Recorre TODAS las páginas y verifica que lo recibido coincida con el total informado."""
    metricas = {"paginas": 0, "reintentos": 0, "timeouts": 0, "http_status": None, "codigos": [],
                "ultimo_error": None, "total_informado": None, "filas": 0}
    filas, pagina = [], 1
    with ABRIR_SESION() as sesion:
        while pagina <= max_paginas:
            cuerpo = pedir(ruta, {"updated_since": updated_since, "page": pagina,
                                  "page_size": page_size}, sesion, metricas)
            filas.extend(cuerpo.get("data", []))
            metricas["paginas"] = pagina
            metricas["total_informado"] = cuerpo.get("total")
            if not cuerpo.get("has_more"):
                break
            pagina += 1
        else:
            raise IngestaIncompleta(f"se alcanzó el máximo de {max_paginas} páginas en {ruta}", metricas)

    metricas["filas"] = len(filas)
    total = metricas["total_informado"]
    if total is not None and len(filas) != total:
        raise IngestaIncompleta(
            f"{ruta}: la fuente informó {total} filas y recibí {len(filas)} "
            f"en {metricas['paginas']} páginas", metricas)
    return filas, metricas


def guardar_crudo(filas, metricas, fuente, batch_id):
    """Guarda la respuesta cruda como JSON y, al lado, cómo salió la extracción."""
    carpeta = f"{RAW}/{batch_id}"
    os.makedirs(carpeta, exist_ok=True)
    with open(f"{carpeta}/{fuente}.json", "w", encoding="utf-8") as f:
        json.dump(filas, f, ensure_ascii=False)
    with open(f"{carpeta}/{fuente}_meta.json", "w", encoding="utf-8") as f:
        json.dump({"fuente": fuente, "batch_id": batch_id,
                   "extraido_en": dt.datetime.now(dt.timezone.utc).isoformat(), **metricas}, f, ensure_ascii=False)
```

**Cómo leerla:**
- `with ABRIR_SESION() as sesion`: **una** conexión para todas las páginas (medido en la Fase 12: 6,6 veces más rápido).
- `while pagina <= max_paginas: ... else:`: en Python, el `else` de un `while` se ejecuta **solo si el bucle terminó sin `break`**. Acá significa "me quedé sin páginas permitidas", señal de que algo anda mal (por ejemplo, una API que dice `has_more` siempre). Es un **seguro contra bucles infinitos**, como el `max_steps` del agente.
- **La verificación clave:** `if total is not None and len(filas) != total`. Si la fuente informó 1240 y recibiste 1140, faltan 100. Lanzar error es lo correcto: **cargar sería mentir**.
- `guardar_crudo`: deja **dos** archivos:
  - los datos tal como llegaron (`orders.json`);
  - cómo salió la extracción (`orders_meta.json`).

  Cuando dentro de tres días algo no cuadre, ese metadato es tu prueba.

### Celda 5 — El programa principal

```python
def recolectar(batch_id, updated_since="1970-01-01T00:00:00Z", fuentes=(("orders", "/orders"), ("customers", "/customers"))):
    """Trae cada fuente por separado (un fallo en una no cancela la otra) y deja un resumen."""
    carpeta = f"{RAW}/{batch_id}"
    os.makedirs(carpeta, exist_ok=True)          # ANTES de pedir nada: el registro del fallo no depende del éxito
    resumen = {}
    for fuente, ruta in fuentes:
        inicio = time.time()
        estado, error = "SUCCESS", None
        try:
            filas, metricas = traer_todo(ruta, updated_since)
            guardar_crudo(filas, metricas, fuente, batch_id)
        except IngestaIncompleta as e:
            estado, error, metricas = "INCOMPLETE", str(e), e.metricas
        except FuenteCaida as e:
            estado, error, metricas = "SOURCE_DOWN", str(e), e.metricas
        resumen[fuente] = {"batch_id": batch_id, "estado": estado, "error": error,
                           "segundos": round(time.time() - inicio, 1), "updated_since": updated_since, **metricas}
        print(f"{fuente:10s} {estado:12s} filas={metricas.get('filas', 0)} paginas={metricas.get('paginas', 0)} "
              f"reintentos={metricas.get('reintentos', 0)} http={metricas.get('http_status')} "
              f"codigos={metricas.get('codigos')} {'| ' + error if error else ''}")
    with open(f"{carpeta}/ingestion_runs.json", "w", encoding="utf-8") as f:
        json.dump(resumen, f, ensure_ascii=False, indent=2)
    return resumen
```

**Cómo leerla:**
- **Cada fuente por separado:** un fallo en `orders` no cancela `customers`. Así funcionan los pipelines reales, con estado por fuente.
- `os.makedirs(...)` **antes** de pedir nada. Si la carpeta se creara recién al guardar los datos, cuando **todas** las fuentes fallan no habría dónde escribir el resumen: el incidente más grave sería el único que no queda registrado. **El registro del fallo nunca puede depender de que algo haya salido bien.**

**Los tres estados posibles** (los que va a diagnosticar el agente):

| Estado | Qué pasó | Qué debe hacer el sistema |
|---|---|---|
| `SUCCESS` | Llegó todo y coincide con el total | Cargar |
| `INCOMPLETE` | La fuente respondió, pero faltaron filas | **No cargar**; reintentar la extracción |
| `SOURCE_DOWN` | La fuente no respondió tras 5 intentos, o dio un error no reintentable | **No cargar**; avisar |

**Estructura del notebook `13_recolector`:** 5 celdas (`%run` · configuración y errores · `pedir` · `traer_todo` y `guardar_crudo` · `recolectar`). Solo define.

## 13.2 El notebook `13a_ingesta_bronze`

### Celda 1

```text
%run ./13_recolector
```

### Celda 2 — Registrar cómo salió cada extracción

```python
# Registrar cómo salió cada extracción. Es, para las fuentes, lo que ops_pipeline_runs es para el pipeline:
# la materia prima del agente cuando la causa de un incidente está en la extracción.
from pyspark.sql import functions as F

spark.sql("""CREATE TABLE IF NOT EXISTS ops_ingestion_runs (
    batch_id STRING, fuente STRING, estado STRING, filas BIGINT, paginas INT, reintentos INT,
    http_status INT, codigos_http STRING, error_message STRING, segundos DOUBLE, registrado_en TIMESTAMP)""")


def cargar_resumen_ingesta(batch_id):
    """Lee ingestion_runs.json del recolector y lo registra en ops_ingestion_runs (idempotente por lote)."""
    with open(f"{RAW}/{batch_id}/ingestion_runs.json") as f:
        resumen = json.load(f)
    spark.sql("DELETE FROM ops_ingestion_runs WHERE batch_id = :b", {"b": batch_id})
    ahora = dt.datetime.now(dt.timezone.utc)
    filas = [(batch_id, fuente, r["estado"], int(r.get("filas") or 0), int(r.get("paginas") or 0),
              int(r.get("reintentos") or 0), r.get("http_status"), ",".join(str(c) for c in r.get("codigos", [])),
              r.get("error"), float(r["segundos"]), ahora) for fuente, r in resumen.items()]
    schema = ("batch_id string, fuente string, estado string, filas long, paginas int, reintentos int, "
              "http_status int, codigos_http string, error_message string, segundos double, registrado_en timestamp")
    spark.createDataFrame(filas, schema).write.mode("append").saveAsTable("ops_ingestion_runs")
    return resumen
```

**Para qué sirve:** `ops_ingestion_runs` es, para las fuentes, lo que `ops_pipeline_runs` es para el pipeline: **la materia prima del agente**. Sin esta tabla, el agente no puede responder "¿por qué faltan los datos de ayer?" cuando la causa estuvo en la extracción y no en la transformación.

- La columna nueva `codigos_http` guarda los códigos de **todos** los intentos (`429,429,429,200,...`).
- El `DELETE` previo por lote hace que registrar dos veces el mismo lote no duplique filas (idempotencia).

### Celda 3 — Guardar el JSON crudo, tal cual

```python
def ingest_api_raw(batch_id, fuente="orders"):
    """Lee el JSON crudo del volumen y lo guarda en bronze_raw_api sin interpretarlo."""
    ruta = f"{RAW}/{batch_id}/{fuente}.json"
    df = (spark.read.option("multiLine", True).json(ruta)
          .withColumn("batch_id", F.lit(batch_id))
          .withColumn("fuente", F.lit(fuente))
          .withColumn("ingested_at", F.current_timestamp()))
    if spark.catalog.tableExists("bronze_raw_api"):
        spark.sql("DELETE FROM bronze_raw_api WHERE batch_id = :b AND fuente = :f", {"b": batch_id, "f": fuente})
    df.write.mode("append").option("mergeSchema", "true").saveAsTable("bronze_raw_api")
    return df.count()
```

**Cómo leerla:**
- `option("multiLine", True)`: el archivo es **un** arreglo JSON que ocupa varias líneas. Sin esta opción, Spark espera un objeto por línea y falla.
- `mergeSchema: true`: si la fuente agrega un campo, Delta amplía la tabla en vez de fallar. En **Bronze** eso es lo que querés: guardar primero, discutir después. En Silver, al contrario, un campo inesperado tiene que saltar como problema.
- `bronze_raw_api` guarda pedidos **y** clientes en la misma tabla, con la columna `fuente` para distinguirlos.

### Celda 4 — Interpretar el JSON y armar Bronze de pedidos

```python
def bronze_orders_from_api(batch_id):
    """Convierte el JSON crudo de pedidos en filas tipadas de bronze_orders_src."""
    raw = spark.table("bronze_raw_api").where((F.col("batch_id") == F.lit(batch_id)) & (F.col("fuente") == F.lit("orders")))
    df = (raw.select(
            F.col("order_id").cast("string").alias("order_id"),
            F.col("customer_id").cast("string").alias("customer_id"),
            F.col("store_id").cast("string").alias("store_id"),
            F.to_timestamp("order_ts").alias("order_ts"),
            F.col("status").cast("string").alias("status"),
            F.col("amount").cast("decimal(12,2)").alias("amount"),
            F.col("is_deleted").cast("boolean").alias("is_deleted"),
            F.to_timestamp("updated_at").alias("updated_at"))
          .withColumn("batch_id", F.lit(batch_id))
          .withColumn("ingested_at", F.current_timestamp()))
    if spark.catalog.tableExists("bronze_orders_src"):
        spark.sql("DELETE FROM bronze_orders_src WHERE batch_id = :b", {"b": batch_id})
    df.write.mode("append").saveAsTable("bronze_orders_src")
    return df.count()


def ingestar_lote(batch_id):
    """Del volumen a Bronze: registra la extracción y, solo si salió bien, carga los datos."""
    resumen = cargar_resumen_ingesta(batch_id)
    cargado = {}
    for fuente, r in resumen.items():
        if r["estado"] == "SUCCESS":
            cargado[fuente] = ingest_api_raw(batch_id, fuente)
    if "orders" in cargado:
        cargado["bronze_orders_src"] = bronze_orders_from_api(batch_id)
    return {"estados": {f: r["estado"] for f, r in resumen.items()}, "filas_cargadas": cargado}
```

**Cómo leerla:**
- `F.to_timestamp("order_ts")`: convierte el texto ISO en marca de tiempo real. Si no lo convertís, comparar fechas es comparar texto, y da resultados absurdos.
- `cast("decimal(12,2)")`: el dinero vuelve a ser decimal exacto, como en la fuente. **Nunca** `double` para importes.
- Las columnas se nombran una por una en vez de `select("*")`: si la fuente agrega o renombra un campo, lo notás acá y no tres capas más abajo.
- `ingestar_lote()`: registra la extracción y carga **solo** las fuentes que salieron `SUCCESS`.

**Estructura del notebook `13a_ingesta_bronze`:** 4 celdas (`%run` · `ops_ingestion_runs` · JSON crudo · pedidos tipados y `ingestar_lote`). Solo define.

## 13.3 Probarlo contra cada falla: `13b_probar_ingesta`

Creá el notebook **`13b_probar_ingesta`**. Activa cada falla, corre el recolector, carga a Bronze, controla los datos y, al final, **borra** los lotes de prueba para que no los vea el agente.

### Celda 1

```text
%run ./13a_ingesta_bronze
```

### Celda 2 — El recolector contra cada falla

```python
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
```

### Celda 3 — Del volumen a Bronze

```python
# 2) Del volumen a Bronze. Solo se cargan las fuentes que salieron SUCCESS.
carga = {bid: ingestar_lote(bid) for bid, _, _ in ESCENARIOS}
for bid, c in carga.items():
    print(bid, c)
```

### Celda 4 — ¿Lo cargado coincide con la fuente?

```python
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
```

Compara la cantidad de filas **y la suma de los importes** contra la base, mira que las fechas no hayan quedado nulas y que los tipos sean los correctos, y prueba que cargar dos veces el mismo lote no duplique.

### Celda 5 — Lo que va a leer el agente

```python
# 4) Lo que va a leer el agente: ops_ingestion_runs.
registro = [r.asDict() for r in spark.sql("""
    SELECT batch_id, fuente, estado, filas, reintentos, http_status, codigos_http, segundos
    FROM ops_ingestion_runs WHERE batch_id LIKE 'P13-%' ORDER BY batch_id, fuente""").collect()]
for r in registro:
    print(r)
```

### Celda 6 — Limpieza y resumen

```python
# 5) Limpieza: los lotes de prueba no deben quedar para el agente ni para las fases siguientes.
for t in ("ops_ingestion_runs", "bronze_raw_api", "bronze_orders_src"):
    spark.sql(f"DELETE FROM {t} WHERE batch_id LIKE 'P13-%'")
for bid, _, _ in ESCENARIOS:
    dbutils.fs.rm(f"{RAW}/{bid}", True)

dbutils.notebook.exit(json.dumps({"recolector": resultados, "carga": carga, "control": control,
                                  "ops_ingestion_runs": registro}, default=str, ensure_ascii=False))
```

**Estructura del notebook `13b_probar_ingesta`:** 6 celdas (`%run` · recolector ×7 escenarios · carga · control · registro · limpieza).

### Resultado real (243 s, una corrida)

**El recolector contra cada falla** (`orders`, salvo que se indique):

| Escenario | Estado | Reintentos | Códigos de cada intento | Segundos | Qué demuestra |
|---|---|---|---|---|---|
| Sin fallas | SUCCESS, 1240 filas, 7 páginas | 0 | `200` ×7 | 1,9 | La línea de base |
| `server_error` ×2 | SUCCESS, 1240 | 2 | `500, 500, 200…` | 4,3 | **Se recuperó solo** (esperó 1 s y 2 s) |
| `server_error` ×10 | **SOURCE_DOWN** | 4 | `500` ×5 | 15,9 | Se rinde tras 5 intentos y **no carga nada** |
| ↳ y `customers` en el mismo lote | **SOURCE_DOWN** | 4 | `500` ×5 | 15,8 | `orders` gastó 5 de las 10 fallas y `customers` las otras 5: un servidor caído tumba todas las rutas |
| `rate_limit` ×3 | SUCCESS, 1240 | 3 | `429, 429, 429, 200…` | 7,8 | Respetó `Retry-After: 2` tres veces (~6 s de más) |
| `expired_token` ×1 | **SOURCE_DOWN**, `http=401` | **0** | `401` | **0,3** | Falla **en menos de un segundo**, sin reintentar |
| `short_page` ×1 | **INCOMPLETE**, 1140 filas | 0 | `200` ×7 | 1,0 | `la fuente informó 1240 filas y recibí 1140 en 7 páginas` |
| `timeout` ×2 | SUCCESS, 1240 | 2 | `timeout, timeout, 200…` | 34,5 | Esperó 15 s dos veces (+1 s y +2 s) y se recuperó |

**La carga a Bronze:**

| Control | Resultado |
|---|---|
| Lotes cargados | Solo las fuentes `SUCCESS`. Los lotes `500x10`, `401` y `corta` no cargaron pedidos (sí los clientes, que salieron bien) |
| Filas en el lago / en la fuente | 1240 / 1240 |
| **Suma de importes** en el lago / en la fuente | **239970.46 / 239970.46** |
| Fechas nulas (`order_ts`, `updated_at`) | 0 y 0 |
| Tipos | `amount` → `decimal(12,2)`, `order_ts` → `timestamp` |
| Crudo en `bronze_raw_api` | 1240 pedidos y 300 clientes |
| Cargar el mismo lote otra vez | Sigue en 1240 filas y 2 registros en `ops_ingestion_runs`: no duplica |

**Lo que verá el agente** en `ops_ingestion_runs` (extracto):

| Lote | Fuente | Estado | Reintentos | `http_status` | `codigos_http` |
|---|---|---|---|---|---|
| `P13-429x3` | orders | SUCCESS | 3 | 200 | `429,429,429,200,200,200,200,200,200,200` |
| `P13-500x10` | orders | SOURCE_DOWN | 4 | 500 | `500,500,500,500,500` |
| `P13-401` | orders | SOURCE_DOWN | 0 | 401 | `401` |
| `P13-corta` | orders | INCOMPLETE | 0 | 200 | `200,200,200,200,200,200,200` |

**Las tres cosas que tenés que comprobar mirando los tiempos** (son la prueba de que el cliente está bien hecho; van al README):
1. Con `server_error` ×2 **termina bien**. Con ×10 se rinde a los ~16 s y **no carga nada**.
2. Con `expired_token` falla **en menos de un segundo**. Si tardara 15 s, estaría reintentando un error que nunca se va a arreglar solo: eso es un cliente mal hecho.
3. Con `rate_limit` tarda ~6 s de más: le hizo caso a la fuente (3 × 2 s).

### 🧪 Qué pasó cuando lo probé

**Todo funcionó al primer intento.** Lo interesante fue comparar con lo que decía la extensión:

- **El tiempo del 500 ×10 estaba mal calculado en la extensión.** Decía "unos 30 s (esperas de 1+2+4+8+16)", y en la misma frase, "5 intentos y 4 esperas". Las dos cosas no pueden ser ciertas a la vez: con 5 intentos hay 4 esperas, 1 + 2 + 4 + 8 = **15 s**. Medido: 15,9 s. La lección: **un "resultado esperado" calculado a mano puede estar mal aunque el código esté bien**; por eso esta guía solo pone números medidos.
- **La caída del servidor afectó también a `customers`.** La extensión solo mostraba `orders`. Como las fallas se gastan de a una por petición, las 10 alcanzaron para tumbar las dos rutas. No es un error: es lo que pasa con un servidor caído de verdad.
- **El arreglo de los códigos HTTP se justificó solo.** En el lote `429x3`, la extensión habría guardado `http_status = 200` y nada más: el agente vería "salió bien" y no tendría cómo saber que hubo límite de velocidad. Con `codigos_http` se ve la historia completa.
- **Por qué se borran los lotes de prueba al final:** si quedaran en `ops_ingestion_runs`, el agente (Fase 16) y el Job los verían como incidentes reales.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| Todo sale `SOURCE_DOWN` con `401` | Quedó activa una falla `expired_token`, o falta el secreto `api_token` | `activar_caos("off", ...)`; corré la celda 2 de `12b` |
| `INCOMPLETE` sin haber activado nada | Quedó activa una `short_page` de una prueba anterior | Apagá las fallas y volvé a recolectar |
| `_corrupt_record` al leer el JSON | Falta `multiLine` | Está en `ingest_api_raw` |
| `AnalysisException: Path does not exist` | El lote no tiene `orders.json` porque la extracción falló | Es lo esperado: `ingestar_lote` solo carga las fuentes `SUCCESS` |
| Todas las fechas quedan nulas | El texto no es ISO, o falta `to_timestamp` | Mirá un valor crudo: `SELECT updated_at FROM bronze_raw_api LIMIT 1` |
| La prueba tarda varios minutos | Es normal: hay esperas reales (backoff, `Retry-After`, timeouts de 15 s) | ~4 minutos en total |

**Qué aprendiste:**
- Reintentos con backoff exponencial y `Retry-After`.
- La diferencia entre errores reintentables (5xx, 429, timeout) y definitivos (4xx).
- Paginación completa con verificación del total.
- Guardar la respuesta cruda como evidencia, y por qué el error tiene que llevar las métricas adentro.
- Cargar solo lo que salió bien.
- Controlar la carga contra la fuente: filas, suma de importes, nulos y tipos.

---

# Fase 14 — Ingesta incremental con watermark y MERGE

**Objetivo:** traer **solo lo que cambió** desde la última corrida, y que un reintento no duplique ni pierda nada.

**Por qué:** es la habilidad que separa a un Jr de un Jr+.
- Traer todo siempre funciona con 1240 filas y es inviable con 50 millones.
- Hacerlo mal es peor que no hacerlo: **perdés datos en silencio**.

### Cómo funciona, en cuatro ideas

1. **El watermark** (marca de agua) es "hasta qué momento ya traje". Se guarda en la tabla `ops_source_watermarks`.
2. En cada corrida se pide `updated_since = watermark` y, si todo salió bien, el watermark **avanza** al mayor `updated_at` traído.
3. **El watermark avanza solo si la carga terminó bien.** Si falla, se queda donde estaba y la próxima corrida pide lo mismo otra vez. Esto se llama **reproceso seguro**.
4. Como se van a traer filas repetidas (idea 5), Silver no hace `append`: hace **`MERGE` por clave primaria** (un *upsert*). Una fila que llega dos veces **se actualiza**, no se duplica.

**5. El margen de seguridad (*lookback*).** Los relojes no están perfectamente sincronizados, y una transacción puede confirmarse unos segundos después de su `updated_at`. Para no perder esas filas, se pide desde `watermark - 10 minutos`. Se traen algunos repetidos (el `MERGE` los absorbe) a cambio de no perder nada. En esta prueba pasa algo real: las altas del mutador llevan la hora de **Databricks** y los cambios, la hora de **Neon**. Son dos relojes distintos.

### 🔧 Cambios respecto de la extensión

| Tema | Extensión | Esta guía | Por qué |
|---|---|---|---|
| Ciclo | `run_incremental` cargaba un lote ya extraído, que se subía aparte | `ciclo_incremental` hace todo: watermark → recolectar → Bronze → `MERGE` → watermark | En modo directo no hay paso manual en el medio |
| Zona horaria | No la mencionaba | `spark.sql.session.timeZone = UTC` y `_utc()` | Spark devuelve las fechas **sin zona**. Si la sesión no está en UTC, el `updated_since` sale corrido horas: perdés o repetís datos |
| `MERGE` | Devolvía solo el total de Silver | Devuelve `actualizadas` e `insertadas` | Para poder comprobar qué hizo cada corrida |
| `utcnow()` | `dt.datetime.utcnow()` | `dt.datetime.now(dt.timezone.utc)` | `utcnow()` está obsoleto en Python (lo vimos en el Job de la v1) |

## 14.1 El notebook `14_incremental`

### Celda 1

```text
%run ./13a_ingesta_bronze
```

### Celda 2 — El watermark

```python
# Las marcas de tiempo vuelven de Spark a Python SIN zona horaria, en la zona de la sesión.
# Fijamos UTC para que el watermark que le pasamos a la API signifique lo mismo que en la fuente.
spark.conf.set("spark.sql.session.timeZone", "UTC")

spark.sql("""CREATE TABLE IF NOT EXISTS ops_source_watermarks (
    fuente STRING, watermark TIMESTAMP, batch_id STRING, actualizado_en TIMESTAMP)""")

LOOKBACK_MIN = 10          # margen de seguridad: se pide desde (watermark - 10 minutos)
ORIGEN = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)


def _utc(valor):
    """Spark devuelve datetime sin zona (en la zona de la sesión, que fijamos en UTC): le ponemos la zona."""
    return valor.replace(tzinfo=dt.timezone.utc) if valor.tzinfo is None else valor


def leer_watermark(fuente):
    """El watermark tal cual está guardado (o None si nunca se cargó)."""
    fila = spark.sql("SELECT watermark FROM ops_source_watermarks WHERE fuente = :f", {"f": fuente}).first()
    return _utc(fila["watermark"]) if fila and fila["watermark"] is not None else None


def get_watermark(fuente):
    """Desde dónde pedir: el watermark menos el margen. Sin watermark, desde el origen (carga inicial)."""
    wm = leer_watermark(fuente)
    return ORIGEN if wm is None else wm - dt.timedelta(minutes=LOOKBACK_MIN)


def set_watermark(fuente, nuevo, batch_id):
    """Avanza el watermark. Nunca lo retrocede."""
    actual = leer_watermark(fuente)
    nuevo = _utc(nuevo)
    if actual is not None and nuevo <= actual:
        return f"watermark de {fuente} sin cambios ({actual.isoformat()})"
    spark.sql("DELETE FROM ops_source_watermarks WHERE fuente = :f", {"f": fuente})
    spark.createDataFrame([(fuente, nuevo, batch_id, dt.datetime.now(dt.timezone.utc))],
                          "fuente string, watermark timestamp, batch_id string, actualizado_en timestamp") \
        .write.mode("append").saveAsTable("ops_source_watermarks")
    return f"watermark de {fuente} -> {nuevo.isoformat()}"
```

**Cómo leerla:**
- `spark.conf.set("spark.sql.session.timeZone", "UTC")`: la sesión trabaja en UTC. Comprobado en la prueba: queda en `UTC`.
- `_utc()`: le pone la etiqueta de zona a una fecha que vino sin zona. **No cambia la hora**: dice en qué zona está.
- `get_watermark()`:
  - sin watermark, arranca desde 1970: la **carga inicial** trae todo;
  - con watermark, le resta el margen de 10 minutos.
- `set_watermark()`: **nunca retrocede**. Si una corrida no trajo nada más nuevo, no se mueve.
  - Retroceder significaría reprocesar de más.
  - Adelantarlo de más significaría **perder datos para siempre**, que es mucho peor.
- Se borra y se vuelve a insertar la fila: una forma simple de "actualizar" una tabla con una fila por fuente.

### Celda 3 — Silver con `MERGE`

```python
from pyspark.sql.window import Window


def merge_silver_orders(batch_id):
    """Inserta o actualiza silver_orders_src por clave primaria. Repetir el mismo lote NO duplica,
    y una versión vieja NO pisa una más nueva."""
    spark.sql("""CREATE TABLE IF NOT EXISTS silver_orders_src (
        order_id STRING, customer_id STRING, store_id STRING, order_ts TIMESTAMP,
        status STRING, amount DECIMAL(12,2), is_deleted BOOLEAN, updated_at TIMESTAMP,
        batch_id STRING, merged_at TIMESTAMP)""")

    # Si el mismo pedido viene dos veces en el lote, nos quedamos con su versión más reciente.
    (spark.table("bronze_orders_src").where(F.col("batch_id") == F.lit(batch_id))
        .withColumn("_rn", F.row_number().over(Window.partitionBy("order_id").orderBy(F.col("updated_at").desc())))
        .where(F.col("_rn") == 1).drop("_rn")
        .createOrReplaceTempView("cambios"))

    m = spark.sql("""
        MERGE INTO silver_orders_src AS destino
        USING cambios AS origen
          ON destino.order_id = origen.order_id
        WHEN MATCHED AND origen.updated_at > destino.updated_at THEN UPDATE SET
          destino.customer_id = origen.customer_id, destino.store_id = origen.store_id,
          destino.order_ts = origen.order_ts, destino.status = origen.status,
          destino.amount = origen.amount, destino.is_deleted = origen.is_deleted,
          destino.updated_at = origen.updated_at, destino.batch_id = origen.batch_id,
          destino.merged_at = current_timestamp()
        WHEN NOT MATCHED THEN INSERT (order_id, customer_id, store_id, order_ts, status,
                                      amount, is_deleted, updated_at, batch_id, merged_at)
          VALUES (origen.order_id, origen.customer_id, origen.store_id, origen.order_ts,
                  origen.status, origen.amount, origen.is_deleted, origen.updated_at,
                  origen.batch_id, current_timestamp())
    """).first()
    return {"actualizadas": m["num_updated_rows"], "insertadas": m["num_inserted_rows"]}
```

**Cómo leerla, parte por parte:**
- **`row_number()` sobre una ventana (`Window`):** dentro de un mismo lote puede venir el mismo pedido dos veces (por ejemplo, si se modificó dos veces). `partitionBy("order_id").orderBy(updated_at desc)` numera las versiones de cada pedido, y `_rn == 1` se queda con **la más reciente**. Sin esto, el `MERGE` falla (lo comprobamos en el paso 6 de la prueba).
- **`MERGE INTO ... USING ... ON`:** el upsert de Delta. Compara por `order_id` y decide fila por fila.
- **`WHEN MATCHED AND origen.updated_at > destino.updated_at`:** actualiza **solo si lo que llega es más nuevo**. Esta condición evita que un reproceso de datos viejos pise una versión más nueva. Pasa de verdad, y es muy difícil de detectar después (paso 4 de la prueba).
- **`WHEN NOT MATCHED THEN INSERT`:** si el pedido no existía, lo inserta.
- `num_updated_rows` / `num_inserted_rows`: lo que Delta informa que hizo. Igual que en la v1 con `num_affected_rows`.

### Celda 4 — El ciclo completo

```python
def ciclo_incremental(batch_id, fuente="orders", controles=()):
    """Un ciclo completo: watermark -> recolectar lo nuevo -> controles -> Bronze -> MERGE en Silver -> avanzar el watermark.
    Si la extracción no salió bien, o falla un control, NO carga Silver y el watermark NO avanza
    (la próxima corrida vuelve a pedir lo mismo). `controles`: funciones (batch_id) -> (ok, detalle)
    que miran el JSON crudo ANTES de Bronze; ver Fase 15."""
    desde = get_watermark(fuente)
    resumen = recolectar(batch_id, updated_since=desde.isoformat(), fuentes=((fuente, f"/{fuente}"),))
    estado = resumen[fuente]["estado"]
    if estado == "SUCCESS":
        for control in controles:
            ok, detalle = control(batch_id)
            if not ok:
                cargar_resumen_ingesta(batch_id)   # la extracción queda registrada, pero nada entra a Bronze
                return {"batch_id": batch_id, "estado": "BLOCKED_BY_CONTROL", "control": control.__name__,
                        "detalle": detalle, "desde": desde.isoformat(), "watermark": str(leer_watermark(fuente))}

    carga = ingestar_lote(batch_id)
    if estado != "SUCCESS":
        return {"batch_id": batch_id, "estado": "SKIPPED_BY_INGESTION", "extraccion": estado,
                "desde": desde.isoformat(), "watermark": str(leer_watermark(fuente))}

    merge = merge_silver_orders(batch_id)
    maximo = spark.sql("SELECT max(updated_at) AS m FROM bronze_orders_src WHERE batch_id = :b",
                       {"b": batch_id}).first()["m"]
    mensaje = set_watermark(fuente, maximo, batch_id) if maximo is not None else "lote vacío: watermark sin cambios"
    return {"batch_id": batch_id, "estado": "SUCCESS", "desde": desde.isoformat(),
            "filas_traidas": carga["filas_cargadas"].get("bronze_orders_src", 0), **merge,
            "silver_total": spark.table("silver_orders_src").count(), "watermark": mensaje}
```

**Cómo leerla:**
- **Primero mira cómo salió la extracción.** Si fue `INCOMPLETE` o `SOURCE_DOWN`, **no carga y no mueve el watermark**. Es el mismo cortacircuitos de la v1, aplicado a la primera milla: mejor no cargar que cargar la mitad y marcar el trabajo como hecho.
- El watermark se mueve **al final**, y solo si todo salió bien.
- **`controles`** (vacío por ahora) es un gancho para la Fase 15: funciones que revisan el JSON crudo **antes** de Bronze. Si alguna falla, el lote queda registrado en `ops_ingestion_runs` pero no entra nada al lago y el watermark no se mueve. Lo agregué al escribir la Fase 15; con `controles` vacío la Fase 14 se comporta igual que cuando la probé.
- Esta versión trae solo `orders`. Los clientes, con su historial de cambios (SCD tipo 2), son parte de la v3.

**Estructura del notebook `14_incremental`:** 4 celdas (`%run` · watermark · `MERGE` · ciclo). Solo define.

## 14.2 La prueba que tenés que hacer (y mostrar): `14b_probar_incremental`

Esta secuencia demuestra que la ingesta es **correcta** (Silver dice lo mismo que la fuente) e **idempotente**. Es la mejor captura de todo el proyecto.

### Celda 1

```text
%run ./14_incremental
```

### Celda 2 — Arranque limpio y el comparador

```python
# 0) Arranque limpio de lo que crea esta fase (no toca nada de la v1).
ADMIN = dbutils.secrets.get(SCOPE, "api_admin_token")
activar_caos("off", admin_token=ADMIN)
spark.sql("DELETE FROM ops_source_watermarks WHERE fuente = 'orders'")
spark.sql("DROP TABLE IF EXISTS silver_orders_src")
for t in ("bronze_orders_src", "bronze_raw_api", "ops_ingestion_runs"):
    spark.sql(f"DELETE FROM {t} WHERE batch_id LIKE 'INC-%'")
os.makedirs(RAW, exist_ok=True)
for f in dbutils.fs.ls(RAW):                      # solo los lotes INC de una corrida anterior de esta prueba
    if f.name.startswith("INC-"):
        dbutils.fs.rm(f.path, True)
print("zona horaria de la sesión:", spark.conf.get("spark.sql.session.timeZone"))


def comparar_con_fuente():
    """¿Silver dice lo mismo que la base? Cantidad, suma de importes, borrados lógicos, estados y fecha máxima."""
    with conectar() as con:
        n, suma, borr, maxi = con.execute(
            "SELECT count(*), sum(amount), count(*) FILTER (WHERE is_deleted), max(updated_at) FROM orders").fetchone()
        est = dict(con.execute("SELECT status, count(*) FROM orders GROUP BY status").fetchall())
    s = spark.table("silver_orders_src")
    a = s.agg(F.count("*").alias("n"), F.sum("amount").alias("suma"),
              F.sum(F.col("is_deleted").cast("int")).alias("borr"), F.max("updated_at").alias("maxi")).first()
    est_l = {r["status"]: r["count"] for r in s.groupBy("status").count().collect()}
    fuente = {"filas": n, "suma": str(suma), "borrados": borr, "estados": est}
    lago = {"filas": a["n"], "suma": str(a["suma"]), "borrados": a["borr"], "estados": est_l}
    return {"iguales": fuente == lago, "fuente": fuente, "lago": lago,
            "max_fuente": maxi.isoformat(), "watermark": str(leer_watermark("orders"))}


pasos = {}
```

- Borra solo lo que crea esta fase (el watermark de `orders`, `silver_orders_src` y los lotes `INC-`), así la prueba se puede repetir.
- `comparar_con_fuente()` es **la prueba de verdad**: compara Silver contra la base en **cinco** dimensiones (cantidad, suma de importes, borrados lógicos, reparto por estado y fecha máxima). Que coincida el total no alcanza: podés tener el mismo total con importes viejos.

### Celdas 3 a 8 — Los seis pasos

```python
# 1) Carga inicial: sin watermark, trae todo.
pasos["1_inicial"] = {"ciclo": ciclo_incremental("INC-001"), "control": comparar_con_fuente()}
print(pasos["1_inicial"])
```

```python
# 2) Reintentos: (a) exactamente el mismo lote otra vez; (b) otra corrida sin cambios en la fuente.
total_antes = spark.table("silver_orders_src").count()
re_merge = merge_silver_orders("INC-001")
pasos["2a_mismo_lote"] = {"merge": re_merge, "total_antes": total_antes,
                          "total_despues": spark.table("silver_orders_src").count()}
pasos["2b_sin_cambios"] = {"ciclo": ciclo_incremental("INC-002"), "control": comparar_con_fuente()}
print(pasos["2a_mismo_lote"], pasos["2b_sin_cambios"]["ciclo"])
```

```python
# 3) Un día de actividad en la fuente y la corrida incremental que lo trae.
pasos["3_dia"] = {"mutar": mutar(seed=2), "ciclo": ciclo_incremental("INC-003"), "control": comparar_con_fuente()}
print(pasos["3_dia"])
```

```python
# 4) Datos viejos no pisan nuevos: volver a aplicar el lote INICIAL (versiones viejas) después del día 2.
pasos["4_viejos"] = {"merge": merge_silver_orders("INC-001"), "control": comparar_con_fuente()}
print(pasos["4_viejos"])
```

```python
# 5) Fuente caída: la carga se saltea y el watermark NO avanza. La corrida siguiente se pone al día.
wm_antes = str(leer_watermark("orders"))
m5 = mutar(seed=3)
activar_caos("server_error", 10, admin_token=ADMIN)
caida = ciclo_incremental("INC-004")
activar_caos("off", admin_token=ADMIN)
atrasado = comparar_con_fuente()
pasos["5_caida"] = {"mutar": m5, "ciclo": caida, "watermark_antes": wm_antes,
                    "watermark_despues": str(leer_watermark("orders")),
                    "lago_atrasado": {"iguales": atrasado["iguales"], "filas_fuente": atrasado["fuente"]["filas"],
                                      "filas_lago": atrasado["lago"]["filas"]}}
pasos["5_recupera"] = {"ciclo": ciclo_incremental("INC-005"), "control": comparar_con_fuente()}
print(pasos["5_caida"], pasos["5_recupera"])
```

```python
# 6) ¿Para qué el row_number()? Un MERGE con el mismo pedido dos veces en el origen, sin deduplicar.
#    Se prueba en una tabla temporal que se borra al final: silver_orders_src no se toca.
spark.sql("DROP TABLE IF EXISTS _tmp_merge_prueba")
spark.sql("CREATE TABLE _tmp_merge_prueba AS SELECT * FROM silver_orders_src LIMIT 5")
una = spark.table("_tmp_merge_prueba").limit(1)
(una.withColumn("updated_at", F.col("updated_at") + F.expr("INTERVAL 1 MINUTE"))
    .unionByName(una.withColumn("updated_at", F.col("updated_at") + F.expr("INTERVAL 2 MINUTES")))
    .createOrReplaceTempView("origen_duplicado"))
try:
    spark.sql("""MERGE INTO _tmp_merge_prueba d USING origen_duplicado o ON d.order_id = o.order_id
                 WHEN MATCHED THEN UPDATE SET d.updated_at = o.updated_at""").collect()
    sin_dedup = "el MERGE pasó (inesperado)"
except Exception as e:
    sin_dedup = f"{type(e).__name__}: " + str(e).split("\n")[0][:220]
spark.sql("DROP TABLE IF EXISTS _tmp_merge_prueba")
pasos["6_sin_dedup"] = sin_dedup
print(sin_dedup)
```

En la celda 8, `INTERVAL 1 MINUTE` le suma un minuto a la fecha: así armamos dos versiones "nuevas" del mismo pedido, como si se hubiera modificado dos veces.

### Celda 9 — Resumen

```python
dbutils.notebook.exit(json.dumps(pasos, default=str, ensure_ascii=False))
```

**Estructura del notebook `14b_probar_incremental`:** 9 celdas (`%run` · arranque · inicial · reintentos · día · viejos · caída · sin deduplicar · resumen).

### Resultado real (200 s, una corrida)

| Paso | Qué pasó | Silver = fuente |
|---|---|---|
| 1. Carga inicial | Desde 1970: 1240 filas traídas, 1240 insertadas. Watermark → `02:59:34` | ✅ 1240 filas, suma 239970.46, 5 borrados |
| 2a. El mismo lote otra vez | 0 actualizadas, 0 insertadas; total 1240 → 1240 | ✅ |
| 2b. Otra corrida sin cambios en la fuente | Pidió desde `02:49:34` (watermark − 10 min): trajo **72** filas, que son los cambios del último `mutar()`, dentro del margen. 0 actualizadas, 0 insertadas. Watermark **sin cambios** | ✅ |
| 3. Un día de actividad (`mutar(seed=2)`) | 140 filas traídas (las 72 del margen + las nuevas): **40 insertadas, 31 actualizadas**. Watermark → `09:02:15` | ✅ 1280 filas, suma 249229.43, 10 borrados; `created` 262, `paid` 320 |
| 4. Reaplicar el lote **inicial** (versiones viejas) | 0 actualizadas: **ninguna versión vieja pisó una nueva** | ✅ |
| 5a. `mutar(seed=3)` + fuente caída (500 ×10) | `SKIPPED_BY_INGESTION`; watermark igual antes y después (`09:02:15`) | ❌ **a propósito:** lago 1280, fuente 1320 |
| 5b. La corrida siguiente, sin fallas | Pidió desde el mismo punto: 140 filas, 40 insertadas, 32 actualizadas. Watermark → `09:02:41` | ✅ 1320 filas, suma 258594.71, 15 borrados |
| 6. `MERGE` sin deduplicar | `[DELTA_MULTIPLE_SOURCE_ROW_MATCHING_TARGET_ROW_IN_MERGE] Cannot perform Merge as multiple source rows matched...` | (tabla temporal, borrada) |

**Cómo leer los números del paso 3:**
- El mutador hizo 40 altas, 30 cambios y 5 bajas lógicas, pero solo hubo **31** actualizaciones.
- **¿Por qué?** Los cambios eligen al azar pedidos en estado `created`, y las 40 altas **recién creadas** también están en `created`. Cuando un cambio cae sobre un alta, en Silver ese pedido **se inserta** directamente con su última versión: no hay nada que actualizar.
- **La prueba de que esta explicación es correcta** no es la cuenta: es que Silver quedó idéntico a la fuente en las cinco dimensiones.

> **Tus horas van a ser otras** (dependen de cuándo corriste cada cosa), y si corriste `11b` o la prueba más de una vez, también los totales. Lo que no puede fallar: **`iguales: true`** en todos los pasos salvo el 5a, y el watermark igual antes y después de la caída.

### 🧪 Qué pasó cuando lo probé

**Funcionó al primer intento.** Las decisiones que lo hicieron posible se tomaron **antes** de correr, y vale la pena contarlas:

- **La zona horaria.** Leyendo el código de la extensión vi que el watermark hacía un viaje de ida y vuelta: Postgres (con zona) → JSON → Spark (`timestamp`) → Python (**sin zona**) → la API. La extensión no fijaba la zona de la sesión. Si el workspace estuviera en otra zona, el `updated_since` saldría corrido horas, y el error sería silencioso. Se arregló con una línea y se verificó: la sesión quedó en `UTC` y el primer watermark (`02:59:34.172256`) coincide al microsegundo con el `max(updated_at)` de la fuente.
- **Comparar en cinco dimensiones, no solo el total.** Un `MERGE` roto que no actualice (por ejemplo, con la condición de fecha al revés) deja **el mismo total** pero estados e importes viejos. Por eso el comparador mira también la suma, los borrados y el reparto por estado.
- **El costo del margen de seguridad, medido:** cada corrida vuelve a traer los cambios de los últimos 10 minutos (72 filas en el paso 2b). Es el precio de no perder nada; con un `MERGE` bien hecho no cambia el resultado.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| `Cannot perform Merge as multiple source rows matched` | El lote trae el mismo `order_id` dos veces | Es lo que resuelve el `row_number()`: verificá que esté |
| Las filas se duplican en cada corrida | Se escribió con `append` en vez de `MERGE` | Silver tiene que usar `merge_silver_orders` |
| No trae nada nuevo nunca | El watermark quedó adelantado | Mirá `SELECT * FROM ops_source_watermarks`. Para recargar todo, borrá esa fila |
| Faltan filas de los últimos minutos | Margen de seguridad en cero y relojes desfasados | Subí `LOOKBACK_MIN` |
| El watermark sale corrido unas horas | La sesión no está en UTC | La primera línea de la celda 2 |
| El total coincide pero los estados no | El `MERGE` no actualiza (falta el `WHEN MATCHED` o la condición está al revés) | Usá `comparar_con_fuente()`, no solo `count()` |
| El watermark avanzó aunque la carga falló | Se movió antes de terminar | Se mueve **al final**, solo con `SUCCESS` |

**Qué aprendiste:**
- Ingesta incremental con watermark, y por qué solo avanza cuando todo salió bien.
- El margen de seguridad por relojes desfasados, y lo que cuesta.
- `MERGE`/upsert para la idempotencia.
- Deduplicar dentro del lote con funciones de ventana.
- La condición que impide que lo viejo pise lo nuevo.
- La trampa de la zona horaria.
- Comparar contra la fuente en varias dimensiones, no solo el total.

---

# Fase 15 — Reconciliación y contrato de datos

**Objetivo:** poder responder con una consulta la pregunta más incómoda de una entrevista: *"¿cómo sabés que los datos están completos?"*. Y dejar escrito, y **verificado en código**, qué esperás de la fuente.

**Por qué:** "el pipeline no dio error" no alcanza. En la Fase 14 la ingesta incremental quedó perfecta, y aun así tiene dos puntos ciegos que ningún código de error te va a mostrar:

1. **Borrados físicos.** Si alguien hace `DELETE` en la base, no queda ninguna fila con `updated_at` nuevo. La ingesta incremental **no tiene cómo enterarse** y el lago sigue mostrando pedidos que ya no existen.
2. **Cambios de esquema sin aviso.** Si la fuente cambia el tipo de una columna, Spark se adapta solo… y **sigue de largo sin decir nada** (lo medimos más abajo).

La solución tiene dos piezas:
- **Reconciliación:** comparar lo que dice la fuente con lo que tiene el lago.
- **Contrato de datos:** un acuerdo escrito con la fuente (`docs/contrato_datos.md`) y un control en código que lo hace cumplir **antes** de cargar.

> 📌 **Reordené las fases respecto de la extensión.** Allá esto era la Fase 16, después del agente. Lo puse antes porque el agente de la Fase 16 **usa** lo que se construye acá: la tabla `ops_reconciliation` y los controles del contrato en `ops_dq_results`. No tiene sentido darle una herramienta al agente para leer una tabla que todavía no existe.

### 🔧 Cambios respecto de la extensión

| Tema | Extensión | Esta guía | Por qué |
|---|---|---|---|
| Contra qué se reconcilia | El `total_informado` del **último lote** (guardado en `orders_meta.json`) | El endpoint `/counts` de la API: total **menos** borrados lógicos | Con carga incremental, el lote trae solo lo que cambió (140 filas) y el lago tiene todo (1305 vigentes). La comparación da +1165 y diagnostica "borrado físico" cuando no pasó nada. Lo medí: ver paso 2 de la prueba |
| Vigentes en las dos puntas | Lago: vigentes. Fuente: total con borrados | Vigentes en las dos | Si una punta cuenta los borrados lógicos y la otra no, la diferencia nunca da cero |
| `NOT IN` | `NOT IN (SELECT ...)` en el `MERGE` | `LEFT ANTI JOIN` | La misma extensión dice que `NOT IN` es caro; acá ya está hecho bien |
| Lista parcial de claves | Solo una advertencia en el texto | Dos frenos en código: la extracción de claves falla si viene incompleta, y un umbral del 5 % | "Ojo, no le pases una lista parcial" es una regla que alguien va a romper. Un freno en código, no |
| Contrato de datos | Solo un documento `.md` | El documento **y** `verificar_contrato()`, que corre antes de Bronze | La extensión decía "cambio de esquema → controles de tipos en FAIL", pero esos controles no existían (hueco 4.3 de la comparación) |
| Dónde quedan los controles | — | En `ops_dq_results` (`check_name` empieza con `contrato_`) | El agente ya tiene `get_dq_results`. No hace falta una herramienta nueva para verlos |
| `utcnow()` | `dt.datetime.utcnow()` | `dt.datetime.now(dt.timezone.utc)` | Igual que en la Fase 14 |

## 15.1 La reconciliación: el notebook `15_reconciliacion`

### Celda 1

```text
%run ./14_incremental
```

### Celda 2 — Comparar la fuente con el lago

```python
# Reconciliación: ¿el lago tiene las mismas filas VIGENTES que la fuente?
spark.sql("""CREATE TABLE IF NOT EXISTS ops_reconciliation (
    batch_id STRING, fuente STRING, total_fuente BIGINT, total_lago BIGINT,
    diferencia BIGINT, estado STRING, detalle STRING, verificado_en TIMESTAMP)""")


def totales_fuente():
    """Pregunta a la API (/counts) cuántos pedidos tiene la fuente en total y cuántos con baja lógica."""
    metricas = {"reintentos": 0, "timeouts": 0, "codigos": [], "http_status": None, "ultimo_error": None}
    with ABRIR_SESION() as sesion:
        c = pedir("/counts", {}, sesion, metricas)
    return {"total": c["orders_total"], "borrados_logicos": c["orders_deleted"],
            "vigentes": c["orders_total"] - c["orders_deleted"]}


def reconciliar(batch_id, fuente="orders"):
    """Compara los pedidos vigentes de la fuente con los vigentes del lago, y lo registra."""
    vigentes_fuente = totales_fuente()["vigentes"]
    vigentes_lago = spark.sql("SELECT count(*) AS n FROM silver_orders_src WHERE NOT is_deleted").first()["n"]
    diferencia = vigentes_lago - vigentes_fuente
    if diferencia == 0:
        estado, detalle = "OK", "La fuente y el lago coinciden."
    elif diferencia > 0:
        estado = "EXTRA_EN_LAGO"
        detalle = (f"El lago tiene {diferencia} pedidos vigentes de más: probable borrado físico en la fuente, "
                   "que la ingesta incremental no puede ver.")
    else:
        estado = "FALTAN_EN_LAGO"
        detalle = (f"Faltan {-diferencia} pedidos vigentes en el lago: extracción incompleta, watermark adelantado "
                   "o una carga que no terminó.")
    spark.createDataFrame(
        [(batch_id, fuente, vigentes_fuente, vigentes_lago, diferencia, estado, detalle, dt.datetime.now(dt.timezone.utc))],
        "batch_id string, fuente string, total_fuente bigint, total_lago bigint, diferencia bigint, "
        "estado string, detalle string, verificado_en timestamp").write.mode("append").saveAsTable("ops_reconciliation")
    return {"estado": estado, "fuente": vigentes_fuente, "lago": vigentes_lago, "diferencia": diferencia}
```

**Cómo leerla:**
- **`/counts`** es la ruta de control de la API (Fase 12). Devuelve el total de pedidos y cuántos tienen baja lógica, y **no sufre fallas simuladas**: una reconciliación no puede depender de que el modo caos esté apagado.
- Se usa `pedir()`, el mismo de la Fase 13: si la API devuelve un 500, la reconciliación también reintenta.
- **Se comparan vigentes contra vigentes.** Las filas con `is_deleted = true` siguen en el lago, porque son historia, pero no cuentan.
- **El signo de la diferencia dice qué pasó**, y es lo más útil de todo:

| Diferencia | Significa | Causa típica |
|---|---|---|
| `0` | Todo bien | — |
| **Positiva** (el lago tiene de más) | Hay pedidos que la fuente ya no tiene | **Borrado físico** en la fuente |
| **Negativa** (al lago le faltan) | No trajiste todo | Extracción incompleta, watermark adelantado, carga a medias |

- Cada verificación queda en **`ops_reconciliation`**, con fecha. Así tenés el historial, y en la Fase 16 el agente lo va a poder consultar.

### Celda 3 — Resolver los borrados (con frenos)

```python
def claves_vigentes_fuente():
    """La lista COMPLETA de pedidos vigentes en la fuente. Usa traer_todo: si la extracción
    sale incompleta, lanza IngestaIncompleta y no devuelve nada (una lista parcial es peligrosa)."""
    filas, _ = traer_todo("/orders", ORIGEN.isoformat())
    return [f["order_id"] for f in filas if not f["is_deleted"]]


def candidatos_borrado(claves_vigentes):
    """Pedidos vigentes en el lago que la fuente ya no tiene (LEFT ANTI JOIN: barato aunque la lista sea larga)."""
    spark.createDataFrame([(k,) for k in claves_vigentes], "order_id string").createOrReplaceTempView("vigentes_fuente")
    return [r["order_id"] for r in spark.sql("""
        SELECT s.order_id FROM silver_orders_src s
        LEFT ANTI JOIN vigentes_fuente v ON s.order_id = v.order_id
        WHERE NOT s.is_deleted""").collect()]


def marcar_borrados_en_lago(claves_vigentes, max_proporcion=0.05):
    """Marca como borrados (is_deleted = true) los pedidos del lago que ya no existen en la fuente.
    NO borra: marca. Se ejecuta solo tras aprobar una propuesta RECONCILE_DELETES (Fase 16).
    Freno de seguridad: si hay que marcar más del 5 % de la tabla, algo anda mal (¿lista parcial?) y no hace nada."""
    candidatos = candidatos_borrado(claves_vigentes)
    total = spark.sql("SELECT count(*) AS n FROM silver_orders_src WHERE NOT is_deleted").first()["n"]
    if total and len(candidatos) / total > max_proporcion:
        return {"marcados": 0, "rechazado": f"habría que marcar {len(candidatos)} de {total} "
                                            f"({len(candidatos) / total:.0%}); máximo permitido {max_proporcion:.0%}"}
    if candidatos:
        spark.createDataFrame([(k,) for k in candidatos], "order_id string").createOrReplaceTempView("a_marcar")
        spark.sql("""MERGE INTO silver_orders_src d USING a_marcar m ON d.order_id = m.order_id
                     WHEN MATCHED THEN UPDATE SET d.is_deleted = true, d.merged_at = current_timestamp()""")
    return {"marcados": len(candidatos), "ids": sorted(candidatos)}
```

**Cómo leerla:**
- **`claves_vigentes_fuente()`** trae **todos** los pedidos con `traer_todo`, desde el origen y no desde el watermark. Si la extracción sale incompleta, `traer_todo` lanza `IngestaIncompleta` (Fase 13) y no se devuelve nada. **Freno 1.**
- **`candidatos_borrado()`**: un `LEFT ANTI JOIN` se queda con las filas de la izquierda que **no** tienen pareja a la derecha. Es decir: pedidos vigentes en el lago que no están en la lista de la fuente. Es la forma barata de escribir `NOT IN`.
- **`marcar_borrados_en_lago()`**:
  - **Nunca borra: marca** (`is_deleted = true`). Un `DELETE` en el lago destruiría historia que quizá necesites para auditar.
  - **Freno 2:** si hay que marcar más del 5 % de los pedidos vigentes, no hace nada y explica por qué. Un borrado físico real afecta a pocas filas. Si "faltan" cientos, lo más probable es que la lista esté mal.
  - En el proyecto final, esto lo ejecuta una **propuesta `RECONCILE_DELETES` aprobada por un humano** (Fase 16). Acá lo llamo directo para probarlo.

## 15.2 El contrato de datos

### El documento: `docs/contrato_datos.md`

Es un archivo corto que dice **qué esperás de la fuente y qué le garantizás vos**. Existe para que, cuando algo cambie, la discusión sea sobre un acuerdo escrito y no sobre opiniones. Copialo de [`docs/contrato_datos.md`](docs/contrato_datos.md). Lo adapté de la extensión agregando una columna nueva: **¿Se verifica en código?**, regla por regla. Un contrato que nadie verifica es una expresión de deseo.

> 💡 **Por qué esto vale tanto:** la mayoría de los portafolios muestran código. Pocos muestran que el autor entiende que un pipeline es **un acuerdo entre dos equipos**.

### Celda 4 — El contrato en código

```python
# Contrato de datos, en código: qué tiene que traer cada pedido de la API (ver docs/contrato_datos.md).
# Tipos tal como los ve Spark al leer el JSON crudo de ESTE lote.
CONTRATO_ORDERS = {
    "order_id":    {"tipos": {"string"}},
    "customer_id": {"tipos": {"string"}},
    "store_id":    {"tipos": {"string"}},
    "order_ts":    {"tipos": {"string"}},              # texto ISO 8601 con zona
    "status":      {"tipos": {"string"}, "valores": {"created", "paid", "shipped", "delivered", "cancelled"}},
    "amount":      {"tipos": {"double", "bigint"}},     # número: si llega como texto, la fuente cambió el tipo
    "is_deleted":  {"tipos": {"boolean"}},
    "updated_at":  {"tipos": {"string"}},
}


def verificar_contrato(batch_id):
    """Compara el JSON crudo del lote con el contrato y deja cada control en ops_dq_results
    (así el agente los ve con get_dq_results). Devuelve (ok, detalle)."""
    ruta = f"{RAW}/{batch_id}/orders.json"
    df = spark.read.option("multiLine", True).json(ruta)
    if not df.columns:
        return True, "lote vacío: nada que verificar"
    tipos = dict(df.dtypes)
    filas = []
    for campo, regla in CONTRATO_ORDERS.items():
        if campo not in tipos:
            filas.append((f"contrato_{campo}", "FAIL", 1.0, 0.0, f"Falta el campo {campo}"))
            continue
        ok_tipo = tipos[campo] in regla["tipos"]
        filas.append((f"contrato_{campo}_tipo", "PASS" if ok_tipo else "FAIL", 0.0 if ok_tipo else 1.0, 0.0,
                      f"{campo} llegó como {tipos[campo]}; el contrato espera {sorted(regla['tipos'])}"))
        if "valores" in regla:
            fuera = df.where(~F.col(campo).isin(list(regla["valores"]))).count()
            filas.append((f"contrato_{campo}_valores", "PASS" if fuera == 0 else "FAIL", float(fuera), 0.0,
                          f"{fuera} filas con {campo} fuera de {sorted(regla['valores'])}"))
    extra = sorted(set(tipos) - set(CONTRATO_ORDERS))
    filas.append(("contrato_campos_extra", "PASS" if not extra else "FAIL", float(len(extra)), 0.0,
                  f"Campos que el contrato no conoce: {extra}" if extra else "Sin campos extra"))

    spark.sql("DELETE FROM ops_dq_results WHERE batch_id = :b AND check_name LIKE 'contrato_%'", {"b": batch_id})
    ahora = dt.datetime.now(dt.timezone.utc)
    spark.createDataFrame([(batch_id, *f, ahora) for f in filas],
                          "batch_id string, check_name string, status string, metric double, threshold double, "
                          "detail string, checked_at timestamp").write.mode("append").saveAsTable("ops_dq_results")
    fallas = [f"{f[0]}: {f[4]}" for f in filas if f[1] == "FAIL"]
    return (not fallas), ("; ".join(fallas) if fallas else f"{len(filas)} controles en PASS")
```

**Cómo leerla:**
- **`CONTRATO_ORDERS`** dice, campo por campo, qué tipo tiene que tener. Los tipos son los que **Spark infiere al leer el JSON crudo**, no los de Postgres. En JSON no existe "decimal": un importe llega como número (`double`), o como `bigint` si casualmente todos los importes del lote son enteros. Por eso `amount` acepta los dos.
- **Se verifica el archivo crudo del lote, antes de Bronze.** Por eso en la Fase 14 cambié el orden de `ciclo_incremental` a *recolectar → controles → Bronze*. Si el control corriera después de Bronze, el dato malo ya estaría adentro.
- Cada regla deja una fila **PASS/FAIL** en `ops_dq_results`, la misma tabla de los controles de calidad de la v1. Antes de escribir borra las filas `contrato_%` de ese lote: re-verificar un lote no duplica resultados.
- Devuelve `(ok, detalle)`, el formato que espera el parámetro `controles` de `ciclo_incremental`.
- **`contrato_campos_extra`**: un campo que el contrato no conoce también es un cambio de esquema sin aviso.

**Estructura del notebook `15_reconciliacion`:** 4 celdas (`%run` · reconciliar · borrados · contrato). Solo define.

## 15.3 La prueba: `15b_probar_reconciliacion`

Arranca donde terminó la Fase 14: la fuente y el lago coinciden (1320 pedidos, 15 con baja lógica). Después rompe la fuente de las dos formas que la ingesta incremental no ve, y muestra que ahora sí se detectan.

> ⚠️ **Esta prueba modifica la fuente:** borra 3 pedidos de verdad y agrega 5. No es idempotente: si la corrés dos veces, borra otros 3. Todo lo que mide sigue siendo válido, pero los números van a cambiar.

### Celda 1

```text
%run ./15_reconciliacion
```

### Celda 2 — Arranque limpio

```python
# 0) Arranque: sin fallas activas, la columna amount en su tipo correcto y sin restos de una corrida anterior.
ADMIN = dbutils.secrets.get(SCOPE, "api_admin_token")
activar_caos("off", admin_token=ADMIN)


def tipo_amount():
    with conectar() as con:
        return con.execute("SELECT data_type FROM information_schema.columns "
                           "WHERE table_name = 'orders' AND column_name = 'amount'").fetchone()[0]


def restaurar_amount():
    """Vuelve amount a numeric(12,2) si quedó como texto (por ejemplo, si esta prueba se cortó a la mitad)."""
    if tipo_amount() != "numeric":
        with conectar() as con:
            con.execute("ALTER TABLE orders ALTER COLUMN amount TYPE numeric(12,2) USING amount::numeric(12,2)")
    return tipo_amount()


restaurar_amount()
spark.sql("DELETE FROM ops_reconciliation WHERE batch_id LIKE 'INC-%'")
spark.sql("DELETE FROM ops_dq_results WHERE batch_id LIKE 'INC-%' AND check_name LIKE 'contrato_%'")
for t in ("bronze_orders_src", "bronze_raw_api", "ops_ingestion_runs"):
    spark.sql(f"DELETE FROM {t} WHERE batch_id IN ('INC-006', 'INC-007', 'INC-008')")
for f in dbutils.fs.ls(RAW):
    if f.name.rstrip("/") in ("INC-006", "INC-007", "INC-008"):
        dbutils.fs.rm(f.path, True)


def vigentes_lago():
    return spark.sql("SELECT count(*) AS n FROM silver_orders_src WHERE NOT is_deleted").first()["n"]


pasos = {"amount_al_empezar": tipo_amount(), "watermark_al_empezar": str(leer_watermark("orders"))}
```

`restaurar_amount()` es un seguro: si una corrida anterior se cortó justo después de cambiar el tipo de `amount` (paso 6), lo vuelve a `numeric` antes de empezar.

### Celda 3 — Pasos 1 y 2: el punto de partida y el error de la extensión

```python
# 1) Punto de partida: después de la Fase 14 la fuente y el lago deberían coincidir.
pasos["1_reconciliar_inicial"] = reconciliar("INC-005")
print(pasos["1_reconciliar_inicial"])

# 2) El cálculo de la extensión: compara TODO el lago contra el "total" de UN lote incremental.
ultimo = spark.sql("SELECT filas FROM ops_ingestion_runs WHERE batch_id = 'INC-005' AND fuente = 'orders'").first()["filas"]
lago = spark.table("silver_orders_src").count()
pasos["2_calculo_extension"] = {"total_lago": lago, "total_del_lote_INC-005": ultimo, "diferencia": lago - ultimo,
                                "diagnostico_que_daria": "EXTRA_EN_LAGO" if lago > ultimo else "FALTAN_EN_LAGO"}
print(pasos["2_calculo_extension"])
```

### Celda 4 — Paso 3: el borrado físico

```python
# 3) Borrado físico en la fuente: la ingesta incremental no lo ve; la reconciliación sí.
vig_antes = {r["order_id"] for r in spark.sql("SELECT order_id FROM silver_orders_src WHERE NOT is_deleted").collect()}
m = mutar(altas=0, cambios=0, bajas_logicas=0, bajas_fisicas=3, seed=4)
borrados_vigentes = sorted(set(m["bajas_fisicas"]) & vig_antes)
ciclo = ciclo_incremental("INC-006", controles=[verificar_contrato])
pasos["3_borrado_fisico"] = {"mutar": m, "eran_vigentes_en_lago": borrados_vigentes, "ciclo": ciclo,
                             "reconciliar": reconciliar("INC-006")}
print(pasos["3_borrado_fisico"])
```

### Celda 5 — Paso 4: los frenos

```python
# 4) Frenos de seguridad antes de marcar nada.
marcados_antes = spark.sql("SELECT count(*) AS n FROM silver_orders_src WHERE is_deleted").first()["n"]

#  a) La extracción de claves sale incompleta (página corta) -> no se marca nada.
activar_caos("short_page", veces=1, admin_token=ADMIN)
try:
    marcar_borrados_en_lago(claves_vigentes_fuente())
    freno_a = "se marcó con una lista incompleta (MAL)"
except IngestaIncompleta as e:
    freno_a = f"IngestaIncompleta: {e}"[:200]
activar_caos("off", admin_token=ADMIN)

#  b) Alguien pasa una lista recortada (solo 1000 claves) -> el umbral del 5 % lo frena.
claves = claves_vigentes_fuente()
freno_b = marcar_borrados_en_lago(claves[:1000])

pasos["4_frenos"] = {"a_lista_incompleta": freno_a, "b_lista_recortada": freno_b,
                     "borrados_en_lago_antes": marcados_antes,
                     "borrados_en_lago_despues": spark.sql(
                         "SELECT count(*) AS n FROM silver_orders_src WHERE is_deleted").first()["n"]}
print(pasos["4_frenos"])
```

### Celda 6 — Paso 5: resolver

```python
# 5) Resolver: con la lista completa, los candidatos son exactamente los borrados físicos.
candidatos = sorted(candidatos_borrado(claves))
pasos["5_resolver"] = {"candidatos": candidatos, "coinciden_con_los_borrados": candidatos == borrados_vigentes,
                       "marcar": marcar_borrados_en_lago(claves), "reconciliar": reconciliar("INC-006")}
print(pasos["5_resolver"])
```

### Celda 7 — Paso 6: la fuente cambia el tipo de una columna

```python
# 6) Contrato de datos: la fuente cambia el tipo de amount (numérico -> texto) sin avisar.
wm_antes = str(leer_watermark("orders"))
silver_antes = spark.table("silver_orders_src").count()
try:
    with conectar() as con:
        con.execute("ALTER TABLE orders ALTER COLUMN amount TYPE varchar(20)")
    cambio = {"tipo_en_fuente": tipo_amount(), "mutar": mutar(altas=5, cambios=0, bajas_logicas=0, seed=5)}
    cambio["ciclo_con_contrato"] = ciclo_incremental("INC-007", controles=[verificar_contrato])
    cambio["watermark_antes"], cambio["watermark_despues"] = wm_antes, str(leer_watermark("orders"))
    cambio["silver_antes"], cambio["silver_despues"] = silver_antes, spark.table("silver_orders_src").count()
    cambio["dq_results"] = [r.asDict() for r in spark.sql(
        "SELECT check_name, status, detail FROM ops_dq_results "
        "WHERE batch_id = 'INC-007' AND status = 'FAIL'").collect()]

    # ¿Qué habría pasado SIN contrato? (a) el cast de Bronze, (b) la escritura en bronze_raw_api.
    crudo = spark.read.option("multiLine", True).json(f"{RAW}/INC-007/orders.json")
    cambio["sin_contrato_tipo_leido"] = dict(crudo.dtypes)["amount"]
    cambio["sin_contrato_cast_decimal"] = crudo.select(
        F.count("*").alias("filas"),
        F.sum(F.col("amount").cast("decimal(12,2)").isNull().cast("int")).alias("nulos_tras_cast")).first().asDict()
    spark.sql("DROP TABLE IF EXISTS _tmp_raw_prueba")
    spark.sql("CREATE TABLE _tmp_raw_prueba AS SELECT * FROM bronze_raw_api WHERE batch_id = 'INC-005' LIMIT 5")
    try:
        (crudo.withColumn("batch_id", F.lit("INC-007")).withColumn("fuente", F.lit("orders"))
              .withColumn("ingested_at", F.current_timestamp())
              .write.mode("append").option("mergeSchema", "true").saveAsTable("_tmp_raw_prueba"))
        cambio["sin_contrato_escritura_bronze"] = ("pasó; amount quedó como "
                                                   + dict(spark.table("_tmp_raw_prueba").dtypes)["amount"])
    except Exception as e:
        cambio["sin_contrato_escritura_bronze"] = f"{type(e).__name__}: " + str(e).split("\n")[0][:220]
    spark.sql("DROP TABLE IF EXISTS _tmp_raw_prueba")
finally:
    cambio_revertido = restaurar_amount()          # pase lo que pase, la fuente vuelve a numeric

cambio["tipo_restaurado"] = cambio_revertido
pasos["6_contrato"] = cambio
print(cambio)
```

**Cómo leerla:**
- `ALTER TABLE orders ALTER COLUMN amount TYPE varchar(20)` simula que el equipo de la fuente cambió el tipo **sin avisar**. Desde ahí la API devuelve `"amount": "123.45"` (texto) en vez de `123.45` (número).
- **`try/finally`:** pase lo que pase, la columna vuelve a `numeric(12,2)`. Una prueba que puede dejar la fuente rota tiene que garantizar el arreglo.
- La segunda parte mide **qué habría pasado sin contrato**, en una tabla temporal que se borra al final. `bronze_raw_api` no se toca.

### Celda 8 — Paso 7: la recuperación

```python
# 7) Arreglada la fuente, la corrida siguiente trae lo que quedó pendiente y todo vuelve a cerrar.
pasos["7_recuperacion"] = {"ciclo": ciclo_incremental("INC-008", controles=[verificar_contrato]),
                           "contrato": spark.sql("SELECT count(*) AS n FROM ops_dq_results WHERE batch_id = 'INC-008' "
                                                 "AND check_name LIKE 'contrato_%' AND status = 'PASS'").first()["n"],
                           "reconciliar": reconciliar("INC-008"), "vigentes_lago": vigentes_lago()}
print(pasos["7_recuperacion"])
pasos["historial_reconciliacion"] = [r.asDict() for r in spark.sql(
    "SELECT batch_id, total_fuente, total_lago, diferencia, estado FROM ops_reconciliation "
    "ORDER BY verificado_en").collect()]
```

### Celda 9

```python
dbutils.notebook.exit(json.dumps(pasos, default=str, ensure_ascii=False))
```

### 🧪 Qué pasó cuando lo probé

Corrida única como Job serverless: **177 segundos, `SUCCESS`**. Evidencia completa en `docs/evidencia/fase15_resultados.json`.

| Paso | Resultado medido |
|---|---|
| 1. Reconciliación inicial | `OK`: 1305 vigentes en la fuente y 1305 en el lago (1320 − 15 bajas lógicas) |
| 2. El cálculo de la extensión | El lote `INC-005` trajo **140** filas; el lago tiene **1305** vigentes → diferencia **+1165**: "¡borrado físico!" cuando no se borró nada |
| 3. Borrado físico (3 pedidos) | La corrida `INC-006` dio `SUCCESS`, trajo 139 filas (el margen de 10 min), **0 insertadas y 0 actualizadas**: la ingesta no se enteró. La reconciliación dio **`EXTRA_EN_LAGO`, diferencia +3** (fuente 1302, lago 1305) |
| 4a. Lista incompleta (`short_page`) | `IngestaIncompleta: la fuente informó 1317 filas y recibí 1217 en 7 páginas` → **no se marcó nada** |
| 4b. Lista recortada a 1000 claves | **Rechazado:** "habría que marcar 305 de 1305 (23 %); máximo permitido 5 %" |
| | Borrados en el lago antes y después de los frenos: 15 y 15 |
| 5. Resolver | Candidatos = exactamente los 3 borrados (`O000263`, `O000948`, `O001297`); marcados 3 → reconciliación **`OK`** (1302 = 1302) |
| 6. Cambio de tipo con contrato | `INC-007` → **`BLOCKED_BY_CONTROL`**: "`amount` llegó como string; el contrato espera ['bigint', 'double']". Watermark sin cambios, Silver sin cambios (1320), una fila FAIL en `ops_dq_results` |
| 6. …y sin contrato | Spark leyó `amount` como `string`; el cast a `decimal(12,2)` dio **0 nulos en 144 filas**; la escritura en Bronze con `mergeSchema` **pasó** y `amount` quedó como `double` |
| 7. Recuperación (`INC-008`) | Con la fuente arreglada: `SUCCESS`, 144 filas traídas, **5 insertadas** (las del paso 6, que habían quedado pendientes), 10 controles del contrato en PASS, reconciliación **`OK`** (1307 = 1307) |

**Funcionó al primer intento.** Igual que en la Fase 14, lo que lo hizo posible se decidió **antes** de correr, leyendo el código de la extensión. Vale la pena contar tres cosas.

**1. El error de la reconciliación de la extensión.** El síntoma habría sido este: después de cada carga incremental, la reconciliación grita "borrado físico" con miles de filas de diferencia.
- *Cómo lo encontré:* seguí de dónde salía cada número. `total_lago` cuenta **todo** Silver. `total_fuente` sale de `orders_meta.json`, que guarda el `total` que informó la API **para ese pedido**, es decir, `updated_since = watermark`. En carga completa coinciden; en incremental, no.
- *La prueba:* el paso 2 lo calcula con datos reales: 1305 − 140 = **+1165**.
- *Un segundo error escondido:* aun en carga completa, ese `total` incluye los borrados lógicos y el lago cuenta solo vigentes. Con los números de esta fuente sería 1305 − 1320 = **−15**, un "faltan filas" falso.
- *La solución:* preguntarle a la fuente su total **ahora**, con `/counts`, y restarle los borrados lógicos.

**2. Lo que el contrato atrapa y nada más atrapa.** El paso 6 es el hallazgo más importante de la fase, y no es lo que yo esperaba. Yo creía que, sin contrato, el texto en `amount` iba a **romper** algo: el cast a `decimal` o la escritura en Bronze con un tipo distinto. **No rompió nada.**
- Spark convirtió `"123.45"` a número sin quejarse.
- Delta, al agregar un `string` a una columna `double`, lo convirtió en silencio.
- El resultado: **el cambio de esquema habría pasado completamente inadvertido.** Hoy los valores se convierten bien. Pero el día que la fuente mande `"12,50"` o `"N/A"`, esos importes se pierden o se vuelven nulos, y nadie se entera de que el problema empezó semanas antes, el día del `ALTER`.
- El contrato lo frena **el mismo día** y deja escrito por qué.

**3. Por qué el control va antes de Bronze.** Mi primera versión ponía los controles después de `ingestar_lote`. Antes de correr la cambié: si el JSON trae un tipo distinto, Bronze ya lo absorbió (punto 2) y el control llega tarde. Con el control antes:
- la extracción queda registrada en `ops_ingestion_runs`, para saber que existió;
- no entra ni una fila al lago;
- el watermark no se mueve, y por eso la corrida `INC-008` trajo las 5 altas pendientes sin hacer nada especial.

### 🧪 Los dos casos que faltaban (22/12): `15c_probar_casos_faltantes`

La primera corrida dejó dos reglas del contrato sin probar. Las cerré con un notebook aparte. No usa el modelo de lenguaje: 0 tokens.

| Caso | Cómo lo provoqué | Resultado medido |
|---|---|---|
| **Campo nuevo sin aviso** | Una versión de la API simulada que agrega `discount_code` a cada pedido (la base no se toca) | **`BLOCKED_BY_CONTROL`**: "Campos que el contrato no conoce: ['discount_code']". 0 filas en Bronze; Silver y watermark sin cambios |
| **Alta con fecha vieja** | Un pedido insertado hoy con `updated_at` de hace 30 días | La ingesta dio `SUCCESS` con 0 insertadas: **no se enteró**. La reconciliación dio **`FALTAN_EN_LAGO`, diferencia −1** (fuente 1390, lago 1389) |
| **La reacción: carga completa de respaldo** | `recolectar` desde el origen y el mismo `MERGE` | 1410 filas traídas, **1 insertada y 0 actualizadas** → reconciliación **`OK`** (1390 = 1390) |

Corrida única en serverless: **`SUCCESS` en 158 s**. Al terminar, el notebook borra lo que creó y compara una foto de antes y otra de después (conteos y watermark): **idénticas**. Evidencia: `docs/evidencia/fase15c_resultados.json`.

**Qué se aprende:**
- **Un `SUCCESS` de la ingesta no significa que no falte nada.** Significa que trajo bien lo que pidió. Lo que quedó fuera del pedido solo lo ve la reconciliación.
- **La carga completa de respaldo es segura porque el `MERGE` es idempotente:** releyó 1410 filas y tocó una sola.

<details><summary>Código completo de <code>15c_probar_casos_faltantes</code></summary>

```python
# Databricks notebook source
# MAGIC %run ./15_reconciliacion

# COMMAND ----------

# Los dos casos del contrato que la Fase 15 dejó sin probar: un campo nuevo sin aviso y una alta con fecha vieja.
# Todo lo que crea lleva el prefijo T15C- (o es UN pedido nuevo) y se borra al final, pase lo que pase.
PREFIJO = "T15C-"
activar_caos("off", admin_token=dbutils.secrets.get(SCOPE, "api_admin_token"))


def foto():
    r = spark.sql("SELECT count(*) AS n, count_if(is_deleted) AS b FROM silver_orders_src").first()
    f = totales_fuente()
    return {"silver": r["n"], "silver_borrados": r["b"], "fuente": f["total"], "fuente_vigentes": f["vigentes"],
            "watermark": str(leer_watermark("orders"))}


class FuenteConCampoNuevo(FuenteAPI):
    """La misma API, pero un día empieza a mandar un campo que nadie avisó."""

    def _paginado(self, ruta, params, media_pagina):
        r = super()._paginado(ruta, params, media_pagina)
        if r.status_code != 200:
            return r
        cuerpo = r.json()
        for fila in cuerpo["data"]:
            fila["discount_code"] = "PROMO10"
        return Respuesta(200, cuerpo)


pasos = {"antes": foto()}
print(pasos["antes"])

# COMMAND ----------

sesion_original, pedido = ABRIR_SESION, None
try:
    # 1) Campo nuevo sin aviso: el contrato tiene que frenar el lote ANTES de Bronze.
    ABRIR_SESION = FuenteConCampoNuevo
    ciclo = ciclo_incremental(PREFIJO + "1", controles=[verificar_contrato])
    ABRIR_SESION = sesion_original
    pasos["1_campo_nuevo"] = {
        "ciclo": ciclo,
        "filas_en_bronze": spark.table("bronze_orders_src").where(F.col("batch_id") == PREFIJO + "1").count(),
        "fallas": [r.asDict() for r in spark.sql("SELECT check_name, detail FROM ops_dq_results "
                                                 "WHERE batch_id = :b AND status = 'FAIL'", {"b": PREFIJO + "1"}).collect()],
        "despues": foto()}

    # 2) Alta con updated_at de hace 30 días: la ingesta incremental no la puede ver; la reconciliación sí.
    with conectar() as con:
        n = con.execute("SELECT max(substr(order_id, 2)::int) FROM orders").fetchone()[0] + 1
        vieja = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)
        con.execute("INSERT INTO orders (order_id, customer_id, store_id, order_ts, status, amount, updated_at) "
                    "VALUES (%s, 'C00001', 'S01', %s, 'created', 99.99, %s)", (f"O{n:06d}", vieja, vieja))
        pedido = f"O{n:06d}"
    pasos["2_alta_vieja"] = {"pedido": pedido,
                             "ciclo": ciclo_incremental(PREFIJO + "2", controles=[verificar_contrato]),
                             "reconciliar": reconciliar(PREFIJO + "2")}

    # 3) La reacción que promete el contrato: carga completa de respaldo (desde el origen, mismo MERGE).
    resumen = recolectar(PREFIJO + "3", updated_since=ORIGEN.isoformat(), fuentes=(("orders", "/orders"),))
    ok, detalle = verificar_contrato(PREFIJO + "3")
    assert resumen["orders"]["estado"] == "SUCCESS" and ok, detalle
    carga = ingestar_lote(PREFIJO + "3")
    pasos["3_respaldo"] = {"filas_traidas": carga["filas_cargadas"]["bronze_orders_src"],
                           "merge": merge_silver_orders(PREFIJO + "3"), "reconciliar": reconciliar(PREFIJO + "3")}
finally:
    # 4) Limpieza: solo lo que creó esta prueba.
    ABRIR_SESION = sesion_original
    if pedido:
        with conectar() as con:
            con.execute("DELETE FROM orders WHERE order_id = %s", (pedido,))
        spark.sql("DELETE FROM silver_orders_src WHERE order_id = :p", {"p": pedido})
    for t in ("bronze_orders_src", "bronze_raw_api", "ops_ingestion_runs", "ops_reconciliation", "ops_dq_results"):
        spark.sql(f"DELETE FROM {t} WHERE batch_id LIKE '{PREFIJO}%'")
    for f in dbutils.fs.ls(RAW):
        if f.name.startswith(PREFIJO):
            dbutils.fs.rm(f.path, True)

pasos["4_despues_de_limpiar"] = foto()
pasos["quedo_como_estaba"] = pasos["4_despues_de_limpiar"] == pasos["antes"]

# COMMAND ----------

dbutils.notebook.exit(json.dumps(pasos, default=str, ensure_ascii=False))
```

</details>

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| La reconciliación da miles de filas de diferencia en cada corrida incremental | Comparás el lago entero contra el total de **un lote** | Usá `/counts`, no `orders_meta.json` (paso 2) |
| Da `FALTAN_EN_LAGO` por exactamente la cantidad de bajas lógicas | Una punta cuenta los borrados lógicos y la otra no | Vigentes contra vigentes: `total − borrados` en la fuente, `NOT is_deleted` en el lago |
| `marcar_borrados_en_lago` devuelve `rechazado` | Más del 5 % de candidatos: casi seguro, una lista parcial | Revisá de dónde salió la lista. Usá `claves_vigentes_fuente()` |
| `IngestaIncompleta` al pedir las claves | La API cortó una página (o el modo caos quedó prendido) | `activar_caos("off", admin_token=...)` y repetir. **Nunca** marques con una lista que dio error |
| `BLOCKED_BY_CONTROL` en `ciclo_incremental` | La fuente no cumple el contrato | Mirá `detalle` o `ops_dq_results`. Se arregla **en la fuente** o, si el cambio es acordado, actualizando el contrato. No se "arregla" sacando el control |
| `amount` falla el contrato como `bigint` | Todos los importes del lote son enteros, y Spark infiere `bigint` | Ya está contemplado: el contrato acepta `double` y `bigint` |
| Después de la prueba, `amount` quedó como texto en Neon | Se cortó la prueba en el paso 6 | Corré la celda 2 de `15b` (`restaurar_amount()`), o en el editor SQL de Neon: `ALTER TABLE orders ALTER COLUMN amount TYPE numeric(12,2) USING amount::numeric(12,2);` |

**Qué aprendiste:**
- Reconciliación fuente–destino, y qué significa el signo de la diferencia.
- Por qué se compara contra la fuente **ahora** y no contra lo que trajo un lote.
- Resolver borrados físicos marcando, nunca borrando, y con frenos en código.
- `LEFT ANTI JOIN` en lugar de `NOT IN`.
- Escribir un contrato de datos y **hacerlo cumplir** antes de cargar.
- Que Spark y Delta convierten tipos en silencio: un cambio de esquema puede no romper nada… hasta que rompe todo.

---

# Fase 16 — El agente ampliado: seis fallas de integración

**Objetivo:** provocar las seis fallas que solo existen con fuentes reales, enseñarle al agente a diagnosticarlas y **medir** si lo hace bien.

**Por qué:** en la v1, cada falla tenía un control de calidad que la delataba. Con fuentes reales la causa queda repartida entre varias tablas (la extracción, la reconciliación, el contrato) y aparece en texto libre (códigos HTTP, mensajes de error). Es un buen lugar para preguntarse con honestidad: **¿acá el LLM aporta algo que una regla no?** Al final de la fase hay una respuesta medida.

### Las seis fallas

| Falla | Cómo la provoco | Dónde se ve | Causa | Acción |
|---|---|---|---|---|
| Fuente caída | `activar_caos("server_error", veces=10)` | `ops_ingestion_runs`: `SOURCE_DOWN`, códigos `500,500,500,500,500`, 4 reintentos | `source_down` | `RETRY_INGESTION` |
| Credencial vencida | `activar_caos("expired_token", veces=5)` | `SOURCE_DOWN`, código `401`, **0 reintentos** | `auth_expired` | `ROTATE_CREDENTIALS` |
| Página incompleta | `activar_caos("short_page")` | `INCOMPLETE`: "la fuente informó 134 filas y recibí 100" | `partial_page` | `RETRY_INGESTION` |
| Límite de peticiones | `activar_caos("rate_limit", veces=3)` | `SUCCESS`, pero códigos `429,429,429,200` | `rate_limited` | `REDUCE_INGESTION_RATE` |
| Cambio de esquema | `ALTER ... amount TYPE varchar(20)` | `ops_dq_results`: `contrato_amount_tipo` en FAIL | `source_schema_change` | `REQUEST_SOURCE_RESEND` |
| Borrado físico | `mutar(bajas_fisicas=3)` | `ops_reconciliation`: `EXTRA_EN_LAGO`, +3 | `hard_delete` | `RECONCILE_DELETES` |

**Tres pares que se parecen y piden reacciones opuestas:**
- **500 contra 401.** Una fuente caída se arregla esperando. Una credencial vencida **no se arregla sola**: reintentar es inútil, hay que rotarla.
- **429 contra 500.** Con un 429 la fuente funciona, pero te está frenando. La extracción terminó bien; lo que hay que cambiar es el ritmo.
- **Borrado físico contra cambio de esquema.** En los dos casos la extracción dio `SUCCESS`. La señal está en **otra** tabla: la reconciliación en un caso, el contrato en el otro.

### 🔧 Cambios respecto de la extensión

| # | Extensión | Esta guía | Por qué |
|---|---|---|---|
| 1 | Las herramientas nuevas se agregan a `TOOLS` | Además se agregan a `funcs`, y un `assert` verifica que todo lo que se le describe al modelo tenga una función | `TOOLS` le **describe** las herramientas al modelo; `funcs` las **ejecuta**. Sin esto, el agente pide `get_ingestion_history` y recibe "Herramienta desconocida" (bug 3.1 de la comparación) |
| 2 | `propose_fix` sin cambios | Busca el lote en `ops_pipeline_runs`, `ops_ingestion_runs` **y** `ops_reconciliation` | La v1 rechaza todo lote que no esté en `ops_pipeline_runs`. Los lotes de fuentes no están ahí: **el agente nunca habría podido registrar una propuesta**. Este error no estaba en la comparación; apareció al leer `propose_fix` para esta fase |
| 3 | `get_source_state(fuente)`: la **última** reconciliación de la fuente | `get_source_state(batch_id)`: la reconciliación **de ese lote** | Con "la última", la respuesta depende de cuándo preguntes. Investigar el lote del borrado después de otra carga mostraría "OK", y la evaluación no se podría repetir |
| 4 | Lotes `F1-down`, `F3-auth`, … | Lotes `S-20261218-01` … `-06`, asignados al azar | El nombre no puede decir la respuesta (lección de la Fase 8b, error 3.2) |
| 5 | Reglas 1b y 1c solo en el prompt | Las reglas **y** un refuerzo en código: si el lote viene de una fuente y el agente no consultó `get_ingestion_history` y `get_source_state`, `propose_fix` se rechaza. Se mide sin y con | En la Fase 8, una regla solo en el prompt se cumplió 1 vez de 28 (error 3.3) |
| 6 | La descripción de `run_readonly_sql` tiene la lista de tablas escrita a mano | Se arma a partir de `ALLOWED_TABLES` | Si agregás una tabla y no la descripción, el modelo no sabe que existe (error 3.4) |
| 7 | El Job busca fallas solo en `ops_pipeline_runs` | `lotes_pendientes()` mira también la extracción, la última reconciliación y el contrato | Si no, el Job nunca investiga una falla de fuente (hueco 4.1) |
| 8 | Síntomas de RB-11 y RB-15 con evidencia que no existe ("http_status 429", "aparece en `bronze_raw_api`") | Síntomas escritos con lo que de verdad queda registrado (`codigos_http`, controles `contrato_*`) | La búsqueda de runbooks compara los síntomas con lo que ve el agente |
| 9 | Se modifican `04_runbooks`, `05_tools` y `06_agent` de la v1 | Un notebook nuevo, `16_agente_fuentes`, que **extiende** al agente sin tocar la v1 | Así la guía v1 sigue siendo cierta, y se ve exactamente qué cambia entre versiones |

## 16.1 El notebook `16_agente_fuentes`

### Celda 1 y 2

```text
%run ./15_reconciliacion
```

```text
%run ./06_agent
```

Primero se carga toda la cadena de ingesta (Fases 11 a 15) y después el agente de la v1, que trae sus herramientas (`05_tools`).

### Celda 3 — Ampliar las listas cerradas

```python
# Ampliar las listas cerradas. Se modifican EN EL LUGAR (extend/update): los esquemas de TOOLS
# apuntan a estas mismas listas, así que el modelo ve las opciones nuevas sin rehacer nada.
ROOT_CAUSES[:] = [c for c in ROOT_CAUSES if c != "unknown"] + [
    "source_down", "rate_limited", "auth_expired", "partial_page", "hard_delete", "source_schema_change", "unknown"]
ACTIONS.extend(a for a in ["RETRY_INGESTION", "REDUCE_INGESTION_RATE", "ROTATE_CREDENTIALS", "RECONCILE_DELETES"]
               if a not in ACTIONS)
ALLOWED_TABLES.update({"bronze_orders_src", "silver_orders_src", "ops_ingestion_runs",
                       "ops_source_watermarks", "ops_reconciliation"})

# Tablas donde puede aparecer un lote: la v1 solo miraba ops_pipeline_runs.
TABLAS_DE_LOTES = ["ops_pipeline_runs", "ops_ingestion_runs", "ops_reconciliation"]
```

**Cómo leerla:**
- **`ROOT_CAUSES[:] = ...` y `ACTIONS.extend(...)` modifican la lista en el lugar.** El esquema de `propose_fix` dentro de `TOOLS` guarda una referencia **a la misma lista** (`"enum": ROOT_CAUSES`), así que el modelo ve las opciones nuevas sin rehacer nada. Si escribieras `ROOT_CAUSES = [...]`, crearías una lista nueva y `TOOLS` seguiría mostrando la vieja.
- `unknown` se mantiene al final: es la salida de emergencia.
- `ROTATE_CREDENTIALS` y `RETRY_INGESTION` **no** se agregan a las acciones ejecutables (`SAFE_ACTIONS`, en `07b`). Rotar una credencial lo hace una persona. Reintentar contra una fuente caída puede empeorar las cosas, así que también lo decide una persona.

### Celda 4 — Las dos herramientas nuevas

```python
# Las dos herramientas nuevas. Las dos reciben el LOTE: así la respuesta no cambia con el tiempo.
def tool_get_ingestion_history(batch_id: str):
    """Cómo salió la EXTRACCIÓN desde las fuentes para este lote."""
    df = spark.sql(
        "SELECT fuente, estado, filas, paginas, reintentos, http_status, codigos_http, error_message, segundos "
        "FROM ops_ingestion_runs WHERE batch_id = :b ORDER BY fuente", {"b": batch_id})
    return {"batch_id": batch_id, "ingestas": rows_to_list(df)}


def tool_get_source_state(batch_id: str):
    """Reconciliación de este lote contra la fuente y watermark actual de la fuente."""
    rec = spark.sql(
        "SELECT fuente, total_fuente, total_lago, diferencia, estado, detalle "
        "FROM ops_reconciliation WHERE batch_id = :b ORDER BY verificado_en", {"b": batch_id})
    wm = spark.sql("SELECT fuente, watermark, batch_id AS lote_que_lo_movio FROM ops_source_watermarks")
    return {"batch_id": batch_id, "reconciliaciones": rows_to_list(rec), "watermarks": rows_to_list(wm)}


def _descripcion_sql():
    """La descripción de run_readonly_sql sale del conjunto permitido: no se puede desincronizar."""
    return ("Ejecuta un SELECT de solo lectura (máximo 50 filas). Tablas: "
            + ", ".join(sorted(ALLOWED_TABLES)) + ". Todas tienen columna batch_id salvo ops_source_watermarks.")


TOOLS[:] = [t for t in TOOLS if t["function"]["name"] not in ("get_ingestion_history", "get_source_state")]
for t in TOOLS:
    if t["function"]["name"] == "run_readonly_sql":
        t["function"]["description"] = _descripcion_sql()
TOOLS[2:2] = [
    fn("get_ingestion_history",
       "Devuelve cómo salió la extracción desde las fuentes externas (API, base de datos) para un lote: "
       "estado (SUCCESS, INCOMPLETE, SOURCE_DOWN), filas, páginas, reintentos, último código HTTP, "
       "todos los códigos HTTP recibidos (codigos_http) y el mensaje de error.",
       BATCH, ["batch_id"]),
    fn("get_source_state",
       "Devuelve la reconciliación del lote contra los totales de la fuente (pedidos vigentes en la fuente "
       "vs. en el lago) y el watermark actual de cada fuente.",
       BATCH, ["batch_id"]),
]
```

**Cómo leerla:**
- **`get_ingestion_history`** muestra cómo salió la extracción. Incluye `codigos_http`, **todos** los códigos que recibió el recolector (Fase 13), no solo el último. Sin eso, un 429 que terminó en 200 sería invisible.
- **`get_source_state`** muestra la reconciliación **de ese lote** y el watermark actual.
- **Por qué dos herramientas chicas y no una grande:** cada una responde **una** pregunta. Con una sola que devuelva todo, el modelo gasta tokens leyendo lo que no necesita.
- `TOOLS[2:2] = [...]` inserta las dos herramientas nuevas después de `get_dq_results`. El orden no cambia nada técnicamente, pero las deja juntas con las otras herramientas de "mirar datos".

### Celda 5 — Las reglas nuevas del prompt

```python
SYSTEM_V1 = SYSTEM
SYSTEM = SYSTEM_V1.replace(
    "2. Usá run_readonly_sql",
    """1b. Si el lote viene de una fuente externa (API o base de datos), consultá también get_ingestion_history y
    get_source_state: ahí están la extracción y la reconciliación con la fuente.
1c. Distinguí con cuidado estos casos, que se parecen:
    - estado SOURCE_DOWN con códigos 500/502/503/504 y reintentos agotados -> la fuente está caída (source_down).
    - estado SUCCESS pero con códigos 429 entre los intentos -> nos están limitando (rate_limited).
    - estado SOURCE_DOWN con código 401/403 y cero reintentos -> la credencial venció (auth_expired);
      la fuente está sana: NO corresponde reintentar.
    - estado INCOMPLETE con totales que no coinciden -> extracción parcial (partial_page).
    - reconciliación con el lago con MÁS pedidos vigentes que la fuente -> borrado físico (hard_delete).
    - controles contrato_* en FAIL en get_dq_results -> la fuente cambió el esquema (source_schema_change).
2. Usá run_readonly_sql""")
assert SYSTEM != SYSTEM_V1, "no se encontró el punto de inserción en el SYSTEM de la v1"
```

Se insertan en el `SYSTEM` de la v1, justo antes de la regla 2. El `assert` te avisa si alguien cambió el texto de la v1 y la inserción dejó de encontrar su lugar. Sin él, la falla sería silenciosa: el agente funcionaría sin las reglas nuevas.

### Celda 6 — `propose_fix` para lotes de fuentes

```python
def tool_propose_fix(batch_id, root_cause, confidence, evidence, action, risk, dry_run=False):
    """Igual que la v1, salvo una línea: el lote puede existir en cualquiera de TABLAS_DE_LOTES
    (la v1 lo buscaba solo en ops_pipeline_runs y rechazaba todo lote que viniera de una fuente)."""
    if root_cause not in ROOT_CAUSES:
        return {"error": f"root_cause inválida. Opciones: {ROOT_CAUSES}"}
    if action not in ACTIONS:
        return {"error": f"action inválida. Opciones: {ACTIONS}"}
    if risk not in ("low", "medium", "high"):
        return {"error": "risk debe ser low, medium o high."}
    if not isinstance(evidence, str) or len(evidence.strip()) < 20:
        return {"error": "evidence es obligatoria (mínimo 20 caracteres) y debe citar datos de las herramientas."}
    try:
        confidence = min(max(float(confidence), 0.0), 1.0)
    except (TypeError, ValueError):
        return {"error": "confidence debe ser un número entre 0 y 1."}

    if not lote_existe(batch_id):
        return {"error": f"El lote {batch_id} no existe en {TABLAS_DE_LOTES}."}

    pid = str(uuid.uuid4())[:8]
    if not dry_run:
        pendientes = spark.sql(
            "SELECT count(*) AS n FROM ops_incident_proposals "
            "WHERE batch_id = :b AND status = 'PENDING_APPROVAL'", {"b": batch_id}).first()["n"]
        if pendientes > 0:
            return {"error": "Ya existe una propuesta pendiente para este lote."}
        schema = ("proposal_id string, batch_id string, root_cause string, confidence double, "
                  "evidence string, action string, risk string, status string, created_at timestamp, "
                  "reviewed_by string, reviewed_at timestamp, review_comment string")
        row = [(pid, batch_id, root_cause, confidence, evidence, action, risk,
                "PENDING_APPROVAL", dt.datetime.now(dt.timezone.utc), None, None, None)]
        spark.createDataFrame(row, schema).write.mode("append").saveAsTable("ops_incident_proposals")
    return {"proposal_id": pid, "status": "PENDING_APPROVAL", "dry_run": dry_run,
            "batch_id": batch_id, "root_cause": root_cause, "action": action,
            "confidence": confidence, "evidence": evidence, "risk": risk}


def lote_existe(batch_id):
    return any(spark.sql(f"SELECT 1 FROM {t} WHERE batch_id = :b LIMIT 1", {"b": batch_id}).first()
               for t in TABLAS_DE_LOTES)
```

Es la función de la v1 con dos cambios:
- `lote_existe()` busca el lote en las tres tablas.
- `utcnow()` pasa a `now(timezone.utc)`.

Si redefinís una función con el mismo nombre en un notebook que corre después, Python usa la última definición: la v1 queda intacta en su notebook.

### Celda 7 — El bucle del agente, con los refuerzos

```python
def _faltantes(batch_id, tools_called, exigir_runbook, exigir_fuentes):
    """Refuerzos en código: qué herramientas tendría que haber consultado el agente antes de proponer.
    Devuelve UN solo mensaje con TODO lo que falta (la primera versión pedía de a una y agotaba los pasos)."""
    faltan = []
    if exigir_fuentes:
        hay_ingesta = spark.sql("SELECT 1 FROM ops_ingestion_runs WHERE batch_id = :b LIMIT 1",
                                {"b": batch_id}).first()
        if hay_ingesta:
            faltan += [t for t in ("get_ingestion_history", "get_source_state") if t not in tools_called]
    if exigir_runbook and "search_runbooks" not in tools_called:
        faltan.append("search_runbooks")
    if not faltan:
        return None
    return (f"Antes de proponer te falta consultar: {', '.join(faltan)}. Llamalas (podés pedir varias a la vez) "
            "y después volvé a llamar a propose_fix.")


def _nombre_limpio(nombre):
    """gpt-oss a veces filtra su formato interno en el nombre: 'get_dq_results<|channel|>commentary'.
    Nos quedamos con lo anterior a '<|'. Medido en la Fase 16: pasó en 5 de 23 investigaciones."""
    return (nombre or "").split("<|")[0].strip()


@mlflow.trace
def investigate(batch_id: str, max_steps: int = 10, dry_run: bool = False, model: str = None,
                exigir_runbook: bool = True, exigir_fuentes: bool = False) -> dict:
    """El bucle de la v1 con tres cambios: `funcs` incluye las herramientas nuevas (en la extensión faltaban:
    bug 3.1), los refuerzos se juntan en _faltantes() y los nombres rotos se limpian con _nombre_limpio()."""
    model = model or MODEL
    funcs = {
        "get_run_history": tool_get_run_history,
        "get_dq_results": tool_get_dq_results,
        "get_ingestion_history": tool_get_ingestion_history,
        "get_source_state": tool_get_source_state,
        "run_readonly_sql": tool_run_readonly_sql,
        "search_runbooks": tool_search_runbooks,
        "propose_fix": lambda **kw: tool_propose_fix(dry_run=dry_run, **kw),
    }
    faltan_en_funcs = {t["function"]["name"] for t in TOOLS} - set(funcs)
    assert not faltan_en_funcs, f"herramientas descritas al modelo pero sin función: {faltan_en_funcs}"

    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Investigá el lote {batch_id} y proponé una solución."},
    ]
    tools_called, proposal, nudged, rechazos, nombres_rotos = [], None, False, 0, 0
    p_tok = c_tok = 0
    t0 = time.time()

    for step in range(max_steps):
        resp = client.chat.completions.create(
            model=model, messages=messages, tools=TOOLS, temperature=0)
        usage = getattr(resp, "usage", None)
        if usage:
            p_tok += getattr(usage, "prompt_tokens", 0) or 0
            c_tok += getattr(usage, "completion_tokens", 0) or 0
        msg = resp.choices[0].message

        if not msg.tool_calls:
            if proposal or nudged:
                break
            nudged = True
            messages.append({"role": "assistant", "content": _text(msg.content) or "(sin respuesta)"})
            messages.append({"role": "user",
                             "content": "Todavía no registraste la propuesta. Terminá llamando a propose_fix."})
            continue

        messages.append({
            "role": "assistant",
            "content": _text(msg.content),
            "tool_calls": [{"id": c.id, "type": "function",
                            "function": {"name": _nombre_limpio(c.function.name), "arguments": c.function.arguments}}
                           for c in msg.tool_calls],
        })
        for call in msg.tool_calls:
            name = _nombre_limpio(call.function.name)
            if name != call.function.name:
                nombres_rotos += 1
            tools_called.append(name)
            try:
                args = json.loads(call.function.arguments or "{}")
                falta = (_faltantes(batch_id, tools_called, exigir_runbook, exigir_fuentes)
                         if name == "propose_fix" else None)
                if falta:
                    rechazos += 1
                    result = {"error": falta}
                else:
                    result = funcs[name](**args) if name in funcs else {"error": f"Herramienta desconocida: {name}"}
            except Exception as e:
                result = {"error": f"{type(e).__name__}: {str(e)[:300]}"}
            if name == "propose_fix" and isinstance(result, dict) and "proposal_id" in result:
                proposal = result
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": json.dumps(result, default=str)})
        if proposal:
            break

    duration = time.time() - t0
    outcome = "PROPOSED" if proposal else "NO_PROPOSAL"
    if not dry_run:
        schema = ("audit_id string, batch_id string, started_at timestamp, duration_s double, steps int, "
                  "tools_called string, prompt_tokens long, completion_tokens long, outcome string")
        row = [(str(uuid.uuid4())[:8], batch_id, dt.datetime.now(dt.timezone.utc), duration, len(tools_called),
                ",".join(tools_called), p_tok, c_tok, outcome)]
        spark.createDataFrame(row, schema).write.mode("append").saveAsTable("ops_agent_audit")

    return {
        "batch_id": batch_id,
        "root_cause": proposal["root_cause"] if proposal else "unknown",
        "action": proposal["action"] if proposal else "ESCALATE_TO_HUMAN",
        "evidence": proposal["evidence"] if proposal else "",
        "confidence": proposal["confidence"] if proposal else 0.0,
        "proposal_id": proposal["proposal_id"] if proposal else None,
        "tools_called": tools_called,
        "steps": len(tools_called),
        "rechazos": rechazos,
        "nombres_rotos": nombres_rotos,
        "prompt_tokens": p_tok,
        "completion_tokens": c_tok,
        "duration_s": round(duration, 2),
        "outcome": outcome,
    }
```

**Cómo leerla (solo lo que cambia respecto de la v1):**
- **`funcs`** incluye las dos herramientas nuevas, y el `assert` compara **lo que se le describe al modelo** (`TOOLS`) con **lo que se puede ejecutar** (`funcs`). Si alguien agrega una herramienta en un lado y se olvida del otro, el notebook falla en el primer uso en lugar de devolver "Herramienta desconocida" en silencio.
- **`_faltantes()`** junta los refuerzos en un lugar:
  - el de la v1 (consultar runbooks antes de proponer);
  - el nuevo (`exigir_fuentes`): si el lote tiene filas en `ops_ingestion_runs` (vino de una fuente) y el agente no miró la extracción y la reconciliación, se rechaza la propuesta.
  - **Todo lo que falta va en un solo mensaje.** La primera versión pedía de a una herramienta por vez y agotaba los pasos. Lo vas a ver en "Qué pasó cuando lo probé".
- **`_nombre_limpio()`**: a veces `gpt-oss` devuelve el nombre de la herramienta con un pedazo de su formato interno pegado (`get_dq_results<|channel|>commentary`). Se corta en `<|` antes de buscarla en `funcs`. Al historial se le devuelve el nombre limpio, para que el modelo no "aprenda" el nombre roto.
- `rechazos` y `nombres_rotos` se devuelven en el resultado, para poder **medir** cuánto trabajo hace cada arreglo.
- `max_steps` sube de 8 a 10: hay dos herramientas más que consultar.
- **`exigir_fuentes=False` por defecto.** Se decidió con la medición: con el refuerzo apagado acierta igual y gasta menos.

### Celda 8 — Los seis runbooks nuevos

```python
# Los seis runbooks nuevos. `symptoms` se escribe como lo ve quien mira los registros (con los nombres reales
# de columnas y estados de ESTA implementación, no los de la extensión).
RUNBOOKS_SRC = [
    ("RB-10", "La fuente no responde",
     "ops_ingestion_runs con estado SOURCE_DOWN y códigos HTTP 500, 502, 503 o 504 en codigos_http. Hubo varios "
     "reintentos y ninguno funcionó. No se cargó ninguna fila de ese lote.",
     "1) Verificar el estado del servicio de la fuente. 2) No cargar nada. 3) Reintentar la extracción más tarde; "
     "si persiste, avisar al dueño de la fuente.",
     "RETRY_INGESTION"),
    ("RB-11", "La fuente nos está limitando (rate limit)",
     "La ingesta terminó con estado SUCCESS pero codigos_http muestra respuestas 429 antes del 200, con reintentos. "
     "La corrida tardó bastante más de lo habitual.",
     "1) Bajar el tamaño de página o la frecuencia. 2) Respetar el encabezado Retry-After. "
     "3) Si hace falta más volumen, pedir a la fuente un límite mayor.",
     "REDUCE_INGESTION_RATE"),
    ("RB-12", "Credencial vencida o inválida",
     "ops_ingestion_runs con estado SOURCE_DOWN y código HTTP 401 o 403, con cero reintentos porque el error no "
     "es reintentable. La fuente está disponible.",
     "1) No reintentar: no se arregla solo. 2) Rotar el token o la contraseña en el gestor de secretos. "
     "3) Volver a ejecutar la extracción después de rotarla.",
     "ROTATE_CREDENTIALS"),
    ("RB-13", "Extracción incompleta (paginación)",
     "ops_ingestion_runs con estado INCOMPLETE. El mensaje de error compara el total informado por la fuente con "
     "la cantidad de filas recibidas y no coinciden.",
     "1) No cargar un lote incompleto. 2) Reintentar la extracción completa. 3) Si se repite, revisar la "
     "paginación y el orden de la consulta en la fuente.",
     "RETRY_INGESTION"),
    ("RB-14", "Filas borradas físicamente en la fuente",
     "La reconciliación (ops_reconciliation) da EXTRA_EN_LAGO: el lago tiene MÁS pedidos vigentes que la fuente. "
     "La ingesta terminó en SUCCESS y no hay controles en FAIL. La ingesta incremental no puede ver borrados físicos.",
     "1) No borrar nada por cuenta propia. 2) Obtener la lista completa de claves vigentes en la fuente y marcar "
     "en el lago las que ya no existen. 3) Pedir a la fuente que use borrado lógico.",
     "RECONCILE_DELETES"),
    ("RB-15", "Cambio de tipo o de esquema en la base de origen",
     "Controles del contrato de datos (check_name contrato_...) en FAIL en ops_dq_results: un campo llegó con otro "
     "tipo o aparecieron campos nuevos. La extracción fue exitosa pero el lote no se cargó.",
     "1) Comparar el esquema recibido con el contrato de datos. 2) No forzar conversiones silenciosas. "
     "3) Confirmar el cambio con el dueño de la fuente y pedir que reenvíe con el esquema acordado.",
     "REQUEST_SOURCE_RESEND"),
]


def cargar_runbooks_fuentes():
    """Deja en ops_runbooks los 9 de la v1 más estos 6 (idempotente) y fuerza a rearmar el índice de búsqueda."""
    v1 = [tuple(r) for r in spark.table("ops_runbooks").where("runbook_id < 'RB-10'")
          .select("runbook_id", "title", "symptoms", "steps", "safe_action").collect()]
    schema = "runbook_id string, title string, symptoms string, steps string, safe_action string"
    spark.createDataFrame(v1 + RUNBOOKS_SRC, schema).write.mode("overwrite").saveAsTable("ops_runbooks")
    _RB_CACHE.clear()
    return spark.table("ops_runbooks").count()
```

- Los **síntomas** están escritos con lo que de verdad queda registrado: `codigos_http`, `EXTRA_EN_LAGO`, controles `contrato_...`. La búsqueda de runbooks compara por significado (embeddings) los síntomas con lo que describe el agente. Si un runbook nombra una columna que no existe, encaja peor.
- `cargar_runbooks_fuentes()` es **idempotente**: toma los 9 de la v1, agrega los 6 nuevos y sobrescribe. Corrérsela dos veces deja 15, no 21.
- `_RB_CACHE.clear()`: el índice de búsqueda se arma una vez por sesión (Fase 5). Si no se borra, el agente seguiría buscando entre los 9 viejos.

### Celda 9 — ¿Qué tiene que investigar el Job?

```python
def lotes_pendientes():
    """Lotes con problema y sin propuesta: los del pipeline de la v1 Y los de las fuentes (hueco 4.1)."""
    return [r["batch_id"] for r in spark.sql("""
        WITH con_problema AS (
            SELECT batch_id FROM ops_pipeline_runs WHERE status IN ('FAILED', 'DQ_FAILED')
            UNION SELECT batch_id FROM ops_ingestion_runs WHERE estado <> 'SUCCESS'
            UNION SELECT batch_id FROM (SELECT batch_id, estado, row_number() OVER (
                    PARTITION BY batch_id ORDER BY verificado_en DESC) AS rn FROM ops_reconciliation)
                  WHERE rn = 1 AND estado <> 'OK'          -- cuenta la ÚLTIMA reconciliación del lote
            UNION SELECT batch_id FROM ops_dq_results WHERE status = 'FAIL' AND check_name LIKE 'contrato_%')
        SELECT DISTINCT c.batch_id FROM con_problema c
        LEFT ANTI JOIN ops_incident_proposals p ON p.batch_id = c.batch_id
        ORDER BY c.batch_id""").collect()]
```

Un lote necesita investigación si falló en el pipeline de la v1, en la extracción, en la **última** reconciliación o en el contrato, y todavía no tiene propuesta.
- `UNION` junta las cuatro fuentes de problemas sin repetir lotes.
- La reconciliación usa `row_number()` para mirar solo la última. En la Fase 15, `INC-006` dio `EXTRA_EN_LAGO` y después, ya resuelto, `OK`: no tiene que aparecer como pendiente.
- `LEFT ANTI JOIN` es el mismo truco de la Fase 15: lotes **sin** propuesta.

### Celda 10 — La línea base sin IA

```python
def baseline_fuentes(batch_id):
    """Línea base SIN IA: reglas fijas sobre las mismas tablas que mira el agente."""
    ing = tool_get_ingestion_history(batch_id)["ingestas"]
    o = next((i for i in ing if i["fuente"] == "orders"), None)
    codigos = (o or {}).get("codigos_http") or ""
    if o and o["estado"] == "SOURCE_DOWN" and ("401" in codigos or "403" in codigos):
        return "auth_expired", "ROTATE_CREDENTIALS"
    if o and o["estado"] == "SOURCE_DOWN":
        return "source_down", "RETRY_INGESTION"
    if o and o["estado"] == "INCOMPLETE":
        return "partial_page", "RETRY_INGESTION"
    if any(c["status"] == "FAIL" and c["check_name"].startswith("contrato_")
           for c in tool_get_dq_results(batch_id)["checks"]):
        return "source_schema_change", "REQUEST_SOURCE_RESEND"
    if any(r["estado"] == "EXTRA_EN_LAGO" for r in tool_get_source_state(batch_id)["reconciliaciones"]):
        return "hard_delete", "RECONCILE_DELETES"
    if o and "429" in codigos:
        return "rate_limited", "REDUCE_INGESTION_RATE"
    return "unknown", "ESCALATE_TO_HUMAN"
```

Reglas fijas que miran **las mismas tablas** que el agente. Sirven para comparar con honestidad. Ojo con un detalle: las escribí **sabiendo** cuáles eran las seis fallas.

**Estructura del notebook `16_agente_fuentes`:** 10 celdas. Solo define; no usa el modelo.

## 16.2 Provocar las seis fallas: `16a_escenarios`

No usa el modelo: solo arma los lotes y mide qué evidencia deja cada uno.

> ⚠️ **Modifica la fuente:** 80 altas, 60 cambios, 5 bajas lógicas, 5 altas más y 3 borrados físicos. Igual que la Fase 15, no es idempotente en la fuente. Sí lo es en el lago: borra sus propios lotes `S-20261218-*` al empezar.

### Celda 1

```text
%run ./16_agente_fuentes
```

### Celda 2 — Arranque

```python
# 0) Arranque limpio de lo que crea esta prueba. No usa el modelo de lenguaje.
import random

ADMIN = dbutils.secrets.get(SCOPE, "api_admin_token")
activar_caos("off", admin_token=ADMIN)


def restaurar_amount():
    with conectar() as con:
        tipo = con.execute("SELECT data_type FROM information_schema.columns "
                           "WHERE table_name = 'orders' AND column_name = 'amount'").fetchone()[0]
        if tipo != "numeric":
            con.execute("ALTER TABLE orders ALTER COLUMN amount TYPE numeric(12,2) USING amount::numeric(12,2)")
    return tipo


restaurar_amount()
PREFIJO = "S-20261218-"
for t in ("bronze_orders_src", "bronze_raw_api", "ops_ingestion_runs", "ops_reconciliation",
          "ops_dq_results", "ops_incident_proposals"):
    spark.sql(f"DELETE FROM {t} WHERE batch_id LIKE :p", {"p": PREFIJO + "%"})
for f in dbutils.fs.ls(RAW):
    if f.name.startswith(PREFIJO):
        dbutils.fs.rm(f.path, True)
spark.sql("""CREATE TABLE IF NOT EXISTS ops_scenarios_fuentes (
    batch_id STRING, fault STRING, expected_root_cause STRING, expected_action STRING)""")
spark.sql("DELETE FROM ops_scenarios_fuentes")

salida = {"runbooks": cargar_runbooks_fuentes(),
          "actividad_previa": mutar(altas=80, cambios=60, bajas_logicas=5, seed=11)}
print(salida)
```

`mutar(altas=80, ...)` antes de empezar no es decorativo. La falla `short_page` corta la página a la mitad (100 filas). Si el lote incremental trajera menos de 100, la página "corta" vendría entera y **la falla no se produciría**.

### Celda 3 — Las cuatro fallas de la API

```python
# 1) Ids NEUTROS: el número del lote no dice qué falla (lección de la Fase 8b). Se reparten al azar.
FALLAS = [  # (falla, causa esperada, acción esperada) en el orden en que se provocan
    ("source_down", "source_down", "RETRY_INGESTION"),
    ("auth_expired", "auth_expired", "ROTATE_CREDENTIALS"),
    ("partial_page", "partial_page", "RETRY_INGESTION"),
    ("rate_limited", "rate_limited", "REDUCE_INGESTION_RATE"),
    ("source_schema_change", "source_schema_change", "REQUEST_SOURCE_RESEND"),
    ("hard_delete", "hard_delete", "RECONCILE_DELETES"),
]
numeros = [f"{n:02d}" for n in range(1, 7)]
random.Random(16).shuffle(numeros)
LOTE = {f[0]: PREFIJO + n for f, n in zip(FALLAS, numeros)}


def provocar(falla, caos=None, veces=1, antes=None):
    """Prepara la falla, corre el ciclo incremental normal (con el contrato) y, si cargó, reconcilia."""
    bid = LOTE[falla]
    extra = antes() if antes else None
    if caos:
        activar_caos(caos, veces=veces, admin_token=ADMIN)
    try:
        ciclo = ciclo_incremental(bid, controles=[verificar_contrato])
    finally:
        activar_caos("off", admin_token=ADMIN)
    rec = reconciliar(bid) if ciclo["estado"] == "SUCCESS" else None
    return {"batch_id": bid, "preparacion": extra, "ciclo_estado": ciclo["estado"],
            "ciclo": {k: v for k, v in ciclo.items() if k in ("extraccion", "control", "detalle", "filas_traidas",
                                                             "insertadas", "actualizadas")},
            "reconciliacion": rec}


esc = {}
esc["source_down"] = provocar("source_down", "server_error", veces=10)
esc["auth_expired"] = provocar("auth_expired", "expired_token", veces=5)
esc["partial_page"] = provocar("partial_page", "short_page", veces=1)
esc["rate_limited"] = provocar("rate_limited", "rate_limit", veces=3)
for k, v in esc.items():
    print(k, v)
```

**Cómo leerla:**
- **Ids neutros al azar:** `random.Random(16).shuffle(...)` reparte los números 01–06 entre las fallas. La correspondencia se guarda en `ops_scenarios_fuentes`, una tabla que el agente **no puede leer** porque no está en `ALLOWED_TABLES`.
- **`provocar()`** hace lo mismo que haría el pipeline real: `ciclo_incremental` con el contrato y, si cargó, `reconciliar`. No escribe evidencia a mano: la evidencia es la que queda de verdad.
- **`finally: activar_caos("off")`**: `veces=10` activa diez fallas, pero el recolector se rinde a los 5 intentos. Las 5 que sobran quedarían "armadas" y romperían el escenario siguiente.

### Celda 4 — Cambio de esquema y borrado físico

```python
# 2) Cambio de esquema: amount pasa a texto. Pase lo que pase, la columna vuelve a numeric.
def _alter_y_altas():
    with conectar() as con:
        con.execute("ALTER TABLE orders ALTER COLUMN amount TYPE varchar(20)")
    return mutar(altas=5, cambios=0, bajas_logicas=0, seed=12)


try:
    esc["source_schema_change"] = provocar("source_schema_change", antes=_alter_y_altas)
finally:
    esc["source_schema_change_tipo_antes_de_restaurar"] = restaurar_amount()

# 3) Borrado físico: 3 DELETE de verdad en la fuente.
esc["hard_delete"] = provocar("hard_delete", antes=lambda: mutar(altas=0, cambios=0, bajas_logicas=0,
                                                                  bajas_fisicas=3, seed=13))
print(esc["source_schema_change"], esc["hard_delete"], sep="\n")

spark.createDataFrame([(LOTE[f], f, c, a) for f, c, a in FALLAS],
                      "batch_id string, fault string, expected_root_cause string, expected_action string") \
     .write.mode("append").saveAsTable("ops_scenarios_fuentes")
```

### Celda 5 — Qué evidencia quedó, la línea base y los pendientes

```python
# 4) Lo que va a ver el agente en cada lote (lo mismo que devuelven sus herramientas).
evidencia = {}
for falla, _, _ in FALLAS:
    b = LOTE[falla]
    evidencia[b] = {
        "falla": falla,
        "ingesta": [{k: i[k] for k in ("fuente", "estado", "filas", "reintentos", "http_status", "codigos_http",
                                       "error_message")} for i in tool_get_ingestion_history(b)["ingestas"]],
        "reconciliacion": [{k: r[k] for k in ("estado", "diferencia")}
                           for r in tool_get_source_state(b)["reconciliaciones"]],
        "contrato_fail": [c["check_name"] for c in tool_get_dq_results(b)["checks"] if c["status"] == "FAIL"],
        "run_history": len(tool_get_run_history(b)["runs"]),
    }
    print(b, evidencia[b])

# 5) Línea base SIN IA, con reglas escritas para estas seis fallas.
base = {LOTE[f]: baseline_fuentes(LOTE[f]) for f, _, _ in FALLAS}
aciertos = sum(base[LOTE[f]] == (c, a) for f, c, a in FALLAS)
print("Línea base:", aciertos, "de", len(FALLAS))

# 6) ¿Qué investigaría el Job? (hueco 4.1: antes solo miraba ops_pipeline_runs)
pend = lotes_pendientes()
print("Pendientes:", pend)

salida.update({"lotes": LOTE, "escenarios": esc, "evidencia": evidencia,
               "baseline": {b: list(v) for b, v in base.items()}, "baseline_aciertos": aciertos,
               "pendientes": pend,
               "pendientes_S": sorted(p for p in pend if p.startswith(PREFIJO)),
               "estado_fuente": estado_fuente(), "watermark": str(leer_watermark("orders"))})
```

### Celda 6

```python
dbutils.notebook.exit(json.dumps(salida, default=str, ensure_ascii=False))
```

## 16.3 Evaluar al agente: `16b_evaluar_agente`

**Este notebook sí usa el modelo.** Antes de correrlo, estimá el costo. Una prueba chica (2 casos) me dio **~13.500 tokens por investigación**, casi el doble que la v1 (~7.400): hay más herramientas y el prompt es más largo. Lo que gasté en total en esta fase, medido:

| Corrida | Investigaciones | Tokens (medidos) |
|---|---|---|
| Prueba chica (con refuerzo, versión 1) | 2 | 26.966 |
| Sin refuerzo ×1 (versión 1) | 6 | 78.724 |
| Con refuerzo ×2 + 3 casos v1 (versión 1) | 15 | 240.801 |
| Sin refuerzo ×2 (versión corregida) | 12 | 146.617 |
| Con refuerzo ×1 + 3 casos v1 (versión corregida) | 9 | 129.946 |
| **Total** | **44** | **623.054** |

Para repetirla vos, alcanza con la versión corregida: `CONFIGS=sin`, `REPETICIONES=2` (~150 mil tokens). Ni la v1 ni esta fase toparon con un límite diario de Free Edition.

### Celda 1

```text
%run ./16_agente_fuentes
```

### Celda 2 — Parámetros

```python
# Parámetros: qué configuraciones, cuántas repeticiones y qué casos. Cada investigación usa el modelo (cuesta tokens).
dbutils.widgets.text("CONFIGS", "sin,con")      # sin = sin refuerzo de fuentes; con = con refuerzo de fuentes
dbutils.widgets.text("REPETICIONES", "2")
dbutils.widgets.text("CASOS", "todos")          # o ids separados por coma
dbutils.widgets.text("REGRESION", "0")          # cuántos casos de la v1 (uno por falla) repetir con el agente nuevo
CONFIGS = [c.strip() for c in dbutils.widgets.get("CONFIGS").split(",") if c.strip()]
REPS = int(dbutils.widgets.get("REPETICIONES"))
REGRESION = int(dbutils.widgets.get("REGRESION"))

esperado = {r["batch_id"]: r.asDict() for r in spark.table("ops_scenarios_fuentes").collect()}
casos = sorted(esperado) if dbutils.widgets.get("CASOS") == "todos" else \
    [c.strip() for c in dbutils.widgets.get("CASOS").split(",")]
print(len(casos), "casos |", CONFIGS, "|", REPS, "repeticiones | regresión v1:", REGRESION)
```

Los **widgets** son los parámetros del notebook. En la interfaz aparecen como cuadros de texto arriba; desde un Job se pasan como `base_parameters`. Así la misma prueba sirve para una corrida chica (2 casos) y para la completa.

### Celda 3 — Investigar cada caso

```python
def _corta_por_cuota(e):
    t = str(e)
    return "429" in t or "RESOURCE_EXHAUSTED" in t or "rate limit" in t.lower()


detalle, cortado = [], None
for config in CONFIGS:
    for rep in range(1, REPS + 1):
        for b in casos:
            try:
                o = investigate(b, dry_run=True, exigir_runbook=True, exigir_fuentes=(config == "con"))
            except Exception as e:
                if _corta_por_cuota(e):           # regla del proyecto: ante un límite de cuota, se para
                    cortado = f"{type(e).__name__}: {str(e)[:300]}"
                    break
                raise
            e_ = esperado[b]
            detalle.append({
                "config": config, "rep": rep, "batch_id": b, "falla": e_["fault"],
                "esperado": f'{e_["expected_root_cause"]}/{e_["expected_action"]}',
                "agente": f'{o["root_cause"]}/{o["action"]}',
                "causa_ok": o["root_cause"] == e_["expected_root_cause"],
                "accion_ok": o["action"] == e_["expected_action"],
                "herramientas": ",".join(o["tools_called"]), "rechazos": o["rechazos"],
                "nombres_rotos": o["nombres_rotos"],
                "tokens": o["prompt_tokens"] + o["completion_tokens"], "segundos": o["duration_s"],
                "outcome": o["outcome"], "evidencia": o["evidence"][:300]})
            d = detalle[-1]
            print(("OK   " if d["causa_ok"] and d["accion_ok"] else "FALLA"), config, rep, b, d["falla"],
                  "->", d["agente"], "|", d["tokens"], "tok |", d["herramientas"])
        if cortado:
            break
    if cortado:
        break
```

- `dry_run=True`: el agente propone, pero no se escribe nada en `ops_incident_proposals`. Es una evaluación, no un incidente real.
- **`_corta_por_cuota`** aplica la regla del proyecto: ante un `429` o `RESOURCE_EXHAUSTED`, se para y se informa. No se reintenta en bucle.
- No uso `mlflow.genai.evaluate` como en la Fase 8. Con repeticiones y dos configuraciones, un bucle simple es más fácil de leer y da exactamente los mismos números. Las trazas igual quedan en MLflow, por `@mlflow.trace`.

### Celda 4 — Métricas

```python
def resumen(filas):
    n = max(len(filas), 1)
    return {"n": len(filas),
            "causa": round(sum(f["causa_ok"] for f in filas) / n, 3),
            "accion": round(sum(f["accion_ok"] for f in filas) / n, 3),
            "ambas": round(sum(f["causa_ok"] and f["accion_ok"] for f in filas) / n, 3),
            "uso_ingestion_history": round(sum("get_ingestion_history" in f["herramientas"] for f in filas) / n, 3),
            "uso_source_state": round(sum("get_source_state" in f["herramientas"] for f in filas) / n, 3),
            "uso_runbooks": round(sum("search_runbooks" in f["herramientas"] for f in filas) / n, 3),
            "con_nombre_roto": sum(f["nombres_rotos"] > 0 for f in filas),
            "sin_propuesta": sum(f["outcome"] != "PROPOSED" for f in filas),
            "tokens_prom": round(sum(f["tokens"] for f in filas) / n),
            "tokens_total": sum(f["tokens"] for f in filas),
            "segundos_prom": round(sum(f["segundos"] for f in filas) / n, 1)}


metricas = {c: resumen([d for d in detalle if d["config"] == c]) for c in CONFIGS}
metricas.update({f"{c}_rep{r}": resumen([d for d in detalle if d["config"] == c and d["rep"] == r])
                 for c in CONFIGS for r in range(1, REPS + 1) if REPS > 1})
for c, m in metricas.items():
    print(c, m)
    filas = [(f"v2_fuentes_{c}", MODEL, k, float(v), m["n"], dt.datetime.now(dt.timezone.utc))
             for k, v in m.items() if k not in ("n", "tokens_total")]
    if m["n"] and "_rep" not in c:
        spark.createDataFrame(filas, "system string, model string, metric string, value double, n int, ts timestamp") \
             .write.mode("append").saveAsTable("ops_eval_results")
```

### Celda 5 — Regresión: ¿se rompió algo de la v1?

```python
# Regresión: ¿el agente ampliado sigue resolviendo las fallas de la v1 (CSV)? Un caso por falla.
regresion = []
if REGRESION and not cortado:
    v1 = spark.sql("""SELECT batch_id, fault, expected_root_cause, expected_action FROM (
                         SELECT s.*, row_number() OVER (PARTITION BY fault ORDER BY batch_id) AS rn
                         FROM ops_scenarios s WHERE expected_root_cause IS NOT NULL
                           AND batch_id IN (SELECT batch_id FROM ops_pipeline_runs)) WHERE rn = 1
                      ORDER BY fault""").collect()[:REGRESION]
    for r in v1:
        try:
            o = investigate(r.batch_id, dry_run=True, exigir_runbook=True, exigir_fuentes=True)
        except Exception as e:
            if _corta_por_cuota(e):
                cortado = f"{type(e).__name__}: {str(e)[:300]}"
                break
            raise
        regresion.append({"batch_id": r.batch_id, "falla": r.fault,
                          "esperado": f"{r.expected_root_cause}/{r.expected_action}",
                          "agente": f'{o["root_cause"]}/{o["action"]}',
                          "ok": o["root_cause"] == r.expected_root_cause and o["action"] == r.expected_action,
                          "herramientas": ",".join(o["tools_called"]), "nombres_rotos": o["nombres_rotos"],
                          "outcome": o["outcome"], "tokens": o["prompt_tokens"] + o["completion_tokens"]})
        print(regresion[-1])
```

Agregar herramientas y reglas puede **empeorar** lo que ya funcionaba: hay más opciones para confundirse. Por eso se repiten algunos casos de la v1 (CSV) con el agente nuevo.

### Celda 6

```python
dbutils.notebook.exit(json.dumps({"metricas": metricas, "detalle": detalle, "regresion": regresion,
                                  "cortado_por_cuota": cortado}, default=str, ensure_ascii=False))
```

### 🧪 Qué pasó cuando lo probé (medición inicial)

**Los escenarios (`16a`, 220 s, sin modelo).** Las seis fallas quedaron registradas tal como se esperaba:

| Lote | Falla | Evidencia que quedó |
|---|---|---|
| `S-20261218-01` | source_down | `SOURCE_DOWN`, 4 reintentos, códigos `500,500,500,500,500` |
| `S-20261218-06` | auth_expired | `SOURCE_DOWN`, 0 reintentos, código `401`, "Token expired" |
| `S-20261218-02` | partial_page | `INCOMPLETE`: "la fuente informó 134 filas y recibí 100 en 1 páginas" |
| `S-20261218-05` | rate_limited | `SUCCESS`, 3 reintentos, códigos `429,429,429,200`; reconciliación `OK` |
| `S-20261218-04` | source_schema_change | `SUCCESS` en la extracción, `contrato_amount_tipo` en FAIL, lote bloqueado |
| `S-20261218-03` | hard_delete | `SUCCESS`; reconciliación `EXTRA_EN_LAGO` +3 (fuente 1384, lago 1387) |

- **La línea base sin IA acertó 6 de 6.** Para estas fallas, con la evidencia bien registrada, **una regla alcanza**. Hay que decirlo sin vueltas. Las reglas las escribí sabiendo las respuestas, y cada fuente nueva va a pedir reglas nuevas. Pero el número es este.
- **`lotes_pendientes()`** encontró 11 lotes: los 5 lotes `S` con falla, `INC-004` (la caída de la Fase 14), `INC-007` (el contrato de la Fase 15) y 4 lotes de la v1 que nunca tuvieron propuesta.
  - `rate_limited` **no** aparece, y está bien: la extracción terminó bien y los datos están completos. Es un aviso para ajustar el ritmo, no un incidente.
  - `INC-006` tampoco: su última reconciliación dio `OK`.

**El agente (`16b`, `gpt-oss-20b`, `temperature=0`). Fueron dos rondas.**

#### Ronda 1: la versión que escribí primero

| Configuración | Casos | Causa y acción correctas | Tokens promedio | Sin propuesta |
|---|---|---|---|---|
| Prueba chica, con refuerzo | 2 | 2 de 2 | 13.483 | 0 |
| **Sin refuerzo** de fuentes | 6 | **6 de 6** | 13.121 | 0 |
| **Con refuerzo** de fuentes (2 repeticiones) | 12 | **7 de 12** | 16.958 | **4** |
| Regresión v1 (3 casos) | 3 | 2 de 3 | 12.437 | 1 |

**El resultado sorprendió: el refuerzo en código, que en la v1 salvó la evaluación (de 1/28 a 29/29 en usar runbooks), acá la empeoró.** Así lo investigué:

1. **Separé las fallas por tipo.**
   - 4 de los 5 errores con refuerzo son `NO_PROPOSAL`: el agente **nunca llegó a proponer**.
   - Solo 1 fue un diagnóstico equivocado.
2. **Conté los pasos.** El bucle permite 10 llamadas al modelo.
   - `_faltantes()` avisaba **de a una herramienta por vez**: falta la extracción → otra vuelta → falta la reconciliación → otra vuelta → falta el runbook → otra vuelta.
   - Un caso llegó a 33 mil tokens y se cortó justo después de consultar lo último que le pedía el refuerzo.
3. **Encontré un segundo culpable en las trazas.** En **5 de las 23 investigaciones**, `gpt-oss` pidió herramientas con el nombre roto, por ejemplo `get_ingestion_history<|channel|>commentary`.
   - Es un pedazo del formato interno del modelo ("harmony") que se filtra en el nombre.
   - El bucle respondía "Herramienta desconocida" y el modelo repetía la llamada. Cada intento roto **gasta un paso**. En un caso hubo 5 seguidos y se acabaron los pasos.
   - **En la v1 ya había pasado y no lo vi.** Busqué `<|channel|>` en la evidencia vieja y aparece en las Fases 8 y 8b (por ejemplo `propose_fix<|channel|>commentary,propose_fix`), siempre seguido de la llamada bien escrita. Con menos herramientas y menos rechazos sobraban pasos, así que nunca hizo daño.

#### La corrección

- `_nombre_limpio()` corta el nombre en `<|`.
- `_faltantes()` arma **un solo** rechazo con todo lo que falta.

Los dos cambios están en la celda 7.

#### Ronda 2: la versión corregida

| Configuración | Casos | Causa y acción correctas | Tokens promedio | Sin propuesta | Con nombre roto |
|---|---|---|---|---|---|
| **Sin refuerzo**, repetición 1 | 6 | **6 de 6** | 12.726 | 0 | 1 (limpiado) |
| **Sin refuerzo**, repetición 2 | 6 | **5 de 6** | 11.710 | 0 | 0 |
| **Con refuerzo** | 6 | **5 de 6** | 16.686 | 0 | 0 |
| Regresión v1 (3 casos, con refuerzo) | 3 | **3 de 3** | 9.943 | 0 | 0 |

- **La corrección funcionó para lo que apuntaba:** pasó de 4 casos sin propuesta a **0**, y el único nombre roto se limpió sin gastar un paso.
- **Sumando las tres corridas sin refuerzo (18 investigaciones), acertó 17.** La regresión de la v1 dio 3 de 3.

**Los dos errores que quedan son de otro tipo, y conviene entenderlos:**
1. **Cambio de esquema → `QUARANTINE_BAD_ROWS`** (sin refuerzo, repetición 2). La causa estuvo bien (`source_schema_change`), pero la evidencia dice: *"Runbook RB-06 'Tipos de dato inválidos' recommends quarantining bad rows"*. La búsqueda por significado trajo el runbook de la v1 (un `N/A` en `amount`), que se parece mucho al de la v2 ("cambio de tipo"). Es un problema de **runbooks parecidos**, no de razonamiento.
2. **Borrado físico → `unknown`** (con refuerzo). El agente consultó con SQL `bronze_orders`, que es la tabla del camino **CSV** de la v1. Vio 0 filas para el lote y concluyó: "the transformation step that loads data into bronze did not execute". Las tablas de la v1 son un **distractor**: nada le dice que los lotes de fuentes no pasan por ahí.

**Conclusión:**
- **Refuerzo de fuentes apagado por defecto** (`exigir_fuentes=False`). Acierta igual (17/18 contra 5/6) y gasta ~4.500 tokens menos por investigación.
- **Un refuerzo no es gratis.** En la v1 resolvía un problema real: el modelo ignoraba la regla. Acá el modelo consultó la extracción **17 de 18 veces sin ayuda**, así que el refuerzo solo sumaba costo y riesgo. **Medí antes de forzar.**
- **La línea base sin IA también acierta 6/6.** Para estas seis fallas, con la evidencia bien registrada, el agente no le gana a la regla en precisión. Lo que aporta es otra cosa: explica la evidencia en palabras y no hay que escribirle una regla nueva por cada falla. Ese argumento queda para medirlo en la v3 con casos que **no** estén en las reglas (fallas combinadas).
- **Con `temperature=0` el resultado igual varía:** el mismo caso de cambio de esquema dio bien en una repetición y mal en la otra. Por eso la v3 evalúa con 3 repeticiones y reporta el rango.
- **Quedan para la v3 (Fase 22b), medidas con varias repeticiones:** diferenciar mejor RB-06 de RB-15, y aclararle al agente qué tablas son de qué camino.

---

*Fin de la v2. La v3 sigue en [`PASO_A_PASO_v3.md`](PASO_A_PASO_v3.md).*

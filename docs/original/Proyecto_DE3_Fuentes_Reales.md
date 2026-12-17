# Proyecto DE-3 — Extensión: de CSV a fuentes reales (API + base de datos externa)

**Este documento es la continuación de `Proyecto_DE3_Agente_Incidentes_v2.md`.** Hacé primero las fases 0 a 10 de aquella guía: necesitás el lakehouse, el pipeline con controles, el agente y la evaluación funcionando antes de cambiar las fuentes.

**Qué agrega:** reemplaza los CSV por **dos fuentes reales** —una base de datos PostgreSQL externa y una API REST propia, desplegada y consumible de verdad— y agrega las **fallas de integración** que solo existen cuando los datos vienen de un sistema y no de un archivo.

**Nivel:** Jr+ / mid
**Tiempo estimado:** 3 a 5 días, 2–3 horas por día
**Datos de plataforma verificados el:** 17/12/2026

> **Sobre el código de esta guía.** La base de datos, la API y el recolector se ejecutaron de verdad contra un PostgreSQL 16 real durante la escritura: se creó el esquema, se poblaron 300 clientes, 1200 pedidos y 3000 ítems, se corrió el mutador (incluidas las bajas físicas), se levantó la API y se probaron sus cinco modos de falla, y el recolector se ejecutó contra cada uno de ellos. Los resultados esperados que figuran en cada fase son los que dio esa corrida, no una estimación. Dos fallos reales aparecieron en esa prueba y están corregidos y explicados en el texto (las métricas que se perdían al fallar, y el registro del incidente que no se guardaba cuando todas las fuentes caían). Lo que **no** se pudo probar fuera de Databricks: el `MERGE` de Delta, Lakehouse Federation y la lectura por JDBC, porque dependen del entorno de Databricks.

---

## Índice

- **F1.** Por qué el CSV no alcanza (y qué cambia exactamente)
- **F2.** La decisión más importante: red saliente, Free Edition y trial
- **F3.** Arquitectura de la versión real
- **F4.** Herramientas: qué elegimos, por qué y alternativas
- **Fase 11:** la base de datos PostgreSQL externa (Neon)
- **Fase 12:** la API REST propia, con fallas que podés provocar
- **Fase 13:** ingesta desde Databricks (API y base de datos)
- **Fase 14:** ingesta incremental con watermark (el patrón más real de todos)
- **Fase 15:** las nuevas fallas de integración y el agente ampliado
- **Fase 16:** contrato de datos y reconciliación con la fuente
- **F17.** Qué decir en una entrevista
- **F18.** Costos, límites y limpieza
- **Anexo:** notebooks y archivos completos

---

# F1. Por qué el CSV no alcanza (y qué cambia exactamente)

Un archivo CSV en una carpeta es la fuente **más amable que existe**: está completo, quieto, es tuyo, no se cae, no tiene permisos, no cambia mientras lo leés y, si algo sale mal, lo volvés a leer igual. Ninguna de esas cinco cosas es verdad en una empresa.

Esta es la diferencia concreta, y es el contenido de esta extensión:

| Tema | Con CSV en un volumen | Con fuentes reales |
|---|---|---|
| **Disponibilidad** | El archivo está o no está | La API devuelve 500, se cae a mitad, tarda 30 s y corta por timeout |
| **Completitud** | El archivo trae todo | La API pagina: si no seguís todas las páginas, te llevás la mitad **sin error** |
| **Límites** | No hay | Rate limit: a la petición 60 te devuelve 429 y tenés que esperar y reintentar |
| **Autenticación** | No hay | Token que vence, clave rotada, 401 a mitad de la carga |
| **Estado** | Quieto | La tabla cambia mientras la leés: filas nuevas, actualizadas y **borradas** |
| **Qué traer** | Todo, siempre | Solo lo nuevo desde la última corrida (**ingesta incremental**) |
| **Reintentos** | Inofensivos | Un reintento sin cuidado **duplica datos** |
| **Tipos** | Todo es texto | La base tiene tipos: un `numeric` que pasa a `varchar` rompe el pipeline |
| **Tiempo** | Una fecha | Marcas de tiempo con zona horaria, relojes desfasados, datos que llegan tarde |
| **Secretos** | No hay | Usuario, contraseña y token que **nunca** van escritos en el notebook |

**Lo que suma a tu perfil:** las ofertas de Data Engineer piden "ingesta desde APIs y bases de datos", "ingesta incremental/CDC", "manejo de errores y reintentos" y "gestión de credenciales". Con CSV no podés demostrar ninguna de las cuatro. Con esta extensión, las cuatro quedan en tu repositorio, y además tu agente de incidentes tiene **fallas mucho más interesantes** que diagnosticar.

**Lo que NO cambia:** las capas Bronze/Silver/Gold, las tablas `ops_*`, el agente, la aprobación humana y la evaluación siguen igual. Esta extensión cambia **solo la primera milla**: de dónde salen los datos. Eso es a propósito: así ves que una buena arquitectura aguanta un cambio de fuente.

---

# F2. La decisión más importante: red saliente, Free Edition y trial

**Leé esto antes de crear nada.** Es la restricción que define cómo vas a trabajar.

Databricks **Free Edition** restringe el **acceso a internet saliente** a una lista de dominios de confianza. Tu base de datos en Neon y tu API en un hosting gratuito **no están en esa lista**. Consecuencia directa:

> En Free Edition, lo más probable es que un notebook **no pueda conectarse a tu Postgres externo ni a tu API**. La conexión va a fallar con un timeout o un error de DNS, y **no es un error de tu código**.

No lo des por sentado sin probarlo: la documentación indica que **verificar tu identidad con LinkedIn** puede habilitar, entre otras cosas, acceso saliente a internet. Si tu cuenta lo ofrece y lo hacés, probá la conexión. Pero **diseñá para que el proyecto funcione igual si no se habilita.**

### Las cuatro opciones, con su veredicto

| Opción | Qué es | Funciona en Free Edition | Cuándo usarla |
|---|---|---|---|
| **A. Fuente real + trial de 14 días** | Postgres y API de verdad, ingeridos desde Azure Databricks | No (usa el trial) | **La demo que grabás.** Es la versión más vendible |
| **B. Fuente real + puente** | La fuente es real; un proceso fuera de Databricks (tu PC, o GitHub Actions) lee la API/base y deja los datos en el volumen | Sí | **Construir y probar sin gastar el trial.** Arquitectura honesta y explicable |
| **C. Fuente "real" dentro de Databricks** | Las tablas de la fuente viven en Databricks y el pipeline las lee por JDBC/consulta, no por archivo | Sí | Practicar ingesta incremental y CDC sin depender de la red |
| **D. Solo CSV** | La guía original | Sí | El punto de partida |

### El plan que recomiendo (y por qué)

1. **Construí con la opción B.** La API y la base son reales (las creás, las desplegás, las rompés a propósito), pero quien las consume durante el desarrollo es un script que corre **fuera** de Databricks y deja los datos crudos en el volumen `landing`. Así aprendés todo lo difícil (paginación, reintentos, 429, watermark, secretos) sin gastar el trial y sin chocar con la restricción de red.
2. **Grabá con la opción A.** Cuando todo funcione, activá el trial, creá la conexión de Unity Catalog a Postgres y a la API, y mostrá la ingesta **desde adentro** de Databricks. Son dos horas de trabajo si ya tenés el resto.
3. **Decilo en el README.** "El pipeline soporta dos modos de ingesta: directa (Databricks → fuente) y por puente (un recolector externo deja los datos crudos en el lago). El segundo existe porque Free Edition restringe la salida a internet." Eso no es una excusa: **es una decisión de arquitectura bien explicada**, y es exactamente lo que un entrevistador quiere escuchar.

### Diferencias que importan para esta extensión

| | Free Edition | Trial de 14 días (en Azure) |
|---|---|---|
| Salida a internet | **Restringida** a dominios de confianza (la verificación con LinkedIn puede ampliarla) | Sin esa restricción |
| Conexión a Postgres externo (Lakehouse Federation) | Probablemente no (red) y además no tenés consola de cuenta; `CREATE CONNECTION` necesita permisos de metastore | Sí: sos admin de tu propio workspace |
| `http_request()` para llamar APIs desde SQL | Requiere red saliente y Databricks Runtime 16.2 o superior | Sí |
| Secretos de Databricks | Disponibles por CLI/API | Disponibles |
| Qué conviene | Opciones B y C | Opción A |

**Regla de oro de esta extensión:** si una celda que llama a la red falla con timeout, falta de DNS o "connection refused", **antes de tocar tu código verificá si es la restricción de red**. Probá la misma llamada desde tu PC: si ahí funciona, el problema es la red del workspace, no tu código.

---

# F3. Arquitectura de la versión real

```
          FUENTES REALES                           INGESTA                      LAKEHOUSE
 +-----------------------------+        +------------------------+      +---------------------+
 | PostgreSQL (Neon)           |        | MODO DIRECTO (trial):  |      |  bronze_orders      |
 |  - orders (con updated_at)  | <----- | Foreign catalog / JDBC | ---> |  bronze_customers   |
 |  - order_items              |        | + consulta incremental |      |  bronze_raw_api     |
 |  - customers (CDC)          |        +------------------------+      |        |            |
 |  Generador + mutador        |                                        |        v            |
 +-----------------------------+        +------------------------+      |  silver_* (DQ +    |
                                        | MODO PUENTE (free):    |      |   cuarentena)      |
 +-----------------------------+        | collector.py fuera de  | ---> |        |            |
 | API REST propia (FastAPI)   | <----- | Databricks ->          |      |        v            |
 |  GET /orders  (paginada)    |        | landing/raw/*.json     |      |  gold_daily_sales   |
 |  GET /customers             |        +------------------------+      +----------+----------+
 |  Fallas provocables:        |                                                   |
 |   500, 429, 401, timeout,   |        +------------------------+                 v
 |   página corta, duplicados  | -----> | ops_ingestion_runs     |      +---------------------+
 +-----------------------------+        | ops_source_watermarks  | ---> | AGENTE DE INCIDENTES|
                                        | ops_reconciliation     |      | (herramientas nuevas|
 +-----------------------------+        +------------------------+      |  de fuente) +       |
 | Secretos: .env local /      |                                        |  aprobación humana  |
 | Databricks Secrets          |                                        +---------------------+
 +-----------------------------+
```

**Lo nuevo respecto de la guía base**

| Pieza nueva | Para qué |
|---|---|
| `ops_ingestion_runs` | Una fila por intento de ingesta: fuente, páginas leídas, reintentos, código HTTP, filas traídas |
| `ops_source_watermarks` | Hasta qué momento ya trajiste cada fuente (la memoria de la ingesta incremental) |
| `ops_reconciliation` | Comparación "lo que dice la fuente" vs. "lo que tengo": la prueba de que no perdiste datos |
| `bronze_raw_api` | La respuesta cruda de la API, guardada tal cual (JSON) antes de interpretarla |
| 6 fallas de integración | HTTP 500, rate limit, token vencido, paginación incompleta, borrado en la fuente, cambio de tipo |

---

# F4. Herramientas: qué elegimos, por qué y alternativas

| Pieza | Elección | Por qué | Alternativas | Por qué no ahora |
|---|---|---|---|---|
| Base de datos externa | **PostgreSQL en Neon (plan free)** | Es la base más pedida en ofertas; el plan gratuito no pide tarjeta y la base duerme sola cuando no se usa | Supabase (también Postgres y free), Azure SQL con la oferta gratuita, MySQL | Supabase sirve igual: elegí una y seguí. Azure SQL consume tu oferta; guardala para un proyecto de SQL Server |
| API propia | **FastAPI (Python)** | Pocas líneas, documentación automática en `/docs`, y es lo que vas a ver en el trabajo | Flask, Express (Node), json-server | Flask sirve, pero FastAPI te da validación y la página de documentación gratis |
| Dónde desplegar la API | **Un hosting gratuito de contenedores/apps** (Render, Railway, Fly, Deta, Cloud Run) | Que la API tenga una URL pública es lo que la vuelve "real" | Solo local (`localhost`) | Local alcanza para desarrollar, pero **ni Databricks ni nadie más puede llamarla**: no sirve para la demo |
| Cliente HTTP | **`requests` con reintentos y backoff** | Es el estándar; escribir los reintentos a mano te enseña el patrón | `httpx`, `urllib3.Retry` | `httpx` es excelente (async); acá el foco es entender el reintento, no la concurrencia |
| Lectura de Postgres desde Databricks | **Lakehouse Federation** (`CREATE CONNECTION` + `CREATE FOREIGN CATALOG`), y **JDBC** como alternativa | La federación te deja consultar la base como si fuera otro catálogo, con permisos de Unity Catalog | `spark.read.format("jdbc")`, Lakeflow Connect, Debezium | JDBC es más manual pero funciona en más lados: la guía muestra los dos. Lakeflow Connect es gestionado pero no está en Free Edition |
| Llamar la API desde Databricks | **Python con `requests`** en el notebook; **`http_request()`** en SQL como alternativa | Python te da control del reintento y la paginación | `http_request()` (requiere DBR 16.2+ y una conexión HTTP de Unity Catalog) | La documentación advierte que usar `http_request` sobre muchas filas puede provocar throttling: no es para ingesta masiva |
| Secretos | **`.env` local (fuera de Git) + Databricks Secrets** | Nunca escribir una credencial en un notebook es un requisito de cualquier empresa | Variables de entorno sueltas, Azure Key Vault | Key Vault es lo correcto en producción; mencionalo como "próximo paso" |
| Formato crudo de la API | **JSON tal cual, en el volumen** | Si la API cambia, tenés la respuesta original para reprocesar | Parsear directo a tabla | Parsear directo pierde la evidencia: cuando algo no cuadra, no podés probar qué devolvió la fuente |

---

# Fase 11 — La base de datos PostgreSQL externa

**Objetivo:** tener una base de datos de verdad, con tablas relacionadas, marcas de tiempo de actualización y un proceso que la **modifica** (altas, cambios y borrados), como pasaría en una empresa.

**Por qué:** un archivo es una foto; una base de datos es una película. Todo lo difícil de la ingeniería de datos (¿qué cambió?, ¿desde cuándo?, ¿qué se borró?) aparece recién cuando la fuente se mueve.

### 11.1 Crear la base (paso a paso)

1. Entrá a la página de Neon y creá una cuenta gratuita (podés usar tu cuenta de GitHub).
2. Creá un proyecto; se crea una base de datos por defecto. Anotá la **región** (elegí la más cercana).
3. Buscá la cadena de conexión (**Connection string**). Tiene esta forma:
   `postgresql://USUARIO:CONTRASEÑA@HOST/BASE?sslmode=require`
4. **No la pegues en ningún notebook ni archivo que vaya a Git.** Guardala como se explica abajo.

**Importante:** la base del plan gratuito **se suspende sola** cuando no la usás, y la primera consulta después de dormir puede tardar unos segundos. Eso no es un error: es "cold start", y es un comportamiento real que conviene que tu pipeline tolere (por eso los reintentos).

### 11.2 Guardar la credencial como corresponde

En tu PC, en la carpeta del proyecto, creá un archivo `.env`:

```text
PGURL=postgresql://USUARIO:CONTRASEÑA@HOST/BASE?sslmode=require
API_TOKEN=inventa-un-token-largo-y-aleatorio
API_BASE=https://PEGA_ACA_LA_URL_DE_TU_API
```

Y en la **misma carpeta**, un archivo `.gitignore` con:

```text
.env
__pycache__/
*.pyc
```

**Por qué:** `.gitignore` le dice a Git qué archivos **no** debe subir nunca. Si subís una credencial a GitHub, aunque borres el archivo después, **queda en el historial** y hay que rotarla. Si te pasa: entrá a Neon, cambiá la contraseña del rol, y listo.

**Para Databricks (cuando uses el modo directo):** las credenciales van en **Databricks Secrets**, no en el notebook. Con la CLI de Databricks instalada y configurada:

```bash
databricks secrets create-scope andes
databricks secrets put-secret andes pgurl
databricks secrets put-secret andes api_token
```

Y en un notebook se leen así (nunca se imprimen):

```python
pg_url = dbutils.secrets.get("andes", "pgurl")
```

Databricks oculta el valor si intentás imprimirlo, pero igual: **no lo imprimas**.

### 11.3 El esquema de la fuente

Tres tablas relacionadas, como en cualquier sistema transaccional:

| Tabla | Qué guarda | Columnas clave |
|---|---|---|
| `customers` | Clientes | `customer_id` (PK), `email`, `city`, `updated_at`, `is_deleted` |
| `orders` | Cabecera de pedido | `order_id` (PK), `customer_id` (FK), `store_id`, `order_ts`, `status`, `amount`, `updated_at` |
| `order_items` | Líneas del pedido | `item_id` (PK), `order_id` (FK), `sku`, `qty`, `unit_price` |

**Las tres decisiones de diseño que importan (y que te van a preguntar):**

1. **`updated_at` en cada tabla.** Es la columna que hace posible la ingesta incremental: "traeme lo que cambió después de la última vez". Sin ella, tenés que traer todo siempre.
2. **`is_deleted` en vez de borrar de verdad (borrado lógico).** Si una fila se borra físicamente, tu ingesta incremental **nunca se entera**: el dato queda para siempre en tu lago. Marcarla es lo que permite propagar la baja. En la fase 15 vas a provocar los dos casos a propósito.
3. **`order_ts` con zona horaria.** La hora del evento y la hora de la actualización son cosas distintas; mezclarlas es uno de los errores más comunes y más difíciles de encontrar.

### 11.4 El archivo `source_db.py` (crear las tablas y poblarlas)

Este archivo corre en **tu PC** (no en Databricks). Creá una carpeta `fuente/` en el proyecto y guardalo ahí.

Primero instalá lo necesario, en una terminal, dentro de la carpeta del proyecto:

```bash
pip install psycopg[binary] python-dotenv requests fastapi uvicorn
```

**Qué instala cada cosa:** `psycopg` habla con Postgres; `python-dotenv` lee el archivo `.env`; `requests` hace llamadas HTTP; `fastapi` y `uvicorn` son para la API de la fase 12.

#### `fuente/source_db.py` — parte 1: conexión y esquema

```python
"""Crea el esquema de la fuente y lo puebla. Se ejecuta en tu PC, no en Databricks."""
import os
import random
import datetime as dt

import psycopg
from dotenv import load_dotenv

load_dotenv()
PGURL = os.environ["PGURL"]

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


def conectar():
    """Abre la conexión. autocommit=True: cada sentencia se confirma sola."""
    return psycopg.connect(PGURL, autocommit=True)


def crear_esquema():
    with conectar() as con:
        con.execute(DDL)
    print("Esquema creado o ya existente.")
```

**Cómo leerlo**

- `load_dotenv()` lee el archivo `.env` y pone sus valores en las variables de entorno. `os.environ["PGURL"]` las recupera; si falta, **falla al arrancar** (mejor que fallar a la mitad).
- `TIMESTAMPTZ` es una marca de tiempo **con zona horaria**: lo correcto para eventos.
- `NUMERIC(12,2)` es un decimal exacto de 12 dígitos con 2 decimales: para dinero **nunca** se usa `float` (los errores de redondeo se acumulan).
- `REFERENCES customers(customer_id)` es una **clave foránea**: la base impide crear un pedido de un cliente que no existe. Es el tipo de regla que un CSV no puede garantizar.
- `CREATE INDEX ... ON orders(updated_at)`: un índice sobre la columna por la que vas a filtrar en cada ingesta incremental. **Sin él, cada corrida recorre la tabla entera.** Esto es optimización real, y es una buena respuesta en entrevista.
- `with conectar() as con:` cierra la conexión sola al terminar, aunque haya error.

#### `fuente/source_db.py` — parte 2: poblar con datos iniciales

```python
STORES = [f"S{n:02d}" for n in range(1, 9)]
CITIES = ["La Matanza", "Córdoba", "Rosario", "Mendoza", "La Plata", "Salta"]
SKUS = [f"SKU-{n:04d}" for n in range(1, 60)]
STATUSES = ["created", "paid", "shipped", "delivered", "cancelled"]


def poblar(n_customers=300, n_orders=1200, dias=14, seed=7):
    """Carga datos iniciales repartidos en los últimos `dias` días."""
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
    print(f"Poblado: {len(clientes)} clientes, {len(pedidos)} pedidos, {len(items)} ítems.")
```

**Cómo leerlo**

- `dt.datetime.now(dt.timezone.utc)`: la hora actual **en UTC, consciente de la zona**. Usar `datetime.now()` a secas (sin zona) es una fuente clásica de errores de un día entero.
- `ahora - dt.timedelta(days=rnd.uniform(0, dias))`: reparte los pedidos al azar en los últimos 14 días, para que la ingesta incremental tenga de dónde elegir.
- `executemany(sql, lista)`: inserta muchas filas en una sola llamada, **mucho** más rápido que una por una.
- `%s` son marcadores de parámetro: la credencial de que no estás pegando valores dentro del SQL (lo mismo que `:b` en Spark). Esto evita inyección de SQL.
- `ON CONFLICT (order_id) DO NOTHING`: si la fila ya existe, no hace nada en vez de fallar. **Esto hace que `poblar()` sea idempotente**: lo podés correr dos veces sin romper nada ni duplicar.

#### `fuente/source_db.py` — parte 3: el mutador (lo que hace "viva" a la fuente)

```python
def mutar(altas=40, cambios=30, bajas_logicas=5, bajas_fisicas=0, seed=None):
    """Simula la actividad de un día: altas, modificaciones y bajas.
    - bajas_logicas: marca is_deleted = TRUE (la ingesta incremental SÍ se entera).
    - bajas_fisicas: DELETE de verdad (la ingesta incremental NO se entera: falla a propósito).
    """
    rnd = random.Random(seed)
    ahora = dt.datetime.now(dt.timezone.utc)
    with conectar() as con:
        maximo = con.execute("SELECT count(*) FROM orders").fetchone()[0]

        nuevos = []
        for n in range(maximo + 1, maximo + 1 + altas):
            oid = f"O{n:06d}"
            nuevos.append((oid, f"C{rnd.randint(1, 300):05d}", rnd.choice(STORES),
                           ahora, "created", round(rnd.uniform(5, 400), 2), ahora))
        con.cursor().executemany(
            "INSERT INTO orders (order_id, customer_id, store_id, order_ts, status, amount, updated_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (order_id) DO NOTHING", nuevos)

        con.execute(
            "UPDATE orders SET status = 'paid', updated_at = now() "
            "WHERE order_id IN (SELECT order_id FROM orders WHERE status = 'created' "
            "ORDER BY random() LIMIT %s)", (cambios,))

        con.execute(
            "UPDATE orders SET is_deleted = TRUE, updated_at = now() "
            "WHERE order_id IN (SELECT order_id FROM orders WHERE is_deleted = FALSE "
            "ORDER BY random() LIMIT %s)", (bajas_logicas,))

        if bajas_fisicas:
            borrados = con.execute(
                "SELECT order_id FROM orders ORDER BY random() LIMIT %s", (bajas_fisicas,)).fetchall()
            ids = [b[0] for b in borrados]
            con.cursor().executemany("DELETE FROM order_items WHERE order_id = %s", [(i,) for i in ids])
            con.cursor().executemany("DELETE FROM orders WHERE order_id = %s", [(i,) for i in ids])
            print("BAJAS FÍSICAS (invisibles para la ingesta incremental):", ids)

    print(f"Mutación: +{altas} altas, ~{cambios} cambios, {bajas_logicas} bajas lógicas, "
          f"{bajas_fisicas} bajas físicas.")


if __name__ == "__main__":
    import sys
    crear_esquema()
    if "--mutar" in sys.argv:
        mutar(bajas_fisicas=3 if "--borrar" in sys.argv else 0)
    else:
        poblar()
```

**Qué hace:** `mutar()` es el corazón del realismo. Cada vez que la ejecutás, la fuente cambia como cambiaría de un día para el otro.

**Cómo leerlo**

- **Altas:** cuenta cuántos pedidos hay y crea los siguientes, con `updated_at = ahora`.
- **Cambios:** pasa pedidos de `created` a `paid` **y actualiza `updated_at`**. Si te olvidás de actualizar esa columna, tu ingesta incremental **no ve el cambio**: es un error real y silencioso.
- **Bajas lógicas:** marca `is_deleted = TRUE` y toca `updated_at`. La ingesta las ve como un cambio normal.
- **Bajas físicas:** `DELETE` de verdad. **La ingesta incremental no tiene forma de enterarse**, porque no hay ninguna fila con `updated_at` nuevo que lo indique. Esta es una de las fallas que tu agente va a tener que diagnosticar (fase 15), y una de las razones por las que existe la reconciliación (fase 16).
- `ORDER BY random() LIMIT n`: elige filas al azar. En una tabla enorme sería lento, pero para 1200 filas está bien.
- `if __name__ == "__main__":` significa "ejecutá esto solo si corro el archivo directamente". Permite importarlo sin que se ejecute nada.

### 11.5 Ejecutarlo

```bash
cd fuente
python source_db.py              # crea el esquema y carga los datos iniciales
python source_db.py --mutar      # simula un día de actividad
python source_db.py --mutar --borrar   # un día con 3 bajas FÍSICAS (falla a propósito)
```

### Resultado esperado

- La primera corrida imprime `Poblado: 300 clientes, 1200 pedidos, ~3000 ítems.`
- En la consola de Neon (pestaña **SQL Editor** o **Tables**) ves las tres tablas con datos.
- `python source_db.py --mutar` imprime la línea de mutación. Verificalo:

```sql
SELECT count(*) AS total,
       count(*) FILTER (WHERE is_deleted) AS borrados,
       max(updated_at) AS ultimo_cambio
FROM orders;
```

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| `KeyError: 'PGURL'` | No existe `.env` o está en otra carpeta | Debe estar en la carpeta desde donde ejecutás, o indicá la ruta en `load_dotenv("../.env")` |
| `connection timeout` / `could not translate host name` | Sin conexión, URL mal copiada, o la base está dormida | Copiá la cadena de nuevo desde Neon; reintentá (el primer intento despierta la base) |
| `SSL connection required` | Falta `?sslmode=require` | Agregalo al final de la URL |
| `ModuleNotFoundError: psycopg` | No instalaste la librería | `pip install psycopg[binary]` (con los corchetes) |
| `violates foreign key constraint` | Un pedido apunta a un cliente que no existe | Ejecutá `poblar()` antes que `mutar()` |
| Todo anda pero la tabla está vacía | Te conectaste a otra base del proyecto | Verificá el nombre de la base al final de la URL |

**Qué aprendiste:** modelar una fuente transaccional, `TIMESTAMPTZ` y `NUMERIC` para dinero, claves foráneas, índices para la ingesta incremental, borrado lógico vs. físico, inserciones idempotentes con `ON CONFLICT` y gestión de credenciales con `.env` y `.gitignore`.

---

# Fase 12 — La API REST propia, con fallas que podés provocar

**Objetivo:** publicar una API que sirva los datos de esa base, con **paginación, autenticación y modos de falla que vos activás cuando querés**.

**Por qué:** es la pieza que convierte el proyecto en algo real. Además, una API **que falla a propósito** es un laboratorio perfecto: podés reproducir un 429 o un token vencido cuantas veces quieras, algo imposible con una API de terceros.

### 12.1 Qué expone la API

| Ruta | Qué devuelve | Detalles |
|---|---|---|
| `GET /health` | Estado del servicio | Sin autenticación: sirve para monitoreo |
| `GET /orders` | Pedidos paginados | Parámetros: `updated_since`, `page`, `page_size`. Requiere token |
| `GET /customers` | Clientes paginados | Igual que el anterior |
| `GET /counts` | Totales de la fuente | Para la reconciliación de la fase 16 |
| `POST /admin/chaos` | **Activa una falla** | Protegido con el token de administración |

### 12.2 El archivo `fuente/api.py`

#### Parte 1: arranque, autenticación y utilidades

```python
"""API REST de la fuente AndesRetail. Sirve los datos de Postgres con paginación,
autenticación y modos de falla activables para practicar ingesta robusta."""
import os
import time
import datetime as dt

import psycopg
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from psycopg.rows import dict_row

load_dotenv()
PGURL = os.environ["PGURL"]
API_TOKEN = os.environ["API_TOKEN"]
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", API_TOKEN + "-admin")

app = FastAPI(title="AndesRetail Source API", version="1.0")

# Estado del "caos": qué falla está activa y cuántas veces más debe fallar.
CHAOS = {"mode": "off", "remaining": 0}
CONTADOR = {"requests": 0}


def db():
    """Abre una conexión que devuelve filas como diccionarios."""
    return psycopg.connect(PGURL, row_factory=dict_row)


def auth(authorization: str = Header(default="")):
    """Valida el encabezado Authorization: Bearer <token>."""
    if CHAOS["mode"] == "expired_token" and CHAOS["remaining"] > 0:
        CHAOS["remaining"] -= 1
        raise HTTPException(status_code=401, detail="Token expired")
    if authorization != f"Bearer {API_TOKEN}":
        raise HTTPException(status_code=401, detail="Invalid or missing token")
    return True


def aplicar_caos():
    """Se llama al principio de cada ruta de datos: decide si esta petición falla."""
    CONTADOR["requests"] += 1
    modo = CHAOS["mode"]
    if CHAOS["remaining"] <= 0 or modo in ("off", "expired_token", "short_page"):
        return
    CHAOS["remaining"] -= 1
    if modo == "server_error":
        raise HTTPException(status_code=500, detail="Internal server error")
    if modo == "rate_limit":
        raise HTTPException(status_code=429, detail="Too many requests",
                            headers={"Retry-After": "2"})
    if modo == "timeout":
        time.sleep(30)          # más que cualquier timeout razonable del cliente
```

**Cómo leerlo**

- `FastAPI(title=..., version=...)`: crea la aplicación. Con esto ya tenés documentación automática en `/docs`.
- `CHAOS` es un diccionario en memoria con la falla activa y **cuántas peticiones más** debe fallar. Que sea finito es clave: así podés probar que tu cliente **se recupera** tras N fallas.
- `Header(default="")`: FastAPI lee el encabezado HTTP `Authorization` y lo pasa como argumento.
- `auth(...)`: compara con `Bearer <token>`. Si no coincide, lanza **401**. El modo `expired_token` fuerza ese 401 aunque el token sea correcto, para que puedas practicar el caso.
- `HTTPException(status_code=429, ..., headers={"Retry-After": "2"})`: así se comporta una API real cuando la saturás: te dice **cuántos segundos esperar**. Tu cliente debería respetarlo (lo hace, en la fase 13).
- `dict_row`: hace que cada fila venga como diccionario (`{"order_id": "O000001", ...}`), listo para convertir a JSON.
- `time.sleep(30)` simula un servicio colgado: no devuelve error, simplemente **no contesta**. Para el cliente es un timeout, que es distinto de un error y se maneja distinto.

#### Parte 2: las rutas de datos

```python
@app.get("/health")
def health():
    """Sin autenticación: comprobación de vida."""
    return {"status": "ok", "chaos": CHAOS["mode"], "served_requests": CONTADOR["requests"]}


@app.get("/orders")
def get_orders(
    updated_since: str = Query(default="1970-01-01T00:00:00Z",
                               description="Devuelve filas con updated_at posterior a este valor (ISO 8601)"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=200, ge=1, le=1000),
    _: bool = Depends(auth),
):
    aplicar_caos()
    try:
        desde = dt.datetime.fromisoformat(updated_since.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(status_code=400, detail="updated_since debe ser ISO 8601")

    tamano = page_size
    if CHAOS["mode"] == "short_page" and CHAOS["remaining"] > 0:
        CHAOS["remaining"] -= 1
        tamano = max(1, page_size // 2)      # devuelve media página, pero dice que hay más

    with db() as con:
        total = con.execute(
            "SELECT count(*) AS n FROM orders WHERE updated_at > %s", (desde,)).fetchone()["n"]
        filas = con.execute(
            "SELECT order_id, customer_id, store_id, order_ts, status, amount, is_deleted, updated_at "
            "FROM orders WHERE updated_at > %s ORDER BY updated_at, order_id "
            "LIMIT %s OFFSET %s", (desde, tamano, (page - 1) * page_size)).fetchall()

    return {"page": page, "page_size": page_size, "total": total,
            "has_more": page * page_size < total,
            "data": [{k: (v.isoformat() if isinstance(v, dt.datetime) else
                          float(v) if hasattr(v, "quantize") else v)
                      for k, v in f.items()} for f in filas]}


@app.get("/customers")
def get_customers(
    updated_since: str = Query(default="1970-01-01T00:00:00Z"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=200, ge=1, le=1000),
    _: bool = Depends(auth),
):
    aplicar_caos()
    desde = dt.datetime.fromisoformat(updated_since.replace("Z", "+00:00"))
    with db() as con:
        total = con.execute(
            "SELECT count(*) AS n FROM customers WHERE updated_at > %s", (desde,)).fetchone()["n"]
        filas = con.execute(
            "SELECT customer_id, email, city, is_deleted, updated_at FROM customers "
            "WHERE updated_at > %s ORDER BY updated_at, customer_id LIMIT %s OFFSET %s",
            (desde, page_size, (page - 1) * page_size)).fetchall()
    return {"page": page, "page_size": page_size, "total": total,
            "has_more": page * page_size < total,
            "data": [{k: (v.isoformat() if isinstance(v, dt.datetime) else v)
                      for k, v in f.items()} for f in filas]}


@app.get("/counts")
def counts(_: bool = Depends(auth)):
    """Totales de la fuente, para reconciliar contra el lago (fase 16)."""
    with db() as con:
        r = con.execute(
            "SELECT count(*) AS orders_total, "
            "count(*) FILTER (WHERE is_deleted) AS orders_deleted, "
            "max(updated_at) AS max_updated_at FROM orders").fetchone()
    return {"orders_total": r["orders_total"], "orders_deleted": r["orders_deleted"],
            "max_updated_at": r["max_updated_at"].isoformat() if r["max_updated_at"] else None}


@app.post("/admin/chaos")
def set_chaos(mode: str, times: int = 1, x_admin_token: str = Header(default="")):
    """Activa un modo de falla durante las próximas `times` peticiones."""
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(status_code=403, detail="Forbidden")
    validos = ("off", "server_error", "rate_limit", "timeout", "expired_token", "short_page")
    if mode not in validos:
        raise HTTPException(status_code=400, detail=f"mode debe ser uno de {validos}")
    CHAOS.update({"mode": mode, "remaining": 0 if mode == "off" else times})
    return {"chaos": CHAOS}
```

**Cómo leerlo, por partes**

1. **Paginación.** `page` y `page_size` definen la "ventana"; `LIMIT %s OFFSET %s` la aplica en SQL. La respuesta incluye `total` y `has_more`: **el cliente tiene que seguir pidiendo mientras `has_more` sea verdadero.** Si no lo hace, se lleva solo la primera página y **no recibe ningún error**. Esa es la falla silenciosa más común en ingestas desde APIs.
2. **`ORDER BY updated_at, order_id`.** Ordenar es obligatorio al paginar: sin un orden estable, dos páginas pueden devolver la misma fila o saltarse otra. Se ordena por la columna del filtro **y** por la clave primaria para romper empates.
3. **`updated_since`.** El filtro incremental: "dame lo que cambió después de este momento". `replace("Z", "+00:00")` convierte el formato ISO con `Z` a algo que Python entiende.
4. **Conversión de tipos para JSON.** Las fechas se pasan a texto ISO (`isoformat()`) y los `NUMERIC` de Postgres (que llegan como `Decimal`) a número (`hasattr(v, "quantize")` detecta un `Decimal`). Sin esto, FastAPI no puede serializar la respuesta.
5. **`Depends(auth)`.** Le dice a FastAPI: "antes de ejecutar esta función, corré `auth`". Si `auth` lanza 401, la ruta ni se ejecuta. El parámetro se llama `_` porque no usamos su valor.
6. **`short_page`.** La falla más sutil: devuelve **menos filas de las que dice** `page_size`, pero mantiene `has_more`. Un cliente que corta cuando recibe "menos filas que el tamaño de página" (un atajo muy habitual) **pierde datos sin enterarse**.
7. **`/admin/chaos`.** Protegido con un token distinto (`X-Admin-Token`). Esto es a propósito: **nunca** se usa el mismo token para leer datos que para cambiar el comportamiento del servicio.

### 12.3 Probarla en tu PC

```bash
cd fuente
uvicorn api:app --reload --port 8000
```

En otra terminal (reemplazá el token por el de tu `.env`):

```bash
curl -s localhost:8000/health
curl -s -H "Authorization: Bearer TU_TOKEN" "localhost:8000/orders?page_size=2" | head -40
curl -s -H "Authorization: Bearer TU_TOKEN" localhost:8000/counts
curl -s localhost:8000/orders          # sin token: debe dar 401
```

Y activá una falla:

```bash
curl -s -X POST -H "X-Admin-Token: TU_TOKEN-admin" "localhost:8000/admin/chaos?mode=server_error&times=2"
curl -s -o /dev/null -w "%{http_code}\n" -H "Authorization: Bearer TU_TOKEN" localhost:8000/orders
```

### Resultado esperado

- `/health` responde `{"status":"ok","chaos":"off",...}`.
- `/orders?page_size=2` devuelve 2 filas, con `total` igual a la cantidad total y `has_more: true`.
- Sin token: `{"detail":"Invalid or missing token"}` con código **401**.
- Tras activar `server_error` con `times=2`: las dos peticiones siguientes devuelven **500** y la tercera vuelve a funcionar.
- En el navegador, `http://localhost:8000/docs` muestra la documentación automática con todas las rutas: **sacale una captura para el README**.

### 12.4 Desplegarla (para que tenga una URL pública)

Sin URL pública, la API solo existe en tu PC. Para el video y para el modo directo necesitás desplegarla. Los pasos generales, válidos para cualquier hosting de aplicaciones gratuito:

1. Creá en la carpeta `fuente/` un archivo `requirements.txt`:

```text
fastapi
uvicorn[standard]
psycopg[binary]
python-dotenv
```

2. Subí la carpeta a GitHub (recordá: **sin** el `.env`).
3. En el hosting, creá un servicio web apuntando a ese repositorio, con:
   - **Comando de arranque:** `uvicorn api:app --host 0.0.0.0 --port $PORT`
   - **Variables de entorno:** `PGURL`, `API_TOKEN` y `ADMIN_TOKEN`, cargadas en el panel del hosting (no en el código).
4. Cuando termine, probá `https://TU-URL/health` desde el navegador.
5. Guardá esa URL en tu `.env` como `API_BASE`.

**Advertencias honestas:** en los planes gratuitos el servicio **se duerme** y la primera petición puede tardar bastante (otro motivo para los reintentos). Si el hosting te pide tarjeta o no te convence, podés dejar la API solo local: todo el resto del proyecto funciona igual en modo puente, y lo aclarás en el README.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| `KeyError: 'API_TOKEN'` | Falta la variable en `.env` o en el panel del hosting | Agregala; en el hosting, redeploy después de agregarla |
| 401 aunque el token sea correcto | Falta el prefijo `Bearer ` o quedó activo el modo `expired_token` | El encabezado va como `Authorization: Bearer TOKEN`; desactivá con `mode=off` |
| 500 en todas las rutas de datos | La API no puede llegar a Postgres | Probá `python -c "import os,psycopg;psycopg.connect(os.environ['PGURL'])"` |
| `Object of type Decimal is not JSON serializable` | Falta la conversión de tipos | Es lo que hace la línea con `hasattr(v, "quantize")` |
| La API funciona local pero no desplegada | Faltan variables de entorno en el hosting | Cargalas en el panel y volvé a desplegar |
| `Address already in use` | Ya tenés un uvicorn corriendo | Cerralo o usá otro puerto (`--port 8001`) |

**Qué aprendiste:** construir y desplegar una API REST con paginación y autenticación por token, el significado de los códigos 401/429/500, `Retry-After`, por qué paginar exige ordenar, y la diferencia entre un error y un timeout.


---

# Fase 13 — Ingesta desde Databricks (API y base de datos)

**Objetivo:** traer los datos de las dos fuentes con un cliente que **aguanta que la fuente falle**: reintentos con espera creciente, respeto del `Retry-After`, paginación completa y verificación de que no faltó nada.

**Por qué:** esta es la diferencia entre "leí un archivo" y "ingerí de un sistema". Un cliente ingenuo pierde datos **sin dar error**, que es la peor forma de fallar.

### 13.1 Las cuatro reglas del cliente

1. **Reintentar solo lo que tiene sentido reintentar.** Un 500 o un timeout son temporales: reintentá. Un 401 (token inválido) o un 400 (petición mal formada) **no se arreglan reintentando**: fallá rápido y avisá.
2. **Esperar cada vez más (backoff exponencial).** 1 s, 2 s, 4 s, 8 s. Si todos los clientes reintentan de inmediato, terminan de tumbar el servicio que ya estaba sufriendo.
3. **Respetar `Retry-After`.** Si la API te dice cuántos segundos esperar, esperá eso. Ignorarlo es la forma más rápida de que te bloqueen.
4. **No creerle al atajo de la última página.** Hay que seguir mientras `has_more` sea verdadero y **comparar el total recibido contra el `total` que informa la fuente**. Si no coinciden, el lote está incompleto y hay que marcarlo, no cargarlo como si nada.

### 13.2 El archivo `fuente/collector.py`

Corre **fuera** de Databricks (tu PC o GitHub Actions) en el modo puente, y el mismo código funciona dentro de un notebook en el modo directo.

#### Parte 1: el cliente HTTP robusto

```python
"""Recolector: trae datos de la API de la fuente con reintentos, backoff y paginación
completa, y deja el JSON crudo en disco (o en el volumen de Databricks)."""
import datetime as dt
import json
import os
import time

import requests
from dotenv import load_dotenv

load_dotenv()
API_BASE = os.environ["API_BASE"].rstrip("/")
API_TOKEN = os.environ["API_TOKEN"]

REINTENTABLES = {429, 500, 502, 503, 504}
MAX_INTENTOS = 5
TIMEOUT_S = 15


class ErrorDeIngesta(Exception):
    """Error de ingesta que transporta las métricas de lo que pasó.
    Sin esto, al fallar perderíamos los reintentos y el código HTTP: justo la evidencia
    que el agente de incidentes necesita para diagnosticar."""

    def __init__(self, mensaje, metricas=None):
        super().__init__(mensaje)
        self.metricas = metricas or {}


class IngestaIncompleta(ErrorDeIngesta):
    """La fuente respondió bien pero faltaron filas: no se debe cargar como válido."""


class FuenteCaida(ErrorDeIngesta):
    """La fuente no respondió después de todos los reintentos."""


def pedir(ruta, params, sesion, metricas):
    """Una petición con reintentos. Devuelve el JSON o lanza una excepción."""
    espera = 1.0
    for intento in range(1, MAX_INTENTOS + 1):
        try:
            r = sesion.get(f"{API_BASE}{ruta}", params=params,
                           headers={"Authorization": f"Bearer {API_TOKEN}"},
                           timeout=TIMEOUT_S)
        except requests.Timeout:
            metricas["timeouts"] += 1
            metricas["ultimo_error"] = f"timeout tras {TIMEOUT_S}s"
            if intento == MAX_INTENTOS:
                raise FuenteCaida(f"timeout en {ruta} tras {MAX_INTENTOS} intentos", metricas)
            time.sleep(espera); espera *= 2; metricas["reintentos"] += 1
            continue
        except requests.ConnectionError as e:
            metricas["ultimo_error"] = f"conexión: {str(e)[:200]}"
            if intento == MAX_INTENTOS:
                raise FuenteCaida(f"sin conexión con {API_BASE}: {str(e)[:200]}", metricas)
            time.sleep(espera); espera *= 2; metricas["reintentos"] += 1
            continue

        metricas["http_status"] = r.status_code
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

**Cómo leerlo, línea por línea**

- `REINTENTABLES = {429, 500, 502, 503, 504}`: el criterio de la regla 1, escrito como dato y no enterrado en un `if`. Así se puede mostrar y discutir.
- `requests.Session()` (lo creamos en la parte 2): reutiliza la conexión TCP entre peticiones. Con cientos de páginas, la diferencia es grande.
- `timeout=TIMEOUT_S`: **el parámetro más importante de toda la función**. Sin él, `requests` puede quedarse esperando para siempre y tu job se cuelga sin error.
- `except requests.Timeout` y `except requests.ConnectionError`: son dos problemas distintos (no contestó / no se pudo ni conectar) y conviene distinguirlos en el registro: el agente los va a leer.
- `espera *= 2`: el backoff exponencial (1, 2, 4, 8…).
- `retry_after = r.headers.get("Retry-After")`: la regla 3. Si la API dice "esperá 2", esperamos 2 en lugar de nuestro cálculo.
- `raise FuenteCaida(...)` con el código y el principio del cuerpo de la respuesta: **esa es la evidencia** que después lee el agente. Un error sin contexto no sirve para diagnosticar.
- **Excepciones propias que transportan las métricas.** `IngestaIncompleta` y `FuenteCaida` heredan de `ErrorDeIngesta`, que guarda el diccionario `metricas` dentro del error (`e.metricas`). Esto parece un detalle y **no lo es**: la primera versión de este código perdía los reintentos y el código HTTP cuando fallaba, y entonces `ops_ingestion_runs` guardaba `http_status = null`. Sin ese dato, el agente **no puede distinguir un 401 de un 500**, que es exactamente lo que le vamos a pedir en la fase 15. Regla general: **cuando falla, el error tiene que llevar consigo la evidencia**, no solo el mensaje.
- `metricas`: un diccionario que se va llenando con lo que pasó (reintentos, timeouts, último estado HTTP). Se guarda en `ops_ingestion_runs` y es lo que el agente consulta.

#### Parte 2: paginación completa y verificación

```python
def traer_todo(ruta, updated_since, page_size=200, max_paginas=200):
    """Recorre TODAS las páginas. Devuelve (filas, métricas).
    Verifica que la cantidad recibida coincida con el total informado por la fuente."""
    metricas = {"paginas": 0, "reintentos": 0, "timeouts": 0, "http_status": None,
                "ultimo_error": None, "total_informado": None, "filas": 0}
    filas, pagina = [], 1
    with requests.Session() as sesion:
        while pagina <= max_paginas:
            cuerpo = pedir(ruta, {"updated_since": updated_since, "page": pagina,
                                  "page_size": page_size}, sesion, metricas)
            lote = cuerpo.get("data", [])
            filas.extend(lote)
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


def guardar_crudo(filas, metricas, destino_dir, fuente, batch_id):
    """Guarda la respuesta cruda como JSON, con su metadato de ingesta al lado."""
    os.makedirs(f"{destino_dir}/{batch_id}", exist_ok=True)
    ruta = f"{destino_dir}/{batch_id}/{fuente}.json"
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(filas, f, ensure_ascii=False)
    with open(f"{destino_dir}/{batch_id}/{fuente}_meta.json", "w", encoding="utf-8") as f:
        json.dump({"fuente": fuente, "batch_id": batch_id,
                   "extraido_en": dt.datetime.now(dt.timezone.utc).isoformat(),
                   **metricas}, f, ensure_ascii=False)
    return ruta
```

**Cómo leerlo**

- `while pagina <= max_paginas:` con un `else:` al final: en Python, el `else` de un `while` se ejecuta **solo si el bucle terminó sin `break`**. Acá eso significa "me quedé sin páginas permitidas": algo anda mal (¿la API devuelve `has_more` siempre verdadero?) y se lanza `IngestaIncompleta`. Es un **seguro contra bucles infinitos**, el equivalente del `max_steps` del agente.
- `filas.extend(lote)`: agrega todas las filas de la página a la lista acumulada.
- **La verificación clave:** `if total is not None and len(filas) != total`. Si la fuente informó 1277 filas y recibiste 1200, hay 77 que faltan: **lanzar error es lo correcto**, cargar sería mentir. Esto es exactamente lo que atrapa la falla `short_page`.
- `guardar_crudo`: escribe dos archivos: los datos tal cual llegaron **y** un archivo de metadatos con cómo salió la ingesta (páginas, reintentos, estado HTTP, hora de extracción). Cuando dentro de tres días algo no cuadre, ese metadato es tu prueba.
- `ensure_ascii=False` mantiene las tildes legibles; `dt.datetime.now(dt.timezone.utc)` guarda la hora en UTC.

#### Parte 3: el programa principal

```python
def run(destino_dir, updated_since="1970-01-01T00:00:00Z", batch_id=None):
    """Trae orders y customers y los deja en disco. Devuelve un resumen por fuente."""
    batch_id = batch_id or "B-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    # La carpeta se crea ANTES de pedir nada: el registro del fallo no puede depender del éxito.
    os.makedirs(f"{destino_dir}/{batch_id}", exist_ok=True)
    resumen = {}
    for fuente, ruta in (("orders", "/orders"), ("customers", "/customers")):
        inicio = time.time()
        estado, error = "SUCCESS", None
        try:
            filas, metricas = traer_todo(ruta, updated_since)
            guardar_crudo(filas, metricas, destino_dir, fuente, batch_id)
        except IngestaIncompleta as e:
            estado, error, metricas = "INCOMPLETE", str(e), e.metricas
        except FuenteCaida as e:
            estado, error, metricas = "SOURCE_DOWN", str(e), e.metricas
        resumen[fuente] = {"batch_id": batch_id, "estado": estado, "error": error,
                           "segundos": round(time.time() - inicio, 1), **metricas}
        print(f"{fuente:10s} {estado:12s} filas={metricas.get('filas', 0)} "
              f"paginas={metricas.get('paginas', 0)} reintentos={metricas.get('reintentos', 0)} "
              f"http={metricas.get('http_status')} "
              f"{'| ' + error if error else ''}")
    with open(f"{destino_dir}/{batch_id}/ingestion_runs.json", "w", encoding="utf-8") as f:
        json.dump(resumen, f, ensure_ascii=False, indent=2)
    return resumen


if __name__ == "__main__":
    import sys
    destino = sys.argv[1] if len(sys.argv) > 1 else "./landing_raw"
    desde = sys.argv[2] if len(sys.argv) > 2 else "1970-01-01T00:00:00Z"
    run(destino, desde)
```

**Cómo leerlo**

- Cada fuente se trae por separado y **un fallo en una no cancela la otra**: así es como funcionan los pipelines reales (cargas parciales con estado por fuente).
- Los tres estados posibles son los que después va a diagnosticar el agente:

| Estado | Qué pasó | Qué debería hacer el sistema |
|---|---|---|
| `SUCCESS` | Llegó todo y coincide con el total | Procesar |
| `INCOMPLETE` | La fuente respondió pero faltaron filas | **No cargar**; reintentar la extracción |
| `SOURCE_DOWN` | La fuente no respondió tras 5 intentos | **No cargar**; avisar y reintentar más tarde |

- `batch_id` con fecha y hora: identifica la corrida y, de paso, la carpeta donde quedan los archivos.
- `ingestion_runs.json`: el resumen de la corrida, que vas a cargar en `ops_ingestion_runs`.
- **`os.makedirs(...)` antes de pedir nada.** Otro detalle que parece menor y no lo es: en la primera versión la carpeta se creaba recién al guardar los datos, así que cuando **todas** las fuentes fallaban no había dónde escribir el resumen y el recolector moría con `FileNotFoundError`. Resultado: el incidente más grave (la fuente entera caída) era **el único que no quedaba registrado**. La regla general vale para cualquier pipeline: **el registro del fallo nunca puede depender de que algo haya salido bien.**

### 13.3 Probarlo (modo puente)

```bash
cd fuente
python collector.py ./landing_raw
ls -R landing_raw | head
```

Ahora probá que **aguanta las fallas**. Activá el caos y volvé a correrlo:

```bash
# 2 errores 500: el cliente debe reintentar y terminar bien
curl -s -X POST -H "X-Admin-Token: TU_TOKEN-admin" "$API_BASE/admin/chaos?mode=server_error&times=2"
python collector.py ./landing_raw

# Página corta: el cliente debe detectar que faltan filas
curl -s -X POST -H "X-Admin-Token: TU_TOKEN-admin" "$API_BASE/admin/chaos?mode=short_page&times=1"
python collector.py ./landing_raw

# Token vencido: NO debe reintentar, debe fallar rápido
curl -s -X POST -H "X-Admin-Token: TU_TOKEN-admin" "$API_BASE/admin/chaos?mode=expired_token&times=1"
python collector.py ./landing_raw

curl -s -X POST -H "X-Admin-Token: TU_TOKEN-admin" "$API_BASE/admin/chaos?mode=off"
```

### Resultado esperado

| Falla activada | Qué tiene que imprimir |
|---|---|
| Ninguna | `orders SUCCESS filas=1277 paginas=7 reintentos=0 http=200` (tu número de filas será otro) |
| `server_error` ×2 | `orders SUCCESS ... reintentos=2 http=200`: **se recuperó solo**. Tarda ~3 s de más (esperó 1 s y 2 s) |
| `server_error` ×10 | `orders SOURCE_DOWN ... reintentos=4 http=500 | HTTP 500 en /orders tras 5 intentos`, tras unos 30 s (esperas de 1+2+4+8+16). Son 5 intentos y 4 esperas entre ellos: por eso `reintentos=4` |
| `rate_limit` ×3 | `orders SUCCESS ... reintentos=3 http=200` y ~6 s de más: respetó los 2 s de `Retry-After` en cada una, en vez de su propio backoff |
| `expired_token` ×1 | `orders SOURCE_DOWN ... http=401 | HTTP 401 no reintentable...` **en menos de un segundo** |
| `short_page` ×1 | `orders INCOMPLETE ... | ...la fuente informó 1277 filas y recibí 1177 en 7 páginas` (faltan ~100: media página) |

**Las tres cosas que tenés que comprobar mirando los tiempos** (son la prueba de que el cliente está bien hecho, y van al README como captura):

1. Con `server_error ×2` **termina bien**: reintentó y se recuperó. Con `×10` se rinde tras 5 intentos y **no carga nada**.
2. Con `expired_token` falla **en menos de un segundo**. Si tardara 30 s, estaría reintentando un error que nunca se va a arreglar solo: eso es un cliente mal hecho.
3. Con `rate_limit` la espera total es de unos 6 s (3 × 2 s de `Retry-After`) y no los 1+2+4 s de su propio cálculo: **le hizo caso a la fuente**.

### 13.4 Cargar el JSON crudo a Bronze (notebook `11_ingest_api`)

Ahora el lado Databricks. En modo puente, los archivos JSON llegan al volumen (los subís desde la interfaz de **Catalog → Volumes → Upload**, o los deja GitHub Actions).

#### Celda 1 — Configuración

```text
%run ./00_config
```

#### Celda 2 — Leer el JSON crudo y guardarlo tal cual

```python
from pyspark.sql import functions as F

def ingest_api_raw(batch_id, fuente="orders"):
    """Lee el JSON crudo del volumen y lo guarda en bronze_raw_api sin interpretarlo."""
    ruta = f"{LANDING}/raw/{batch_id}/{fuente}.json"
    df = (spark.read.option("multiLine", True).json(ruta)
          .withColumn("batch_id", F.lit(batch_id))
          .withColumn("fuente", F.lit(fuente))
          .withColumn("ingested_at", F.current_timestamp()))
    if spark.catalog.tableExists("bronze_raw_api"):
        spark.sql(f"DELETE FROM bronze_raw_api WHERE batch_id = '{batch_id}' AND fuente = '{fuente}'")
    df.write.mode("append").option("mergeSchema", "true").saveAsTable("bronze_raw_api")
    return df.count()
```

**Cómo leerlo**

- `option("multiLine", True)`: el archivo es **un** array JSON que ocupa varias líneas. Sin esta opción, Spark espera un objeto JSON por línea (formato JSONL) y falla.
- `mergeSchema: true`: si la fuente agrega un campo nuevo, Delta amplía la tabla en vez de fallar. En **Bronze** eso es lo que querés: guardar primero, discutir después. En Silver, al contrario, un campo inesperado debe saltar como un control de calidad.
- El `DELETE` previo por `batch_id` y `fuente` mantiene la **idempotencia**, igual que en la guía base.

#### Celda 3 — Registrar cómo salió la ingesta

```python
import datetime as dt

def log_ingestion(batch_id, fuente, estado, filas, paginas, reintentos, http_status, error, segundos):
    schema = ("batch_id string, fuente string, estado string, filas long, paginas int, "
              "reintentos int, http_status int, error_message string, segundos double, "
              "registrado_en timestamp")
    row = [(batch_id, fuente, estado, filas, paginas, reintentos, http_status,
            (error or None), float(segundos), dt.datetime.utcnow())]
    spark.createDataFrame(row, schema).write.mode("append").saveAsTable("ops_ingestion_runs")


def cargar_resumen_ingesta(batch_id):
    """Lee ingestion_runs.json del recolector y lo registra en ops_ingestion_runs."""
    import json
    with open(f"{LANDING}/raw/{batch_id}/ingestion_runs.json") as f:
        resumen = json.load(f)
    spark.sql(f"DELETE FROM ops_ingestion_runs WHERE batch_id = '{batch_id}'") \
        if spark.catalog.tableExists("ops_ingestion_runs") else None
    for fuente, r in resumen.items():
        log_ingestion(batch_id, fuente, r["estado"], r.get("filas") or 0, r.get("paginas") or 0,
                      r.get("reintentos") or 0, r.get("http_status"), r.get("error"), r["segundos"])
    return resumen
```

**Para qué sirve:** `ops_ingestion_runs` es, para las fuentes, lo que `ops_pipeline_runs` es para el pipeline: **la materia prima del agente**. Sin esta tabla, el agente no puede responder "¿por qué faltan datos de ayer?" cuando la causa estuvo en la extracción y no en la transformación.

#### Celda 4 — Interpretar el JSON y armar Bronze de pedidos

```python
def bronze_orders_from_api(batch_id):
    """Convierte el JSON crudo en filas tipadas de bronze_orders_src."""
    raw = spark.table("bronze_raw_api").where(
        (F.col("batch_id") == F.lit(batch_id)) & (F.col("fuente") == F.lit("orders")))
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
        spark.sql(f"DELETE FROM bronze_orders_src WHERE batch_id = '{batch_id}'")
    df.write.mode("append").saveAsTable("bronze_orders_src")
    return df.count()
```

**Cómo leerlo**

- `F.to_timestamp("order_ts")`: convierte el texto ISO (`2026-12-03T10:31:30-03:00`) a marca de tiempo real. Si no lo convertís, cualquier comparación de fechas es comparación de texto y da resultados absurdos.
- `cast("decimal(12,2)")`: mantiene el dinero como decimal exacto, igual que en la fuente. **Nunca** `double` para importes.
- Se nombran las columnas una por una en vez de `select("*")`: así, si la fuente agrega o renombra un campo, lo notás acá (y no tres capas más abajo).

### 13.5 Leer Postgres directamente (modo directo, en el trial)

Dos caminos. Ambos necesitan red saliente.

**Camino A — Lakehouse Federation (el recomendado).** Crea un "catálogo externo" que refleja tu base: después la consultás como cualquier tabla de Databricks.

```sql
-- 1) La conexión (la contraseña sale de un secreto, nunca escrita acá)
CREATE CONNECTION IF NOT EXISTS andes_pg TYPE postgresql
OPTIONS (host 'TU_HOST', port '5432', user 'TU_USUARIO',
         password secret('andes', 'pgpassword'));

-- 2) El catálogo externo que refleja la base
CREATE FOREIGN CATALOG IF NOT EXISTS andes_src USING CONNECTION andes_pg
OPTIONS (database 'TU_BASE');

-- 3) Ya podés consultarla como si fuera local
SELECT count(*) FROM andes_src.public.orders;
```

**Qué hace cada paso:** la **conexión** guarda dónde está el servidor y cómo autenticarse (es un objeto de Unity Catalog, con permisos propios). El **catálogo externo** refleja las tablas de esa base para que aparezcan en el explorador. Las consultas se empujan a Postgres (filtros, proyecciones y límites) y solo vuelve el resultado.

**Requisitos reales:** necesitás permiso para crear conexiones en el metastore (sos admin de tu propio workspace en el trial, pero **no** en Free Edition, que ni siquiera tiene consola de cuenta) y conectividad de red desde el cómputo hacia tu base.

**Camino B — JDBC (funciona en más lados).**

```python
pg = dbutils.secrets.get("andes", "pgurl_jdbc")   # jdbc:postgresql://host:5432/base?user=...&password=...&sslmode=require

df = (spark.read.format("jdbc")
      .option("url", pg)
      .option("dbtable", "(SELECT * FROM orders WHERE updated_at > TIMESTAMP '2026-12-01') AS t")
      .option("driver", "org.postgresql.Driver")
      .option("fetchsize", "5000")
      .load())
```

**Cómo leerlo:** `dbtable` acepta una **subconsulta entre paréntesis con alias**: así el filtro se ejecuta **en Postgres** y viaja por la red solo lo necesario (esto se llama *pushdown*, y es la optimización que más se pregunta). `fetchsize` controla cuántas filas trae por viaje.

**Cuál elegir y por qué:** federación cuando podés crear conexiones (gobierno y permisos de Unity Catalog, más simple de usar); JDBC cuando no podés, o cuando necesitás control fino de la consulta y la paralelización.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| Timeout o DNS al llamar la API o la base **desde el notebook** | Restricción de red de Free Edition | Probá la misma llamada desde tu PC: si ahí anda, es la red del workspace. Usá el modo puente o el trial |
| `_corrupt_record` al leer el JSON | Falta `multiLine` o el archivo no es un array JSON | Agregá `option("multiLine", True)` y mirá el archivo con `head` |
| `AnalysisException: Path does not exist` | El JSON no está en el volumen | Subilo (Catalog → Volumes → Upload) o verificá el `batch_id` |
| `Delta schema mismatch` en `bronze_raw_api` | La fuente cambió de forma | Para Bronze, `mergeSchema: true` lo resuelve |
| Todas las fechas quedan nulas | El texto no es ISO o falta `to_timestamp` | Mirá un valor crudo con `SELECT updated_at FROM bronze_raw_api LIMIT 1` |
| `No suitable driver` con JDBC | Falta el driver de Postgres | En serverless suele venir; si no, instalá la librería en el cómputo |
| `password authentication failed` | La credencial del secreto está mal | Recreá el secreto; **nunca** lo imprimas para "verificar" |

**Qué aprendiste:** reintentos con backoff y `Retry-After`, errores reintentables vs. definitivos, paginación completa con verificación de totales, guardar la respuesta cruda como evidencia, pushdown con JDBC y conexiones gobernadas con Lakehouse Federation.

---

# Fase 14 — Ingesta incremental con watermark

**Objetivo:** traer **solo lo que cambió** desde la última corrida, y que un reintento no duplique ni pierda nada.

**Por qué:** es *la* habilidad que separa a un Jr de un Jr+. Traer todo siempre funciona con 1.277 filas y es inviable con 50 millones. Además, hacerlo mal es peor que no hacerlo: perdés datos en silencio.

### 14.1 Cómo funciona, en cuatro ideas

1. **El watermark** (marca de agua) es "hasta qué momento ya traje". Se guarda en `ops_source_watermarks`.
2. En cada corrida pedís `updated_since = watermark` y, al terminar bien, **avanzás el watermark** al mayor `updated_at` que trajiste.
3. **El watermark avanza solo si la carga terminó bien.** Si falla, se queda donde estaba y la próxima corrida vuelve a pedir lo mismo. Esto se llama **reproceso seguro**.
4. Como pedís `updated_at > watermark` y la hora puede empatar, **vas a traer filas repetidas a propósito**. Por eso Silver hace `MERGE` por clave primaria en vez de `append`: así, repetir una fila la actualiza en lugar de duplicarla. A esto se le llama **upsert**, y es lo que hace la ingesta **idempotente**.

**El margen de seguridad (lookback).** Los relojes no están perfectamente sincronizados y una transacción puede confirmarse unos segundos después de su `updated_at`. Para no perder esas filas, se pide desde `watermark - unos minutos`. Trae algunos repetidos (el `MERGE` los absorbe) a cambio de no perder nada. **En entrevista, esta es una respuesta de nivel alto.**

### 14.2 Notebook `12_incremental`

#### Celdas 1 y 2 — Configuración e ingesta (cada `%run` en su celda)

```text
%run ./00_config
```

```text
%run ./11_ingest_api
```

#### Celda 3 — La tabla de watermarks

```python
spark.sql("""CREATE TABLE IF NOT EXISTS ops_source_watermarks (
    fuente STRING, watermark TIMESTAMP, batch_id STRING, actualizado_en TIMESTAMP)""")
spark.sql("""CREATE TABLE IF NOT EXISTS ops_reconciliation (
    batch_id STRING, fuente STRING, total_fuente BIGINT, total_lago BIGINT,
    diferencia BIGINT, estado STRING, detalle STRING, verificado_en TIMESTAMP)""")

LOOKBACK_MIN = 10          # margen de seguridad en minutos


def get_watermark(fuente):
    """Devuelve el watermark menos el margen. Si no hay, arranca desde el origen de los tiempos."""
    fila = spark.sql(
        "SELECT watermark FROM ops_source_watermarks WHERE fuente = :f", {"f": fuente}).first()
    if not fila or fila["watermark"] is None:
        return dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)
    return fila["watermark"] - dt.timedelta(minutes=LOOKBACK_MIN)


def set_watermark(fuente, nuevo, batch_id):
    """Avanza el watermark. Nunca lo retrocede."""
    actual = spark.sql(
        "SELECT watermark FROM ops_source_watermarks WHERE fuente = :f", {"f": fuente}).first()
    if actual and actual["watermark"] is not None and nuevo <= actual["watermark"]:
        print(f"watermark de {fuente} sin cambios ({actual['watermark']})")
        return
    spark.sql("DELETE FROM ops_source_watermarks WHERE fuente = :f", {"f": fuente})
    schema = "fuente string, watermark timestamp, batch_id string, actualizado_en timestamp"
    spark.createDataFrame([(fuente, nuevo, batch_id, dt.datetime.utcnow())], schema) \
        .write.mode("append").saveAsTable("ops_source_watermarks")
    print(f"watermark de {fuente} -> {nuevo}")
```

**Cómo leerlo**

- Si no hay watermark, se arranca desde 1970: la **carga inicial** trae todo. Después, cada corrida trae solo lo nuevo.
- `- dt.timedelta(minutes=LOOKBACK_MIN)`: el margen de seguridad explicado arriba.
- `if ... nuevo <= actual["watermark"]: return`: **el watermark nunca retrocede**. Si una corrida no trajo nada nuevo (porque la fuente no cambió), no se mueve. Retroceder significaría reprocesar de más; adelantarlo de más significaría **perder datos para siempre**, que es mucho peor.
- Se borra y se vuelve a insertar la fila: una forma simple de "actualizar" una tabla que tiene una fila por fuente.

#### Celda 4 — Silver con MERGE (upsert)

```python
def merge_silver_orders(batch_id):
    """Inserta o actualiza en silver_orders_src según la clave primaria.
    Repetir el mismo lote NO duplica filas."""
    spark.sql("""CREATE TABLE IF NOT EXISTS silver_orders_src (
        order_id STRING, customer_id STRING, store_id STRING, order_ts TIMESTAMP,
        status STRING, amount DECIMAL(12,2), is_deleted BOOLEAN, updated_at TIMESTAMP,
        batch_id STRING, merged_at TIMESTAMP)""")

    # De cada order_id repetido en el lote, nos quedamos con la versión más reciente
    spark.table("bronze_orders_src").where(F.col("batch_id") == F.lit(batch_id)) \
        .withColumn("_rn", F.row_number().over(
            Window.partitionBy("order_id").orderBy(F.col("updated_at").desc()))) \
        .where(F.col("_rn") == 1).drop("_rn").createOrReplaceTempView("cambios")

    spark.sql("""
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
    """)
    return spark.table("silver_orders_src").count()
```

**Cómo leerlo, parte por parte**

- **`row_number()` con `Window`:** dentro de un mismo lote puede venir el mismo pedido dos veces (se modificó dos veces). `partitionBy("order_id").orderBy(updated_at desc)` numera las versiones de cada pedido y `_rn == 1` se queda con **la más reciente**. Sin esto, el `MERGE` falla con un error de "múltiples coincidencias".
- **`MERGE INTO ... USING ... ON`:** es el `upsert` de Delta: compara por `order_id` y decide.
- **`WHEN MATCHED AND origen.updated_at > destino.updated_at`:** actualiza **solo si lo que llega es más nuevo**. Esta condición es la que evita que un reproceso de datos viejos pise una versión más nueva (pasa de verdad, y es muy difícil de detectar después).
- **`WHEN NOT MATCHED THEN INSERT`:** si el pedido no existía, se inserta.
- `createOrReplaceTempView("cambios")`: crea una vista temporal para poder nombrarla desde SQL.
- Hay que importar la ventana: `from pyspark.sql.window import Window` (va en la celda de importaciones).

#### Celda 5 — La corrida incremental completa

```python
from pyspark.sql.window import Window


def run_incremental(batch_id):
    """Carga incremental de orders: bronze -> silver con MERGE -> avanza el watermark."""
    estado = spark.sql(
        "SELECT estado, filas FROM ops_ingestion_runs "
        "WHERE batch_id = :b AND fuente = 'orders' ORDER BY registrado_en DESC LIMIT 1",
        {"b": batch_id}).first()
    if not estado or estado["estado"] != "SUCCESS":
        print(f"La extracción de {batch_id} no fue exitosa ({estado['estado'] if estado else 'sin registro'}): "
              "no se carga y el watermark NO avanza.")
        return "SKIPPED_BY_INGESTION"

    n_bronze = bronze_orders_from_api(batch_id)
    n_silver = merge_silver_orders(batch_id)

    maximo = spark.sql(
        "SELECT max(updated_at) AS m FROM bronze_orders_src WHERE batch_id = :b",
        {"b": batch_id}).first()["m"]
    if maximo is not None:
        set_watermark("orders", maximo, batch_id)
    print(f"{batch_id}: bronze={n_bronze} silver_total={n_silver} nuevo_watermark={maximo}")
    return "SUCCESS"
```

**Cómo leerlo**

- **Primero mira cómo salió la extracción.** Si fue `INCOMPLETE` o `SOURCE_DOWN`, **no carga y no mueve el watermark**. Es el mismo cortacircuitos de la guía base, aplicado a la primera milla: mejor no cargar que cargar la mitad y marcar el trabajo como hecho.
- El watermark se mueve **al final**, y solo si todo salió bien.
- Devuelve un estado, igual que las tareas del pipeline base, para que el orquestador encadene.

### 14.3 La prueba que tenés que hacer (y mostrar)

Esta secuencia demuestra que tu ingesta es idempotente. **Es la mejor captura de pantalla de todo el proyecto.**

```python
# 1) Carga inicial
print(get_watermark("orders"))              # 1970-01-01
run_incremental("B-INICIAL")
total_1 = spark.table("silver_orders_src").count()

# 2) Exactamente el mismo lote otra vez (simula un reintento)
run_incremental("B-INICIAL")
total_2 = spark.table("silver_orders_src").count()
print("¿Idempotente?", total_1 == total_2, total_1, total_2)

# 3) Un día de actividad en la fuente (ejecutá antes: python source_db.py --mutar
#    y luego el recolector, y subí el JSON al volumen), después:
run_incremental("B-DIA2")
print("Total tras el día 2:", spark.table("silver_orders_src").count())
print(spark.sql("SELECT status, count(*) FROM silver_orders_src GROUP BY status").toPandas())
```

### Resultado esperado

- El paso 2 imprime `¿Idempotente? True` con el **mismo número** las dos veces. Si crece, el `MERGE` está mal o escribiste con `append`.
- Tras el paso 3, el total sube **solo por las altas** (unas 40), no por los cambios: los 30 pedidos que pasaron a `paid` se **actualizaron**, no se duplicaron. Verificalo mirando cómo cambió el reparto por `status`.
- El watermark avanzó a la fecha del último cambio.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| `Cannot perform Merge as multiple source rows matched` | El lote trae el mismo `order_id` dos veces | Es lo que resuelve el `row_number()`: verificá que esté |
| Las filas se duplican en cada corrida | Usaste `append` en vez de `MERGE` | Revisá que Silver use el `MERGE` |
| No trae nada nuevo nunca | El watermark quedó adelantado | Mirá `SELECT * FROM ops_source_watermarks`; para recargar, borrá esa fila |
| Faltan filas de los últimos minutos | Margen de seguridad en cero y relojes desfasados | Subí `LOOKBACK_MIN` |
| Datos viejos pisan datos nuevos | Falta la condición `origen.updated_at > destino.updated_at` | Agregala |
| El watermark avanzó aunque la carga falló | Se movió antes de terminar | Movelo **al final**, solo con estado `SUCCESS` |

**Qué aprendiste:** ingesta incremental con watermark, margen de seguridad por relojes desfasados, `MERGE`/upsert para idempotencia, desduplicación dentro del lote con funciones de ventana, y por qué el watermark solo avanza cuando todo salió bien.

---

# Fase 15 — Las nuevas fallas de integración y el agente ampliado

**Objetivo:** provocar las seis fallas que solo existen con fuentes reales, y enseñarle al agente a diagnosticarlas.

**Por qué:** acá se nota el valor del agente. Con CSV, cada falla tenía un control de calidad que la delataba y una regla simple alcanzaba. Con fuentes reales, la causa está en **texto libre** (mensajes de error HTTP, excepciones, comparaciones de totales) y **el diagnóstico deja de ser un `if`**. Esta es, por fin, la justificación honesta del LLM.

### 15.1 El nuevo catálogo de fallas

| Falla | Cómo la provocás | Cómo se manifiesta | Causa correcta | Acción correcta |
|---|---|---|---|---|
| `source_down` | `chaos mode=server_error times=10` | `ops_ingestion_runs.estado = SOURCE_DOWN`, `http_status = 500`, 5 reintentos | `source_down` | `RETRY_INGESTION` |
| `rate_limited` | `chaos mode=rate_limit times=3` | `SUCCESS` con `reintentos ≥ 3` y mucha duración | `rate_limited` | `REDUCE_INGESTION_RATE` |
| `auth_expired` | `chaos mode=expired_token times=5` | `SOURCE_DOWN` con `http_status = 401`, **0 reintentos** | `auth_expired` | `ROTATE_CREDENTIALS` |
| `partial_page` | `chaos mode=short_page times=1` | `estado = INCOMPLETE`, el error compara totales | `partial_page` | `RETRY_INGESTION` |
| `hard_delete` | `source_db.py --mutar --borrar` | La reconciliación da diferencia: el lago tiene **más** filas que la fuente | `hard_delete` | `RECONCILE_DELETES` |
| `source_schema_change` | `ALTER TABLE orders ALTER COLUMN amount TYPE varchar(20);` en Postgres | Los importes llegan como texto: el control `bad_type_rate` falla | `source_schema_change` | `REQUEST_SOURCE_RESEND` |

**Las dos primeras parecen iguales y no lo son:** `source_down` y `rate_limited` se distinguen por el código HTTP y por si la ingesta **terminó bien tras reintentar**. Una regla rígida las confunde; un agente que lee el mensaje de error no.

**`auth_expired` tiene una firma propia:** 401 **con cero reintentos**. Si tu agente dice "la fuente está caída" ante un 401, está mal: la fuente está perfecta, el problema es tu credencial, y la acción es rotarla, no esperar.

### 15.2 Ampliar las listas cerradas (notebook `05_tools`)

En la celda 2 de `05_tools`, ampliá las dos listas:

```python
ROOT_CAUSES = ["schema_drift", "duplicates", "null_keys", "late_data", "volume_drop",
               "bad_type", "missing_file",
               "source_down", "rate_limited", "auth_expired", "partial_page",
               "hard_delete", "source_schema_change", "unknown"]

ACTIONS = ["REQUEST_SOURCE_RESEND", "DEDUPLICATE_BATCH", "QUARANTINE_BAD_ROWS",
           "ESCALATE_TO_HUMAN",
           "RETRY_INGESTION", "REDUCE_INGESTION_RATE", "ROTATE_CREDENTIALS",
           "RECONCILE_DELETES"]

ALLOWED_TABLES = {"bronze_orders", "silver_orders", "silver_quarantine", "gold_daily_sales",
                  "ops_pipeline_runs", "ops_dq_results",
                  "bronze_orders_src", "silver_orders_src", "ops_ingestion_runs",
                  "ops_source_watermarks", "ops_reconciliation"}
```

**Importante:** `ROTATE_CREDENTIALS` **no** va en `SAFE_ACTIONS`. Rotar una credencial es una acción humana, siempre: el sistema la propone, una persona la hace. `RETRY_INGESTION` tampoco, porque reintentar contra una fuente caída puede empeorar las cosas; que lo decida alguien.

### 15.3 Las dos herramientas nuevas (notebook `05_tools`)

```python
def tool_get_ingestion_history(batch_id: str):
    """Cómo salió la EXTRACCIÓN desde las fuentes para este lote."""
    df = spark.sql(
        "SELECT fuente, estado, filas, paginas, reintentos, http_status, error_message, segundos "
        "FROM ops_ingestion_runs WHERE batch_id = :b ORDER BY fuente", {"b": batch_id})
    return {"batch_id": batch_id, "ingestas": rows_to_list(df)}


def tool_get_source_state(fuente: str = "orders"):
    """Watermark actual y última reconciliación de una fuente."""
    wm = spark.sql(
        "SELECT watermark, batch_id, actualizado_en FROM ops_source_watermarks WHERE fuente = :f",
        {"f": fuente}).first()
    rec = spark.sql(
        "SELECT batch_id, total_fuente, total_lago, diferencia, estado, detalle "
        "FROM ops_reconciliation WHERE fuente = :f ORDER BY verificado_en DESC LIMIT 1",
        {"f": fuente}).first()
    return {"fuente": fuente,
            "watermark": str(wm["watermark"]) if wm else None,
            "watermark_batch": wm["batch_id"] if wm else None,
            "ultima_reconciliacion": rec.asDict() if rec else None}
```

Y sus esquemas, agregados a `TOOLS`:

```python
TOOLS_SRC = [
    fn("get_ingestion_history",
       "Devuelve cómo salió la extracción desde las fuentes externas (API, base de datos) para un "
       "lote: estado (SUCCESS, INCOMPLETE, SOURCE_DOWN), filas, páginas, reintentos, código HTTP y "
       "mensaje de error.",
       BATCH, ["batch_id"]),
    fn("get_source_state",
       "Devuelve el watermark actual de una fuente y el resultado de la última reconciliación "
       "contra los totales de la fuente.",
       {"fuente": {"type": "string", "description": "orders o customers"}}, []),
]
TOOLS = TOOLS + TOOLS_SRC
```

**Por qué dos herramientas y no una gigante:** cada herramienta responde **una** pregunta. Si le das al modelo una sola herramienta que devuelve todo, gasta tokens leyendo lo que no necesita y le cuesta más decidir. Herramientas chicas y específicas = agentes más baratos y más precisos.

### 15.4 Los runbooks nuevos (notebook `04_runbooks`)

Agregá estas seis tuplas a la lista `RUNBOOKS`. Recordá: `symptoms` se escribe **como lo ve quien mira los registros**.

```python
RUNBOOKS_SRC = [
    ("RB-10", "La fuente no responde",
     "ops_ingestion_runs con estado SOURCE_DOWN y http_status 500, 502, 503 o 504. Hubo varios "
     "reintentos y ninguno funcionó. No hay filas para ese lote.",
     "1) Verificar el estado del servicio de la fuente. 2) No cargar nada. 3) Reintentar la "
     "extracción más tarde; si persiste, avisar al dueño de la fuente.",
     "RETRY_INGESTION"),
    ("RB-11", "La fuente nos está limitando (rate limit)",
     "La ingesta terminó con estado SUCCESS pero con reintentos y http_status 429. La corrida "
     "tardó bastante más de lo habitual.",
     "1) Bajar el tamaño de página o la frecuencia. 2) Respetar el encabezado Retry-After. "
     "3) Si hace falta más volumen, pedir a la fuente un límite mayor.",
     "REDUCE_INGESTION_RATE"),
    ("RB-12", "Credencial vencida o inválida",
     "ops_ingestion_runs con estado SOURCE_DOWN y http_status 401 o 403, y cero reintentos "
     "porque el error no es reintentable. La fuente está disponible.",
     "1) No reintentar: no se arregla solo. 2) Rotar el token o la contraseña en el gestor de "
     "secretos. 3) Volver a ejecutar la extracción después de rotarla.",
     "ROTATE_CREDENTIALS"),
    ("RB-13", "Extracción incompleta (paginación)",
     "ops_ingestion_runs con estado INCOMPLETE. El mensaje de error compara el total informado "
     "por la fuente con la cantidad de filas recibidas y no coinciden.",
     "1) No cargar un lote incompleto. 2) Reintentar la extracción completa. 3) Si se repite, "
     "revisar la paginación y el orden de la consulta en la fuente.",
     "RETRY_INGESTION"),
    ("RB-14", "Filas borradas físicamente en la fuente",
     "La reconciliación muestra que el lago tiene MÁS filas que la fuente. No hay errores de "
     "ingesta ni controles de calidad en FAIL. La ingesta incremental no puede ver borrados "
     "físicos.",
     "1) No borrar nada por cuenta propia. 2) Obtener la lista de claves vigentes en la fuente y "
     "marcar en el lago las que ya no existen. 3) Pedir a la fuente que use borrado lógico.",
     "RECONCILE_DELETES"),
    ("RB-15", "Cambio de tipo o de esquema en la base de origen",
     "Los controles de calidad fallan por tipos (bad_type_rate) aunque la ingesta fue exitosa, o "
     "aparecen columnas nuevas o renombradas en bronze_raw_api.",
     "1) Comparar el esquema actual con el contrato de datos. 2) No forzar conversiones silenciosas. "
     "3) Confirmar el cambio con el dueño de la fuente antes de adaptar el pipeline.",
     "REQUEST_SOURCE_RESEND"),
]

schema = "runbook_id string, title string, symptoms string, steps string, safe_action string"
spark.createDataFrame(RUNBOOKS + RUNBOOKS_SRC, schema) \
    .write.mode("overwrite").saveAsTable("ops_runbooks")
print("Runbooks totales:", spark.table("ops_runbooks").count())
```

**Debe pasar:** `Runbooks totales: 15`. Y como el índice de búsqueda se arma una vez por sesión, **volvé a ejecutar `%run ./05_tools`** después de cambiar los runbooks.

### 15.5 Ampliar las reglas del agente (notebook `06_agent`)

Agregá estas dos reglas al `SYSTEM`, después de la regla 1:

```text
1b. Si el incidente podría venir de la extracción desde una fuente externa, consultá también
    get_ingestion_history y, si sospechás de borrados o de datos faltantes, get_source_state.
1c. Distinguí con cuidado estos casos, que se parecen:
    - http_status 500/502/503/504 con reintentos agotados -> la fuente está caída (source_down).
    - http_status 429 pero la ingesta terminó en SUCCESS -> nos están limitando (rate_limited).
    - http_status 401/403 con cero reintentos -> la credencial venció (auth_expired), la fuente
      está sana: NO corresponde reintentar.
    - estado INCOMPLETE con totales que no coinciden -> extracción parcial (partial_page).
```

**Por qué funciona:** el modelo ahora tiene (1) las herramientas para ver los datos de la extracción, (2) los runbooks con los síntomas escritos, y (3) una regla que nombra las confusiones más probables. Las tres cosas juntas son lo que convierte a un LLM en un diagnosticador útil.

### 15.6 Provocar las seis fallas (guion de pruebas)

Ejecutá esto en tu terminal, uno por uno, y después corré la investigación en Databricks:

```bash
cd fuente
# 1) source_down
curl -s -X POST -H "X-Admin-Token: $ADMIN_TOKEN" "$API_BASE/admin/chaos?mode=server_error&times=10"
python collector.py ./landing_raw/F1-down

# 2) rate_limited
curl -s -X POST -H "X-Admin-Token: $ADMIN_TOKEN" "$API_BASE/admin/chaos?mode=rate_limit&times=3"
python collector.py ./landing_raw/F2-rate

# 3) auth_expired
curl -s -X POST -H "X-Admin-Token: $ADMIN_TOKEN" "$API_BASE/admin/chaos?mode=expired_token&times=5"
python collector.py ./landing_raw/F3-auth

# 4) partial_page
curl -s -X POST -H "X-Admin-Token: $ADMIN_TOKEN" "$API_BASE/admin/chaos?mode=short_page&times=1"
python collector.py ./landing_raw/F4-partial

curl -s -X POST -H "X-Admin-Token: $ADMIN_TOKEN" "$API_BASE/admin/chaos?mode=off"

# 5) hard_delete
python source_db.py --mutar --borrar
python collector.py ./landing_raw/F5-delete

# 6) source_schema_change (en el editor SQL de Neon)
#    ALTER TABLE orders ALTER COLUMN amount TYPE varchar(20);
python collector.py ./landing_raw/F6-schema
#    Para volver atrás:
#    ALTER TABLE orders ALTER COLUMN amount TYPE numeric(12,2) USING amount::numeric(12,2);
```

Después, en Databricks (subiendo los JSON al volumen y registrando cada corrida con `cargar_resumen_ingesta`), investigá cada lote:

```python
for bid in ["F1-down", "F2-rate", "F3-auth", "F4-partial", "F5-delete", "F6-schema"]:
    r = investigate(bid, dry_run=True)
    print(f"{bid:12s} -> {r['root_cause']:22s} {r['action']:24s} {r['evidence'][:80]}")
```

### 15.7 Ampliar la evaluación

Agregá los seis casos a `ops_scenarios` con su respuesta correcta y volvé a correr la fase 8. **Acá es donde esperás ver la diferencia** con la línea base sin IA:

```python
NUEVOS = [("F1-down", "source_down", "source_down", "RETRY_INGESTION"),
          ("F2-rate", "rate_limited", "rate_limited", "REDUCE_INGESTION_RATE"),
          ("F3-auth", "auth_expired", "auth_expired", "ROTATE_CREDENTIALS"),
          ("F4-partial", "partial_page", "partial_page", "RETRY_INGESTION"),
          ("F5-delete", "hard_delete", "hard_delete", "RECONCILE_DELETES"),
          ("F6-schema", "source_schema_change", "source_schema_change", "REQUEST_SOURCE_RESEND")]
spark.sql("DELETE FROM ops_scenarios WHERE batch_id LIKE 'F%'")
spark.createDataFrame(NUEVOS, "batch_id string, fault string, expected_root_cause string, "
                              "expected_action string").write.mode("append").saveAsTable("ops_scenarios")
```

**Qué esperar, con honestidad:** la línea base `baseline_investigate` **no tiene ninguna regla** para estas seis causas, así que va a fallar las seis. Podrías escribirle reglas (y deberías probarlo: es un experimento legítimo), pero vas a descubrir dos cosas que conviene contar en el README:

1. Para `source_down` vs. `rate_limited` vs. `auth_expired`, una regla sobre el código HTTP alcanza. **Admitilo.**
2. Para `hard_delete` y `source_schema_change`, la señal está repartida entre varias tablas y en texto libre, y la cantidad de reglas necesarias crece con cada fuente nueva. **Ahí el agente gana**: no porque sea más listo, sino porque **no hay que mantenerlo cada vez que aparece una falla nueva**.

Esa frase —"el LLM no es más preciso que una regla, es más barato de mantener cuando la variedad crece"— es de las cosas más maduras que podés decir en una entrevista.

**Qué aprendiste:** los modos de falla reales de una integración, por qué 401 y 500 exigen reacciones opuestas, cómo ampliar un agente (listas cerradas, herramientas, runbooks, reglas) sin rehacerlo, y a medir con honestidad cuándo un LLM aporta y cuándo no.

---

# Fase 16 — Contrato de datos y reconciliación

**Objetivo:** poder afirmar, con una consulta, que **no perdiste ni inventaste datos**; y dejar escrito qué esperás de la fuente.

**Por qué:** es la respuesta a la pregunta más incómoda que te pueden hacer: *"¿cómo sabés que los datos están completos?"*. Decir "porque el pipeline no dio error" no alcanza: la falla `partial_page` da `SUCCESS` en todas las tareas y aun así faltan filas.

### 16.1 La reconciliación

#### Celda 1 — Configuración

```text
%run ./00_config
```

#### Celda 2 — Comparar la fuente con el lago

```python
import datetime as dt
import json
import urllib.request


def totales_fuente_desde_json(batch_id):
    """Modo puente: lee los totales que el recolector guardó junto a los datos."""
    with open(f"{LANDING}/raw/{batch_id}/orders_meta.json") as f:
        meta = json.load(f)
    return {"orders_total": meta.get("total_informado")}


def reconciliar(batch_id, total_fuente, fuente="orders"):
    """Compara el total de la fuente contra el total vigente en el lago y lo registra."""
    total_lago = spark.sql(
        "SELECT count(*) AS n FROM silver_orders_src WHERE is_deleted = false").first()["n"]
    diferencia = (total_lago or 0) - (total_fuente or 0)
    if diferencia == 0:
        estado, detalle = "OK", "La fuente y el lago coinciden."
    elif diferencia > 0:
        estado = "EXTRA_EN_LAGO"
        detalle = (f"El lago tiene {diferencia} filas de más: probable borrado físico en la fuente "
                   "que la ingesta incremental no puede ver.")
    else:
        estado = "FALTAN_EN_LAGO"
        detalle = (f"Faltan {-diferencia} filas: extracción incompleta, watermark adelantado o "
                   "una carga que no terminó.")

    schema = ("batch_id string, fuente string, total_fuente bigint, total_lago bigint, "
              "diferencia bigint, estado string, detalle string, verificado_en timestamp")
    spark.createDataFrame(
        [(batch_id, fuente, total_fuente, total_lago, diferencia, estado, detalle,
          dt.datetime.utcnow())], schema).write.mode("append").saveAsTable("ops_reconciliation")
    print(f"{estado}: fuente={total_fuente} lago={total_lago} diferencia={diferencia}")
    return estado
```

**Cómo leerlo**

- `WHERE is_deleted = false`: se comparan **las filas vigentes**. Las marcadas como borradas siguen en el lago (historia) pero no cuentan como vigentes.
- **El signo de la diferencia dice qué pasó**, y es la parte más útil:

| Diferencia | Significa | Causa típica |
|---|---|---|
| `0` | Todo bien | — |
| **Positiva** (el lago tiene de más) | Hay filas que la fuente ya no tiene | **Borrado físico** en la fuente |
| **Negativa** (al lago le faltan) | No trajiste todo | Extracción incompleta, watermark adelantado, carga a medias |

- Cada verificación se **registra** en `ops_reconciliation`: así el agente puede consultarla (con `get_source_state`) y vos tenés el historial.

#### Celda 3 — Resolver los borrados (con aprobación)

```python
def marcar_borrados_en_lago(claves_vigentes):
    """Marca como borradas las filas del lago que ya no existen en la fuente.
    Se ejecuta SOLO tras aprobar una propuesta RECONCILE_DELETES."""
    spark.createDataFrame([(k,) for k in claves_vigentes], "order_id string") \
        .createOrReplaceTempView("vigentes")
    spark.sql("""
        MERGE INTO silver_orders_src AS d
        USING (SELECT order_id FROM silver_orders_src
               WHERE is_deleted = false
                 AND order_id NOT IN (SELECT order_id FROM vigentes)) AS faltantes
          ON d.order_id = faltantes.order_id
        WHEN MATCHED THEN UPDATE SET d.is_deleted = true, d.merged_at = current_timestamp()
    """)
    print("Marcadas como borradas:",
          spark.table("silver_orders_src").where("is_deleted").count())
```

**Qué hace:** recibe la lista de claves que **sí** existen en la fuente y marca en el lago todo lo que no está en esa lista.

**Las tres advertencias que tenés que saber decir:**

1. **Nunca se borra: se marca.** Un `DELETE` en el lago destruye historia que quizá necesites para auditar.
2. **Requiere la lista completa de claves vigentes.** Si la obtenés con una extracción parcial, vas a marcar como borrado algo que simplemente no trajiste. **Por eso esta acción exige aprobación humana y una reconciliación previa que coincida.**
3. **En una tabla grande, `NOT IN` con una lista es caro.** La forma correcta es cargar las claves a una tabla y hacer un `LEFT ANTI JOIN`. Mencionalo: muestra que pensás en el costo.

### 16.2 El contrato de datos

Creá `docs/contrato_datos.md` en tu repositorio. Es un documento corto que dice **qué esperás de la fuente**; existe para que, cuando algo cambie, la discusión sea sobre un acuerdo escrito y no sobre opiniones.

```text
# Contrato de datos — fuente AndesRetail (API y PostgreSQL)

## Alcance
Entidades: orders, customers, order_items. Dueño de la fuente: equipo de Ventas (ficticio).
Consumidor: plataforma de datos AndesRetail.

## Esquema esperado (orders)
| Campo | Tipo | Obligatorio | Regla |
|---|---|---|---|
| order_id | string | sí | Clave primaria, único, no vacío |
| customer_id | string | sí | Debe existir en customers |
| store_id | string | sí | Formato S## |
| order_ts | timestamp con zona | sí | No futura |
| status | string | sí | created, paid, shipped, delivered, cancelled |
| amount | decimal(12,2) | sí | >= 0 |
| is_deleted | boolean | sí | Borrado lógico; no se borran filas físicamente |
| updated_at | timestamp con zona | sí | Se actualiza en TODA modificación |

## Garantías que pedimos a la fuente
1. `updated_at` se actualiza en cada cambio (sin esto, la ingesta incremental pierde datos).
2. Las bajas son lógicas (`is_deleted = true`), nunca `DELETE` físico.
3. Los cambios de esquema se avisan con 5 días hábiles de anticipación.
4. La API respeta la paginación documentada e informa `total` y `has_more`.
5. Disponibilidad objetivo de la API: 99 % mensual; límite de 60 peticiones por minuto.

## Garantías que damos nosotros
1. No más de 60 peticiones por minuto; respetamos `Retry-After`.
2. No cargamos lotes incompletos: ante la duda, no publicamos.
3. Reconciliamos totales en cada corrida y reportamos diferencias en 24 horas.

## Qué pasa si se incumple
| Incumplimiento | Detección | Nuestra reacción |
|---|---|---|
| `updated_at` sin actualizar | Reconciliación con diferencia negativa | Carga completa de respaldo y aviso a la fuente |
| Borrado físico | Reconciliación con diferencia positiva | Propuesta RECONCILE_DELETES con aprobación humana |
| Cambio de esquema sin aviso | Controles de tipos en FAIL o columnas nuevas en bronze_raw_api | Pausar la carga y escalar |
| Límite de peticiones excedido | HTTP 429 en ops_ingestion_runs | Bajar el ritmo automáticamente |
```

**Por qué esto vale tanto:** la mayoría de los portafolios muestran código. Muy pocos muestran que el autor entiende que **un pipeline es un acuerdo entre dos equipos**. Un entrevistador senior lo nota en diez segundos.

### Resultado esperado

- `reconciliar(...)` sobre un lote sano imprime `OK`.
- Después de `--mutar --borrar`, imprime `EXTRA_EN_LAGO: ... diferencia=3`.
- Después de la falla `partial_page` (si la hubieras cargado), daría `FALTAN_EN_LAGO`.
- `docs/contrato_datos.md` está en el repositorio y el README lo enlaza.

### Errores comunes

| Síntoma | Causa | Solución |
|---|---|---|
| Siempre da `FALTAN_EN_LAGO` por poco | Estás comparando contra un total tomado en otro momento | Tomá los totales de la fuente **al final** de la extracción |
| Da `EXTRA_EN_LAGO` sin que hayas borrado nada | Contaste también las filas marcadas como borradas | El filtro `is_deleted = false` tiene que estar en las dos puntas |
| `marcar_borrados_en_lago` marcó casi todo | Le pasaste una lista parcial de claves | Nunca la ejecutes sin una extracción completa verificada |
| La consulta de claves tarda muchísimo | `NOT IN` con una lista larga | Cargá las claves a una tabla y usá `LEFT ANTI JOIN` |

**Qué aprendiste:** reconciliación fuente–destino, qué significa el signo de la diferencia, resolución de borrados con aprobación humana, y a escribir un contrato de datos.

---

# F17. Qué decir en una entrevista

Sumá estas preguntas a las 12 de la guía base. Respondé con tus palabras, sin leer.

| # | Pregunta | Ideas que no pueden faltar |
|---|---|---|
| 13 | ¿Cómo ingerís desde una API? | Paginación con orden estable, filtro incremental, reintentos con backoff, respeto de `Retry-After`, verificación contra el total informado, respuesta cruda guardada como evidencia |
| 14 | ¿Qué reintentás y qué no? | 429 y 5xx sí (temporales); 400/401/403/404 no (no se arreglan solos). Un 401 no es "la fuente está caída" |
| 15 | ¿Qué es un watermark y cómo evitás perder datos? | "Hasta dónde traje"; avanza solo si la carga terminó bien; margen de seguridad por relojes desfasados; `MERGE` por clave para absorber los repetidos |
| 16 | ¿Cómo hacés que un reintento no duplique? | `MERGE` con condición `updated_at` mayor, desduplicación dentro del lote con `row_number()`, y borrado previo del lote en Bronze |
| 17 | ¿Cómo detectás un borrado en la fuente? | La ingesta incremental **no** ve borrados físicos: por eso reconciliación de totales y borrado lógico en el contrato |
| 18 | ¿Dónde guardás las credenciales? | `.env` fuera de Git en desarrollo, Databricks Secrets en el workspace, Key Vault en producción; nunca en el notebook, nunca impresas; y qué hacer si se filtra una (rotarla) |
| 19 | ¿Cómo sabés que los datos están completos? | Reconciliación con la fuente en cada corrida, el signo de la diferencia como diagnóstico, y "ante la duda no publicamos" |
| 20 | ¿Por qué el modo puente? | Free Edition restringe la salida a internet; el recolector corre afuera y deja el crudo en el lago. El pipeline soporta los dos modos: es una decisión de arquitectura, no una limitación oculta |
| 21 | ¿Federación o JDBC? | Federación: gobierno de Unity Catalog, se consulta como tabla local, necesita permisos de metastore. JDBC: más portable, control fino de la consulta y pushdown con subconsulta |
| 22 | ¿Qué pedirías cambiar en la fuente? | Borrado lógico, `updated_at` confiable, aviso de cambios de esquema, un endpoint de totales. Y por qué cada cosa (está en el contrato) |

---

# F18. Costos, límites y limpieza

| Recurso | Costo | Qué vigilar |
|---|---|---|
| Neon (plan free) | Sin costo | La base **duerme** sola; la primera consulta tarda. Hay límites de almacenamiento y de horas de cómputo: revisalos en tu panel |
| Hosting de la API (plan free) | Sin costo | El servicio se duerme; puede haber límite de horas mensuales |
| Databricks Free Edition | Sin costo | Cuotas diarias; **salida a internet restringida** |
| Trial de Databricks (14 días) | Créditos | La infraestructura de Azure se cobra aparte de los créditos |
| GitHub Actions (si lo usás para el recolector) | Sin costo en repos públicos, con límites | Minutos mensuales |

**Al terminar:**

1. **Rotá el token de la API** (`API_TOKEN` y `ADMIN_TOKEN`) si la URL fue pública en algún momento.
2. **Bajá o eliminá el servicio de la API** si no lo vas a mostrar más.
3. **Borrá el proyecto de Neon** o dejalo dormido (no cuesta, pero menos superficie expuesta es mejor).
4. **Borrá el grupo de recursos de Azure** si activaste el trial.
5. **Verificá que `.env` nunca llegó a Git:** `git log --all --full-history -- .env` no debe devolver nada. Si devuelve algo, rotá todas las credenciales.

### Checklist final de la extensión

- [ ] La base Postgres existe, con las tres tablas, `updated_at`, `is_deleted` e índices.
- [ ] `source_db.py --mutar` cambia la fuente (altas, cambios, bajas lógicas) y `--borrar` hace bajas físicas.
- [ ] La API responde `/health`, `/orders`, `/customers` y `/counts`, con paginación y token.
- [ ] Los cinco modos de caos funcionan y podés demostrarlos (captura de `/docs` incluida).
- [ ] El recolector reintenta los 5xx, **no** reintenta los 401 y detecta la página corta.
- [ ] La carga incremental es idempotente: correr el mismo lote dos veces **no** cambia el total.
- [ ] El watermark avanza solo cuando la extracción fue exitosa.
- [ ] La reconciliación detecta el borrado físico con diferencia positiva.
- [ ] El agente diagnostica las seis fallas nuevas y distingue 401 de 500.
- [ ] La evaluación incluye los seis casos nuevos y el README dice con honestidad dónde gana el agente y dónde no.
- [ ] `docs/contrato_datos.md` está escrito y enlazado.
- [ ] Ninguna credencial está en el repositorio.

---

# Anexo — Archivos completos

Igual que en la guía base: construí cada archivo siguiendo las explicaciones y usá esto **solo para comparar**. Los archivos de la carpeta `fuente/` corren en tu PC; los notebooks, en Databricks.

### `fuente/source_db.py`

```python
"""Crea el esquema de la fuente y lo puebla. Se ejecuta en tu PC, no en Databricks."""
import os
import random
import datetime as dt

import psycopg
from dotenv import load_dotenv

load_dotenv()
PGURL = os.environ["PGURL"]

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


def conectar():
    """Abre la conexión. autocommit=True: cada sentencia se confirma sola."""
    return psycopg.connect(PGURL, autocommit=True)


def crear_esquema():
    with conectar() as con:
        con.execute(DDL)
    print("Esquema creado o ya existente.")


STORES = [f"S{n:02d}" for n in range(1, 9)]
CITIES = ["La Matanza", "Córdoba", "Rosario", "Mendoza", "La Plata", "Salta"]
SKUS = [f"SKU-{n:04d}" for n in range(1, 60)]
STATUSES = ["created", "paid", "shipped", "delivered", "cancelled"]


def poblar(n_customers=300, n_orders=1200, dias=14, seed=7):
    """Carga datos iniciales repartidos en los últimos `dias` días."""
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
    print(f"Poblado: {len(clientes)} clientes, {len(pedidos)} pedidos, {len(items)} ítems.")


def mutar(altas=40, cambios=30, bajas_logicas=5, bajas_fisicas=0, seed=None):
    """Simula la actividad de un día: altas, modificaciones y bajas.
    - bajas_logicas: marca is_deleted = TRUE (la ingesta incremental SÍ se entera).
    - bajas_fisicas: DELETE de verdad (la ingesta incremental NO se entera: falla a propósito).
    """
    rnd = random.Random(seed)
    ahora = dt.datetime.now(dt.timezone.utc)
    with conectar() as con:
        maximo = con.execute("SELECT count(*) FROM orders").fetchone()[0]

        nuevos = []
        for n in range(maximo + 1, maximo + 1 + altas):
            oid = f"O{n:06d}"
            nuevos.append((oid, f"C{rnd.randint(1, 300):05d}", rnd.choice(STORES),
                           ahora, "created", round(rnd.uniform(5, 400), 2), ahora))
        con.cursor().executemany(
            "INSERT INTO orders (order_id, customer_id, store_id, order_ts, status, amount, updated_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (order_id) DO NOTHING", nuevos)

        con.execute(
            "UPDATE orders SET status = 'paid', updated_at = now() "
            "WHERE order_id IN (SELECT order_id FROM orders WHERE status = 'created' "
            "ORDER BY random() LIMIT %s)", (cambios,))

        con.execute(
            "UPDATE orders SET is_deleted = TRUE, updated_at = now() "
            "WHERE order_id IN (SELECT order_id FROM orders WHERE is_deleted = FALSE "
            "ORDER BY random() LIMIT %s)", (bajas_logicas,))

        if bajas_fisicas:
            borrados = con.execute(
                "SELECT order_id FROM orders ORDER BY random() LIMIT %s", (bajas_fisicas,)).fetchall()
            ids = [b[0] for b in borrados]
            con.cursor().executemany("DELETE FROM order_items WHERE order_id = %s", [(i,) for i in ids])
            con.cursor().executemany("DELETE FROM orders WHERE order_id = %s", [(i,) for i in ids])
            print("BAJAS FÍSICAS (invisibles para la ingesta incremental):", ids)

    print(f"Mutación: +{altas} altas, ~{cambios} cambios, {bajas_logicas} bajas lógicas, "
          f"{bajas_fisicas} bajas físicas.")


if __name__ == "__main__":
    import sys
    crear_esquema()
    if "--mutar" in sys.argv:
        mutar(bajas_fisicas=3 if "--borrar" in sys.argv else 0)
    else:
        poblar()
```

### `fuente/api.py`

```python
"""API REST de la fuente AndesRetail. Sirve los datos de Postgres con paginación,
autenticación y modos de falla activables para practicar ingesta robusta."""
import os
import time
import datetime as dt

import psycopg
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from psycopg.rows import dict_row

load_dotenv()
PGURL = os.environ["PGURL"]
API_TOKEN = os.environ["API_TOKEN"]
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", API_TOKEN + "-admin")

app = FastAPI(title="AndesRetail Source API", version="1.0")

# Estado del "caos": qué falla está activa y cuántas veces más debe fallar.
CHAOS = {"mode": "off", "remaining": 0}
CONTADOR = {"requests": 0}


def db():
    """Abre una conexión que devuelve filas como diccionarios."""
    return psycopg.connect(PGURL, row_factory=dict_row)


def auth(authorization: str = Header(default="")):
    """Valida el encabezado Authorization: Bearer <token>."""
    if CHAOS["mode"] == "expired_token" and CHAOS["remaining"] > 0:
        CHAOS["remaining"] -= 1
        raise HTTPException(status_code=401, detail="Token expired")
    if authorization != f"Bearer {API_TOKEN}":
        raise HTTPException(status_code=401, detail="Invalid or missing token")
    return True


def aplicar_caos():
    """Se llama al principio de cada ruta de datos: decide si esta petición falla."""
    CONTADOR["requests"] += 1
    modo = CHAOS["mode"]
    if CHAOS["remaining"] <= 0 or modo in ("off", "expired_token", "short_page"):
        return
    CHAOS["remaining"] -= 1
    if modo == "server_error":
        raise HTTPException(status_code=500, detail="Internal server error")
    if modo == "rate_limit":
        raise HTTPException(status_code=429, detail="Too many requests",
                            headers={"Retry-After": "2"})
    if modo == "timeout":
        time.sleep(30)          # más que cualquier timeout razonable del cliente


@app.get("/health")
def health():
    """Sin autenticación: comprobación de vida."""
    return {"status": "ok", "chaos": CHAOS["mode"], "served_requests": CONTADOR["requests"]}


@app.get("/orders")
def get_orders(
    updated_since: str = Query(default="1970-01-01T00:00:00Z",
                               description="Devuelve filas con updated_at posterior a este valor (ISO 8601)"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=200, ge=1, le=1000),
    _: bool = Depends(auth),
):
    aplicar_caos()
    try:
        desde = dt.datetime.fromisoformat(updated_since.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(status_code=400, detail="updated_since debe ser ISO 8601")

    tamano = page_size
    if CHAOS["mode"] == "short_page" and CHAOS["remaining"] > 0:
        CHAOS["remaining"] -= 1
        tamano = max(1, page_size // 2)      # devuelve media página, pero dice que hay más

    with db() as con:
        total = con.execute(
            "SELECT count(*) AS n FROM orders WHERE updated_at > %s", (desde,)).fetchone()["n"]
        filas = con.execute(
            "SELECT order_id, customer_id, store_id, order_ts, status, amount, is_deleted, updated_at "
            "FROM orders WHERE updated_at > %s ORDER BY updated_at, order_id "
            "LIMIT %s OFFSET %s", (desde, tamano, (page - 1) * page_size)).fetchall()

    return {"page": page, "page_size": page_size, "total": total,
            "has_more": page * page_size < total,
            "data": [{k: (v.isoformat() if isinstance(v, dt.datetime) else
                          float(v) if hasattr(v, "quantize") else v)
                      for k, v in f.items()} for f in filas]}


@app.get("/customers")
def get_customers(
    updated_since: str = Query(default="1970-01-01T00:00:00Z"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=200, ge=1, le=1000),
    _: bool = Depends(auth),
):
    aplicar_caos()
    desde = dt.datetime.fromisoformat(updated_since.replace("Z", "+00:00"))
    with db() as con:
        total = con.execute(
            "SELECT count(*) AS n FROM customers WHERE updated_at > %s", (desde,)).fetchone()["n"]
        filas = con.execute(
            "SELECT customer_id, email, city, is_deleted, updated_at FROM customers "
            "WHERE updated_at > %s ORDER BY updated_at, customer_id LIMIT %s OFFSET %s",
            (desde, page_size, (page - 1) * page_size)).fetchall()
    return {"page": page, "page_size": page_size, "total": total,
            "has_more": page * page_size < total,
            "data": [{k: (v.isoformat() if isinstance(v, dt.datetime) else v)
                      for k, v in f.items()} for f in filas]}


@app.get("/counts")
def counts(_: bool = Depends(auth)):
    """Totales de la fuente, para reconciliar contra el lago (fase 16)."""
    with db() as con:
        r = con.execute(
            "SELECT count(*) AS orders_total, "
            "count(*) FILTER (WHERE is_deleted) AS orders_deleted, "
            "max(updated_at) AS max_updated_at FROM orders").fetchone()
    return {"orders_total": r["orders_total"], "orders_deleted": r["orders_deleted"],
            "max_updated_at": r["max_updated_at"].isoformat() if r["max_updated_at"] else None}


@app.post("/admin/chaos")
def set_chaos(mode: str, times: int = 1, x_admin_token: str = Header(default="")):
    """Activa un modo de falla durante las próximas `times` peticiones."""
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(status_code=403, detail="Forbidden")
    validos = ("off", "server_error", "rate_limit", "timeout", "expired_token", "short_page")
    if mode not in validos:
        raise HTTPException(status_code=400, detail=f"mode debe ser uno de {validos}")
    CHAOS.update({"mode": mode, "remaining": 0 if mode == "off" else times})
    return {"chaos": CHAOS}
```

### `fuente/collector.py`

```python
"""Recolector: trae datos de la API de la fuente con reintentos, backoff y paginación
completa, y deja el JSON crudo en disco (o en el volumen de Databricks)."""
import datetime as dt
import json
import os
import time

import requests
from dotenv import load_dotenv

load_dotenv()
API_BASE = os.environ["API_BASE"].rstrip("/")
API_TOKEN = os.environ["API_TOKEN"]

REINTENTABLES = {429, 500, 502, 503, 504}
MAX_INTENTOS = 5
TIMEOUT_S = 15


class ErrorDeIngesta(Exception):
    """Error de ingesta que transporta las métricas de lo que pasó.
    Sin esto, al fallar perderíamos los reintentos y el código HTTP: justo la evidencia
    que el agente de incidentes necesita para diagnosticar."""

    def __init__(self, mensaje, metricas=None):
        super().__init__(mensaje)
        self.metricas = metricas or {}


class IngestaIncompleta(ErrorDeIngesta):
    """La fuente respondió bien pero faltaron filas: no se debe cargar como válido."""


class FuenteCaida(ErrorDeIngesta):
    """La fuente no respondió después de todos los reintentos."""


def pedir(ruta, params, sesion, metricas):
    """Una petición con reintentos. Devuelve el JSON o lanza una excepción."""
    espera = 1.0
    for intento in range(1, MAX_INTENTOS + 1):
        try:
            r = sesion.get(f"{API_BASE}{ruta}", params=params,
                           headers={"Authorization": f"Bearer {API_TOKEN}"},
                           timeout=TIMEOUT_S)
        except requests.Timeout:
            metricas["timeouts"] += 1
            metricas["ultimo_error"] = f"timeout tras {TIMEOUT_S}s"
            if intento == MAX_INTENTOS:
                raise FuenteCaida(f"timeout en {ruta} tras {MAX_INTENTOS} intentos", metricas)
            time.sleep(espera); espera *= 2; metricas["reintentos"] += 1
            continue
        except requests.ConnectionError as e:
            metricas["ultimo_error"] = f"conexión: {str(e)[:200]}"
            if intento == MAX_INTENTOS:
                raise FuenteCaida(f"sin conexión con {API_BASE}: {str(e)[:200]}", metricas)
            time.sleep(espera); espera *= 2; metricas["reintentos"] += 1
            continue

        metricas["http_status"] = r.status_code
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


def traer_todo(ruta, updated_since, page_size=200, max_paginas=200):
    """Recorre TODAS las páginas. Devuelve (filas, métricas).
    Verifica que la cantidad recibida coincida con el total informado por la fuente."""
    metricas = {"paginas": 0, "reintentos": 0, "timeouts": 0, "http_status": None,
                "ultimo_error": None, "total_informado": None, "filas": 0}
    filas, pagina = [], 1
    with requests.Session() as sesion:
        while pagina <= max_paginas:
            cuerpo = pedir(ruta, {"updated_since": updated_since, "page": pagina,
                                  "page_size": page_size}, sesion, metricas)
            lote = cuerpo.get("data", [])
            filas.extend(lote)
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


def guardar_crudo(filas, metricas, destino_dir, fuente, batch_id):
    """Guarda la respuesta cruda como JSON, con su metadato de ingesta al lado."""
    os.makedirs(f"{destino_dir}/{batch_id}", exist_ok=True)
    ruta = f"{destino_dir}/{batch_id}/{fuente}.json"
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(filas, f, ensure_ascii=False)
    with open(f"{destino_dir}/{batch_id}/{fuente}_meta.json", "w", encoding="utf-8") as f:
        json.dump({"fuente": fuente, "batch_id": batch_id,
                   "extraido_en": dt.datetime.now(dt.timezone.utc).isoformat(),
                   **metricas}, f, ensure_ascii=False)
    return ruta


def run(destino_dir, updated_since="1970-01-01T00:00:00Z", batch_id=None):
    """Trae orders y customers y los deja en disco. Devuelve un resumen por fuente."""
    batch_id = batch_id or "B-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    # La carpeta se crea ANTES de pedir nada: el registro del fallo no puede depender del éxito.
    os.makedirs(f"{destino_dir}/{batch_id}", exist_ok=True)
    resumen = {}
    for fuente, ruta in (("orders", "/orders"), ("customers", "/customers")):
        inicio = time.time()
        estado, error = "SUCCESS", None
        try:
            filas, metricas = traer_todo(ruta, updated_since)
            guardar_crudo(filas, metricas, destino_dir, fuente, batch_id)
        except IngestaIncompleta as e:
            estado, error, metricas = "INCOMPLETE", str(e), e.metricas
        except FuenteCaida as e:
            estado, error, metricas = "SOURCE_DOWN", str(e), e.metricas
        resumen[fuente] = {"batch_id": batch_id, "estado": estado, "error": error,
                           "segundos": round(time.time() - inicio, 1), **metricas}
        print(f"{fuente:10s} {estado:12s} filas={metricas.get('filas', 0)} "
              f"paginas={metricas.get('paginas', 0)} reintentos={metricas.get('reintentos', 0)} "
              f"http={metricas.get('http_status')} "
              f"{'| ' + error if error else ''}")
    with open(f"{destino_dir}/{batch_id}/ingestion_runs.json", "w", encoding="utf-8") as f:
        json.dump(resumen, f, ensure_ascii=False, indent=2)
    return resumen


if __name__ == "__main__":
    import sys
    destino = sys.argv[1] if len(sys.argv) > 1 else "./landing_raw"
    desde = sys.argv[2] if len(sys.argv) > 2 else "1970-01-01T00:00:00Z"
    run(destino, desde)
```

### `docs/contrato_datos.md`

```text
# Contrato de datos — fuente AndesRetail (API y PostgreSQL)

## Alcance
Entidades: orders, customers, order_items. Dueño de la fuente: equipo de Ventas (ficticio).
Consumidor: plataforma de datos AndesRetail.

## Esquema esperado (orders)
| Campo | Tipo | Obligatorio | Regla |
|---|---|---|---|
| order_id | string | sí | Clave primaria, único, no vacío |
| customer_id | string | sí | Debe existir en customers |
| store_id | string | sí | Formato S## |
| order_ts | timestamp con zona | sí | No futura |
| status | string | sí | created, paid, shipped, delivered, cancelled |
| amount | decimal(12,2) | sí | >= 0 |
| is_deleted | boolean | sí | Borrado lógico; no se borran filas físicamente |
| updated_at | timestamp con zona | sí | Se actualiza en TODA modificación |

## Garantías que pedimos a la fuente
1. `updated_at` se actualiza en cada cambio (sin esto, la ingesta incremental pierde datos).
2. Las bajas son lógicas (`is_deleted = true`), nunca `DELETE` físico.
3. Los cambios de esquema se avisan con 5 días hábiles de anticipación.
4. La API respeta la paginación documentada e informa `total` y `has_more`.
5. Disponibilidad objetivo de la API: 99 % mensual; límite de 60 peticiones por minuto.

## Garantías que damos nosotros
1. No más de 60 peticiones por minuto; respetamos `Retry-After`.
2. No cargamos lotes incompletos: ante la duda, no publicamos.
3. Reconciliamos totales en cada corrida y reportamos diferencias en 24 horas.

## Qué pasa si se incumple
| Incumplimiento | Detección | Nuestra reacción |
|---|---|---|
| `updated_at` sin actualizar | Reconciliación con diferencia negativa | Carga completa de respaldo y aviso a la fuente |
| Borrado físico | Reconciliación con diferencia positiva | Propuesta RECONCILE_DELETES con aprobación humana |
| Cambio de esquema sin aviso | Controles de tipos en FAIL o columnas nuevas en bronze_raw_api | Pausar la carga y escalar |
| Límite de peticiones excedido | HTTP 429 en ops_ingestion_runs | Bajar el ritmo automáticamente |
```

### Notebook `11_ingest_api`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

from pyspark.sql import functions as F

def ingest_api_raw(batch_id, fuente="orders"):
    """Lee el JSON crudo del volumen y lo guarda en bronze_raw_api sin interpretarlo."""
    ruta = f"{LANDING}/raw/{batch_id}/{fuente}.json"
    df = (spark.read.option("multiLine", True).json(ruta)
          .withColumn("batch_id", F.lit(batch_id))
          .withColumn("fuente", F.lit(fuente))
          .withColumn("ingested_at", F.current_timestamp()))
    if spark.catalog.tableExists("bronze_raw_api"):
        spark.sql(f"DELETE FROM bronze_raw_api WHERE batch_id = '{batch_id}' AND fuente = '{fuente}'")
    df.write.mode("append").option("mergeSchema", "true").saveAsTable("bronze_raw_api")
    return df.count()

# COMMAND ----------

import datetime as dt

def log_ingestion(batch_id, fuente, estado, filas, paginas, reintentos, http_status, error, segundos):
    schema = ("batch_id string, fuente string, estado string, filas long, paginas int, "
              "reintentos int, http_status int, error_message string, segundos double, "
              "registrado_en timestamp")
    row = [(batch_id, fuente, estado, filas, paginas, reintentos, http_status,
            (error or None), float(segundos), dt.datetime.utcnow())]
    spark.createDataFrame(row, schema).write.mode("append").saveAsTable("ops_ingestion_runs")


def cargar_resumen_ingesta(batch_id):
    """Lee ingestion_runs.json del recolector y lo registra en ops_ingestion_runs."""
    import json
    with open(f"{LANDING}/raw/{batch_id}/ingestion_runs.json") as f:
        resumen = json.load(f)
    spark.sql(f"DELETE FROM ops_ingestion_runs WHERE batch_id = '{batch_id}'") \
        if spark.catalog.tableExists("ops_ingestion_runs") else None
    for fuente, r in resumen.items():
        log_ingestion(batch_id, fuente, r["estado"], r.get("filas") or 0, r.get("paginas") or 0,
                      r.get("reintentos") or 0, r.get("http_status"), r.get("error"), r["segundos"])
    return resumen

# COMMAND ----------

def bronze_orders_from_api(batch_id):
    """Convierte el JSON crudo en filas tipadas de bronze_orders_src."""
    raw = spark.table("bronze_raw_api").where(
        (F.col("batch_id") == F.lit(batch_id)) & (F.col("fuente") == F.lit("orders")))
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
        spark.sql(f"DELETE FROM bronze_orders_src WHERE batch_id = '{batch_id}'")
    df.write.mode("append").saveAsTable("bronze_orders_src")
    return df.count()
```

### Notebook `12_incremental`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./11_ingest_api

# COMMAND ----------

spark.sql("""CREATE TABLE IF NOT EXISTS ops_source_watermarks (
    fuente STRING, watermark TIMESTAMP, batch_id STRING, actualizado_en TIMESTAMP)""")
spark.sql("""CREATE TABLE IF NOT EXISTS ops_reconciliation (
    batch_id STRING, fuente STRING, total_fuente BIGINT, total_lago BIGINT,
    diferencia BIGINT, estado STRING, detalle STRING, verificado_en TIMESTAMP)""")

LOOKBACK_MIN = 10          # margen de seguridad en minutos


def get_watermark(fuente):
    """Devuelve el watermark menos el margen. Si no hay, arranca desde el origen de los tiempos."""
    fila = spark.sql(
        "SELECT watermark FROM ops_source_watermarks WHERE fuente = :f", {"f": fuente}).first()
    if not fila or fila["watermark"] is None:
        return dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)
    return fila["watermark"] - dt.timedelta(minutes=LOOKBACK_MIN)


def set_watermark(fuente, nuevo, batch_id):
    """Avanza el watermark. Nunca lo retrocede."""
    actual = spark.sql(
        "SELECT watermark FROM ops_source_watermarks WHERE fuente = :f", {"f": fuente}).first()
    if actual and actual["watermark"] is not None and nuevo <= actual["watermark"]:
        print(f"watermark de {fuente} sin cambios ({actual['watermark']})")
        return
    spark.sql("DELETE FROM ops_source_watermarks WHERE fuente = :f", {"f": fuente})
    schema = "fuente string, watermark timestamp, batch_id string, actualizado_en timestamp"
    spark.createDataFrame([(fuente, nuevo, batch_id, dt.datetime.utcnow())], schema) \
        .write.mode("append").saveAsTable("ops_source_watermarks")
    print(f"watermark de {fuente} -> {nuevo}")

# COMMAND ----------

def merge_silver_orders(batch_id):
    """Inserta o actualiza en silver_orders_src según la clave primaria.
    Repetir el mismo lote NO duplica filas."""
    spark.sql("""CREATE TABLE IF NOT EXISTS silver_orders_src (
        order_id STRING, customer_id STRING, store_id STRING, order_ts TIMESTAMP,
        status STRING, amount DECIMAL(12,2), is_deleted BOOLEAN, updated_at TIMESTAMP,
        batch_id STRING, merged_at TIMESTAMP)""")

    # De cada order_id repetido en el lote, nos quedamos con la versión más reciente
    spark.table("bronze_orders_src").where(F.col("batch_id") == F.lit(batch_id)) \
        .withColumn("_rn", F.row_number().over(
            Window.partitionBy("order_id").orderBy(F.col("updated_at").desc()))) \
        .where(F.col("_rn") == 1).drop("_rn").createOrReplaceTempView("cambios")

    spark.sql("""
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
    """)
    return spark.table("silver_orders_src").count()

# COMMAND ----------

from pyspark.sql.window import Window


def run_incremental(batch_id):
    """Carga incremental de orders: bronze -> silver con MERGE -> avanza el watermark."""
    estado = spark.sql(
        "SELECT estado, filas FROM ops_ingestion_runs "
        "WHERE batch_id = :b AND fuente = 'orders' ORDER BY registrado_en DESC LIMIT 1",
        {"b": batch_id}).first()
    if not estado or estado["estado"] != "SUCCESS":
        print(f"La extracción de {batch_id} no fue exitosa ({estado['estado'] if estado else 'sin registro'}): "
              "no se carga y el watermark NO avanza.")
        return "SKIPPED_BY_INGESTION"

    n_bronze = bronze_orders_from_api(batch_id)
    n_silver = merge_silver_orders(batch_id)

    maximo = spark.sql(
        "SELECT max(updated_at) AS m FROM bronze_orders_src WHERE batch_id = :b",
        {"b": batch_id}).first()["m"]
    if maximo is not None:
        set_watermark("orders", maximo, batch_id)
    print(f"{batch_id}: bronze={n_bronze} silver_total={n_silver} nuevo_watermark={maximo}")
    return "SUCCESS"
```

### Notebook `13_tools_src`

```python
# Databricks notebook source
def tool_get_ingestion_history(batch_id: str):
    """Cómo salió la EXTRACCIÓN desde las fuentes para este lote."""
    df = spark.sql(
        "SELECT fuente, estado, filas, paginas, reintentos, http_status, error_message, segundos "
        "FROM ops_ingestion_runs WHERE batch_id = :b ORDER BY fuente", {"b": batch_id})
    return {"batch_id": batch_id, "ingestas": rows_to_list(df)}


def tool_get_source_state(fuente: str = "orders"):
    """Watermark actual y última reconciliación de una fuente."""
    wm = spark.sql(
        "SELECT watermark, batch_id, actualizado_en FROM ops_source_watermarks WHERE fuente = :f",
        {"f": fuente}).first()
    rec = spark.sql(
        "SELECT batch_id, total_fuente, total_lago, diferencia, estado, detalle "
        "FROM ops_reconciliation WHERE fuente = :f ORDER BY verificado_en DESC LIMIT 1",
        {"f": fuente}).first()
    return {"fuente": fuente,
            "watermark": str(wm["watermark"]) if wm else None,
            "watermark_batch": wm["batch_id"] if wm else None,
            "ultima_reconciliacion": rec.asDict() if rec else None}

# COMMAND ----------

TOOLS_SRC = [
    fn("get_ingestion_history",
       "Devuelve cómo salió la extracción desde las fuentes externas (API, base de datos) para un "
       "lote: estado (SUCCESS, INCOMPLETE, SOURCE_DOWN), filas, páginas, reintentos, código HTTP y "
       "mensaje de error.",
       BATCH, ["batch_id"]),
    fn("get_source_state",
       "Devuelve el watermark actual de una fuente y el resultado de la última reconciliación "
       "contra los totales de la fuente.",
       {"fuente": {"type": "string", "description": "orders o customers"}}, []),
]
TOOLS = TOOLS + TOOLS_SRC
```

### Notebook `14_runbooks_src`

```python
# Databricks notebook source
RUNBOOKS_SRC = [
    ("RB-10", "La fuente no responde",
     "ops_ingestion_runs con estado SOURCE_DOWN y http_status 500, 502, 503 o 504. Hubo varios "
     "reintentos y ninguno funcionó. No hay filas para ese lote.",
     "1) Verificar el estado del servicio de la fuente. 2) No cargar nada. 3) Reintentar la "
     "extracción más tarde; si persiste, avisar al dueño de la fuente.",
     "RETRY_INGESTION"),
    ("RB-11", "La fuente nos está limitando (rate limit)",
     "La ingesta terminó con estado SUCCESS pero con reintentos y http_status 429. La corrida "
     "tardó bastante más de lo habitual.",
     "1) Bajar el tamaño de página o la frecuencia. 2) Respetar el encabezado Retry-After. "
     "3) Si hace falta más volumen, pedir a la fuente un límite mayor.",
     "REDUCE_INGESTION_RATE"),
    ("RB-12", "Credencial vencida o inválida",
     "ops_ingestion_runs con estado SOURCE_DOWN y http_status 401 o 403, y cero reintentos "
     "porque el error no es reintentable. La fuente está disponible.",
     "1) No reintentar: no se arregla solo. 2) Rotar el token o la contraseña en el gestor de "
     "secretos. 3) Volver a ejecutar la extracción después de rotarla.",
     "ROTATE_CREDENTIALS"),
    ("RB-13", "Extracción incompleta (paginación)",
     "ops_ingestion_runs con estado INCOMPLETE. El mensaje de error compara el total informado "
     "por la fuente con la cantidad de filas recibidas y no coinciden.",
     "1) No cargar un lote incompleto. 2) Reintentar la extracción completa. 3) Si se repite, "
     "revisar la paginación y el orden de la consulta en la fuente.",
     "RETRY_INGESTION"),
    ("RB-14", "Filas borradas físicamente en la fuente",
     "La reconciliación muestra que el lago tiene MÁS filas que la fuente. No hay errores de "
     "ingesta ni controles de calidad en FAIL. La ingesta incremental no puede ver borrados "
     "físicos.",
     "1) No borrar nada por cuenta propia. 2) Obtener la lista de claves vigentes en la fuente y "
     "marcar en el lago las que ya no existen. 3) Pedir a la fuente que use borrado lógico.",
     "RECONCILE_DELETES"),
    ("RB-15", "Cambio de tipo o de esquema en la base de origen",
     "Los controles de calidad fallan por tipos (bad_type_rate) aunque la ingesta fue exitosa, o "
     "aparecen columnas nuevas o renombradas en bronze_raw_api.",
     "1) Comparar el esquema actual con el contrato de datos. 2) No forzar conversiones silenciosas. "
     "3) Confirmar el cambio con el dueño de la fuente antes de adaptar el pipeline.",
     "REQUEST_SOURCE_RESEND"),
]

schema = "runbook_id string, title string, symptoms string, steps string, safe_action string"
spark.createDataFrame(RUNBOOKS + RUNBOOKS_SRC, schema) \
    .write.mode("overwrite").saveAsTable("ops_runbooks")
print("Runbooks totales:", spark.table("ops_runbooks").count())
```

### Notebook `15_reconcile`

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

import datetime as dt
import json
import urllib.request


def totales_fuente_desde_json(batch_id):
    """Modo puente: lee los totales que el recolector guardó junto a los datos."""
    with open(f"{LANDING}/raw/{batch_id}/orders_meta.json") as f:
        meta = json.load(f)
    return {"orders_total": meta.get("total_informado")}


def reconciliar(batch_id, total_fuente, fuente="orders"):
    """Compara el total de la fuente contra el total vigente en el lago y lo registra."""
    total_lago = spark.sql(
        "SELECT count(*) AS n FROM silver_orders_src WHERE is_deleted = false").first()["n"]
    diferencia = (total_lago or 0) - (total_fuente or 0)
    if diferencia == 0:
        estado, detalle = "OK", "La fuente y el lago coinciden."
    elif diferencia > 0:
        estado = "EXTRA_EN_LAGO"
        detalle = (f"El lago tiene {diferencia} filas de más: probable borrado físico en la fuente "
                   "que la ingesta incremental no puede ver.")
    else:
        estado = "FALTAN_EN_LAGO"
        detalle = (f"Faltan {-diferencia} filas: extracción incompleta, watermark adelantado o "
                   "una carga que no terminó.")

    schema = ("batch_id string, fuente string, total_fuente bigint, total_lago bigint, "
              "diferencia bigint, estado string, detalle string, verificado_en timestamp")
    spark.createDataFrame(
        [(batch_id, fuente, total_fuente, total_lago, diferencia, estado, detalle,
          dt.datetime.utcnow())], schema).write.mode("append").saveAsTable("ops_reconciliation")
    print(f"{estado}: fuente={total_fuente} lago={total_lago} diferencia={diferencia}")
    return estado

# COMMAND ----------

def marcar_borrados_en_lago(claves_vigentes):
    """Marca como borradas las filas del lago que ya no existen en la fuente.
    Se ejecuta SOLO tras aprobar una propuesta RECONCILE_DELETES."""
    spark.createDataFrame([(k,) for k in claves_vigentes], "order_id string") \
        .createOrReplaceTempView("vigentes")
    spark.sql("""
        MERGE INTO silver_orders_src AS d
        USING (SELECT order_id FROM silver_orders_src
               WHERE is_deleted = false
                 AND order_id NOT IN (SELECT order_id FROM vigentes)) AS faltantes
          ON d.order_id = faltantes.order_id
        WHEN MATCHED THEN UPDATE SET d.is_deleted = true, d.merged_at = current_timestamp()
    """)
    print("Marcadas como borradas:",
          spark.table("silver_orders_src").where("is_deleted").count())
```


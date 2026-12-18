# Databricks notebook source
# MAGIC %run ./11_fuente_postgres

# COMMAND ----------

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

# COMMAND ----------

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

# COMMAND ----------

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

# COMMAND ----------

def activar_caos(modo, veces=1, admin_token=None):
    """El equivalente a POST /admin/chaos: la API falla de esta forma en las próximas `veces` peticiones."""
    if admin_token != dbutils.secrets.get(SCOPE, "api_admin_token"):
        return Respuesta(403, {"detail": "Forbidden"})
    if modo not in MODOS:
        return Respuesta(400, {"detail": f"mode debe ser uno de {MODOS}"})
    caos = {"mode": modo, "remaining": 0 if modo == "off" else int(veces)}
    _guardar_caos(caos)
    return Respuesta(200, {"chaos": caos})

# Databricks notebook source
# MAGIC %run ./12_api_simulada

# COMMAND ----------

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

# COMMAND ----------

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

# COMMAND ----------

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

# COMMAND ----------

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

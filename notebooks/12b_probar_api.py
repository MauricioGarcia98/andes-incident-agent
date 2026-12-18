# Databricks notebook source
# MAGIC %run ./12_api_simulada

# COMMAND ----------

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

# COMMAND ----------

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

# COMMAND ----------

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

# COMMAND ----------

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

# COMMAND ----------

dbutils.notebook.exit(json.dumps({"aprobadas": sum(p["ok"] for p in pruebas), "total": len(pruebas),
                                  "pruebas": pruebas}, default=str, ensure_ascii=False))

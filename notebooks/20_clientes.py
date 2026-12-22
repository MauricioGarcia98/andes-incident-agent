# Databricks notebook source
# MAGIC %run ./14_incremental

# COMMAND ----------

# Fase 20: cambios de clientes en la fuente y su ingesta incremental (misma receta que los pedidos).
import time


def mutar_clientes(mudanzas=5, seed=None):
    """Simula clientes que se mudan: cambia la ciudad y el updated_at en Neon. Devuelve quién se mudó y a dónde."""
    rnd = random.Random(seed)
    with conectar() as con:
        ids = [r[0] for r in con.execute("SELECT customer_id FROM customers ORDER BY customer_id").fetchall()]
        cambios = []
        for cid in rnd.sample(ids, mudanzas):
            vieja = con.execute("SELECT city FROM customers WHERE customer_id = %s", (cid,)).fetchone()[0]
            nueva = rnd.choice([c for c in CITIES if c != vieja])
            con.execute("UPDATE customers SET city = %s, updated_at = now() WHERE customer_id = %s", (nueva, cid))
            cambios.append({"customer_id": cid, "de": vieja, "a": nueva})
    return cambios


def recolectar_clientes(batch_id):
    """Trae los clientes cambiados desde el watermark de 'customers' y deja raw/<lote>/customers.json."""
    desde = get_watermark("customers")
    resumen = recolectar(batch_id, updated_since=desde.isoformat(), fuentes=(("customers", "/customers"),))
    cargar_resumen_ingesta(batch_id)
    r = resumen["customers"]
    if r["estado"] != "SUCCESS":
        return {"batch_id": batch_id, "estado": r["estado"], "desde": desde.isoformat()}
    filas = json.load(open(f"{RAW}/{batch_id}/customers.json"))
    maximo = max((f["updated_at"] for f in filas), default=None)
    mensaje = (set_watermark("customers", dt.datetime.fromisoformat(maximo), batch_id) if maximo
               else "lote vacío: watermark sin cambios")
    return {"batch_id": batch_id, "estado": "SUCCESS", "desde": desde.isoformat(), "filas": len(filas),
            "watermark": mensaje}


def correr_pipeline(pipeline_id, timeout_s=900):
    """Dispara una actualización del pipeline declarativo y espera a que termine."""
    upd = w.pipelines.start_update(pipeline_id=pipeline_id).update_id
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        estado = w.pipelines.get_update(pipeline_id=pipeline_id, update_id=upd).update.state.value
        if estado in ("COMPLETED", "FAILED", "CANCELED"):
            return {"estado": estado, "segundos": round(time.time() - t0)}
        time.sleep(10)
    return {"estado": "TIMEOUT", "segundos": timeout_s}

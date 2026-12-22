# Databricks notebook source
# MAGIC %run ./14_incremental

# COMMAND ----------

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

# COMMAND ----------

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

# COMMAND ----------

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

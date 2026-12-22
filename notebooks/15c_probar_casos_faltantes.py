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

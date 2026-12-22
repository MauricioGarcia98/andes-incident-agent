# Databricks notebook source
# MAGIC %run ./16_agente_fuentes

# COMMAND ----------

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

# COMMAND ----------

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

# COMMAND ----------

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

# COMMAND ----------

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

# COMMAND ----------

dbutils.notebook.exit(json.dumps({"metricas": metricas, "detalle": detalle, "regresion": regresion,
                                  "cortado_por_cuota": cortado}, default=str, ensure_ascii=False))

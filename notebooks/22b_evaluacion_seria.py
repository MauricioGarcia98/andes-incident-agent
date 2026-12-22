# Databricks notebook source
# MAGIC %run ./22_agente_v3

# COMMAND ----------

# Fase 22b: evaluación con repeticiones y versiones. Cada investigación usa el modelo (~12 mil tokens).
dbutils.widgets.text("PROMPT", "v2")          # v1 | v2  (del registro de prompts de MLflow)
dbutils.widgets.text("RUNBOOKS", "v2")        # v1 | v2
dbutils.widgets.text("REPETICIONES", "3")
dbutils.widgets.text("CASOS", "todos")        # 'todos' = los 7 S + 2 de la v1 que se cruzan con RB-06
PROMPT, RB_VER = dbutils.widgets.get("PROMPT"), dbutils.widgets.get("RUNBOOKS")
REPS = int(dbutils.widgets.get("REPETICIONES"))

versiones = registrar_prompts()
usar_prompt(versiones[PROMPT])
rb = usar_runbooks(RB_VER)
print("prompt", PROMPT, "= versión MLflow", versiones[PROMPT], "| runbooks", RB_VER, [r.title for r in rb])

esperado = {r["batch_id"]: (r["fault"], r["expected_root_cause"], r["expected_action"])
            for r in spark.table("ops_scenarios_fuentes").collect()}
for r in spark.sql("""SELECT batch_id, fault, expected_root_cause, expected_action FROM ops_scenarios
                      WHERE batch_id IN ('B-20261116-bad', 'B-20261112-dup')""").collect():
    esperado[r["batch_id"]] = (r["fault"], r["expected_root_cause"], r["expected_action"])
casos = sorted(esperado) if dbutils.widgets.get("CASOS") == "todos" else dbutils.widgets.get("CASOS").split(",")
print(len(casos), "casos x", REPS, "repeticiones")

# COMMAND ----------

import mlflow

detalle, cortado = [], None
for rep in range(1, REPS + 1):
    for b in casos:
        try:
            o = investigate(b, dry_run=True)
        except Exception as e:
            if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                cortado = str(e)[:300]
                break
            raise
        falla, causa, accion = esperado[b]
        detalle.append({"rep": rep, "batch_id": b, "falla": falla, "esperado": f"{causa}/{accion}",
                        "agente": f'{o["root_cause"]}/{o["action"]}',
                        "ok": o["root_cause"] == causa and o["action"] == accion,
                        "causa_ok": o["root_cause"] == causa, "tokens": o["prompt_tokens"] + o["completion_tokens"],
                        "herramientas": ",".join(o["tools_called"]), "nombres_rotos": o["nombres_rotos"],
                        "outcome": o["outcome"], "evidencia": o["evidence"][:250]})
        d = detalle[-1]
        print("OK   " if d["ok"] else "FALLA", rep, b, d["falla"], "->", d["agente"], d["tokens"])
    if cortado:
        break

# COMMAND ----------

# Resumen: media y RANGO entre repeticiones (con temperature=0 igual varía: lo medimos en la Fase 16).
por_rep = {}
for d in detalle:
    por_rep.setdefault(d["rep"], []).append(d["ok"])
aciertos_rep = {r: sum(v) / len(v) for r, v in por_rep.items()}
por_caso = {}
for d in detalle:
    por_caso.setdefault(d["batch_id"], []).append(d["ok"])
resumen = {"prompt": PROMPT, "prompt_version_mlflow": versiones[PROMPT], "runbooks": RB_VER, "n": len(detalle),
           "acierto_medio": round(sum(d["ok"] for d in detalle) / max(len(detalle), 1), 3),
           "acierto_min_rep": round(min(aciertos_rep.values()), 3) if aciertos_rep else None,
           "acierto_max_rep": round(max(aciertos_rep.values()), 3) if aciertos_rep else None,
           "tokens_prom": round(sum(d["tokens"] for d in detalle) / max(len(detalle), 1)),
           "tokens_total": sum(d["tokens"] for d in detalle),
           "por_caso": {b: f"{sum(v)}/{len(v)}" for b, v in por_caso.items()}}
print(resumen)

sistema = f"v3_prompt{PROMPT}_rb{RB_VER}"
filas = [(sistema, MODEL, "acierto", float(aciertos_rep[r]), len(por_rep[r]), dt.datetime.now(dt.timezone.utc))
         for r in aciertos_rep]
filas.append((sistema, MODEL, "tokens_prom", float(resumen["tokens_prom"]), resumen["n"], dt.datetime.now(dt.timezone.utc)))
spark.createDataFrame(filas, "system string, model string, metric string, value double, n int, ts timestamp") \
     .write.mode("append").saveAsTable("ops_eval_results")

with mlflow.start_run(run_name=f"eval_{sistema}"):
    mlflow.log_params({"prompt": PROMPT, "prompt_version": versiones[PROMPT], "runbooks": RB_VER,
                       "modelo": MODEL, "repeticiones": REPS, "casos": len(casos)})
    mlflow.log_metrics({k: v for k, v in resumen.items() if isinstance(v, (int, float)) and v is not None})

usar_runbooks("v2")      # dejar la tabla en la versión ADOPTADA (decidida con estos números: ver la guía, 22.4)
dbutils.notebook.exit(json.dumps({"resumen": resumen, "detalle": detalle, "cortado": cortado},
                                 default=str, ensure_ascii=False))

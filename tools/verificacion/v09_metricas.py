# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# Verificación Fase 9: las mismas consultas de 09_metrics (sin %sql, como irían al dashboard), devueltas en JSON.
import json
Q = {
 "consumo_por_dia": """SELECT date(started_at) AS dia, count(*) AS incidentes, round(avg(duration_s), 1) AS segundos_promedio,
       round(avg(steps), 1) AS herramientas_promedio, sum(prompt_tokens + completion_tokens) AS tokens_totales,
       round(100 * avg(CASE WHEN outcome = 'PROPOSED' THEN 1 ELSE 0 END), 1) AS pct_con_propuesta
FROM ops_agent_audit GROUP BY 1 ORDER BY 1""",
 "propuestas_por_estado": """SELECT root_cause, status, count(*) AS cantidad FROM ops_incident_proposals
GROUP BY root_cause, status ORDER BY root_cause, status""",
 "tiempo_revision": """SELECT root_cause, action, status,
       round((unix_timestamp(reviewed_at) - unix_timestamp(created_at)) / 60, 1) AS minutos_hasta_revision
FROM ops_incident_proposals WHERE reviewed_at IS NOT NULL ORDER BY created_at""",
 "evaluaciones": """SELECT ts, system, model, metric, round(value, 3) AS value, n FROM ops_eval_results
WHERE metric IN ('root_cause_correct', 'action_correct') ORDER BY ts DESC, system""",
}
out = {k: [r.asDict() for r in spark.sql(q).collect()] for k, q in Q.items()}
a = spark.sql("SELECT avg(prompt_tokens) p, avg(completion_tokens) c, count(*) n, avg(duration_s) s, percentile(duration_s, 0.5) mediana FROM ops_agent_audit").first().asDict()
out["promedios_audit"] = a
dbutils.notebook.exit(json.dumps(out, default=str))

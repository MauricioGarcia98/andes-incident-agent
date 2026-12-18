# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# Fase 22c: monitoreo en el tiempo. Una VISTA (no copia datos: siempre muestra lo último) por día con
# lo que hizo el agente en producción (ops_agent_audit) y cómo le fue en las evaluaciones (ops_eval_results).
spark.sql("""
CREATE OR REPLACE VIEW ops_agent_monitoreo_diario
COMMENT 'Calidad y costo del agente por día (Fase 22c). Lo lee la alerta SQL y el dashboard.'
AS
WITH prod AS (
  SELECT date(started_at) AS dia,
         count(*) AS investigaciones,
         round(avg(prompt_tokens + completion_tokens)) AS tokens_promedio,
         sum(prompt_tokens + completion_tokens) AS tokens_total,
         count_if(outcome <> 'PROPOSED') AS sin_propuesta,
         round(avg(duration_s), 1) AS segundos_promedio
  FROM ops_agent_audit GROUP BY date(started_at)),
eval AS (
  SELECT date(ts) AS dia,
         round(min(CASE WHEN metric IN ('acierto', 'ambas') THEN value END), 3) AS acierto_minimo_eval,
         round(max(CASE WHEN metric IN ('tokens_prom', 'tokens_promedio', 'avg_tokens') THEN value END)) AS tokens_max_eval
  FROM ops_eval_results GROUP BY date(ts))
SELECT coalesce(p.dia, e.dia) AS dia, p.investigaciones, p.tokens_promedio, p.tokens_total, p.sin_propuesta,
       p.segundos_promedio, e.acierto_minimo_eval, e.tokens_max_eval
FROM prod p FULL OUTER JOIN eval e ON p.dia = e.dia
""")
display(spark.sql("SELECT * FROM ops_agent_monitoreo_diario ORDER BY dia DESC"))
import json
filas = [r.asDict() for r in spark.sql("SELECT * FROM ops_agent_monitoreo_diario ORDER BY dia DESC LIMIT 5").collect()]
dbutils.notebook.exit(json.dumps(filas, default=str))

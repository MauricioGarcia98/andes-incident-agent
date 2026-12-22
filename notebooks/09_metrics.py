# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT date(started_at)                               AS dia,
# MAGIC        count(*)                                       AS incidentes,
# MAGIC        round(avg(duration_s), 1)                      AS segundos_promedio,
# MAGIC        round(avg(steps), 1)                           AS herramientas_promedio,
# MAGIC        sum(prompt_tokens + completion_tokens)         AS tokens_totales,
# MAGIC        round(100 * avg(CASE WHEN outcome = 'PROPOSED' THEN 1 ELSE 0 END), 1) AS pct_con_propuesta
# MAGIC FROM ops_agent_audit
# MAGIC GROUP BY 1
# MAGIC ORDER BY 1

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT root_cause, status, count(*) AS cantidad
# MAGIC FROM ops_incident_proposals
# MAGIC GROUP BY root_cause, status
# MAGIC ORDER BY root_cause, status

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT root_cause, action, status,
# MAGIC        round((unix_timestamp(reviewed_at) - unix_timestamp(created_at)) / 60, 1) AS minutos_hasta_revision
# MAGIC FROM ops_incident_proposals
# MAGIC WHERE reviewed_at IS NOT NULL
# MAGIC ORDER BY created_at

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT ts, system, model, metric, round(value, 3) AS value, n
# MAGIC FROM ops_eval_results
# MAGIC WHERE metric IN ('root_cause_correct', 'action_correct')
# MAGIC ORDER BY ts DESC, system

# COMMAND ----------

import pandas as pd

# Completá con los precios OFICIALES por millón de tokens del modelo que usás (cambian con el tiempo).
# Si usás Free Edition el costo real es 0, pero calculá igual el "costo teórico": es el dato que interesa.
# Fuente: databricks.com/product/pricing/foundation-model-serving (consultada 2026-12-17), tabla "Pay Per Token":
# GPT-OSS-20B = 1.000 DBU por 1M tokens de entrada y 4.286 DBU por 1M de salida; 0,07 USD por DBU en la región base.
# (Llama 3.3 70B: 7.143 y 21.429 DBU). Revisá la página: los precios cambian.
USD_POR_DBU = 0.07
PRECIO_ENTRADA_USD_POR_M = 1.000 * USD_POR_DBU
PRECIO_SALIDA_USD_POR_M = 4.286 * USD_POR_DBU

df = spark.table("ops_agent_audit").toPandas()
print("Investigaciones registradas:", len(df))
print("Promedio de tokens de entrada:", round(df["prompt_tokens"].mean()) if len(df) else 0)
print("Promedio de tokens de salida :", round(df["completion_tokens"].mean()) if len(df) else 0)

if PRECIO_ENTRADA_USD_POR_M is None or PRECIO_SALIDA_USD_POR_M is None:
    print("Completá los dos precios para calcular el costo por incidente.")
elif len(df):
    costo = (df["prompt_tokens"] * PRECIO_ENTRADA_USD_POR_M +
             df["completion_tokens"] * PRECIO_SALIDA_USD_POR_M) / 1_000_000
    print("Costo promedio por incidente (USD):", round(costo.mean(), 5))

# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./05_tools

# COMMAND ----------

# MAGIC %run ./06_agent

# COMMAND ----------

def un_lote(falla):
    fila = spark.sql(
        "SELECT batch_id FROM ops_scenarios WHERE fault = :f ORDER BY batch_id LIMIT 1",
        {"f": falla}).first()
    return fila["batch_id"]


lote = un_lote("schema_drift")
resultado = investigate(lote, dry_run=True)
print(json.dumps(resultado, indent=2, ensure_ascii=False))

# COMMAND ----------

lote = un_lote("late_data")
resultado = investigate(lote, dry_run=True)
print(resultado["root_cause"], "|", resultado["action"], "|", resultado["risk"] if "risk" in resultado else "")
print("Evidencia:", resultado["evidence"])

# COMMAND ----------

CANDIDATOS = ["databricks-gpt-oss-20b", "databricks-qwen3-next-80b-a3b-instruct",
              "databricks-meta-llama-3-3-70b-instruct"]

for m in CANDIDATOS:
    for falla in ["duplicates", "bad_type", "volume_drop"]:
        r = investigate(un_lote(falla), dry_run=True, model=m)
        print(f"{m:45s} {falla:12s} -> {r['root_cause']:14s} {r['action']:22s} "
              f"pasos={r['steps']} tokens={r['prompt_tokens'] + r['completion_tokens']} seg={r['duration_s']}")

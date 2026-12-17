# Databricks notebook source
# MAGIC %pip install -q openai httpx

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

from databricks.sdk import WorkspaceClient

w = WorkspaceClient()
endpoints = [e for e in w.serving_endpoints.list() if e.name.startswith("databricks-")]
for e in sorted(endpoints, key=lambda e: e.name):
    print(f"{e.name:55s} tarea: {getattr(e, 'task', None)}")

# COMMAND ----------

client = w.serving_endpoints.get_open_ai_client()
MODEL = "databricks-meta-llama-3-3-70b-instruct"

r = client.chat.completions.create(
    model=MODEL,
    messages=[{"role": "user", "content": "Respondé solo con la palabra: hola"}],
    max_tokens=300,
)
print(r.choices[0].message.content)
print("Tokens usados:", r.usage)

# COMMAND ----------

tools_test = [{
    "type": "function",
    "function": {
        "name": "obtener_hora",
        "description": "Devuelve la hora actual.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
}]

r = client.chat.completions.create(
    model=MODEL,
    messages=[{"role": "user", "content": "¿Qué hora es? Usá la herramienta."}],
    tools=tools_test,
)
print(r.choices[0].message.tool_calls)

# COMMAND ----------

EMB_MODEL = "databricks-qwen3-embedding-0-6b"

e = client.embeddings.create(model=EMB_MODEL, input=["hola mundo", "chau mundo"])
print(len(e.data), "vectores de", len(e.data[0].embedding), "números cada uno")

# Databricks notebook source
# Se ejecuta UNA vez. Guarda la conexión a Neon en el scope de secretos "andes".
# Completá las cuatro cajitas de arriba (widgets) y ejecutá las dos celdas.
# La contraseña que pongas acá es PROVISORIA: el notebook 11b la cambia por una al azar
# que nadie ve, así que aunque quede escrita en la cajita deja de servir enseguida.
dbutils.widgets.text("PG_HOST", "")
dbutils.widgets.text("PG_DB", "andes")
dbutils.widgets.text("PG_USER", "andes_ingest")
dbutils.widgets.text("PG_PASSWORD_PROVISORIA", "")

# COMMAND ----------

from databricks.sdk import WorkspaceClient

w = WorkspaceClient()
SCOPE = "andes"
if SCOPE not in [s.name for s in w.secrets.list_scopes()]:
    w.secrets.create_scope(scope=SCOPE)

valores = {"pg_host": dbutils.widgets.get("PG_HOST").strip(),
           "pg_db": dbutils.widgets.get("PG_DB").strip(),
           "pg_user": dbutils.widgets.get("PG_USER").strip(),
           "pg_password": dbutils.widgets.get("PG_PASSWORD_PROVISORIA").strip()}
faltan = [k for k, v in valores.items() if not v]
assert not faltan, f"Completá las cajitas: {faltan}"

for clave, valor in valores.items():
    w.secrets.put_secret(scope=SCOPE, key=clave, string_value=valor)

# Solo mostramos QUÉ se guardó y cuánto mide, nunca el contenido.
print({s.key: len(valores[s.key]) for s in w.secrets.list_secrets(SCOPE) if s.key in valores})
dbutils.notebook.exit("secretos guardados: " + ", ".join(sorted(valores)))

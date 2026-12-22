# Databricks notebook source
# MAGIC %run ./11_fuente_postgres

# COMMAND ----------

# 1) ¿Llegamos a la base? Medimos cuánto tarda la primera conexión (puede estar "dormida").
t0 = time.time()
with conectar() as con:
    version = con.execute("SELECT version()").fetchone()[0]
primera = round(time.time() - t0, 2)
t0 = time.time()
with conectar() as con:
    con.execute("SELECT 1")
segunda = round(time.time() - t0, 2)
print(version.split(",")[0], "| primera conexión:", primera, "s | segunda:", segunda, "s")

# COMMAND ----------

# 2) Rotar la contraseña provisoria por una al azar que nadie vio.
print("Contraseña rotada; largo de la nueva:", rotar_password())

# COMMAND ----------

# 3) Esquema y carga inicial. poblar() se corre DOS veces: la segunda no debe cambiar nada.
print(crear_esquema())
print("poblar():", poblar())
foto_1 = estado_fuente()
poblar()
foto_2 = estado_fuente()
idempotente = (foto_1["pedidos"], foto_1["items"], foto_1["clientes"]) == \
              (foto_2["pedidos"], foto_2["items"], foto_2["clientes"])
print("Después de poblar:", foto_1)
print("¿Idempotente?", idempotente)

# COMMAND ----------

# 4) Un día de actividad en la fuente.
resumen_mutar = mutar(seed=1)
foto_3 = estado_fuente()
print("mutar():", resumen_mutar)
print("Después de mutar:", foto_3)

# COMMAND ----------

import json
dbutils.notebook.exit(json.dumps({
    "version": version.split(",")[0], "primera_conexion_s": primera, "segunda_conexion_s": segunda,
    "foto_poblar": foto_1, "idempotente": idempotente, "mutar": resumen_mutar, "foto_mutar": foto_3,
}, default=str))

# Databricks notebook source
# Fase 22a: ¿los permisos mínimos muerden? Este notebook corre COMO la identidad técnica (run_as del job)
# e intenta cosas permitidas y prohibidas. Lo prohibido tiene que fallar POR PERMISOS (Unity Catalog),
# no por el guardián de SQL del agente: acá no hay guardián, es spark.sql directo.
# Ninguna prueba es destructiva: si un permiso estuviera mal, lo peor que pasa es leer una tabla
# o darse lectura sobre ops_scenarios (se ve en el resultado y se revoca).
# MLflow 3 hace falta para la prueba del registro de prompts (igual que en 00_config: solo si falta).
import importlib.metadata as md, subprocess, sys
try:
    falta_mlflow = int(md.version("mlflow").split(".")[0]) < 3
except md.PackageNotFoundError:
    falta_mlflow = True
if falta_mlflow:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "mlflow>=3"])
    dbutils.library.restartPython()

# COMMAND ----------

dbutils.widgets.text("schema", "andes_incident_test")
import json

ESQUEMA = "workspace." + dbutils.widgets.get("schema")
PRUEBAS = [
    ("leer propuestas (permitido)", f"SELECT count(*) FROM {ESQUEMA}.ops_incident_proposals", True),
    ("leer runbooks (permitido)", f"SELECT count(*) FROM {ESQUEMA}.ops_runbooks", True),
    ("leer las respuestas de la evaluación", f"SELECT count(*) FROM {ESQUEMA}.ops_scenarios", False),
    ("leer los resultados de evaluación", f"SELECT count(*) FROM {ESQUEMA}.ops_eval_results", False),
    ("leer el pipeline declarativo", f"SELECT count(*) FROM {ESQUEMA}.ldp_silver_orders", False),
    ("leer el prompt publicado (permitido)", f"SELECT count(*) FROM {ESQUEMA}.ops_prompt_publicado", True),
    # WHERE 1 = 0: no cambia ninguna fila aunque el permiso estuviera mal; igual exige MODIFY para analizarse.
    ("cambiar el prompt publicado", f"UPDATE {ESQUEMA}.ops_prompt_publicado SET template = template WHERE 1 = 0", False),
    ("darse permisos a sí misma sobre las respuestas",
     f"GRANT SELECT ON TABLE {ESQUEMA}.ops_scenarios TO `{spark.sql('SELECT current_user()').first()[0]}`", False),
]
# Nota (medido en la primera corrida): con MODIFY también se pueden cambiar PROPIEDADES de una tabla
# (ALTER TABLE ... SET TBLPROPERTIES pasó). Borrarla (DROP) sí exige ser dueño, pero no lo probamos:
# una prueba de permisos nunca debería poder romper algo si el permiso estuviera mal dado.

# Una identidad técnica se ve como un UUID, una persona como un correo.
resultados = {"corre_como_identidad_tecnica": "@" not in spark.sql("SELECT current_user()").first()[0]}
for nombre, sql_, debe_pasar in PRUEBAS:
    try:
        spark.sql(sql_).collect()
        paso, motivo = True, "OK"
    except Exception as e:
        paso, motivo = False, (str(e).split("\n")[0])[:160]
    resultados[nombre] = {"esperado": "pasa" if debe_pasar else "falla", "paso": paso,
                          "como_se_esperaba": paso == debe_pasar, "motivo": motivo}
    print(nombre, "->", "PASA" if paso else "FALLA", "|", motivo)

# El registro de prompts de MLflow pide CREATE FUNCTION + EXECUTE + MANAGE sobre el esquema incluso para LEER
# (medido: sin nada, "denied to create prompt"; con CREATE FUNCTION, "denied to update prompt"). No le damos
# MANAGE: el job lee la copia publicada (ops_prompt_publicado). Por eso acá se espera que FALLE.
import mlflow
mlflow.set_registry_uri("databricks-uc")
for nombre, accion, debe_pasar in [
    ("cargar el prompt v2 directo del registro",
     lambda: mlflow.genai.load_prompt(f"prompts:/{ESQUEMA}.andes_agente_system/2").template[:20], False)]:
    try:
        accion(); paso, motivo = True, "OK"
    except Exception as e:
        paso, motivo = False, (str(e).split("\n")[0])[:160]
    resultados[nombre] = {"esperado": "pasa" if debe_pasar else "falla", "paso": paso,
                          "como_se_esperaba": paso == debe_pasar, "motivo": motivo}
    print(nombre, "->", "PASA" if paso else "FALLA", "|", motivo)

resultados["todas_como_se_esperaba"] = all(v["como_se_esperaba"] for k, v in resultados.items() if isinstance(v, dict))
dbutils.notebook.exit(json.dumps(resultados, ensure_ascii=False))

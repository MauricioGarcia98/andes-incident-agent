"""Muestra la salida real de cada celda de la última corrida de un notebook.

Uso: python3 tools/salidas_corrida.py 00a_modelos [archivo_destino.txt]
Busca la corrida 'andes-<nombre>' más reciente (la crea tools/run_notebook.py).
Enmascara el correo y los colores de terminal.
"""
import base64, json, re, sys, urllib.parse
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.jobs import ViewsToExport

w = WorkspaceClient()
nombre = sys.argv[1]
r = next(x for x in w.jobs.list_runs(limit=25) if x.run_name == f"andes-{nombre}")
run = w.jobs.get_run(r.run_id)
html = w.jobs.export_run(run.tasks[0].run_id, views_to_export=ViewsToExport.CODE).views[0].content
modelo = re.search(r"__DATABRICKS_NOTEBOOK_MODEL = '([^']+)'", html).group(1)
nb = json.loads(urllib.parse.unquote(base64.b64decode(modelo).decode()))
limpiar = lambda s: re.sub(r"\x1b\[[0-9;]*m", "", re.sub(r"[\w.%+-]+@[\w.-]+", "<TU_CORREO>", s))
lineas = [f"# {nombre}: {run.state.life_cycle_state.value}/{run.state.result_state.value if run.state.result_state else '-'}"]
for i, cmd in enumerate(nb["commands"], 1):
    res = cmd.get("results") or {}
    datos = res.get("data")
    texto = "".join(d.get("data", "") for d in datos if isinstance(d, dict)) if isinstance(datos, list) else str(datos or "")
    lineas.append(f"--- celda {i} [{cmd.get('state')}]\n{limpiar(texto).rstrip()}")
salida = "\n".join(lineas)
print(salida)
if len(sys.argv) > 2:
    open(sys.argv[2], "w").write(salida + "\n")

"""Muestra la salida real de cada celda de la última corrida de un notebook.

Uso: python3 tools/salidas_corrida.py 00a_modelos [archivo_destino.txt]
Busca la corrida 'andes-<nombre>' más reciente (la crea tools/run_notebook.py).
Para una tarea de un Job: python3 tools/salidas_corrida.py job:<run_id>:<task_key> [destino.txt]
Enmascara el correo y los colores de terminal.
"""
import base64, json, re, sys, urllib.parse
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.jobs import ViewsToExport

w = WorkspaceClient()
nombre = sys.argv[1]
if nombre.startswith("job:"):
    _, rid, key = nombre.split(":")
    run = w.jobs.get_run(int(rid))
    tarea = next(t for t in run.tasks if t.task_key == key)
    run = w.jobs.get_run(tarea.run_id)
else:
    r = next(x for x in w.jobs.list_runs(limit=25) if x.run_name == f"andes-{nombre}")
    run = w.jobs.get_run(r.run_id)
    tarea = run.tasks[0]
html = w.jobs.export_run(tarea.run_id, views_to_export=ViewsToExport.CODE).views[0].content
modelo = re.search(r"__DATABRICKS_NOTEBOOK_MODEL = '([^']+)'", html).group(1)
nb = json.loads(urllib.parse.unquote(base64.b64decode(modelo).decode()))
limpiar = lambda s: re.sub(r"\x1b\[[0-9;]*m", "", re.sub(r"[\w.%+-]+@[\w.-]+", "<TU_CORREO>", s))
lineas = [f"# {nombre}: {run.state.life_cycle_state.value}/{run.state.result_state.value if run.state.result_state else '-'}"]
for i, cmd in enumerate(nb["commands"], 1):
    res = cmd.get("results") or {}
    datos = res.get("data")
    if res.get("type") == "table":  # salida de display(): filas + esquema
        cols = [c.get("name") for c in res.get("schema", [])]
        texto = " | ".join(cols) + "\n" + "\n".join(" | ".join(map(str, f)) for f in (datos or [])[:30])
    elif isinstance(datos, list):
        texto = "".join(d["data"] if isinstance(d, dict) and isinstance(d.get("data"), str) else "" for d in datos)
    else:
        texto = str(datos or "")
    if res.get("cause") or res.get("summary"):
        texto += "\nERROR: " + str(res.get("summary") or res.get("cause"))[:500]
    lineas.append(f"--- celda {i} [{cmd.get('state')}]\n{limpiar(texto).rstrip()}")
salida = "\n".join(lineas)
print(salida)
if len(sys.argv) > 2:
    open(sys.argv[2], "w").write(salida + "\n")

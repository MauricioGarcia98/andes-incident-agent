"""Sube notebooks .py a la carpeta de prueba y ejecuta uno en serverless.

Uso: python3 tools/run_notebook.py notebooks/00a_modelos.py [otros.py que necesite por %run ...]
El primero es el que se ejecuta; los demás solo se suben (ej. 00_config para %run).
Parámetros opcionales para los widgets: PARAMS='{"CONFIGS": "con"}' (JSON en la variable de entorno).
Imprime estado, duración y lo que el notebook devuelva con dbutils.notebook.exit().
Lee DATABRICKS_HOST/DATABRICKS_TOKEN del entorno. Enmascara el correo en la salida.
"""
import base64, datetime, json, os, pathlib, re, sys, time
from databricks.sdk import WorkspaceClient
from databricks.sdk.service import jobs, workspace as ws

w = WorkspaceClient()
user = w.current_user.me().user_name
FOLDER = f"/Users/{user}/andes-incident-agent-test"
ANSI = re.compile(r"\x1b\[[0-9;]*m")
mask = lambda s: ANSI.sub("", re.sub(r"[\w.%+-]+@[\w.-]+", "<TU_CORREO>", str(s)))

files = [pathlib.Path(p) for p in sys.argv[1:]]
w.workspace.mkdirs(FOLDER)
for f in files:
    w.workspace.import_(path=f"{FOLDER}/{f.stem}", format=ws.ImportFormat.SOURCE,
                        language=ws.Language.PYTHON, overwrite=True,
                        content=base64.b64encode(f.read_bytes()).decode())
target = f"{FOLDER}/{files[0].stem}"
t0 = time.time()
waiter = w.jobs.submit(run_name=f"andes-{files[0].stem}", tasks=[jobs.SubmitTask(
    task_key="t", notebook_task=jobs.NotebookTask(notebook_path=target,
                                     base_parameters=json.loads(os.environ.get("PARAMS", "{}"))))])
try:
    run = waiter.result(timeout=datetime.timedelta(minutes=int(__import__("os").environ.get("TIMEOUT_MIN", "30"))))
except Exception as e:
    run = w.jobs.get_run(waiter.run_id)
print(f"notebook: {files[0].stem}  estado: {run.state.life_cycle_state.value}/"
      f"{run.state.result_state.value if run.state.result_state else '-'}  {time.time()-t0:.0f}s")
out = w.jobs.get_run_output(run.tasks[0].run_id)
if out.notebook_output and out.notebook_output.result:
    print("SALIDA:", mask(out.notebook_output.result))
if out.error:
    print("ERROR:", mask(out.error))
    print("TRACE (final):", mask((out.error_trace or "")[-2500:]))

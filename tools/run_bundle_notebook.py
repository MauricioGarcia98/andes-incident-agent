"""Ejecuta en serverless un notebook YA DESPLEGADO con el bundle (target dev) y muestra su salida.

Uso: python3 tools/run_bundle_notebook.py 21b_probar_contrato_yaml   (antes: databricks bundle deploy)
Sirve para los notebooks de la v3 que importan src/ (necesitan estar en la carpeta del bundle).
Parámetros opcionales: PARAMS='{"k": "v"}'. Enmascara el correo en la salida.
"""
import datetime, json, os, re, sys, time
from databricks.sdk import WorkspaceClient
from databricks.sdk.service import jobs

w = WorkspaceClient()
user = w.current_user.me().user_name
ruta = f"/Workspace/Users/{user}/andes-incident-agent-test/bundle/dev/files/notebooks/{sys.argv[1]}"
mask = lambda s: re.sub(r"\x1b\[[0-9;]*m", "", re.sub(r"[\w.%+-]+@[\w.-]+", "<TU_CORREO>", str(s)))
t0 = time.time()
waiter = w.jobs.submit(run_name=f"andes-{sys.argv[1]}", tasks=[jobs.SubmitTask(
    task_key="t", notebook_task=jobs.NotebookTask(notebook_path=ruta,
                                                  base_parameters=json.loads(os.environ.get("PARAMS", "{}"))))])
try:
    run = waiter.result(timeout=datetime.timedelta(minutes=int(os.environ.get("TIMEOUT_MIN", "30"))))
except Exception:
    run = w.jobs.get_run(waiter.run_id)
print(f"notebook: {sys.argv[1]}  estado: {run.state.life_cycle_state.value}/"
      f"{run.state.result_state.value if run.state.result_state else '-'}  {time.time()-t0:.0f}s")
out = w.jobs.get_run_output(run.tasks[0].run_id)
if out.notebook_output and out.notebook_output.result:
    print("SALIDA:", mask(out.notebook_output.result))
if out.error:
    print("ERROR:", mask(out.error))
    print("TRACE (final):", mask((out.error_trace or "")[-2500:]))

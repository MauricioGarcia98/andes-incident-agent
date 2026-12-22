"""Fase 10: crea (o actualiza) el Job `andes_incident_agent` con el SDK y opcionalmente lo ejecuta.

Es el equivalente en código de los pasos 10.1.1–10.1.6 de la guía (que Nahuel hace con clics).
Uso:
  python3 tools/crear_job.py                      -> sube los notebooks y crea/actualiza el Job
  python3 tools/crear_job.py run GATE=1.01 PASO=7 -> además lo ejecuta con esos parámetros y espera
  python3 tools/crear_job.py run GATE=1.01 PASO=14 SOLO=eval_gate -> ejecuta solo la tarea de la compuerta
Lee DATABRICKS_HOST/DATABRICKS_TOKEN del entorno. No escribe el correo en ningún archivo: lo pide al SDK.
"""
import base64, datetime, pathlib, re, sys, time
from databricks.sdk import WorkspaceClient
from databricks.sdk.service import jobs, workspace as ws

w = WorkspaceClient()
user = w.current_user.me().user_name
FOLDER = f"/Users/{user}/andes-incident-agent-test"
mask = lambda s: re.sub(r"[\w.%+-]+@[\w.-]+", "<TU_CORREO>", str(s))

NOTEBOOKS = ["00_config", "03_pipeline", "03b_run_all", "05_tools", "06_agent", "07a_investigate_pending", "08_eval"]
for nb in NOTEBOOKS:
    w.workspace.import_(path=f"{FOLDER}/{nb}", format=ws.ImportFormat.SOURCE, language=ws.Language.PYTHON,
                        overwrite=True, content=base64.b64encode(pathlib.Path(f"notebooks/{nb}.py").read_bytes()).decode())

# disable_auto_optimization: en serverless, Databricks reintenta por defecto una tarea que falla.
# Para la compuerta eso es malo (el resultado no cambia y gasta los tokens dos veces): lo apagamos.
tarea = lambda key, nb, dep=None: jobs.Task(
    task_key=key, notebook_task=jobs.NotebookTask(notebook_path=f"{FOLDER}/{nb}"),
    depends_on=[jobs.TaskDependency(task_key=dep)] if dep else None,
    disable_auto_optimization=(key != "run_pipeline_batches"))
spec = dict(
    name="andes_incident_agent",
    tasks=[tarea("run_pipeline_batches", "03b_run_all"),
           tarea("investigate_failures", "07a_investigate_pending", "run_pipeline_batches"),
           tarea("eval_gate", "08_eval", "investigate_failures")],
    parameters=[jobs.JobParameterDefinition(name="GATE", default="0.80"),
                jobs.JobParameterDefinition(name="PASO", default="1"),
                jobs.JobParameterDefinition(name="COMPARAR_MODELOS", default="no")],
    email_notifications=jobs.JobEmailNotifications(on_failure=[user]),
    max_concurrent_runs=1,
)
existentes = [j for j in w.jobs.list(name="andes_incident_agent")]
if existentes:
    job_id = existentes[0].job_id
    w.jobs.reset(job_id=job_id, new_settings=jobs.JobSettings(**spec))
    print("Job actualizado:", job_id)
else:
    job_id = w.jobs.create(**spec).job_id
    print("Job creado:", job_id)

if len(sys.argv) > 1 and sys.argv[1] == "run":
    args = [a for a in sys.argv[2:] if not a.startswith("SOLO=")]
    solo = [a[5:] for a in sys.argv[2:] if a.startswith("SOLO=")]   # SOLO=eval_gate -> corre solo esa tarea
    params = dict(a.split("=", 1) for a in args)
    t0 = time.time()
    waiter = w.jobs.run_now(job_id=job_id, job_parameters=params or None, only=solo or None)
    print("run_id:", waiter.run_id, "parámetros:", params)
    try:
        run = waiter.result(timeout=datetime.timedelta(minutes=90))
    except Exception:
        run = w.jobs.get_run(waiter.run_id)
    print(f"JOB: {run.state.life_cycle_state.value}/{run.state.result_state.value if run.state.result_state else '-'}"
          f"  {time.time()-t0:.0f}s")
    for t in sorted(run.tasks, key=lambda t: t.start_time or 0):
        dur = ((t.end_time or 0) - (t.start_time or 0)) / 1000
        estado = t.state.result_state.value if t.state.result_state else t.state.life_cycle_state.value
        print(f"  {t.task_key:22s} {estado:10s} {dur:6.0f}s")
        try:
            out = w.jobs.get_run_output(t.run_id)
            if out.notebook_output and out.notebook_output.result:
                print("     salida:", mask(out.notebook_output.result)[:300])
            if out.error:
                print("     error:", mask(out.error)[:400])
        except Exception as e:
            print("     (sin salida)", type(e).__name__)

"""Fase 23c: prueba de punta a punta de la aprobación, SIN la interfaz.

Usa el MISMO camino que la App: databricks-sql-connector + app/aprobaciones.py, con
tu token (la App usa el token del usuario que la abre: es la misma identidad).
Trabaja sobre una propuesta de PRUEBA (TEST-23C) que crea y al final borra.
"""
import json
import os
import sys
import time
from pathlib import Path

from databricks import sql
from databricks.sdk import WorkspaceClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
from aprobaciones import SQL_REVISAR, validar_decision  # noqa: E402

w = WorkspaceClient()
TABLA = "workspace.andes_incident_test.ops_incident_proposals"
WH = next(x for x in w.warehouses.list() if x.name == "Serverless Starter Warehouse").id
yo = w.current_user.me().user_name
PID = "TEST-23C"
res = {}


def q(cur, texto, params=None):
    cur.execute(texto, params or {})
    return cur.fetchall() if cur.description else None


with sql.connect(server_hostname=w.config.host.replace("https://", ""), http_path=f"/sql/1.0/warehouses/{WH}",
                 access_token=w.config.token) as conn, conn.cursor() as cur:
    q(cur, f"DELETE FROM {TABLA} WHERE proposal_id = :p", {"p": PID})
    q(cur, f"""INSERT INTO {TABLA} (proposal_id, batch_id, root_cause, confidence, evidence, action, risk, status, created_at)
               VALUES (:p, 'TEST-23C', 'late_data', 0.5, 'propuesta de prueba de la Fase 23c', 'ESCALATE_TO_HUMAN',
                       'low', 'PENDING_APPROVAL', current_timestamp())""", {"p": PID})

    # 1) Las reglas frenan decisiones sin motivo o sin identidad.
    res["sin_motivo"] = validar_decision("PENDING_APPROVAL", "APPROVED", yo, "ok")
    res["sin_identidad"] = validar_decision("PENDING_APPROVAL", "APPROVED", "", "motivo suficiente acá")
    # 2) Decisión válida -> UPDATE con parámetros.
    params = {"decision": "APPROVED", "revisor": yo, "comentario": "Prueba 23c: aprobación de punta a punta", "pid": PID}
    assert validar_decision("PENDING_APPROVAL", "APPROVED", yo, params["comentario"]) == []
    res["filas_primera_aprobacion"] = q(cur, SQL_REVISAR.format(tabla=TABLA), params)[0][0]
    # 3) Un segundo revisor llega tarde: el WHERE status = PENDING hace que no pise nada.
    params2 = dict(params, decision="REJECTED", comentario="otro revisor, tarde")
    res["filas_segunda_decision"] = q(cur, SQL_REVISAR.format(tabla=TABLA), params2)[0][0]
    res["estado_tras_revision"] = q(cur, f"SELECT status, reviewed_by = :yo, review_comment FROM {TABLA} WHERE proposal_id = :p",
                                    {"p": PID, "yo": yo})[0]

# 4) El job de aplicar (el que dispara el botón de la App).
# Ojo: desde que existe prod hay DOS jobs con ese nombre. El de dev lleva el prefijo "[dev ...]"
# (modo development del bundle); sin filtrar por él, la primera versión de esta prueba disparó el de prod.
job = next(j for j in w.jobs.list() if j.settings.name.endswith("andes-aplicar-aprobadas")
           and j.settings.name.startswith("[dev "))
t0 = time.time()
run = w.jobs.run_now_and_wait(job.job_id)
res["job_estado"] = str(run.state.result_state)
res["job_segundos"] = round(time.time() - t0)
salida = w.jobs.get_run_output(run.tasks[0].run_id).notebook_output
res["job_salida"] = json.loads(salida.result) if salida and salida.result else None

with sql.connect(server_hostname=w.config.host.replace("https://", ""), http_path=f"/sql/1.0/warehouses/{WH}",
                 access_token=w.config.token) as conn, conn.cursor() as cur:
    res["estado_final"] = q(cur, f"SELECT status FROM {TABLA} WHERE proposal_id = :p", {"p": PID})[0][0]
    res["aprobadas_reales_restantes"] = q(cur, f"SELECT count(*) FROM {TABLA} WHERE status = 'APPROVED'")[0][0]
    q(cur, f"DELETE FROM {TABLA} WHERE proposal_id = :p", {"p": PID})     # limpieza: la fila la creé yo
    res["limpieza_ok"] = q(cur, f"SELECT count(*) FROM {TABLA} WHERE proposal_id = :p", {"p": PID})[0][0] == 0

texto = json.dumps(res, default=str, ensure_ascii=False, indent=1).replace(yo, "<TU_CORREO>")
print(texto)

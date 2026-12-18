"""App de aprobaciones (Fase 23c): el humano del "humano en el circuito".

- Lee y escribe las propuestas CON LA IDENTIDAD DE QUIEN ABRE LA APP (autorización
  de usuario, "on behalf of"): en reviewed_by queda tu correo real, y la App no
  puede ver ni tocar nada que vos no puedas.
- Para "Aplicar aprobadas" dispara un job; eso lo hace la identidad propia de la App,
  que solo tiene permiso de CORRER ese job (nada más).
"""
import os

import pandas as pd
import streamlit as st
from databricks import sql
from databricks.sdk import WorkspaceClient
from databricks.sdk.core import Config

from aprobaciones import SQL_REVISAR, que_hara_el_job, validar_decision

st.set_page_config(page_title="Andes · Aprobaciones", layout="wide")

TABLA = os.environ["ANDES_TABLA_PROPUESTAS"]          # catalogo.esquema.ops_incident_proposals
WAREHOUSE = os.environ["DATABRICKS_WAREHOUSE_ID"]
JOB_APLICAR = os.environ.get("ANDES_JOB_APLICAR")
cfg = Config()

headers = st.context.headers
token_usuario = headers.get("x-forwarded-access-token")
revisor = headers.get("x-forwarded-email") or ""


def consulta(q, params=None):
    """Ejecuta SQL con el token DEL USUARIO (no el de la App)."""
    with sql.connect(server_hostname=cfg.host, http_path=f"/sql/1.0/warehouses/{WAREHOUSE}",
                     access_token=token_usuario) as conn, conn.cursor() as cur:
        cur.execute(q, params or {})
        if cur.description:
            cols = [c[0] for c in cur.description]
            return pd.DataFrame(cur.fetchall(), columns=cols)
        return None


st.title("Andes · Propuestas del agente")
st.caption("El agente propone; vos decidís. Nada se aplica sin una aprobación con nombre y motivo.")

if not token_usuario:
    st.error("La App no recibió tu identidad. Revisá que tenga habilitado el scope 'sql' "
             "(autorización de usuario) y volvé a abrirla.")
    st.stop()

pendientes = consulta(
    f"SELECT proposal_id, batch_id, root_cause, action, risk, confidence, evidence, status, created_at "
    f"FROM {TABLA} WHERE status = 'PENDING_APPROVAL' ORDER BY created_at DESC")

col1, col2 = st.columns([3, 1])
col1.metric("Esperando tu decisión", len(pendientes))
col2.write(f"Revisás como **{revisor or 'desconocido'}**")

if pendientes.empty:
    st.success("No hay propuestas pendientes.")
else:
    opciones = {f"{r.batch_id} · {r.root_cause} → {r.action} ({r.proposal_id})": r
                for r in pendientes.itertuples()}
    elegida = st.selectbox("Propuesta", list(opciones))
    p = opciones[elegida]

    c1, c2, c3 = st.columns(3)
    c1.metric("Causa", p.root_cause)
    c2.metric("Confianza", f"{p.confidence:.0%}")
    c3.metric("Riesgo", p.risk)
    st.markdown("**Evidencia que citó el agente**")
    st.info(p.evidence)
    tipo, explicacion = que_hara_el_job(p.action)
    st.markdown(f"**Si aprobás `{p.action}`:** {explicacion}")

    with st.form("decision"):
        decision = st.radio("Decisión", ["APPROVED", "REJECTED"], horizontal=True,
                            format_func={"APPROVED": "Aprobar", "REJECTED": "Rechazar"}.get)
        comentario = st.text_area("Motivo (qué verificaste)", placeholder="Ej.: miré dup_rate y bronze, son duplicados reales")
        if st.form_submit_button("Guardar decisión"):
            problemas = validar_decision(p.status, decision, revisor, comentario)
            if problemas:
                for x in problemas:
                    st.error(x)
            else:
                consulta(SQL_REVISAR.format(tabla=TABLA),
                         {"decision": decision, "revisor": revisor, "comentario": comentario.strip(),
                          "pid": p.proposal_id})
                st.success(f"Guardado: {p.proposal_id} → {decision}")
                st.rerun()

st.divider()
st.subheader("Aplicar lo aprobado")
aprobadas = consulta(f"SELECT proposal_id, batch_id, action, reviewed_by, reviewed_at FROM {TABLA} "
                     f"WHERE status = 'APPROVED' ORDER BY reviewed_at")
st.dataframe(aprobadas, use_container_width=True, hide_index=True)
if JOB_APLICAR and not aprobadas.empty and st.button("Aplicar aprobadas ahora (corre el job)"):
    run = WorkspaceClient().jobs.run_now(job_id=int(JOB_APLICAR))   # identidad de la App: solo puede correr ESTE job
    st.success(f"Job lanzado (run {run.run_id}). Los estados pasan a APPLIED / ACKNOWLEDGED cuando termine.")

st.subheader("Últimas decisiones")
st.dataframe(consulta(f"SELECT batch_id, action, status, reviewed_by, reviewed_at, review_comment FROM {TABLA} "
                      f"WHERE reviewed_at IS NOT NULL ORDER BY reviewed_at DESC LIMIT 20"),
             use_container_width=True, hide_index=True)

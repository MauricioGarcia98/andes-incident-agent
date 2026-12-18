"""Fase 23b: crea (o actualiza) el espacio Genie y lo prueba con 5 preguntas.

Uso:
  python3 tools/genie_espacio.py crear     # crea o actualiza el espacio
  python3 tools/genie_espacio.py probar    # hace las 5 preguntas y compara

Por qué un script y no clics: el espacio queda versionado en el repo (podés
recrearlo igual en otro workspace) y la prueba queda medida, no "a ojo".
Lee DATABRICKS_HOST / DATABRICKS_TOKEN del entorno (WorkspaceClient), nunca
los imprime. El id del espacio se guarda en genie/.space_id (ignorado por git).
"""
import json
import os
import sys
import time
import hashlib
from pathlib import Path

from databricks.sdk import WorkspaceClient

RAIZ = Path(__file__).resolve().parent.parent
ID_FILE = RAIZ / "genie" / ".space_id"
CATALOG = os.environ.get("ANDES_CATALOG", "workspace")
SCHEMA = os.environ.get("ANDES_SCHEMA", "andes_incident_test")
TITULO = "Andes · Preguntale a los datos del agente"

TABLAS = {
    "ops_incident_proposals": [
        ("status", "Estado de la propuesta: PENDING_APPROVAL (espera humano), APPLIED, REJECTED, ACKNOWLEDGED.",
         ["estado", "pendiente", "aprobada"]),
        ("root_cause", "Causa raíz que diagnosticó el agente.", ["causa", "diagnóstico"]),
        ("action", "Acción que propuso el agente.", ["acción", "remedio"]),
    ],
    "ops_agent_audit": [
        ("prompt_tokens", "Tokens de entrada del modelo en esa investigación.", []),
        ("completion_tokens", "Tokens de salida del modelo en esa investigación.", []),
    ],
    "ops_eval_results": [
        ("metric", "Métrica de evaluación. El acierto principal es 'acierto' (v3), 'ambas' (v2) o 'action_correct' (v1).", ["métrica"]),
        ("system", "Versión del agente evaluada.", ["versión", "sistema"]),
    ],
    "ops_ingestion_runs": [
        ("estado", "Resultado de la ingesta: SUCCESS, SOURCE_DOWN, INCOMPLETE.", ["estado"]),
        ("fuente", "Origen: orders (Postgres/API) o customers.", ["fuente", "origen"]),
    ],
    "ops_reconciliation": [
        ("estado", "OK si fuente y lago coinciden; EXTRA_EN_LAGO o FALTA_EN_LAGO si no.", ["estado"]),
        ("diferencia", "total_lago - total_fuente.", ["diferencia"]),
    ],
    "ldp_gold_ventas_diarias": [
        ("store_id", "Tienda (S01..S08).", ["tienda", "local", "sucursal"]),
        ("ventas", "Importe vendido en el día (pedidos no borrados).", ["ventas", "facturación", "importe"]),
    ],
    "ldp_dim_customers": [
        ("__START_AT", "Desde cuándo vale esta versión del cliente (SCD2).", ["desde"]),
        ("__END_AT", "Hasta cuándo valió; NULL = versión vigente.", ["hasta", "vigente"]),
        ("city", "Ciudad del cliente en esa versión.", ["ciudad"]),
    ],
}

INSTRUCCIONES = [
    "Datos sintéticos de Andes Retail. Respondé en español.",
    "Propuestas del agente: ops_incident_proposals. 'Pendiente' = status = 'PENDING_APPROVAL'.",
    "Consumo del agente: ops_agent_audit; tokens totales = prompt_tokens + completion_tokens.",
    "Acierto de evaluaciones: ops_eval_results con metric IN ('acierto','ambas','action_correct'); value va de 0 a 1.",
    "Reconciliación: ops_reconciliation; un lote 'con diferencia' es estado <> 'OK'.",
    "Ventas: ldp_gold_ventas_diarias (una fila por fecha y tienda).",
    "Historia de clientes: ldp_dim_customers es SCD2; la versión vigente tiene __END_AT IS NULL; para la historia ordená por __START_AT.",
]

EJEMPLOS = [
    ("¿Cuántas propuestas esperan aprobación?",
     f"SELECT count(*) AS pendientes FROM {CATALOG}.{SCHEMA}.ops_incident_proposals WHERE status = 'PENDING_APPROVAL'"),
    ("¿Cuál es la ciudad actual de cada cliente?",
     f"SELECT customer_id, city FROM {CATALOG}.{SCHEMA}.ldp_dim_customers WHERE __END_AT IS NULL"),
]

MUESTRA = [
    "¿Cuántas propuestas esperan aprobación?",
    "¿Qué tienda vendió más?",
    "¿Qué lotes tienen diferencia en la reconciliación?",
]

# Preguntas de prueba con la respuesta correcta calculada a mano por SQL (Fase 23b).
PRUEBAS = [
    ("¿Cuántas propuestas están pendientes de aprobación?", "21"),
    ("¿Qué tienda vendió más en total y cuánto?", "S03 39180.91"),
    ("¿Cuántos tokens consumió el agente en total?", "156267"),
    ("¿Qué lotes tienen diferencia en la reconciliación?", "J-930124569252776, S-20261218-03, INC-006"),
    ("¿En qué ciudades vivió el cliente C00078, en orden?", "La Plata → Córdoba → Salta"),
]


def _id(texto):
    # Ids estables (32 hex) derivados del texto: re-crear da el mismo JSON.
    return hashlib.md5(texto.encode()).hexdigest()


def espacio():
    tablas = []
    for t, cols in sorted(TABLAS.items()):
        cc = [{"column_name": c, "description": [d], **({"synonyms": s} if s else {})} for c, d, s in cols]
        tablas.append({"identifier": f"{CATALOG}.{SCHEMA}.{t}",
                       "column_configs": sorted(cc, key=lambda x: x["column_name"])})
    tablas.sort(key=lambda x: x["identifier"])
    return {
        "version": 2,
        "config": {"sample_questions": sorted(
            [{"id": _id("m" + q), "question": [q]} for q in MUESTRA], key=lambda x: x["id"])},
        "data_sources": {"tables": tablas},
        "instructions": {
            "text_instructions": [{"id": _id("instr"), "content": [l + "\n" for l in INSTRUCCIONES]}],
            "example_question_sqls": sorted(
                [{"id": _id("e" + q), "question": [q], "sql": [s]} for q, s in EJEMPLOS],
                key=lambda x: x["id"]),
        },
    }


def crear(w):
    wh = next(x for x in w.warehouses.list() if x.name == "Serverless Starter Warehouse").id
    carpeta = f"/Workspace/Users/{w.current_user.me().user_name}/andes-incident-agent-test/genie"
    w.workspace.mkdirs(carpeta)
    ser = json.dumps(espacio(), ensure_ascii=False)
    (RAIZ / "genie" / "andes_genie.serialized.json").write_text(
        json.dumps(espacio(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if ID_FILE.exists():
        sid = ID_FILE.read_text().strip()
        w.genie.update_space(sid, serialized_space=ser, title=TITULO)
        print("actualizado")
    else:
        sp = w.genie.create_space(warehouse_id=wh, serialized_space=ser, title=TITULO,
                                  description="Preguntas en lenguaje natural sobre el agente de incidentes (Fase 23b).",
                                  parent_path=carpeta)
        ID_FILE.write_text(sp.space_id)
        print("creado")


def probar(w):
    sid = ID_FILE.read_text().strip()
    salida = []
    for pregunta, esperado in PRUEBAS:
        t0 = time.time()
        msg = w.genie.start_conversation_and_wait(sid, pregunta)
        sql, texto, filas = None, None, None
        for a in msg.attachments or []:
            if a.query:
                sql = a.query.query
                r = w.genie.get_message_attachment_query_result(sid, msg.conversation_id, msg.id, a.attachment_id)
                filas = (r.statement_response.result.data_array or [])[:10] if r.statement_response.result else []
            if a.text:
                texto = a.text.content
        salida.append({"pregunta": pregunta, "esperado": esperado, "estado": str(msg.status),
                       "segundos": round(time.time() - t0, 1), "sql": sql, "filas": filas, "texto": texto})
        print(json.dumps(salida[-1], ensure_ascii=False))
    (RAIZ / "genie" / "ultima_prueba.json").write_text(json.dumps(salida, ensure_ascii=False, indent=2) + "\n",
                                                        encoding="utf-8")


if __name__ == "__main__":
    w = WorkspaceClient()
    {"crear": crear, "probar": probar}[sys.argv[1]](w)

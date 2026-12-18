"""Genera dashboards/andes_operacion.lvdash.json (Fase 23a).

Por qué un generador y no el JSON a mano: el formato de los dashboards AI/BI es
largo y repetitivo; acá cada widget es una línea legible y el JSON sale igual
siempre. Las consultas usan nombres de tabla SIN catálogo ni esquema: el bundle
los completa con dataset_catalog / dataset_schema (dev o prod).
"""
import json
from pathlib import Path

DS = {
    "ds_propuestas": ("Propuestas del agente", """SELECT proposal_id, batch_id, root_cause AS causa, action AS accion,
  risk AS riesgo, status AS estado, confidence AS confianza, created_at, to_date(created_at) AS dia,
  CASE WHEN status = 'PENDING_APPROVAL' THEN 1 ELSE 0 END AS pendiente, reviewed_by, review_comment
FROM ops_incident_proposals
ORDER BY created_at DESC"""),
    "ds_agente": ("Auditoría del agente", """SELECT audit_id, batch_id, started_at, to_date(started_at) AS dia,
  steps AS pasos, duration_s AS segundos, prompt_tokens + completion_tokens AS tokens, outcome AS resultado
FROM ops_agent_audit"""),
    "ds_eval": ("Evaluaciones (acierto principal)", """WITH principal AS (
  SELECT system, ts, value FROM ops_eval_results
  WHERE metric IN ('acierto', 'ambas', 'action_correct')
)
SELECT system AS sistema, count(*) AS corridas, round(avg(value), 3) AS acierto_promedio,
  round(min(value), 3) AS acierto_minimo, round(max(value), 3) AS acierto_maximo, min(ts) AS primera_corrida
FROM principal GROUP BY system
ORDER BY primera_corrida"""),
    "ds_ingesta": ("Ingestas desde fuentes", """SELECT batch_id, fuente, estado, filas, reintentos, codigos_http, registrado_en,
  to_date(registrado_en) AS dia
FROM ops_ingestion_runs
ORDER BY registrado_en DESC"""),
    "ds_reconciliacion": ("Reconciliación fuente vs lago", """SELECT batch_id, fuente, total_fuente, total_lago, diferencia, estado, detalle, verificado_en,
  CASE WHEN estado <> 'OK' THEN 1 ELSE 0 END AS no_ok
FROM ops_reconciliation
ORDER BY verificado_en DESC"""),
    "ds_ventas": ("Ventas diarias (pipeline declarativo)", """SELECT fecha, store_id, pedidos, CAST(ventas AS DOUBLE) AS ventas
FROM ldp_gold_ventas_diarias
ORDER BY fecha"""),
    "ds_pipeline": ("Corridas del pipeline CSV", """SELECT batch_id, task AS tarea, status AS estado, started_at, to_date(started_at) AS dia, error_type
FROM ops_pipeline_runs"""),
}

# Colores fijos por estado: rojo = problema, verde = bien (no dependen del orden).
ESTADOS = [
    {"value": "SUCCESS", "color": "#009E73"}, {"value": "OK", "color": "#009E73"},
    {"value": "APPLIED", "color": "#009E73"},
    {"value": "FAILED", "color": "#D55E00"}, {"value": "DQ_FAILED", "color": "#E69F00"},
    {"value": "SOURCE_DOWN", "color": "#D55E00"}, {"value": "INCOMPLETE", "color": "#E69F00"},
    {"value": "EXTRA_EN_LAGO", "color": "#D55E00"},
    {"value": "PENDING_APPROVAL", "color": "#E69F00"}, {"value": "REJECTED", "color": "#999999"},
    {"value": "SKIPPED", "color": "#BBBBBB"}, {"value": "ACKNOWLEDGED", "color": "#56B4E9"},
]


def ds(nombre):
    titulo, sql = DS[nombre]
    lineas = [l + "\n" for l in sql.split("\n")]
    return {"name": nombre, "displayName": titulo, "queryLines": lineas}


def texto(nombre, lineas, x, y, w, h):
    return {"widget": {"name": nombre, "multilineTextboxSpec": {"lines": lineas}},
            "position": {"x": x, "y": y, "width": w, "height": h}}


def contador(nombre, titulo, dataset, campo, expr, x, y, fmt=None, periodo=None):
    campos = [{"name": campo, "expression": expr}]
    enc = {"value": {"fieldName": campo, "displayName": titulo}}
    if fmt:
        enc["value"]["format"] = fmt
    if periodo:
        campos.insert(0, {"name": f"daily({periodo})", "expression": f'DATE_TRUNC("DAY", `{periodo}`)'})
        enc["period"] = {"fieldName": f"daily({periodo})"}
    return {"widget": {"name": nombre,
                       "queries": [{"name": "main_query", "query": {
                           "datasetName": dataset, "fields": campos, "disaggregated": False}}],
                       "spec": {"version": 2, "widgetType": "counter", "encodings": enc,
                                "frame": {"title": titulo, "showTitle": True}}},
            "position": {"x": x, "y": y, "width": 3, "height": 3}}


def barras(nombre, titulo, dataset, dim, medida, expr, x, y, w=6, h=6,
           color=None, horizontal=False, fmt=None):
    campos = [{"name": dim, "expression": f"`{dim}`"}, {"name": medida, "expression": expr}]
    eje_cat = {"fieldName": dim, "scale": {"type": "categorical"}, "displayName": dim}
    eje_num = {"fieldName": medida, "scale": {"type": "quantitative"}, "displayName": medida}
    if fmt:
        eje_num["format"] = fmt
    enc = {"x": eje_num, "y": eje_cat} if horizontal else {"x": eje_cat, "y": eje_num}
    if color:
        campos.append({"name": color, "expression": f"`{color}`"})
        enc["color"] = {"fieldName": color, "scale": {"type": "categorical", "mappings": ESTADOS},
                        "displayName": color}
    return {"widget": {"name": nombre,
                       "queries": [{"name": "main_query", "query": {
                           "datasetName": dataset, "fields": campos, "disaggregated": False}}],
                       "spec": {"version": 3, "widgetType": "bar", "encodings": enc,
                                "frame": {"title": titulo, "showTitle": True}}},
            "position": {"x": x, "y": y, "width": w, "height": h}}


def linea(nombre, titulo, dataset, x, y, w=6, h=6):
    campos = [{"name": "fecha", "expression": "`fecha`"},
              {"name": "sum(ventas)", "expression": "SUM(`ventas`)"}]
    enc = {"x": {"fieldName": "fecha", "scale": {"type": "temporal"}, "displayName": "Fecha"},
           "y": {"fieldName": "sum(ventas)", "scale": {"type": "quantitative"}, "displayName": "Ventas",
                 "format": {"type": "number-currency", "currencyCode": "USD",
                            "decimalPlaces": {"type": "max", "places": 0}}}}
    return {"widget": {"name": nombre,
                       "queries": [{"name": "main_query", "query": {
                           "datasetName": dataset, "fields": campos, "disaggregated": False}}],
                       "spec": {"version": 3, "widgetType": "line", "encodings": enc,
                                "frame": {"title": titulo, "showTitle": True}}},
            "position": {"x": x, "y": y, "width": w, "height": h}}


def tabla(nombre, titulo, dataset, columnas, x, y, w=12, h=7):
    campos = [{"name": c, "expression": f"`{c}`"} for c, _ in columnas]
    cols = [{"fieldName": c, "displayName": d} for c, d in columnas]
    return {"widget": {"name": nombre,
                       "queries": [{"name": "main_query", "query": {
                           "datasetName": dataset, "fields": campos, "disaggregated": True}}],
                       "spec": {"version": 2, "widgetType": "table", "encodings": {"columns": cols},
                                "frame": {"title": titulo, "showTitle": True}}},
            "position": {"x": x, "y": y, "width": w, "height": h}}


PCT = {"type": "number-percent", "decimalPlaces": {"type": "max", "places": 1}}
ENTERO = {"type": "number-plain", "decimalPlaces": {"type": "max", "places": 0}}

pagina_agente = [
    texto("titulo", ["# Andes · Agente de incidentes\n", "\n",
                     "Qué investigó el agente, qué propuso, cuánto acierta en las evaluaciones y qué "
                     "espera **tu aprobación**. Ninguna acción se aplica sin un humano."], 0, 0, 12, 2),
    contador("kpi_pendientes", "Propuestas esperando aprobación", "ds_propuestas",
             "sum(pendiente)", "SUM(`pendiente`)", 0, 2),
    contador("kpi_investigaciones", "Investigaciones", "ds_agente",
             "count(audit_id)", "COUNT(`audit_id`)", 3, 2, periodo="started_at"),
    contador("kpi_tokens", "Tokens promedio por investigación", "ds_agente",
             "avg(tokens)", "AVG(`tokens`)", 6, 2, fmt=ENTERO),
    contador("kpi_reconciliacion", "Reconciliaciones con diferencia", "ds_reconciliacion",
             "sum(no_ok)", "SUM(`no_ok`)", 9, 2),
    barras("eval_por_sistema", "Acierto promedio por versión del agente (evaluaciones)", "ds_eval",
           "sistema", "avg(acierto_promedio)", "AVG(`acierto_promedio`)", 0, 5, horizontal=True, fmt=PCT),
    barras("propuestas_por_causa", "Propuestas por causa y estado", "ds_propuestas",
           "causa", "count(proposal_id)", "COUNT(`proposal_id`)", 6, 5, color="estado", horizontal=True),
    tabla("tabla_propuestas", "Propuestas (las pendientes se aprueban en la App)", "ds_propuestas",
          [("created_at", "Creada"), ("batch_id", "Lote"), ("causa", "Causa"), ("accion", "Acción"),
           ("riesgo", "Riesgo"), ("confianza", "Confianza"), ("estado", "Estado"),
           ("reviewed_by", "Revisó"), ("review_comment", "Comentario")], 0, 11),
    tabla("tabla_eval", "Evaluaciones: rango medido por versión", "ds_eval",
          [("sistema", "Versión"), ("corridas", "Corridas"), ("acierto_promedio", "Promedio"),
           ("acierto_minimo", "Mínimo"), ("acierto_maximo", "Máximo"),
           ("primera_corrida", "Primera corrida")], 0, 18, h=6),
]

pagina_datos = [
    texto("titulo_datos", ["# Andes · Salud de los datos\n", "\n",
                           "Ingestas desde la base y la API, reconciliación fuente-lago, corridas del "
                           "pipeline CSV y las ventas que salen del pipeline declarativo."], 0, 0, 12, 2),
    linea("ventas_diarias", "Ventas diarias (ldp_gold_ventas_diarias)", "ds_ventas", 0, 2),
    barras("ingestas_por_fuente", "Ingestas por fuente y estado", "ds_ingesta",
           "fuente", "count(batch_id)", "COUNT(`batch_id`)", 6, 2, color="estado"),
    barras("pipeline_por_tarea", "Pipeline CSV: corridas por tarea y estado", "ds_pipeline",
           "tarea", "count(batch_id)", "COUNT(`batch_id`)", 0, 8, color="estado"),
    tabla("tabla_reconciliacion", "Reconciliación fuente vs lago", "ds_reconciliacion",
          [("verificado_en", "Verificado"), ("batch_id", "Lote"), ("total_fuente", "Fuente"),
           ("total_lago", "Lago"), ("diferencia", "Diferencia"), ("estado", "Estado")], 6, 8, w=6, h=6),
    tabla("tabla_ingestas", "Ingestas (más recientes primero)", "ds_ingesta",
          [("registrado_en", "Registrada"), ("batch_id", "Lote"), ("fuente", "Fuente"),
           ("estado", "Estado"), ("filas", "Filas"), ("reintentos", "Reintentos"),
           ("codigos_http", "Códigos HTTP")], 0, 14, h=6),
]

dashboard = {
    "datasets": [ds(n) for n in DS],
    "pages": [
        {"name": "agente", "displayName": "Agente", "pageType": "PAGE_TYPE_CANVAS",
         "layoutVersion": "GRID_V1", "layout": pagina_agente},
        {"name": "datos", "displayName": "Datos", "pageType": "PAGE_TYPE_CANVAS",
         "layoutVersion": "GRID_V1", "layout": pagina_datos},
    ],
    "uiSettings": {"theme": {
        "canvasBackgroundColor": {"light": "#FCFCFC", "dark": "#1F272D"},
        "widgetBackgroundColor": {"light": "#FFFFFF", "dark": "#11171C"},
        "widgetBorderColor": {"light": "#FFFFFF", "dark": "#11171C"},
        "fontColor": {"light": "#11171C", "dark": "#E8ECF0"},
        "selectionColor": {"light": "#2272B4", "dark": "#8ACAFF"},
        "visualizationColors": ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442"],
        "widgetHeaderAlignment": "LEFT"}},
}

# Chequeo del contrato de widgets: cada fieldName tiene que existir en query.fields.
for p in dashboard["pages"]:
    for item in p["layout"]:
        w = item["widget"]
        if "spec" not in w:
            continue
        nombres = {f["name"] for f in w["queries"][0]["query"]["fields"]}
        enc = w["spec"]["encodings"]
        usados = [c["fieldName"] for c in enc.get("columns", [])]
        usados += [v["fieldName"] for k, v in enc.items() if isinstance(v, dict) and "fieldName" in v]
        faltan = set(usados) - nombres
        assert not faltan, (w["name"], faltan)

destino = Path(__file__).resolve().parent.parent / "dashboards" / "andes_operacion.lvdash.json"
destino.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("escrito", destino.name, "widgets:", sum(len(p["layout"]) for p in dashboard["pages"]))

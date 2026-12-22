"""Piezas del agente que no necesitan al modelo: línea base, refuerzos y limpieza de nombres (Fase 16)."""


def nombre_limpio(nombre):
    """gpt-oss a veces filtra su formato interno en el nombre de la herramienta
    ('get_dq_results<|channel|>commentary'). Nos quedamos con lo anterior a '<|'."""
    return (nombre or "").split("<|")[0].strip()


def faltantes(tools_called, hay_ingesta, exigir_runbook=True, exigir_fuentes=False):
    """Qué herramientas faltan consultar antes de proponer. Todas juntas, en un solo mensaje."""
    faltan = []
    if exigir_fuentes and hay_ingesta:
        faltan += [t for t in ("get_ingestion_history", "get_source_state") if t not in tools_called]
    if exigir_runbook and "search_runbooks" not in tools_called:
        faltan.append("search_runbooks")
    return faltan


def baseline_fuentes(ingestas, checks, reconciliaciones):
    """Línea base SIN IA para las seis fallas de fuentes. Recibe lo mismo que devuelven las herramientas."""
    o = next((i for i in ingestas if i.get("fuente") == "orders"), None)
    codigos = (o or {}).get("codigos_http") or ""
    estado = (o or {}).get("estado")
    if estado == "SOURCE_DOWN" and ("401" in codigos or "403" in codigos):
        return "auth_expired", "ROTATE_CREDENTIALS"
    if estado == "SOURCE_DOWN":
        return "source_down", "RETRY_INGESTION"
    if estado == "INCOMPLETE":
        return "partial_page", "RETRY_INGESTION"
    if any(c["status"] == "FAIL" and c["check_name"].startswith("contrato_") for c in checks):
        return "source_schema_change", "REQUEST_SOURCE_RESEND"
    if any(r["estado"] == "EXTRA_EN_LAGO" for r in reconciliaciones):
        return "hard_delete", "RECONCILE_DELETES"
    if "429" in codigos:
        return "rate_limited", "REDUCE_INGESTION_RATE"
    return "unknown", "ESCALATE_TO_HUMAN"

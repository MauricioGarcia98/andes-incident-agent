"""Primera capa del control de SQL de solo lectura (Fase 5).

Solo mira el TEXTO de la consulta. La capa que decide es el plan de Spark (EXPLAIN), que vive en el
notebook porque necesita Spark. Esta capa existe para rechazar rápido y con un mensaje claro.
"""
import re

FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|merge|truncate|grant|revoke|copy|call|replace)\b", re.I)
_TABLAS = re.compile(r"(?i)\b(?:from|join)\s+([a-z0-9_\.`]+)")


def tablas_mencionadas(query):
    """Tablas que aparecen después de FROM o JOIN (sin catálogo ni esquema, en minúsculas)."""
    return {t.replace("`", "").split(".")[-1].lower() for t in _TABLAS.findall(query)}


def revisar_texto(query, permitidas):
    """Devuelve None si el texto pasa, o un mensaje de error si no."""
    q = (query or "").strip().rstrip(";")
    if ";" in q:
        return "Solo se permite una sentencia."
    if not re.match(r"(?is)^\s*select\b", q):
        return "Solo se permiten consultas SELECT."
    if FORBIDDEN.search(q):
        return "La consulta contiene una palabra no permitida."
    usadas = tablas_mencionadas(q)
    if not usadas <= set(permitidas):
        return f"Tablas no permitidas: {sorted(usadas - set(permitidas))}. Permitidas: {sorted(permitidas)}"
    return None

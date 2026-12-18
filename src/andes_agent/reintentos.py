"""Política de reintentos del recolector (Fase 13)."""

REINTENTABLES = {429, 500, 502, 503, 504}


def es_reintentable(status):
    """429 y 5xx se reintentan; cualquier otro 4xx falla enseguida (un 401 no se arregla esperando)."""
    return status in REINTENTABLES


def pausa(espera, retry_after=None):
    """Cuánto esperar antes del próximo intento: lo que diga Retry-After (si es un número), o la espera actual."""
    try:
        return max(float(retry_after), 0.0) if retry_after is not None else float(espera)
    except (TypeError, ValueError):
        return float(espera)


def esperas(max_intentos=5, inicial=1.0):
    """Las esperas entre intentos con espera exponencial: 1, 2, 4, 8 para 5 intentos."""
    return [inicial * 2 ** i for i in range(max_intentos - 1)]

"""Reglas del watermark de la ingesta incremental (Fase 14)."""
import datetime as dt

ORIGEN = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)


def a_utc(valor):
    """Spark devuelve timestamps SIN zona (en la zona de la sesión, que fijamos en UTC): les ponemos UTC."""
    if valor is None:
        return None
    return valor.replace(tzinfo=dt.timezone.utc) if valor.tzinfo is None else valor.astimezone(dt.timezone.utc)


def desde(watermark, lookback_min=10):
    """Desde cuándo pedir: el watermark menos un margen por relojes desfasados; sin watermark, desde el origen."""
    wm = a_utc(watermark)
    return ORIGEN if wm is None else wm - dt.timedelta(minutes=lookback_min)


def avanzar(actual, candidato):
    """El watermark nunca retrocede: devuelve el mayor de los dos (o el que no sea None)."""
    actual, candidato = a_utc(actual), a_utc(candidato)
    if candidato is None:
        return actual
    if actual is None:
        return candidato
    return max(actual, candidato)

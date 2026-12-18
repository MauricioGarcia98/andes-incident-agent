import datetime as dt

from andes_agent.watermark import ORIGEN, a_utc, avanzar, desde

UTC = dt.timezone.utc


def test_sin_watermark_arranca_del_origen():
    assert desde(None) == ORIGEN


def test_margen_de_seguridad():
    wm = dt.datetime(2026, 12, 18, 9, 2, 41, tzinfo=UTC)
    assert desde(wm, 10) == dt.datetime(2026, 12, 18, 8, 52, 41, tzinfo=UTC)


def test_timestamp_sin_zona_se_toma_como_utc():
    """Spark devuelve timestamps sin zona: si no se les pone UTC, el updated_since sale corrido."""
    assert a_utc(dt.datetime(2026, 1, 1, 12)).utcoffset() == dt.timedelta(0)
    buenos_aires = dt.timezone(dt.timedelta(hours=-3))
    assert a_utc(dt.datetime(2026, 1, 1, 9, tzinfo=buenos_aires)).hour == 12


def test_nunca_retrocede():
    nuevo = dt.datetime(2026, 12, 18, 10, tzinfo=UTC)
    viejo = dt.datetime(2026, 12, 18, 9, tzinfo=UTC)
    assert avanzar(nuevo, viejo) == nuevo
    assert avanzar(viejo, nuevo) == nuevo
    assert avanzar(None, viejo) == viejo
    assert avanzar(viejo, None) == viejo

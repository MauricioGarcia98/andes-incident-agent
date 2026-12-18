from andes_agent.reintentos import es_reintentable, esperas, pausa


def test_que_se_reintenta():
    assert all(es_reintentable(c) for c in (429, 500, 502, 503, 504))
    assert not any(es_reintentable(c) for c in (400, 401, 403, 404))


def test_esperas_exponenciales():
    assert esperas(5) == [1, 2, 4, 8]
    assert sum(esperas(5)) == 15          # la extensión decía ~30 s para 500 x10: son 15 s de espera


def test_retry_after_manda():
    assert pausa(4, "2") == 2.0
    assert pausa(4, None) == 4.0
    assert pausa(4, "mañana") == 4.0      # un Retry-After raro no rompe nada
    assert pausa(4, "-3") == 0.0

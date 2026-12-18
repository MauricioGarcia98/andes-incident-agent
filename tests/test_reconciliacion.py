from andes_agent.reconciliacion import diagnosticar, freno_borrados, vigentes_desde_counts


def test_signo_de_la_diferencia():
    assert diagnosticar(1305, 1305)[0] == "OK"
    assert diagnosticar(1302, 1305)[:2] == ("EXTRA_EN_LAGO", 3)        # medido en la Fase 15
    assert diagnosticar(1305, 1300)[:2] == ("FALTAN_EN_LAGO", -5)


def test_vigentes_restan_bajas_logicas():
    assert vigentes_desde_counts({"orders_total": 1320, "orders_deleted": 15}) == 1305


def test_el_error_de_la_extension():
    """Comparar el lago con el total de UN lote incremental (140) da un borrado físico falso."""
    assert diagnosticar(140, 1305)[0] == "EXTRA_EN_LAGO"


def test_freno_del_cinco_por_ciento():
    assert freno_borrados(3, 1305) is None
    assert "23%" in freno_borrados(305, 1305)                         # medido en la Fase 15
    assert freno_borrados(0, 0) is None

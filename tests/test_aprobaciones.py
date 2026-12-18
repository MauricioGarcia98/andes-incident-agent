import pytest

from aprobaciones import (SQL_REVISAR, estado_final, que_hara_el_job, validar_decision)

OK = ("PENDING_APPROVAL", "APPROVED", "ana@ejemplo.com", "Revisé dup_rate: 7 % de duplicados")


def test_decision_valida_no_tiene_problemas():
    assert validar_decision(*OK) == []


@pytest.mark.parametrize("cambio, texto", [
    ({0: "APPLIED"}, "ya no está pendiente"),
    ({1: "MAYBE"}, "decisión inválida"),
    ({2: ""}, "quién revisa"),
    ({2: "service-principal-123"}, "quién revisa"),
    ({3: "ok"}, "motivo"),
    ({3: "          "}, "motivo"),
])
def test_cada_regla_rechaza_lo_suyo(cambio, texto):
    args = list(OK)
    for i, v in cambio.items():
        args[i] = v
    problemas = validar_decision(*args)
    assert len(problemas) == 1 and texto in problemas[0]


@pytest.mark.parametrize("accion, tipo", [
    ("QUARANTINE_BAD_ROWS", "rehacer"), ("DEDUPLICATE_BATCH", "rehacer"),
    ("RECONCILE_DELETES", "marcar"),
    ("REQUEST_SOURCE_RESEND", "humano"), ("ROTATE_CREDENTIALS", "humano"), ("ESCALATE_TO_HUMAN", "humano"),
])
def test_que_hara_el_job(accion, tipo):
    assert que_hara_el_job(accion)[0] == tipo


def test_estado_final():
    assert estado_final("DEDUPLICATE_BATCH", True) == "APPLIED"
    assert estado_final("RECONCILE_DELETES", False) == "APPLY_FAILED"
    assert estado_final("REQUEST_SOURCE_RESEND", False) == "ACKNOWLEDGED"


def test_sql_solo_toca_pendientes_y_usa_parametros():
    assert "status = 'PENDING_APPROVAL'" in SQL_REVISAR
    for p in (":decision", ":revisor", ":comentario", ":pid"):
        assert p in SQL_REVISAR

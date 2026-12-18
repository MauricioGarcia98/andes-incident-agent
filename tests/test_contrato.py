import pathlib

import pytest

from andes_agent.contrato import cargar, reglas_de_valores, validar_definicion, verificar_esquema

RUTA = pathlib.Path(__file__).parents[1] / "contracts" / "orders.yml"
BUENO = {"order_id": "string", "customer_id": "string", "store_id": "string", "order_ts": "string",
         "status": "string", "amount": "double", "is_deleted": "boolean", "updated_at": "string"}


@pytest.fixture
def contrato():
    return cargar(RUTA)


def fallas(filas):
    return [f[0] for f in filas if f[1] == "FAIL"]


def test_lote_sano_pasa(contrato):
    assert fallas(verificar_esquema(BUENO, contrato)) == []


def test_importes_enteros_tambien_pasan(contrato):
    assert fallas(verificar_esquema({**BUENO, "amount": "bigint"}, contrato)) == []


def test_amount_como_texto_falla(contrato):
    """El caso de la Fase 15: ALTER ... TYPE varchar(20)."""
    assert fallas(verificar_esquema({**BUENO, "amount": "string"}, contrato)) == ["contrato_amount_tipo"]


def test_campo_extra_y_faltante(contrato):
    tipos = {k: v for k, v in BUENO.items() if k != "store_id"} | {"canal": "string"}
    assert set(fallas(verificar_esquema(tipos, contrato))) == {"contrato_store_id", "contrato_campos_extra"}


def test_reglas_de_valores(contrato):
    r = reglas_de_valores(contrato)
    assert r["amount_minimo"] == "amount >= 0"
    assert r["status_valores"].startswith("status IN ('created'")
    assert "order_id_no_nulo" in r


def test_definicion_mal_escrita():
    with pytest.raises(ValueError, match="clave"):
        validar_definicion({"entidad": "x", "clave": "id", "campos": {"otro": {"tipos_json": ["string"]}}})
    with pytest.raises(ValueError, match="tipos_json"):
        validar_definicion({"entidad": "x", "clave": "id", "campos": {"id": {}}})

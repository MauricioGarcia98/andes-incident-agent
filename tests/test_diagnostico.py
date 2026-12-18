import json
import pathlib

import pytest

from andes_agent.diagnostico import baseline_fuentes, faltantes, nombre_limpio


def test_nombre_roto_de_gpt_oss():
    assert nombre_limpio("get_dq_results<|channel|>commentary") == "get_dq_results"
    assert nombre_limpio("propose_fix") == "propose_fix"
    assert nombre_limpio(None) == ""


def test_faltantes_todo_junto():
    assert faltantes([], hay_ingesta=True, exigir_fuentes=True) == [
        "get_ingestion_history", "get_source_state", "search_runbooks"]
    assert faltantes(["search_runbooks"], hay_ingesta=False, exigir_fuentes=True) == []
    assert faltantes([], hay_ingesta=True, exigir_fuentes=False) == ["search_runbooks"]


EVIDENCIA = pathlib.Path(__file__).parents[1] / "docs" / "evidencia" / "fase16_resultados.json"


def _casos_reales():
    """Los seis lotes REALES de la Fase 16, con la evidencia que quedó registrada en Databricks."""
    salida = json.loads(EVIDENCIA.read_text(encoding="utf-8"))["16a_escenarios"]["salida"]
    esperado = {"source_down": ("source_down", "RETRY_INGESTION"),
                "auth_expired": ("auth_expired", "ROTATE_CREDENTIALS"),
                "partial_page": ("partial_page", "RETRY_INGESTION"),
                "rate_limited": ("rate_limited", "REDUCE_INGESTION_RATE"),
                "source_schema_change": ("source_schema_change", "REQUEST_SOURCE_RESEND"),
                "hard_delete": ("hard_delete", "RECONCILE_DELETES")}
    for lote, ev in salida["evidencia"].items():
        checks = [{"check_name": c, "status": "FAIL"} for c in ev["contrato_fail"]]
        yield pytest.param(ev["ingesta"], checks, ev["reconciliacion"], esperado[ev["falla"]], id=ev["falla"])


@pytest.mark.parametrize("ingestas, checks, recs, esperado", list(_casos_reales()))
def test_baseline_con_la_evidencia_real(ingestas, checks, recs, esperado):
    assert baseline_fuentes(ingestas, checks, recs) == esperado


def test_baseline_sin_evidencia_escala():
    assert baseline_fuentes([], [], []) == ("unknown", "ESCALATE_TO_HUMAN")

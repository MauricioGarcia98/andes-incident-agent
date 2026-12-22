import pytest

from andes_agent.sql_guard import revisar_texto, tablas_mencionadas

PERMITIDAS = {"ops_dq_results", "ops_pipeline_runs"}


def test_select_simple_pasa():
    assert revisar_texto("SELECT * FROM ops_dq_results WHERE batch_id = 'x'", PERMITIDAS) is None


def test_punto_y_coma_final_se_tolera():
    assert revisar_texto("SELECT 1 FROM ops_dq_results;", PERMITIDAS) is None


@pytest.mark.parametrize("consulta, motivo", [
    ("SELECT 1; DROP TABLE ops_dq_results", "una sentencia"),
    ("DELETE FROM ops_dq_results", "SELECT"),
    ("WITH x AS (SELECT 1) SELECT * FROM x", "SELECT"),           # solo SELECT al principio
    ("SELECT * FROM ops_dq_results WHERE 1=1 OR drop = 1", "no permitida"),
    ("SELECT * FROM ops_scenarios", "no permitidas"),
    ("SELECT * FROM ops_dq_results JOIN ops_scenarios s ON 1=1", "no permitidas"),
])
def test_rechazos(consulta, motivo):
    assert motivo in revisar_texto(consulta, PERMITIDAS)


def test_tablas_con_catalogo_y_backticks():
    assert tablas_mencionadas("select * from workspace.esq.`ops_dq_results` join b.c on 1=1") == {
        "ops_dq_results", "c"}


def test_la_coma_engana_al_texto():
    """Documenta el límite de esta capa (Fase 5): con una coma, la segunda tabla no se ve.
    Por eso la capa que decide es el plan de Spark, en el notebook."""
    assert revisar_texto("SELECT * FROM ops_dq_results, ops_scenarios", PERMITIDAS) is None

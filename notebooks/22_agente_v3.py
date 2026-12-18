# Databricks notebook source
# MAGIC %run ./17_v3_base

# COMMAND ----------

# Fase 22b: el prompt del agente, versionado en el registro de prompts de MLflow (vive en Unity Catalog).
# v1 = el SYSTEM con el que se midió la Fase 16. v2 = v1 + una regla contra el distractor que encontramos.
PROMPT_NOMBRE = f"{CATALOG}.{SCHEMA}.andes_agente_system"

SYSTEM_PROMPT_V1 = SYSTEM
SYSTEM_PROMPT_V2 = SYSTEM_PROMPT_V1.replace(
    "2. Usá run_readonly_sql",
    """1d. Hay dos caminos de datos que no se mezclan:
    - lotes de ARCHIVOS CSV (ids B-...): pasan por ops_pipeline_runs, bronze_orders y silver_orders;
    - lotes de FUENTES EXTERNAS (API/base): pasan por ops_ingestion_runs, bronze_orders_src y silver_orders_src.
    Que un lote de fuente no tenga filas en las tablas del camino CSV es NORMAL: no es evidencia de una falla.
2. Usá run_readonly_sql""")
assert SYSTEM_PROMPT_V2 != SYSTEM_PROMPT_V1

# Runbooks v2: RB-06 (v1) y RB-15 (v2) se parecían tanto que la búsqueda trajo el equivocado (Fase 16, D49).
RUNBOOKS_CAMBIOS_V2 = {
    "RB-06": ("Tipos de dato inválidos en algunas filas de un archivo CSV",
              "Control bad_type_rate en FAIL en el pipeline de archivos CSV: ALGUNAS filas del archivo traen texto "
              "no numérico como N/A en amount, y el resto del lote está bien."),
    "RB-15": ("Cambio de tipo o de esquema en la base de origen",
              "Controles del contrato de datos (check_name contrato_...) en FAIL en ops_dq_results: TODO el lote de "
              "la fuente externa llegó con otro tipo (por ejemplo amount como string) o con campos nuevos. "
              "No es un problema de algunas filas: cambió la fuente, y apartar filas a cuarentena no lo arregla."),
}


def registrar_prompts():
    """Registra v1 y v2 si todavía no existen (idempotente). Devuelve {versión_lógica: versión_en_MLflow}."""
    import mlflow
    versiones = {}
    for nombre_logico, texto in (("v1", SYSTEM_PROMPT_V1), ("v2", SYSTEM_PROMPT_V2)):
        existente = None
        try:
            for v in range(1, 20):
                p = mlflow.genai.load_prompt(f"prompts:/{PROMPT_NOMBRE}/{v}")
                if p.template == texto:
                    existente = v
                    break
        except Exception:
            pass
        if existente is None:
            p = mlflow.genai.register_prompt(name=PROMPT_NOMBRE, template=texto,
                                             commit_message=f"SYSTEM {nombre_logico} del agente de incidentes",
                                             tags={"proyecto": "andes-incident-agent", "logica": nombre_logico})
            existente = p.version
        versiones[nombre_logico] = existente
    return versiones


def usar_prompt(version_mlflow):
    """Carga una versión del registro y la deja como SYSTEM del agente (investigate lee SYSTEM al empezar)."""
    global SYSTEM
    import mlflow
    SYSTEM = mlflow.genai.load_prompt(f"prompts:/{PROMPT_NOMBRE}/{version_mlflow}").template
    return SYSTEM


def usar_runbooks(version):
    """'v1' = los 15 de la Fase 16; 'v2' = con RB-06 y RB-15 reescritos. Vuelve a armar el índice de búsqueda."""
    cargar_runbooks_fuentes()
    if version == "v2":
        for rid, (titulo, sintomas) in RUNBOOKS_CAMBIOS_V2.items():
            spark.sql("UPDATE ops_runbooks SET title = :t, symptoms = :s WHERE runbook_id = :r",
                      {"t": titulo, "s": sintomas, "r": rid})
    _RB_CACHE.clear()
    return spark.table("ops_runbooks").where("runbook_id IN ('RB-06','RB-15')").select("runbook_id", "title").collect()

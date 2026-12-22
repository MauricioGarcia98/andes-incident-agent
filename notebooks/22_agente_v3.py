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


def usar_prompt(version_mlflow, fuente="registro"):
    """Carga una versión del prompt y la deja como SYSTEM del agente (investigate lee SYSTEM al empezar).
    fuente="registro": del registro de MLflow (lo usa quien evalúa, 22b; necesita permisos de dueño).
    fuente="publicado": de la copia publicada en ops_prompt_publicado (lo usa el job con permisos mínimos)."""
    global SYSTEM
    if fuente == "registro":
        import mlflow
        SYSTEM = mlflow.genai.load_prompt(f"prompts:/{PROMPT_NOMBRE}/{version_mlflow}").template
        return SYSTEM
    import hashlib
    fila = spark.sql("SELECT template, sha256 FROM ops_prompt_publicado WHERE prompt_name = :n AND version = :v",
                     {"n": PROMPT_NOMBRE, "v": int(version_mlflow)}).first()
    assert fila is not None, (f"La versión {version_mlflow} del prompt no está publicada en ops_prompt_publicado: "
                              "que una persona corra 22e_publicar_prompt")
    assert hashlib.sha256(fila.template.encode()).hexdigest() == fila.sha256, "La copia publicada no coincide con su hash"
    SYSTEM = fila.template
    return SYSTEM


def publicar_prompt(version_mlflow):
    """Fase 22a. Lo corre una PERSONA (dueña del esquema): copia una versión del registro a ops_prompt_publicado.
    Por qué: leer del registro de prompts pide CREATE FUNCTION + EXECUTE + MANAGE sobre el esquema (medido), y
    MANAGE le permitiría a la identidad técnica darse permisos a sí misma. Con la copia, al job le alcanza SELECT."""
    import hashlib, mlflow
    texto = mlflow.genai.load_prompt(f"prompts:/{PROMPT_NOMBRE}/{version_mlflow}").template
    spark.sql("""CREATE TABLE IF NOT EXISTS ops_prompt_publicado (prompt_name STRING, version INT, template STRING,
                 sha256 STRING, publicado_por STRING, publicado_en TIMESTAMP)""")
    spark.sql("""MERGE INTO ops_prompt_publicado d USING (SELECT :n AS prompt_name, :v AS version, :t AS template,
                 :h AS sha256) o ON d.prompt_name = o.prompt_name AND d.version = o.version
                 WHEN MATCHED THEN UPDATE SET template = o.template, sha256 = o.sha256,
                      publicado_por = current_user(), publicado_en = current_timestamp()
                 WHEN NOT MATCHED THEN INSERT (prompt_name, version, template, sha256, publicado_por, publicado_en)
                      VALUES (o.prompt_name, o.version, o.template, o.sha256, current_user(), current_timestamp())""",
              {"n": PROMPT_NOMBRE, "v": int(version_mlflow), "t": texto, "h": hashlib.sha256(texto.encode()).hexdigest()})
    return {"version": int(version_mlflow), "caracteres": len(texto)}


def usar_runbooks(version):
    """'v1' = los 15 de la Fase 16; 'v2' = con RB-06 y RB-15 reescritos. Vuelve a armar el índice de búsqueda."""
    cargar_runbooks_fuentes()
    if version == "v2":
        for rid, (titulo, sintomas) in RUNBOOKS_CAMBIOS_V2.items():
            spark.sql("UPDATE ops_runbooks SET title = :t, symptoms = :s WHERE runbook_id = :r",
                      {"t": titulo, "s": sintomas, "r": rid})
    _RB_CACHE.clear()
    return spark.table("ops_runbooks").where("runbook_id IN ('RB-06','RB-15')").select("runbook_id", "title").collect()

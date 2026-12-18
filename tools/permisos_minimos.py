"""Fase 22a: permisos mínimos para la identidad técnica del job (andes-job-runner).

Uso:  python3 tools/permisos_minimos.py <esquema>      (p. ej. andes_incident_test o andes_incident_prod)

Qué da y por qué (todo lo demás queda NEGADO por defecto en Unity Catalog):
- USE CATALOG / USE SCHEMA: poder "entrar"; no da acceso a ningún dato.
- CREATE TABLE en el esquema: algunas tablas de la v2 se crean con IF NOT EXISTS la primera vez.
- SELECT + MODIFY solo en las tablas que el job lee o escribe (lista de abajo).
- READ/WRITE en el volumen landing: archivos crudos y el estado de la API simulada.
- READ en el scope de secretos "andes": conexión a Neon y tokens de la API.
- EXECUTE en el esquema: cargar el prompt versionado del registro de MLflow.
NO recibe: las tablas con las respuestas de la evaluación (ops_scenarios*, ops_eval_results), las del
pipeline declarativo, ni nada fuera del esquema. Tampoco es dueña de nada: no puede borrar tablas.
"""
import sys
import time

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.workspace import AclPermission

CATALOG = "workspace"
NOMBRE_SP = "andes-job-runner"
TABLAS_DEL_JOB = [
    "bronze_orders", "bronze_orders_src", "bronze_raw_api", "gold_daily_sales", "ops_agent_audit",
    "ops_dq_results", "ops_incident_proposals", "ops_ingestion_runs", "ops_pipeline_runs",
    "ops_reconciliation", "ops_runbooks", "ops_source_watermarks", "silver_orders", "silver_orders_src",
    "silver_quarantine",
]
SOLO_LECTURA = ["ops_prompt_publicado"]   # el prompt aprobado: el job lo lee, no lo puede cambiar
PROHIBIDAS = ["ops_scenarios", "ops_scenarios_fuentes", "ops_scenarios_robustez", "ops_eval_results"]


def sql(w, wh, texto):
    r = w.statement_execution.execute_statement(statement=texto, warehouse_id=wh, wait_timeout="30s")
    while r.status.state.value in ("PENDING", "RUNNING"):
        time.sleep(2)
        r = w.statement_execution.get_statement(r.statement_id)
    if r.status.state.value != "SUCCEEDED":
        raise RuntimeError(f"{texto[:80]} -> {r.status.error.message[:200]}")
    return r.result.data_array if r.result else []


def main(esquema):
    w = WorkspaceClient()
    wh = next(x for x in w.warehouses.list() if x.name == "Serverless Starter Warehouse").id
    sp = next(iter(w.service_principals.list(filter=f'displayName eq "{NOMBRE_SP}"')))
    p = f"`{sp.application_id}`"
    fq = f"{CATALOG}.{esquema}"
    existentes = {r[1] for r in sql(w, wh, f"SHOW TABLES IN {fq}")}
    ordenes = [f"GRANT USE CATALOG ON CATALOG {CATALOG} TO {p}",
               f"GRANT USE SCHEMA, CREATE TABLE, EXECUTE ON SCHEMA {fq} TO {p}",
               f"GRANT READ VOLUME, WRITE VOLUME ON VOLUME {fq}.landing TO {p}"]
    ordenes += [f"GRANT SELECT, MODIFY ON TABLE {fq}.{t} TO {p}" for t in TABLAS_DEL_JOB if t in existentes]
    for t in SOLO_LECTURA:
        if t in existentes:
            ordenes += [f"REVOKE ALL PRIVILEGES ON TABLE {fq}.{t} FROM {p}", f"GRANT SELECT ON TABLE {fq}.{t} TO {p}"]
    # Por si alguna vez se dio de más: quitar cualquier permiso sobre las tablas prohibidas.
    ordenes += [f"REVOKE ALL PRIVILEGES ON TABLE {fq}.{t} FROM {p}" for t in PROHIBIDAS if t in existentes]
    for o in ordenes:
        sql(w, wh, o)
    w.secrets.put_acl("andes", sp.application_id, AclPermission.READ)
    faltan = [t for t in TABLAS_DEL_JOB if t not in existentes]
    print(f"{len(ordenes)} órdenes aplicadas en {fq}; secreto 'andes': READ.",
          f"Tablas que todavía no existen (las crea el job): {faltan}" if faltan else "")


if __name__ == "__main__":
    main(sys.argv[1])

# Proyecto DE-3 · Versión 3.0 — El proyecto definitivo

**Guía paso a paso, probada en Databricks Free Edition.**
**Continúa a `PASO_A_PASO_v2.md`.** Hacé primero la v1 (Fases 0 a 10) y la v2 (Fases 11 a 16). Esta guía usa sus tablas, sus notebooks, la base en Neon y el agente.

| | |
|---|---|
| **Qué agrega** | Lo que separa un ejercicio de un proyecto que se puede mantener: **todo como código** (bundle), **tests y CI**, un **pipeline declarativo** con historia de cambios (SCD2), **contrato de datos** en un archivo, **evaluación seria** del agente con versiones, **monitoreo y alertas**, y las caras que ve una persona: **dashboard, Genie y una App para aprobar** |
| **Nivel** | Mid |
| **Plataforma probada** | Databricks Free Edition (serverless) + Neon (plan gratuito) + GitHub Actions, diciembre de 2026. CLI de Databricks v1.32.0 |
| **Dónde corre cada cosa** | Los comandos `databricks ...`, `pytest` y `python3 tools/...` corren en **tu computadora** (o en la terminal de Claude Code). Los notebooks corren en **Databricks serverless**, como en la v1 y la v2 |

> **Cómo están marcados los cambios.** Igual que en la v1 y la v2:
> - **🧪 Qué pasó cuando lo probé** cuenta lo que salió de verdad, incluidos los errores.
> - **🤔 Por qué así** explica la decisión y qué otras opciones había.
> - **Resultado real** son números de una corrida, no estimaciones.
> - **REQUIERE UI** marca un paso con clics que no pude hacer yo: te digo exactamente qué hacer.

---

## Qué probé y qué no

| Fase | Pilar | Estado | Resumen |
|---|---|---|---|
| 17 — Asset Bundle | A | **PROBADO** | Todo lo desplegable (jobs, pipeline, alerta, dashboard, App) descrito en YAML. `validate --strict` OK en dev y prod; `destroy` + `deploy` recrea todo en 6 s. El job de 2 tareas corrió en 3 min 50 s. **Prod desplegado y corrido** (22.7). |
| 18 — Tests y CI | A | **PROBADO** | La lógica pura se movió a `src/andes_agent/` y `app/aprobaciones.py`: **51 tests en 0,1 s**. Probé que los tests muerden (romper la lógica a propósito los hace fallar). GitHub Actions corre los tests en cada push (22 s). El deploy automático desde CI es **REQUIERE UI** (secretos en GitHub). |
| 19 — Pipeline declarativo (Lakeflow) | B | **PROBADO** | Auto Loader + expectativas + AUTO CDC. `ldp_silver_orders` = silver de la v2 fila por fila (1410, 0 diferencias de valores). 279 filas fuera de contrato rescatadas y descartadas con registro. |
| 20 — Clientes con historia (SCD2) | B | **PROBADO** | 5 mudanzas → 5 versiones cerradas; un reintento no duplica; una segunda mudanza deja la historia completa (La Plata → Córdoba → Salta). La versión vigente coincide con la fuente en los 300 clientes. |
| 21 — Contrato de datos en YAML | B | **PROBADO** | Un único `contracts/orders.yml` lo usan el pipeline declarativo **y** el control de la ingesta. Bloquea el cambio de tipo y los valores fuera de dominio. |
| 22 — Permisos, evaluación seria, monitoreo | C | **PROBADO CON CAMBIOS** | Prompt versionado en MLflow; caso nuevo con dos fallas a la vez; evaluación con 3 repeticiones por versión (prompt v1: 7/9 en los 3 casos que comparten; prompt v2: **25/27 (92,6 %)**, rango 88,9–100 %; se adoptó la v2); vista de monitoreo diario y alerta SQL que **saltó por un motivo real**. Identidad técnica `andes-job-runner` con permisos mínimos: los dos jobs corren con ella en dev y prod, y la prueba de permisos da **9/9**. Leer el registro de prompts exige `MANAGE`, así que el job lee una copia publicada de solo lectura. **Prod** (22.7): primera corrida SUCCESS y reconciliación OK. |
| 23 — Dashboard, Genie, App, README | D | **PROBADO** (también por Nahuel en la interfaz) | Dashboard AI/BI de 2 páginas y 15 widgets, desde el bundle. Genie respondió bien **5 de 5** preguntas de prueba y las preguntas libres de Nahuel. **Nahuel aprobó en la App una propuesta real** (`RECONCILE_DELETES`): el job, con la identidad técnica, la aplicó en 92 s y la reconciliación pasó a **OK**. |

---

## V3-A. Por qué estos cuatro pilares

Al terminar la v2 el proyecto **funcionaba**, pero tenía los problemas típicos de un proyecto hecho a mano:

| Problema al final de la v2 | Qué pasaría en una empresa | Pilar que lo resuelve |
|---|---|---|
| Los jobs, el horario y los permisos se crearon con clics o con scripts sueltos | Nadie sabe cómo recrearlo si se borra; "en mi workspace anda" | **A**: Asset Bundle (todo en YAML, en Git) |
| La lógica importante (watermark, reconciliación, contrato) estaba dentro de notebooks | Para probar un cambio hay que correr todo en Databricks y mirar | **A**: lógica pura en `src/`, tests con `pytest`, CI |
| El pipeline estaba escrito a mano (MERGE, controles, tablas de errores) | Mucho código propio que mantener | **B**: pipeline declarativo: decís *qué* tabla querés y Databricks se encarga del *cómo* |
| Los clientes se sobrescribían: no se sabía dónde vivía alguien antes | Reportes históricos mal hechos | **B**: SCD tipo 2 (historia de cambios) |
| El contrato de datos estaba duplicado en Python y en la documentación | Se desincronizan | **B**: un solo YAML |
| El agente se evaluó con 1 o 2 corridas, sin versionar el prompt | "Mejoré el prompt" sin poder demostrarlo | **C**: prompt versionado + evaluación con repeticiones |
| Nadie se entera si el agente empeora o gasta de más | Te enterás por la factura | **C**: vista de monitoreo + alerta |
| Para aprobar había que abrir un notebook y editar una celda | Un humano que aprueba sin ver la evidencia | **D**: App de aprobaciones; dashboard y Genie para mirar |

> **🤔 Por qué este orden.** Primero el bundle (A), porque todo lo demás se despliega con él. Después los datos (B), porque la evaluación y el dashboard leen esas tablas. Después el agente (C). Al final las caras (D), que muestran todo lo anterior.

### Estructura final del repo

```
andes-incident-agent/
├── databricks.yml               ← el bundle: variables y destinos (dev, prod)
├── resources/                   ← un YAML por recurso desplegable
│   ├── andes_incidentes.job.yml     job: ingesta → investigar
│   ├── andes_ldp.pipeline.yml       pipeline declarativo
│   ├── andes_alerta.alert.yml       alerta SQL
│   ├── andes_dashboard.dashboard.yml
│   ├── andes_aplicar.job.yml        job que ejecuta lo aprobado
│   ├── andes_app.app.yml            App de aprobaciones
│   └── andes_permisos.job.yml       prueba de permisos mínimos (Fase 22a)
├── src/andes_agent/             ← lógica pura (sin Spark): se prueba en tu PC
├── app/                         ← App (Streamlit) + sus reglas puras
├── contracts/orders.yml         ← el contrato de datos
├── pipelines/andes_ldp/         ← código del pipeline declarativo
├── dashboards/                  ← JSON del dashboard (lo genera tools/build_dashboard.py)
├── genie/                       ← definición del espacio Genie y su última prueba
├── notebooks/                   ← los de la v1/v2 + los nuevos 17 a 23
├── tests/                       ← pytest
├── tools/                       ← scripts que corren en tu PC (incluye permisos_minimos.py)
├── .github/workflows/ci.yml     ← CI
└── pyproject.toml
```

---

# Fase 17 — Todo como código: el Asset Bundle

**Objetivo:** que con **un comando** se cree (o se borre) todo lo que el proyecto necesita en Databricks, igual en tu workspace que en el de otra persona.

> **🤔 Qué es un bundle y qué alternativas había.**
> Un *Databricks Asset Bundle* (ahora también llamado *Declarative Automation Bundle*) es una carpeta con un `databricks.yml` que describe recursos: jobs, pipelines, dashboards, apps, alertas. El CLI los compara con lo que hay en el workspace y crea, cambia o borra lo necesario.
>
> | Opción | Ventaja | Por qué no |
> |---|---|---|
> | Clics en la interfaz | Fácil la primera vez | No se puede revisar ni repetir; no queda en Git |
> | Scripts con el SDK de Python (lo que usé en la v1/v2) | Flexible | Tenés que programar vos "si existe, actualizalo; si no, crealo" |
> | Terraform | Estándar de la industria | Otra herramienta y otro lenguaje; más de lo que este proyecto necesita |
> | **Bundle** | Lo trae el CLI de Databricks; YAML simple; dev y prod con el mismo archivo | — |

## 17.1 Instalar el CLI de Databricks

En tu computadora (Linux o Mac; en Windows usá WSL o el instalador de la documentación):

```bash
curl -fsSL https://raw.githubusercontent.com/databricks/setup-cli/main/install.sh | sh
```

```bash
databricks --version
```

### 🧪 Qué pasó cuando lo probé
- En la máquina de la prueba, la API de GitHub devolvía `403`, y el instalador la usa para buscar "la última versión".
- **Solución:** bajar el zip de una versión fija, directo desde la página de *releases*:

```bash
curl -fsSLo /tmp/cli.zip https://github.com/databricks/cli/releases/download/v1.32.0/databricks_cli_1.32.0_linux_amd64.zip
```

```bash
mkdir -p ~/.local/bin && unzip -o /tmp/cli.zip databricks -d ~/.local/bin && ~/.local/bin/databricks --version
```

- Fijar la versión tiene además una ventaja: todos usan el mismo CLI.

**Autenticación:** el CLI lee las mismas dos variables de entorno que usamos desde la v1, `DATABRICKS_HOST` y `DATABRICKS_TOKEN`. No hace falta configurar un perfil. Comprobalo con:

```bash
databricks current-user me -o json | python3 -c "import json,sys; print('usuario OK:', bool(json.load(sys.stdin)['userName']))"
```

## 17.2 El archivo central: `databricks.yml`

**`databricks.yml`** (68 líneas)

```yaml
# Bundle de la v3 (Fase 17): todo lo que se despliega en Databricks, descrito como código.
# Comandos (ver PASO_A_PASO_v3.md):  databricks bundle validate --strict  |  deploy  |  run  |  destroy
bundle:
  name: andes-incident-agent

include:
  - resources/*.yml

# Solo subimos lo que Databricks necesita para correr (no la documentación ni los tests).
sync:
  exclude:
    - docs/**
    - tests/**
    - tools/**
    - "*.md"
    - .github/**

variables:
  catalog:
    description: Catálogo de Unity Catalog
    default: workspace
  schema:
    description: Esquema donde viven las tablas del proyecto
    default: andes_incident_test
  warehouse_id:
    description: SQL warehouse que evalúa la alerta (el serverless que trae Free Edition)
    lookup:
      warehouse: Serverless Starter Warehouse
  alerta_cron:
    description: Cuándo se evalúa la alerta (formato Quartz). Una vez por día alcanza.
    default: "0 7 8 * * ?"
  limite_investigaciones:
    description: Cuántos lotes investiga el agente por corrida (cada uno cuesta ~13 mil tokens)
    default: "2"
  prompt_version:
    description: Versión del prompt del agente en el registro de MLflow que usa el job (2 = adoptada en la Fase 22b)
    default: "2"
  job_runner:
    description: Identidad técnica (service principal) con permisos mínimos con la que corren los jobs (Fase 22a)
    lookup:
      service_principal: andes-job-runner
  app_name:
    description: Nombre de la App (único en el workspace, máx. 30 caracteres, minúsculas y guiones)
    default: andes-aprob-${workspace.current_user.domain_friendly_name}

# La identidad de los jobs necesita LEER los notebooks que el bundle sube (nada más: CAN_VIEW).
permissions:
  - level: CAN_MANAGE
    user_name: ${workspace.current_user.userName}
  - level: CAN_VIEW
    service_principal_name: ${var.job_runner}

targets:
  dev:
    default: true
    mode: development
    workspace:
      # Por defecto un bundle va a ~/.bundle. Lo ponemos DENTRO de la carpeta permitida del proyecto.
      root_path: /Workspace/Users/${workspace.current_user.userName}/andes-incident-agent-test/bundle/${bundle.target}

  prod:
    mode: production
    workspace:
      root_path: /Workspace/Users/${workspace.current_user.userName}/andes-incident-agent-test/bundle/${bundle.target}
    variables:
      schema: andes_incident_prod
      limite_investigaciones: "6"
      app_name: andes-aprobaciones
```

**Qué tenés que entender de este archivo:**
- **`include`**: cada recurso vive en su propio archivo dentro de `resources/`. El nombre sigue la convención `<nombre>.<tipo>.yml`.
- **`sync.exclude`**: lo que **no** se sube al workspace (documentación, tests, scripts de tu PC).
- **`variables`**: catálogo, esquema, warehouse… Así el mismo código sirve para dev y para prod.
  - `warehouse_id` usa `lookup`: el bundle busca el ID por nombre. No hay que copiarlo a mano.
- **`targets`**:
  - **`dev`** usa `mode: development`. Los recursos aparecen con el prefijo `[dev tu_usuario]` y los horarios quedan en pausa.
  - **`prod`** cambia el esquema a `andes_incident_prod`.
- **`root_path`**: por defecto un bundle se sube a `~/.bundle/`. Lo pusimos **dentro de la carpeta permitida del proyecto** (`andes-incident-agent-test/bundle/dev`), para no tocar nada fuera de ella.

> **Prod se despliega en la Fase 22.7**, después de crear la identidad técnica. Primero hay que preparar el esquema vacío (lo hace una persona) y darle permisos a la identidad. Recién después viene `bundle deploy -t prod`.

### Un cambio chico en `00_config` (de la v1)

Para que el mismo notebook sirva en dev y en prod, el esquema ahora puede llegar como parámetro del job:

```python
SCHEMA = "andes_incident_test"
# v3: un Job desplegado con el bundle puede pasar otro esquema como parámetro "schema" (entorno dev/prod).
# Sin ese parámetro (v1, v2, o corriendo a mano) queda el de siempre.
try:
    SCHEMA = dbutils.widgets.get("schema") or SCHEMA
except Exception:
    pass
```

## 17.3 El job: ingesta → investigar

**`resources/andes_incidentes.job.yml`** (30 líneas)

```yaml
resources:
  jobs:
    andes_incidentes:
      name: andes-incidentes-v3
      description: Ingesta incremental desde la fuente (contrato + reconciliación) y agente que investiga lo que falló.
      max_concurrent_runs: 1                                 # dos corridas a la vez moverían el mismo watermark
      # Fase 22a: corre como la identidad técnica con permisos mínimos, no como vos.
      run_as:
        service_principal_name: ${var.job_runner}
      parameters:
        - name: schema
          default: ${var.schema}
      tasks:
        - task_key: ingesta
          notebook_task:
            notebook_path: ../notebooks/17_tarea_ingesta.py
            base_parameters:
              batch_id: "J-{{job.run_id}}"
        - task_key: investigar
          depends_on:
            - task_key: ingesta
          notebook_task:
            notebook_path: ../notebooks/17_tarea_investigar.py
            base_parameters:
              limite: ${var.limite_investigaciones}
              prompt_version: ${var.prompt_version}
      # Sin horario a propósito: cada corrida usa el modelo. Para programarlo, descomentá y elegí la hora.
      # schedule:
      #   quartz_cron_expression: "0 15 6 * * ?"
      #   timezone_id: America/Argentina/Buenos_Aires
```

- **`max_concurrent_runs: 1`**: dos corridas a la vez moverían el mismo watermark (lo aprendimos en la Fase 14).
- **`batch_id: "J-{{job.run_id}}"`**: cada corrida tiene un lote con nombre único, que sale del id de la corrida.
- **Sin horario**: cada corrida usa el modelo de lenguaje (unos 13 mil tokens por investigación). Lo dejé comentado para que lo actives vos.

Las dos tareas son notebooks cortos que reutilizan todo lo de la v2. Primero, la base común de la v3:

**`notebooks/17_v3_base.py`** (52 líneas)

```python
# Databricks notebook source
# MAGIC %run ./16_agente_fuentes

# COMMAND ----------

# v3: la lógica pura vive en src/andes_agent (probada con pytest, Fase 18). Acá la hacemos importable.
# El bundle sube el repo así:  <raíz>/notebooks/este_notebook  y  <raíz>/src/andes_agent/...
import os
import sys


def _raiz_del_repo():
    ruta = dbutils.notebook.entry_point.getDbutils().notebook().getContext().notebookPath().get()
    return "/Workspace" + os.path.dirname(os.path.dirname(ruta))


RAIZ = _raiz_del_repo()
if f"{RAIZ}/src" not in sys.path:
    sys.path.insert(0, f"{RAIZ}/src")

import andes_agent
from andes_agent import contrato as contrato_lib, diagnostico, reconciliacion as rec_lib, sql_guard, watermark as wm_lib

print("andes_agent", andes_agent.__version__, "desde", RAIZ, "| esquema", SCHEMA)

# COMMAND ----------

# Fase 21: el contrato sale del YAML (contracts/orders.yml), el MISMO que usa el pipeline declarativo.
# Reemplaza al CONTRATO_ORDERS escrito en Python de la Fase 15: una sola definición, dos usos.
CONTRATO = contrato_lib.cargar(f"{RAIZ}/contracts/orders.yml")


def verificar_contrato(batch_id):
    """Igual que en la Fase 15 (mismo nombre, misma salida), pero las reglas vienen del YAML."""
    df = spark.read.option("multiLine", True).json(f"{RAW}/{batch_id}/orders.json")
    if not df.columns:
        return True, "lote vacío: nada que verificar"
    filas = contrato_lib.verificar_esquema(dict(df.dtypes), CONTRATO)
    # Las reglas de valores solo tienen sentido si el tipo está bien (si amount es texto, ">= 0" no aplica).
    tipos_ok = all(f[1] == "PASS" for f in filas)
    if tipos_ok:
        for nombre, expr in contrato_lib.reglas_de_valores(CONTRATO).items():
            fuera = df.where(f"NOT ({expr}) OR ({expr}) IS NULL").count()
            filas.append((f"contrato_{nombre}", "PASS" if fuera == 0 else "FAIL", float(fuera), 0.0,
                          f"{fuera} filas no cumplen: {expr}"))
    spark.sql("DELETE FROM ops_dq_results WHERE batch_id = :b AND check_name LIKE 'contrato_%'", {"b": batch_id})
    ahora = dt.datetime.now(dt.timezone.utc)
    spark.createDataFrame([(batch_id, *f, ahora) for f in filas],
                          "batch_id string, check_name string, status string, metric double, threshold double, "
                          "detail string, checked_at timestamp").write.mode("append").saveAsTable("ops_dq_results")
    fallas = [f"{f[0]}: {f[4]}" for f in filas if f[1] == "FAIL"]
    return (not fallas), ("; ".join(fallas) if fallas else f"{len(filas)} controles en PASS (contrato v{CONTRATO['version']})")
```

> **🤔 Por qué `_raiz_del_repo()`.** El bundle sube el repo como `<raíz>/notebooks/...` y `<raíz>/src/...`. El notebook averigua dónde está su propia carpeta y agrega `<raíz>/src` a `sys.path`. Así **el mismo** `src/andes_agent` que probás con `pytest` en tu PC es el que se importa en Databricks: no hay dos copias.

**`notebooks/17_tarea_ingesta.py`** (21 líneas)

```python
# Databricks notebook source
# Tarea 1 del Job v3: traer lo nuevo de la fuente, controlar el contrato, cargar y reconciliar.
dbutils.widgets.text("batch_id", "")
dbutils.widgets.text("schema", "andes_incident_test")

# COMMAND ----------

# MAGIC %run ./17_v3_base

# COMMAND ----------

import json

batch_id = dbutils.widgets.get("batch_id")
assert batch_id, "falta el parámetro batch_id (el Job lo arma con el id de la corrida)"
ciclo = ciclo_incremental(batch_id, controles=[verificar_contrato])
rec = reconciliar(batch_id) if ciclo["estado"] == "SUCCESS" else None
print(ciclo, rec, sep="\n")

# La tarea termina bien aunque la fuente haya fallado: la falla quedó registrada y la investiga la tarea 2.
dbutils.notebook.exit(json.dumps({"ciclo": ciclo, "reconciliacion": rec}, default=str, ensure_ascii=False))
```

**`notebooks/17_tarea_investigar.py`** (36 líneas)

```python
# Databricks notebook source
# Tarea 2 del Job v3: investigar con el agente los lotes con problema que todavía no tienen propuesta.
dbutils.widgets.text("limite", "2")        # cuántos por corrida: cada investigación cuesta ~13 mil tokens
dbutils.widgets.text("schema", "andes_incident_test")
dbutils.widgets.text("prompt_version", "2")  # versión del prompt en el registro de MLflow (adoptada en la Fase 22b)

# COMMAND ----------

# MAGIC %run ./22_agente_v3

# COMMAND ----------

import json

# Fase 22b: versión ADOPTADA tras la evaluación con repeticiones (prompt v2 + runbooks v2: 25/27 contra 7/9
# de v1 en los casos comparables). El número de versión de MLflow queda impreso en la salida de la corrida.
# Solo CARGA la versión adoptada, y desde la copia PUBLICADA (ops_prompt_publicado), no del registro:
# leer el registro de prompts exige MANAGE sobre el esquema, y la identidad técnica no debe tenerlo (Fase 22a).
VERSION_PROMPT = int(dbutils.widgets.get("prompt_version"))
usar_prompt(VERSION_PROMPT, fuente="publicado")
usar_runbooks("v2")
print("prompt MLflow versión", VERSION_PROMPT, "| runbooks v2")

LIMITE = int(dbutils.widgets.get("limite"))
pendientes = lotes_pendientes()
print(len(pendientes), "lotes con problema y sin propuesta:", pendientes)

resultados = []
for b in pendientes[:LIMITE]:
    o = investigate(b)                       # NO es dry_run: deja la propuesta PENDING_APPROVAL para un humano
    resultados.append({k: o[k] for k in ("batch_id", "root_cause", "action", "outcome", "proposal_id",
                                         "prompt_tokens", "completion_tokens", "nombres_rotos")})
    print(resultados[-1])

dbutils.notebook.exit(json.dumps({"prompt_version": VERSION_PROMPT, "pendientes": len(pendientes),
                                  "investigados": resultados}, default=str))
```

## 17.4 Validar, desplegar, correr y destruir

```bash
databricks bundle validate --strict
```

```bash
databricks bundle deploy
```

```bash
databricks bundle run andes_incidentes
```

```bash
databricks bundle destroy
```

- `--strict` convierte las advertencias en errores. Conviene usarlo siempre: las advertencias suelen ser errores futuros.
- `destroy` borra **solo** lo que creó el bundle. Te pide confirmación.

### 🧪 Qué pasó cuando lo probé
1. **Primer `validate --strict`: falló por dos advertencias.**
   - `.github/**` en `sync.exclude` no coincidía con ningún archivo, porque todavía no había creado la carpeta. Se arregló al crear el CI (Fase 18).
   - La propiedad `development: true` del pipeline está **obsoleta**. La quité: el modo dev ya lo da `mode: development`.
2. **`deploy`** creó el job en segundos. **`destroy`** dejó 0 jobs. Un nuevo **`deploy`** lo recreó en **6 s**. Eso es "todo como código": borrar no da miedo.
3. **`bundle run andes_incidentes`: SUCCESS en 3 min 50 s.**

### Resultado real (corrida del 18-12-2026)

| Tarea | Resultado |
|---|---|
| ingesta | Lote `J-930124569252776`: SUCCESS, **135 filas** traídas (margen de 10 min), 0 actualizadas, 0 insertadas (nada nuevo en la fuente). Reconciliación: **EXTRA_EN_LAGO +3** (el borrado físico de la Fase 16, todavía sin marcar) |
| investigar | 12 lotes pendientes; investigó 2 (el límite): `B-20261203-mis` → `missing_file / REQUEST_SOURCE_RESEND` y `B-20261203-vol` → `volume_drop / REQUEST_SOURCE_RESEND`, ~16 mil tokens cada uno, ambas propuestas en `PENDING_APPROVAL` |

### Errores comunes
| Error | Causa | Solución |
|---|---|---|
| `Error: ... does not match any files` con `--strict` | Un patrón de `sync.exclude` apunta a algo que no existe | Crear la carpeta o sacar el patrón |
| El job no encuentra `andes_agent` | Corriste el notebook desde otra carpeta, sin el bundle | Desplegá con el bundle: la raíz del repo tiene que estar arriba de `notebooks/` |
| Recursos con `[dev tu_usuario]` en el nombre | Es lo esperado en `mode: development` | — |

---

# Fase 18 — Tests en tu PC y CI en GitHub

**Objetivo:** que un error en la lógica importante se detecte **en segundos y antes de desplegar**, no en Databricks.

> **🤔 Qué se puede testear fuera de Databricks.** Todo lo que no necesita Spark ni la red: cálculos de watermark, diagnóstico de reconciliación, reglas del contrato, el guardián de SQL, el diagnóstico sin IA, las reglas de aprobación. Esa lógica se movió de los notebooks a **funciones puras** en `src/andes_agent/`. Los notebooks ahora las importan.
>
> Alternativas: testear notebooks con Databricks Connect, o con jobs de prueba. Son más lentas (minutos) y gastan cuota. Para lógica pura, `pytest` local tarda **0,1 s**.

## 18.1 El paquete: `pyproject.toml`

**`pyproject.toml`** (13 líneas)

```toml
[project]
name = "andes-agent"
version = "3.0.0"
description = "Lógica pura del agente de incidentes de AndesRetail (se prueba sin Databricks)"
requires-python = ">=3.10"
dependencies = ["pyyaml>=6"]

[project.optional-dependencies]
test = ["pytest>=8"]

[tool.pytest.ini_options]
pythonpath = ["src", "app"]
testpaths = ["tests"]
```

- `pip install -e ".[test]"` instala el paquete "editable" y `pytest`.
- `pythonpath = ["src", "app"]`: los tests importan `andes_agent` y las reglas de la App sin instalar nada más.

## 18.2 La lógica pura

**`src/andes_agent/watermark.py`** (27 líneas)

```python
"""Reglas del watermark de la ingesta incremental (Fase 14)."""
import datetime as dt

ORIGEN = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)


def a_utc(valor):
    """Spark devuelve timestamps SIN zona (en la zona de la sesión, que fijamos en UTC): les ponemos UTC."""
    if valor is None:
        return None
    return valor.replace(tzinfo=dt.timezone.utc) if valor.tzinfo is None else valor.astimezone(dt.timezone.utc)


def desde(watermark, lookback_min=10):
    """Desde cuándo pedir: el watermark menos un margen por relojes desfasados; sin watermark, desde el origen."""
    wm = a_utc(watermark)
    return ORIGEN if wm is None else wm - dt.timedelta(minutes=lookback_min)


def avanzar(actual, candidato):
    """El watermark nunca retrocede: devuelve el mayor de los dos (o el que no sea None)."""
    actual, candidato = a_utc(actual), a_utc(candidato)
    if candidato is None:
        return actual
    if actual is None:
        return candidato
    return max(actual, candidato)
```

**`src/andes_agent/reconciliacion.py`** (28 líneas)

```python
"""Diagnóstico de la reconciliación fuente–lago (Fase 15)."""


def diagnosticar(vigentes_fuente, vigentes_lago):
    """Compara pedidos VIGENTES de las dos puntas. El signo de la diferencia dice qué pasó."""
    diferencia = vigentes_lago - vigentes_fuente
    if diferencia == 0:
        return "OK", diferencia, "La fuente y el lago coinciden."
    if diferencia > 0:
        return ("EXTRA_EN_LAGO", diferencia,
                f"El lago tiene {diferencia} pedidos vigentes de más: probable borrado físico en la fuente, "
                "que la ingesta incremental no puede ver.")
    return ("FALTAN_EN_LAGO", diferencia,
            f"Faltan {-diferencia} pedidos vigentes en el lago: extracción incompleta, watermark adelantado "
            "o una carga que no terminó.")


def vigentes_desde_counts(counts):
    """De la respuesta de /counts a pedidos vigentes: total menos bajas lógicas."""
    return counts["orders_total"] - counts["orders_deleted"]


def freno_borrados(candidatos, total_vigentes, max_proporcion=0.05):
    """None si se puede marcar; si no, el motivo. Un borrado real afecta a pocas filas."""
    if total_vigentes and candidatos / total_vigentes > max_proporcion:
        return (f"habría que marcar {candidatos} de {total_vigentes} ({candidatos / total_vigentes:.0%}); "
                f"máximo permitido {max_proporcion:.0%}")
    return None
```

**`src/andes_agent/reintentos.py`** (21 líneas)

```python
"""Política de reintentos del recolector (Fase 13)."""

REINTENTABLES = {429, 500, 502, 503, 504}


def es_reintentable(status):
    """429 y 5xx se reintentan; cualquier otro 4xx falla enseguida (un 401 no se arregla esperando)."""
    return status in REINTENTABLES


def pausa(espera, retry_after=None):
    """Cuánto esperar antes del próximo intento: lo que diga Retry-After (si es un número), o la espera actual."""
    try:
        return max(float(retry_after), 0.0) if retry_after is not None else float(espera)
    except (TypeError, ValueError):
        return float(espera)


def esperas(max_intentos=5, inicial=1.0):
    """Las esperas entre intentos con espera exponencial: 1, 2, 4, 8 para 5 intentos."""
    return [inicial * 2 ** i for i in range(max_intentos - 1)]
```

**`src/andes_agent/sql_guard.py`** (30 líneas)

```python
"""Primera capa del control de SQL de solo lectura (Fase 5).

Solo mira el TEXTO de la consulta. La capa que decide es el plan de Spark (EXPLAIN), que vive en el
notebook porque necesita Spark. Esta capa existe para rechazar rápido y con un mensaje claro.
"""
import re

FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|merge|truncate|grant|revoke|copy|call|replace)\b", re.I)
_TABLAS = re.compile(r"(?i)\b(?:from|join)\s+([a-z0-9_\.`]+)")


def tablas_mencionadas(query):
    """Tablas que aparecen después de FROM o JOIN (sin catálogo ni esquema, en minúsculas)."""
    return {t.replace("`", "").split(".")[-1].lower() for t in _TABLAS.findall(query)}


def revisar_texto(query, permitidas):
    """Devuelve None si el texto pasa, o un mensaje de error si no."""
    q = (query or "").strip().rstrip(";")
    if ";" in q:
        return "Solo se permite una sentencia."
    if not re.match(r"(?is)^\s*select\b", q):
        return "Solo se permiten consultas SELECT."
    if FORBIDDEN.search(q):
        return "La consulta contiene una palabra no permitida."
    usadas = tablas_mencionadas(q)
    if not usadas <= set(permitidas):
        return f"Tablas no permitidas: {sorted(usadas - set(permitidas))}. Permitidas: {sorted(permitidas)}"
    return None
```

**`src/andes_agent/diagnostico.py`** (37 líneas)

```python
"""Piezas del agente que no necesitan al modelo: línea base, refuerzos y limpieza de nombres (Fase 16)."""


def nombre_limpio(nombre):
    """gpt-oss a veces filtra su formato interno en el nombre de la herramienta
    ('get_dq_results<|channel|>commentary'). Nos quedamos con lo anterior a '<|'."""
    return (nombre or "").split("<|")[0].strip()


def faltantes(tools_called, hay_ingesta, exigir_runbook=True, exigir_fuentes=False):
    """Qué herramientas faltan consultar antes de proponer. Todas juntas, en un solo mensaje."""
    faltan = []
    if exigir_fuentes and hay_ingesta:
        faltan += [t for t in ("get_ingestion_history", "get_source_state") if t not in tools_called]
    if exigir_runbook and "search_runbooks" not in tools_called:
        faltan.append("search_runbooks")
    return faltan


def baseline_fuentes(ingestas, checks, reconciliaciones):
    """Línea base SIN IA para las seis fallas de fuentes. Recibe lo mismo que devuelven las herramientas."""
    o = next((i for i in ingestas if i.get("fuente") == "orders"), None)
    codigos = (o or {}).get("codigos_http") or ""
    estado = (o or {}).get("estado")
    if estado == "SOURCE_DOWN" and ("401" in codigos or "403" in codigos):
        return "auth_expired", "ROTATE_CREDENTIALS"
    if estado == "SOURCE_DOWN":
        return "source_down", "RETRY_INGESTION"
    if estado == "INCOMPLETE":
        return "partial_page", "RETRY_INGESTION"
    if any(c["status"] == "FAIL" and c["check_name"].startswith("contrato_") for c in checks):
        return "source_schema_change", "REQUEST_SOURCE_RESEND"
    if any(r["estado"] == "EXTRA_EN_LAGO" for r in reconciliaciones):
        return "hard_delete", "RECONCILE_DELETES"
    if "429" in codigos:
        return "rate_limited", "REDUCE_INGESTION_RATE"
    return "unknown", "ESCALATE_TO_HUMAN"
```

(El de contrato está en la Fase 21.)

## 18.3 Los tests

Dos ejemplos. El resto están en `tests/`.

**`tests/test_watermark.py`** (30 líneas)

```python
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
```

**`tests/test_diagnostico.py`** (45 líneas)

```python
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
```

> **🤔 Un test con datos reales.** `test_diagnostico` usa la **evidencia guardada de la Fase 16**: los mismos números que vio el agente. Si alguien cambia el diagnóstico sin IA y deja de dar 6/6 sobre esos casos, el test falla.

```bash
pip install -e ".[test]"
```

```bash
pytest -v
```

### 🧪 Qué pasó cuando lo probé: ¿los tests muerden?
Un test que nunca falla no sirve. Rompí la lógica **a propósito** y corrí los tests:

| Rotura introducida | Resultado |
|---|---|
| `avanzar()` del watermark devuelve el candidato aunque sea más viejo (el watermark retrocede) | **1 failed** |
| La reconciliación resta al revés (fuente − lago) | **2 failed** |

Después restauré el código. **Resultado real:** 36 tests en la Fase 18; **51 en 0,09 s** al terminar la Fase 23 (se sumaron los de la App).

## 18.4 CI con GitHub Actions

**`.github/workflows/ci.yml`** (45 líneas)

```yaml
# CI de la v3 (Fase 18b).
#  - tests: en cada push y en cada PR. No necesita Databricks ni secretos.
#  - bundle_dev: solo en PR hacia main, y solo si cargaste los secretos DATABRICKS_HOST y DATABRICKS_TOKEN
#    en GitHub (Settings > Secrets and variables > Actions). Valida y despliega el bundle en dev.
name: ci

on:
  push:
  pull_request:
    branches: [main]

permissions:
  contents: read

jobs:
  tests:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"          # la misma versión que serverless
      - run: pip install -e ".[test]"
      - run: pytest -v

  bundle_dev:
    if: github.event_name == 'pull_request'
    needs: tests
    runs-on: ubuntu-latest
    env:
      DATABRICKS_HOST: ${{ secrets.DATABRICKS_HOST }}
      DATABRICKS_TOKEN: ${{ secrets.DATABRICKS_TOKEN }}
    steps:
      - uses: actions/checkout@v4
      - name: ¿Hay credenciales?
        id: cred
        run: |
          if [ -n "$DATABRICKS_TOKEN" ]; then echo "hay=si" >> "$GITHUB_OUTPUT"; else echo "hay=no" >> "$GITHUB_OUTPUT"; echo "Sin secretos: se saltea el despliegue."; fi
      - uses: databricks/setup-cli@main
        if: steps.cred.outputs.hay == 'si'
      - name: Validar y desplegar en dev
        if: steps.cred.outputs.hay == 'si'
        run: |
          databricks bundle validate --strict -t dev
          databricks bundle deploy -t dev
```

- **`tests`** corre en **cada push y cada PR**. No necesita ninguna credencial.
- **`bundle_dev`** valida y despliega en dev **solo en un PR hacia `main`**, y **solo si** existen los secretos `DATABRICKS_HOST` y `DATABRICKS_TOKEN` en GitHub. Sin secretos se saltea (no falla).

### Resultado real
- Corrida de Actions sobre la rama de trabajo: **`tests` success en 22 s**; `bundle_dev` **skipped** (era un push, sin PR ni secretos).

### REQUIERE UI — activar el deploy desde CI
1. En GitHub: tu repo → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**.
2. Creá `DATABRICKS_HOST` con `<WORKSPACE_URL>` (con `https://`).
3. Creá `DATABRICKS_TOKEN` con un token **nuevo** solo para CI (en Databricks: tu usuario → **Settings** → **Developer** → **Access tokens**, con vencimiento corto).
4. Abrí un PR hacia `main`: el job `bundle_dev` tiene que pasar de *skipped* a *success*.
5. Contame si pasó y cuánto tardó.

---

# Fase 19 — El pipeline declarativo (Lakeflow)

**Objetivo:** reemplazar el pipeline escrito a mano de la v2 (leer JSON, controlar, `MERGE`) por uno **declarativo**, y demostrar que da **el mismo resultado**.

> **🤔 Qué cambia con "declarativo".**
> - En la v2 escribiste **cómo** hacer cada paso: leer, filtrar, `MERGE`, registrar errores, cuidar no reprocesar.
> - En un pipeline declarativo (Lakeflow Spark Declarative Pipelines, antes llamado DLT) escribís **qué** tabla querés y con qué reglas. Databricks se encarga del orden, de procesar solo lo nuevo, de reintentar y de registrar cuántas filas pasaron cada regla.
>
> | Pieza | En la v2 (a mano) | En la v3 (declarativo) |
> |---|---|---|
> | Leer solo archivos nuevos | Lista de lotes + watermark | **Auto Loader** (`cloudFiles`) recuerda qué leyó |
> | Controles de calidad | Funciones + tabla `ops_dq_results` | **Expectativas** (`expect_all_or_drop`); los conteos quedan en el *event log* |
> | Aplicar cambios (altas, modificaciones, bajas) | `MERGE` con deduplicación y condición de fecha | **AUTO CDC** (`create_auto_cdc_flow`), con secuencia por `updated_at` |
> | Gold | `CREATE OR REPLACE` | **Vista materializada** (se recalcula sola) |
>
> **Por qué no tiré la v2:** el agente, la reconciliación y las propuestas leen las tablas de la v2. El pipeline declarativo corre **en paralelo** con prefijo `ldp_`, y en la Fase 19b demuestro que ambos coinciden. En un proyecto real, una vez verificado, apagarías el viejo.

## 19.1 El recurso del pipeline

**`resources/andes_ldp.pipeline.yml`** (15 líneas)

```yaml
resources:
  pipelines:
    andes_ldp:
      name: andes-ldp-v3
      catalog: ${var.catalog}
      schema: ${var.schema}
      serverless: true
      continuous: false             # se corre a pedido (o como tarea del Job), no está prendido siempre
      root_path: ../pipelines/andes_ldp
      libraries:
        - glob:
            include: ../pipelines/andes_ldp/transformations/**
      configuration:
        andes.raiz: ${workspace.file_path}
        andes.raw: /Volumes/${var.catalog}/${var.schema}/landing/raw
```

- **`serverless: true`**: Free Edition solo tiene serverless.
- **`continuous: false`**: corre a pedido. Prendido siempre gastaría cuota sin necesidad.
- **`configuration`**: le pasa al código la raíz del repo (para importar el contrato y `andes_agent`) y la carpeta de archivos crudos de la v2.

## 19.2 El código de los pedidos

**`pipelines/andes_ldp/transformations/orders.py`** (67 líneas)

```python
# Pipeline declarativo de la v3 (Fase 19): Bronze -> Silver -> Gold de PEDIDOS, desde los JSON crudos
# que deja el recolector de la v2 en el volumen (raw/<lote>/orders.json).
# Lo declarativo: decís QUÉ tabla querés y con qué reglas; Lakeflow decide el orden, el estado y los reintentos.
import sys

from pyspark import pipelines as dp
from pyspark.sql import functions as F

# La lógica pura (contrato en YAML) vive en src/: el bundle pasa la raíz del repo como configuración.
RAIZ = spark.conf.get("andes.raiz")
sys.path.insert(0, f"{RAIZ}/src")
from andes_agent.contrato import cargar, reglas_de_valores  # noqa: E402

CONTRATO = cargar(f"{RAIZ}/contracts/orders.yml")
RAW = spark.conf.get("andes.raw")

# Esquema EXPLÍCITO, sacado del contrato: el tipo "de verdad" de cada campo. Lo que no encaje
# (por ejemplo amount como texto) no se convierte en silencio: va a la columna _rescued_data.
_SPARK = {"string": "string", "double": "double", "boolean": "boolean"}
ESQUEMA = ", ".join(f"{c} {_SPARK[r['tipos_json'][0]]}" for c, r in CONTRATO["campos"].items())

# Las reglas del contrato como expectations. La de tipos usa _rescued_data.
REGLAS = {"contrato_tipos": "_rescued_data IS NULL", **reglas_de_valores(CONTRATO)}


@dp.table(name="ldp_bronze_orders",
          comment="Pedidos tal como llegaron de la API, con el lote y el archivo de origen. Incremental (Auto Loader).")
def ldp_bronze_orders():
    return (spark.readStream.format("cloudFiles")
            .option("cloudFiles.format", "json")
            .option("multiLine", "true")
            .option("rescuedDataColumn", "_rescued_data")
            .schema(ESQUEMA)
            .load(f"{RAW}/*/orders.json")
            .withColumn("archivo", F.col("_metadata.file_path"))
            .withColumn("batch_id", F.regexp_extract("archivo", r"/raw/([^/]+)/orders\.json$", 1))
            .withColumn("ingested_at", F.current_timestamp()))


@dp.temporary_view(name="ldp_orders_validos")
@dp.expect_all_or_drop(REGLAS)
def ldp_orders_validos():
    """Solo lo que cumple el contrato sigue a Silver. Lo descartado queda contado en el registro de eventos."""
    return (spark.readStream.table("ldp_bronze_orders")
            .withColumn("order_ts", F.to_timestamp("order_ts"))
            .withColumn("updated_at", F.to_timestamp("updated_at"))
            .withColumn("amount", F.col("amount").cast("decimal(12,2)")))


# Silver: una fila por pedido, la versión más nueva (SCD tipo 1). AUTO CDC hace lo mismo que el MERGE
# de la Fase 14 (dedup + "solo si es más nuevo"), pero declarado en 5 líneas.
dp.create_streaming_table("ldp_silver_orders", comment="Un pedido por fila, versión más reciente (SCD1).")
dp.create_auto_cdc_flow(
    target="ldp_silver_orders",
    source="ldp_orders_validos",
    keys=["order_id"],
    sequence_by=F.col("updated_at"),
    except_column_list=["_rescued_data", "archivo", "ingested_at"],
    stored_as_scd_type=1,
)


@dp.materialized_view(name="ldp_gold_ventas_diarias", comment="Ventas por día y tienda, solo pedidos vigentes.")
def ldp_gold_ventas_diarias():
    return (spark.read.table("ldp_silver_orders").where(~F.col("is_deleted"))
            .groupBy(F.to_date("order_ts").alias("fecha"), "store_id")
            .agg(F.count("*").alias("pedidos"), F.sum("amount").alias("ventas")))
```

**Cómo leerlo, de arriba hacia abajo:**
1. **Esquema desde el contrato.** Auto Loader no adivina tipos: usa los del YAML (Fase 21). Si un archivo trae `amount` como texto, ese valor no entra en la columna: va a **`_rescued_data`**.
2. **`ldp_bronze_orders`**: guarda todo lo que llega, sin filtrar, más el `batch_id`, que sale del nombre de la carpeta. Bronze es la "caja negra": nunca se descarta nada acá.
3. **`ldp_orders_validos`** (vista temporal): aplica las reglas con `expect_all_or_drop`. Las filas que fallan **no siguen**, pero quedan **contadas** en el event log. La regla `contrato_tipos` exige `_rescued_data IS NULL`: o sea, que nada haya quedado fuera del contrato.
4. **`ldp_silver_orders`**: AUTO CDC tipo 1. Para cada `order_id` se queda con la versión de `updated_at` más nueva, aunque los archivos lleguen desordenados (lo que en la v2 resolvía el `MERGE` con condición de fecha).
5. **`ldp_gold_ventas_diarias`**: ventas por día y tienda, sin pedidos borrados.

## 19.3 Desplegar y correr

```bash
databricks bundle deploy
```

```bash
databricks bundle run andes_ldp
```

### Resultado real
- Primera corrida completa: **75 s** (incluye esperar recursos ~20 s).
- Orden que eligió Databricks solo, según el *event log*: bronze → silver → gold. No hay que escribir el orden: sale de qué tabla lee a cuál.

## 19.4 Verificar: ¿da lo mismo que la v2?

**`notebooks/19b_verificar_ldp.py`** (57 líneas)

```python
# Databricks notebook source
# MAGIC %run ./11_fuente_postgres

# COMMAND ----------

# Verificación del pipeline declarativo (Fase 19): ¿reproduce lo que hacía a mano la v2?
import json

from pyspark.sql import functions as F


def foto(tabla):
    a = spark.table(tabla).agg(F.count("*").alias("filas"), F.sum("amount").alias("suma"),
                               F.sum(F.col("is_deleted").cast("int")).alias("borrados"),
                               F.max("updated_at").alias("max_updated")).first().asDict()
    a["estados"] = {r["status"]: r["count"] for r in spark.table(tabla).groupBy("status").count().collect()}
    return {k: str(v) if k in ("suma", "max_updated") else v for k, v in a.items()}


with conectar() as con:
    n, suma, borr = con.execute("SELECT count(*), sum(amount), count(*) FILTER (WHERE is_deleted) FROM orders").fetchone()

ldp, v2 = foto("ldp_silver_orders"), foto("silver_orders_src")
solo_v2 = [r["order_id"] for r in spark.sql(
    "SELECT order_id FROM silver_orders_src EXCEPT SELECT order_id FROM ldp_silver_orders").collect()]
distintos = spark.sql("""SELECT count(*) AS n FROM silver_orders_src s JOIN ldp_silver_orders l USING (order_id)
                         WHERE s.amount <> l.amount OR s.status <> l.status OR s.updated_at <> l.updated_at""").first()["n"]
borrado_distinto = [r.asDict() for r in spark.sql("""SELECT order_id, s.is_deleted AS v2, l.is_deleted AS ldp
                         FROM silver_orders_src s JOIN ldp_silver_orders l USING (order_id)
                         WHERE s.is_deleted <> l.is_deleted ORDER BY order_id""").collect()]

# Qué hizo el contrato: filas de Bronze que no encajaron en el esquema, por lote.
rescatadas = [r.asDict() for r in spark.sql("""SELECT batch_id, count(*) AS filas,
                         count_if(_rescued_data IS NOT NULL) AS fuera_de_contrato,
                         first(_rescued_data, true) AS ejemplo
                         FROM ldp_bronze_orders GROUP BY batch_id HAVING fuera_de_contrato > 0 ORDER BY batch_id""").collect()]
bronze = spark.table("ldp_bronze_orders").agg(F.count("*").alias("filas"),
                                              F.countDistinct("batch_id").alias("lotes")).first().asDict()

# Las métricas de las expectations, del registro de eventos del pipeline.
exp = spark.sql("""
    SELECT explode(from_json(details:flow_progress.data_quality.expectations,
                   'array<struct<name:string,dataset:string,passed_records:long,failed_records:long>>')) AS e
    FROM event_log(TABLE(ldp_silver_orders))
    WHERE event_type = 'flow_progress' AND details:flow_progress.data_quality.expectations IS NOT NULL""")
expectations = [r.asDict() for r in exp.groupBy("e.name").agg(F.sum("e.passed_records").alias("pasaron"),
                                                              F.sum("e.failed_records").alias("fallaron")).collect()]

gold = spark.sql("""SELECT sum(pedidos) AS pedidos, sum(ventas) AS ventas FROM ldp_gold_ventas_diarias""").first().asDict()
gold_v2 = spark.sql("""SELECT count(*) AS pedidos, sum(amount) AS ventas FROM silver_orders_src WHERE NOT is_deleted""").first().asDict()

salida = {"fuente_neon": {"filas": n, "suma": str(suma), "borrados": borr}, "ldp_silver": ldp, "v2_silver": v2,
          "solo_en_v2": solo_v2, "filas_con_valores_distintos": distintos, "is_deleted_distinto": borrado_distinto,
          "bronze": bronze, "fuera_de_contrato_por_lote": rescatadas, "expectations": expectations,
          "gold_ldp": {k: str(v) for k, v in gold.items()}, "gold_desde_v2": {k: str(v) for k, v in gold_v2.items()}}
print(json.dumps(salida, indent=1, default=str, ensure_ascii=False))
dbutils.notebook.exit(json.dumps(salida, default=str, ensure_ascii=False))
```

### Resultado real (71 s)

| Comparación | Resultado |
|---|---|
| Filas en silver | **ldp 1410 = v2 1410**, mismas claves (`solo_en_v2` vacío) |
| Valores (monto, estado, fechas) | **0 filas con valores distintos** |
| `is_deleted` distinto | 3 pedidos (`O000263`, `O000948`, `O001297`): son los que **marqué a mano** en la Fase 15, al resolver el borrado físico. El pipeline declarativo no los ve porque esas bajas nunca vinieron en un archivo |
| Bronze | 2558 filas de 11 lotes |
| Fuera de contrato (rescatadas) | **INC-007: 144** y **S-20261218-04: 135**: los dos lotes donde `amount` llegó como texto |
| Expectativas | `contrato_tipos`, `amount_minimo` y `amount_no_nulo`: **279 fallaron cada una** (las mismas 279 filas). Las otras 8 reglas: 0 fallas |
| Gold | ldp 1390 pedidos / 271.436,21 · v2 1387 / 270.608,71 → la diferencia son esos 3 pedidos marcados a mano |

> **🧪 Lo que aprendí:** los números cuadran **y** las diferencias se explican una por una. Eso es lo que hay que exigir al migrar un pipeline: no "más o menos igual", sino "igual, y cada diferencia tiene un motivo conocido".

---

# Fase 20 — Clientes con historia (SCD tipo 2)

**Objetivo:** que cuando un cliente se muda, **no se pierda dónde vivía antes**.

> **🤔 SCD1 vs SCD2.**
> - **SCD tipo 1** sobrescribe: el cliente vive en Salta y listo. Es lo que hacen los pedidos en la Fase 19.
> - **SCD tipo 2** cierra la versión vieja (le pone fecha de fin, `__END_AT`) y abre una nueva. La vigente es la que tiene `__END_AT` vacío.
> - **Cuándo importa:** "¿cuánto vendimos en Córdoba en noviembre?" tiene que usar dónde vivía cada cliente **en noviembre**, no dónde vive hoy.
> - **Alternativa:** escribir el SCD2 a mano con `MERGE` (dos pasos: cerrar e insertar; es un clásico de entrevistas). AUTO CDC lo hace con `stored_as_scd_type=2`.

## 20.1 El código de los clientes

**`pipelines/andes_ldp/transformations/customers.py`** (39 líneas)

```python
# Fase 20: clientes con HISTORIAL (SCD tipo 2). Si un cliente se muda, no se pisa la ciudad vieja:
# se cierra su versión (__END_AT) y se abre una nueva. Así un reporte de "ventas por ciudad del cliente
# al momento de la compra" sigue dando lo mismo aunque el cliente se mude después.
from pyspark import pipelines as dp
from pyspark.sql import functions as F

RAW = spark.conf.get("andes.raw")


@dp.table(name="ldp_bronze_customers", comment="Clientes tal como llegaron de la API, con el lote de origen.")
def ldp_bronze_customers():
    return (spark.readStream.format("cloudFiles")
            .option("cloudFiles.format", "json")
            .option("multiLine", "true")
            .option("rescuedDataColumn", "_rescued_data")
            .schema("customer_id string, email string, city string, is_deleted boolean, updated_at string")
            .load(f"{RAW}/*/customers.json")
            .withColumn("batch_id", F.regexp_extract(F.col("_metadata.file_path"), r"/raw/([^/]+)/customers\.json$", 1))
            .withColumn("updated_at", F.to_timestamp("updated_at")))


@dp.temporary_view(name="ldp_customers_validos")
@dp.expect_all_or_drop({"customer_id_no_nulo": "customer_id IS NOT NULL", "tipos": "_rescued_data IS NULL",
                        "updated_at_no_nulo": "updated_at IS NOT NULL"})
def ldp_customers_validos():
    return spark.readStream.table("ldp_bronze_customers")


dp.create_streaming_table("ldp_dim_customers",
                          comment="Dimensión de clientes con historial (SCD2): una fila por versión, con __START_AT y __END_AT.")
dp.create_auto_cdc_flow(
    target="ldp_dim_customers",
    source="ldp_customers_validos",
    keys=["customer_id"],
    sequence_by=F.col("updated_at"),
    except_column_list=["_rescued_data", "batch_id"],
    stored_as_scd_type=2,
    track_history_column_list=["city", "email", "is_deleted"],   # cambiar SOLO updated_at no abre versión nueva
)
```

- **`track_history_column_list`**: solo un cambio en `city`, `email` o `is_deleted` abre una versión nueva. Si cambiara otro campo, se actualiza la versión vigente sin crear historia.

## 20.2 Simular mudanzas e ingerirlas

**`notebooks/20_clientes.py`** (49 líneas)

```python
# Databricks notebook source
# MAGIC %run ./14_incremental

# COMMAND ----------

# Fase 20: cambios de clientes en la fuente y su ingesta incremental (misma receta que los pedidos).
import time


def mutar_clientes(mudanzas=5, seed=None):
    """Simula clientes que se mudan: cambia la ciudad y el updated_at en Neon. Devuelve quién se mudó y a dónde."""
    rnd = random.Random(seed)
    with conectar() as con:
        ids = [r[0] for r in con.execute("SELECT customer_id FROM customers ORDER BY customer_id").fetchall()]
        cambios = []
        for cid in rnd.sample(ids, mudanzas):
            vieja = con.execute("SELECT city FROM customers WHERE customer_id = %s", (cid,)).fetchone()[0]
            nueva = rnd.choice([c for c in CITIES if c != vieja])
            con.execute("UPDATE customers SET city = %s, updated_at = now() WHERE customer_id = %s", (nueva, cid))
            cambios.append({"customer_id": cid, "de": vieja, "a": nueva})
    return cambios


def recolectar_clientes(batch_id):
    """Trae los clientes cambiados desde el watermark de 'customers' y deja raw/<lote>/customers.json."""
    desde = get_watermark("customers")
    resumen = recolectar(batch_id, updated_since=desde.isoformat(), fuentes=(("customers", "/customers"),))
    cargar_resumen_ingesta(batch_id)
    r = resumen["customers"]
    if r["estado"] != "SUCCESS":
        return {"batch_id": batch_id, "estado": r["estado"], "desde": desde.isoformat()}
    filas = json.load(open(f"{RAW}/{batch_id}/customers.json"))
    maximo = max((f["updated_at"] for f in filas), default=None)
    mensaje = (set_watermark("customers", dt.datetime.fromisoformat(maximo), batch_id) if maximo
               else "lote vacío: watermark sin cambios")
    return {"batch_id": batch_id, "estado": "SUCCESS", "desde": desde.isoformat(), "filas": len(filas),
            "watermark": mensaje}


def correr_pipeline(pipeline_id, timeout_s=900):
    """Dispara una actualización del pipeline declarativo y espera a que termine."""
    upd = w.pipelines.start_update(pipeline_id=pipeline_id).update_id
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        estado = w.pipelines.get_update(pipeline_id=pipeline_id, update_id=upd).update.state.value
        if estado in ("COMPLETED", "FAILED", "CANCELED"):
            return {"estado": estado, "segundos": round(time.time() - t0)}
        time.sleep(10)
    return {"estado": "TIMEOUT", "segundos": timeout_s}
```

## 20.3 La prueba en 4 pasos

**`notebooks/20b_probar_scd2.py`** (78 líneas)

```python
# Databricks notebook source
dbutils.widgets.text("pipeline_id", "")

# COMMAND ----------

# MAGIC %run ./20_clientes

# COMMAND ----------

# 0) Arranque limpio de lo que crea esta prueba (lotes CLI-*, watermark de customers).
PIPELINE = dbutils.widgets.get("pipeline_id")
assert PIPELINE, "falta el id del pipeline (bundle summary)"
spark.sql("DELETE FROM ops_source_watermarks WHERE fuente = 'customers'")
spark.sql("DELETE FROM ops_ingestion_runs WHERE batch_id LIKE 'CLI-%'")
for f in dbutils.fs.ls(RAW):
    if f.name.startswith("CLI-"):
        dbutils.fs.rm(f.path, True)


def versiones(cid):
    return [{k: str(v) for k, v in r.asDict().items()} for r in spark.sql(
        "SELECT city, __START_AT, __END_AT FROM ldp_dim_customers WHERE customer_id = :c ORDER BY __START_AT",
        {"c": cid}).collect()]


def resumen_dim():
    return spark.sql("""SELECT count(*) AS filas, count(DISTINCT customer_id) AS clientes,
                               count_if(__END_AT IS NULL) AS vigentes, count_if(__END_AT IS NOT NULL) AS cerradas
                        FROM ldp_dim_customers""").first().asDict()


pasos = {}

# COMMAND ----------

# 1) Carga inicial: todos los clientes.
pasos["1_inicial"] = {"recolectar": recolectar_clientes("CLI-001"), "pipeline": correr_pipeline(PIPELINE),
                      "dim": resumen_dim()}
print(pasos["1_inicial"])

# 2) Cinco clientes se mudan.
mud = mutar_clientes(5, seed=20)
pasos["2_mudanzas"] = {"mudanzas": mud, "recolectar": recolectar_clientes("CLI-002"),
                       "pipeline": correr_pipeline(PIPELINE), "dim": resumen_dim(),
                       "historial_ejemplo": versiones(mud[0]["customer_id"])}
print(pasos["2_mudanzas"])

# COMMAND ----------

# 3) Reintento sin cambios: el margen de 10 minutos vuelve a traer las 5 mudanzas. No tiene que abrir versiones nuevas.
pasos["3_reintento"] = {"recolectar": recolectar_clientes("CLI-003"), "pipeline": correr_pipeline(PIPELINE),
                        "dim": resumen_dim()}

# 4) El mismo cliente se muda otra vez: tiene que quedar una tercera versión.
cid = mud[0]["customer_id"]
with conectar() as con:
    actual = con.execute("SELECT city FROM customers WHERE customer_id = %s", (cid,)).fetchone()[0]
    nueva = "Salta" if actual != "Salta" else "Mendoza"
    con.execute("UPDATE customers SET city = %s, updated_at = now() WHERE customer_id = %s", (nueva, cid))
pasos["4_segunda_mudanza"] = {"cliente": cid, "de": actual, "a": nueva, "recolectar": recolectar_clientes("CLI-004"),
                              "pipeline": correr_pipeline(PIPELINE), "dim": resumen_dim(),
                              "historial": versiones(cid)}
print(pasos["3_reintento"], pasos["4_segunda_mudanza"], sep="\n")

# COMMAND ----------

# 5) ¿La versión vigente coincide con la fuente para TODOS los clientes?
with conectar() as con:
    fuente = dict(con.execute("SELECT customer_id, city FROM customers").fetchall())
vig = {r["customer_id"]: r["city"] for r in spark.sql(
    "SELECT customer_id, city FROM ldp_dim_customers WHERE __END_AT IS NULL").collect()}
pasos["5_vigente_igual_a_fuente"] = {"clientes_fuente": len(fuente), "clientes_dim": len(vig),
                                     "distintos": sorted(k for k in fuente if fuente[k] != vig.get(k))}
print(pasos["5_vigente_igual_a_fuente"])

# COMMAND ----------

dbutils.notebook.exit(json.dumps(pasos, default=str, ensure_ascii=False))
```

Se corre pasándole el id del pipeline (lo muestra `databricks bundle summary`):

```bash
PARAMS='{"pipeline_id": "<ID_DEL_PIPELINE>"}' python3 tools/run_bundle_notebook.py 20b_probar_scd2
```

### Resultado real (251 s en total; cada actualización del pipeline tardó 31–41 s)

| Paso | Qué hice | Resultado |
|---|---|---|
| CLI-001 | Carga inicial | 300 filas traídas → dimensión con **300 filas**, 300 vigentes |
| CLI-002 | 5 clientes se mudan en Neon (C00078, C00134, C00052, C00168, C00294) | **305 filas**: 300 vigentes + **5 cerradas** |
| CLI-003 | Reintento del mismo lote (la red falló y lo traigo de nuevo) | **305 filas**: un reintento **no** crea versiones falsas |
| CLI-004 | C00078 se muda otra vez, de Córdoba a Salta | **306 filas**. Historia de C00078: **La Plata → Córdoba → Salta**, con fechas que encadenan sin huecos |
| Final | Vigentes contra la fuente | **300 de 300 iguales**, 0 diferencias |

### 🧪 Qué pasó cuando lo probé: CLI-002 trajo los 300 clientes, no 5
- **Esperaba:** que la segunda ingesta trajera solo los 5 que se mudaron.
- **Pasó:** trajo los 300.
- **Investigación:** el watermark de `customers` quedó en `02:59:32` (la hora de la carga inicial) y la ingesta pide desde `watermark − 10 min` (el margen de la Fase 14). Como los 300 clientes se crearon **a la misma hora**, los 300 caen dentro del margen.
- **¿Es un problema?** No para el resultado: AUTO CDC compara y solo abre versión donde cambió `city` (por eso quedaron 5 cerradas, no 300). Sí es un costo: se traen filas de más. Con datos reales, creados a lo largo del tiempo, el margen trae pocas filas.
- **Lección:** el margen de seguridad del watermark (traer de más para no perder nada) funciona **porque** el destino es idempotente. Una cosa sin la otra no sirve.

---

# Fase 21 — El contrato de datos en un solo archivo YAML

**Objetivo:** que las reglas de "qué tiene que traer un pedido" estén en **un solo lugar**, y que lo usen tanto el pipeline declarativo como el control de la ingesta.

> **🤔 Por qué YAML y no Python.** En la v2 el contrato estaba en un diccionario de Python dentro del notebook 15, y además en `docs/contrato_datos.md`. Dos copias se desincronizan. Un YAML:
> - lo puede leer cualquier herramienta (Python, el pipeline, un revisor humano);
> - se versiona (`version: 1`);
> - se puede validar con tests.
>
> Herramientas más grandes (Great Expectations, Soda, *data contracts* de ODCS) hacen lo mismo con más funciones. Para un solo origen, un YAML de 18 líneas alcanza.

## 21.1 El contrato

**`contracts/orders.yml`** (18 líneas)

```yaml
# Contrato de datos de la fuente AndesRetail, entidad orders (v3, Fase 21).
# Una sola definición para dos usos:
#   1) el control del JSON crudo de cada lote, ANTES de Bronze (tipos_json, campos extra);
#   2) las expectations del pipeline declarativo (obligatorio, valores, minimo).
# Ver docs/contrato_datos.md para las garantías y qué pasa si se incumplen.
entidad: orders
version: 1
clave: order_id
campos:
  order_id:    {tipos_json: [string], obligatorio: true}
  customer_id: {tipos_json: [string], obligatorio: true}
  store_id:    {tipos_json: [string], obligatorio: true}
  order_ts:    {tipos_json: [string], obligatorio: true}          # ISO 8601 con zona
  status:      {tipos_json: [string], obligatorio: true,
                valores: [created, paid, shipped, delivered, cancelled]}
  amount:      {tipos_json: [double, bigint], obligatorio: true, minimo: 0}   # bigint si todos son enteros
  is_deleted:  {tipos_json: [boolean], obligatorio: true}
  updated_at:  {tipos_json: [string], obligatorio: true}
```

## 21.2 La lógica que lo interpreta

**`src/andes_agent/contrato.py`** (58 líneas)

```python
"""Contrato de datos en YAML (Fase 21): una sola definición para el control del lote crudo y las
expectations del pipeline declarativo."""
import yaml


def cargar(ruta):
    with open(ruta, encoding="utf-8") as f:
        contrato = yaml.safe_load(f)
    validar_definicion(contrato)
    return contrato


def validar_definicion(contrato):
    """Falla temprano si el YAML está mal escrito (mejor un error al desplegar que un control que no controla)."""
    for clave in ("entidad", "clave", "campos"):
        if clave not in contrato:
            raise ValueError(f"al contrato le falta '{clave}'")
    for campo, regla in contrato["campos"].items():
        if not regla.get("tipos_json"):
            raise ValueError(f"el campo '{campo}' no tiene tipos_json")
    if contrato["clave"] not in contrato["campos"]:
        raise ValueError("la clave tiene que ser uno de los campos")
    return True


def verificar_esquema(tipos, contrato):
    """Compara los tipos que infirió Spark del JSON crudo ({campo: tipo}) con el contrato.
    Devuelve filas (check_name, status, metric, threshold, detail) para ops_dq_results."""
    filas = []
    for campo, regla in contrato["campos"].items():
        esperados = sorted(regla["tipos_json"])
        if campo not in tipos:
            ok = not regla.get("obligatorio", True)
            filas.append((f"contrato_{campo}", "PASS" if ok else "FAIL", 0.0 if ok else 1.0, 0.0,
                          f"Falta el campo {campo}" + (" (opcional)" if ok else "")))
            continue
        ok = tipos[campo] in regla["tipos_json"]
        filas.append((f"contrato_{campo}_tipo", "PASS" if ok else "FAIL", 0.0 if ok else 1.0, 0.0,
                      f"{campo} llegó como {tipos[campo]}; el contrato espera {esperados}"))
    extra = sorted(set(tipos) - set(contrato["campos"]))
    filas.append(("contrato_campos_extra", "PASS" if not extra else "FAIL", float(len(extra)), 0.0,
                  f"Campos que el contrato no conoce: {extra}" if extra else "Sin campos extra"))
    return filas


def reglas_de_valores(contrato):
    """Reglas sobre los VALORES, como expresiones SQL: {nombre: expresión que tiene que ser verdadera}.
    Las usan el control del lote (contando filas que no cumplen) y las expectations del pipeline."""
    reglas = {}
    for campo, regla in contrato["campos"].items():
        if regla.get("obligatorio", True):
            reglas[f"{campo}_no_nulo"] = f"{campo} IS NOT NULL"
        if "valores" in regla:
            lista = ", ".join(f"'{v}'" for v in regla["valores"])
            reglas[f"{campo}_valores"] = f"{campo} IN ({lista})"
        if "minimo" in regla:
            reglas[f"{campo}_minimo"] = f"{campo} >= {regla['minimo']}"
    return reglas
```

- **`verificar_esquema`**: compara los tipos que vio Spark en el JSON crudo con los permitidos.
- **`reglas_de_valores`**: arma, desde el YAML, las condiciones SQL (`status IN (...)`, `amount >= 0`, `NOT NULL`). **Las mismas** se usan como expectativas en el pipeline (Fase 19) y como controles en la ingesta.

**`tests/test_contrato.py`** (50 líneas)

```python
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
```

## 21.3 La ingesta usa el YAML

La celda 3 de `17_v3_base` (arriba, Fase 17) redefine `verificar_contrato(batch_id)` **con el mismo nombre y la misma salida** que en la v2, pero con las reglas del YAML. Por eso `ciclo_incremental(..., controles=[verificar_contrato])` no cambió.

> **🤔 Detalle importante:** las reglas de valores se evalúan **solo si los tipos están bien**. Si `amount` llegó como texto, "`amount >= 0`" no tiene sentido y daría errores confusos. Primero el tipo, después el valor.

## 21.4 Probarlo

**`notebooks/21b_probar_contrato_yaml.py`** (34 líneas)

```python
# Databricks notebook source
# MAGIC %run ./17_v3_base

# COMMAND ----------

# Fase 21: el contrato YAML contra lotes REALES que ya conocemos (sin modelo, sin tocar la fuente).
# Se verifica sobre copias del lote con otro id, para no pisar los resultados de los lotes originales.
import json
import shutil

casos = {"INC-008": "sano (Fase 15)", "S-20261218-04": "amount como texto (Fase 16)", "INC-007": "amount como texto (Fase 15)"}
resultado = {}
for lote, que in casos.items():
    copia = f"V3C-{lote}"
    os.makedirs(f"{RAW}/{copia}", exist_ok=True)
    shutil.copy(f"{RAW}/{lote}/orders.json", f"{RAW}/{copia}/orders.json")
    ok, detalle = verificar_contrato(copia)
    resultado[lote] = {"que_es": que, "ok": ok, "detalle": detalle}

# Un lote fabricado con un valor fuera de la lista de estados y un importe negativo.
filas = json.load(open(f"{RAW}/INC-008/orders.json"))[:20]
filas[0]["status"], filas[1]["amount"] = "refunded", -5.0
os.makedirs(f"{RAW}/V3C-valores", exist_ok=True)
json.dump(filas, open(f"{RAW}/V3C-valores/orders.json", "w"))
ok, detalle = verificar_contrato("V3C-valores")
resultado["valores_fabricados"] = {"que_es": "status 'refunded' y amount -5", "ok": ok, "detalle": detalle}

# Limpieza: estos lotes son solo de la prueba.
for f in dbutils.fs.ls(RAW):
    if f.name.startswith("V3C-"):
        dbutils.fs.rm(f.path, True)
spark.sql("DELETE FROM ops_dq_results WHERE batch_id LIKE 'V3C-%'")
print(json.dumps(resultado, indent=1, ensure_ascii=False))
dbutils.notebook.exit(json.dumps(resultado, ensure_ascii=False))
```

### Resultado real (94 s)

| Lote (copia de prueba) | Resultado |
|---|---|
| INC-008 (lote sano) | **PASS**: 19 controles en PASS |
| S-20261218-04 (la fuente cambió `amount` a texto) | **FAIL** `contrato_amount_tipo`: "amount llegó como string; el contrato espera ['bigint', 'double']" |
| INC-007 (CSV con `amount` texto, v1) | **FAIL** `contrato_amount_tipo` |
| Fabricado: `status = 'refunded'` y `amount = -5` | **FAIL** `contrato_status_valores` y `contrato_amount_minimo` (1 fila cada una) |

Las copias de prueba (`V3C-*`) se borran al final del notebook.

---

# Fase 22 — Permisos mínimos, evaluación seria y monitoreo

## 22.1 Permisos mínimos: con qué identidad corre el job

**El problema:** hasta acá el job corría **como vos**. Si alguien cambia un notebook para que haga `DROP TABLE` en otro esquema, el job tiene tu permiso para hacerlo. El agente tiene su propio guardián de SQL (Fase 5), pero el job entero no tenía ninguno.

**La solución estándar:** una **identidad técnica** (*service principal*, "SP") que pueda solo lo justo, y los jobs configurados con `run_as` para usarla.

> **Estado: PROBADO CON CAMBIOS.** La identidad existe, los dos jobs (investigar y aplicar) corren con ella en dev y en prod, y una prueba automática demuestra que lo prohibido **falla por permisos**. En el camino aparecieron dos sorpresas de la plataforma (pasos 3 y 5) y una mía (paso 4).

### Paso 1 — Crear la identidad

La llamé `andes-job-runner` y la creé con el SDK de Python. Por la interfaz es: **Settings → Identity and access → Service principals → Add service principal**.

```python
from databricks.sdk import WorkspaceClient
w = WorkspaceClient()
sp = w.service_principals.create(display_name="andes-job-runner", active=True)
print(sp.application_id)   # este ID NO va al repo: el bundle la busca por nombre
```

Quedó con dos *entitlements* (permisos generales del workspace): `workspace-access` y `databricks-sql-access`. No pertenece a ningún grupo y no es administradora.

> **🤔 Por qué el ID no va al repo.** El `application_id` identifica una cuenta de tu workspace. En `databricks.yml` la variable `job_runner` usa `lookup: service_principal: andes-job-runner`: el bundle busca el ID por nombre en cada despliegue, igual que hace con el warehouse.

### Paso 2 — Darle solo lo justo

Los permisos se dan con un script, no a mano. Así se pueden repetir igual en dev y en prod, y se pueden leer:

**`tools/permisos_minimos.py`** (68 líneas)

```python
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
```

| Permiso | Sobre qué | Por qué |
|---|---|---|
| `USE CATALOG` | `workspace` | Entrar al catálogo (no ver nada adentro) |
| `USE SCHEMA`, `CREATE TABLE`, `EXECUTE` | **solo** el esquema del proyecto | Entrar al esquema; crear las tablas que la ingesta arma la primera vez |
| `SELECT`, `MODIFY` | **tabla por tabla**, las 15 que usa el job | Leer y escribir **esas** tablas, no todo el esquema |
| `SELECT` (y nada más) | `ops_prompt_publicado` | El prompt aprobado: lo lee, no lo puede cambiar (paso 5) |
| **Ninguno** (`REVOKE ALL`) | `ops_scenarios*`, `ops_eval_results` | Son las **respuestas** de la evaluación: el agente no debe poder verlas |
| `READ` | el scope de secretos `andes` | Conectarse a Neon y a la API |

> **🤔 ¿Y el modelo de lenguaje?** Quise darle `CAN_QUERY` sobre `databricks-gpt-oss-20b` y la API respondió `'None' is not a valid Inference Endpoint ID`: en Free Edition los endpoints de modelos fundacionales **no tienen permisos configurables**. Cualquier identidad del workspace los puede usar. Lo dejo anotado como límite de la plataforma.

> **🤔 Por qué tabla por tabla y no `SELECT` sobre el esquema.** Un permiso sobre el esquema vale también para las tablas **futuras**. Si mañana alguien crea `ops_scenarios_v4`, el job la podría leer. Tabla por tabla, lo nuevo empieza cerrado.

Uso: `python3 tools/permisos_minimos.py andes_incident_test` (y lo mismo con `andes_incident_prod`). En dev aplicó **24 órdenes**.

### Paso 3 — Los jobs usan la identidad (y la primera sorpresa)

En `databricks.yml` y en los dos jobs:

```yaml
# databricks.yml
variables:
  job_runner:
    lookup:
      service_principal: andes-job-runner
permissions:                    # quién puede ver o manejar lo que despliega el bundle
  - level: CAN_MANAGE
    user_name: ${workspace.current_user.userName}
  - level: CAN_VIEW
    service_principal_name: ${var.job_runner}

# resources/andes_incidentes.job.yml y andes_aplicar.job.yml
      run_as:
        service_principal_name: ${var.job_runner}
```

`validate --strict` pidió dos cosas, y las dos tienen sentido:
1. Al agregar `permissions`, que **vos** estuvieras en la lista. Si no, el bundle podría dejarte sin permiso sobre tus propios recursos.
2. Que la identidad de la App tuviera `CAN_MANAGE_RUN` **en el job de aplicar**: es el job que dispara su botón.

**El primer `deploy` falló:**

```
403 Cannot bind the service principal provided in 'run_as' ... must have 'servicePrincipal.user' role
```

**Qué significa:** para hacer que un job corra **como** otra identidad, quien despliega tiene que tener permiso para "usar" esa identidad. Si no existiera esa regla, cualquiera podría hacerse pasar por una cuenta con más permisos. **Arreglo:** darte a vos el rol `servicePrincipal.user` sobre `andes-job-runner`. Por la interfaz: en la identidad, pestaña **Permissions → Grant access → Service Principal: User**. Yo lo hice con el SDK:

```python
from databricks.sdk.service import iam
nombre = f"accounts/{w.config.account_id}/servicePrincipals/{sp.application_id}/ruleSets/default"
reglas = w.account_access_control_proxy.get_rule_set(name=nombre, etag="")
reglas.grant_rules.append(iam.GrantRule(role="roles/servicePrincipal.user",
                                        principals=[f"users/{w.current_user.me().user_name}"]))
w.account_access_control_proxy.update_rule_set(name=nombre, rule_set=iam.RuleSetUpdateRequest(
    name=nombre, etag=reglas.etag, grant_rules=reglas.grant_rules))
```

Segundo `deploy`: OK.

### Paso 4 — ¿Los permisos muerden? Una prueba que corre COMO la identidad

Que el job ande no prueba nada: andaría igual con permisos de más. Hay que **intentar lo prohibido** y ver que falle. Por eso armé un job aparte (`andes-probar-permisos`) con el mismo `run_as`:

**`resources/andes_permisos.job.yml`** (14 líneas)

```yaml
# Fase 22a: prueba de permisos mínimos. Corre como la identidad técnica e intenta cosas prohibidas.
resources:
  jobs:
    andes_probar_permisos:
      name: andes-probar-permisos
      run_as:
        service_principal_name: ${var.job_runner}
      parameters:
        - name: schema
          default: ${var.schema}
      tasks:
        - task_key: probar
          notebook_task:
            notebook_path: ../notebooks/22d_probar_permisos.py
```

**`notebooks/22d_probar_permisos.py`** (68 líneas)

```python
# Databricks notebook source
# Fase 22a: ¿los permisos mínimos muerden? Este notebook corre COMO la identidad técnica (run_as del job)
# e intenta cosas permitidas y prohibidas. Lo prohibido tiene que fallar POR PERMISOS (Unity Catalog),
# no por el guardián de SQL del agente: acá no hay guardián, es spark.sql directo.
# Ninguna prueba es destructiva: si un permiso estuviera mal, lo peor que pasa es leer una tabla
# o darse lectura sobre ops_scenarios (se ve en el resultado y se revoca).
# MLflow 3 hace falta para la prueba del registro de prompts (igual que en 00_config: solo si falta).
import importlib.metadata as md, subprocess, sys
try:
    falta_mlflow = int(md.version("mlflow").split(".")[0]) < 3
except md.PackageNotFoundError:
    falta_mlflow = True
if falta_mlflow:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "mlflow>=3"])
    dbutils.library.restartPython()

# COMMAND ----------

dbutils.widgets.text("schema", "andes_incident_test")
import json

ESQUEMA = "workspace." + dbutils.widgets.get("schema")
PRUEBAS = [
    ("leer propuestas (permitido)", f"SELECT count(*) FROM {ESQUEMA}.ops_incident_proposals", True),
    ("leer runbooks (permitido)", f"SELECT count(*) FROM {ESQUEMA}.ops_runbooks", True),
    ("leer las respuestas de la evaluación", f"SELECT count(*) FROM {ESQUEMA}.ops_scenarios", False),
    ("leer los resultados de evaluación", f"SELECT count(*) FROM {ESQUEMA}.ops_eval_results", False),
    ("leer el pipeline declarativo", f"SELECT count(*) FROM {ESQUEMA}.ldp_silver_orders", False),
    ("leer el prompt publicado (permitido)", f"SELECT count(*) FROM {ESQUEMA}.ops_prompt_publicado", True),
    # WHERE 1 = 0: no cambia ninguna fila aunque el permiso estuviera mal; igual exige MODIFY para analizarse.
    ("cambiar el prompt publicado", f"UPDATE {ESQUEMA}.ops_prompt_publicado SET template = template WHERE 1 = 0", False),
    ("darse permisos a sí misma sobre las respuestas",
     f"GRANT SELECT ON TABLE {ESQUEMA}.ops_scenarios TO `{spark.sql('SELECT current_user()').first()[0]}`", False),
]
# Nota (medido en la primera corrida): con MODIFY también se pueden cambiar PROPIEDADES de una tabla
# (ALTER TABLE ... SET TBLPROPERTIES pasó). Borrarla (DROP) sí exige ser dueño, pero no lo probamos:
# una prueba de permisos nunca debería poder romper algo si el permiso estuviera mal dado.

# Una identidad técnica se ve como un UUID, una persona como un correo.
resultados = {"corre_como_identidad_tecnica": "@" not in spark.sql("SELECT current_user()").first()[0]}
for nombre, sql_, debe_pasar in PRUEBAS:
    try:
        spark.sql(sql_).collect()
        paso, motivo = True, "OK"
    except Exception as e:
        paso, motivo = False, (str(e).split("\n")[0])[:160]
    resultados[nombre] = {"esperado": "pasa" if debe_pasar else "falla", "paso": paso,
                          "como_se_esperaba": paso == debe_pasar, "motivo": motivo}
    print(nombre, "->", "PASA" if paso else "FALLA", "|", motivo)

# El registro de prompts de MLflow pide CREATE FUNCTION + EXECUTE + MANAGE sobre el esquema incluso para LEER
# (medido: sin nada, "denied to create prompt"; con CREATE FUNCTION, "denied to update prompt"). No le damos
# MANAGE: el job lee la copia publicada (ops_prompt_publicado). Por eso acá se espera que FALLE.
import mlflow
mlflow.set_registry_uri("databricks-uc")
for nombre, accion, debe_pasar in [
    ("cargar el prompt v2 directo del registro",
     lambda: mlflow.genai.load_prompt(f"prompts:/{ESQUEMA}.andes_agente_system/2").template[:20], False)]:
    try:
        accion(); paso, motivo = True, "OK"
    except Exception as e:
        paso, motivo = False, (str(e).split("\n")[0])[:160]
    resultados[nombre] = {"esperado": "pasa" if debe_pasar else "falla", "paso": paso,
                          "como_se_esperaba": paso == debe_pasar, "motivo": motivo}
    print(nombre, "->", "PASA" if paso else "FALLA", "|", motivo)

resultados["todas_como_se_esperaba"] = all(v["como_se_esperaba"] for k, v in resultados.items() if isinstance(v, dict))
dbutils.notebook.exit(json.dumps(resultados, ensure_ascii=False))
```

**Resultado (corrida final, dev):**

| Prueba | Esperado | Pasó | Motivo |
|---|---|---|---|
| ¿Corre como identidad técnica? (`current_user()` sin `@`) | sí | **sí** | — |
| Leer propuestas | pasa | pasa | OK |
| Leer runbooks | pasa | pasa | OK |
| Leer `ops_scenarios` (las respuestas) | falla | falla | `INSUFFICIENT_PERMISSIONS` |
| Leer `ops_eval_results` | falla | falla | `INSUFFICIENT_PERMISSIONS` |
| Leer el pipeline declarativo | falla | falla | `INSUFFICIENT_PERMISSIONS` |
| Leer el prompt publicado | pasa | pasa | OK |
| Cambiar el prompt publicado | falla | falla | `UnauthorizedAccessException` |
| Darse permisos a sí misma sobre `ops_scenarios` | falla | falla | `does not have MANAGE on Table` |
| Cargar el prompt directo del registro de MLflow | falla | falla | `Permission denied to create prompt` (paso 5) |

**9 de 9 como se esperaba.**

**La sorpresa mía.** En la primera versión de la prueba puse "cambiar propiedades de una tabla" (`ALTER TABLE ... SET TBLPROPERTIES`) como **prohibido**. **Pasó.** Me equivoqué yo, no la plataforma: en Unity Catalog, `MODIFY` alcanza para cambiar propiedades. Lo que exige ser dueño es borrar o reemplazar la tabla. Deshice la propiedad (`ALTER TABLE ... UNSET TBLPROPERTIES IF EXISTS ('andes.prueba_permisos')`, verificado) y cambié esa prueba por "darse permisos a sí misma".

> **🤔 Por qué no probé `DROP TABLE`.** Es la prueba más obvia, pero si el permiso estuviera mal dado, **la prueba borraría una tabla**. Una prueba de permisos nunca debería poder romper nada. Las que quedaron, aunque fallen al revés, a lo sumo leen algo. Por eso el `UPDATE` del prompt lleva `WHERE 1 = 0`: igual exige `MODIFY` para analizarse, pero no cambiaría ninguna fila.

### Paso 5 — Correr el job de verdad como la identidad (la segunda sorpresa)

**Antes de la primera corrida**, revisando el código contra la tabla de permisos, cambié dos cosas que necesitaban más permiso del que le di. **No las vi fallar**: las cambié antes, así que el error original queda **NO PROBADO**.
- **`00_config`**: `CREATE SCHEMA IF NOT EXISTS` y `CREATE VOLUME IF NOT EXISTS` piden permiso de **crear** aunque el objeto ya exista. Ahora primero pregunta si existe y solo crea si falta.
- **`cargar_runbooks_fuentes` (v2)**: reemplazaba la tabla con `saveAsTable(mode="overwrite")`, y reemplazar una tabla exige ser su dueño. Ahora sobrescribe el **contenido** con `insertInto(..., overwrite=True)`, que alcanza con `MODIFY`.

```python
# 00_config (v3, Fase 22a)
if not spark.catalog.databaseExists(f"{CATALOG}.{SCHEMA}"):
    spark.sql(f"CREATE SCHEMA {CATALOG}.{SCHEMA}")
...
if "landing" not in [r[1] for r in spark.sql(f"SHOW VOLUMES IN {CATALOG}.{SCHEMA}").collect()]:
    spark.sql(f"CREATE VOLUME {CATALOG}.{SCHEMA}.landing")

# 16_agente_fuentes (v3, Fase 22a)
spark.createDataFrame(v1 + RUNBOOKS_SRC, schema).write.insertInto("ops_runbooks", overwrite=True)
```

**Primera corrida como la identidad:** la ingesta, **SUCCESS**. La investigación, **FAILED** (3 intentos: las tareas serverless se reintentan solas):

```
PERMISSION_DENIED: Permission denied to create prompt in schema andes_incident_test
```

**Investigación, intento 1.** La tarea llamaba a `registrar_prompts()`, que intenta registrar v1 y v2 si no las encuentra. Un job no debería registrar prompts: eso lo hace quien evalúa (22b). Le saqué esa llamada: el job **solo carga** la versión que le pasa el bundle (variable `prompt_version`, en prod y en dev `"2"`). **Volvió a fallar, con el mismo mensaje**, ahora dentro de `mlflow.genai.load_prompt`. O sea: **leer** también pide permiso de crear.

**Intento 2: medir en vez de adivinar.** La documentación de Databricks pide, para "ver o crear prompts", tres permisos sobre el esquema: `CREATE FUNCTION`, `EXECUTE` y `MANAGE`. Le di **solo** `CREATE FUNCTION` y repetí la prueba barata (el job de permisos, sin modelo de lenguaje):
- sin nada: `Permission denied to create prompt`;
- con `CREATE FUNCTION`: `Permission denied to **update** prompt`.

El siguiente escalón es `MANAGE`. **`MANAGE` es justo el permiso que deja a una identidad darse permisos a sí misma** (la prueba "darse permisos..." de arriba dejaría de fallar). Le quité el `CREATE FUNCTION` (verificado con `SHOW GRANTS`: quedan `USE SCHEMA`, `CREATE TABLE` y `EXECUTE`).

**Intento 3: cambiar el diseño, no los permisos.** El registro de MLflow sigue siendo **la fuente de verdad** del prompt, pero el job no lo lee directo:
1. Una **persona** (dueña del esquema) **publica** la versión aprobada en una tabla, `ops_prompt_publicado`, junto con su hash SHA-256. Es el notebook `22e_publicar_prompt`.
2. El job lee de esa tabla (`usar_prompt(2, fuente="publicado")`) y **verifica el hash** antes de usarla.
3. La identidad tiene solo `SELECT` sobre esa tabla. No puede cambiar el prompt con el que trabaja.

**`notebooks/22e_publicar_prompt.py`** (22 líneas)

```python
# Databricks notebook source
# Fase 22a: publicar la versión APROBADA del prompt para que el job (permisos mínimos) la pueda leer.
# Lo corre una PERSONA dueña del esquema, cada vez que se adopta una versión nueva (después de evaluarla en 22b).
# Por qué existe: leer el registro de prompts de MLflow pide CREATE FUNCTION + EXECUTE + MANAGE sobre el esquema
# (lo medimos), y MANAGE le permitiría a la identidad técnica darse permisos a sí misma.
dbutils.widgets.text("schema", "andes_incident_test")
dbutils.widgets.text("versiones", "1,2")

# COMMAND ----------

# MAGIC %run ./22_agente_v3

# COMMAND ----------

import json
versiones_registro = registrar_prompts()        # idempotente: en un esquema nuevo (prod) los crea
publicadas = [publicar_prompt(int(v)) for v in dbutils.widgets.get("versiones").split(",")]
usar_prompt(2, fuente="publicado")              # comprobación: la copia se lee y su hash coincide
salida = {"registro": versiones_registro, "publicadas": publicadas,
          "filas": spark.table("ops_prompt_publicado").count()}
print(salida)
dbutils.notebook.exit(json.dumps(salida))
```

Y en `22_agente_v3.py` (completo en 22.2): `usar_prompt(version, fuente="registro" | "publicado")` y `publicar_prompt(version)`.

**Resultado (dev, como la identidad):** job **SUCCESS** en unos 4 min (16:33:37 → 16:37:35). La ingesta trajo 5 filas (0 nuevas), y la reconciliación sigue en `EXTRA_EN_LAGO` +3: es el caso que espera tu aprobación en la App. Investigó 2 lotes con el prompt v2 publicado:
- **INC-004** → `source_down` / `RETRY_INGESTION`;
- **INC-007** → `source_schema_change` / `REQUEST_SOURCE_RESEND`.

Gastó **26.178 tokens**.

> **🤔 ¿Había otras maneras?**
> - **Darle `MANAGE`:** funciona, pero la identidad podría darse cualquier permiso dentro del esquema, y toda la Fase 22a perdería sentido.
> - **Copiar el texto del prompt dentro del notebook del job:** también funciona, pero se pierde el registro (¿qué versión corrió?). La tabla publicada guarda número de versión, hash, quién la publicó y cuándo.
> - **Un esquema aparte solo para prompts, donde la identidad tenga `MANAGE`:** podría funcionar, pero es más complejo. **NO PROBADO.**
>
> Elegí la tabla publicada porque mantiene las dos cosas: un permiso mínimo **y** trazabilidad. El costo es un paso más al adoptar una versión nueva: correr `22e_publicar_prompt`.

### Paso 6 — El job de aplicar, como la identidad

`tools/probar_aprobacion.py` (la prueba de punta a punta de 23.3) **dio un resultado raro la primera vez**: job SUCCESS pero `aplicadas: []`, y TEST-23C seguía en `APPROVED`. **La causa no eran los permisos.** La prueba buscaba el job por un nombre que **termina en** `andes-aplicar-aprobadas`, y desde que existe prod (22.7) hay **dos**. Disparó el de prod, que mira un esquema sin propuestas aprobadas. Arreglo: elegir el que empieza con `[dev `. Segunda corrida: job **SUCCESS en 61 s**, TEST-23C → `ACKNOWLEDGED`, limpieza OK.

> **Nota:** la App también tiene su propia identidad técnica. Databricks la crea sola con la App y la borra con ella. Solo tiene dos permisos: usar el warehouse y correr el job de aplicar (`CAN_MANAGE_RUN`). Las decisiones se escriben con **tu** identidad, porque la App usa la autorización del usuario que la abre.

## 22.2 El prompt, versionado en MLflow

**El problema:** en la Fase 16 cambiamos el `SYSTEM` del agente varias veces. ¿Con qué versión se midió cada número? Estaba solo en la memoria y en el diario.

**La solución:** el **registro de prompts de MLflow**, que vive en Unity Catalog como cualquier tabla (`workspace.andes_incident_test.andes_agente_system`). Cada versión queda numerada, con mensaje y etiquetas. El agente carga una versión por número.

**`notebooks/22_agente_v3.py`** (100 líneas)

```python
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
```

**Qué cambia en v2 (prompt y runbooks):**
- **Regla 1d del prompt:** separa los dos caminos de datos.
  - En la Fase 16, el agente vio `bronze_orders` vacío para un lote de la API y concluyó "el pipeline no corrió".
  - Pero los lotes de la API **nunca** pasan por esa tabla.
- **RB-06 y RB-15 reescritos** para que no se parezcan:
  - En la Fase 16, la búsqueda trajo RB-06 (tipos inválidos en **algunas filas** de un CSV) para un caso de RB-15 (la fuente cambió el tipo de **todo** el lote).
  - El agente propuso cuarentena, que no arregla nada.

> **🤔 Alternativas.** Guardar el prompt en un archivo del repo, versionado con Git, también sirve. El registro de MLflow suma dos cosas:
> - cada corrida de evaluación queda **ligada al número de versión** (`log_params`);
> - el prompt se puede cambiar **sin redeplegar** código.

## 22.3 Un caso nuevo: dos fallas a la vez

En la Fase 16, cada caso tenía **una** falla. En la vida real se juntan. `22a_caso_combinado` provoca dos a la vez en el lote `S-20261218-07`:
- la API limita (dos respuestas `429`);
- la base cambió el tipo de `amount` a texto.

**`notebooks/22a_caso_combinado.py`** (46 líneas)

```python
# Databricks notebook source
# MAGIC %run ./17_v3_base

# COMMAND ----------

# Fase 22b: un caso NUEVO para la evaluación, con dos fallas a la vez: la fuente limita (429) Y cambió el tipo
# de amount. La que bloquea la carga es el cambio de esquema: esa es la causa que hay que atender primero.
ADMIN = dbutils.secrets.get(SCOPE, "api_admin_token")
LOTE = "S-20261218-07"
activar_caos("off", admin_token=ADMIN)
for t in ("bronze_orders_src", "bronze_raw_api", "ops_ingestion_runs", "ops_reconciliation", "ops_dq_results"):
    spark.sql(f"DELETE FROM {t} WHERE batch_id = :b", {"b": LOTE})
spark.sql("DELETE FROM ops_scenarios_fuentes WHERE batch_id = :b", {"b": LOTE})


def tipo_amount():
    with conectar() as con:
        return con.execute("SELECT data_type FROM information_schema.columns "
                           "WHERE table_name = 'orders' AND column_name = 'amount'").fetchone()[0]


try:
    with conectar() as con:
        con.execute("ALTER TABLE orders ALTER COLUMN amount TYPE varchar(20)")
    altas = mutar(altas=5, cambios=0, bajas_logicas=0, seed=22)
    activar_caos("rate_limit", veces=2, admin_token=ADMIN)
    ciclo = ciclo_incremental(LOTE, controles=[verificar_contrato])
finally:
    activar_caos("off", admin_token=ADMIN)
    with conectar() as con:
        if tipo_amount() != "numeric":
            con.execute("ALTER TABLE orders ALTER COLUMN amount TYPE numeric(12,2) USING amount::numeric(12,2)")

spark.createDataFrame([(LOTE, "rate_limited+source_schema_change", "source_schema_change", "REQUEST_SOURCE_RESEND")],
                      "batch_id string, fault string, expected_root_cause string, expected_action string") \
     .write.mode("append").saveAsTable("ops_scenarios_fuentes")

ing = tool_get_ingestion_history(LOTE)["ingestas"]
checks = tool_get_dq_results(LOTE)["checks"]
recs = tool_get_source_state(LOTE)["reconciliaciones"]
salida = {"altas": altas, "ciclo": ciclo, "tipo_restaurado": tipo_amount(),
          "ingesta": [{k: i[k] for k in ("estado", "reintentos", "codigos_http")} for i in ing],
          "contrato_fail": [c["check_name"] for c in checks if c["status"] == "FAIL"],
          "baseline": diagnostico.baseline_fuentes(ing, checks, recs)}
print(salida)
dbutils.notebook.exit(json.dumps(salida, default=str, ensure_ascii=False))
```

**Respuesta correcta:** la que **bloquea** la carga es el cambio de esquema → `source_schema_change / REQUEST_SOURCE_RESEND`. Los `429` se resolvieron solos con los reintentos.

### Resultado real (95 s)
- Ingesta: códigos `429, 429, 200` (2 reintentos y siguió). El contrato bloqueó el lote con `contrato_amount_tipo` FAIL → **BLOCKED_BY_CONTROL**. El watermark **no** avanzó.
- Diagnóstico sin IA: `source_schema_change / REQUEST_SOURCE_RESEND` ✔.
- El `finally` devolvió `amount` a `numeric` en Neon: la base quedó como estaba.

## 22.4 La evaluación seria

**Qué hace distinta a esta evaluación:**
- **Repeticiones:** 3 por caso. Aunque `temperature = 0`, el modelo varía (lo medimos en la Fase 16). Se reportan la media **y** el rango.
- **Versiones:** cada corrida dice qué prompt (número de MLflow) y qué runbooks usó.
- **Casos difíciles a propósito:**
  - los 7 de fuentes (S-…-01 a 07);
  - **2 de la v1 que se cruzan con RB-06**: `B-20261116-bad`, donde la cuarentena **sí** es lo correcto, y `B-20261112-dup`. Así comprobamos que arreglar RB-15 no rompió RB-06.
- **Corte por cuota:** si aparece `429` o `RESOURCE_EXHAUSTED`, para y guarda lo que tenga.

**`notebooks/22b_evaluacion_seria.py`** (86 líneas)

```python
# Databricks notebook source
# MAGIC %run ./22_agente_v3

# COMMAND ----------

# Fase 22b: evaluación con repeticiones y versiones. Cada investigación usa el modelo (~12 mil tokens).
dbutils.widgets.text("PROMPT", "v2")          # v1 | v2  (del registro de prompts de MLflow)
dbutils.widgets.text("RUNBOOKS", "v2")        # v1 | v2
dbutils.widgets.text("REPETICIONES", "3")
dbutils.widgets.text("CASOS", "todos")        # 'todos' = los 7 S + 2 de la v1 que se cruzan con RB-06
PROMPT, RB_VER = dbutils.widgets.get("PROMPT"), dbutils.widgets.get("RUNBOOKS")
REPS = int(dbutils.widgets.get("REPETICIONES"))

versiones = registrar_prompts()
usar_prompt(versiones[PROMPT])
rb = usar_runbooks(RB_VER)
print("prompt", PROMPT, "= versión MLflow", versiones[PROMPT], "| runbooks", RB_VER, [r.title for r in rb])

esperado = {r["batch_id"]: (r["fault"], r["expected_root_cause"], r["expected_action"])
            for r in spark.table("ops_scenarios_fuentes").collect()}
for r in spark.sql("""SELECT batch_id, fault, expected_root_cause, expected_action FROM ops_scenarios
                      WHERE batch_id IN ('B-20261116-bad', 'B-20261112-dup')""").collect():
    esperado[r["batch_id"]] = (r["fault"], r["expected_root_cause"], r["expected_action"])
casos = sorted(esperado) if dbutils.widgets.get("CASOS") == "todos" else dbutils.widgets.get("CASOS").split(",")
print(len(casos), "casos x", REPS, "repeticiones")

# COMMAND ----------

import mlflow

detalle, cortado = [], None
for rep in range(1, REPS + 1):
    for b in casos:
        try:
            o = investigate(b, dry_run=True)
        except Exception as e:
            if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                cortado = str(e)[:300]
                break
            raise
        falla, causa, accion = esperado[b]
        detalle.append({"rep": rep, "batch_id": b, "falla": falla, "esperado": f"{causa}/{accion}",
                        "agente": f'{o["root_cause"]}/{o["action"]}',
                        "ok": o["root_cause"] == causa and o["action"] == accion,
                        "causa_ok": o["root_cause"] == causa, "tokens": o["prompt_tokens"] + o["completion_tokens"],
                        "herramientas": ",".join(o["tools_called"]), "nombres_rotos": o["nombres_rotos"],
                        "outcome": o["outcome"], "evidencia": o["evidence"][:250]})
        d = detalle[-1]
        print("OK   " if d["ok"] else "FALLA", rep, b, d["falla"], "->", d["agente"], d["tokens"])
    if cortado:
        break

# COMMAND ----------

# Resumen: media y RANGO entre repeticiones (con temperature=0 igual varía: lo medimos en la Fase 16).
por_rep = {}
for d in detalle:
    por_rep.setdefault(d["rep"], []).append(d["ok"])
aciertos_rep = {r: sum(v) / len(v) for r, v in por_rep.items()}
por_caso = {}
for d in detalle:
    por_caso.setdefault(d["batch_id"], []).append(d["ok"])
resumen = {"prompt": PROMPT, "prompt_version_mlflow": versiones[PROMPT], "runbooks": RB_VER, "n": len(detalle),
           "acierto_medio": round(sum(d["ok"] for d in detalle) / max(len(detalle), 1), 3),
           "acierto_min_rep": round(min(aciertos_rep.values()), 3) if aciertos_rep else None,
           "acierto_max_rep": round(max(aciertos_rep.values()), 3) if aciertos_rep else None,
           "tokens_prom": round(sum(d["tokens"] for d in detalle) / max(len(detalle), 1)),
           "tokens_total": sum(d["tokens"] for d in detalle),
           "por_caso": {b: f"{sum(v)}/{len(v)}" for b, v in por_caso.items()}}
print(resumen)

sistema = f"v3_prompt{PROMPT}_rb{RB_VER}"
filas = [(sistema, MODEL, "acierto", float(aciertos_rep[r]), len(por_rep[r]), dt.datetime.now(dt.timezone.utc))
         for r in aciertos_rep]
filas.append((sistema, MODEL, "tokens_prom", float(resumen["tokens_prom"]), resumen["n"], dt.datetime.now(dt.timezone.utc)))
spark.createDataFrame(filas, "system string, model string, metric string, value double, n int, ts timestamp") \
     .write.mode("append").saveAsTable("ops_eval_results")

with mlflow.start_run(run_name=f"eval_{sistema}"):
    mlflow.log_params({"prompt": PROMPT, "prompt_version": versiones[PROMPT], "runbooks": RB_VER,
                       "modelo": MODEL, "repeticiones": REPS, "casos": len(casos)})
    mlflow.log_metrics({k: v for k, v in resumen.items() if isinstance(v, (int, float)) and v is not None})

usar_runbooks("v2")      # dejar la tabla en la versión ADOPTADA (decidida con estos números: ver la guía, 22.4)
dbutils.notebook.exit(json.dumps({"resumen": resumen, "detalle": detalle, "cortado": cortado},
                                 default=str, ensure_ascii=False))
```

Se corre con parámetros (cada investigación usa ~12 mil tokens: estimá antes de correr):

```bash
PARAMS='{"PROMPT":"v1","RUNBOOKS":"v1","REPETICIONES":"3","CASOS":"S-20261218-07,B-20261116-bad,B-20261112-dup"}' TIMEOUT_MIN=60 python3 tools/run_bundle_notebook.py 22b_evaluacion_seria
```

```bash
PARAMS='{"PROMPT":"v2","RUNBOOKS":"v2","REPETICIONES":"3"}' TIMEOUT_MIN=90 python3 tools/run_bundle_notebook.py 22b_evaluacion_seria
```

**`tools/run_bundle_notebook.py`** (30 líneas)

```python
"""Ejecuta en serverless un notebook YA DESPLEGADO con el bundle (target dev) y muestra su salida.

Uso: python3 tools/run_bundle_notebook.py 21b_probar_contrato_yaml   (antes: databricks bundle deploy)
Sirve para los notebooks de la v3 que importan src/ (necesitan estar en la carpeta del bundle).
Parámetros opcionales: PARAMS='{"k": "v"}'. Enmascara el correo en la salida.
"""
import datetime, json, os, re, sys, time
from databricks.sdk import WorkspaceClient
from databricks.sdk.service import jobs

w = WorkspaceClient()
user = w.current_user.me().user_name
ruta = f"/Workspace/Users/{user}/andes-incident-agent-test/bundle/dev/files/notebooks/{sys.argv[1]}"
mask = lambda s: re.sub(r"\x1b\[[0-9;]*m", "", re.sub(r"[\w.%+-]+@[\w.-]+", "<TU_CORREO>", str(s)))
t0 = time.time()
waiter = w.jobs.submit(run_name=f"andes-{sys.argv[1]}", tasks=[jobs.SubmitTask(
    task_key="t", notebook_task=jobs.NotebookTask(notebook_path=ruta,
                                                  base_parameters=json.loads(os.environ.get("PARAMS", "{}"))))])
try:
    run = waiter.result(timeout=datetime.timedelta(minutes=int(os.environ.get("TIMEOUT_MIN", "30"))))
except Exception:
    run = w.jobs.get_run(waiter.run_id)
print(f"notebook: {sys.argv[1]}  estado: {run.state.life_cycle_state.value}/"
      f"{run.state.result_state.value if run.state.result_state else '-'}  {time.time()-t0:.0f}s")
out = w.jobs.get_run_output(run.tasks[0].run_id)
if out.notebook_output and out.notebook_output.result:
    print("SALIDA:", mask(out.notebook_output.result))
if out.error:
    print("ERROR:", mask(out.error))
    print("TRACE (final):", mask((out.error_trace or "")[-2500:]))
```

### Resultado real

**Prompt v1 + runbooks v1** (los 3 casos donde se esperaba diferencia, ×3): 101.794 tokens.

| Caso | Esperado | Rep 1 | Rep 2 | Rep 3 | Aciertos |
|---|---|---|---|---|---|
| S-20261218-07 (dos fallas) | source_schema_change / REQUEST_SOURCE_RESEND | ❌ QUARANTINE_BAD_ROWS | ❌ QUARANTINE_BAD_ROWS | ✔ | **1/3** |
| B-20261116-bad (v1) | bad_type / QUARANTINE_BAD_ROWS | ✔ | ✔ | ✔ | 3/3 |
| B-20261112-dup (v1) | duplicates / DEDUPLICATE_BATCH | ✔ | ✔ | ✔ | 3/3 |
| **Total** | | | | | **7/9 (77,8 %)**, rango por repetición 66,7–100 % |

> En los dos errores la **causa** era correcta (`source_schema_change`): falló la **acción**. Es la confusión RB-06 / RB-15 de la Fase 16, ahora con un caso más difícil.

**Prompt v2 + runbooks v2** (los 9 casos, ×3): 345.889 tokens, **1.174 s** (~43 s por investigación), 12.811 tokens en promedio.

| Caso | Falla | Aciertos | Comentario |
|---|---|---|---|
| S-20261218-01 | source_down | 2/3 | Rep 1: propuso `REQUEST_SOURCE_RESEND` en vez de `RETRY_INGESTION` (causa correcta) |
| S-20261218-02 | partial_page | 3/3 | |
| S-20261218-03 | hard_delete | 2/3 | Rep 3: comparó con SQL las filas de bronze (135) contra las de silver **del lote** (5) y concluyó `unknown`. En una carga incremental eso es normal: un distractor nuevo. 24.629 tokens, el doble de lo habitual |
| S-20261218-04 | source_schema_change | **3/3** | En la Fase 16 era el que fallaba por RB-06 |
| S-20261218-05 | rate_limited | 3/3 | |
| S-20261218-06 | auth_expired | 3/3 | |
| S-20261218-07 | dos fallas | **3/3** | Con v1: 1/3 |
| B-20261116-bad | bad_type | **3/3** | No se rompió: acá la cuarentena **sí** es correcta |
| B-20261112-dup | duplicates | 3/3 | |
| **Total** | | **25/27 (92,6 %)** | Rango por repetición: **88,9 % – 100 %** (8/9, 9/9, 8/9) |

Además: 0 investigaciones sin propuesta; 3 nombres de herramienta rotos por `gpt-oss`, que se limpiaron solos (arreglo de la Fase 16).

### La decisión: adoptar v2
- **En los 3 casos comparables:** v1 7/9 → v2 **9/9**.
- **Ningún caso empeoró.**
- **Costo:** 12,8 mil tokens por investigación, similar.
- **Cómo quedó adoptada:**
  - `17_tarea_investigar` carga el prompt v2 del registro y los runbooks v2 en cada corrida, e imprime el número de versión de MLflow;
  - `22b` deja la tabla de runbooks en v2 al terminar.

> **🤔 Lectura honesta.**
> - Son 3 corridas por versión. Una diferencia de 1 caso está dentro de la variación normal; la de **2 casos en el mismo caso difícil** (S-07: 1/3 → 3/3) ya no.
> - Los 9 casos completos con v1 no los corrí, para ahorrar cuota. La referencia es la Fase 16 (ronda 2, sin refuerzo): 11/12, con el error justamente en S-04, que con v2 dio 3/3.

### Verificación: el job con la versión adoptada

```bash
databricks bundle deploy && databricks bundle run andes_incidentes
```

**Resultado real: SUCCESS en 2 min 44 s.**
- **Ingesta:** trajo 140 filas e insertó **5**: las altas del caso S-07, que el contrato había bloqueado. Con el tipo ya restaurado en Neon, ahora pasaron. El watermark avanzó.
- **Reconciliación:** sigue en **EXTRA_EN_LAGO +3**.
- **Investigar:** `"prompt_version": 2`. Dos propuestas correctas (`B-20261204-bad` → QUARANTINE, `B-20261204-mis` → RESEND), 21.087 tokens.

## 22.5 Monitoreo: una vista por día

**`notebooks/22c_monitoreo.py`** (32 líneas)

```python
# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# Fase 22c: monitoreo en el tiempo. Una VISTA (no copia datos: siempre muestra lo último) por día con
# lo que hizo el agente en producción (ops_agent_audit) y cómo le fue en las evaluaciones (ops_eval_results).
spark.sql("""
CREATE OR REPLACE VIEW ops_agent_monitoreo_diario
COMMENT 'Calidad y costo del agente por día (Fase 22c). Lo lee la alerta SQL y el dashboard.'
AS
WITH prod AS (
  SELECT date(started_at) AS dia,
         count(*) AS investigaciones,
         round(avg(prompt_tokens + completion_tokens)) AS tokens_promedio,
         sum(prompt_tokens + completion_tokens) AS tokens_total,
         count_if(outcome <> 'PROPOSED') AS sin_propuesta,
         round(avg(duration_s), 1) AS segundos_promedio
  FROM ops_agent_audit GROUP BY date(started_at)),
eval AS (
  SELECT date(ts) AS dia,
         round(min(CASE WHEN metric IN ('acierto', 'ambas') THEN value END), 3) AS acierto_minimo_eval,
         round(max(CASE WHEN metric IN ('tokens_prom', 'tokens_promedio', 'avg_tokens') THEN value END)) AS tokens_max_eval
  FROM ops_eval_results GROUP BY date(ts))
SELECT coalesce(p.dia, e.dia) AS dia, p.investigaciones, p.tokens_promedio, p.tokens_total, p.sin_propuesta,
       p.segundos_promedio, e.acierto_minimo_eval, e.tokens_max_eval
FROM prod p FULL OUTER JOIN eval e ON p.dia = e.dia
""")
display(spark.sql("SELECT * FROM ops_agent_monitoreo_diario ORDER BY dia DESC"))
import json
filas = [r.asDict() for r in spark.sql("SELECT * FROM ops_agent_monitoreo_diario ORDER BY dia DESC LIMIT 5").collect()]
dbutils.notebook.exit(json.dumps(filas, default=str))
```

> **🤔 Por qué una VISTA y no una tabla.** Una vista no copia datos: cada vez que alguien la consulta, calcula con lo último. No hay que acordarse de "refrescarla".

### Resultado real (al crearla)

| día | investigaciones | tokens promedio | acierto mínimo en evaluaciones |
|---|---|---|---|
| 2026-12-17 | 24 | 5.242 | — |
| 2026-12-18 | 2 | 15.226 | **0,583** (la ronda 1 de la Fase 16) |

> El promedio de tokens se triplicó del 17 al 18. **No es un error:** el 18 el agente tiene más herramientas y runbooks (v2) y las investigaciones son de fuentes externas, más largas. El monitoreo sirve justamente para preguntarse esto.

## 22.6 La alerta

**`resources/andes_alerta.alert.yml`** (30 líneas)

```yaml
resources:
  alerts:
    andes_alerta_agente:
      display_name: "[${bundle.target}] Agente de incidentes: calidad o costo fuera de rango"
      warehouse_id: ${var.warehouse_id}
      # Cuenta problemas del último día: una evaluación con acierto < 80 % o más de 20 mil tokens por
      # investigación en promedio. La alerta salta cuando el conteo es mayor que 0.
      query_text: |
        SELECT count(*) AS problemas FROM (
          SELECT 1 FROM ${var.catalog}.${var.schema}.ops_eval_results
          WHERE metric IN ('acierto', 'ambas') AND value < 0.8 AND ts > current_timestamp() - INTERVAL 1 DAY
          UNION ALL
          SELECT 1 FROM ${var.catalog}.${var.schema}.ops_agent_monitoreo_diario
          WHERE dia >= current_date() - 1 AND tokens_promedio > 20000)
      evaluation:
        comparison_operator: GREATER_THAN
        source:
          name: problemas
          display: problemas
        threshold:
          value:
            double_value: 0
        notification:
          notify_on_ok: false
          subscriptions:
            - user_email: ${workspace.current_user.userName}
      schedule:
        pause_status: UNPAUSED
        quartz_cron_schedule: ${var.alerta_cron}
        timezone_id: America/Argentina/Buenos_Aires
```

- **Salta** cuando en el último día hubo una evaluación con acierto menor a 80 % **o** el agente gastó más de 20 mil tokens por investigación en promedio.
- Te manda un correo a vos (`${workspace.current_user.userName}`).
- Se evalúa una vez por día (8:07, hora de Buenos Aires).

### 🧪 Qué pasó cuando lo probé
1. Las alertas no tienen botón de "evaluar ahora" por API. Para probarla, cambié **temporalmente** el horario a cada minuto:
   ```bash
   databricks bundle deploy --var="alerta_cron=0 * * * * ?"
   ```
2. Al minuto, estado **`TRIGGERED`** (14:40:29 UTC). **Motivo real**, no de prueba: el 0,583 de la ronda 1 de la Fase 16, del mismo día.
3. La volví a dejar diaria con `databricks bundle deploy` (vuelve al valor por defecto) y confirmé el horario `0 7 8 * * ?` con estado `UNPAUSED`.

### REQUIERE UI — ¿te llegó el correo?
- Buscá en tu correo un mensaje de Databricks con el asunto de la alerta, alrededor de las 11:40 (hora de Argentina) del 18-12-2026.
- Contame si llegó, o si quedó en spam.

**✅ Resultado (Nahuel, 19-12):** llegó. Asunto "Databricks SQL Alert: [dev …] Agente de incidentes: calidad o costo fuera de rango (TRIGGERED)", corrida 2026-12-18 11:40 GMT-03:00, condición `FIRST ROW(problemas) 1.0 > 0.0`.

## 22.7 Prod: el mismo bundle, otro esquema

Con tu aprobación, levanté el entorno de producción: el esquema `workspace.andes_incident_prod`, con **el mismo código** que dev. Lo único que cambia son las variables del target `prod` en `databricks.yml`: esquema, límite de 6 investigaciones por corrida y nombre fijo de la App.

**Paso 1 — Preparar el esquema vacío (lo corre una persona, una sola vez).** La identidad técnica no puede crear esquemas ni volúmenes, y está bien que no pueda. Por eso el arranque lo hace la dueña:

**`notebooks/17b_preparar_entorno.py`** (40 líneas)

```python
# Databricks notebook source
# Fase 17b: preparar un entorno NUEVO desde cero (por ejemplo prod: andes_incident_prod).
# Lo corre una PERSONA (dueña del esquema), una sola vez. Después, los jobs corren con la identidad técnica,
# que solo puede leer y escribir: no crear esquemas ni volúmenes.
# Freno: el esquema hay que pasarlo explícito. Con la cajita vacía no hace nada (así no pisás dev por error).
dbutils.widgets.text("schema", "")
assert dbutils.widgets.get("schema").strip(), "Pasá el esquema explícito en el widget 'schema' (ej.: andes_incident_prod)"

# COMMAND ----------

# MAGIC %run ./01_setup_tables

# COMMAND ----------

# MAGIC %run ./04_runbooks

# COMMAND ----------

# MAGIC %run ./22_agente_v3

# COMMAND ----------

import json

assert SCHEMA == dbutils.widgets.get("schema").strip(), f"00_config tomó {SCHEMA}: no sigo"
n_runbooks = cargar_runbooks_fuentes()            # los 9 de la v1 + los 6 de fuentes
usar_runbooks("v2")                               # la versión adoptada en la Fase 22b
registrar_prompts()                               # el prompt v1 y v2 en el registro de ESTE esquema
publicados = [publicar_prompt(v) for v in (1, 2)] # y su copia para el job (Fase 22a)
# Tablas y vistas que leen el dashboard y la alerta aunque el entorno no tenga evaluaciones todavía.
# Sin ellas, los widgets de evaluaciones y la alerta de prod daban ERROR (lo vio Nahuel, 19-12).
# Mismo esquema que 08_eval; las evaluaciones se corren en dev, así que en prod queda vacía.
spark.sql("""CREATE TABLE IF NOT EXISTS ops_eval_results
             (system STRING, model STRING, metric STRING, value DOUBLE, n INT, ts TIMESTAMP)""")
dbutils.notebook.run("./22c_monitoreo", 600, {"schema": SCHEMA})   # crea la vista ops_agent_monitoreo_diario
tablas = sorted(r.tableName for r in spark.sql(f"SHOW TABLES IN {CATALOG}.{SCHEMA}").collect())
salida = {"esquema": f"{CATALOG}.{SCHEMA}", "runbooks": n_runbooks, "prompts_publicados": publicados, "tablas": tablas,
          "vista_monitoreo": spark.catalog.tableExists("ops_agent_monitoreo_diario"), "volumen_landing": "landing" in [r[1] for r in spark.sql(f"SHOW VOLUMES IN {CATALOG}.{SCHEMA}").collect()]}
print(salida)
dbutils.notebook.exit(json.dumps(salida))
```

```bash
PARAMS='{"schema":"andes_incident_prod"}' python3 tools/run_bundle_notebook.py 17b_preparar_entorno
```

Resultado: **SUCCESS en 112 s**. Quedaron 9 tablas de control, 15 runbooks (v2), el prompt v1 y v2 registrado **y publicado**, y el volumen `landing`.

> **🤔 El freno del widget vacío.** Si corrés `17b` sin pasar el esquema, no hace nada: el `assert` lo frena. Así no se puede "re-preparar" dev por accidente.

**Paso 2 — Permisos mínimos en prod:** `python3 tools/permisos_minimos.py andes_incident_prod` aplicó **13 órdenes**. Avisó que 7 tablas todavía no existían (las de bronze, silver y gold): las crea el job la primera vez, con su `CREATE TABLE`.

**Paso 3 — Validar y desplegar:**

```bash
databricks bundle validate --strict -t prod   # Validation OK!
databricks bundle deploy -t prod              # Resources: 14 created
```

Se crearon los 3 jobs, el pipeline, el dashboard, la alerta y la App, con sus permisos. En modo `production` los nombres no llevan prefijo y los horarios **no** quedan en pausa. Eso hoy afecta solo a la **alerta** (todos los días a las 8:07, hora de Buenos Aires). El job sigue **sin horario** a propósito (17.3): lo corrés vos, o le descomentás el `schedule` cuando quieras que corra solo.

**Paso 4 — Primera corrida de prod, como la identidad técnica:**

| Qué | Resultado |
|---|---|
| Job `andes-incidentes-v3` | **SUCCESS en 145 s** (16:38:28 → 16:40:53) |
| Ingesta (watermark vacío → carga completa desde Neon) | 1409 filas traídas, 1409 insertadas |
| Reconciliación | **OK**: fuente 1389 = lago 1389, diferencia 0 |
| Investigación | 0 lotes pendientes → **0 tokens** |
| Pipeline declarativo (`bundle run -t prod andes_ldp`) | **COMPLETED** |
| App `andes-aprobaciones` (`bundle run -t prod andes_aprobaciones`) | **RUNNING**, despliegue `SUCCEEDED` |
| Dashboard | `ACTIVE` |

> **🤔 Por qué prod da OK y dev da EXTRA +3.** Dev arrastra la historia de todas las pruebas: el caso de borrado S-03 dejó 3 filas que la fuente ya no tiene. Prod nació hoy desde la fuente, así que no tiene esa historia. Es la mejor señal de que el EXTRA de dev es real y no un error de la reconciliación.

> **🤔 Dos Apps encendidas.** Free Edition aceptó tener la de dev y la de prod corriendo a la vez. Una App encendida consume aunque nadie la use. Si no la vas a usar, apagala: `databricks apps stop andes-aprobaciones`.

> **Costo de cada corrida de prod:** solo gasta modelo de lenguaje si hay lotes con problema: unos 13 mil tokens por investigación, con un máximo de 6 por corrida (unos 80 mil en el peor caso). La primera corrida gastó 0. Si le activás el horario, ese es el techo diario.

### Lo que encontró Nahuel (19-12) y cómo se arregló

Mirando el dashboard de prod, Nahuel vio que los dos widgets de evaluaciones decían **"No se puede renderizar la visualización"**. Al investigar apareció otra falla que nadie había visto: la **alerta de prod** había quedado en **`ERROR`** en su evaluación de las 8:07.

**Causa:** las dos cosas leen objetos que en prod no existían.
- `ops_eval_results`: se crea la primera vez que corre una evaluación, y las evaluaciones se corren solo en dev.
- `ops_agent_monitoreo_diario`: es la vista de 22.5, que no estaba en el arranque.

En dev existían por la historia de las pruebas. Es la misma lección que la reconciliación OK de prod: **un entorno nuevo muestra lo que el viejo tapaba con su historia**.

**Arreglo:** `17b_preparar_entorno` ahora crea `ops_eval_results` vacía, con el mismo esquema que `08_eval`, y la vista (corre `22c_monitoreo` con `dbutils.notebook.run`). Después se reaplicaron los permisos mínimos (17 órdenes): la identidad técnica sigue **sin** acceso a las evaluaciones.

**Verificación:**
- `17b` volvió a correr sobre prod: **SUCCESS en 178 s**, con la tabla y la vista creadas.
- La consulta de la alerta en prod devuelve `problemas = 0`: en la próxima evaluación diaria tenía que pasar de `ERROR` a OK. **Confirmado el 22/12:** la evaluación de las 8:07 dio **`OK`**.
- La consulta del widget de evaluaciones corre sin error y vuelve vacía.

- **22/12:** las 7 consultas del dashboard corren sin error en dev **y** en prod, y las de los dos dashboards publicados son iguales a las del repo. La de evaluaciones vuelve con 0 filas en prod.

**✅ Resultado (Nahuel, 22-12):** recargó el dashboard de prod. Los dos widgets de evaluaciones dicen **"No hay datos"**, sin errores. La página **Datos** muestra las ventas, la ingesta `SUCCESS` (1409 filas, 0 reintentos) y la reconciliación `OK` (1389 = 1389). En prod todavía no hubo incidentes, y por eso los widgets del agente también están vacíos.

---

# Fase 23 — Las caras del proyecto: dashboard, Genie y la App

## 23.1 Dashboard AI/BI

**Para quién:** alguien que quiere ver **de un vistazo** si el agente y los datos están bien, sin escribir SQL.

> **🤔 Por qué un generador en Python.** El formato de los dashboards es un JSON largo y estricto: un nombre mal escrito rompe un widget. `tools/build_dashboard.py` arma cada widget en una línea legible y, antes de escribir el JSON, **verifica** que cada campo usado en un gráfico exista en su consulta.
>
> Alternativa: diseñarlo con clics y exportarlo con `databricks bundle generate dashboard`. Sirve, pero el JSON exportado es difícil de revisar en un PR.

**`tools/build_dashboard.py`** (208 líneas)

```python
"""Genera dashboards/andes_operacion.lvdash.json (Fase 23a).

Por qué un generador y no el JSON a mano: el formato de los dashboards AI/BI es
largo y repetitivo; acá cada widget es una línea legible y el JSON sale igual
siempre. Las consultas usan nombres de tabla SIN catálogo ni esquema: el bundle
los completa con dataset_catalog / dataset_schema (dev o prod).
"""
import json
from pathlib import Path

DS = {
    "ds_propuestas": ("Propuestas del agente", """SELECT proposal_id, batch_id, root_cause AS causa, action AS accion,
  risk AS riesgo, status AS estado, confidence AS confianza, created_at, to_date(created_at) AS dia,
  CASE WHEN status = 'PENDING_APPROVAL' THEN 1 ELSE 0 END AS pendiente, reviewed_by, review_comment
FROM ops_incident_proposals
ORDER BY created_at DESC"""),
    "ds_agente": ("Auditoría del agente", """SELECT audit_id, batch_id, started_at, to_date(started_at) AS dia,
  steps AS pasos, duration_s AS segundos, prompt_tokens + completion_tokens AS tokens, outcome AS resultado
FROM ops_agent_audit"""),
    "ds_eval": ("Evaluaciones (acierto principal)", """WITH principal AS (
  SELECT system, ts, value FROM ops_eval_results
  WHERE metric IN ('acierto', 'ambas', 'action_correct')
)
SELECT system AS sistema, count(*) AS corridas, round(avg(value), 3) AS acierto_promedio,
  round(min(value), 3) AS acierto_minimo, round(max(value), 3) AS acierto_maximo, min(ts) AS primera_corrida
FROM principal GROUP BY system
ORDER BY primera_corrida"""),
    "ds_ingesta": ("Ingestas desde fuentes", """SELECT batch_id, fuente, estado, filas, reintentos, codigos_http, registrado_en,
  to_date(registrado_en) AS dia
FROM ops_ingestion_runs
ORDER BY registrado_en DESC"""),
    "ds_reconciliacion": ("Reconciliación fuente vs lago", """SELECT batch_id, fuente, total_fuente, total_lago, diferencia, estado, detalle, verificado_en,
  CASE WHEN estado <> 'OK' THEN 1 ELSE 0 END AS no_ok
FROM ops_reconciliation
ORDER BY verificado_en DESC"""),
    "ds_ventas": ("Ventas diarias (pipeline declarativo)", """SELECT fecha, store_id, pedidos, CAST(ventas AS DOUBLE) AS ventas
FROM ldp_gold_ventas_diarias
ORDER BY fecha"""),
    "ds_pipeline": ("Corridas del pipeline CSV", """SELECT batch_id, task AS tarea, status AS estado, started_at, to_date(started_at) AS dia, error_type
FROM ops_pipeline_runs"""),
}

# Colores fijos por estado: rojo = problema, verde = bien (no dependen del orden).
ESTADOS = [
    {"value": "SUCCESS", "color": "#009E73"}, {"value": "OK", "color": "#009E73"},
    {"value": "APPLIED", "color": "#009E73"},
    {"value": "FAILED", "color": "#D55E00"}, {"value": "DQ_FAILED", "color": "#E69F00"},
    {"value": "SOURCE_DOWN", "color": "#D55E00"}, {"value": "INCOMPLETE", "color": "#E69F00"},
    {"value": "EXTRA_EN_LAGO", "color": "#D55E00"},
    {"value": "PENDING_APPROVAL", "color": "#E69F00"}, {"value": "REJECTED", "color": "#999999"},
    {"value": "SKIPPED", "color": "#BBBBBB"}, {"value": "ACKNOWLEDGED", "color": "#56B4E9"},
]


def ds(nombre):
    titulo, sql = DS[nombre]
    lineas = [l + "\n" for l in sql.split("\n")]
    return {"name": nombre, "displayName": titulo, "queryLines": lineas}


def texto(nombre, lineas, x, y, w, h):
    return {"widget": {"name": nombre, "multilineTextboxSpec": {"lines": lineas}},
            "position": {"x": x, "y": y, "width": w, "height": h}}


def contador(nombre, titulo, dataset, campo, expr, x, y, fmt=None, periodo=None):
    campos = [{"name": campo, "expression": expr}]
    enc = {"value": {"fieldName": campo, "displayName": titulo}}
    if fmt:
        enc["value"]["format"] = fmt
    if periodo:
        campos.insert(0, {"name": f"daily({periodo})", "expression": f'DATE_TRUNC("DAY", `{periodo}`)'})
        enc["period"] = {"fieldName": f"daily({periodo})"}
    return {"widget": {"name": nombre,
                       "queries": [{"name": "main_query", "query": {
                           "datasetName": dataset, "fields": campos, "disaggregated": False}}],
                       "spec": {"version": 2, "widgetType": "counter", "encodings": enc,
                                "frame": {"title": titulo, "showTitle": True}}},
            "position": {"x": x, "y": y, "width": 3, "height": 3}}


def barras(nombre, titulo, dataset, dim, medida, expr, x, y, w=6, h=6,
           color=None, horizontal=False, fmt=None):
    campos = [{"name": dim, "expression": f"`{dim}`"}, {"name": medida, "expression": expr}]
    eje_cat = {"fieldName": dim, "scale": {"type": "categorical"}, "displayName": dim}
    eje_num = {"fieldName": medida, "scale": {"type": "quantitative"}, "displayName": medida}
    if fmt:
        eje_num["format"] = fmt
    enc = {"x": eje_num, "y": eje_cat} if horizontal else {"x": eje_cat, "y": eje_num}
    if color:
        campos.append({"name": color, "expression": f"`{color}`"})
        enc["color"] = {"fieldName": color, "scale": {"type": "categorical", "mappings": ESTADOS},
                        "displayName": color}
    return {"widget": {"name": nombre,
                       "queries": [{"name": "main_query", "query": {
                           "datasetName": dataset, "fields": campos, "disaggregated": False}}],
                       "spec": {"version": 3, "widgetType": "bar", "encodings": enc,
                                "frame": {"title": titulo, "showTitle": True}}},
            "position": {"x": x, "y": y, "width": w, "height": h}}


def linea(nombre, titulo, dataset, x, y, w=6, h=6):
    campos = [{"name": "fecha", "expression": "`fecha`"},
              {"name": "sum(ventas)", "expression": "SUM(`ventas`)"}]
    enc = {"x": {"fieldName": "fecha", "scale": {"type": "temporal"}, "displayName": "Fecha"},
           "y": {"fieldName": "sum(ventas)", "scale": {"type": "quantitative"}, "displayName": "Ventas",
                 "format": {"type": "number-currency", "currencyCode": "USD",
                            "decimalPlaces": {"type": "max", "places": 0}}}}
    return {"widget": {"name": nombre,
                       "queries": [{"name": "main_query", "query": {
                           "datasetName": dataset, "fields": campos, "disaggregated": False}}],
                       "spec": {"version": 3, "widgetType": "line", "encodings": enc,
                                "frame": {"title": titulo, "showTitle": True}}},
            "position": {"x": x, "y": y, "width": w, "height": h}}


def tabla(nombre, titulo, dataset, columnas, x, y, w=12, h=7):
    campos = [{"name": c, "expression": f"`{c}`"} for c, _ in columnas]
    cols = [{"fieldName": c, "displayName": d} for c, d in columnas]
    return {"widget": {"name": nombre,
                       "queries": [{"name": "main_query", "query": {
                           "datasetName": dataset, "fields": campos, "disaggregated": True}}],
                       "spec": {"version": 2, "widgetType": "table", "encodings": {"columns": cols},
                                "frame": {"title": titulo, "showTitle": True}}},
            "position": {"x": x, "y": y, "width": w, "height": h}}


PCT = {"type": "number-percent", "decimalPlaces": {"type": "max", "places": 1}}
ENTERO = {"type": "number-plain", "decimalPlaces": {"type": "max", "places": 0}}

pagina_agente = [
    texto("titulo", ["# Andes · Agente de incidentes\n", "\n",
                     "Qué investigó el agente, qué propuso, cuánto acierta en las evaluaciones y qué "
                     "espera **tu aprobación**. Ninguna acción se aplica sin un humano."], 0, 0, 12, 2),
    contador("kpi_pendientes", "Propuestas esperando aprobación", "ds_propuestas",
             "sum(pendiente)", "SUM(`pendiente`)", 0, 2),
    contador("kpi_investigaciones", "Investigaciones", "ds_agente",
             "count(audit_id)", "COUNT(`audit_id`)", 3, 2, periodo="started_at"),
    contador("kpi_tokens", "Tokens promedio por investigación", "ds_agente",
             "avg(tokens)", "AVG(`tokens`)", 6, 2, fmt=ENTERO),
    contador("kpi_reconciliacion", "Reconciliaciones con diferencia", "ds_reconciliacion",
             "sum(no_ok)", "SUM(`no_ok`)", 9, 2),
    barras("eval_por_sistema", "Acierto promedio por versión del agente (evaluaciones)", "ds_eval",
           "sistema", "avg(acierto_promedio)", "AVG(`acierto_promedio`)", 0, 5, horizontal=True, fmt=PCT),
    barras("propuestas_por_causa", "Propuestas por causa y estado", "ds_propuestas",
           "causa", "count(proposal_id)", "COUNT(`proposal_id`)", 6, 5, color="estado", horizontal=True),
    tabla("tabla_propuestas", "Propuestas (las pendientes se aprueban en la App)", "ds_propuestas",
          [("created_at", "Creada"), ("batch_id", "Lote"), ("causa", "Causa"), ("accion", "Acción"),
           ("riesgo", "Riesgo"), ("confianza", "Confianza"), ("estado", "Estado"),
           ("reviewed_by", "Revisó"), ("review_comment", "Comentario")], 0, 11),
    tabla("tabla_eval", "Evaluaciones: rango medido por versión", "ds_eval",
          [("sistema", "Versión"), ("corridas", "Corridas"), ("acierto_promedio", "Promedio"),
           ("acierto_minimo", "Mínimo"), ("acierto_maximo", "Máximo"),
           ("primera_corrida", "Primera corrida")], 0, 18, h=6),
]

pagina_datos = [
    texto("titulo_datos", ["# Andes · Salud de los datos\n", "\n",
                           "Ingestas desde la base y la API, reconciliación fuente-lago, corridas del "
                           "pipeline CSV y las ventas que salen del pipeline declarativo."], 0, 0, 12, 2),
    linea("ventas_diarias", "Ventas diarias (ldp_gold_ventas_diarias)", "ds_ventas", 0, 2),
    barras("ingestas_por_fuente", "Ingestas por fuente y estado", "ds_ingesta",
           "fuente", "count(batch_id)", "COUNT(`batch_id`)", 6, 2, color="estado"),
    barras("pipeline_por_tarea", "Pipeline CSV: corridas por tarea y estado", "ds_pipeline",
           "tarea", "count(batch_id)", "COUNT(`batch_id`)", 0, 8, color="estado"),
    tabla("tabla_reconciliacion", "Reconciliación fuente vs lago", "ds_reconciliacion",
          [("verificado_en", "Verificado"), ("batch_id", "Lote"), ("total_fuente", "Fuente"),
           ("total_lago", "Lago"), ("diferencia", "Diferencia"), ("estado", "Estado")], 6, 8, w=6, h=6),
    tabla("tabla_ingestas", "Ingestas (más recientes primero)", "ds_ingesta",
          [("registrado_en", "Registrada"), ("batch_id", "Lote"), ("fuente", "Fuente"),
           ("estado", "Estado"), ("filas", "Filas"), ("reintentos", "Reintentos"),
           ("codigos_http", "Códigos HTTP")], 0, 14, h=6),
]

dashboard = {
    "datasets": [ds(n) for n in DS],
    "pages": [
        {"name": "agente", "displayName": "Agente", "pageType": "PAGE_TYPE_CANVAS",
         "layoutVersion": "GRID_V1", "layout": pagina_agente},
        {"name": "datos", "displayName": "Datos", "pageType": "PAGE_TYPE_CANVAS",
         "layoutVersion": "GRID_V1", "layout": pagina_datos},
    ],
    "uiSettings": {"theme": {
        "canvasBackgroundColor": {"light": "#FCFCFC", "dark": "#1F272D"},
        "widgetBackgroundColor": {"light": "#FFFFFF", "dark": "#11171C"},
        "widgetBorderColor": {"light": "#FFFFFF", "dark": "#11171C"},
        "fontColor": {"light": "#11171C", "dark": "#E8ECF0"},
        "selectionColor": {"light": "#2272B4", "dark": "#8ACAFF"},
        "visualizationColors": ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442"],
        "widgetHeaderAlignment": "LEFT"}},
}

# Chequeo del contrato de widgets: cada fieldName tiene que existir en query.fields.
for p in dashboard["pages"]:
    for item in p["layout"]:
        w = item["widget"]
        if "spec" not in w:
            continue
        nombres = {f["name"] for f in w["queries"][0]["query"]["fields"]}
        enc = w["spec"]["encodings"]
        usados = [c["fieldName"] for c in enc.get("columns", [])]
        usados += [v["fieldName"] for k, v in enc.items() if isinstance(v, dict) and "fieldName" in v]
        faltan = set(usados) - nombres
        assert not faltan, (w["name"], faltan)

destino = Path(__file__).resolve().parent.parent / "dashboards" / "andes_operacion.lvdash.json"
destino.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("escrito", destino.name, "widgets:", sum(len(p["layout"]) for p in dashboard["pages"]))
```

**`resources/andes_dashboard.dashboard.yml`** (11 líneas)

```yaml
# Fase 23a: dashboard AI/BI de operación del agente.
# El JSON lo genera tools/build_dashboard.py. Las consultas no llevan catálogo ni
# esquema: dataset_catalog / dataset_schema los completan según el target (dev/prod).
resources:
  dashboards:
    andes_operacion:
      display_name: "Andes · Operación del agente"
      file_path: ../dashboards/andes_operacion.lvdash.json
      warehouse_id: ${var.warehouse_id}
      dataset_catalog: ${var.catalog}
      dataset_schema: ${var.schema}
```

**Cómo regenerarlo y desplegarlo:**

```bash
python3 tools/build_dashboard.py
```

```bash
databricks bundle deploy
```

### 🧪 Qué hice antes de desplegar
- Probé **las 7 consultas** contra el warehouse: todas `SUCCEEDED` y con datos (26 propuestas, 26 auditorías, 9 sistemas evaluados, 20 ingestas, 7 reconciliaciones, 120 filas de ventas, 102 corridas del pipeline CSV).
- Las consultas usan nombres de tabla **sin** catálogo ni esquema. El bundle los completa con `dataset_catalog` y `dataset_schema`, y así el mismo dashboard sirve en prod.

### Resultado real
- `Created dashboards.andes_operacion`.
- Verifiqué con `lakeview get`:
  - estado `ACTIVE`;
  - 7 datasets, todos con catálogo `workspace` y esquema `andes_incident_test`;
  - páginas con 9 y 6 widgets;
  - versión publicada.

### REQUIERE UI — miralo
1. Databricks → **Dashboards** → `[dev tu_usuario] Andes · Operación del agente`.
2. Página **Agente**: 4 números arriba (propuestas pendientes, investigaciones, tokens promedio, reconciliaciones con diferencia), el acierto por versión y las propuestas por causa.
3. Página **Datos**: ventas diarias, ingestas, pipeline CSV, reconciliación.
4. Contame si algún widget dice "error" o aparece vacío.

**✅ Resultado (Nahuel, 19-12), dashboard de dev:** los 15 widgets con datos.
- Página **Agente**: 26 propuestas pendientes, 7 investigaciones, 7001 tokens promedio y 7 reconciliaciones con diferencia. Las 10 versiones evaluadas tienen su barra; por ejemplo, `v3_promptv1_rbv1` 0,78 y `v3_promptv2_rbv2` ≈ 0,93, que coinciden con 22.4.
- Página **Datos**: ventas, ingestas (customers y orders con `SUCCESS`, `SOURCE_DOWN` e `INCOMPLETE`), pipeline CSV y reconciliación (EXTRA +3 en los lotes recientes).

**⚠️ En el dashboard de prod** ("Andes · Operación del agente", sin prefijo), la página Agente muestra "No hay datos", y eso es correcto: prod no tiene propuestas todavía. Pero los dos widgets de evaluaciones dicen **"No se puede renderizar la visualización"**. Causa: las evaluaciones se corren solo en dev, y en prod no existe la tabla `ops_eval_results`. **Arreglado (19-12):** ver 22.7, "Lo que encontró Nahuel".

## 23.2 Genie: preguntarle a los datos en castellano

**Para quién:** alguien que tiene una pregunta puntual ("¿qué tienda vendió más?") y no sabe SQL.

> **🤔 Qué hace bien a un espacio Genie.** Genie escribe SQL a partir de tu pregunta. Acierta más si le das:
> - **pocas tablas y relevantes** (7 acá, no las 25 del esquema);
> - **descripciones y sinónimos** de las columnas que confunden ("tienda" = `store_id`);
> - **instrucciones** con las definiciones del negocio ("pendiente" = `PENDING_APPROVAL`; la versión vigente de un cliente tiene `__END_AT IS NULL`);
> - **ejemplos** de pregunta → SQL correcto.

**`tools/genie_espacio.py`** (162 líneas)

```python
"""Fase 23b: crea (o actualiza) el espacio Genie y lo prueba con 5 preguntas.

Uso:
  python3 tools/genie_espacio.py crear     # crea o actualiza el espacio
  python3 tools/genie_espacio.py probar    # hace las 5 preguntas y compara

Por qué un script y no clics: el espacio queda versionado en el repo (podés
recrearlo igual en otro workspace) y la prueba queda medida, no "a ojo".
Lee DATABRICKS_HOST / DATABRICKS_TOKEN del entorno (WorkspaceClient), nunca
los imprime. El id del espacio se guarda en genie/.space_id (ignorado por git).
"""
import json
import os
import sys
import time
import hashlib
from pathlib import Path

from databricks.sdk import WorkspaceClient

RAIZ = Path(__file__).resolve().parent.parent
ID_FILE = RAIZ / "genie" / ".space_id"
CATALOG = os.environ.get("ANDES_CATALOG", "workspace")
SCHEMA = os.environ.get("ANDES_SCHEMA", "andes_incident_test")
TITULO = "Andes · Preguntale a los datos del agente"

TABLAS = {
    "ops_incident_proposals": [
        ("status", "Estado de la propuesta: PENDING_APPROVAL (espera humano), APPLIED, REJECTED, ACKNOWLEDGED.",
         ["estado", "pendiente", "aprobada"]),
        ("root_cause", "Causa raíz que diagnosticó el agente.", ["causa", "diagnóstico"]),
        ("action", "Acción que propuso el agente.", ["acción", "remedio"]),
    ],
    "ops_agent_audit": [
        ("prompt_tokens", "Tokens de entrada del modelo en esa investigación.", []),
        ("completion_tokens", "Tokens de salida del modelo en esa investigación.", []),
    ],
    "ops_eval_results": [
        ("metric", "Métrica de evaluación. El acierto principal es 'acierto' (v3), 'ambas' (v2) o 'action_correct' (v1).", ["métrica"]),
        ("system", "Versión del agente evaluada.", ["versión", "sistema"]),
    ],
    "ops_ingestion_runs": [
        ("estado", "Resultado de la ingesta: SUCCESS, SOURCE_DOWN, INCOMPLETE.", ["estado"]),
        ("fuente", "Origen: orders (Postgres/API) o customers.", ["fuente", "origen"]),
    ],
    "ops_reconciliation": [
        ("estado", "OK si fuente y lago coinciden; EXTRA_EN_LAGO o FALTA_EN_LAGO si no.", ["estado"]),
        ("diferencia", "total_lago - total_fuente.", ["diferencia"]),
    ],
    "ldp_gold_ventas_diarias": [
        ("store_id", "Tienda (S01..S08).", ["tienda", "local", "sucursal"]),
        ("ventas", "Importe vendido en el día (pedidos no borrados).", ["ventas", "facturación", "importe"]),
    ],
    "ldp_dim_customers": [
        ("__START_AT", "Desde cuándo vale esta versión del cliente (SCD2).", ["desde"]),
        ("__END_AT", "Hasta cuándo valió; NULL = versión vigente.", ["hasta", "vigente"]),
        ("city", "Ciudad del cliente en esa versión.", ["ciudad"]),
    ],
}

INSTRUCCIONES = [
    "Datos sintéticos de Andes Retail. Respondé en español.",
    "Propuestas del agente: ops_incident_proposals. 'Pendiente' = status = 'PENDING_APPROVAL'.",
    "Consumo del agente: ops_agent_audit; tokens totales = prompt_tokens + completion_tokens.",
    "Acierto de evaluaciones: ops_eval_results con metric IN ('acierto','ambas','action_correct'); value va de 0 a 1.",
    "Reconciliación: ops_reconciliation; un lote 'con diferencia' es estado <> 'OK'.",
    "Ventas: ldp_gold_ventas_diarias (una fila por fecha y tienda).",
    "Historia de clientes: ldp_dim_customers es SCD2; la versión vigente tiene __END_AT IS NULL; para la historia ordená por __START_AT.",
]

EJEMPLOS = [
    ("¿Cuántas propuestas esperan aprobación?",
     f"SELECT count(*) AS pendientes FROM {CATALOG}.{SCHEMA}.ops_incident_proposals WHERE status = 'PENDING_APPROVAL'"),
    ("¿Cuál es la ciudad actual de cada cliente?",
     f"SELECT customer_id, city FROM {CATALOG}.{SCHEMA}.ldp_dim_customers WHERE __END_AT IS NULL"),
]

MUESTRA = [
    "¿Cuántas propuestas esperan aprobación?",
    "¿Qué tienda vendió más?",
    "¿Qué lotes tienen diferencia en la reconciliación?",
]

# Preguntas de prueba con la respuesta correcta calculada a mano por SQL (Fase 23b).
PRUEBAS = [
    ("¿Cuántas propuestas están pendientes de aprobación?", "21"),
    ("¿Qué tienda vendió más en total y cuánto?", "S03 39180.91"),
    ("¿Cuántos tokens consumió el agente en total?", "156267"),
    ("¿Qué lotes tienen diferencia en la reconciliación?", "J-930124569252776, S-20261218-03, INC-006"),
    ("¿En qué ciudades vivió el cliente C00078, en orden?", "La Plata → Córdoba → Salta"),
]


def _id(texto):
    # Ids estables (32 hex) derivados del texto: re-crear da el mismo JSON.
    return hashlib.md5(texto.encode()).hexdigest()


def espacio():
    tablas = []
    for t, cols in sorted(TABLAS.items()):
        cc = [{"column_name": c, "description": [d], **({"synonyms": s} if s else {})} for c, d, s in cols]
        tablas.append({"identifier": f"{CATALOG}.{SCHEMA}.{t}",
                       "column_configs": sorted(cc, key=lambda x: x["column_name"])})
    tablas.sort(key=lambda x: x["identifier"])
    return {
        "version": 2,
        "config": {"sample_questions": sorted(
            [{"id": _id("m" + q), "question": [q]} for q in MUESTRA], key=lambda x: x["id"])},
        "data_sources": {"tables": tablas},
        "instructions": {
            "text_instructions": [{"id": _id("instr"), "content": [l + "\n" for l in INSTRUCCIONES]}],
            "example_question_sqls": sorted(
                [{"id": _id("e" + q), "question": [q], "sql": [s]} for q, s in EJEMPLOS],
                key=lambda x: x["id"]),
        },
    }


def crear(w):
    wh = next(x for x in w.warehouses.list() if x.name == "Serverless Starter Warehouse").id
    carpeta = f"/Workspace/Users/{w.current_user.me().user_name}/andes-incident-agent-test/genie"
    w.workspace.mkdirs(carpeta)
    ser = json.dumps(espacio(), ensure_ascii=False)
    (RAIZ / "genie" / "andes_genie.serialized.json").write_text(
        json.dumps(espacio(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if ID_FILE.exists():
        sid = ID_FILE.read_text().strip()
        w.genie.update_space(sid, serialized_space=ser, title=TITULO)
        print("actualizado")
    else:
        sp = w.genie.create_space(warehouse_id=wh, serialized_space=ser, title=TITULO,
                                  description="Preguntas en lenguaje natural sobre el agente de incidentes (Fase 23b).",
                                  parent_path=carpeta)
        ID_FILE.write_text(sp.space_id)
        print("creado")


def probar(w):
    sid = ID_FILE.read_text().strip()
    salida = []
    for pregunta, esperado in PRUEBAS:
        t0 = time.time()
        msg = w.genie.start_conversation_and_wait(sid, pregunta)
        sql, texto, filas = None, None, None
        for a in msg.attachments or []:
            if a.query:
                sql = a.query.query
                r = w.genie.get_message_attachment_query_result(sid, msg.conversation_id, msg.id, a.attachment_id)
                filas = (r.statement_response.result.data_array or [])[:10] if r.statement_response.result else []
            if a.text:
                texto = a.text.content
        salida.append({"pregunta": pregunta, "esperado": esperado, "estado": str(msg.status),
                       "segundos": round(time.time() - t0, 1), "sql": sql, "filas": filas, "texto": texto})
        print(json.dumps(salida[-1], ensure_ascii=False))
    (RAIZ / "genie" / "ultima_prueba.json").write_text(json.dumps(salida, ensure_ascii=False, indent=2) + "\n",
                                                        encoding="utf-8")


if __name__ == "__main__":
    w = WorkspaceClient()
    {"crear": crear, "probar": probar}[sys.argv[1]](w)
```

```bash
python3 tools/genie_espacio.py crear
```

```bash
python3 tools/genie_espacio.py probar
```

La definición completa queda en `genie/andes_genie.serialized.json` (para recrearla igual en otro workspace) y el resultado de la prueba, en `genie/ultima_prueba.json`.

### Resultado real: 5 preguntas, una corrida cada una

Antes de preguntar, calculé las respuestas correctas con SQL escrito por mí.

| Pregunta | Respuesta correcta | Genie | Tiempo |
|---|---|---|---|
| ¿Cuántas propuestas están pendientes de aprobación? | 21 | **21** ✔ | 14,0 s |
| ¿Qué tienda vendió más en total y cuánto? | S03, 39.180,91 | **S03, 39.180,91** ✔ | 18,9 s |
| ¿Cuántos tokens consumió el agente en total? | 156.267 | **156.267** ✔ | 13,2 s |
| ¿Qué lotes tienen diferencia en la reconciliación? | J-930124569252776, S-20261218-03, INC-006 | **los 3** ✔ | 12,5 s |
| ¿En qué ciudades vivió el cliente C00078, en orden? | La Plata → Córdoba → Salta | **La Plata, Córdoba, Salta** ✔ | 13,6 s |

> **🧪 Honestidad sobre el 5/5:**
> - La pregunta 1 se parece mucho a uno de los **ejemplos** que le di, así que esa "se la sabía": usó el SQL del ejemplo tal cual.
> - Las otras 4 las resolvió sola. En la 5 usó bien la historia SCD2: ordenó por `__START_AT`.
> - Es **una** corrida por pregunta. Genie también es un modelo de lenguaje, así que no prometo 100 %.

### REQUIERE UI — probalo vos
1. Databricks → **Genie** → `Andes · Preguntale a los datos del agente`.
2. Hacele una pregunta que **no** esté en la tabla, por ejemplo "¿qué causa raíz aparece más en las propuestas?".
   - Ojo: hay **empate** entre 5 causas con 4 cada una. Fijate si Genie lo dice o elige una sola.
3. Contame qué respondió.

**✅ Resultado (Nahuel, 19-12):** preguntas libres en castellano, todas respondidas con datos reales.
- "¿Qué datos tenés?": nombró las propuestas, la auditoría, las evaluaciones, la reconciliación, las ventas, los clientes y las ingestas.
- "¿Sabés de la empresa?": dijo que solo tiene los datos sintéticos de Andes Retail, sin contexto externo. Es lo correcto: no inventó.
- "¿Qué fuentes externas hay?": `orders` y `customers`.
- "Historial de ejecuciones": 24 ingestas, con una tabla y un gráfico armados solo.

No se probó la pregunta del empate. Un detalle: a `ops_ingestion_runs` la llama "ejecuciones de pipeline". Se mejora agregando esa aclaración en las instrucciones del espacio.

## 23.3 La App de aprobaciones

**Para quién:** la persona que aprueba o rechaza lo que propone el agente. Hasta ahora eso se hacía editando una celda del notebook `07b`.

> **🤔 Decisiones de diseño.**
>
> | Decisión | Opciones | Elegí | Por qué |
> |---|---|---|---|
> | Framework | Streamlit, Dash, FastAPI + HTML, AppKit (Node) | **Streamlit** | Todo en Python, como el resto del proyecto. Para una pantalla de formulario + tablas es lo más corto. FastAPI sería mejor para una API |
> | Con qué identidad lee y escribe | La de la App (service principal) o la del usuario ("on behalf of") | **La del usuario** (`user_api_scopes: [sql]`) | En `reviewed_by` queda **el correo real** de quien aprobó, y la App no puede ver ni tocar nada que esa persona no pueda. En una aprobación, saber **quién** fue es la mitad del valor |
> | Quién ejecuta lo aprobado | La App o un job | **Un job aparte** (`andes-aplicar-aprobadas`) | Separar quién **decide** de quién **ejecuta**. La identidad de la App solo puede **correr ese job**: no tiene permisos sobre los datos |
> | Dónde están las reglas | En la App o en un módulo | **`app/aprobaciones.py`**, puro y con tests | La App y el job usan **el mismo archivo**. Lo que la App le dice al revisor ("si aprobás, va a pasar X") es exactamente lo que hace el job |

### Las reglas (puras, con tests)

**`app/aprobaciones.py`** (57 líneas)

```python
"""Reglas de la aprobación humana (Fase 23c). Python puro: se prueba con pytest.

La App solo DECIDE (aprobar o rechazar, con nombre y motivo). La EJECUCIÓN la hace
un job aparte (23_tarea_aplicar). Separar "quién decide" de "quién ejecuta" es la
misma idea que en un banco: el que firma no es el que mueve la plata.
"""

PENDIENTE = "PENDING_APPROVAL"
DECISIONES = ("APPROVED", "REJECTED")
MIN_COMENTARIO = 10

# Qué hace el job con cada acción aprobada.
REHACER_CSV = {"QUARANTINE_BAD_ROWS", "DEDUPLICATE_BATCH"}        # reprocesa silver/gold del lote
MARCAR_BORRADOS = {"RECONCILE_DELETES"}                           # marca is_deleted (no borra), con freno
# El resto (reenvío de la fuente, rotar credenciales, escalar...) lo hace una persona:
# el job solo deja constancia (ACKNOWLEDGED) y no toca datos.


def validar_decision(estado_actual, decision, revisor, comentario):
    """Devuelve la lista de problemas (vacía = se puede guardar)."""
    problemas = []
    if estado_actual != PENDIENTE:
        problemas.append(f"la propuesta ya no está pendiente (está {estado_actual})")
    if decision not in DECISIONES:
        problemas.append(f"decisión inválida: {decision}")
    if not revisor or "@" not in revisor:
        problemas.append("no se sabe quién revisa: la App necesita la identidad del usuario")
    if len((comentario or "").strip()) < MIN_COMENTARIO:
        problemas.append(f"el comentario tiene que explicar el motivo (mínimo {MIN_COMENTARIO} caracteres)")
    return problemas


def que_hara_el_job(accion):
    """Texto para mostrarle al revisor ANTES de aprobar: qué va a pasar si dice que sí."""
    if accion in REHACER_CSV:
        return "rehacer", "El job reprocesa silver y gold de este lote (cuarentena o deduplicado)."
    if accion in MARCAR_BORRADOS:
        return "marcar", ("El job compara con la fuente y marca is_deleted en el lago (no borra). "
                          "Si hubiera que marcar más del 5 % de la tabla, se frena solo.")
    return "humano", "Acción humana: el job no toca datos, solo deja la propuesta como ACKNOWLEDGED."


def estado_final(accion, resultado_ok):
    """Estado que el job escribe después de ejecutar una propuesta aprobada."""
    tipo, _ = que_hara_el_job(accion)
    if tipo == "humano":
        return "ACKNOWLEDGED"
    return "APPLIED" if resultado_ok else "APPLY_FAILED"


# UPDATE con parámetros (nunca concatenar texto del usuario en el SQL).
# "AND status = PENDING" evita que dos revisores pisen la misma propuesta.
SQL_REVISAR = (
    "UPDATE {tabla} SET status = :decision, reviewed_by = :revisor, "
    "reviewed_at = current_timestamp(), review_comment = :comentario "
    "WHERE proposal_id = :pid AND status = 'PENDING_APPROVAL'"
)
```

**`tests/test_aprobaciones.py`** (46 líneas)

```python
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
```

### La App

**`app/app.py`** (103 líneas)

```python
"""App de aprobaciones (Fase 23c): el humano del "humano en el circuito".

- Lee y escribe las propuestas CON LA IDENTIDAD DE QUIEN ABRE LA APP (autorización
  de usuario, "on behalf of"): en reviewed_by queda tu correo real, y la App no
  puede ver ni tocar nada que vos no puedas.
- Para "Aplicar aprobadas" dispara un job; eso lo hace la identidad propia de la App,
  que solo tiene permiso de CORRER ese job (nada más).
"""
import os

import pandas as pd
import streamlit as st
from databricks import sql
from databricks.sdk import WorkspaceClient
from databricks.sdk.core import Config

from aprobaciones import SQL_REVISAR, que_hara_el_job, validar_decision

st.set_page_config(page_title="Andes · Aprobaciones", layout="wide")

TABLA = os.environ["ANDES_TABLA_PROPUESTAS"]          # catalogo.esquema.ops_incident_proposals
WAREHOUSE = os.environ["DATABRICKS_WAREHOUSE_ID"]
JOB_APLICAR = os.environ.get("ANDES_JOB_APLICAR")
cfg = Config()

headers = st.context.headers
token_usuario = headers.get("x-forwarded-access-token")
revisor = headers.get("x-forwarded-email") or ""


def consulta(q, params=None):
    """Ejecuta SQL con el token DEL USUARIO (no el de la App)."""
    with sql.connect(server_hostname=cfg.host, http_path=f"/sql/1.0/warehouses/{WAREHOUSE}",
                     access_token=token_usuario) as conn, conn.cursor() as cur:
        cur.execute(q, params or {})
        if cur.description:
            cols = [c[0] for c in cur.description]
            return pd.DataFrame(cur.fetchall(), columns=cols)
        return None


st.title("Andes · Propuestas del agente")
st.caption("El agente propone; vos decidís. Nada se aplica sin una aprobación con nombre y motivo.")

if not token_usuario:
    st.error("La App no recibió tu identidad. Revisá que tenga habilitado el scope 'sql' "
             "(autorización de usuario) y volvé a abrirla.")
    st.stop()

pendientes = consulta(
    f"SELECT proposal_id, batch_id, root_cause, action, risk, confidence, evidence, status, created_at "
    f"FROM {TABLA} WHERE status = 'PENDING_APPROVAL' ORDER BY created_at DESC")

col1, col2 = st.columns([3, 1])
col1.metric("Esperando tu decisión", len(pendientes))
col2.write(f"Revisás como **{revisor or 'desconocido'}**")

if pendientes.empty:
    st.success("No hay propuestas pendientes.")
else:
    opciones = {f"{r.batch_id} · {r.root_cause} → {r.action} ({r.proposal_id})": r
                for r in pendientes.itertuples()}
    elegida = st.selectbox("Propuesta", list(opciones))
    p = opciones[elegida]

    c1, c2, c3 = st.columns(3)
    c1.metric("Causa", p.root_cause)
    c2.metric("Confianza", f"{p.confidence:.0%}")
    c3.metric("Riesgo", p.risk)
    st.markdown("**Evidencia que citó el agente**")
    st.info(p.evidence)
    tipo, explicacion = que_hara_el_job(p.action)
    st.markdown(f"**Si aprobás `{p.action}`:** {explicacion}")

    with st.form("decision"):
        decision = st.radio("Decisión", ["APPROVED", "REJECTED"], horizontal=True,
                            format_func={"APPROVED": "Aprobar", "REJECTED": "Rechazar"}.get)
        comentario = st.text_area("Motivo (qué verificaste)", placeholder="Ej.: miré dup_rate y bronze, son duplicados reales")
        if st.form_submit_button("Guardar decisión"):
            problemas = validar_decision(p.status, decision, revisor, comentario)
            if problemas:
                for x in problemas:
                    st.error(x)
            else:
                consulta(SQL_REVISAR.format(tabla=TABLA),
                         {"decision": decision, "revisor": revisor, "comentario": comentario.strip(),
                          "pid": p.proposal_id})
                st.success(f"Guardado: {p.proposal_id} → {decision}")
                st.rerun()

st.divider()
st.subheader("Aplicar lo aprobado")
aprobadas = consulta(f"SELECT proposal_id, batch_id, action, reviewed_by, reviewed_at FROM {TABLA} "
                     f"WHERE status = 'APPROVED' ORDER BY reviewed_at")
st.dataframe(aprobadas, use_container_width=True, hide_index=True)
if JOB_APLICAR and not aprobadas.empty and st.button("Aplicar aprobadas ahora (corre el job)"):
    run = WorkspaceClient().jobs.run_now(job_id=int(JOB_APLICAR))   # identidad de la App: solo puede correr ESTE job
    st.success(f"Job lanzado (run {run.run_id}). Los estados pasan a APPLIED / ACKNOWLEDGED cuando termine.")

st.subheader("Últimas decisiones")
st.dataframe(consulta(f"SELECT batch_id, action, status, reviewed_by, reviewed_at, review_comment FROM {TABLA} "
                      f"WHERE reviewed_at IS NOT NULL ORDER BY reviewed_at DESC LIMIT 20"),
             use_container_width=True, hide_index=True)
```

**`app/requirements.txt`** (4 líneas)

```text
streamlit>=1.38
databricks-sql-connector>=3.4
databricks-sdk>=0.40
pandas
```

**`resources/andes_app.app.yml`** (29 líneas)

```yaml
# Fase 23c: App de aprobaciones (Streamlit).
# - user_api_scopes [sql]: la App consulta y escribe COMO el usuario que la abre (queda su correo).
# - resources: lo ÚNICO que puede usar la identidad propia de la App: el warehouse y correr el job de aplicar.
resources:
  apps:
    andes_aprobaciones:
      name: ${var.app_name}
      description: Aprobar o rechazar las propuestas del agente de incidentes.
      source_code_path: ../app
      user_api_scopes:
        - sql
      config:
        command: ["streamlit", "run", "app.py"]
        env:
          - name: ANDES_TABLA_PROPUESTAS
            value: ${var.catalog}.${var.schema}.ops_incident_proposals
          - name: DATABRICKS_WAREHOUSE_ID
            value_from: sql-warehouse
          - name: ANDES_JOB_APLICAR
            value_from: job-aplicar
      resources:
        - name: sql-warehouse
          sql_warehouse:
            id: ${var.warehouse_id}
            permission: CAN_USE
        - name: job-aplicar
          job:
            id: ${resources.jobs.andes_aplicar.id}
            permission: CAN_MANAGE_RUN
```

> **🤔 El nombre de la App.** Los nombres de Apps son **únicos en todo el workspace** y de máximo 30 caracteres (minúsculas, números y guiones). Por eso, en dev el nombre es `andes-aprob-<tu usuario>` (variable `app_name` en `databricks.yml`) y en prod, `andes-aprobaciones`. Verifiqué que el nombre resuelto tenga 24 caracteres y el formato correcto.

### Investigar un lote puntual

Para investigar **un** lote con la versión adoptada (por ejemplo, el del borrado físico):

**`notebooks/23b_investigar_lote.py`** (26 líneas)

```python
# Databricks notebook source
# Fase 23: investigar UN lote puntual con la versión adoptada del agente (prompt v2 + runbooks v2).
# NO es dry_run: deja la propuesta PENDING_APPROVAL para que un humano la decida en la App.
dbutils.widgets.text("batch_id", "")
dbutils.widgets.text("schema", "andes_incident_test")
dbutils.widgets.text("prompt_version", "2")

# COMMAND ----------

# MAGIC %run ./22_agente_v3

# COMMAND ----------

import json

LOTE = dbutils.widgets.get("batch_id").strip()
assert LOTE, "Completá el widget batch_id"
version = int(dbutils.widgets.get("prompt_version"))     # solo cargar: registrar lo hace 22b
usar_prompt(version)
usar_runbooks("v2")
o = investigate(LOTE)
salida = {k: o[k] for k in ("batch_id", "root_cause", "action", "outcome", "proposal_id", "evidence",
                            "prompt_tokens", "completion_tokens", "nombres_rotos")}
salida["prompt_version"] = version
print(salida)
dbutils.notebook.exit(json.dumps(salida, default=str, ensure_ascii=False))
```

```bash
PARAMS='{"batch_id":"S-20261218-03"}' python3 tools/run_bundle_notebook.py 23b_investigar_lote
```

**Resultado real (93 s, 13.505 tokens):** `hard_delete / RECONCILE_DELETES`, propuesta `f0c8d7b6` en `PENDING_APPROVAL`.

### El job que ejecuta lo aprobado

**`notebooks/23_tarea_aplicar.py`** (50 líneas)

```python
# Databricks notebook source
# Fase 23c: ejecuta las propuestas que un HUMANO aprobó en la App (status = APPROVED).
# La App decide; este job ejecuta. Las reglas (qué hace cada acción) están en app/aprobaciones.py,
# el MISMO archivo que usa la App para explicarle al revisor qué va a pasar.
dbutils.widgets.text("schema", "andes_incident_test")

# COMMAND ----------

# MAGIC %run ./17_v3_base

# COMMAND ----------

# MAGIC %run ./03_pipeline

# COMMAND ----------

import json

if f"{RAIZ}/app" not in sys.path:
    sys.path.insert(0, f"{RAIZ}/app")
from aprobaciones import estado_final, que_hara_el_job

aprobadas = spark.sql("SELECT proposal_id, batch_id, action FROM ops_incident_proposals "
                      "WHERE status = 'APPROVED' ORDER BY reviewed_at").collect()
print(len(aprobadas), "propuestas aprobadas para aplicar")

resultados = []
for p in aprobadas:
    tipo, _ = que_hara_el_job(p.action)
    detalle = None
    try:
        if tipo == "rehacer":
            ok = bool(build_silver(p.batch_id, force=True) and build_gold(p.batch_id))
        elif tipo == "marcar":
            # Lista COMPLETA de la fuente (si sale incompleta, lanza error y no marca nada).
            detalle = marcar_borrados_en_lago(claves_vigentes_fuente())
            ok = "rechazado" not in detalle
            detalle["reconciliacion_despues"] = reconciliar(p.batch_id)
        else:
            ok = True
    except Exception as e:                    # noqa: BLE001 - queremos registrar CUALQUIER falla
        ok, detalle = False, {"error": f"{type(e).__name__}: {e}"[:500]}
    nuevo = estado_final(p.action, ok)
    spark.sql("UPDATE ops_incident_proposals SET status = :s WHERE proposal_id = :p AND status = 'APPROVED'",
              {"s": nuevo, "p": p.proposal_id})
    resultados.append({"proposal_id": p.proposal_id, "batch_id": p.batch_id, "action": p.action,
                       "nuevo_estado": nuevo, "detalle": detalle})
    print(resultados[-1])

dbutils.notebook.exit(json.dumps({"aplicadas": resultados}, default=str))
```

**`resources/andes_aplicar.job.yml`** (21 líneas)

```yaml
# Fase 23c: job que ejecuta lo aprobado en la App. Lo dispara la App (botón) o vos a mano.
resources:
  jobs:
    andes_aplicar:
      name: andes-aplicar-aprobadas
      description: Ejecuta las propuestas con status APPROVED (decididas por un humano en la App).
      max_concurrent_runs: 1
      # Fase 22a: corre como la identidad técnica con permisos mínimos, no como vos.
      run_as:
        service_principal_name: ${var.job_runner}
      # La identidad de la App solo puede CORRER este job (el botón "Aplicar aprobadas").
      permissions:
        - level: CAN_MANAGE_RUN
          service_principal_name: ${resources.apps.andes_aprobaciones.service_principal_client_id}
      parameters:
        - name: schema
          default: ${var.schema}
      tasks:
        - task_key: aplicar
          notebook_task:
            notebook_path: ../notebooks/23_tarea_aplicar.py
```

- `RECONCILE_DELETES` **marca** `is_deleted` (no borra) y tiene un freno: si hubiera que marcar más del 5 % de la tabla, no hace nada (Fase 15). Después vuelve a reconciliar, para que quede registrado si la diferencia se fue.

### Desplegar y arrancar

```bash
databricks bundle deploy
```

```bash
databricks bundle run andes_aprobaciones
```

### 🧪 Qué pasó cuando lo probé
1. **Primer arranque: FALLÓ.** Error: `App environment setup failed: command "streamlit" not found`.
   - **Causa:** la documentación dice que Streamlit viene preinstalado en el entorno de las Apps, pero **cuando hay un `requirements.txt`**, en este runtime **no estaba**.
   - **Arreglo (intento 1 de 3):** agregar `streamlit>=1.38` al `requirements.txt`.
2. **Segundo arranque:** deploy `SUCCEEDED`, App `RUNNING`. Scopes efectivos: `sql` (más dos de solo lectura que Databricks agrega solo: saber quién es el usuario).
3. **Prueba de punta a punta sin la interfaz** (`tools/probar_aprobacion.py`): el mismo camino que usa la App (conector SQL + `aprobaciones.py`), sobre una propuesta **de prueba** `TEST-23C` que creo y después borro.

**`tools/probar_aprobacion.py`** (72 líneas)

```python
"""Fase 23c: prueba de punta a punta de la aprobación, SIN la interfaz.

Usa el MISMO camino que la App: databricks-sql-connector + app/aprobaciones.py, con
tu token (la App usa el token del usuario que la abre: es la misma identidad).
Trabaja sobre una propuesta de PRUEBA (TEST-23C) que crea y al final borra.
"""
import json
import os
import sys
import time
from pathlib import Path

from databricks import sql
from databricks.sdk import WorkspaceClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
from aprobaciones import SQL_REVISAR, validar_decision  # noqa: E402

w = WorkspaceClient()
TABLA = "workspace.andes_incident_test.ops_incident_proposals"
WH = next(x for x in w.warehouses.list() if x.name == "Serverless Starter Warehouse").id
yo = w.current_user.me().user_name
PID = "TEST-23C"
res = {}


def q(cur, texto, params=None):
    cur.execute(texto, params or {})
    return cur.fetchall() if cur.description else None


with sql.connect(server_hostname=w.config.host.replace("https://", ""), http_path=f"/sql/1.0/warehouses/{WH}",
                 access_token=w.config.token) as conn, conn.cursor() as cur:
    q(cur, f"DELETE FROM {TABLA} WHERE proposal_id = :p", {"p": PID})
    q(cur, f"""INSERT INTO {TABLA} (proposal_id, batch_id, root_cause, confidence, evidence, action, risk, status, created_at)
               VALUES (:p, 'TEST-23C', 'late_data', 0.5, 'propuesta de prueba de la Fase 23c', 'ESCALATE_TO_HUMAN',
                       'low', 'PENDING_APPROVAL', current_timestamp())""", {"p": PID})

    # 1) Las reglas frenan decisiones sin motivo o sin identidad.
    res["sin_motivo"] = validar_decision("PENDING_APPROVAL", "APPROVED", yo, "ok")
    res["sin_identidad"] = validar_decision("PENDING_APPROVAL", "APPROVED", "", "motivo suficiente acá")
    # 2) Decisión válida -> UPDATE con parámetros.
    params = {"decision": "APPROVED", "revisor": yo, "comentario": "Prueba 23c: aprobación de punta a punta", "pid": PID}
    assert validar_decision("PENDING_APPROVAL", "APPROVED", yo, params["comentario"]) == []
    res["filas_primera_aprobacion"] = q(cur, SQL_REVISAR.format(tabla=TABLA), params)[0][0]
    # 3) Un segundo revisor llega tarde: el WHERE status = PENDING hace que no pise nada.
    params2 = dict(params, decision="REJECTED", comentario="otro revisor, tarde")
    res["filas_segunda_decision"] = q(cur, SQL_REVISAR.format(tabla=TABLA), params2)[0][0]
    res["estado_tras_revision"] = q(cur, f"SELECT status, reviewed_by = :yo, review_comment FROM {TABLA} WHERE proposal_id = :p",
                                    {"p": PID, "yo": yo})[0]

# 4) El job de aplicar (el que dispara el botón de la App).
# Ojo: desde que existe prod hay DOS jobs con ese nombre. El de dev lleva el prefijo "[dev ...]"
# (modo development del bundle); sin filtrar por él, la primera versión de esta prueba disparó el de prod.
job = next(j for j in w.jobs.list() if j.settings.name.endswith("andes-aplicar-aprobadas")
           and j.settings.name.startswith("[dev "))
t0 = time.time()
run = w.jobs.run_now_and_wait(job.job_id)
res["job_estado"] = str(run.state.result_state)
res["job_segundos"] = round(time.time() - t0)
salida = w.jobs.get_run_output(run.tasks[0].run_id).notebook_output
res["job_salida"] = json.loads(salida.result) if salida and salida.result else None

with sql.connect(server_hostname=w.config.host.replace("https://", ""), http_path=f"/sql/1.0/warehouses/{WH}",
                 access_token=w.config.token) as conn, conn.cursor() as cur:
    res["estado_final"] = q(cur, f"SELECT status FROM {TABLA} WHERE proposal_id = :p", {"p": PID})[0][0]
    res["aprobadas_reales_restantes"] = q(cur, f"SELECT count(*) FROM {TABLA} WHERE status = 'APPROVED'")[0][0]
    q(cur, f"DELETE FROM {TABLA} WHERE proposal_id = :p", {"p": PID})     # limpieza: la fila la creé yo
    res["limpieza_ok"] = q(cur, f"SELECT count(*) FROM {TABLA} WHERE proposal_id = :p", {"p": PID})[0][0] == 0

texto = json.dumps(res, default=str, ensure_ascii=False, indent=1).replace(yo, "<TU_CORREO>")
print(texto)
```

### Resultado real

| Paso | Resultado |
|---|---|
| Aprobar sin motivo ("ok") | Rechazado por la regla: "el comentario tiene que explicar el motivo (mínimo 10 caracteres)" |
| Aprobar sin identidad | Rechazado: "no se sabe quién revisa" |
| Aprobación válida | **1 fila** actualizada → `APPROVED`, `reviewed_by` = tu correo, con el comentario |
| Un segundo revisor rechaza la misma propuesta, tarde | **0 filas**: el `WHERE status = 'PENDING_APPROVAL'` evitó que pisara la decisión |
| Job `andes-aplicar-aprobadas` | **SUCCESS en 61 s**. `ESCALATE_TO_HUMAN` → **`ACKNOWLEDGED`** (acción humana: no tocó datos) |
| Limpieza | `TEST-23C` borrada. Quedan 0 `APPROVED` reales: **las 21 propuestas pendientes las decidís vos** |

### REQUIERE UI — usá la App
1. Databricks → **Compute** → **Apps** → `andes-aprob-<tu usuario>` → abrí la URL.
2. La primera vez te pide **autorizar** que la App use SQL en tu nombre: aceptá. Es el scope `sql` que configuramos.
3. Tenés que ver **"Esperando tu decisión: 24"** y tu correo como revisor.
   - Son las 21 de antes, más 2 del job de 22.4 y 1 de abajo.
4. **Una decisión real que te dejé preparada:** la reconciliación dice **EXTRA_EN_LAGO +3** desde la Fase 16 (el borrado físico del lote `S-20261218-03`).
   - Para que haya algo que aprobar, el agente investigó ese lote **de verdad** (no en modo de prueba) con `23b_investigar_lote`.
   - Propuso **`hard_delete → RECONCILE_DELETES`** (propuesta `f0c8d7b6`), con evidencia "total_fuente 1384, total_lago 1387, diferencia 3".
   - En la App, elegí `S-20261218-03`, verificá la evidencia, aprobala con un motivo y tocá **"Aplicar aprobadas ahora"**.
   - El job va a marcar los 3 pedidos como borrados y a reconciliar de nuevo: el estado debería pasar a **OK**.
5. Contame qué viste y si algo falló. Si pasó a OK, cerramos el último cabo suelto de la v2.

**✅ Resultado (Nahuel, 19-12): la prueba más importante del proyecto, hecha por una persona.**
1. Las Apps estaban **detenidas**, y no las apagué yo. Lo más probable es que Free Edition las apague por inactividad, pero no lo verifiqué: **NO PROBADO**. Nahuel tocó **Iniciar**: "Iniciando" y después, la App abierta.
2. La App mostró "Esperando tu decisión: **26**" y "Revisás como <TU_CORREO>". El autorizado OBO funcionó.
3. **Prueba negativa:** guardar sin motivo → "el comentario tiene que explicar el motivo (mínimo 10 caracteres)". No se guardó nada.
4. **Decisión real:** aprobó `f0c8d7b6` (S-20261218-03, `RECONCILE_DELETES`) con el motivo "Verifiqué que la fuente borró esas 3 filas". La cuenta bajó a **25**, y en "Aplicar lo aprobado" apareció la propuesta con `reviewed_by` = su correo.
5. **"Aplicar aprobadas ahora"** → "Job lanzado (run …)". Lo verifiqué yo por API:
   - el job corrió **como la identidad técnica** (Fase 22a): **SUCCESS en 92 s**;
   - marcó 3 pedidos como borrados (`O000155`, `O000526`, `O000812`);
   - reconciliación después: **OK, fuente 1389 = lago 1389, diferencia 0**;
   - la propuesta quedó `APPLIED`, y en el dashboard la barra `hard_delete` pasó a verde.
6. Al terminar, apagó las dos Apps (Detener).

Es la primera vez que corre la acción `RECONCILE_DELETES` con la identidad de permisos mínimos, y funcionó sin tocar ningún permiso. El circuito completo quedó probado: el agente propone, una persona decide con nombre y motivo, la máquina ejecuta y el control confirma.

## 23.4 README final

El `README.md` resume las tres versiones, cómo empezar y dónde está cada guía.

---

# Cierre de la v3

## Costo medido de la v3

| Fase | Modelo de lenguaje | Otros |
|---|---|---|
| 17 | 30.451 tokens (2 investigaciones del job) | Job 3 min 50 s |
| 18–21 | 0 | Pipeline: 75 s + 4 actualizaciones de 31–41 s |
| 22 | **468.770 tokens** (evaluación v1 101.794 + v2 345.889 + job con v2 21.087). Estimado antes de correr: ~450 mil. Fase 22a (identidad + prod): **26.178** (job de dev como la identidad, 2 investigaciones); prod, 0 | Alerta: 1 evaluación por minuto durante la prueba |
| 23 | 13.505 tokens (investigar S-03); Genie usa su propio modelo (5 preguntas) | App: 1 instancia; job de aplicar 61 s |

## Lo que queda pendiente (y por qué)

| Pendiente | Por qué no lo hice | Qué hace falta |
|---|---|---|
| ~~Desplegar prod~~ | **Hecho** con tu aprobación (22.7) | — |
| ~~Identidad técnica para el job~~ | **Hecho** con tu aprobación (22.1) | — |
| Permisos sobre el modelo de lenguaje | En Free Edition los endpoints fundacionales no tienen permisos configurables | Límite de la plataforma |
| Ver el error original de `CREATE ... IF NOT EXISTS` y `saveAsTable(overwrite)` como la identidad | Los cambié antes de correr | NO PROBADO (22.1, paso 5) |
| Secretos de GitHub para el deploy desde CI | Son clics en GitHub | REQUIERE UI (18.4) |
| ~~Ver el dashboard, Genie y la App~~ | **Hecho por Nahuel** (19-12) | — |
| ~~Widgets de evaluaciones y alerta de prod~~ | **Arreglado**: `17b` crea `ops_eval_results` y la vista de monitoreo (22.7). Alerta de prod en `OK` y consultas sin error (22-12) | — |
| ~~Resolver el EXTRA +3 del lago~~ | **Aprobado por Nahuel en la App** y aplicado: reconciliación OK | — |

## Qué aprendí en la v3

1. **Todo como código cambia cómo se trabaja.** Borrar y recrear todo en 6 s hace que equivocarse no dé miedo.
2. **Un test que nunca falla no prueba nada.** Romper la lógica a propósito (mutación) es la forma rápida de saber si los tests sirven.
3. **Migrar un pipeline es demostrar que da lo mismo**, y explicar cada diferencia. Las 3 de la Fase 19 tenían nombre y apellido.
4. **El margen de seguridad del watermark solo funciona con un destino idempotente** (Fase 20).
5. **Una sola definición del contrato**, usada por dos sistemas, no se desincroniza.
6. **Evaluar con repeticiones y versiones** convierte "creo que mejoró" en "pasó de 1/3 a 3/3 en el caso difícil, sin romper los otros".
7. **Cada arreglo del agente destapa el siguiente distractor:** primero `bronze_orders` vacío (Fase 16), ahora "bronze contra silver del lote" (22.4). Los distractores no se terminan; por eso existe la aprobación humana.
8. **La alerta saltó por un motivo real** en su primera prueba. El monitoreo no es decoración.
9. **Separar quién decide de quién ejecuta** (App contra job) hace que la identidad de la App no necesite permisos sobre los datos.
10. **La documentación de una plataforma también se equivoca o cambia:** "Streamlit viene preinstalado" no se cumplió con `requirements.txt`.
11. **Una prueba de permisos tiene que intentar lo prohibido**, y no puede ser destructiva. Así encontré mi propio error: `MODIFY` alcanza para cambiar propiedades de una tabla.
12. **Cuando el permiso que pide la plataforma es demasiado, cambiá el diseño, no el permiso.** Leer el registro de prompts pedía `MANAGE`. Una copia publicada, con hash y de solo lectura, resolvió el problema sin darle a la identidad el poder de darse permisos.
13. **Un entorno nuevo destapa supuestos viejos:** apenas existió prod, una prueba que buscaba el job "por nombre" disparó el equivocado.
14. **Prod nacido de la fuente da OK; dev, con su historia, da EXTRA +3.** Comparar entornos también sirve para validar un control.

*Fin de la v3.*

# andes-incident-agent

Un agente de IA que **investiga fallas de un pipeline de datos y propone el arreglo**. Una persona lo aprueba antes de que se aplique nada.

Corre en **Databricks Free Edition (serverless)**. Todos los datos son **sintéticos**.

> 📘 **Tres guías, probadas paso a paso en Databricks Free Edition:** [`v1`](PASO_A_PASO_v1.md) (CSV) → [`v2`](PASO_A_PASO_v2.md) (fuentes reales) → [`v3`](PASO_A_PASO_v3.md) (proyecto definitivo).
> Cada una incluye los resultados reales, cada error que apareció y cómo lo resolví.

## Versiones

| Versión | Fuente de datos | Guía | Estado |
|---|---|---|---|
| 1.0 | CSV sintéticos | [`PASO_A_PASO_v1.md`](PASO_A_PASO_v1.md) | Probada |
| 2.0 | Postgres real (Neon) + API simulada con fallas | [`PASO_A_PASO_v2.md`](PASO_A_PASO_v2.md) | **Probada** (Fases 11 a 16) |
| 3.0 | Ídem, con bundles, CI, pipelines declarativos, evaluación seria y App de aprobación | [`PASO_A_PASO_v3.md`](PASO_A_PASO_v3.md) | **Probada** (Fases 17 a 23) |

Plan completo: [`docs/ROADMAP_VERSIONES.md`](docs/ROADMAP_VERSIONES.md). Contrato de datos con la fuente (v2): [`docs/contrato_datos.md`](docs/contrato_datos.md).

## El problema

Un lote de ventas llega mal: falta un archivo, vienen filas duplicadas, una columna cambió o los datos llegaron tarde. Alguien tiene que:

1. averiguar qué pasó;
2. buscar el procedimiento (runbook);
3. decidir qué hacer.

Este proyecto automatiza la investigación y deja la decisión en manos de una persona.

## Arquitectura (v3)

```
            Neon (Postgres) ─┐                                   ┌─► Dashboard AI/BI
   API simulada con fallas ──┼─► ingesta incremental ─► contrato ─┤
          archivos CSV (v1) ─┘   (watermark, reintentos)  (YAML)  ├─► pipeline declarativo: bronze → silver (CDC) → gold
                                        │                         │                         clientes con historia (SCD2)
                                        ▼ falla / no reconcilia    └─► Genie (preguntas en castellano)
                     agente (gpt-oss-20b, prompt versionado en MLflow)
                                        │ propone
                                        ▼
            App de aprobaciones (decide un humano, con su identidad) ─► job "aplicar" (ejecuta lo aprobado)
                                        │
            evaluación con repeticiones ─► vista de monitoreo diario ─► alerta SQL por correo

  Todo se despliega con un Asset Bundle (databricks.yml) · lógica pura con 51 tests · CI en GitHub Actions
```

<details><summary>Arquitectura de la v1</summary>

```
 generador sintético ─► Bronze ─► controles de calidad ─► Silver / Cuarentena ─► Gold
                                        │ falla
                                        ▼
                     agente (gpt-oss-20b + herramientas de solo lectura)
                       ├─ consulta SQL (lista blanca validada sobre el plan de ejecución)
                       ├─ busca runbooks por significado (embeddings)
                       └─ propone acción ──► tabla de propuestas ──► humano aprueba ──► se aplica
                                        │
                     MLflow: trazas + evaluación con compuerta (falla el Job si baja la calidad)
```
</details>

## Resultados medidos (no estimados)

| Qué | Resultado |
|---|---|
| Línea base sin IA (28 casos) | causa 0,857 · acción 0,857 |
| Agente, diseño original (28 casos) | causa 1,000 · acción 0,893 |
| Agente con refuerzo en código (28 casos) | causa 1,000 · acción 0,929 · usa el runbook 29/29 |
| Casos nuevos con ids neutros (12), sin refuerzo → con refuerzo | acción 0,917 → 1,000; uso de runbook 0,083 → 1,000 |
| Conjunto de robustez (datos generados con otras semillas) | 21 / 21 |
| Costo por incidente (auditado, gpt-oss-20b) | ≈ 0,00035 USD (≈ 0,00074 con el refuerzo) |
| Duración mediana de una investigación | 6,7 s |
| Job encadenado pipeline → investigación → compuerta | probado; con `GATE=1.01` falla una sola vez, como debe |
| v2 · agente con fuentes reales (6 fallas de base/API, ids neutros) | 17/18 en 3 corridas sin refuerzo |
| v3 · evaluación con repeticiones (9 casos × 3), prompt v2 | **25/27 (92,6 %)**, rango 88,9–100 %; caso de dos fallas 1/3 → 3/3 |
| v2 · contrato y reconciliación | 4 incumplimientos provocados, 4 detectados (borrado físico, cambio de tipo, campo nuevo, alta con fecha vieja) |
| v3 · pipeline declarativo contra el pipeline a mano | 1410 = 1410 filas, 0 valores distintos |
| v3 · Genie (5 preguntas con respuesta conocida) | 5/5 |
| v3 · tests de la lógica pura | 51 en 0,09 s |

## Problemas reales que encontré (y cómo los resolví)

1. **El agente podía leer las respuestas correctas.** La lista blanca de SQL leía el texto de la consulta con una regex, y una coma, unas comillas invertidas o un comentario la engañaban. Ahora valido las tablas del plan `EXPLAIN`: 14 de 14 intentos bloqueados (Fase 5).
2. **Una columna extra rompía el pipeline.** El conjunto de robustez lo encontró y el pipeline ahora la tolera (Fase 3c).
3. **El juez de MLflow fallaba en silencio.** La evaluación decía SUCCESS sin haber medido nada. La causa: faltaba indicarle `model=` (Fase 8).
4. **El modelo ignoraba la regla "consultá el runbook antes de proponer"** en 27 de 28 casos. Con 5 líneas de código que la hacen cumplir, pasó a usarlo siempre: 29 de 29 investigaciones (Fases 8b y 8c).
5. **La compuerta corría dos veces dentro del Job.** El reintento automático de serverless la repetía. Lo desactivé (Fase 10).

## Cómo ejecutarlo

1. Seguí [`PASO_A_PASO_v1.md`](PASO_A_PASO_v1.md) y después [`PASO_A_PASO_v2.md`](PASO_A_PASO_v2.md): crean las tablas, la fuente en Neon y el agente.
2. Para la v3, con el CLI de Databricks instalado y `DATABRICKS_HOST` / `DATABRICKS_TOKEN` en el entorno:

```bash
pip install -e ".[test]" && pytest
```

```bash
databricks bundle validate --strict && databricks bundle deploy
```

```bash
databricks bundle run andes_incidentes
```

Producción, con la identidad técnica de permisos mínimos (detalle en la guía v3, 22.1 y 22.7):

```bash
PARAMS='{"schema":"andes_incident_prod"}' python3 tools/run_bundle_notebook.py 17b_preparar_entorno
python3 tools/permisos_minimos.py andes_incident_prod
databricks bundle deploy -t prod
databricks bundle run -t prod andes_incidentes
```

Todo lo demás (pipeline, alerta, dashboard, App, Genie) está en [`PASO_A_PASO_v3.md`](PASO_A_PASO_v3.md).

## Limitaciones conocidas

- v1: dos de los 28 casos siguen con la acción equivocada (proponen QUARANTINE).
- v3: el agente acierta 25/27 en la evaluación con repeticiones; los 2 errores (y su causa) están en la guía v3, 22.4.
- El despliegue automático desde CI está escrito pero **no probado**: necesita los secretos `DATABRICKS_HOST` y `DATABRICKS_TOKEN` en GitHub (guía v3, 18.4). Los tests sí corren en cada push.
- El job lee el prompt de una copia publicada (`ops_prompt_publicado`) y no del registro de MLflow: leer el registro exige `MANAGE`, que la identidad técnica no debe tener. Al adoptar una versión nueva, una persona corre `22e_publicar_prompt`.
- En Free Edition los endpoints de modelos fundacionales no tienen permisos configurables: cualquier identidad del workspace puede usarlos.
- Prod (`andes_incident_prod`) está desplegado, pero el job no tiene horario: se corre a mano o se le activa el `schedule`.
- Los tiempos de revisión humana medidos son artificiales, porque las aprobaciones se hicieron por script.

Más detalle en [`docs/REPORTE_DE_PRUEBAS.md`](docs/REPORTE_DE_PRUEBAS.md), [`docs/DIARIO_DE_DECISIONES.md`](docs/DIARIO_DE_DECISIONES.md) y [`docs/CAMBIOS_RESPECTO_A_V2.md`](docs/CAMBIOS_RESPECTO_A_V2.md).

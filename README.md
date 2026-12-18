# andes-incident-agent

Un agente de IA que **investiga fallas de un pipeline de datos y propone el arreglo**. Una persona lo aprueba antes de que se aplique nada.

Corre en **Databricks Free Edition (serverless)**. Todos los datos son **sintéticos**.

> 📘 **El tutorial completo, probado celda por celda, está en [`PASO_A_PASO_v1.md`](PASO_A_PASO_v1.md).**
> Incluye cada resultado real, cada error que apareció y cómo lo resolví.

## Versiones

| Versión | Fuente de datos | Guía | Estado |
|---|---|---|---|
| 1.0 | CSV sintéticos | [`PASO_A_PASO_v1.md`](PASO_A_PASO_v1.md) | Probada |
| 2.0 | Postgres real (Neon) + API simulada con fallas | [`PASO_A_PASO_v2.md`](PASO_A_PASO_v2.md) | En curso (Fases 11 a 15 probadas; 16 en medición) |
| 3.0 | Ídem, con bundles, CI, pipelines declarativos, evaluación seria y App de aprobación | `PASO_A_PASO_v3.md` | Planificada |

Plan completo: [`docs/ROADMAP_VERSIONES.md`](docs/ROADMAP_VERSIONES.md). Contrato de datos con la fuente (v2): [`docs/contrato_datos.md`](docs/contrato_datos.md).

## El problema

Un lote de ventas llega mal: falta un archivo, vienen filas duplicadas, una columna cambió o los datos llegaron tarde. Alguien tiene que:

1. averiguar qué pasó;
2. buscar el procedimiento (runbook);
3. decidir qué hacer.

Este proyecto automatiza la investigación y deja la decisión en manos de una persona.

## Arquitectura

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

## Problemas reales que encontré (y cómo los resolví)

1. **El agente podía leer las respuestas correctas.** La lista blanca de SQL leía el texto de la consulta con una regex, y una coma, unas comillas invertidas o un comentario la engañaban. Ahora valido las tablas del plan `EXPLAIN`: 14 de 14 intentos bloqueados (Fase 5).
2. **Una columna extra rompía el pipeline.** El conjunto de robustez lo encontró y el pipeline ahora la tolera (Fase 3c).
3. **El juez de MLflow fallaba en silencio.** La evaluación decía SUCCESS sin haber medido nada. La causa: faltaba indicarle `model=` (Fase 8).
4. **El modelo ignoraba la regla "consultá el runbook antes de proponer"** en 27 de 28 casos. Con 5 líneas de código que la hacen cumplir, pasó a usarlo siempre: 29 de 29 investigaciones (Fases 8b y 8c).
5. **La compuerta corría dos veces dentro del Job.** El reintento automático de serverless la repetía. Lo desactivé (Fase 10).

## Cómo ejecutarlo

Seguí [`PASO_A_PASO_v1.md`](PASO_A_PASO_v1.md). Los notebooks probados están en [`notebooks/`](notebooks/) y el script que crea el Job está en [`tools/crear_job.py`](tools/crear_job.py).

## Limitaciones conocidas

- Dos de los 28 casos siguen con la acción equivocada (proponen QUARANTINE). Un lote con dos fallas a la vez se diagnostica a medias.
- El dashboard, Genie y el correo de alerta requieren pasos en la interfaz que no se automatizaron (están marcados `REQUIERE UI` en la guía).
- Los tiempos de revisión humana medidos son artificiales, porque las aprobaciones se hicieron por script.

Más detalle en [`docs/REPORTE_DE_PRUEBAS.md`](docs/REPORTE_DE_PRUEBAS.md), [`docs/DIARIO_DE_DECISIONES.md`](docs/DIARIO_DE_DECISIONES.md) y [`docs/CAMBIOS_RESPECTO_A_V2.md`](docs/CAMBIOS_RESPECTO_A_V2.md).

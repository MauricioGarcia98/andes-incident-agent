# CLAUDE.md — reglas permanentes del repo `andes-incident-agent`

Estas reglas valen en **toda** sesión, también después de `/clear` o de que se compacte el contexto. Si una instrucción mía en el chat las contradice, avisame antes de seguir.

## Quién soy y cómo trabajar conmigo
- Soy Nahuel, nivel principiante-intermedio. Respondé en español rioplatense, claro, sin asumir que sé algo.
- Trabajo desde Claude Code **en la web**: tu sesión corre en una máquina de la nube y es **temporal**. Lo que no esté subido a GitHub se pierde.
- Todo el cómputo del proyecto corre en **Databricks serverless**. En la sesión usá solo scripts livianos (Python, git). No levantes Spark, Docker ni bases de datos acá.
- Cuando termines una etapa, decime en 3–6 líneas qué pasó, qué falló y qué sigue. No me vuelques logs enteros.

## Seguridad (no negociable)
1. **La credencial de Databricks viene de dos variables de entorno**: `DATABRICKS_HOST` y `DATABRICKS_TOKEN`, que cargué en el entorno de la sesión. No hay archivo de perfil. Usá el SDK de Python (`WorkspaceClient()` las lee solo) o el CLI si está instalado (lee las mismas; no uses `-p`).
2. **Nunca muestres el valor del token.** Prohibido: `env`, `printenv`, `echo $DATABRICKS_TOKEN`, `print(os.environ[...])`, imprimir encabezados de una petición, `set -x` o `curl -v` con el token, y guardarlo en archivos, logs, salidas de comandos o notebooks. Si necesitás saber si está definido, comprobá solo que **existe** y su **longitud**, nunca su contenido.
3. **Nunca me pidas el token en el chat** ni lo aceptes si te lo pego. Si recibís `401`, decime que lo regenere y lo cambie en el formulario del entorno (claude.ai/code), y que abra una sesión nueva.
4. **Nunca** escribas un token, mi correo ni el host con ID dentro de archivos del repo. En ejemplos usá `<TU_CORREO>`, `<WORKSPACE_URL>`, `<TU_TOKEN>`.
5. Antes de cada commit corré: `git grep -nE "dapi[0-9a-f]{10,}|DATABRICKS_TOKEN=[^<]|dbc-[0-9a-f]{8}" -- . ':!CLAUDE.md'` y `git diff --cached --stat`. Si algo coincide, **no commitees** y avisame.
6. Solo datos **sintéticos**. Databricks puede usar los datos de Free Edition para entrenar.

## Alcance en Databricks (para no romper nada mío)
- Carpeta del workspace permitida: `/Workspace/Users/<mi correo>/andes-incident-agent-test/`. No toques nada fuera de ella.
- Catálogo/esquema de prueba: el que figure en `docs/ESTADO.md` (por defecto `workspace.andes_incident_test`). **No crees, modifiques ni borres** objetos fuera de ese esquema.
- Prohibido sin que yo lo apruebe en el chat: `DROP`, `DELETE` o `TRUNCATE` sobre algo que no hayas creado vos en esta tarea; borrar notebooks/jobs que no creaste; tokens o cuentas/usuarios.
- Antes de ejecutar algo costoso (evaluación completa, bucles de LLM), estimá el consumo y reportalo. Free Edition tiene cuotas diarias: si recibís `429` o `RESOURCE_EXHAUSTED`, **parás**, lo anotás en `docs/ESTADO.md` y me avisás; no reintentes en bucle.
- Máximo 3 intentos de arreglo por falla. Al tercero: documentá el error exacto y preguntame.

## Git (la sesión es temporal)
- Trabajá en una **rama propia** (`guia-probada`, o la que la sesión te asigne si te obliga a un nombre). **Nunca en `main`.**
- Un commit por fase terminada, con mensaje claro (`fase 3: pipeline probado en serverless`).
- **Después de cada fase hacé `git push` de esa rama**, así el trabajo no se pierde si la sesión se cierra. **Nunca pushees a `main`.**
- Los documentos originales van en `docs/original/` y **no se editan**.

## Verdad ante todo (para la documentación)
- Todo "resultado esperado" que escribas tiene que venir de una **ejecución real** que hiciste. Si no lo ejecutaste, ponelo como `NO PROBADO` y decí por qué.
- Cuando algo dependa de un modelo de lenguaje (no determinista), anotá lo que **mediste** (rango, cantidad de corridas), no un valor inventado.
- Cuando un paso requiera clics en la interfaz que vos no podés hacer, marcalo `REQUIERE UI` y escribile a Nahuel exactamente qué hacer y qué te tiene que contar.

## Memoria de trabajo
- El estado vive en `docs/ESTADO.md` (tabla fase → estado → fecha → consumo → notas). Actualizalo y **subilo** al cerrar cada fase.
- Al iniciar una sesión nueva: leé este archivo y `docs/ESTADO.md`, y retomá donde quedó. No releas las guías enteras; son gigantes. Leé por fase.

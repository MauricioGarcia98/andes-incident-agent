# Claude Code en la WEB + tu Databricks Free Edition — paso a paso

> **Para quién:** usás Claude Code desde `claude.ai/code` (no desde la terminal). Principiante, sin asumir nada.
> **Tiempo:** 20–30 min. **Necesitás:** tu repo `andes-incident-agent` en GitHub, tu cuenta de Databricks Free Edition y un plan que incluya Claude Code en la web.
> **Verificación:** lo que dice cómo funcionan los entornos de Claude Code sale de su documentación oficial. **No pude probarlo con tu cuenta ni con tu workspace.** Lo marco con `(sin verificar)` donde corresponde.

---

## 0. Qué cambia respecto de usar la terminal

| Terminal en tu PC | Claude Code en la web |
|---|---|
| Instalás el CLI de Databricks en tu PC | No instalás nada: la sesión corre en una máquina de Anthropic |
| La credencial vive en un archivo (`~/.databrickscfg`) | La credencial vive en **variables de entorno** del "entorno" de Claude Code |
| OAuth o token | **Solo token (PAT)**: OAuth necesita un navegador en esa máquina y no lo hay |
| Los archivos están en tu PC | Los archivos están en tu **repo de GitHub**; **la sesión es temporal** (lo que no se sube al repo, se pierde) |
| Red libre | Red **limitada**: hay que permitir el host de tu Databricks |

El esquema:

```
claude.ai/code ── sesión en la nube ── Python (SDK de Databricks) ── HTTPS ──► Tu workspace Free Edition
      │                                      ▲
      └─ clona tu repo de GitHub             └─ lee DATABRICKS_HOST y DATABRICKS_TOKEN
                                                (las cargaste vos en el "entorno")
```

Palabras nuevas:

| Palabra | Qué es |
|---|---|
| **Entorno** | Una "configuración" de la máquina de la nube: qué red permite, qué variables tiene, qué instala al arrancar. La armás una vez y la reusás. |
| **Variable de entorno** | Un dato con nombre (`NOMBRE=valor`) que los programas de la sesión pueden leer. |
| **PAT** | Token personal de Databricks (contraseña larga para programas). Empieza con `dapi`. |
| **Setup script** | Un mini programa que corre una vez al crear la sesión, antes de que arranque Claude Code (por ejemplo, para instalar paquetes). |

---

## Paso 1 — Subir los archivos a tu repo (desde el navegador, sin instalar nada)

Tu PC es chica: usá la web de GitHub.

1. Abrí tu repo `andes-incident-agent` en GitHub.
2. **Add file → Upload files**. Arrastrá desde Descargas **`CLAUDE.md`** (va en la raíz). **Commit changes**.
3. Para las otras carpetas: **Add file → Create new file**. En el nombre escribí `docs/original/PROMPT_INICIAL.md` (las barras `/` crean las carpetas solas). Pegá adentro el contenido del archivo. **Commit changes**.
4. Repetí el paso 3 para:
   - `docs/original/Guia_Web_Claude_Code_Databricks.md`
   - `docs/original/Proyecto_DE3_Agente_Incidentes_v2.md` (este es grande: si la web se traba, subilo con **Upload files** a la raíz y después movelo editando el nombre: **⋯ → Rename**, escribiendo `docs/original/` adelante del nombre)

Resultado esperado: en la raíz del repo ves `CLAUDE.md` y la carpeta `docs`; adentro de `docs/original/` ves los tres archivos.

> No necesitás el archivo `.claude/settings.json` de la guía anterior: sirve para proteger un archivo de credenciales que en la web no existe.

---

## Paso 2 — Generar tu token de Databricks (PAT)

1. Entrá a tu workspace de Databricks (`https://login.databricks.com`).
2. Arriba a la derecha: tu nombre/avatar → **Settings**.
3. **User → Developer**.
4. Junto a **Access tokens**: **Manage**.
5. **Generate new token**.
6. **Comment:** `claude-code-web`. **Lifetime (days):** `7`.
7. Si pide **scopes**, dejalos vacíos.
8. **Generate**. Se ve **una sola vez**. **No lo cierres todavía**: lo vas a pegar en el paso 3.

Anotá también la URL de tu workspace, solo hasta `.com` (sin `?o=...` ni `#...`):
`https://dbc-xxxxxxxx-xxxx.cloud.databricks.com` (la tuya tendrá otros caracteres y puede tener otra forma).

---

## Paso 3 — Crear el entorno en claude.ai/code

1. Abrí `https://claude.ai/code`.
2. En el selector de entorno, elegí **New environment** (también se administran en **Settings → Claude Code**).
3. Completá:

| Campo | Qué poner |
|---|---|
| **Name** | `andes-databricks` |
| **Network access** | **Limited**, con **Allow package managers** tildado |
| **Allowed domains** | Una línea con **tu host sin `https://`**: `dbc-xxxxxxxx-xxxx.cloud.databricks.com` |
| **Environment variables** | Dos líneas (ver abajo) |
| **Setup script** | `pip install --quiet databricks-sdk` |

**Environment variables** (formato `.env`, una por línea, **sin comillas ni espacios**):

```
DATABRICKS_HOST=https://dbc-xxxxxxxx-xxxx.cloud.databricks.com
DATABRICKS_TOKEN=PEGÁ_ACÁ_TU_TOKEN
```

Reemplazá `PEGÁ_ACÁ_TU_TOKEN` por el token del paso 2, **en este formulario y en ningún otro lado**.

4. **Add environment**.

Por qué cada cosa:
- *Limited + tu host*: sin esto, la sesión no puede llegar a Databricks y todo da error de red.
- *Allow package managers*: para que `pip` pueda instalar el SDK.
- *Setup script*: el SDK de Python de Databricks es lo que usa Claude Code para hablar con tu workspace. Si el CLI oficial no se puede instalar en la sesión, esto lo cubre. `(sin verificar si el CLI se instala)`
- *Variables `DATABRICKS_HOST` y `DATABRICKS_TOKEN`*: el SDK y el CLI las leen solos, no hace falta ningún archivo de perfil.

---

## Paso 4 — Iniciar la sesión

1. En `claude.ai/code`, elegí tu repo `andes-incident-agent` (si es la primera vez, conectá tu cuenta de GitHub cuando te lo pida).
2. En el selector de entorno elegí **`andes-databricks`**.
3. Pegá este mensaje:

```
Leé CLAUDE.md y después docs/original/PROMPT_INICIAL.md. Ahí está tu misión completa: seguila al pie de la letra, empezando por contestarme en menos de 12 líneas lo que pide la sección "PRIMERA RESPUESTA ESPERADA". No toques nada en Databricks hasta que yo te diga "dale, Fase A".
```

4. Cuando conteste (menos de 12 líneas), revisá que haya entendido: que la credencial está en variables de entorno, que no la va a imprimir, y que va a subir su trabajo a una rama y no a `main`.
5. Respondé: `dale, Fase A`.

> Al empezar de nuevo una sesión el repo se clona otra vez desde GitHub. Por eso `CLAUDE.md` y los documentos tienen que estar **ya subidos a la rama principal** antes del paso 4.

---

## Paso 5 — Cómo sabés que funciona

En la Fase A, Claude Code hace pruebas equivalentes a estas, usando Python:
- Quién sos: te va a mostrar **tu correo de Databricks** (confirma que el token es válido).
- Que ve los catálogos del workspace.
- Que ve los endpoints de modelos (`databricks-...`), y que coinciden con tu lista de 11.
- Que sube un notebook mínimo y lo ejecuta en cómputo serverless con resultado `SUCCESS`.

Si las cuatro pasan, el acceso está listo. Si alguna falla, te lo cuenta con el error exacto.

---

## Paso 6 — Seguridad: lo que tenés que saber (honesto)

- **Claude Code puede leer esas variables.** La documentación lo dice sin vueltas: los comandos que ejecuta Claude las leen, y **cualquiera que use ese entorno puede ver los valores**. No hay forma de que use el token sin poder leerlo.
- **Por eso el riesgo se limita así:**
  1. Token de **7 días**.
  2. Entorno **personal** (solo tuyo).
  3. Solo datos **sintéticos** en el workspace.
  4. Regla en `CLAUDE.md`: nunca imprimir ni guardar la credencial, y un escaneo antes de cada commit.
  5. Revocar el token al terminar (paso 8).
- **Nunca pegues el token en el chat**, ni en el repo. Si algo falla con el token, no se lo mandes a Claude: regeneralo y cambialo en el formulario del entorno.
- **Alternativa más segura (sin verificar):** los *network secrets* de Claude Code guardan la clave fuera de la sesión y un proxy la agrega a las peticiones hacia los hosts que indiques. Está pensado para APIs que aceptan un encabezado `Authorization: Bearer`. **No sé si funciona con el SDK de Databricks**; por eso no es el camino principal. Si querés explorarlo, es una buena segunda etapa.

---

## Paso 7 — Si algo falla

| Síntoma | Causa probable | Qué hacer |
|---|---|---|
| Error de red / `blocked` / `403` al llegar a Databricks | El host no está en **Allowed domains** | Revisá que esté el host exacto, sin `https://`. Cambios de red tardan cerca de **1 minuto**; si sigue, **sesión nueva** |
| `401` / `Invalid access token` | Token mal pegado, vencido o host equivocado | Generá otro token (paso 2) y reemplazalo en el entorno. Una sesión ya abierta no toma el cambio hasta que se reinicia su máquina: abrí una **sesión nueva** |
| `cannot configure default credentials` | Faltan las variables o tienen comillas/espacios | Revisá el formato `.env`: `NOMBRE=valor`, sin espacios alrededor del `=` |
| El token tiene un `#` y se corta | En formato `.env` el `#` comenta el resto | Rodeá el valor con comillas dobles: `DATABRICKS_TOKEN="..."` |
| `PERMISSION_DENIED` | Token con scopes limitados | Generá uno sin scopes |
| `429` / `RESOURCE_EXHAUSTED` | Cuota diaria de Free Edition | Esperá al reinicio del límite; Claude Code debe parar y avisarte |
| `pip install` falla | Falta "Allow package managers" | Tildalo y empezá sesión nueva |
| Sesión retomada y no hay archivos de antes | La sesión es temporal | Todo lo importante tiene que estar **subido a la rama**; Claude Code lo hace después de cada fase |
| No encontrás **Developer** en Settings | La interfaz cambió | Buscá "access tokens" en la caja de búsqueda de Settings |

---

## Paso 8 — Cuando termines: cerrar el acceso

1. **Revocá el token** en Databricks: Settings → Developer → Access tokens → **Manage → Revoke** (`claude-code-web`).
2. **Borrá o archivá el entorno** `andes-databricks` en `claude.ai/code` (o en Settings → Claude Code).
3. Si ves que el token quedó en algún archivo del repo (no debería): revocalo **de inmediato**, antes que cualquier otra cosa.

---

## Cosas que cambian en el proyecto por usar la web

- **Claude Code no usa un CLI por defecto.** Intentará instalarlo, pero lo más probable es que use el **SDK de Python**. Para vos es invisible: el tutorial final se hace igual en la interfaz de Databricks. Cambia solo cómo Claude Code prueba por detrás.
- **Trabaja en una rama** y la sube (push) después de cada fase, porque la sesión es temporal. Nunca toca `main`. Vos revisás la rama en GitHub y hacés el merge cuando quieras.
- Las **cuotas diarias** de Free Edition siguen aplicando; las pruebas con modelos reales consumen tokens.

---

## Fuentes consultadas
- Entornos de Claude Code en la nube (red, variables, setup scripts, network secrets): https://code.claude.com/docs/en/cloud-environments
- Tokens personales de Databricks: https://docs.databricks.com/aws/en/dev-tools/auth/pat
- Límites de Free Edition: https://docs.databricks.com/aws/en/getting-started/free-edition-limitations
- Token en Free Edition (tercero, 2025): http://adamfortuno.com/index.php/2025/07/27/databricks-free-edition-with-dbt-core/

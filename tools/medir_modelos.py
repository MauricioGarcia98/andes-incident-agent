"""Fase 0: mide modelos de chat y de embeddings de Databricks desde fuera del workspace.

Uso: python3 tools/medir_modelos.py [salida.json]
Llama a los mismos endpoints que usaría un notebook (API compatible con OpenAI en
<WORKSPACE_URL>/serving-endpoints). Límite de 90 s por llamada y sin reintentos, para que
un modelo colgado no frene todo. Lee DATABRICKS_HOST y DATABRICKS_TOKEN (no los imprime).
"""
import json, os, sys, time
from openai import OpenAI
from databricks.sdk import WorkspaceClient

# Ojo: DATABRICKS_HOST puede venir con "/?o=<id>" (URL copiada del navegador). El SDK lo
# normaliza; por eso tomamos el host de su configuración y no del entorno crudo.
client = OpenAI(base_url=WorkspaceClient().config.host.rstrip("/") + "/serving-endpoints",
                api_key=os.environ["DATABRICKS_TOKEN"], timeout=90, max_retries=0)
RESULT = {}


# Celda 4: medición de modelos de chat (1 corrida por prueba, temperature=0).

MODELOS = ["databricks-gpt-oss-20b", "databricks-gpt-oss-120b", "databricks-meta-llama-3-3-70b-instruct",
           "databricks-llama-4-maverick", "databricks-qwen3-next-80b-a3b-instruct",
           "databricks-qwen35-122b-a10b", "databricks-gemma-3-12b"]

HORA = [{"type": "function", "function": {"name": "obtener_hora", "description": "Devuelve la hora actual.",
         "parameters": {"type": "object", "properties": {}, "required": []}}}]
AGENTE = [
    {"type": "function", "function": {"name": "consultar_lote",
     "description": "Devuelve las ejecuciones y controles de calidad de un lote.",
     "parameters": {"type": "object", "properties": {"batch_id": {"type": "string", "description": "Id del lote, ej. B-0007"}},
                    "required": ["batch_id"]}}},
    {"type": "function", "function": {"name": "buscar_runbook",
     "description": "Busca runbooks por significado.",
     "parameters": {"type": "object", "properties": {"consulta": {"type": "string"}}, "required": ["consulta"]}}},
]
SISTEMA = "Sos un asistente que investiga incidentes de datos. Usá las herramientas antes de responder. Respondé en español."
PREGUNTA = "Investigá el lote B-0007: ¿qué falló?"
EVIDENCIA = json.dumps({"batch_id": "B-0007", "task": "dq_checks", "status": "FAIL",
                        "check": "dup_rate", "metric": 0.05, "threshold": 0.0})

class CuotaAgotada(Exception):
    """429 que no es por segundo (cuota diaria u otro): se corta toda la medición."""

class SaltarModelo(Exception):
    """429 por segundo que se repitió después de esperar: se saltea el modelo."""

PAUSA = 4      # segundos entre llamadas (límite de pedidos por segundo de Free Edition)
ESPERA_429 = 30
EVENTOS_429 = []

def crear(fn, modelo, **kw):
    """Llama con pausa previa; ante un 429 por segundo espera 30 s y reintenta UNA vez."""
    for intento in (1, 2):
        time.sleep(PAUSA)
        t0 = time.time()
        try:
            return fn(model=modelo, **kw), time.time() - t0
        except Exception as e:
            txt = str(e)
            if "429" not in txt and "RESOURCE_EXHAUSTED" not in txt:
                raise
            EVENTOS_429.append(f"{modelo} intento {intento}: {txt[:160]}")
            print(f"  429 en {modelo} (intento {intento})", flush=True)
            if "QPS" not in txt:
                raise CuotaAgotada(txt[:300])
            if intento == 2:
                raise SaltarModelo(txt[:200])
            time.sleep(ESPERA_429)

def llamar(modelo, **kw):
    t0 = time.time()
    try:
        r, seg = crear(client.chat.completions.create, modelo, temperature=0, **kw)
        print(f"  {modelo} {seg:.1f}s", flush=True)
    except (CuotaAgotada, SaltarModelo):
        raise
    except Exception as e:
        return {"error": f"{type(e).__name__}: {str(e)[:220]}", "seg": round(time.time() - t0, 1)}
    m = r.choices[0].message
    tc = [{"name": t.function.name, "args": t.function.arguments} for t in (m.tool_calls or [])]
    return {"seg": round(seg, 1), "tokens": r.usage.total_tokens if r.usage else None,
            "finish": r.choices[0].finish_reason, "texto": (m.content or "")[:160], "tool_calls": tc, "_msg": m}

def limpio(d):
    return {k: v for k, v in d.items() if not k.startswith("_")}

medicion, tokens_totales = {}, 0
try:
    for mod in MODELOS:
      res = {}
      try:
        hola = [{"role": "user", "content": "Respondé solo con la palabra: hola"}]
        res["hola_max10"] = llamar(mod, messages=hola, max_tokens=10)
        res["hola_max300"] = llamar(mod, messages=hola, max_tokens=300)
        pregunta_hora = [{"role": "user", "content": "¿Qué hora es? Usá la herramienta."}]
        res["tools_auto"] = llamar(mod, messages=pregunta_hora, tools=HORA, max_tokens=500)
        res["tools_required"] = llamar(mod, messages=pregunta_hora, tools=HORA, tool_choice="required", max_tokens=500)
        res["tools_forzada"] = llamar(mod, messages=pregunta_hora, tools=HORA, max_tokens=500,
                                      tool_choice={"type": "function", "function": {"name": "obtener_hora"}})
        # Ida y vuelta realista: el modelo pide una herramienta, le devolvemos el resultado, responde.
        msgs = [{"role": "system", "content": SISTEMA}, {"role": "user", "content": PREGUNTA}]
        paso1 = llamar(mod, messages=msgs, tools=AGENTE, max_tokens=800)
        res["agente_paso1"] = paso1
        if paso1.get("tool_calls"):
            tc0 = paso1["_msg"].tool_calls[0]
            try:
                args_ok = json.loads(tc0.function.arguments or "{}").get("batch_id") == "B-0007"
            except Exception:
                args_ok = False
            paso1["args_correctos"] = args_ok
            msgs += [{"role": "assistant", "content": paso1["_msg"].content,
                      "tool_calls": [{"id": tc0.id, "type": "function",
                                      "function": {"name": tc0.function.name, "arguments": tc0.function.arguments}}]},
                     {"role": "tool", "tool_call_id": tc0.id, "content": EVIDENCIA}]
            res["agente_paso2"] = llamar(mod, messages=msgs, tools=AGENTE, max_tokens=800)
      except SaltarModelo as e:
        res["salteado"] = {"error": f"429 repetido tras esperar {ESPERA_429}s: {e}"}
      for v in res.values():
          tokens_totales += v.get("tokens") or 0
      medicion[mod] = {k: limpio(v) for k, v in res.items()}
      print(mod, "listo", flush=True)
except CuotaAgotada as e:
    RESULT["cuota_agotada"] = str(e)

RESULT["chat"] = medicion
RESULT["tokens_chat_totales"] = tokens_totales



# Celda 5: embeddings. Dimensión y si el runbook correcto sale primero con consultas en español.
import math
RUNBOOKS = {
    "RB-01": "Cambio de esquema en el archivo de origen. Falla ingest_bronze con SchemaError. Faltan columnas esperadas y llegan columnas con otro nombre.",
    "RB-02": "Filas duplicadas en el lote. Control dup_rate en FAIL. Hay order_id repetidos dentro del mismo lote.",
    "RB-03": "Claves nulas en el lote. Control null_key_rate en FAIL. Hay filas sin order_id.",
    "RB-04": "Datos con fecha atrasada. Control max_lag_days en FAIL. Las fechas del archivo son muy anteriores a la fecha del lote.",
    "RB-05": "Caída de volumen. Control min_rows en FAIL. El lote trae muchas menos filas que lo habitual.",
    "RB-06": "Tipos de dato inválidos. Control bad_type_rate en FAIL. El campo amount contiene texto no numérico como N/A.",
    "RB-07": "Causa no determinada. Los registros y controles no explican la falla o hay evidencia contradictoria.",
    "RB-08": "Regla general de seguridad. Cualquier incidente. Antes de proponer una acción.",
    "RB-09": "El archivo del lote no llegó. ingest_bronze falla con un error de ruta inexistente (Path does not exist, file not found).",
}
CONSULTAS = {"order_id repetidos": "RB-02", "archivo no encontrado": "RB-09",
             "el monto viene con texto N/A": "RB-06", "llegaron menos filas que siempre": "RB-05",
             "cambiaron los nombres de las columnas": "RB-01"}

def coseno(a, b):
    return sum(x * y for x, y in zip(a, b)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))

emb = {}
for mod in ["databricks-gte-large-en", "databricks-bge-large-en", "databricks-qwen3-embedding-0-6b"]:
    try:
        t0 = time.time()
        ids = list(RUNBOOKS)
        vr = [d.embedding for d in crear(client.embeddings.create, mod, input=list(RUNBOOKS.values()))[0].data]
        vq = [d.embedding for d in crear(client.embeddings.create, mod, input=list(CONSULTAS))[0].data]
        detalle, aciertos = {}, 0
        for (q, esperado), v in zip(CONSULTAS.items(), vq):
            sims = sorted(((coseno(v, r), i) for r, i in zip(vr, ids)), reverse=True)
            aciertos += sims[0][1] == esperado
            detalle[q] = f"top1={sims[0][1]} ({sims[0][0]:.3f}) top2={sims[1][1]} ({sims[1][0]:.3f}) esperado={esperado}"
        emb[mod] = {"dim": len(vr[0]), "aciertos": f"{aciertos}/{len(CONSULTAS)}", "seg": round(time.time() - t0, 1),
                    "detalle": detalle}
    except Exception as e:
        emb[mod] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
RESULT["embeddings"] = emb
RESULT["eventos_429"] = EVENTOS_429
RESULT["pausa_entre_llamadas_s"] = PAUSA


salida = sys.argv[1] if len(sys.argv) > 1 else "docs/evidencia/fase0_medicion.json"
os.makedirs(os.path.dirname(salida), exist_ok=True)
json.dump(RESULT, open(salida, "w"), ensure_ascii=False, indent=2)
print("guardado en", salida, "| tokens chat:", RESULT.get("tokens_chat_totales"), "| cuota:", RESULT.get("cuota_agotada", "OK"))

# Databricks notebook source
# MAGIC %run ./00_config

# COMMAND ----------

# MAGIC %run ./05_tools

# COMMAND ----------

import time

import mlflow

mlflow.openai.autolog()

SYSTEM = """Sos un asistente de guardia (on-call) de datos de AndesRetail.
Tu tarea: investigar un lote de datos que falló y proponer UNA solución para que la apruebe un humano.

Reglas:
1. Empezá siempre con get_run_history y get_dq_results.
2. Usá run_readonly_sql solo si necesitás confirmar una hipótesis con datos.
3. Consultá search_runbooks antes de proponer una acción.
4. Nunca inventes información: todo lo que escribas en 'evidence' debe salir de lo que devolvieron
   las herramientas (citá nombres de controles, números de filas y mensajes de error).
5. Terminá llamando a propose_fix exactamente una vez.
   Si no podés determinar la causa, usá root_cause='unknown' y action='ESCALATE_TO_HUMAN'.
6. No tenés permiso para ejecutar cambios. Solo proponés."""


def _text(content):
    """Algunos modelos devuelven el contenido como lista de bloques; nos quedamos solo con texto simple."""
    return content if isinstance(content, str) else ""

# COMMAND ----------

@mlflow.trace
def investigate(batch_id: str, max_steps: int = 8, dry_run: bool = False, model: str = None,
                exigir_runbook: bool = True) -> dict:
    model = model or MODEL
    funcs = {
        "get_run_history": tool_get_run_history,
        "get_dq_results": tool_get_dq_results,
        "run_readonly_sql": tool_run_readonly_sql,
        "search_runbooks": tool_search_runbooks,
        "propose_fix": lambda **kw: tool_propose_fix(dry_run=dry_run, **kw),
    }
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Investigá el lote {batch_id} y proponé una solución."},
    ]
    tools_called, proposal, nudged = [], None, False
    p_tok = c_tok = 0
    t0 = time.time()

    for step in range(max_steps):
        resp = client.chat.completions.create(
            model=model, messages=messages, tools=TOOLS, temperature=0)
        usage = getattr(resp, "usage", None)
        if usage:
            p_tok += getattr(usage, "prompt_tokens", 0) or 0
            c_tok += getattr(usage, "completion_tokens", 0) or 0

        msg = resp.choices[0].message

        # Caso A: el modelo respondió texto sin pedir ninguna herramienta
        if not msg.tool_calls:
            if proposal or nudged:
                break
            nudged = True            # un único recordatorio antes de rendirse
            messages.append({"role": "assistant", "content": _text(msg.content) or "(sin respuesta)"})
            messages.append({"role": "user",
                             "content": "Todavía no registraste la propuesta. Terminá llamando a propose_fix."})
            continue

        # Caso B: el modelo pidió una o más herramientas
        messages.append({
            "role": "assistant",
            "content": _text(msg.content),
            "tool_calls": [{"id": c.id, "type": "function",
                            "function": {"name": c.function.name, "arguments": c.function.arguments}}
                           for c in msg.tool_calls],
        })
        for call in msg.tool_calls:
            name = call.function.name
            tools_called.append(name)
            try:
                args = json.loads(call.function.arguments or "{}")
                if name == "propose_fix" and exigir_runbook and "search_runbooks" not in tools_called:
                    # Refuerzo (Fase 8): la regla 3 del prompt no alcanzó; la hacemos cumplir desde el código.
                    result = {"error": "Todavía no consultaste search_runbooks. Buscá el runbook de la falla "
                                       "que encontraste y después volvé a llamar a propose_fix."}
                else:
                    result = funcs[name](**args) if name in funcs else {"error": f"Herramienta desconocida: {name}"}
            except Exception as e:          # el error vuelve al modelo para que se corrija
                result = {"error": f"{type(e).__name__}: {str(e)[:300]}"}
            if name == "propose_fix" and isinstance(result, dict) and "proposal_id" in result:
                proposal = result
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": json.dumps(result, default=str)})
        if proposal:
            break

    duration = time.time() - t0
    outcome = "PROPOSED" if proposal else "NO_PROPOSAL"
    if not dry_run:
        schema = ("audit_id string, batch_id string, started_at timestamp, duration_s double, steps int, "
                  "tools_called string, prompt_tokens long, completion_tokens long, outcome string")
        row = [(str(uuid.uuid4())[:8], batch_id, dt.datetime.utcnow(), duration, len(tools_called),
                ",".join(tools_called), p_tok, c_tok, outcome)]
        spark.createDataFrame(row, schema).write.mode("append").saveAsTable("ops_agent_audit")

    return {
        "batch_id": batch_id,
        "root_cause": proposal["root_cause"] if proposal else "unknown",
        "action": proposal["action"] if proposal else "ESCALATE_TO_HUMAN",
        "evidence": proposal["evidence"] if proposal else "",
        "confidence": proposal["confidence"] if proposal else 0.0,
        "proposal_id": proposal["proposal_id"] if proposal else None,
        "tools_called": tools_called,
        "steps": len(tools_called),
        "prompt_tokens": p_tok,
        "completion_tokens": c_tok,
        "duration_s": round(duration, 2),
        "outcome": outcome,
    }

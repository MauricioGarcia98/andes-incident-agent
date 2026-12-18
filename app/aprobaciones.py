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

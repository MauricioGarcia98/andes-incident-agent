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

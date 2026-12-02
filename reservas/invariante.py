"""Verificación de la invariante en el historial (ADR 0001 §1 y §16).

    entregas + reservas confirmadas pendientes de retiro <= cupos del turno

Además del estado final, reconstruye la ocupación evento a evento desde la
bitácora (EventoReserva, solo inserción) para demostrar que la invariante se
cumplió en TODO momento, no solo al final.
"""
from .models import EstadoReserva, EventoReserva, Reserva, TipoEvento, Turno


def maximo_ocupados_en_historial(turno_id):
    """Máximo de cupos ocupados alcanzado según la bitácora del turno.

    +1 al confirmar (CONFIRMADA o CUPO_REASIGNADO); -1 al cancelar una reserva
    que estaba confirmada. ENTREGADA no cambia la ocupación (pasa de pendiente
    a entregada) y EXPIRADA solo afecta a reservas en espera.
    """
    ocupados = maximo = 0
    confirmadas = set()
    eventos = (
        EventoReserva.objects.filter(reserva__turno_id=turno_id)
        .order_by("ocurrido_en", "id")
        .values_list("tipo", "reserva_id")
    )
    for tipo, reserva_id in eventos.iterator():
        if tipo in (TipoEvento.CONFIRMADA, TipoEvento.CUPO_REASIGNADO):
            confirmadas.add(reserva_id)
            ocupados += 1
        elif tipo == TipoEvento.CANCELADA and reserva_id in confirmadas:
            confirmadas.discard(reserva_id)
            ocupados -= 1
        maximo = max(maximo, ocupados)
    return maximo


def verificar_turno(turno):
    base = Reserva.objects.filter(turno=turno)
    entregadas = base.filter(estado=EstadoReserva.ENTREGADA).count()
    pendientes = base.filter(estado=EstadoReserva.CONFIRMADA).count()
    maximo = maximo_ocupados_en_historial(turno.id)
    return {
        "turno": turno.id,
        "cupos": turno.cupos_totales,
        "entregadas": entregadas,
        "pendientes": pendientes,
        "en_espera": base.filter(estado=EstadoReserva.EN_ESPERA).count(),
        "eventos": EventoReserva.objects.filter(reserva__turno=turno).count(),
        "reasignaciones": EventoReserva.objects.filter(
            reserva__turno=turno, tipo=TipoEvento.CUPO_REASIGNADO
        ).count(),
        "maximo_ocupados_historial": maximo,
        "cumple_final": entregadas + pendientes <= turno.cupos_totales,
        "cumple_historial": maximo <= turno.cupos_totales,
    }


def verificar(turnos=None):
    turnos = turnos if turnos is not None else Turno.objects.all()
    return [verificar_turno(t) for t in turnos]

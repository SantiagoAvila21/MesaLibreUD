"""Capa de dominio: operaciones sobre cupos (ADR 0001, secciones 4.1 y 8.2).

Todas las operaciones que cambian cupos (solicitar, cancelar y retirar) siguen
el mismo patrón:

1. Abrir la transacción.
2. Bloquear el turno con ``SELECT ... FOR UPDATE`` (serializa las operaciones
   de ese turno sin afectar a los demás).
3. Validar el estado actual.
4. Aplicar el cambio.
5. Registrar el evento en la bitácora.
6. Confirmar (commit).

La reasignación ocurre en la MISMA transacción que la cancelación
(alternativa A). La invariante central es:

    entregados + confirmados pendientes de retiro <= cupos del turno
"""
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import (
    Entrega,
    EstadoReserva,
    EstadoTurno,
    Estudiante,
    EventoReserva,
    Reserva,
    TipoEvento,
    Turno,
    ESTADOS_ACTIVOS,
)


class ErrorDeDominio(Exception):
    """Error de regla de negocio."""

    def __init__(self, mensaje, codigo="error_dominio"):
        self.mensaje = mensaje
        self.codigo = codigo
        super().__init__(mensaje)


class Conflicto(ErrorDeDominio):
    """Error de estado inválido (equivale a un 409)."""

    def __init__(self, mensaje):
        super().__init__(mensaje, codigo="conflicto")


def _lock_turno(turno_id):
    """Bloquea la fila del turno para serializar sus operaciones."""
    return Turno.objects.select_for_update().get(pk=turno_id)


def _registrar_evento(reserva, tipo, actor=None, reserva_relacionada=None):
    EventoReserva.objects.create(
        reserva=reserva,
        tipo=tipo,
        ocurrido_en=timezone.now(),
        actor=actor,
        reserva_relacionada=reserva_relacionada,
    )


def _ocupados(turno):
    """Entregados + confirmados pendientes de retiro (cupos ocupados)."""
    entregados = Reserva.objects.filter(turno=turno, estado=EstadoReserva.ENTREGADA).count()
    pendientes = Reserva.objects.filter(turno=turno, estado=EstadoReserva.CONFIRMADA).count()
    return entregados + pendientes


def solicitar_cupo(*, turno_id, estudiante_id, actor=None):
    """Solicita un cupo. Confirma si hay espacio; si no, entra a la lista de espera."""
    with transaction.atomic():
        turno = _lock_turno(turno_id)
        if turno.estado != EstadoTurno.ABIERTO:
            raise ErrorDeDominio("El turno no está abierto.")

        estudiante = Estudiante.objects.get(pk=estudiante_id)
        if Reserva.objects.filter(
            turno=turno, estudiante=estudiante, estado__in=ESTADOS_ACTIVOS
        ).exists():
            raise Conflicto("Ya tienes una solicitud activa para este turno.")

        ahora = timezone.now()
        try:
            reserva = Reserva.objects.create(
                turno=turno,
                estudiante=estudiante,
                estado=EstadoReserva.EN_ESPERA,
                solicitada_en=ahora,
            )
        except IntegrityError:
            # Respaldo del índice único parcial ante cualquier carrera residual.
            raise Conflicto("Ya tienes una solicitud activa para este turno.")

        _registrar_evento(reserva, TipoEvento.SOLICITADA, actor=actor)

        if _ocupados(turno) < turno.cupos_totales:
            reserva.estado = EstadoReserva.CONFIRMADA
            reserva.confirmada_en = ahora
            reserva.save(update_fields=["estado", "confirmada_en"])
            _registrar_evento(reserva, TipoEvento.CONFIRMADA, actor=actor)
        else:
            _registrar_evento(reserva, TipoEvento.PUESTA_EN_ESPERA, actor=actor)

        return reserva


def promover_siguiente(*, turno, reserva_cancelada, actor=None):
    """Promueve al primero de la lista de espera. Se invoca bajo el bloqueo del turno.

    Orden determinista: ``ORDER BY solicitada_en, id`` (sección 7.2). El evento
    ``CUPO_REASIGNADO`` apunta a la reserva cancelada que liberó el cupo.
    """
    siguiente = (
        Reserva.objects.filter(turno=turno, estado=EstadoReserva.EN_ESPERA)
        .select_for_update()
        .order_by("solicitada_en", "id")
        .first()
    )
    if siguiente is None:
        return None

    siguiente.estado = EstadoReserva.CONFIRMADA
    siguiente.confirmada_en = timezone.now()
    siguiente.save(update_fields=["estado", "confirmada_en"])
    _registrar_evento(
        siguiente,
        TipoEvento.CUPO_REASIGNADO,
        actor=actor,
        reserva_relacionada=reserva_cancelada,
    )
    return siguiente


def cancelar_reserva(*, reserva_id, actor=None):
    """Cancela una reserva. Si era CONFIRMADA, reasigna el cupo en la misma transacción."""
    with transaction.atomic():
        # Obtiene el turno sin bloquear para conocer su id y luego bloquea el turno primero.
        reserva = Reserva.objects.select_related("turno").get(pk=reserva_id)
        turno = _lock_turno(reserva.turno_id)
        reserva = Reserva.objects.get(pk=reserva_id)

        estado_previo = reserva.estado

        if estado_previo == EstadoReserva.CANCELADA:
            return reserva  # Idempotente: sin cambios ni eventos nuevos.

        if estado_previo == EstadoReserva.ENTREGADA:
            raise Conflicto("No se puede cancelar una reserva ya entregada.")

        reserva.estado = EstadoReserva.CANCELADA
        reserva.save(update_fields=["estado"])
        _registrar_evento(reserva, TipoEvento.CANCELADA, actor=actor)

        if estado_previo == EstadoReserva.CONFIRMADA:
            promover_siguiente(turno=turno, reserva_cancelada=reserva, actor=actor)

        return reserva


def registrar_retiro(*, reserva_id, personal=None):
    """Registra el retiro de un almuerzo. Idempotente: retirar dos veces no suma entregas."""
    with transaction.atomic():
        reserva = Reserva.objects.select_related("turno").get(pk=reserva_id)
        _lock_turno(reserva.turno_id)
        reserva = Reserva.objects.get(pk=reserva_id)

        if reserva.estado == EstadoReserva.ENTREGADA:
            return reserva  # Idempotente.

        if reserva.estado != EstadoReserva.CONFIRMADA:
            raise ErrorDeDominio("Solo se puede retirar una reserva confirmada.")

        reserva.estado = EstadoReserva.ENTREGADA
        reserva.save(update_fields=["estado"])
        Entrega.objects.create(
            reserva=reserva, entregada_en=timezone.now(), registrada_por=personal
        )
        _registrar_evento(reserva, TipoEvento.ENTREGADA, actor=personal)
        return reserva


def posicion_en_espera(reserva):
    """Posición (1-based) de una reserva EN_ESPERA dentro de su lista."""
    if reserva.estado != EstadoReserva.EN_ESPERA:
        return None
    ids = list(
        Reserva.objects.filter(turno=reserva.turno, estado=EstadoReserva.EN_ESPERA)
        .order_by("solicitada_en", "id")
        .values_list("id", flat=True)
    )
    return ids.index(reserva.id) + 1

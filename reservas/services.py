"""Capa de dominio: operaciones sobre cupos (ADR 0001, secciones 4.1, 7 y 8.2).

Todas las operaciones que cambian cupos (solicitar, cancelar, retirar y cerrar)
siguen el mismo patrón:

1. Abrir la transacción.
2. Bloquear el turno con ``SELECT ... FOR UPDATE`` (serializa las operaciones
   de ese turno sin afectar a los demás).
3. Validar el estado actual (releyendo la reserva bajo el bloqueo).
4. Aplicar el cambio.
5. Registrar el evento en la bitácora.
6. Confirmar (commit).

La reasignación ocurre en la MISMA transacción que la cancelación
(alternativa A). La invariante central es:

    entregados + confirmados pendientes de retiro <= cupos del turno

Las vistas HTML y la API REST solo traducen estas funciones a HTTP: aquí vive
toda regla de negocio.
"""
import logging

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .models import (
    ESTADOS_ACTIVOS,
    Entrega,
    EstadoReserva,
    EstadoTurno,
    Estudiante,
    EventoReserva,
    Reserva,
    TipoEvento,
    Turno,
)

# Orden determinista de la lista de espera (ADR 0001, 7.2).
ORDEN_ESPERA = ("solicitada_en", "id")

logger = logging.getLogger("reservas.dominio")


# ---------------------------------------------------------------------------
# Errores de dominio (las capas HTTP los traducen a códigos de estado)
# ---------------------------------------------------------------------------
class ErrorDeDominio(Exception):
    """Regla de negocio incumplida (API: 422)."""

    codigo = "error_dominio"

    def __init__(self, mensaje, codigo=None, **datos):
        self.mensaje = mensaje
        if codigo:
            self.codigo = codigo
        self.datos = datos
        super().__init__(mensaje)


class TurnoNoDisponible(ErrorDeDominio):
    """El turno está cerrado o ya inició (ADR 0001, 7.3). API: 422."""

    codigo = "turno_no_disponible"


class Conflicto(ErrorDeDominio):
    """Operación incompatible con el estado actual (API: 409)."""

    codigo = "conflicto"


class NoEncontrado(ErrorDeDominio):
    """El recurso no existe o no pertenece al solicitante (API: 404).

    Se usa también para reservas ajenas, para no revelar que existen.
    """

    codigo = "no_encontrado"


# ---------------------------------------------------------------------------
# Utilidades internas
# ---------------------------------------------------------------------------
def _lock_turno(turno_id):
    """Bloquea la fila del turno para serializar sus operaciones."""
    try:
        return Turno.objects.select_for_update().get(pk=turno_id)
    except Turno.DoesNotExist:
        raise NoEncontrado("El turno no existe.") from None


def _turno_id_de_reserva(reserva_id):
    """Lee (sin bloquear) el turno de una reserva para poder bloquearlo primero."""
    turno_id = Reserva.objects.filter(pk=reserva_id).values_list("turno_id", flat=True).first()
    if turno_id is None:
        raise NoEncontrado("La reserva no existe.")
    return turno_id


def _registrar_evento(reserva, tipo, actor=None, reserva_relacionada=None):
    EventoReserva.objects.create(
        reserva=reserva,
        tipo=tipo,
        ocurrido_en=timezone.now(),
        actor=actor,
        reserva_relacionada=reserva_relacionada,
    )
    # El log se emite solo si la transacción se confirma: nunca registra un
    # cambio que luego se deshizo (p. ej. una solicitud duplicada).
    campos = {
        "evento": tipo,
        "reserva_id": reserva.pk,
        "turno_id": reserva.turno_id,
        "reserva_relacionada_id": getattr(reserva_relacionada, "pk", None),
    }
    transaction.on_commit(lambda: logger.info("evento %s reserva=%s", tipo, reserva.pk, extra=campos))


def _ocupados(turno):
    """Entregados + confirmados pendientes de retiro (cupos ocupados)."""
    return Reserva.objects.filter(
        turno=turno, estado__in=(EstadoReserva.ENTREGADA, EstadoReserva.CONFIRMADA)
    ).count()


# ---------------------------------------------------------------------------
# Operaciones que cambian cupos (bajo bloqueo del turno)
# ---------------------------------------------------------------------------
def solicitar_cupo(*, turno_id, estudiante_id, actor=None):
    """Solicita un cupo. Confirma si hay espacio; si no, entra a la lista de espera.

    Reglas: una sola solicitud activa por turno; no se aceptan solicitudes si el
    turno está cerrado o ya inició (7.3). Volver a pedir tras cancelar crea una
    reserva nueva que va al final de la fila.
    """
    with transaction.atomic():
        turno = _lock_turno(turno_id)
        if turno.estado != EstadoTurno.ABIERTO:
            raise TurnoNoDisponible("El turno está cerrado.")
        if turno.iniciado:
            raise TurnoNoDisponible("El turno ya inició; no admite solicitudes.")

        try:
            estudiante = Estudiante.objects.get(pk=estudiante_id)
        except Estudiante.DoesNotExist:
            raise NoEncontrado("El estudiante no existe.") from None

        activa = (
            Reserva.objects.filter(turno=turno, estudiante=estudiante, estado__in=ESTADOS_ACTIVOS)
            .values_list("id", flat=True)
            .first()
        )
        if activa is not None:
            raise Conflicto(
                "Ya tienes una solicitud activa para este turno.", reserva_id=activa
            )

        ahora = timezone.now()
        try:
            with transaction.atomic():
                reserva = Reserva.objects.create(
                    turno=turno,
                    estudiante=estudiante,
                    estado=EstadoReserva.EN_ESPERA,
                    solicitada_en=ahora,
                )
        except IntegrityError:
            # Respaldo del índice único parcial ante cualquier carrera residual.
            raise Conflicto("Ya tienes una solicitud activa para este turno.") from None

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

    Orden determinista: ``ORDER BY solicitada_en, id`` (7.2). El evento
    ``CUPO_REASIGNADO`` apunta a la reserva cancelada que liberó el cupo.
    Solo promueve si realmente hay un cupo libre (defensa de la invariante).
    """
    if _ocupados(turno) >= turno.cupos_totales:
        return None

    siguiente = (
        Reserva.objects.filter(turno=turno, estado=EstadoReserva.EN_ESPERA)
        .select_for_update()
        .order_by(*ORDEN_ESPERA)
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


def cancelar_reserva(*, reserva_id, estudiante_id, actor=None):
    """Cancela una reserva del estudiante titular (7.3).

    - Ajena o inexistente: ``NoEncontrado`` (no se revela su existencia).
    - CONFIRMADA: se cancela y se reasigna el cupo en la misma transacción.
    - EN_ESPERA: se cancela sin reasignar.
    - CANCELADA: idempotente, sin cambios ni eventos nuevos.
    - ENTREGADA o EXPIRADA: ``Conflicto``.
    """
    with transaction.atomic():
        turno = _lock_turno(_turno_id_de_reserva(reserva_id))
        reserva = Reserva.objects.get(pk=reserva_id)
        if reserva.estudiante_id != estudiante_id:
            raise NoEncontrado("La reserva no existe.")

        estado_previo = reserva.estado

        if estado_previo == EstadoReserva.CANCELADA:
            return reserva  # Idempotente.
        if estado_previo == EstadoReserva.ENTREGADA:
            raise Conflicto("No se puede cancelar una reserva ya entregada.")
        if estado_previo == EstadoReserva.EXPIRADA:
            raise Conflicto("La reserva expiró al cerrar el turno.")

        reserva.estado = EstadoReserva.CANCELADA
        reserva.save(update_fields=["estado"])
        _registrar_evento(reserva, TipoEvento.CANCELADA, actor=actor)

        if estado_previo == EstadoReserva.CONFIRMADA:
            promover_siguiente(turno=turno, reserva_cancelada=reserva, actor=actor)

        return reserva


def registrar_retiro(*, reserva_id, personal=None):
    """Registra el retiro de un almuerzo. Idempotente: retirar dos veces no suma entregas."""
    with transaction.atomic():
        _lock_turno(_turno_id_de_reserva(reserva_id))
        reserva = Reserva.objects.get(pk=reserva_id)

        if reserva.estado == EstadoReserva.ENTREGADA:
            return reserva  # Idempotente.
        if reserva.estado != EstadoReserva.CONFIRMADA:
            raise Conflicto("Solo se puede retirar una reserva confirmada.")

        reserva.estado = EstadoReserva.ENTREGADA
        reserva.save(update_fields=["estado"])
        Entrega.objects.create(reserva=reserva, entregada_en=timezone.now(), registrada_por=personal)
        _registrar_evento(reserva, TipoEvento.ENTREGADA, actor=personal)
        return reserva


def cerrar_turno(*, turno_id, actor=None):
    """Cierra el turno: no admite más solicitudes y la lista de espera expira (7.3).

    Las reservas CONFIRMADA siguen pendientes de retiro. Es idempotente: cerrar
    un turno ya cerrado no cambia nada. Devuelve ``(turno, n_expiradas)``.
    """
    with transaction.atomic():
        turno = _lock_turno(turno_id)
        if turno.estado == EstadoTurno.CERRADO:
            return turno, 0

        expiradas = list(
            Reserva.objects.filter(turno=turno, estado=EstadoReserva.EN_ESPERA)
            .select_for_update()
            .order_by(*ORDEN_ESPERA)
        )
        for reserva in expiradas:
            reserva.estado = EstadoReserva.EXPIRADA
            reserva.save(update_fields=["estado"])
            _registrar_evento(reserva, TipoEvento.EXPIRADA, actor=actor)

        turno.estado = EstadoTurno.CERRADO
        turno.cerrado_en = timezone.now()
        turno.save(update_fields=["estado", "cerrado_en"])
        return turno, len(expiradas)


# ---------------------------------------------------------------------------
# Consultas (valores calculados, no almacenados: ADR 0001, 8.1)
# ---------------------------------------------------------------------------
def posicion_en_espera(reserva):
    """Posición (1-based) de una reserva EN_ESPERA dentro de su lista (orden 7.2)."""
    if reserva.estado != EstadoReserva.EN_ESPERA:
        return None
    antes = Q(solicitada_en__lt=reserva.solicitada_en) | Q(
        solicitada_en=reserva.solicitada_en, id__lt=reserva.id
    )
    return (
        Reserva.objects.filter(turno_id=reserva.turno_id, estado=EstadoReserva.EN_ESPERA)
        .filter(antes)
        .count()
        + 1
    )


def resumen_tablero(turno):
    """Datos del tablero del personal para un turno (una sola fuente para HTML y API)."""
    base = Reserva.objects.filter(turno=turno).select_related("estudiante", "entrega")
    entregados = list(base.filter(estado=EstadoReserva.ENTREGADA).order_by(*ORDEN_ESPERA))
    pendientes = list(base.filter(estado=EstadoReserva.CONFIRMADA).order_by(*ORDEN_ESPERA))
    espera = list(base.filter(estado=EstadoReserva.EN_ESPERA).order_by(*ORDEN_ESPERA))
    reasignaciones = list(
        EventoReserva.objects.filter(reserva__turno=turno, tipo=TipoEvento.CUPO_REASIGNADO)
        .select_related("reserva__estudiante", "reserva_relacionada__estudiante")
        .order_by("ocurrido_en", "id")
    )
    ocupados = len(entregados) + len(pendientes)
    return {
        "turno": turno,
        "entregados": entregados,
        "pendientes": pendientes,
        "espera": espera,
        "reasignaciones": reasignaciones,
        "ocupados": ocupados,
        "cupos_libres": turno.cupos_totales - ocupados,
        "cumple_invariante": ocupados <= turno.cupos_totales,
    }

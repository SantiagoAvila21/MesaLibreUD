"""Vistas de estudiante y personal (ADR 0001, sección 2).

Los roles se manejan con grupos de Django: ``Administrador`` (crea turnos desde
el admin), ``Estudiante`` (solicita/consulta/cancela) y ``Personal`` (retiros y
tablero). No hay tabla propia de roles.
"""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import services
from .models import (
    ESTADOS_ACTIVOS,
    EstadoReserva,
    EstadoTurno,
    Estudiante,
    Reserva,
    Turno,
)


def grupo_requerido(*nombres_grupo):
    """Restringe una vista a usuarios que pertenezcan a alguno de los grupos dados."""

    def decorador(view):
        @wraps(view)
        @login_required
        def _wrapper(request, *args, **kwargs):
            if request.user.is_superuser or request.user.groups.filter(
                name__in=nombres_grupo
            ).exists():
                return view(request, *args, **kwargs)
            raise PermissionDenied

        return _wrapper

    return decorador


# ---------------------------------------------------------------------------
# Página de inicio: redirige según el rol
# ---------------------------------------------------------------------------
@login_required
def home(request):
    user = request.user
    if user.is_superuser or user.groups.filter(name="Administrador").exists():
        return redirect("admin:index")
    if user.groups.filter(name="Personal").exists():
        return redirect("personal_home")
    return redirect("estudiante_home")


# ---------------------------------------------------------------------------
# Estudiante
# ---------------------------------------------------------------------------
@grupo_requerido("Estudiante")
def home_estudiante(request):
    estudiante = get_object_or_404(Estudiante, usuario=request.user)

    turnos_abiertos = list(
        Turno.objects.filter(estado=EstadoTurno.ABIERTO).order_by("fecha", "hora")
    )

    # Solo las solicitudes ACTIVAS bloquean un nuevo cupo; las canceladas o
    # expiradas quedan en el historial y permiten volver a solicitar (7.3).
    mis_reservas_activas = (
        Reserva.objects.filter(estudiante=estudiante, estado__in=ESTADOS_ACTIVOS)
        .select_related("turno")
        .order_by("-solicitada_en", "-id")
    )
    activa_por_turno = {r.turno_id: r for r in mis_reservas_activas}

    historial = (
        Reserva.objects.filter(estudiante=estudiante)
        .select_related("turno")
        .order_by("-solicitada_en", "-id")
    )

    for turno in turnos_abiertos:
        turno.mi_reserva = activa_por_turno.get(turno.id)
        turno.mi_posicion = (
            services.posicion_en_espera(turno.mi_reserva) if turno.mi_reserva else None
        )

    context = {
        "estudiante": estudiante,
        "turnos_abiertos": turnos_abiertos,
        "historial": historial,
    }
    return render(request, "reservas/estudiante/home.html", context)


@grupo_requerido("Estudiante")
@require_POST
def solicitar(request, turno_id):
    estudiante = get_object_or_404(Estudiante, usuario=request.user)
    try:
        reserva = services.solicitar_cupo(
            turno_id=turno_id, estudiante_id=estudiante.id, actor=request.user
        )
    except services.ErrorDeDominio as exc:
        messages.error(request, exc.mensaje)
    else:
        estado = "confirmada" if reserva.estado == EstadoReserva.CONFIRMADA else "en espera"
        messages.success(request, f"Solicitud registrada: {estado}.")
    return redirect("estudiante_home")


@grupo_requerido("Estudiante")
@require_POST
def cancelar(request, reserva_id):
    estudiante = get_object_or_404(Estudiante, usuario=request.user)
    # Solo el titular cancela (7.3): una reserva ajena responde 404.
    reserva = get_object_or_404(Reserva, pk=reserva_id, estudiante=estudiante)
    try:
        services.cancelar_reserva(
            reserva_id=reserva.id, estudiante_id=estudiante.id, actor=request.user
        )
    except services.ErrorDeDominio as exc:
        messages.error(request, exc.mensaje)
    else:
        messages.success(request, "Reserva cancelada.")
    return redirect("estudiante_home")


@grupo_requerido("Estudiante")
def detalle_reserva(request, reserva_id):
    estudiante = get_object_or_404(Estudiante, usuario=request.user)
    reserva = get_object_or_404(
        Reserva.objects.select_related("turno", "estudiante"), pk=reserva_id, estudiante=estudiante
    )
    eventos = reserva.eventos.select_related("reserva_relacionada__estudiante").order_by(
        "ocurrido_en", "id"
    )
    context = {
        "reserva": reserva,
        "posicion": services.posicion_en_espera(reserva),
        "eventos": eventos,
    }
    return render(request, "reservas/estudiante/detalle.html", context)


# ---------------------------------------------------------------------------
# Personal del comedor
# ---------------------------------------------------------------------------
@grupo_requerido("Personal")
def home_personal(request):
    turnos = Turno.objects.all().order_by("fecha", "hora")
    return render(request, "reservas/personal/home.html", {"turnos": turnos})


@grupo_requerido("Personal")
def tablero(request, turno_id):
    turno = get_object_or_404(Turno, pk=turno_id)
    return render(request, "reservas/personal/tablero.html", services.resumen_tablero(turno))


@grupo_requerido("Personal")
@require_POST
def cerrar_turno(request, turno_id):
    try:
        _, expiradas = services.cerrar_turno(turno_id=turno_id, actor=request.user)
    except services.ErrorDeDominio as exc:
        messages.error(request, exc.mensaje)
    else:
        messages.success(
            request, f"Turno cerrado. Reservas en espera expiradas: {expiradas}."
        )
    return redirect("personal_tablero", turno_id=turno_id)


def _volver(request, por_defecto):
    """Redirige a la página anterior solo si es de este mismo sitio (evita open redirect)."""
    destino = request.META.get("HTTP_REFERER")
    if destino and url_has_allowed_host_and_scheme(
        destino, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(destino)
    return redirect(por_defecto)


@grupo_requerido("Personal")
@require_POST
def retirar(request, reserva_id):
    try:
        services.registrar_retiro(reserva_id=reserva_id, personal=request.user)
    except services.ErrorDeDominio as exc:
        messages.error(request, exc.mensaje)
    else:
        messages.success(request, "Retiro registrado.")
    return _volver(request, "personal_home")

"""Permisos por rol (grupos de Django, ADR 0001 §2)."""
from rest_framework.permissions import BasePermission


def _en_grupo(user, *grupos):
    return bool(
        user
        and user.is_authenticated
        and (user.is_superuser or user.groups.filter(name__in=grupos).exists())
    )


class EsEstudiante(BasePermission):
    message = "Solo los estudiantes pueden realizar esta acción."

    def has_permission(self, request, view):
        return _en_grupo(request.user, "Estudiante") and hasattr(request.user, "perfil_estudiante")


class EsPersonal(BasePermission):
    """Personal del comedor: registra retiros."""

    message = "Solo el personal del comedor puede realizar esta acción."

    def has_permission(self, request, view):
        return _en_grupo(request.user, "Personal")


class EsPersonalOAdministrador(BasePermission):
    """Tablero y cierre del turno."""

    message = "Solo el personal o un administrador pueden realizar esta acción."

    def has_permission(self, request, view):
        return _en_grupo(request.user, "Personal", "Administrador")


class EsAdministrador(BasePermission):
    message = "Solo un administrador puede crear turnos."

    def has_permission(self, request, view):
        return _en_grupo(request.user, "Administrador")

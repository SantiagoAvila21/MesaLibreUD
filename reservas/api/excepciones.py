"""Traducción uniforme de errores a JSON: ``{"codigo": "...", "detalle": "..."}``.

Errores de dominio (ADR 0001 §7.1 y §10):

- ``NoEncontrado``      -> 404 (incluye reservas ajenas: no se revela su existencia)
- ``Conflicto``         -> 409 (estado incompatible; p. ej. ya tiene una activa)
- ``TurnoNoDisponible`` -> 422 (turno cerrado o ya iniciado)
- ``ErrorDeDominio``    -> 422 (otra regla de negocio)

Degradación controlada (Fase 5b): si PostgreSQL no responde, 503 con
``Retry-After`` en lugar de un 500 opaco (el detalle queda solo en el log).
"""
import logging

from django.core.exceptions import PermissionDenied
from django.db import InterfaceError, OperationalError
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler

from reservas import services

logger = logging.getLogger(__name__)

_ESTADO_POR_ERROR = (
    (services.NoEncontrado, status.HTTP_404_NOT_FOUND),
    (services.Conflicto, status.HTTP_409_CONFLICT),
    (services.ErrorDeDominio, status.HTTP_422_UNPROCESSABLE_ENTITY),
)

_CODIGO_POR_EXCEPCION = {
    exceptions.NotAuthenticated: "no_autenticado",
    exceptions.AuthenticationFailed: "autenticacion_fallida",
    exceptions.PermissionDenied: "sin_permiso",
    exceptions.NotFound: "no_encontrado",
    exceptions.MethodNotAllowed: "metodo_no_permitido",
    exceptions.ValidationError: "validacion",
    exceptions.ParseError: "json_invalido",
    exceptions.Throttled: "demasiadas_solicitudes",
    exceptions.UnsupportedMediaType: "tipo_no_soportado",
}


def manejar_excepcion(exc, context):
    if isinstance(exc, services.ErrorDeDominio):
        codigo_http = next(c for tipo, c in _ESTADO_POR_ERROR if isinstance(exc, tipo))
        return Response({"codigo": exc.codigo, "detalle": exc.mensaje, **exc.datos}, status=codigo_http)

    if isinstance(exc, OperationalError | InterfaceError):
        logger.error("Base de datos no disponible", exc_info=exc)
        return Response(
            {"codigo": "servicio_no_disponible", "detalle": "Servicio no disponible temporalmente. Reintenta."},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
            headers={"Retry-After": "5"},
        )

    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, PermissionDenied):
        exc = exceptions.PermissionDenied()

    respuesta = exception_handler(exc, context)
    if respuesta is None:
        return None  # Error no controlado: 500 estándar (y queda en el log).

    codigo = next(
        (c for tipo, c in _CODIGO_POR_EXCEPCION.items() if isinstance(exc, tipo)), "error"
    )
    if isinstance(exc, exceptions.ValidationError):
        respuesta.data = {"codigo": codigo, "detalle": "Datos inválidos.", "errores": respuesta.data}
    else:
        detalle = respuesta.data.get("detail", str(exc)) if isinstance(respuesta.data, dict) else str(exc)
        respuesta.data = {"codigo": codigo, "detalle": str(detalle)}
    return respuesta

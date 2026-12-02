"""Observabilidad (Fase 5b): id de petición, registro de acceso y logs en JSON.

- ``MiddlewareObservabilidad``: toma el ``X-Request-ID`` que pone Nginx (o
  genera uno si falta o no es válido), lo deja disponible para todos los logs
  de esa petición, lo devuelve en la respuesta y escribe una línea por
  petición en el logger ``mesalibre.peticiones`` con método, ruta, estado,
  duración y usuario.
- ``FiltroRequestId``: añade ``request_id`` a cada registro de log.
- ``FormateadorJSON``: una línea JSON por registro (la recoge Docker y se
  consulta con ``docker compose logs`` + ``jq``).

El id se valida para evitar inyección en los logs (saltos de línea, texto
arbitrario): solo letras, dígitos y guiones, hasta 64 caracteres.
"""
import contextvars
import json
import logging
import re
import time
import uuid
from datetime import UTC, datetime

_request_id = contextvars.ContextVar("request_id", default="-")
_ID_VALIDO = re.compile(r"^[A-Za-z0-9-]{8,64}$")
logger_peticiones = logging.getLogger("mesalibre.peticiones")

# Atributos estándar de LogRecord: lo que no esté aquí es un campo "extra".
_ESTANDAR = set(vars(logging.LogRecord("", 0, "", 0, "", None, None))) | {"message", "asctime"}


def request_id_actual():
    return _request_id.get()


def _id_de(request):
    entrante = request.META.get("HTTP_X_REQUEST_ID", "")
    return entrante if _ID_VALIDO.match(entrante) else uuid.uuid4().hex


class MiddlewareObservabilidad:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        rid = _id_de(request)
        token = _request_id.set(rid)
        request.request_id = rid
        inicio = time.perf_counter()
        try:
            response = self.get_response(request)
            duracion_ms = round((time.perf_counter() - inicio) * 1000, 1)
            response["X-Request-ID"] = rid
            usuario = getattr(request, "user", None)
            estado = response.status_code
            nivel = logging.ERROR if estado >= 500 else logging.WARNING if estado >= 400 else logging.INFO
            logger_peticiones.log(
                nivel,
                "%s %s %s",
                request.method,
                request.path,
                estado,
                extra={
                    "request_id": rid,
                    "metodo": request.method,
                    "ruta": request.path,
                    "estado": estado,
                    "duracion_ms": duracion_ms,
                    "usuario_id": usuario.pk if usuario is not None and usuario.is_authenticated else None,
                },
            )
            return response
        finally:
            _request_id.reset(token)


class FiltroRequestId(logging.Filter):
    def filter(self, record):
        if not hasattr(record, "request_id"):
            record.request_id = _request_id.get()
        return True


class FormateadorJSON(logging.Formatter):
    def format(self, record):
        datos = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "nivel": record.levelname,
            "logger": record.name,
            "mensaje": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        for clave, valor in vars(record).items():
            if clave not in _ESTANDAR and clave not in datos:
                datos[clave] = valor
        if record.exc_info:
            datos["excepcion"] = self.formatException(record.exc_info)
        return json.dumps(datos, ensure_ascii=False, default=str)

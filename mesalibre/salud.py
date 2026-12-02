"""Sondas de salud para Docker, Nginx y el monitoreo (ADR 0001 §10).

- ``/healthz``: el proceso responde (liveness). No toca la base de datos.
  Incluye ``version`` (commit desplegado, variable ``GIT_SHA`` de la imagen)
  para relacionar lo que corre en producción con un commit de Git.
- ``/readyz``: la base de datos responde (readiness). 503 si no.
"""
import logging
import os

from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

logger = logging.getLogger(__name__)


@never_cache
@require_GET
def healthz(request):
    return JsonResponse({"estado": "ok", "version": os.environ.get("GIT_SHA", "local")})


@never_cache
@require_GET
def readyz(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:  # noqa: BLE001 - cualquier fallo de BD = no listo
        logger.exception("readyz: la base de datos no responde")
        return JsonResponse({"estado": "error", "bd": "sin_conexion"}, status=503)
    return JsonResponse({"estado": "ok", "bd": "ok"})

"""Pruebas de arquitectura (RA4): límites entre capas verificados sobre el código.

Capas (ADR 0001 §8.2 y §10):

    HTTP (views.py, api/, admin.py)  ──llama──▶  dominio (services.py)  ──usa──▶  datos (models.py)

- El dominio no depende de la capa HTTP: se puede probar y reutilizar sin
  Django REST Framework ni vistas.
- La capa HTTP nunca cambia el estado de una reserva ni crea entregas o
  eventos: todo pasa por ``services.py``, que toma el bloqueo del turno.

Se analiza el código fuente con ``ast`` (sin ejecutarlo), así una violación
futura rompe la suite aunque no haya una prueba funcional que la recorra.
"""
import ast
from pathlib import Path

from django.contrib import admin
from django.test import SimpleTestCase

from reservas.models import Entrega, EventoReserva, Reserva

from .base import EvidenciaMixin

APP = Path(__file__).resolve().parent.parent
DOMINIO = ["models.py", "services.py", "invariante.py"]
HTTP = ["views.py", "admin.py", *sorted(str(p.relative_to(APP)) for p in (APP / "api").glob("*.py"))]
IMPORTS_PROHIBIDOS_EN_DOMINIO = (
    "reservas.views",
    "reservas.api",
    "rest_framework",
    "django.http",
    "django.shortcuts",
    "django.template",
    "drf_spectacular",
)
MODELOS_DE_ESTADO = {"Reserva", "Entrega", "EventoReserva"}
ESCRITURAS = {"create", "update", "bulk_create", "bulk_update", "update_or_create", "get_or_create", "delete"}


def arbol(relativo):
    return ast.parse((APP / relativo).read_text(encoding="utf-8"), filename=relativo)


def modulos_importados(tree):
    for nodo in ast.walk(tree):
        if isinstance(nodo, ast.Import):
            yield from (a.name for a in nodo.names)
        elif isinstance(nodo, ast.ImportFrom):
            base = ("reservas." if nodo.level else "") + (nodo.module or "")
            yield base
            if nodo.level and not nodo.module:  # from . import views
                yield from (f"reservas.{a.name}" for a in nodo.names)


def nombre_base(expr):
    """Reserva.objects.filter(...).update → 'Reserva'."""
    while isinstance(expr, ast.Attribute | ast.Call | ast.Subscript):
        expr = expr.func if isinstance(expr, ast.Call) else expr.value
    return expr.id if isinstance(expr, ast.Name) else None


def escrituras_de_estado(tree):
    hallazgos = []
    for nodo in ast.walk(tree):
        destinos = nodo.targets if isinstance(nodo, ast.Assign) else [nodo.target] if isinstance(nodo, ast.AugAssign | ast.AnnAssign) else []
        for d in destinos:
            if isinstance(d, ast.Attribute) and d.attr in ("estado", "confirmada_en"):
                hallazgos.append(f"línea {nodo.lineno}: asigna .{d.attr}")
        if isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute) and nodo.func.attr in ESCRITURAS:
            if nombre_base(nodo.func) in MODELOS_DE_ESTADO:
                hallazgos.append(f"línea {nodo.lineno}: {nombre_base(nodo.func)}...{nodo.func.attr}()")
    return hallazgos


class ArquitecturaTests(EvidenciaMixin, SimpleTestCase):
    def test_m01_dominio_no_depende_de_http(self):
        """M01 · El dominio (models, services, invariante) no importa nada de la capa HTTP.

        Requisito: R21 (RA4: dirección de las dependencias)
        Entrada: imports de reservas/models.py, services.py e invariante.py (análisis con ast).
        Esperado: ninguno empieza por reservas.views, reservas.api, rest_framework, django.http,
        django.shortcuts, django.template ni drf_spectacular.
        """
        violaciones = {
            archivo: [m for m in modulos_importados(arbol(archivo)) if m.startswith(IMPORTS_PROHIBIDOS_EN_DOMINIO)]
            for archivo in DOMINIO
        }
        violaciones = {a: v for a, v in violaciones.items() if v}
        self.obtenido(archivos=DOMINIO, violaciones=violaciones)
        self.assertEqual(violaciones, {})

    def test_m02_http_no_escribe_estado_de_reservas(self):
        """M02 · Las vistas, la API y el admin no cambian estados ni crean entregas o eventos.

        Requisito: R21 (RA4; ADR 0001 §8.2: toda escritura de cupos pasa por services y su bloqueo)
        Entrada: views.py, admin.py y reservas/api/*.py (análisis con ast).
        Esperado: 0 asignaciones a .estado/.confirmada_en y 0 llamadas create/update/delete sobre
        Reserva, Entrega o EventoReserva; views.py y api/views.py usan services.
        """
        violaciones = {a: escrituras_de_estado(arbol(a)) for a in HTTP}
        violaciones = {a: v for a, v in violaciones.items() if v}
        usan_services = {
            a: any(m in ("reservas.services", "reservas") for m in modulos_importados(arbol(a)))
            for a in ("views.py", str(Path("api") / "views.py"))
        }
        self.obtenido(archivos=HTTP, violaciones=violaciones, usan_services=usan_services)
        self.assertEqual(violaciones, {})
        self.assertTrue(all(usan_services.values()))

    def test_m03_admin_no_salta_el_dominio(self):
        """M03 · El panel de administración no permite saltarse el dominio ni reescribir la bitácora.

        Requisito: R21 (RA4) · R10 (invariante)
        Entrada: configuración registrada en django.contrib.admin.
        Esperado: estado de Reserva de solo lectura; no se crean entregas ni eventos a mano;
        la bitácora EventoReserva no se edita ni se borra.
        """
        reserva, entrega, evento = (admin.site._registry[m] for m in (Reserva, Entrega, EventoReserva))
        sin_peticion = None
        resultado = {
            "reserva_estado_solo_lectura": "estado" in reserva.readonly_fields,
            "entrega_alta_manual": entrega.has_add_permission(sin_peticion),
            "evento_alta": evento.has_add_permission(sin_peticion),
            "evento_edicion": evento.has_change_permission(sin_peticion),
            "evento_borrado": evento.has_delete_permission(sin_peticion),
        }
        self.obtenido(**resultado)
        self.assertEqual(
            resultado,
            {
                "reserva_estado_solo_lectura": True,
                "entrega_alta_manual": False,
                "evento_alta": False,
                "evento_edicion": False,
                "evento_borrado": False,
            },
        )

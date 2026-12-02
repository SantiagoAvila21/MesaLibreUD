"""Utilidades compartidas por las pruebas.

Convención (ver docs/pruebas/PLAN_DE_PRUEBAS.md): el docstring de cada prueba
empieza con su ID (U01, I02, C03...) e incluye las líneas ``Requisito:``,
``Entrada:`` y ``Esperado:``. Lo obtenido se registra con ``self.obtenido(...)``
para que aparezca en el informe de ejecución.
"""
from datetime import date, time

from django.contrib.auth.models import Group, User
from django.test import TestCase, TransactionTestCase

from reservas.models import EstadoReserva, EstadoTurno, Estudiante, Reserva, Turno

NOMBRES_GRUPOS = ("Administrador", "Estudiante", "Personal")
CONTRASENA = "demo12345"


class EvidenciaMixin:
    """Permite registrar los valores obtenidos que irán al informe."""

    def obtenido(self, **valores):
        self._obtenido = {**getattr(self, "_obtenido", {}), **valores}

    @staticmethod
    def estados(*reservas):
        """Estados actuales (releídos de la BD) de varias reservas, en orden."""
        return [Reserva.objects.get(pk=r.pk).estado for r in reservas]


def crear_estudiante(username, codigo, nombre):
    user = User.objects.create_user(username=username, password=CONTRASENA)
    user.groups.add(Group.objects.get_or_create(name="Estudiante")[0])
    return Estudiante.objects.create(usuario=user, codigo=codigo, nombre=nombre)


def crear_usuario(username, grupo):
    user = User.objects.create_user(username=username, password=CONTRASENA)
    user.groups.add(Group.objects.get_or_create(name=grupo)[0])
    return user


def crear_turno(cupos=2, estado=EstadoTurno.ABIERTO, fecha=date(2030, 1, 1), hora=time(12, 0)):
    # Fecha fija futura por defecto: el turno admite solicitudes.
    return Turno.objects.create(fecha=fecha, hora=hora, cupos_totales=cupos, estado=estado)


class BaseReservasTestCase(EvidenciaMixin, TestCase):
    """Crea los grupos, los estudiantes de la ficha (Ana, Bruno, Camila) y el personal."""

    @classmethod
    def setUpTestData(cls):
        for nombre in NOMBRES_GRUPOS:
            Group.objects.get_or_create(name=nombre)
        cls.ana = crear_estudiante("ana", "A0001", "Ana")
        cls.bruno = crear_estudiante("bruno", "A0002", "Bruno")
        cls.camila = crear_estudiante("camila", "A0003", "Camila")
        cls.personal = crear_usuario("personal", "Personal")
        cls.admin = crear_usuario("admin_pruebas", "Administrador")

    @staticmethod
    def crear_turno(cupos=2, estado=EstadoTurno.ABIERTO, **kwargs):
        return crear_turno(cupos=cupos, estado=estado, **kwargs)


class BaseConcurrenciaTestCase(EvidenciaMixin, TransactionTestCase):
    """Para pruebas con hilos: cada hilo usa su propia conexión y transacción reales."""

    def setUp(self):
        for nombre in NOMBRES_GRUPOS:
            Group.objects.get_or_create(name=nombre)
        self.personal = crear_usuario("personal", "Personal")


__all__ = [
    "BaseConcurrenciaTestCase",
    "BaseReservasTestCase",
    "CONTRASENA",
    "EstadoReserva",
    "EvidenciaMixin",
    "crear_estudiante",
    "crear_turno",
    "crear_usuario",
]

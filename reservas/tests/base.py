"""Utilidades compartidas por las pruebas."""
from datetime import date, time

from django.contrib.auth.models import Group, User
from django.test import TestCase

from reservas.models import EstadoTurno, Estudiante, Turno

NOMBRES_GRUPOS = ("Administrador", "Estudiante", "Personal")


class BaseReservasTestCase(TestCase):
    """Crea los grupos y los estudiantes demo (Ana, Bruno, Camila) y personal."""

    @classmethod
    def setUpTestData(cls):
        for nombre in NOMBRES_GRUPOS:
            Group.objects.get_or_create(name=nombre)

        cls.ana = cls._crear_estudiante("ana", "A0001", "Ana")
        cls.bruno = cls._crear_estudiante("bruno", "A0002", "Bruno")
        cls.camila = cls._crear_estudiante("camila", "A0003", "Camila")
        cls.personal = cls._crear_usuario("personal", "Personal")

    @classmethod
    def _crear_estudiante(cls, username, codigo, nombre):
        user = User.objects.create_user(username=username, password="demo12345")
        user.groups.add(Group.objects.get(name="Estudiante"))
        return Estudiante.objects.create(usuario=user, codigo=codigo, nombre=nombre)

    @classmethod
    def _crear_usuario(cls, username, grupo):
        user = User.objects.create_user(username=username, password="demo12345")
        user.groups.add(Group.objects.get(name=grupo))
        return user

    @staticmethod
    def crear_turno(cupos=2, estado=EstadoTurno.ABIERTO):
        # Fecha fija futura para no chocar con la restricción UNIQUE(fecha, hora).
        return Turno.objects.create(
            fecha=date(2030, 1, 1), hora=time(12, 0), cupos_totales=cupos, estado=estado
        )

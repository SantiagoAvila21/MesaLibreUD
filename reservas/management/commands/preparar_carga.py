"""Prepara los datos del ensayo de escalamiento (Fase 5a).

Crea (o reutiliza) N estudiantes de carga y sus tokens, y turnos NUEVOS en
fechas futuras reservadas para el ensayo (año 2035), borrando los de un
ensayo anterior. Imprime en stdout un JSON con los ids de los turnos y los
tokens (estudiantes y personal) que consume el escenario de k6.

    python manage.py preparar_carga --estudiantes 300 --turnos 4 --cupos 30

El JSON contiene credenciales de usuarios de prueba: no se versiona.
"""
import json
from datetime import date, time

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand
from django.db import transaction
from rest_framework.authtoken.models import Token

from reservas.models import Estudiante, Turno

ANIO_ENSAYO = 2035


class Command(BaseCommand):
    help = "Prepara estudiantes, tokens y turnos para el ensayo de carga (salida JSON)."

    def add_arguments(self, parser):
        parser.add_argument("--estudiantes", type=int, default=300)
        parser.add_argument("--turnos", type=int, default=4)
        parser.add_argument("--cupos", type=int, default=30)
        parser.add_argument("--dia", type=int, default=1, help="Día de enero de 2035 (un día por ensayo).")

    @transaction.atomic
    def handle(self, *args, **opts):
        grupo_est, _ = Group.objects.get_or_create(name="Estudiante")
        grupo_per, _ = Group.objects.get_or_create(name="Personal")

        fecha = date(ANIO_ENSAYO, 1, opts["dia"])
        Turno.objects.filter(fecha=fecha).delete()  # cascada: reservas, eventos y entregas
        turnos = [
            Turno.objects.create(fecha=fecha, hora=time(11 + i // 2, 30 * (i % 2)), cupos_totales=opts["cupos"])
            for i in range(opts["turnos"])
        ]

        tokens = []
        for i in range(opts["estudiantes"]):
            user, creado = User.objects.get_or_create(username=f"carga_{i:04d}")
            if creado:
                user.set_unusable_password()  # solo acceso por token
                user.save()
                user.groups.add(grupo_est)
                Estudiante.objects.create(usuario=user, codigo=f"K{i:05d}", nombre=f"Carga {i}")
            tokens.append(Token.objects.get_or_create(user=user)[0].key)

        personal, creado = User.objects.get_or_create(username="carga_personal")
        if creado:
            personal.set_unusable_password()
            personal.save()
            personal.groups.add(grupo_per)
        datos = {
            "turnos": [t.id for t in turnos],
            "cupos": opts["cupos"],
            "estudiantes": tokens,
            "personal": Token.objects.get_or_create(user=personal)[0].key,
        }
        self.stdout.write(json.dumps(datos))

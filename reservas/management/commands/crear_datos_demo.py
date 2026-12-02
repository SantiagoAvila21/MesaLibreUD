"""Comando de gestión: crea los grupos, usuarios demo y un turno de ejemplo.

Uso:
    python manage.py crear_datos_demo

Es idempotente (usa get_or_create), por lo que puede ejecutarse en cada arranque.
"""
from datetime import date, time, timedelta

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand

from reservas.models import Estudiante, Turno

ESTUDIANTES = [
    ("ana", "A0001", "Ana"),
    ("bruno", "A0002", "Bruno"),
    ("camila", "A0003", "Camila"),
]


class Command(BaseCommand):
    help = "Crea grupos, usuarios demo (Ana, Bruno, Camila, personal y admin) y un turno."

    def handle(self, *args, **options):
        administrador, _ = Group.objects.get_or_create(name="Administrador")
        estudiante_grupo, _ = Group.objects.get_or_create(name="Estudiante")
        personal_grupo, _ = Group.objects.get_or_create(name="Personal")

        # Admin
        admin, creado = User.objects.get_or_create(
            username="admin",
            defaults={"is_staff": True, "is_superuser": True},
        )
        if creado:
            admin.set_password("admin123")
            admin.save()
        admin.groups.add(administrador)

        # Personal
        personal, creado = User.objects.get_or_create(username="personal")
        if creado:
            personal.set_password("personal123")
            personal.save()
        personal.groups.add(personal_grupo)

        # Estudiantes
        for username, codigo, nombre in ESTUDIANTES:
            usuario, creado = User.objects.get_or_create(username=username)
            if creado:
                usuario.set_password("demo12345")
                usuario.save()
            usuario.groups.add(estudiante_grupo)
            Estudiante.objects.get_or_create(
                usuario=usuario, defaults={"codigo": codigo, "nombre": nombre}
            )

        # Turno de ejemplo (mañana al mediodía, 2 cupos) para reproducir la ficha.
        # Mañana y no hoy: los turnos ya iniciados no admiten solicitudes (7.3).
        turno, creado = Turno.objects.get_or_create(
            fecha=date.today() + timedelta(days=1),
            hora=time(12, 0),
            defaults={"cupos_totales": 2},
        )

        self.stdout.write(self.style.SUCCESS("Datos demo creados."))
        self.stdout.write("  admin / admin123 (Administrador)")
        self.stdout.write("  personal / personal123 (Personal)")
        self.stdout.write("  ana, bruno, camila / demo12345 (Estudiantes)")
        self.stdout.write(f"  Turno de ejemplo: {turno}")

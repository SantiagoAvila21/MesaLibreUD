"""Comando de gestión: crea turnos de prueba desde hoy hasta el viernes.

Crea turnos (fecha/hora/cupos variados) para la demostración y, opcionalmente,
siembra reservas de ejemplo para que los tableros tengan datos.

Uso:
    python manage.py crear_turnos_demo            # solo crea turnos
    python manage.py crear_turnos_demo --poblar   # además siembra reservas

Es idempotente: los turnos usan get_or_create y las reservas se siembran solo
en turnos que aún no tienen ninguna.
"""
from datetime import date, time, timedelta

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand

from reservas import services
from reservas.models import EstadoTurno, Estudiante, Turno

# (hora, cupos). El primer horario (2 cupos) reproduce la ficha del ADR 0001.
HORARIOS = [
    (time(11, 0), 2),
    (time(11, 30), 8),
    (time(12, 0), 20),
    (time(12, 30), 15),
    (time(13, 0), 10),
]

# Estudiantes de ejemplo: los 3 de la ficha + genéricos.
NOMBRES_ESTUDIANTES = ["ana", "bruno", "camila"] + [f"est{i}" for i in range(1, 38)]


class Command(BaseCommand):
    help = "Crea turnos de prueba desde hoy hasta el viernes."

    def add_arguments(self, parser):
        parser.add_argument(
            "--poblar",
            action="store_true",
            help="Siembra reservas de ejemplo en los turnos creados.",
        )

    def handle(self, *args, **options):
        hoy = date.today()
        dias_hasta_viernes = (4 - hoy.weekday()) % 7  # 4 = viernes
        viernes = hoy + timedelta(days=dias_hasta_viernes)

        creados = 0
        dia = hoy
        while dia <= viernes:
            for hora, cupos in HORARIOS:
                turno, created = Turno.objects.get_or_create(
                    fecha=dia,
                    hora=hora,
                    defaults={"cupos_totales": cupos, "estado": EstadoTurno.ABIERTO},
                )
                if created:
                    creados += 1
            dia += timedelta(days=1)

        self.stdout.write(
            self.style.SUCCESS(f"Turnos listos: {creados} nuevos (de {hoy} a {viernes}).")
        )

        if options["poblar"]:
            self._poblar()

    def _poblar(self):
        grupo, _ = Group.objects.get_or_create(name="Estudiante")

        estudiantes = []
        for i, username in enumerate(NOMBRES_ESTUDIANTES, start=1):
            user, _ = User.objects.get_or_create(username=username)
            user.set_password("demo12345")
            user.save()
            user.groups.add(grupo)
            estudiante, _ = Estudiante.objects.get_or_create(
                usuario=user,
                defaults={"codigo": f"D{i:03d}", "nombre": username.capitalize()},
            )
            estudiantes.append(estudiante)

        turnos = Turno.objects.filter(estado=EstadoTurno.ABIERTO).order_by("fecha", "hora")
        primer_turno = True
        sembrados = 0

        for turno in turnos:
            if turno.reservas.exists():
                continue  # ya poblado, no repetir

            # Llenar cupos + 3 en lista de espera (hasta el total de estudiantes).
            n = min(turno.cupos_totales + 3, len(estudiantes))
            for estudiante in estudiantes[:n]:
                services.solicitar_cupo(turno_id=turno.id, estudiante_id=estudiante.id)
            sembrados += 1

            # En el primer turno (2 cupos) se reproduce la ficha completa:
            # cancelar a Ana (reasigna a Camila) y retirar a Bruno.
            if primer_turno and turno.cupos_totales == 2:
                ana = turno.reservas.get(estudiante__usuario__username="ana")
                bruno = turno.reservas.get(estudiante__usuario__username="bruno")
                services.cancelar_reserva(reserva_id=ana.id)
                services.registrar_retiro(reserva_id=bruno.id)
                primer_turno = False

        self.stdout.write(
            self.style.SUCCESS(f"Reservas sembradas en {sembrados} turno(s).")
        )

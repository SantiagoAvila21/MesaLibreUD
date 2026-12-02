"""Comando de gestión: crea turnos de prueba desde hoy hasta el viernes.

Crea turnos (fecha/hora/cupos variados) y, opcionalmente, siembra reservas con
una mezcla pensada para la demostración:

- El primer turno (2 cupos) reproduce la ficha del ADR 0001 (cancelar + reasignar
  + retiro), dejando historia rica en el tablero.
- Aproximadamente 1/3 de los turnos quedan VACÍOS (para hacer flujos en vivo).
- 1/3 quedan a la MITAD (con cupos libres para reservar).
- 1/3 quedan LLENOS + lista de espera (para demostrar espera y reasignación).

Ana, Bruno y Camila solo se usan en la ficha; quedan "libres" en el resto de
turnos para que puedas iniciar sesión con ellos y solicitar cupos en vivo.

Uso:
    python manage.py crear_turnos_demo                 # solo crea turnos
    python manage.py crear_turnos_demo --poblar        # además siembra reservas
    python manage.py crear_turnos_demo --reset --poblar  # limpia y vuelve a sembrar

Es idempotente: los turnos usan get_or_create y las reservas se siembran solo en
turnos que aún no tienen ninguna.
"""
from datetime import date, time, timedelta

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand

from reservas import services
from reservas.models import EstadoTurno, Estudiante, Reserva, Turno

# (hora, cupos). El primer horario (2 cupos) reproduce la ficha del ADR 0001.
HORARIOS = [
    (time(11, 0), 2),
    (time(11, 30), 8),
    (time(12, 0), 20),
    (time(12, 30), 15),
    (time(13, 0), 10),
]

# Estudiantes de la ficha y "relleno" para poblar turnos.
FICHA = ["ana", "bruno", "camila"]
FILLER = [f"est{i}" for i in range(1, 38)]  # 37 estudiantes de relleno


class Command(BaseCommand):
    help = "Crea turnos de prueba desde hoy hasta el viernes."

    def add_arguments(self, parser):
        parser.add_argument(
            "--poblar",
            action="store_true",
            help="Siembra reservas de ejemplo en los turnos creados.",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Elimina todos los turnos y reservas antes de sembrar (reinicio limpio).",
        )

    def handle(self, *args, **options):
        if options["reset"]:
            # Cascade: Reserva, EventoReserva y Entrega.
            Turno.objects.all().delete()
            self.stdout.write(
                self.style.WARNING("Datos de demo eliminados (turnos y reservas).")
            )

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

    # ------------------------------------------------------------------
    def _crear_estudiantes(self):
        grupo, _ = Group.objects.get_or_create(name="Estudiante")

        ficha = []
        for i, username in enumerate(FICHA, start=1):
            ficha.append(self._crear_estudiante(grupo, username, codigo=f"D{i:03d}"))

        filler = []
        for i, username in enumerate(FILLER, start=4):
            filler.append(self._crear_estudiante(grupo, username, codigo=f"D{i:03d}"))

        return ficha, filler

    @staticmethod
    def _crear_estudiante(grupo, username, codigo):
        user, _ = User.objects.get_or_create(username=username)
        user.set_password("demo12345")
        user.save()
        user.groups.add(grupo)
        estudiante, _ = Estudiante.objects.get_or_create(
            usuario=user,
            defaults={"codigo": codigo, "nombre": username.capitalize()},
        )
        return estudiante

    # ------------------------------------------------------------------
    def _poblar(self):
        ficha, filler = self._crear_estudiantes()
        # Solo turnos que aún admiten solicitudes (abiertos y no iniciados, 7.3).
        turnos = [
            t
            for t in Turno.objects.filter(estado=EstadoTurno.ABIERTO).order_by("fecha", "hora")
            if t.admite_solicitudes
        ]

        sembrados = 0
        ficha_hecha = Reserva.objects.filter(estudiante__in=ficha).exists()
        for idx, turno in enumerate(turnos):
            if turno.reservas.exists():
                continue  # ya poblado, no repetir

            # 1) Ficha: el primer turno disponible de 2 cupos (reproduce el ADR).
            if not ficha_hecha and turno.cupos_totales == 2:
                self._sembrar_ficha(turno, ficha)
                ficha_hecha = True
                sembrados += 1
                continue

            # 2) Dejar ~1/3 de los turnos vacíos (flujos en vivo).
            if idx % 3 == 1:
                continue

            # 3) Lleno + espera (1/3) o a la mitad con cupos libres (1/3).
            if idx % 3 == 2:
                n = min(turno.cupos_totales + 3, len(filler))
            else:
                n = max(0, turno.cupos_totales // 2)

            for estudiante in filler[:n]:
                services.solicitar_cupo(turno_id=turno.id, estudiante_id=estudiante.id)
            sembrados += 1

        self.stdout.write(
            self.style.SUCCESS(f"Reservas sembradas en {sembrados} turno(s).")
        )

    @staticmethod
    def _sembrar_ficha(turno, ficha):
        ana, bruno, camila = ficha
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=ana.id)
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=bruno.id)
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=camila.id)

        # Ana cancela (Camila recibe el cupo) y Bruno retira.
        ana_r = Reserva.objects.get(turno=turno, estudiante=ana)
        bruno_r = Reserva.objects.get(turno=turno, estudiante=bruno)
        services.cancelar_reserva(reserva_id=ana_r.id, estudiante_id=ana.id)
        services.registrar_retiro(reserva_id=bruno_r.id)

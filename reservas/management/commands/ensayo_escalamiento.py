"""Ensayo de escalamiento: solicitudes simultáneas sobre un turno (ADR 0001, 11.1).

Mide solicitudes/segundo, latencia p95 y errores, y verifica al final que la
invariante (entregados + confirmados <= cupos) se mantiene.

Uso:
    python manage.py ensayo_escalamiento --cupos 100 --solicitudes 500 --hilos 20
"""
import statistics
import threading
import time as reloj
from concurrent.futures import ThreadPoolExecutor
from datetime import date, time, timedelta

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand
from django.db import connection

from reservas import services
from reservas.models import Estudiante, Turno


class Command(BaseCommand):
    help = "Ensayo de escalamiento de solicitudes simultáneas."

    def add_arguments(self, parser):
        parser.add_argument("--cupos", type=int, default=100)
        parser.add_argument("--solicitudes", type=int, default=500)
        parser.add_argument("--hilos", type=int, default=20)

    def handle(self, *args, **options):
        cupos = options["cupos"]
        n_solicitudes = options["solicitudes"]
        n_hilos = options["hilos"]

        grupo, _ = Group.objects.get_or_create(name="Estudiante")

        # Turno limpio para el ensayo (elimina uno previo del mismo día/hora).
        fecha = date.today() + timedelta(days=1)
        hora = time(13, 0)
        Turno.objects.filter(fecha=fecha, hora=hora).delete()
        turno = Turno.objects.create(fecha=fecha, hora=hora, cupos_totales=cupos)

        # Un estudiante por solicitud, para no chocar con la restricción de
        # "una solicitud activa por turno".
        estudiantes = []
        for i in range(n_solicitudes):
            username = f"carga_{i}"
            user, _ = User.objects.get_or_create(username=username)
            user.groups.add(grupo)
            estudiante, _ = Estudiante.objects.get_or_create(
                usuario=user, defaults={"codigo": f"C{i:06d}", "nombre": f"Carga {i}"}
            )
            estudiantes.append(estudiante)

        latencias = []
        errores = 0
        lock = threading.Lock()

        def solicitar(i):
            nonlocal errores
            inicio = reloj.perf_counter()
            try:
                services.solicitar_cupo(turno_id=turno.id, estudiante_id=estudiantes[i].id)
            except Exception:
                with lock:
                    errores += 1
            finally:
                with lock:
                    latencias.append((reloj.perf_counter() - inicio) * 1000)
                # Cada hilo abre su propia conexión: cerrarla evita dejar
                # sesiones colgadas en PostgreSQL al terminar el ensayo.
                connection.close()

        inicio_total = reloj.perf_counter()
        with ThreadPoolExecutor(max_workers=n_hilos) as ex:
            list(ex.map(solicitar, range(n_solicitudes)))
        duracion = reloj.perf_counter() - inicio_total

        p95 = sorted(latencias)[int(len(latencias) * 0.95) - 1] if latencias else 0
        rps = n_solicitudes / duracion if duracion else 0

        turno.refresh_from_db()
        ok = turno.cumple_invariante

        self.stdout.write("Ensayo de escalamiento")
        self.stdout.write(f"  Cupos: {cupos}")
        self.stdout.write(f"  Solicitudes: {n_solicitudes}")
        self.stdout.write(f"  Hilos: {n_hilos}")
        self.stdout.write(f"  Duración: {duracion:.3f} s")
        self.stdout.write(f"  Solicitudes/s: {rps:.1f}")
        self.stdout.write(f"  Latencia p95: {p95:.2f} ms")
        self.stdout.write(f"  Errores: {errores}")
        self.stdout.write(
            f"  Invariante ({turno.ocupados} <= {cupos}): "
            f"{'OK' if ok else 'VIOLADA'}"
        )
        self.stdout.write(f"  Confirmadas: {turno.pendientes_retiro}")
        self.stdout.write(f"  En espera: {turno.en_espera.count()}")

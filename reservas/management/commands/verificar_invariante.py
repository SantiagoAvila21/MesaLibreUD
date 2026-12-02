"""Verifica la invariante en el estado final y en el historial de cada turno.

    python manage.py verificar_invariante [--anio 2035] [--json]

Sale con código 1 si algún turno la incumple (en el estado final o en algún
momento de su historial).
"""
import json

from django.core.management.base import BaseCommand, CommandError

from reservas.invariante import verificar
from reservas.models import Turno


class Command(BaseCommand):
    help = "Verifica entregas + pendientes <= cupos en el estado final y en todo el historial."

    def add_arguments(self, parser):
        parser.add_argument("--anio", type=int, help="Solo turnos de ese año (p. ej. 2035 = ensayo).")
        parser.add_argument("--json", action="store_true")

    def handle(self, *args, **opts):
        turnos = Turno.objects.order_by("fecha", "hora")
        if opts["anio"]:
            turnos = turnos.filter(fecha__year=opts["anio"])
        filas = verificar(turnos)
        if opts["json"]:
            self.stdout.write(json.dumps(filas))
        else:
            for f in filas:
                self.stdout.write(
                    f"turno {f['turno']}: cupos={f['cupos']} entregadas={f['entregadas']} "
                    f"pendientes={f['pendientes']} espera={f['en_espera']} "
                    f"max_historial={f['maximo_ocupados_historial']} "
                    f"{'OK' if f['cumple_final'] and f['cumple_historial'] else 'VIOLADA'}"
                )
        if not all(f["cumple_final"] and f["cumple_historial"] for f in filas):
            raise CommandError("La invariante NO se cumple")

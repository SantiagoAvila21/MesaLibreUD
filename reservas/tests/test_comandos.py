"""Pruebas de integración de los comandos de gestión (datos demo y ensayo de carga)."""
import io

from django.contrib.auth.models import User
from django.core.management import call_command

from reservas.models import EstadoReserva, Estudiante, Reserva, Turno

from .base import BaseConcurrenciaTestCase, BaseReservasTestCase


class ComandosDemoTests(BaseReservasTestCase):
    def test_i08_crear_datos_demo_idempotente(self):
        """I08 · crear_datos_demo crea usuarios, grupos y un turno solicitable, y es idempotente.

        Requisito: R01, R14
        Entrada: ejecutar `manage.py crear_datos_demo` dos veces.
        Esperado: usuarios admin, personal, ana, bruno, camila; 1 turno de 2 cupos que admite solicitudes; sin duplicados.
        """
        for _ in range(2):
            call_command("crear_datos_demo", stdout=io.StringIO())
        usuarios = set(User.objects.filter(username__in=["admin", "personal", "ana", "bruno", "camila"]).values_list("username", flat=True))
        turno = Turno.objects.get(cupos_totales=2, hora__hour=12, fecha__gt="2026-01-01")
        self.obtenido(usuarios=sorted(usuarios), turnos=Turno.objects.count(), admite_solicitudes=turno.admite_solicitudes)
        self.assertEqual(len(usuarios), 5)
        self.assertEqual(Turno.objects.count(), 1)
        self.assertTrue(turno.admite_solicitudes)

    def test_i09_crear_turnos_demo_siembra_respetando_reglas(self):
        """I09 · crear_turnos_demo --reset --poblar siembra solo turnos solicitables y respeta la invariante.

        Requisito: R10, R14
        Entrada: `manage.py crear_turnos_demo --reset --poblar`.
        Esperado: turnos de hoy al viernes; ningún turno iniciado con reservas; ocupados ≤ cupos en todos.
        """
        call_command("crear_turnos_demo", "--reset", "--poblar", stdout=io.StringIO())
        turnos = list(Turno.objects.all())
        iniciados_con_reservas = [t.id for t in turnos if t.iniciado and t.reservas.exists()]
        violaciones = [t.id for t in turnos if not t.cumple_invariante]
        self.obtenido(turnos=len(turnos), reservas=Reserva.objects.count(), iniciados_con_reservas=iniciados_con_reservas, violaciones=violaciones)
        self.assertGreater(len(turnos), 0)
        self.assertEqual(iniciados_con_reservas, [])
        self.assertEqual(violaciones, [])


class EnsayoEscalamientoTests(BaseConcurrenciaTestCase):
    def test_i10_ensayo_escalamiento_mantiene_invariante(self):
        """I10 · El ensayo de escalamiento en proceso no viola la invariante.

        Requisito: R10
        Entrada: `manage.py ensayo_escalamiento --cupos 3 --solicitudes 8 --hilos 4`.
        Esperado: salida "Invariante (3 <= 3): OK"; 3 confirmadas y 5 en espera; 0 errores.
        """
        salida = io.StringIO()
        call_command("ensayo_escalamiento", "--cupos", "3", "--solicitudes", "8", "--hilos", "4", stdout=salida)
        texto = salida.getvalue()
        conf = Reserva.objects.filter(estado=EstadoReserva.CONFIRMADA).count()
        esp = Reserva.objects.filter(estado=EstadoReserva.EN_ESPERA).count()
        self.obtenido(confirmadas=conf, en_espera=esp, estudiantes=Estudiante.objects.count())
        self.assertIn("Invariante (3 <= 3): OK", texto)
        self.assertIn("Errores: 0", texto)
        self.assertEqual((conf, esp), (3, 5))

"""Pruebas de integración: la ficha Ana/Bruno/Camila (ADR 0001, sección 11)."""
from django.urls import reverse

from reservas import services
from reservas.models import EstadoReserva, Reserva, TipoEvento
from .base import BaseReservasTestCase


class FlujoFichaTests(BaseReservasTestCase):
    """Reproduce la tabla de la sección 11 sobre la capa de dominio."""

    def test_ficha_ana_bruno_camila(self):
        turno = self.crear_turno(cupos=2)

        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        bruno = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        camila = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.camila.id)

        self.assertEqual(ana.estado, EstadoReserva.CONFIRMADA)
        self.assertEqual(bruno.estado, EstadoReserva.CONFIRMADA)
        self.assertEqual(camila.estado, EstadoReserva.EN_ESPERA)

        # Se cancela la reserva de Ana: Camila recibe el cupo reasignado.
        services.cancelar_reserva(reserva_id=ana.id, estudiante_id=self.ana.id)
        ana.refresh_from_db()
        bruno.refresh_from_db()
        camila.refresh_from_db()
        self.assertEqual(ana.estado, EstadoReserva.CANCELADA)
        self.assertEqual(bruno.estado, EstadoReserva.CONFIRMADA)
        self.assertEqual(camila.estado, EstadoReserva.CONFIRMADA)

        evento = camila.eventos.filter(tipo=TipoEvento.CUPO_REASIGNADO).first()
        self.assertIsNotNone(evento)
        self.assertEqual(evento.reserva_relacionada_id, ana.id)

        # Se registra dos veces el retiro de Bruno: solo una entrega.
        services.registrar_retiro(reserva_id=bruno.id, personal=self.personal)
        services.registrar_retiro(reserva_id=bruno.id, personal=self.personal)
        bruno.refresh_from_db()
        self.assertEqual(bruno.estado, EstadoReserva.ENTREGADA)

        # Tablero esperado: 1 entregado, 1 pendiente, 0 libres, 0 en espera.
        turno.refresh_from_db()
        self.assertEqual(turno.entregados, 1)
        self.assertEqual(turno.pendientes_retiro, 1)
        self.assertEqual(turno.cupos_libres, 0)
        self.assertEqual(turno.en_espera.count(), 0)
        self.assertTrue(turno.cumple_invariante)

        # Una sola reasignación y una sola entrega en la bitácora.
        self.assertEqual(
            turno.reservas.filter(eventos__tipo=TipoEvento.CUPO_REASIGNADO).distinct().count(), 1
        )
        self.assertEqual(
            turno.reservas.filter(eventos__tipo=TipoEvento.ENTREGADA).distinct().count(), 1
        )


class FlujoAPITests(BaseReservasTestCase):
    """Ejercita el flujo a través de las vistas (estudiante y personal)."""

    def test_estudiante_solicita_y_cancela(self):
        turno = self.crear_turno(cupos=2)
        self.client.force_login(self.ana.usuario)

        resp = self.client.post(reverse("estudiante_solicitar", args=[turno.id]))
        self.assertRedirects(resp, reverse("estudiante_home"))
        reserva = Reserva.objects.get(turno=turno, estudiante=self.ana)
        self.assertEqual(reserva.estado, EstadoReserva.CONFIRMADA)

        resp = self.client.post(reverse("estudiante_cancelar", args=[reserva.id]))
        self.assertRedirects(resp, reverse("estudiante_home"))
        reserva.refresh_from_db()
        self.assertEqual(reserva.estado, EstadoReserva.CANCELADA)

    def test_personal_registra_retiro_y_ve_tablero(self):
        turno = self.crear_turno(cupos=2)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)

        self.client.force_login(self.personal)
        resp = self.client.post(reverse("personal_retirar", args=[ana.id]))
        self.assertEqual(resp.status_code, 302)
        ana.refresh_from_db()
        self.assertEqual(ana.estado, EstadoReserva.ENTREGADA)

        resp = self.client.get(reverse("personal_tablero", args=[turno.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "se cumple")  # invariante visible en el tablero

    def test_estudiante_no_accede_a_tablero_del_personal(self):
        turno = self.crear_turno(cupos=2)
        self.client.force_login(self.ana.usuario)
        resp = self.client.get(reverse("personal_tablero", args=[turno.id]))
        self.assertEqual(resp.status_code, 403)

    def test_estudiante_home_render(self):
        turno = self.crear_turno(cupos=2)
        self.client.force_login(self.ana.usuario)
        resp = self.client.get(reverse("estudiante_home"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Ana")

    def test_personal_home_render(self):
        self.crear_turno(cupos=2)
        self.client.force_login(self.personal)
        resp = self.client.get(reverse("personal_home"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Cupos")

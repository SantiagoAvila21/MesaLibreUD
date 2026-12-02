"""Pruebas unitarias de la capa de dominio (ADR 0001, sección 11.1)."""
from django.utils import timezone

from reservas import services
from reservas.models import (
    Entrega,
    EstadoReserva,
    EstadoTurno,
    EventoReserva,
    Reserva,
    TipoEvento,
)
from .base import BaseReservasTestCase


class SolicitarCupoTests(BaseReservasTestCase):
    def test_confirma_cuando_hay_cupo(self):
        turno = self.crear_turno(cupos=2)
        r = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        r.refresh_from_db()
        self.assertEqual(r.estado, EstadoReserva.CONFIRMADA)
        self.assertIsNotNone(r.confirmada_en)
        tipos = list(r.eventos.order_by("id").values_list("tipo", flat=True))
        self.assertEqual(tipos, [TipoEvento.SOLICITADA, TipoEvento.CONFIRMADA])

    def test_pasa_a_espera_cuando_no_hay_cupo(self):
        turno = self.crear_turno(cupos=1)
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        r = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        r.refresh_from_db()
        self.assertEqual(r.estado, EstadoReserva.EN_ESPERA)
        tipos = list(r.eventos.order_by("id").values_list("tipo", flat=True))
        self.assertEqual(tipos, [TipoEvento.SOLICITADA, TipoEvento.PUESTA_EN_ESPERA])

    def test_rechaza_solicitud_duplicada(self):
        turno = self.crear_turno(cupos=2)
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        with self.assertRaises(services.Conflicto):
            services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)

    def test_rechaza_turno_cerrado(self):
        turno = self.crear_turno(cupos=2, estado=EstadoTurno.CERRADO)
        with self.assertRaises(services.ErrorDeDominio):
            services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)


class PromoverSiguienteTests(BaseReservasTestCase):
    def test_promueve_primero_en_espera_y_registra_reasignacion(self):
        turno = self.crear_turno(cupos=1)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        bruno = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)

        services.cancelar_reserva(reserva_id=ana.id, estudiante_id=self.ana.id)

        bruno.refresh_from_db()
        self.assertEqual(bruno.estado, EstadoReserva.CONFIRMADA)
        evento = bruno.eventos.filter(tipo=TipoEvento.CUPO_REASIGNADO).first()
        self.assertIsNotNone(evento)
        self.assertEqual(evento.reserva_relacionada_id, ana.id)

    def test_desempate_por_id(self):
        turno = self.crear_turno(cupos=1)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        bruno = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        camila = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.camila.id)

        # Fuerza el empate en solicitada_en para que decida el id (menor primero).
        instante = timezone.now()
        Reserva.objects.filter(pk__in=[bruno.pk, camila.pk]).update(solicitada_en=instante)

        services.cancelar_reserva(reserva_id=ana.id, estudiante_id=self.ana.id)

        bruno.refresh_from_db()
        camila.refresh_from_db()
        self.assertEqual(bruno.estado, EstadoReserva.CONFIRMADA)  # id menor
        self.assertEqual(camila.estado, EstadoReserva.EN_ESPERA)

    def test_cancelar_con_lista_vacia_no_reasigna(self):
        turno = self.crear_turno(cupos=2)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        services.cancelar_reserva(reserva_id=ana.id, estudiante_id=self.ana.id)
        ana.refresh_from_db()
        self.assertEqual(ana.estado, EstadoReserva.CANCELADA)
        self.assertFalse(EventoReserva.objects.filter(tipo=TipoEvento.CUPO_REASIGNADO).exists())


class IdempotenciaTests(BaseReservasTestCase):
    def test_cancelar_dos_veces_no_reasigna_dos_veces(self):
        turno = self.crear_turno(cupos=1)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        services.cancelar_reserva(reserva_id=ana.id, estudiante_id=self.ana.id)
        services.cancelar_reserva(reserva_id=ana.id, estudiante_id=self.ana.id)  # segunda vez: sin efecto

        ana.refresh_from_db()
        self.assertEqual(ana.estado, EstadoReserva.CANCELADA)
        self.assertEqual(ana.eventos.filter(tipo=TipoEvento.CANCELADA).count(), 1)
        self.assertEqual(ana.eventos.count(), 3)  # SOLICITADA + CONFIRMADA + CANCELADA

    def test_retirar_dos_veces_no_suma_entregas(self):
        turno = self.crear_turno(cupos=1)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        services.registrar_retiro(reserva_id=ana.id, personal=self.personal)
        services.registrar_retiro(reserva_id=ana.id, personal=self.personal)

        ana.refresh_from_db()
        self.assertEqual(ana.estado, EstadoReserva.ENTREGADA)
        self.assertEqual(Entrega.objects.filter(reserva=ana).count(), 1)

    def test_cancelar_entregada_rechazada(self):
        turno = self.crear_turno(cupos=1)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        services.registrar_retiro(reserva_id=ana.id, personal=self.personal)
        with self.assertRaises(services.Conflicto):
            services.cancelar_reserva(reserva_id=ana.id, estudiante_id=self.ana.id)


class InvarianteTests(BaseReservasTestCase):
    def test_invariante_en_escenario_completo(self):
        turno = self.crear_turno(cupos=2)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        bruno = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        camila = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.camila.id)
        services.cancelar_reserva(reserva_id=ana.id, estudiante_id=self.ana.id)
        services.registrar_retiro(reserva_id=bruno.id, personal=self.personal)
        services.registrar_retiro(reserva_id=bruno.id, personal=self.personal)

        turno.refresh_from_db()
        self.assertTrue(turno.cumple_invariante)
        self.assertEqual(turno.entregados, 1)
        self.assertEqual(turno.pendientes_retiro, 1)
        self.assertEqual(turno.cupos_libres, 0)
        self.assertEqual(turno.en_espera.count(), 0)

"""Pruebas de las reglas confirmadas en ADR 0001 §7.3 y de los cambios de Fase 2."""
from datetime import date, time, timedelta

from django.urls import reverse
from django.utils import timezone

from reservas import services
from reservas.models import (
    EstadoReserva,
    EstadoTurno,
    Reserva,
    TipoEvento,
    Turno,
)
from .base import BaseReservasTestCase


class TurnoPasadoOCerradoTests(BaseReservasTestCase):
    def test_rechaza_turno_ya_iniciado(self):
        turno = Turno.objects.create(fecha=date(2020, 1, 1), hora=time(12, 0), cupos_totales=2)
        with self.assertRaises(services.TurnoNoDisponible):
            services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        self.assertFalse(Reserva.objects.exists())

    def test_rechaza_turno_que_inicio_hace_un_minuto(self):
        hace_un_minuto = timezone.localtime() - timedelta(minutes=1)
        turno = Turno.objects.create(
            fecha=hace_un_minuto.date(),
            hora=hace_un_minuto.time().replace(microsecond=0),
            cupos_totales=2,
        )
        self.assertTrue(turno.iniciado)
        with self.assertRaises(services.TurnoNoDisponible):
            services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)

    def test_turno_cerrado_es_turno_no_disponible(self):
        turno = self.crear_turno(cupos=2, estado=EstadoTurno.CERRADO)
        with self.assertRaises(services.TurnoNoDisponible):
            services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)

    def test_turno_inexistente(self):
        with self.assertRaises(services.NoEncontrado):
            services.solicitar_cupo(turno_id=999999, estudiante_id=self.ana.id)

    def test_conflicto_informa_la_reserva_activa(self):
        turno = self.crear_turno(cupos=2)
        r = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        with self.assertRaises(services.Conflicto) as ctx:
            services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        self.assertEqual(ctx.exception.datos["reserva_id"], r.id)


class CerrarTurnoTests(BaseReservasTestCase):
    def test_cerrar_expira_espera_y_conserva_confirmadas(self):
        turno = self.crear_turno(cupos=1)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        bruno = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        camila = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.camila.id)

        turno, expiradas = services.cerrar_turno(turno_id=turno.id, actor=self.personal)

        self.assertEqual(expiradas, 2)
        self.assertEqual(turno.estado, EstadoTurno.CERRADO)
        self.assertIsNotNone(turno.cerrado_en)
        for r in (ana, bruno, camila):
            r.refresh_from_db()
        self.assertEqual(ana.estado, EstadoReserva.CONFIRMADA)
        self.assertEqual(bruno.estado, EstadoReserva.EXPIRADA)
        self.assertEqual(camila.estado, EstadoReserva.EXPIRADA)
        # El historial se conserva y suma el evento EXPIRADA.
        tipos = list(bruno.eventos.order_by("id").values_list("tipo", flat=True))
        self.assertEqual(
            tipos, [TipoEvento.SOLICITADA, TipoEvento.PUESTA_EN_ESPERA, TipoEvento.EXPIRADA]
        )

    def test_cerrar_dos_veces_es_idempotente(self):
        turno = self.crear_turno(cupos=1)
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        services.cerrar_turno(turno_id=turno.id)
        _, expiradas = services.cerrar_turno(turno_id=turno.id)
        self.assertEqual(expiradas, 0)
        self.assertEqual(
            Reserva.objects.get(estudiante=self.bruno).eventos.filter(
                tipo=TipoEvento.EXPIRADA
            ).count(),
            1,
        )

    def test_confirmada_se_puede_retirar_tras_cerrar(self):
        turno = self.crear_turno(cupos=1)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        services.cerrar_turno(turno_id=turno.id)
        services.registrar_retiro(reserva_id=ana.id, personal=self.personal)
        ana.refresh_from_db()
        self.assertEqual(ana.estado, EstadoReserva.ENTREGADA)

    def test_cancelar_expirada_es_conflicto(self):
        turno = self.crear_turno(cupos=1)
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        bruno = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        services.cerrar_turno(turno_id=turno.id)
        with self.assertRaises(services.Conflicto):
            services.cancelar_reserva(reserva_id=bruno.id, estudiante_id=self.bruno.id)

    def test_no_se_solicita_tras_cerrar(self):
        turno = self.crear_turno(cupos=5)
        services.cerrar_turno(turno_id=turno.id)
        with self.assertRaises(services.TurnoNoDisponible):
            services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)


class TitularYResolicitudTests(BaseReservasTestCase):
    def test_no_titular_no_puede_cancelar(self):
        turno = self.crear_turno(cupos=2)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        with self.assertRaises(services.NoEncontrado):
            services.cancelar_reserva(reserva_id=ana.id, estudiante_id=self.bruno.id)
        ana.refresh_from_db()
        self.assertEqual(ana.estado, EstadoReserva.CONFIRMADA)

    def test_resolicitar_tras_cancelar_va_al_final(self):
        turno = self.crear_turno(cupos=1)
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        ana1 = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)  # espera #1
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.camila.id)  # espera #2
        services.cancelar_reserva(reserva_id=ana1.id, estudiante_id=self.ana.id)

        ana2 = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)

        self.assertNotEqual(ana1.id, ana2.id)
        self.assertGreater(ana2.solicitada_en, ana1.solicitada_en)
        self.assertEqual(ana2.estado, EstadoReserva.EN_ESPERA)
        self.assertEqual(services.posicion_en_espera(ana2), 2)  # detrás de Camila

    def test_retirar_en_espera_es_conflicto(self):
        turno = self.crear_turno(cupos=1)
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        bruno = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        with self.assertRaises(services.Conflicto):
            services.registrar_retiro(reserva_id=bruno.id)

    def test_cancelar_en_espera_no_reasigna(self):
        turno = self.crear_turno(cupos=1)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        bruno = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        services.cancelar_reserva(reserva_id=bruno.id, estudiante_id=self.bruno.id)
        ana.refresh_from_db()
        self.assertEqual(ana.estado, EstadoReserva.CONFIRMADA)
        self.assertFalse(
            turno.reservas.filter(eventos__tipo=TipoEvento.CUPO_REASIGNADO).exists()
        )


class VistasPersonalTests(BaseReservasTestCase):
    def test_personal_cierra_turno_desde_la_web(self):
        turno = self.crear_turno(cupos=1)
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        self.client.force_login(self.personal)
        resp = self.client.post(reverse("personal_cerrar_turno", args=[turno.id]))
        self.assertRedirects(resp, reverse("personal_tablero", args=[turno.id]))
        turno.refresh_from_db()
        self.assertEqual(turno.estado, EstadoTurno.CERRADO)

    def test_estudiante_no_cierra_turno(self):
        turno = self.crear_turno(cupos=1)
        self.client.force_login(self.ana.usuario)
        resp = self.client.post(reverse("personal_cerrar_turno", args=[turno.id]))
        self.assertEqual(resp.status_code, 403)

    def test_retiro_no_redirige_a_sitio_externo(self):
        turno = self.crear_turno(cupos=1)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        self.client.force_login(self.personal)
        resp = self.client.post(
            reverse("personal_retirar", args=[ana.id]), HTTP_REFERER="https://evil.example/x"
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp["Location"], reverse("personal_home"))

    def test_estudiante_no_cancela_reserva_ajena_por_web(self):
        turno = self.crear_turno(cupos=2)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        self.client.force_login(self.bruno.usuario)
        resp = self.client.post(reverse("estudiante_cancelar", args=[ana.id]))
        self.assertEqual(resp.status_code, 404)
        ana.refresh_from_db()
        self.assertEqual(ana.estado, EstadoReserva.CONFIRMADA)

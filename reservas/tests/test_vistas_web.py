"""Pruebas de las vistas HTML (estudiante y personal) y del control de acceso web."""
from django.urls import reverse

from reservas import services
from reservas.models import EstadoReserva, EstadoTurno

from .base import BaseReservasTestCase


class VistasEstudianteTests(BaseReservasTestCase):
    def test_w01_estudiante_solicita_y_cancela(self):
        """W01 · El estudiante solicita y cancela desde la web.

        Requisito: R01, R12
        Entrada: Ana autenticada; POST solicitar en un turno de 2 cupos; luego POST cancelar.
        Esperado: redirección al panel; reserva CONFIRMADA y luego CANCELADA.
        """
        turno = self.crear_turno(cupos=2)
        self.client.force_login(self.ana.usuario)
        r1 = self.client.post(reverse("estudiante_solicitar", args=[turno.id]))
        reserva = turno.reservas.get(estudiante=self.ana)
        estado1 = reserva.estado
        r2 = self.client.post(reverse("estudiante_cancelar", args=[reserva.id]))
        reserva.refresh_from_db()
        self.obtenido(http=[r1.status_code, r2.status_code], estados=[estado1, reserva.estado])
        self.assertRedirects(r1, reverse("estudiante_home"))
        self.assertRedirects(r2, reverse("estudiante_home"))
        self.assertEqual([estado1, reserva.estado], [EstadoReserva.CONFIRMADA, EstadoReserva.CANCELADA])

    def test_w02_panel_del_estudiante(self):
        """W02 · El panel del estudiante se muestra con su nombre.

        Requisito: R04
        Entrada: Ana autenticada; GET /estudiante/.
        Esperado: 200 y el texto "Ana".
        """
        self.crear_turno(cupos=2)
        self.client.force_login(self.ana.usuario)
        resp = self.client.get(reverse("estudiante_home"))
        self.obtenido(http=resp.status_code)
        self.assertContains(resp, "Ana")

    def test_w03_no_cancela_reserva_ajena(self):
        """W03 · Un estudiante no puede cancelar la reserva de otro por la web.

        Requisito: R12, R15
        Entrada: reserva CONFIRMADA de Ana; Bruno hace POST cancelar sobre ella.
        Esperado: 404; la reserva de Ana sigue CONFIRMADA.
        """
        turno = self.crear_turno(cupos=2)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        self.client.force_login(self.bruno.usuario)
        resp = self.client.post(reverse("estudiante_cancelar", args=[ana.id]))
        self.obtenido(http=resp.status_code, estado=self.estados(ana)[0])
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(self.estados(ana), [EstadoReserva.CONFIRMADA])

    def test_w04_estudiante_sin_acceso_al_personal(self):
        """W04 · El estudiante no accede al tablero ni al cierre del personal.

        Requisito: R15
        Entrada: Ana autenticada; GET tablero y POST cerrar turno.
        Esperado: 403 en ambos.
        """
        turno = self.crear_turno(cupos=2)
        self.client.force_login(self.ana.usuario)
        r1 = self.client.get(reverse("personal_tablero", args=[turno.id]))
        r2 = self.client.post(reverse("personal_cerrar_turno", args=[turno.id]))
        self.obtenido(http=[r1.status_code, r2.status_code])
        self.assertEqual([r1.status_code, r2.status_code], [403, 403])

    def test_w05_anonimo_redirige_al_login(self):
        """W05 · Un usuario anónimo es enviado al inicio de sesión.

        Requisito: R15
        Entrada: sin sesión; GET /estudiante/.
        Esperado: 302 hacia /accounts/login/.
        """
        resp = self.client.get(reverse("estudiante_home"))
        self.obtenido(http=resp.status_code, location=resp["Location"].split("?")[0])
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp["Location"].startswith(reverse("login")))


class VistasPersonalTests(BaseReservasTestCase):
    def test_w06_personal_registra_retiro_y_ve_tablero(self):
        """W06 · El personal registra un retiro y ve el tablero con la invariante.

        Requisito: R08, R09
        Entrada: Ana CONFIRMADA; el personal hace POST retirar y GET tablero.
        Esperado: Ana ENTREGADA; tablero 200 con "se cumple".
        """
        turno = self.crear_turno(cupos=2)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        self.client.force_login(self.personal)
        r1 = self.client.post(reverse("personal_retirar", args=[ana.id]))
        r2 = self.client.get(reverse("personal_tablero", args=[turno.id]))
        self.obtenido(http=[r1.status_code, r2.status_code], estado=self.estados(ana)[0])
        self.assertEqual(self.estados(ana), [EstadoReserva.ENTREGADA])
        self.assertContains(r2, "se cumple")

    def test_w07_personal_cierra_turno(self):
        """W07 · El personal cierra el turno desde la web.

        Requisito: R11
        Entrada: 1 cupo; Ana CONFIRMADA, Bruno EN_ESPERA; POST cerrar turno.
        Esperado: redirección al tablero; turno CERRADO; Bruno EXPIRADA.
        """
        turno = self.crear_turno(cupos=1)
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        bruno = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        self.client.force_login(self.personal)
        resp = self.client.post(reverse("personal_cerrar_turno", args=[turno.id]))
        turno.refresh_from_db()
        self.obtenido(turno=turno.estado, bruno=self.estados(bruno)[0])
        self.assertRedirects(resp, reverse("personal_tablero", args=[turno.id]))
        self.assertEqual(turno.estado, EstadoTurno.CERRADO)
        self.assertEqual(self.estados(bruno), [EstadoReserva.EXPIRADA])

    def test_w08_retiro_sin_open_redirect(self):
        """W08 · Tras el retiro no se redirige a un sitio externo (open redirect).

        Requisito: R15
        Entrada: POST retirar con cabecera Referer = https://evil.example/x.
        Esperado: 302 hacia /personal/ (no hacia evil.example).
        """
        turno = self.crear_turno(cupos=1)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        self.client.force_login(self.personal)
        resp = self.client.post(reverse("personal_retirar", args=[ana.id]), HTTP_REFERER="https://evil.example/x")
        self.obtenido(location=resp["Location"])
        self.assertEqual(resp["Location"], reverse("personal_home"))

    def test_w09_lista_de_turnos_del_personal(self):
        """W09 · El personal ve la lista de turnos.

        Requisito: R09
        Entrada: un turno creado; el personal hace GET /personal/.
        Esperado: 200 con el texto "Cupos".
        """
        self.crear_turno(cupos=2)
        self.client.force_login(self.personal)
        resp = self.client.get(reverse("personal_home"))
        self.obtenido(http=resp.status_code)
        self.assertContains(resp, "Cupos")

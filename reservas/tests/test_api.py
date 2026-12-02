"""Pruebas de la API /api/v1/ (ADR 0001 §10, ADR 0002)."""
from datetime import date, time
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from reservas.models import EstadoReserva, Reserva, TipoEvento, Turno
from .base import BaseReservasTestCase


class BaseAPITestCase(BaseReservasTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from django.contrib.auth.models import Group, User

        cls.admin = User.objects.create_user(username="admin_api", password="demo12345")
        cls.admin.groups.add(Group.objects.get(name="Administrador"))

    def cliente(self, usuario=None):
        c = APIClient()
        if usuario is not None:
            token, _ = Token.objects.get_or_create(user=usuario)
            c.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
        return c

    def url(self, nombre, *args):
        return reverse(nombre, args=args)


class FichaPorAPITests(BaseAPITestCase):
    """Caso obligatorio de la ficha, de punta a punta por HTTP."""

    def test_ficha_completa(self):
        turno = self.crear_turno(cupos=2)
        ana, bruno, camila = (self.cliente(e.usuario) for e in (self.ana, self.bruno, self.camila))
        personal = self.cliente(self.personal)
        solicitar = self.url("api-turnos-solicitudes", turno.id)

        r_ana = ana.post(solicitar)
        r_bruno = bruno.post(solicitar)
        r_camila = camila.post(solicitar)
        self.assertEqual([r.status_code for r in (r_ana, r_bruno, r_camila)], [201, 201, 201])
        self.assertEqual(r_ana.json()["estado"], "CONFIRMADA")
        self.assertEqual(r_bruno.json()["estado"], "CONFIRMADA")
        self.assertEqual(r_camila.json()["estado"], "EN_ESPERA")
        self.assertEqual(r_camila.json()["posicion_en_espera"], 1)

        id_ana, id_bruno, id_camila = (r.json()["id"] for r in (r_ana, r_bruno, r_camila))

        # Cancelar a Ana dos veces: la segunda es idempotente (200, sin cambios).
        for _ in range(2):
            resp = ana.post(self.url("api-reservas-cancelar", id_ana))
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["estado"], "CANCELADA")

        # Historial de Camila: reasignación desde la reserva de Ana.
        det = camila.get(self.url("api-reservas-detail", id_camila)).json()
        self.assertEqual(det["estado"], "CONFIRMADA")
        self.assertEqual(
            [e["tipo"] for e in det["historial"]],
            ["SOLICITADA", "PUESTA_EN_ESPERA", "CUPO_REASIGNADO"],
        )
        self.assertEqual(det["historial"][-1]["reserva_relacionada"], id_ana)

        # Retiro de Bruno dos veces: una sola entrega.
        for _ in range(2):
            resp = personal.post(self.url("api-reservas-retiro", id_bruno))
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["estado"], "ENTREGADA")

        tablero = personal.get(self.url("api-turnos-tablero", turno.id)).json()
        self.assertEqual(tablero["entregados"], 1)
        self.assertEqual(tablero["pendientes_retiro"], 1)
        self.assertEqual(tablero["cupos_libres"], 0)
        self.assertEqual(tablero["en_espera"], 0)
        self.assertEqual(tablero["reasignaciones"], 1)
        self.assertTrue(tablero["cumple_invariante"])
        self.assertEqual(tablero["detalle_pendientes"][0]["estudiante"]["nombre"], "Camila")
        self.assertEqual(tablero["detalle_reasignaciones"][0]["cupo_liberado_por"]["nombre"], "Ana")
        self.assertEqual(
            Reserva.objects.filter(turno=turno, eventos__tipo=TipoEvento.ENTREGADA).count(), 1
        )


class ErroresYPermisosAPITests(BaseAPITestCase):
    def test_sin_credenciales_401_con_formato_uniforme(self):
        resp = self.cliente().get(self.url("api-turnos-list"))
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.json()["codigo"], "no_autenticado")
        self.assertIn("detalle", resp.json())

    def test_solicitud_duplicada_409_con_reserva_activa(self):
        turno = self.crear_turno(cupos=2)
        c = self.cliente(self.ana.usuario)
        primera = c.post(self.url("api-turnos-solicitudes", turno.id)).json()
        resp = c.post(self.url("api-turnos-solicitudes", turno.id))
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.json()["codigo"], "conflicto")
        self.assertEqual(resp.json()["reserva_id"], primera["id"])

    def test_turno_pasado_422(self):
        turno = Turno.objects.create(fecha=date(2020, 1, 1), hora=time(12, 0), cupos_totales=2)
        resp = self.cliente(self.ana.usuario).post(self.url("api-turnos-solicitudes", turno.id))
        self.assertEqual(resp.status_code, 422)
        self.assertEqual(resp.json()["codigo"], "turno_no_disponible")

    def test_turno_inexistente_404(self):
        resp = self.cliente(self.ana.usuario).post(self.url("api-turnos-solicitudes", 999999))
        self.assertEqual(resp.status_code, 404)

    def test_reserva_ajena_404_en_detalle_y_cancelar(self):
        turno = self.crear_turno(cupos=2)
        id_ana = self.cliente(self.ana.usuario).post(self.url("api-turnos-solicitudes", turno.id)).json()["id"]
        bruno = self.cliente(self.bruno.usuario)
        self.assertEqual(bruno.get(self.url("api-reservas-detail", id_ana)).status_code, 404)
        self.assertEqual(bruno.post(self.url("api-reservas-cancelar", id_ana)).status_code, 404)
        self.assertEqual(Reserva.objects.get(pk=id_ana).estado, EstadoReserva.CONFIRMADA)

    def test_cancelar_entregada_409(self):
        turno = self.crear_turno(cupos=1)
        c = self.cliente(self.ana.usuario)
        id_ana = c.post(self.url("api-turnos-solicitudes", turno.id)).json()["id"]
        self.cliente(self.personal).post(self.url("api-reservas-retiro", id_ana))
        resp = c.post(self.url("api-reservas-cancelar", id_ana))
        self.assertEqual(resp.status_code, 409)

    def test_retiro_de_reserva_en_espera_409(self):
        turno = self.crear_turno(cupos=1)
        self.cliente(self.ana.usuario).post(self.url("api-turnos-solicitudes", turno.id))
        id_bruno = self.cliente(self.bruno.usuario).post(
            self.url("api-turnos-solicitudes", turno.id)
        ).json()["id"]
        resp = self.cliente(self.personal).post(self.url("api-reservas-retiro", id_bruno))
        self.assertEqual(resp.status_code, 409)

    def test_roles(self):
        turno = self.crear_turno(cupos=1)
        est, per = self.cliente(self.ana.usuario), self.cliente(self.personal)
        self.assertEqual(est.get(self.url("api-turnos-tablero", turno.id)).status_code, 403)
        self.assertEqual(est.post(self.url("api-turnos-cerrar", turno.id)).status_code, 403)
        self.assertEqual(per.post(self.url("api-turnos-solicitudes", turno.id)).status_code, 403)
        self.assertEqual(per.get(self.url("api-reservas-list")).status_code, 403)
        self.assertEqual(
            est.post(self.url("api-turnos-list"), {"fecha": "2031-01-01", "hora": "12:00", "cupos_totales": 2}).status_code,
            403,
        )

    def test_metodo_no_permitido_405(self):
        turno = self.crear_turno(cupos=1)
        resp = self.cliente(self.ana.usuario).get(self.url("api-turnos-solicitudes", turno.id))
        self.assertEqual(resp.status_code, 405)
        self.assertEqual(resp.json()["codigo"], "metodo_no_permitido")


class TurnosYCierreAPITests(BaseAPITestCase):
    def test_admin_crea_turno_y_valida(self):
        c = self.cliente(self.admin)
        ok = c.post(self.url("api-turnos-list"), {"fecha": "2031-05-05", "hora": "12:30", "cupos_totales": 3}, format="json")
        self.assertEqual(ok.status_code, 201)
        self.assertEqual(ok.json()["cupos_libres"], 3)
        self.assertTrue(ok.json()["admite_solicitudes"])
        dup = c.post(self.url("api-turnos-list"), {"fecha": "2031-05-05", "hora": "12:30", "cupos_totales": 3}, format="json")
        self.assertEqual(dup.status_code, 400)
        self.assertEqual(dup.json()["codigo"], "validacion")
        pasado = c.post(self.url("api-turnos-list"), {"fecha": "2020-05-05", "hora": "12:30", "cupos_totales": 3}, format="json")
        self.assertEqual(pasado.status_code, 400)
        cero = c.post(self.url("api-turnos-list"), {"fecha": "2031-06-05", "hora": "12:30", "cupos_totales": 0}, format="json")
        self.assertEqual(cero.status_code, 400)

    def test_listar_turnos_con_conteos(self):
        turno = self.crear_turno(cupos=1)
        self.cliente(self.ana.usuario).post(self.url("api-turnos-solicitudes", turno.id))
        self.cliente(self.bruno.usuario).post(self.url("api-turnos-solicitudes", turno.id))
        datos = self.cliente(self.camila.usuario).get(self.url("api-turnos-list"), {"estado": "ABIERTO"}).json()
        fila = next(t for t in datos if t["id"] == turno.id)
        self.assertEqual((fila["pendientes_retiro"], fila["cupos_libres"], fila["en_espera"]), (1, 0, 1))

    def test_cerrar_turno_idempotente(self):
        turno = self.crear_turno(cupos=1)
        self.cliente(self.ana.usuario).post(self.url("api-turnos-solicitudes", turno.id))
        self.cliente(self.bruno.usuario).post(self.url("api-turnos-solicitudes", turno.id))
        per = self.cliente(self.personal)
        r1 = per.post(self.url("api-turnos-cerrar", turno.id))
        r2 = per.post(self.url("api-turnos-cerrar", turno.id))
        self.assertEqual((r1.status_code, r1.json()["expiradas"]), (200, 1))
        self.assertEqual((r2.status_code, r2.json()["expiradas"]), (200, 0))
        self.assertEqual(r1.json()["turno"]["estado"], "CERRADO")
        resp = self.cliente(self.camila.usuario).post(self.url("api-turnos-solicitudes", turno.id))
        self.assertEqual(resp.status_code, 422)

    def test_token_por_usuario_y_contrasena(self):
        resp = self.cliente().post(self.url("api-token"), {"username": "ana", "password": "demo12345"})
        self.assertEqual(resp.status_code, 200)
        self.assertIn("token", resp.json())
        malo = self.cliente().post(self.url("api-token"), {"username": "ana", "password": "x"})
        self.assertEqual(malo.status_code, 400)


class SaludYContratoTests(BaseAPITestCase):
    def test_healthz_y_readyz(self):
        self.assertEqual(self.client.get("/healthz").json(), {"estado": "ok"})
        resp = self.client.get("/readyz")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["bd"], "ok")

    def test_openapi_versionado_coincide_con_el_codigo(self):
        """Si falla: regenerar con `manage.py spectacular --file docs/api/openapi.yaml`."""
        import io

        generado = io.StringIO()
        call_command("spectacular", stdout=generado)
        versionado = (Path(settings.BASE_DIR) / "docs" / "api" / "openapi.yaml").read_text(encoding="utf-8")
        self.assertEqual(generado.getvalue().strip(), versionado.strip())

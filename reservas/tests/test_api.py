"""Pruebas funcionales de la API /api/v1/ (ADR 0001 §10, ADR 0002)."""
from datetime import date

from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from reservas.models import EstadoReserva, Reserva

from .base import BaseReservasTestCase


class BaseAPITestCase(BaseReservasTestCase):
    def cliente(self, usuario=None):
        c = APIClient()
        if usuario is not None:
            c.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.get_or_create(user=usuario)[0].key}")
        return c

    def solicitar(self, estudiante, turno):
        return self.cliente(estudiante.usuario).post(reverse("api-turnos-solicitudes", args=[turno.id]))


class AutenticacionYRolesTests(BaseAPITestCase):
    def test_a01_token_por_usuario_y_contrasena(self):
        """A01 · Se obtiene un token con usuario y contraseña válidos.

        Requisito: R15
        Entrada: POST /api/v1/auth/token/ con ana/demo12345 y luego con contraseña errónea.
        Esperado: 200 con campo token; 400 con codigo=validacion.
        """
        ok = self.cliente().post(reverse("api-token"), {"username": "ana", "password": "demo12345"})
        malo = self.cliente().post(reverse("api-token"), {"username": "ana", "password": "x"})
        self.obtenido(http=[ok.status_code, malo.status_code], codigo_error=malo.json()["codigo"])
        self.assertEqual(ok.status_code, 200)
        self.assertIn("token", ok.json())
        self.assertEqual((malo.status_code, malo.json()["codigo"]), (400, "validacion"))

    def test_a02_sin_credenciales_401(self):
        """A02 · Sin credenciales, la API responde 401 con el formato de error uniforme.

        Requisito: R15, R16
        Entrada: GET /api/v1/turnos/ sin cabecera Authorization.
        Esperado: 401; {codigo: no_autenticado, detalle: ...}.
        """
        resp = self.cliente().get(reverse("api-turnos-list"))
        self.obtenido(http=resp.status_code, cuerpo=resp.json())
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.json()["codigo"], "no_autenticado")

    def test_a03_matriz_de_roles(self):
        """A03 · Cada rol solo accede a sus operaciones.

        Requisito: R15
        Entrada: estudiante pide tablero, cierre y crear turno; personal pide solicitar y "mis reservas".
        Esperado: 403 en las 5 peticiones.
        """
        turno = self.crear_turno(cupos=1)
        est, per = self.cliente(self.ana.usuario), self.cliente(self.personal)
        codigos = [
            est.get(reverse("api-turnos-tablero", args=[turno.id])).status_code,
            est.post(reverse("api-turnos-cerrar", args=[turno.id])).status_code,
            est.post(reverse("api-turnos-list"), {"fecha": "2031-01-01", "hora": "12:00", "cupos_totales": 2}).status_code,
            per.post(reverse("api-turnos-solicitudes", args=[turno.id])).status_code,
            per.get(reverse("api-reservas-list")).status_code,
        ]
        self.obtenido(http=codigos)
        self.assertEqual(codigos, [403] * 5)


class SolicitudesYReservasTests(BaseAPITestCase):
    def test_a04_solicitud_duplicada_409(self):
        """A04 · Una segunda solicitud activa responde 409 e indica la reserva existente.

        Requisito: R03
        Entrada: Ana solicita dos veces el mismo turno.
        Esperado: 201 y luego 409 {codigo: conflicto, reserva_id: <id de la primera>}.
        """
        turno = self.crear_turno(cupos=2)
        r1, r2 = self.solicitar(self.ana, turno), self.solicitar(self.ana, turno)
        self.obtenido(http=[r1.status_code, r2.status_code], cuerpo=r2.json())
        self.assertEqual((r1.status_code, r2.status_code), (201, 409))
        self.assertEqual(r2.json()["reserva_id"], r1.json()["id"])

    def test_a05_turno_pasado_422(self):
        """A05 · Solicitar en un turno ya iniciado responde 422.

        Requisito: R14
        Entrada: turno del 2020-01-01 12:00; Ana solicita.
        Esperado: 422 {codigo: turno_no_disponible}.
        """
        turno = self.crear_turno(cupos=2, fecha=date(2020, 1, 1))
        resp = self.solicitar(self.ana, turno)
        self.obtenido(http=resp.status_code, codigo=resp.json()["codigo"])
        self.assertEqual((resp.status_code, resp.json()["codigo"]), (422, "turno_no_disponible"))

    def test_a06_reserva_ajena_404(self):
        """A06 · Una reserva ajena no se puede ver ni cancelar (404).

        Requisito: R12, R15
        Entrada: reserva CONFIRMADA de Ana; Bruno hace GET y POST cancelar sobre ella.
        Esperado: 404 y 404; la reserva de Ana sigue CONFIRMADA.
        """
        turno = self.crear_turno(cupos=2)
        id_ana = self.solicitar(self.ana, turno).json()["id"]
        bruno = self.cliente(self.bruno.usuario)
        codigos = [
            bruno.get(reverse("api-reservas-detail", args=[id_ana])).status_code,
            bruno.post(reverse("api-reservas-cancelar", args=[id_ana])).status_code,
        ]
        estado = Reserva.objects.get(pk=id_ana).estado
        self.obtenido(http=codigos, estado=estado)
        self.assertEqual(codigos, [404, 404])
        self.assertEqual(estado, EstadoReserva.CONFIRMADA)

    def test_a07_estado_e_historial_del_estudiante(self):
        """A07 · El estudiante consulta estado, posición e historial de su reserva.

        Requisito: R04
        Entrada: 1 cupo; Ana CONFIRMADA; Bruno EN_ESPERA consulta GET /reservas/{id}/ y GET /reservas/.
        Esperado: estado EN_ESPERA, posicion_en_espera=1, historial [SOLICITADA, PUESTA_EN_ESPERA]; su lista tiene 1 reserva.
        """
        turno = self.crear_turno(cupos=1)
        self.solicitar(self.ana, turno)
        id_bruno = self.solicitar(self.bruno, turno).json()["id"]
        c = self.cliente(self.bruno.usuario)
        det = c.get(reverse("api-reservas-detail", args=[id_bruno])).json()
        lista = c.get(reverse("api-reservas-list")).json()
        hist = [e["tipo"] for e in det["historial"]]
        self.obtenido(estado=det["estado"], posicion=det["posicion_en_espera"], historial=hist, en_lista=len(lista))
        self.assertEqual((det["estado"], det["posicion_en_espera"]), ("EN_ESPERA", 1))
        self.assertEqual(hist, ["SOLICITADA", "PUESTA_EN_ESPERA"])
        self.assertEqual(len(lista), 1)


class TurnosYCierreTests(BaseAPITestCase):
    def test_a08_admin_crea_turno_y_validaciones(self):
        """A08 · El administrador crea turnos; se validan duplicado, fecha pasada y cupos.

        Requisito: R01
        Entrada: POST /turnos/ válido (2031-05-05 12:30, 3 cupos); repetido; con fecha 2020; con 0 cupos.
        Esperado: 201 (3 libres, admite solicitudes); 400; 400; 400 (codigo=validacion).
        """
        c = self.cliente(self.admin)
        url = reverse("api-turnos-list")
        datos = {"fecha": "2031-05-05", "hora": "12:30", "cupos_totales": 3}
        ok = c.post(url, datos, format="json")
        codigos = [
            ok.status_code,
            c.post(url, datos, format="json").status_code,
            c.post(url, {**datos, "fecha": "2020-05-05"}, format="json").status_code,
            c.post(url, {**datos, "fecha": "2031-06-05", "cupos_totales": 0}, format="json").status_code,
        ]
        self.obtenido(http=codigos, libres=ok.json()["cupos_libres"])
        self.assertEqual(codigos, [201, 400, 400, 400])
        self.assertEqual(ok.json()["cupos_libres"], 3)
        self.assertTrue(ok.json()["admite_solicitudes"])

    def test_a09_listado_con_conteos_calculados(self):
        """A09 · El listado de turnos incluye conteos calculados y filtra por estado.

        Requisito: R09
        Entrada: 1 cupo; Ana CONFIRMADA, Bruno EN_ESPERA; Camila hace GET /turnos/?estado=ABIERTO.
        Esperado: pendientes_retiro=1, cupos_libres=0, en_espera=1.
        """
        turno = self.crear_turno(cupos=1)
        self.solicitar(self.ana, turno)
        self.solicitar(self.bruno, turno)
        datos = self.cliente(self.camila.usuario).get(reverse("api-turnos-list"), {"estado": "ABIERTO"}).json()
        fila = next(t for t in datos if t["id"] == turno.id)
        got = (fila["pendientes_retiro"], fila["cupos_libres"], fila["en_espera"])
        self.obtenido(pendientes_libres_espera=got)
        self.assertEqual(got, (1, 0, 1))

    def test_a10_cierre_idempotente_por_api(self):
        """A10 · Cerrar el turno por la API es idempotente y bloquea nuevas solicitudes.

        Requisito: R11, R14
        Entrada: 1 cupo; Ana CONFIRMADA, Bruno EN_ESPERA; el personal cierra 2 veces; Camila solicita.
        Esperado: 200 (expiradas=1), 200 (expiradas=0), turno CERRADO; la solicitud de Camila → 422.
        """
        turno = self.crear_turno(cupos=1)
        self.solicitar(self.ana, turno)
        self.solicitar(self.bruno, turno)
        per = self.cliente(self.personal)
        r1, r2 = (per.post(reverse("api-turnos-cerrar", args=[turno.id])) for _ in range(2))
        r3 = self.solicitar(self.camila, turno)
        self.obtenido(expiradas=[r1.json()["expiradas"], r2.json()["expiradas"]], estado=r1.json()["turno"]["estado"], http_camila=r3.status_code)
        self.assertEqual((r1.json()["expiradas"], r2.json()["expiradas"]), (1, 0))
        self.assertEqual(r1.json()["turno"]["estado"], "CERRADO")
        self.assertEqual(r3.status_code, 422)


class SaludTests(BaseAPITestCase):
    def test_a11_healthz_y_readyz(self):
        """A11 · Las sondas de salud responden.

        Requisito: R17
        Entrada: GET /healthz y GET /readyz con la base de datos disponible.
        Esperado: 200 {estado: ok, version: <commit desplegado>}; 200 {estado: ok, bd: ok}.
        """
        h, r = self.client.get("/healthz"), self.client.get("/readyz")
        self.obtenido(healthz=h.json(), readyz=r.json())
        self.assertEqual((h.status_code, h.json()["estado"]), (200, "ok"))
        self.assertIn("version", h.json())
        self.assertEqual((r.status_code, r.json()), (200, {"estado": "ok", "bd": "ok"}))

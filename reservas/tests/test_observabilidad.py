"""Pruebas de observabilidad (Fase 5b): id de petición, logs estructurados y sondas."""
import json
import logging
from unittest import mock

from django.urls import reverse

from mesalibre.observabilidad import FiltroRequestId, FormateadorJSON
from reservas import services
from reservas.models import EstadoReserva

from .test_api import BaseAPITestCase

ID_NGINX = "3f2b9c1d8e7a4b6c9d0e1f2a3b4c5d6e"


def como_json(registro):
    FiltroRequestId().filter(registro)
    return json.loads(FormateadorJSON().format(registro))


class RequestIdTests(BaseAPITestCase):
    def test_o01_request_id_se_propaga(self):
        """O01 · El id de petición de Nginx se conserva y se devuelve en la respuesta.

        Requisito: RA8 (correlación Nginx ↔ Django)
        Entrada: GET /healthz con X-Request-ID válido; GET /healthz sin cabecera.
        Esperado: el mismo id en la respuesta; sin cabecera, se genera uno de 32 hex.
        """
        con_id = self.client.get(reverse("healthz"), HTTP_X_REQUEST_ID=ID_NGINX)
        sin_id = self.client.get(reverse("healthz"))
        self.obtenido(con_id=con_id["X-Request-ID"], generado=sin_id["X-Request-ID"])
        self.assertEqual(con_id["X-Request-ID"], ID_NGINX)
        self.assertRegex(sin_id["X-Request-ID"], r"^[0-9a-f]{32}$")

    def test_o02_request_id_invalido_se_reemplaza(self):
        """O02 · Un X-Request-ID con caracteres no permitidos no llega a los logs.

        Requisito: RA8 / RA10 (inyección en logs)
        Entrada: X-Request-ID con salto de línea y texto falso de log; otro de 3 caracteres.
        Esperado: ambos se reemplazan por un id generado (32 hex); el texto inyectado no aparece.
        """
        malicioso = "abc12345\nERROR falso: usuario admin borró todo"
        with self.assertLogs("mesalibre.peticiones", logging.INFO) as cm:
            r1 = self.client.get(reverse("healthz"), HTTP_X_REQUEST_ID=malicioso)
            r2 = self.client.get(reverse("healthz"), HTTP_X_REQUEST_ID="abc")
        lineas = [json.dumps(como_json(r), ensure_ascii=False) for r in cm.records]
        self.obtenido(ids=[r1["X-Request-ID"], r2["X-Request-ID"]])
        for r in (r1, r2):
            self.assertRegex(r["X-Request-ID"], r"^[0-9a-f]{32}$")
        self.assertFalse(any("falso" in linea for linea in lineas))


class LogsEstructuradosTests(BaseAPITestCase):
    def test_o03_linea_de_acceso_json_sin_secretos(self):
        """O03 · Cada petición deja una línea JSON con request_id, ruta, estado, duración y usuario.

        Requisito: RA8 (logs estructurados)
        Entrada: Ana obtiene un token (POST con contraseña) y lista sus reservas con X-Request-ID.
        Esperado: 2 líneas JSON; la del listado con estado 200, usuario_id de Ana y el mismo
        request_id; ninguna contiene la contraseña ni el token.
        """
        with self.assertLogs("mesalibre.peticiones", logging.INFO) as cm:
            tok = self.cliente().post(reverse("api-token"), {"username": "ana", "password": "demo12345"})
            token = tok.json()["token"]
            c = self.cliente(self.ana.usuario)
            c.get(reverse("api-reservas-list"), HTTP_X_REQUEST_ID=ID_NGINX)
        datos = [como_json(r) for r in cm.records]
        listado = datos[-1]
        self.obtenido(lineas=len(datos), listado=listado)
        self.assertEqual(len(datos), 2)
        self.assertEqual(
            (listado["metodo"], listado["ruta"], listado["estado"], listado["usuario_id"], listado["request_id"]),
            ("GET", reverse("api-reservas-list"), 200, self.ana.usuario.pk, ID_NGINX),
        )
        self.assertIsInstance(listado["duracion_ms"], float)
        texto = json.dumps(datos)
        self.assertNotIn("demo12345", texto)
        self.assertNotIn(token, texto)

    def test_o04_eventos_de_dominio_tras_confirmar(self):
        """O04 · La reasignación deja un log de dominio, emitido solo al confirmar la transacción.

        Requisito: RA8 (trazabilidad de la reasignación, ADR 0001 §10)
        Entrada: turno de 1 cupo; Ana confirmada, Bruno en espera; Ana cancela.
        Esperado: logs CANCELADA (Ana) y CUPO_REASIGNADO (Bruno, relacionada = Ana) con turno_id.
        """
        turno = self.crear_turno(cupos=1)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        bruno = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        with self.assertLogs("reservas.dominio", logging.INFO) as cm:
            with self.captureOnCommitCallbacks(execute=True):
                services.cancelar_reserva(reserva_id=ana.id, estudiante_id=self.ana.id)
        eventos = [(r.evento, r.reserva_id, r.turno_id, r.reserva_relacionada_id) for r in cm.records]
        self.obtenido(eventos=eventos, bruno=self.estados(bruno))
        self.assertEqual(
            eventos,
            [("CANCELADA", ana.id, turno.id, None), ("CUPO_REASIGNADO", bruno.id, turno.id, ana.id)],
        )
        self.assertEqual(self.estados(bruno), [EstadoReserva.CONFIRMADA])


class ModoDegradadoTests(BaseAPITestCase):
    def test_o05_readyz_503_sin_base_de_datos(self):
        """O05 · Sin base de datos, /readyz responde 503 y /healthz sigue en 200.

        Requisito: RA9 (sondas separadas: vida vs. disponibilidad)
        Entrada: la conexión a PostgreSQL lanza OperationalError.
        Esperado: /readyz 503 {"bd": "sin_conexion"} con log de error; /healthz 200.
        """
        from django.db import OperationalError

        with mock.patch("mesalibre.salud.connection") as conn, self.assertLogs("mesalibre.salud", logging.ERROR):
            conn.cursor.side_effect = OperationalError("connection refused")
            listo = self.client.get(reverse("readyz"))
        vivo = self.client.get(reverse("healthz"))
        self.obtenido(readyz=[listo.status_code, listo.json()], healthz=vivo.status_code)
        self.assertEqual((listo.status_code, listo.json()["bd"]), (503, "sin_conexion"))
        self.assertEqual(vivo.status_code, 200)

    def test_o06_api_503_sin_base_de_datos(self):
        """O06 · Si la base de datos cae, la API responde 503 con Retry-After (degradación controlada).

        Requisito: RA9 (comportamiento ante fallo de una dependencia)
        Entrada: el listado de turnos lanza OperationalError (PostgreSQL detenido).
        Esperado: 503 {"codigo": "servicio_no_disponible"}, Retry-After 5, sin el texto interno;
        log ERROR con la causa.
        """
        from django.db import OperationalError

        c = self.cliente(self.ana.usuario)
        with (
            mock.patch("reservas.api.views.TurnoViewSet.list", side_effect=OperationalError("could not connect 10.0.0.5")),
            self.assertLogs("reservas.api.excepciones", logging.ERROR),
        ):
            r = c.get(reverse("api-turnos-list"))
        self.obtenido(http=r.status_code, cuerpo=r.json(), retry_after=r.get("Retry-After"))
        self.assertEqual((r.status_code, r.json()["codigo"], r["Retry-After"]), (503, "servicio_no_disponible", "5"))
        self.assertNotIn("10.0.0.5", r.content.decode())

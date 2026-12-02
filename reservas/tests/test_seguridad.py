"""Pruebas de seguridad (Fase 5b): amenazas del modelo STRIDE probadas.

Ver docs/seguridad/MODELO_AMENAZAS.md. Otras amenazas ya cubiertas por la
suite: IDOR por API (A06) y web (W03), matriz de roles (A03), sin
credenciales → 401 (A02), open redirect (W08).
"""
import logging
from unittest import mock

from django.core.cache import cache
from django.test import Client
from django.urls import reverse

from reservas.models import Reserva, Turno

from .test_api import BaseAPITestCase


class FuerzaBrutaTests(BaseAPITestCase):
    def setUp(self):
        cache.clear()  # el contador del throttle vive en la caché

    def test_s01_token_limitado_por_intentos(self):
        """S01 · Adivinar contraseñas en /auth/token/ se corta tras 20 intentos por minuto.

        Requisito: RA10 · STRIDE S (suplantación por fuerza bruta)
        Entrada: 21 POST seguidos con contraseñas erróneas desde la misma IP.
        Esperado: 20 respuestas 400; la 21.ª responde 429 demasiadas_solicitudes, aun con la
        contraseña correcta.
        """
        c = self.cliente()
        codigos = [
            c.post(reverse("api-token"), {"username": "ana", "password": f"intento{i}"}).status_code
            for i in range(20)
        ]
        bloqueada = c.post(reverse("api-token"), {"username": "ana", "password": "demo12345"})
        self.obtenido(primeros=sorted(set(codigos)), intento_21=[bloqueada.status_code, bloqueada.json()])
        self.assertEqual(set(codigos), {400})
        self.assertEqual((bloqueada.status_code, bloqueada.json()["codigo"]), (429, "demasiadas_solicitudes"))


class CsrfTests(BaseAPITestCase):
    def test_s02_formulario_sin_token_csrf_rechazado(self):
        """S02 · Un POST web sin token CSRF (petición forjada desde otro sitio) se rechaza.

        Requisito: RA10 · STRIDE T (manipulación) / CSRF
        Entrada: Ana con sesión iniciada; POST a solicitar sin csrfmiddlewaretoken.
        Esperado: 403 y ninguna reserva creada.
        """
        turno = self.crear_turno(cupos=2)
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.ana.usuario)
        r = c.post(reverse("estudiante_solicitar", args=[turno.id]))
        self.obtenido(http=r.status_code, reservas=Reserva.objects.filter(turno=turno).count())
        self.assertEqual(r.status_code, 403)
        self.assertFalse(Reserva.objects.filter(turno=turno).exists())


class InyeccionTests(BaseAPITestCase):
    def setUp(self):
        cache.clear()

    def test_s03_entradas_con_sql_no_alteran_consultas(self):
        """S03 · Cadenas con SQL en filtros, rutas y credenciales no alteran las consultas.

        Requisito: RA10 · STRIDE T/I (inyección SQL); el ORM parametriza todas las consultas
        Entrada: ?estado=ABIERTO' OR '1'='1; /reservas/1 OR 1=1/; usuario ' OR '1'='1 en el token.
        Esperado: filtro inválido ignorado (mismo listado que sin filtro), 404 en la ruta,
        400 en el token; ningún 500; la tabla de turnos intacta.
        """
        self.crear_turno(cupos=2)
        c = self.cliente(self.admin)
        antes = Turno.objects.count()
        filtro = c.get(reverse("api-turnos-list"), {"estado": "ABIERTO' OR '1'='1"})
        normal = c.get(reverse("api-turnos-list"))
        ruta = c.get("/api/v1/reservas/1%20OR%201=1/")
        token = self.cliente().post(reverse("api-token"), {"username": "' OR '1'='1", "password": "x' --"})
        self.obtenido(http=[filtro.status_code, ruta.status_code, token.status_code])
        self.assertEqual(filtro.status_code, 200)
        self.assertEqual(filtro.json(), normal.json())
        self.assertEqual((ruta.status_code, token.status_code), (404, 400))
        self.assertEqual(Turno.objects.count(), antes)


class ExposicionTests(BaseAPITestCase):
    def test_s04_error_interno_sin_detalles(self):
        """S04 · Un error no controlado no expone detalles internos y queda en el log con su id.

        Requisito: RA10 · STRIDE I (divulgación) / RA8
        Entrada: el listado de turnos lanza una excepción con un texto interno; DEBUG=False.
        Esperado: 500 sin el texto ni traza en el cuerpo; log ERROR con el mismo request_id.
        """
        c = self.cliente(self.ana.usuario)
        c.raise_request_exception = False
        with (
            mock.patch("reservas.api.views.TurnoViewSet.list", side_effect=RuntimeError("detalle-interno-xyz")),
            self.assertLogs("mesalibre.peticiones", logging.ERROR) as cm,
        ):
            r = c.get(reverse("api-turnos-list"))
        cuerpo = r.content.decode()
        self.obtenido(http=r.status_code, cuerpo=cuerpo[:80], log_estado=cm.records[-1].estado)
        self.assertEqual(r.status_code, 500)
        self.assertNotIn("detalle-interno-xyz", cuerpo)
        self.assertNotIn("Traceback", cuerpo)
        self.assertEqual(cm.records[-1].request_id, r["X-Request-ID"])

    def test_s05_cabeceras_de_seguridad(self):
        """S05 · Las respuestas llevan cabeceras contra clickjacking y sniffing de tipo.

        Requisito: RA10 · STRIDE T/I (navegador)
        Entrada: GET /accounts/login/ y GET /api/v1/turnos/.
        Esperado: X-Frame-Options DENY, X-Content-Type-Options nosniff, Referrer-Policy same-origin.
        """
        respuestas = [self.client.get(reverse("login")), self.cliente(self.ana.usuario).get(reverse("api-turnos-list"))]
        cabeceras = [(r["X-Frame-Options"], r["X-Content-Type-Options"], r["Referrer-Policy"]) for r in respuestas]
        self.obtenido(cabeceras=cabeceras)
        for c in cabeceras:
            self.assertEqual(c, ("DENY", "nosniff", "same-origin"))

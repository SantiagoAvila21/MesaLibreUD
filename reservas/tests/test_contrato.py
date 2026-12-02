"""Pruebas de contrato: la API cumple exactamente docs/api/openapi.yaml.

- C01: cada ruta y método del contrato existe en el código.
- C02: el contrato versionado es idéntico al generado desde el código y es OpenAPI válido.
- C03: TODAS las combinaciones ruta · método · código HTTP documentadas se
  ejercitan, y cada respuesta valida (modo estricto: sin campos no
  documentados) contra el esquema declarado. Los 4xx siguen {codigo, detalle}.
- C04: casos de borde fuera del camino feliz (JSON mal formado, id no numérico,
  método no permitido) responden con códigos controlados y sin 500.
"""
import io
from copy import deepcopy
from datetime import date
from pathlib import Path
from unittest import mock

import yaml
from django.conf import settings
from django.core.cache import cache
from django.core.management import call_command
from django.urls import Resolver404, resolve
from jsonschema import Draft202012Validator
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from reservas import services
from .base import BaseReservasTestCase

RUTA_CONTRATO = Path(settings.BASE_DIR) / "docs" / "api" / "openapi.yaml"
METODOS = ("get", "post", "put", "patch", "delete")


def cargar_contrato():
    return yaml.safe_load(RUTA_CONTRATO.read_text(encoding="utf-8"))


def a_json_schema(nodo):
    """Convierte un esquema OpenAPI 3.0 a JSON Schema 2020-12 en modo estricto.

    - ``nullable: true`` -> admite ``null``.
    - Objetos con ``properties`` sin ``additionalProperties`` -> no admiten
      campos extra (detecta respuestas con campos no documentados).
    """
    if isinstance(nodo, list):
        return [a_json_schema(n) for n in nodo]
    if not isinstance(nodo, dict):
        return nodo
    n = {k: a_json_schema(v) for k, v in nodo.items()}
    if "properties" in n and "additionalProperties" not in n:
        n["additionalProperties"] = False
    if n.pop("nullable", False):
        if "type" in n:
            n["type"] = [n["type"], "null"]
            if "enum" in n:
                n["enum"] = [*n["enum"], None]
        else:
            n = {"anyOf": [n, {"type": "null"}]}
    return n


class BaseContrato(BaseReservasTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.contrato = cargar_contrato()
        cls.componentes = a_json_schema(cls.contrato["components"])
        cls.documentadas = {
            (ruta, metodo.upper(), int(codigo))
            for ruta, ops in cls.contrato["paths"].items()
            for metodo, op in ops.items()
            if metodo in METODOS
            for codigo in op["responses"]
        }

    def cliente(self, usuario=None):
        c = APIClient()
        if usuario is not None:
            c.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.get_or_create(user=usuario)[0].key}")
        return c

    def esquema_respuesta(self, ruta, metodo, codigo):
        op = self.contrato["paths"][ruta][metodo.lower()]
        resp = op["responses"].get(str(codigo))
        if resp is None:
            return None
        contenido = resp.get("content", {}).get("application/json", {})
        return a_json_schema(contenido.get("schema")) if contenido else {}

    def validar(self, ruta, metodo, codigo, respuesta):
        """Comprueba código documentado, tipo de contenido y cuerpo contra el esquema."""
        self.assertEqual(respuesta.status_code, codigo, getattr(respuesta, "data", respuesta.content))
        esquema = self.esquema_respuesta(ruta, metodo, codigo)
        self.assertIsNotNone(esquema, f"{metodo} {ruta} -> {codigo} NO está documentado")
        self.assertTrue(respuesta["Content-Type"].startswith("application/json"))
        cuerpo = respuesta.json()
        validador = Draft202012Validator({**esquema, "components": self.componentes})
        errores = sorted(validador.iter_errors(cuerpo), key=lambda e: list(e.path))
        self.assertEqual(
            [f"{list(e.path)}: {e.message}" for e in errores], [], f"{metodo} {ruta} -> {codigo}"
        )
        if codigo >= 400:
            self.assertTrue({"codigo", "detalle"} <= set(cuerpo), cuerpo)
        return cuerpo


class RutasYEsquemaTests(BaseContrato):
    def test_c01_rutas_del_contrato_existen(self):
        """C01 · Cada ruta y método del contrato existe en el código.

        Requisito: R16
        Entrada: las rutas de docs/api/openapi.yaml con {id}=1.
        Esperado: todas resuelven a una vista de reservas.api que admite el método.
        """
        revisadas = 0
        for ruta, ops in self.contrato["paths"].items():
            url = ruta.replace("{id}", "1")
            try:
                coincidencia = resolve(url)
            except Resolver404:
                self.fail(f"La ruta del contrato {ruta} no existe")
            vista = coincidencia.func
            self.assertTrue(vista.__module__.startswith(("reservas.api", "rest_framework")), ruta)
            for metodo in (m for m in ops if m in METODOS):
                acciones = getattr(vista, "actions", None)
                if acciones is not None:
                    self.assertIn(metodo, acciones, f"{metodo.upper()} {ruta}")
                revisadas += 1
        self.obtenido(rutas=len(self.contrato["paths"]), operaciones=revisadas)
        self.assertEqual(revisadas, 11)

    def test_c02_contrato_versionado_igual_al_generado_y_valido(self):
        """C02 · El contrato versionado coincide con el generado desde el código y es OpenAPI 3 válido.

        Requisito: R16
        Entrada: `manage.py spectacular --validate` frente a docs/api/openapi.yaml.
        Esperado: textos idénticos; validación sin errores.
        """
        generado = io.StringIO()
        call_command("spectacular", "--validate", stdout=generado)
        iguales = generado.getvalue().strip() == RUTA_CONTRATO.read_text(encoding="utf-8").strip()
        self.obtenido(identicos=iguales, version_openapi=self.contrato["openapi"])
        self.assertTrue(
            iguales,
            "El contrato difiere del código: regenerar con "
            "`manage.py spectacular --file docs/api/openapi.yaml`",
        )


class CoberturaDelContratoTests(BaseContrato):
    def test_c03_todas_las_respuestas_documentadas(self):
        """C03 · Todas las combinaciones ruta·método·código del contrato se ejercitan y validan.

        Requisito: R16
        Entrada: escenarios por endpoint (camino feliz, sin token, rol incorrecto, inexistente, conflicto, turno pasado, datos inválidos, exceso de intentos).
        Esperado: 100 % de las combinaciones documentadas cubiertas; cada cuerpo valida en modo estricto; los 4xx traen {codigo, detalle}.
        """
        ejercitadas = set()
        anon = self.cliente()
        ana, bruno = self.cliente(self.ana.usuario), self.cliente(self.bruno.usuario)
        personal, admin = self.cliente(self.personal), self.cliente(self.admin)

        def caso(ruta, metodo, codigo, cliente, ids=None, datos=None):
            url = ruta.replace("{id}", str(ids)) if ids is not None else ruta
            with self.subTest(f"{metodo} {ruta} -> {codigo}"):
                resp = getattr(cliente, metodo.lower())(url, datos, format="json") if datos is not None else getattr(cliente, metodo.lower())(url)
                cuerpo = self.validar(ruta, metodo, codigo, resp)
                ejercitadas.add((ruta, metodo, codigo))
                return cuerpo

        # Datos: turno 1 cupo con Ana CONFIRMADA y Bruno EN_ESPERA; turno pasado; turno a cerrar.
        turno = self.crear_turno(cupos=1)
        pasado = self.crear_turno(cupos=1, fecha=date(2020, 1, 1))
        T, R, NO = "/api/v1/turnos/", "/api/v1/reservas/", 999999

        # --- auth/token ---
        TK = "/api/v1/auth/token/"
        caso(TK, "POST", 200, anon, datos={"username": "ana", "password": "demo12345"})
        caso(TK, "POST", 400, anon, datos={"username": "ana", "password": "mal"})
        cache.clear()
        with mock.patch.object(ScopedRateThrottle, "THROTTLE_RATES", {"auth": "1/min"}):
            anon.post(TK, {"username": "ana", "password": "mal"}, format="json")
            caso(TK, "POST", 429, anon, datos={"username": "ana", "password": "mal"})
        cache.clear()

        # --- turnos ---
        caso(T, "GET", 200, ana)
        caso(T, "GET", 401, anon)
        caso(T, "POST", 201, admin, datos={"fecha": "2031-03-03", "hora": "12:00", "cupos_totales": 5})
        caso(T, "POST", 400, admin, datos={"fecha": "2031-03-03", "hora": "12:00", "cupos_totales": 0})
        caso(T, "POST", 401, anon, datos={})
        caso(T, "POST", 403, ana, datos={"fecha": "2031-04-04", "hora": "12:00", "cupos_totales": 5})
        TD = T + "{id}/"
        caso(TD, "GET", 200, ana, turno.id)
        caso(TD, "GET", 401, anon, turno.id)
        caso(TD, "GET", 404, ana, NO)

        S = T + "{id}/solicitudes/"
        r_ana = caso(S, "POST", 201, ana, turno.id)
        r_bruno = caso(S, "POST", 201, bruno, turno.id)
        caso(S, "POST", 401, anon, turno.id)
        caso(S, "POST", 403, personal, turno.id)
        caso(S, "POST", 404, ana, NO)
        caso(S, "POST", 409, ana, turno.id)
        caso(S, "POST", 422, ana, pasado.id)

        TB = T + "{id}/tablero/"
        caso(TB, "GET", 200, personal, turno.id)
        caso(TB, "GET", 401, anon, turno.id)
        caso(TB, "GET", 403, ana, turno.id)
        caso(TB, "GET", 404, personal, NO)

        # --- reservas ---
        caso(R, "GET", 200, ana)
        caso(R, "GET", 401, anon)
        caso(R, "GET", 403, personal)
        RD = R + "{id}/"
        caso(RD, "GET", 200, bruno, r_bruno["id"])
        caso(RD, "GET", 401, anon, r_bruno["id"])
        caso(RD, "GET", 403, personal, r_bruno["id"])
        caso(RD, "GET", 404, ana, r_bruno["id"])  # ajena

        RT = R + "{id}/retiro/"
        caso(RT, "POST", 401, anon, r_ana["id"])
        caso(RT, "POST", 403, ana, r_ana["id"])
        caso(RT, "POST", 404, personal, NO)
        caso(RT, "POST", 409, personal, r_bruno["id"])  # en espera
        caso(RT, "POST", 200, personal, r_ana["id"])

        RC = R + "{id}/cancelar/"
        caso(RC, "POST", 401, anon, r_ana["id"])
        caso(RC, "POST", 403, personal, r_ana["id"])
        caso(RC, "POST", 404, bruno, r_ana["id"])  # ajena
        caso(RC, "POST", 409, ana, r_ana["id"])  # ya entregada
        caso(RC, "POST", 200, bruno, r_bruno["id"])

        TC = T + "{id}/cerrar/"
        caso(TC, "POST", 200, personal, turno.id)
        caso(TC, "POST", 401, anon, turno.id)
        caso(TC, "POST", 403, ana, turno.id)
        caso(TC, "POST", 404, personal, NO)

        faltantes = sorted(self.documentadas - ejercitadas)
        self.obtenido(
            combinaciones_documentadas=len(self.documentadas),
            ejercitadas=len(ejercitadas & self.documentadas),
            faltantes=faltantes or "ninguna",
            codigos=sorted({c for _, _, c in ejercitadas}),
        )
        self.assertEqual(faltantes, [], "Combinaciones del contrato sin ejercitar")

    def test_c04_casos_de_borde_sin_errores_500(self):
        """C04 · Casos de borde responden con códigos controlados y formato uniforme, nunca 500.

        Requisito: R16
        Entrada: JSON mal formado al crear turno; id no numérico; GET sobre una acción POST; tipos inválidos; reserva_id negativo.
        Esperado: 400 json_invalido; 404; 405 metodo_no_permitido; 400 validacion; 404. Ningún 5xx.
        """
        admin, ana = self.cliente(self.admin), self.cliente(self.ana.usuario)
        turno = self.crear_turno(cupos=1)
        r_json = admin.post("/api/v1/turnos/", "{no es json", content_type="application/json")
        r_id = ana.post("/api/v1/turnos/abc/solicitudes/")
        r_405 = ana.get(f"/api/v1/turnos/{turno.id}/solicitudes/")
        r_tipos = admin.post("/api/v1/turnos/", {"fecha": "ayer", "hora": "x", "cupos_totales": "muchos"}, format="json")
        r_neg = ana.post("/api/v1/reservas/-1/cancelar/")
        codigos = [r.status_code for r in (r_json, r_id, r_405, r_tipos, r_neg)]
        self.obtenido(
            http=codigos,
            codigos_error=[r_json.json()["codigo"], r_405.json()["codigo"], r_tipos.json()["codigo"]],
        )
        self.assertEqual(codigos, [400, 404, 405, 400, 404])
        self.assertEqual(r_json.json()["codigo"], "json_invalido")
        self.assertEqual(r_405.json()["codigo"], "metodo_no_permitido")
        self.assertEqual(set(r_tipos.json()["errores"]), {"fecha", "hora", "cupos_totales"})

    def test_c05_conversion_estricta_detecta_campos_no_documentados(self):
        """C05 · Control del propio validador: un campo no documentado o un tipo incorrecto se detectan.

        Requisito: R16
        Entrada: respuesta real de GET /turnos/{id}/ alterada (campo extra; cupos_totales como texto).
        Esperado: el validador reporta ambos errores (la prueba de contrato no es complaciente).
        """
        turno = self.crear_turno(cupos=1)
        cuerpo = self.cliente(self.ana.usuario).get(f"/api/v1/turnos/{turno.id}/").json()
        esquema = self.esquema_respuesta("/api/v1/turnos/{id}/", "GET", 200)
        validador = Draft202012Validator({**esquema, "components": self.componentes})
        alterado = deepcopy(cuerpo)
        alterado["campo_secreto"] = 1
        alterado["cupos_totales"] = "uno"
        mensajes = [e.message for e in validador.iter_errors(alterado)]
        self.obtenido(errores_detectados=len(mensajes), original_valido=validador.is_valid(cuerpo))
        self.assertTrue(validador.is_valid(cuerpo))
        self.assertEqual(len(mensajes), 2)

"""Pruebas de integración: la ficha por la API + verificación en la base de datos.

La ficha también se ejecuta contra un servidor HTTP real, sobre BD migrada y
sobre BD limpia, con ``scripts/integracion_ficha.py`` (evidencias en
docs/pruebas/evidencias/integracion/).
"""
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from reservas import services
from reservas.models import EstadoReserva

from .base import BaseReservasTestCase

# Consulta de verificación de la ficha (ADR 0001 §14), parametrizada. Es la
# misma que usa scripts/integracion_ficha.py contra el servidor real.
SQL_VERIFICACION = (
    Path(settings.BASE_DIR) / "scripts" / "sql" / "verificar_ficha.sql"
).read_text(encoding="utf-8")
ESPERADO_SQL = {
    "reasignaciones": 1,
    "entregas": 1,
    "pendientes": 1,
    "en_espera": 0,
    "libres": 0,
    "estado_camila": "CONFIRMADA",
}


def verificar_en_bd(turno_id):
    with connection.cursor() as cur:
        cur.execute(SQL_VERIFICACION, {"t": turno_id})
        columnas = [c[0] for c in cur.description]
        return dict(zip(columnas, cur.fetchone(), strict=True))


class FichaTests(BaseReservasTestCase):
    def cliente(self, usuario):
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.get_or_create(user=usuario)[0].key}")
        return c

    def test_i01_ficha_por_la_api_y_verificacion_sql(self):
        """I01 · Caso de la ficha completo por la API /api/v1/ y verificado con SQL.

        Requisito: R01, R02, R05, R07, R08, R09, R10
        Entrada: turno de 2 cupos; Ana, Bruno, Camila solicitan en orden; cancelar Ana ×2; retiro de Bruno ×2; tablero.
        Esperado: HTTP 201,201,201 / 200,200 / 200,200; tablero 1 entregado, 1 pendiente, 0 libres, 0 en espera; SQL: 1 reasignación, 1 entrega, Camila CONFIRMADA.
        """
        turno = self.crear_turno(cupos=2)
        ana, bruno, camila = (self.cliente(e.usuario) for e in (self.ana, self.bruno, self.camila))
        personal = self.cliente(self.personal)
        url_sol = reverse("api-turnos-solicitudes", args=[turno.id])

        sol = [c.post(url_sol) for c in (ana, bruno, camila)]
        id_ana, id_bruno, id_camila = (r.json()["id"] for r in sol)
        canc = [ana.post(reverse("api-reservas-cancelar", args=[id_ana])) for _ in range(2)]
        ret = [personal.post(reverse("api-reservas-retiro", args=[id_bruno])) for _ in range(2)]
        tab = personal.get(reverse("api-turnos-tablero", args=[turno.id])).json()
        hist = camila.get(reverse("api-reservas-detail", args=[id_camila])).json()["historial"]
        sql = verificar_en_bd(turno.id)

        codigos = [r.status_code for r in sol + canc + ret]
        tablero = {k: tab[k] for k in ("entregados", "pendientes_retiro", "cupos_libres", "en_espera", "reasignaciones")}
        self.obtenido(http=codigos, estados_solicitud=[r.json()["estado"] for r in sol], tablero=tablero, sql=sql)

        self.assertEqual(codigos, [201, 201, 201, 200, 200, 200, 200])
        self.assertEqual([r.json()["estado"] for r in sol], ["CONFIRMADA", "CONFIRMADA", "EN_ESPERA"])
        self.assertEqual(
            tablero,
            {"entregados": 1, "pendientes_retiro": 1, "cupos_libres": 0, "en_espera": 0, "reasignaciones": 1},
        )
        self.assertEqual(hist[-1]["tipo"], "CUPO_REASIGNADO")
        self.assertEqual(hist[-1]["reserva_relacionada"], id_ana)
        self.assertEqual(sql, ESPERADO_SQL)

    def test_i02_ficha_en_la_capa_de_dominio(self):
        """I02 · La misma ficha invocando directamente los servicios de dominio.

        Requisito: R05, R07, R08, R10
        Entrada: igual que I01, sin HTTP.
        Esperado: Ana CANCELADA, Bruno ENTREGADA, Camila CONFIRMADA; invariante 2 ≤ 2.
        """
        turno = self.crear_turno(cupos=2)
        ana, bruno, camila = (
            services.solicitar_cupo(turno_id=turno.id, estudiante_id=e.id)
            for e in (self.ana, self.bruno, self.camila)
        )
        for _ in range(2):
            services.cancelar_reserva(reserva_id=ana.id, estudiante_id=self.ana.id)
        for _ in range(2):
            services.registrar_retiro(reserva_id=bruno.id, personal=self.personal)
        turno.refresh_from_db()
        self.obtenido(estados=self.estados(ana, bruno, camila), ocupados=turno.ocupados, sql=verificar_en_bd(turno.id))
        self.assertEqual(
            self.estados(ana, bruno, camila),
            [EstadoReserva.CANCELADA, EstadoReserva.ENTREGADA, EstadoReserva.CONFIRMADA],
        )
        self.assertTrue(turno.cumple_invariante)
        self.assertEqual(verificar_en_bd(turno.id), ESPERADO_SQL)

"""Pruebas de integración de los comandos de gestión (datos demo y ensayo de carga)."""
import io

from django.contrib.auth.models import User
from django.core.management import call_command

from reservas.models import EstadoReserva, Estudiante, Reserva, Turno

from .base import BaseConcurrenciaTestCase, BaseReservasTestCase


class ComandosDemoTests(BaseReservasTestCase):
    def test_i08_crear_datos_demo_idempotente(self):
        """I08 · crear_datos_demo crea usuarios, grupos y un turno solicitable, y es idempotente.

        Requisito: R01, R14
        Entrada: ejecutar `manage.py crear_datos_demo` dos veces.
        Esperado: usuarios admin, personal, ana, bruno, camila; 1 turno de 2 cupos que admite solicitudes; sin duplicados.
        """
        for _ in range(2):
            call_command("crear_datos_demo", stdout=io.StringIO())
        usuarios = set(User.objects.filter(username__in=["admin", "personal", "ana", "bruno", "camila"]).values_list("username", flat=True))
        turno = Turno.objects.get(cupos_totales=2, hora__hour=12, fecha__gt="2026-01-01")
        self.obtenido(usuarios=sorted(usuarios), turnos=Turno.objects.count(), admite_solicitudes=turno.admite_solicitudes)
        self.assertEqual(len(usuarios), 5)
        self.assertEqual(Turno.objects.count(), 1)
        self.assertTrue(turno.admite_solicitudes)

    def test_i09_crear_turnos_demo_siembra_respetando_reglas(self):
        """I09 · crear_turnos_demo --reset --poblar siembra solo turnos solicitables y respeta la invariante.

        Requisito: R10, R14
        Entrada: `manage.py crear_turnos_demo --reset --poblar`.
        Esperado: turnos de hoy al viernes; ningún turno iniciado con reservas; ocupados ≤ cupos en todos.
        """
        call_command("crear_turnos_demo", "--reset", "--poblar", stdout=io.StringIO())
        turnos = list(Turno.objects.all())
        iniciados_con_reservas = [t.id for t in turnos if t.iniciado and t.reservas.exists()]
        violaciones = [t.id for t in turnos if not t.cumple_invariante]
        self.obtenido(turnos=len(turnos), reservas=Reserva.objects.count(), iniciados_con_reservas=iniciados_con_reservas, violaciones=violaciones)
        self.assertGreater(len(turnos), 0)
        self.assertEqual(iniciados_con_reservas, [])
        self.assertEqual(violaciones, [])


class EnsayoEscalamientoTests(BaseConcurrenciaTestCase):
    def test_i10_ensayo_escalamiento_mantiene_invariante(self):
        """I10 · El ensayo de escalamiento en proceso no viola la invariante.

        Requisito: R10
        Entrada: `manage.py ensayo_escalamiento --cupos 3 --solicitudes 8 --hilos 4`.
        Esperado: salida "Invariante (3 <= 3): OK"; 3 confirmadas y 5 en espera; 0 errores.
        """
        salida = io.StringIO()
        call_command("ensayo_escalamiento", "--cupos", "3", "--solicitudes", "8", "--hilos", "4", stdout=salida)
        texto = salida.getvalue()
        conf = Reserva.objects.filter(estado=EstadoReserva.CONFIRMADA).count()
        esp = Reserva.objects.filter(estado=EstadoReserva.EN_ESPERA).count()
        self.obtenido(confirmadas=conf, en_espera=esp, estudiantes=Estudiante.objects.count())
        self.assertIn("Invariante (3 <= 3): OK", texto)
        self.assertIn("Errores: 0", texto)
        self.assertEqual((conf, esp), (3, 5))


class PrepararCargaTests(BaseReservasTestCase):
    def test_i11_preparar_carga_genera_datos_y_tokens_validos(self):
        """I11 · preparar_carga crea turnos del ensayo y tokens que funcionan en la API.

        Requisito: R10, R15
        Entrada: `manage.py preparar_carga --estudiantes 3 --turnos 2 --cupos 5 --dia 7` dos veces seguidas.
        Esperado: JSON con 2 turnos de 5 cupos, 3 tokens de estudiante y 1 de personal; usuarios sin contraseña usable; la 2ª ejecución reemplaza los turnos; el token de estudiante responde 200 en /api/v1/turnos/.
        """
        import json

        from rest_framework.test import APIClient

        primera = json.loads(self._preparar())
        segunda = json.loads(self._preparar())
        turnos_2035 = Turno.objects.filter(fecha__year=2035)
        usuario = User.objects.get(username="carga_0000")
        cliente = APIClient()
        cliente.credentials(HTTP_AUTHORIZATION=f"Token {segunda['estudiantes'][0]}")
        http = cliente.get("/api/v1/turnos/").status_code
        self.obtenido(
            turnos=len(segunda["turnos"]),
            tokens=len(segunda["estudiantes"]),
            reemplazados=not set(primera["turnos"]) & set(segunda["turnos"]),
            turnos_en_bd=turnos_2035.count(),
            password_usable=usuario.has_usable_password(),
            http=http,
        )
        self.assertEqual((len(segunda["turnos"]), segunda["cupos"], len(segunda["estudiantes"])), (2, 5, 3))
        self.assertTrue(segunda["personal"])
        self.assertFalse(set(primera["turnos"]) & set(segunda["turnos"]))
        self.assertEqual(turnos_2035.count(), 2)
        self.assertFalse(usuario.has_usable_password())
        self.assertTrue(usuario.groups.filter(name="Estudiante").exists())
        self.assertEqual(http, 200)

    @staticmethod
    def _preparar():
        salida = io.StringIO()
        call_command("preparar_carga", "--estudiantes", "3", "--turnos", "2", "--cupos", "5", "--dia", "7", stdout=salida)
        return salida.getvalue()


class VerificarInvarianteTests(BaseReservasTestCase):
    def _ficha(self):
        from reservas import services

        turno = self.crear_turno(cupos=2)
        rs = [services.solicitar_cupo(turno_id=turno.id, estudiante_id=e.id) for e in (self.ana, self.bruno, self.camila)]
        services.cancelar_reserva(reserva_id=rs[0].id, estudiante_id=self.ana.id)
        services.registrar_retiro(reserva_id=rs[1].id, personal=self.personal)
        return turno, rs

    def test_i12_verificar_invariante_ok(self):
        """I12 · verificar_invariante confirma la invariante en el estado final y en el historial.

        Requisito: R10
        Entrada: la ficha (2 cupos; Ana cancela, Camila reasignada, Bruno retira); `verificar_invariante --anio 2030 --json` y la salida de texto.
        Esperado: 1 turno con cumple_final y cumple_historial; máximo del historial 2 ≤ 2; 1 reasignación; texto con "OK".
        """
        import json

        from reservas.invariante import verificar

        self._ficha()
        salida, texto = io.StringIO(), io.StringIO()
        call_command("verificar_invariante", "--anio", "2030", "--json", stdout=salida)
        call_command("verificar_invariante", stdout=texto)
        filas = json.loads(salida.getvalue())
        self.obtenido(filas=filas, texto=texto.getvalue().strip())
        self.assertEqual(len(filas), 1)
        f = filas[0]
        self.assertTrue(f["cumple_final"] and f["cumple_historial"])
        self.assertEqual((f["maximo_ocupados_historial"], f["reasignaciones"]), (2, 1))
        self.assertIn("OK", texto.getvalue())
        self.assertEqual(len(verificar()), 1)  # sin filtro: todos los turnos

    def test_i13_detecta_violacion_en_estado_final(self):
        """I13 · verificar_invariante detecta y falla si el estado final supera los cupos.

        Requisito: R10
        Entrada: ficha de 2 cupos; se fuerza por SQL (saltando el dominio) a CONFIRMADA una tercera reserva.
        Esperado: cumple_final = False; el comando termina con CommandError ("NO se cumple") y la salida dice VIOLADA.
        """
        from django.core.management.base import CommandError

        from reservas.models import Reserva

        turno, rs = self._ficha()
        nueva = Reserva.objects.create(turno=turno, estudiante=self.ana, estado=EstadoReserva.CONFIRMADA, solicitada_en=rs[2].solicitada_en)
        texto = io.StringIO()
        with self.assertRaises(CommandError):
            call_command("verificar_invariante", stdout=texto)
        self.obtenido(reserva_forzada=nueva.id, salida=texto.getvalue().strip())
        self.assertIn("VIOLADA", texto.getvalue())

    def test_i14_detecta_violacion_solo_en_el_historial(self):
        """I14 · Una violación pasada se detecta aunque el estado final ya cumpla.

        Requisito: R10
        Entrada: ficha de 2 cupos; se insertan en la bitácora un CONFIRMADA de una reserva extra y, después, su CANCELADA (ocupación momentánea 3 > 2; estado final correcto).
        Esperado: cumple_final = True, cumple_historial = False, máximo del historial 3; el comando falla.
        """
        from django.core.management.base import CommandError
        from django.utils import timezone

        from reservas.invariante import verificar_turno
        from reservas.models import EventoReserva, Reserva, TipoEvento

        turno, rs = self._ficha()
        extra = Reserva.objects.create(turno=turno, estudiante=self.ana, estado=EstadoReserva.CANCELADA, solicitada_en=timezone.now())
        EventoReserva.objects.create(reserva=extra, tipo=TipoEvento.CONFIRMADA, ocurrido_en=timezone.now())
        EventoReserva.objects.create(reserva=extra, tipo=TipoEvento.CANCELADA, ocurrido_en=timezone.now())
        f = verificar_turno(turno)
        self.obtenido(cumple_final=f["cumple_final"], cumple_historial=f["cumple_historial"], maximo=f["maximo_ocupados_historial"])
        self.assertTrue(f["cumple_final"])
        self.assertFalse(f["cumple_historial"])
        self.assertEqual(f["maximo_ocupados_historial"], 3)
        with self.assertRaises(CommandError):
            call_command("verificar_invariante", stdout=io.StringIO())

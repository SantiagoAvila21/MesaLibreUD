"""Pruebas de integración bajo concurrencia real (hilos + transacciones de PostgreSQL).

Usan TransactionTestCase: cada hilo abre su propia conexión, así que el bloqueo
``SELECT … FOR UPDATE`` del turno se ejercita de verdad (ADR 0001 §8.2).
"""
import threading
from concurrent.futures import ThreadPoolExecutor

from django.db import connection

from reservas import services
from reservas.models import Entrega, EstadoReserva, EventoReserva, Reserva, TipoEvento

from .base import BaseConcurrenciaTestCase, crear_estudiante, crear_turno


def en_paralelo(funcion, argumentos, hilos=None):
    """Ejecuta funcion(arg) en hilos que arrancan a la vez; devuelve resultados o excepciones."""
    barrera = threading.Barrier(hilos or len(argumentos))

    def tarea(arg):
        try:
            barrera.wait(timeout=10)
            return funcion(arg)
        except Exception as exc:  # noqa: BLE001 - se devuelve para inspeccionarla
            return exc
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=hilos or len(argumentos)) as ex:
        return list(ex.map(tarea, argumentos))


class ConcurrenciaTests(BaseConcurrenciaTestCase):
    def test_i03_solicitudes_simultaneas_no_superan_cupos(self):
        """I03 · 20 solicitudes simultáneas sobre 5 cupos nunca superan la capacidad.

        Requisito: R01, R02, R10
        Entrada: turno de 5 cupos; 20 estudiantes distintos solicitan a la vez (20 hilos).
        Esperado: 5 CONFIRMADA, 15 EN_ESPERA, 0 errores; ocupados = 5 ≤ 5.
        """
        turno = crear_turno(cupos=5)
        est = [crear_estudiante(f"c{i}", f"C{i:03d}", f"Conc {i}") for i in range(20)]
        res = en_paralelo(lambda e: services.solicitar_cupo(turno_id=turno.id, estudiante_id=e.id), est)
        errores = [r for r in res if isinstance(r, Exception)]
        conf = Reserva.objects.filter(turno=turno, estado=EstadoReserva.CONFIRMADA).count()
        esp = Reserva.objects.filter(turno=turno, estado=EstadoReserva.EN_ESPERA).count()
        self.obtenido(confirmadas=conf, en_espera=esp, errores=len(errores))
        self.assertEqual(errores, [])
        self.assertEqual((conf, esp), (5, 15))

    def test_i04_misma_solicitud_simultanea_del_mismo_estudiante(self):
        """I04 · Dos solicitudes simultáneas del mismo estudiante crean una sola reserva activa.

        Requisito: R03
        Entrada: Ana envía 2 solicitudes al mismo turno a la vez (doble clic / reintento).
        Esperado: 1 reserva creada y 1 Conflicto.
        """
        turno = crear_turno(cupos=2)
        ana = crear_estudiante("ana", "A0001", "Ana")
        res = en_paralelo(lambda _: services.solicitar_cupo(turno_id=turno.id, estudiante_id=ana.id), [1, 2])
        conflictos = sum(isinstance(r, services.Conflicto) for r in res)
        n = Reserva.objects.filter(turno=turno, estudiante=ana).count()
        self.obtenido(reservas=n, conflictos=conflictos)
        self.assertEqual((n, conflictos), (1, 1))

    def test_i05_cancelaciones_simultaneas_una_sola_reasignacion(self):
        """I05 · Dos cancelaciones simultáneas de la misma reserva reasignan una sola vez.

        Requisito: R07
        Entrada: 1 cupo; Ana CONFIRMADA, Bruno y Camila EN_ESPERA; 2 hilos cancelan a Ana a la vez.
        Esperado: 1 reasignación (Bruno); Camila sigue EN_ESPERA; 1 evento CANCELADA; 0 errores.
        """
        turno = crear_turno(cupos=1)
        ana, bruno, camila = (crear_estudiante(u, f"A{i}", u.title()) for i, u in enumerate(("ana", "bruno", "camila")))
        r_ana, r_bruno, r_camila = (services.solicitar_cupo(turno_id=turno.id, estudiante_id=e.id) for e in (ana, bruno, camila))
        res = en_paralelo(lambda _: services.cancelar_reserva(reserva_id=r_ana.id, estudiante_id=ana.id), [1, 2])
        reasig = EventoReserva.objects.filter(tipo=TipoEvento.CUPO_REASIGNADO).count()
        cancel = EventoReserva.objects.filter(reserva=r_ana, tipo=TipoEvento.CANCELADA).count()
        estados = self.estados(r_bruno, r_camila)
        self.obtenido(reasignaciones=reasig, eventos_cancelada=cancel, estados_bruno_camila=estados, errores=sum(isinstance(r, Exception) for r in res))
        self.assertEqual((reasig, cancel), (1, 1))
        self.assertEqual(estados, [EstadoReserva.CONFIRMADA, EstadoReserva.EN_ESPERA])

    def test_i06_retiros_simultaneos_una_sola_entrega(self):
        """I06 · Dos retiros simultáneos de la misma reserva registran una sola entrega.

        Requisito: R08
        Entrada: Bruno CONFIRMADA; 2 hilos del personal registran su retiro a la vez.
        Esperado: 1 Entrega; 1 evento ENTREGADA; Bruno ENTREGADA; 0 errores.
        """
        turno = crear_turno(cupos=1)
        bruno = crear_estudiante("bruno", "A0002", "Bruno")
        r = services.solicitar_cupo(turno_id=turno.id, estudiante_id=bruno.id)
        res = en_paralelo(lambda _: services.registrar_retiro(reserva_id=r.id, personal=self.personal), [1, 2])
        entregas = Entrega.objects.filter(reserva=r).count()
        eventos = EventoReserva.objects.filter(reserva=r, tipo=TipoEvento.ENTREGADA).count()
        self.obtenido(entregas=entregas, eventos_entregada=eventos, errores=sum(isinstance(x, Exception) for x in res))
        self.assertEqual((entregas, eventos), (1, 1))
        self.assertEqual(self.estados(r), [EstadoReserva.ENTREGADA])

    def test_i07_mezcla_concurrente_respeta_la_invariante(self):
        """I07 · Mezcla concurrente de solicitudes, cancelaciones y retiros respeta la invariante.

        Requisito: R10
        Entrada: 3 cupos; 3 confirmadas y 5 en espera; a la vez: 3 cancelaciones, 3 retiros y 4 solicitudes nuevas.
        Esperado: entregas + pendientes ≤ 3 al final y en la reconstrucción paso a paso de la bitácora.
        """
        turno = crear_turno(cupos=3)
        est = [crear_estudiante(f"m{i}", f"M{i:03d}", f"Mix {i}") for i in range(12)]
        rs = [services.solicitar_cupo(turno_id=turno.id, estudiante_id=e.id) for e in est[:8]]
        ops = (
            [("cancelar", rs[i], est[i]) for i in (0, 1, 2)]
            + [("retirar", rs[i], None) for i in (0, 1, 2)]
            + [("solicitar", None, e) for e in est[8:]]
        )

        def ejecutar(op):
            tipo, reserva, estudiante = op
            if tipo == "cancelar":
                return services.cancelar_reserva(reserva_id=reserva.id, estudiante_id=estudiante.id)
            if tipo == "retirar":
                return services.registrar_retiro(reserva_id=reserva.id, personal=self.personal)
            return services.solicitar_cupo(turno_id=turno.id, estudiante_id=estudiante.id)

        en_paralelo(ejecutar, ops)
        turno.refresh_from_db()
        maximo = maximo_ocupados_en_historial(turno.id)
        self.obtenido(ocupados_final=turno.ocupados, maximo_en_historial=maximo)
        self.assertLessEqual(turno.ocupados, 3)
        self.assertLessEqual(maximo, 3)


def maximo_ocupados_en_historial(turno_id):
    """Reconstruye la ocupación evento a evento y devuelve el máximo alcanzado.

    +1 al confirmar (CONFIRMADA o CUPO_REASIGNADO); −1 al cancelar una reserva
    que estaba confirmada. ENTREGADA no cambia la ocupación (pasa de pendiente
    a entregada).
    """
    ocupados = maximo = 0
    confirmadas = set()
    for ev in EventoReserva.objects.filter(reserva__turno_id=turno_id).order_by("ocurrido_en", "id"):
        if ev.tipo in (TipoEvento.CONFIRMADA, TipoEvento.CUPO_REASIGNADO):
            confirmadas.add(ev.reserva_id)
            ocupados += 1
        elif ev.tipo == TipoEvento.CANCELADA and ev.reserva_id in confirmadas:
            confirmadas.discard(ev.reserva_id)
            ocupados -= 1
        maximo = max(maximo, ocupados)
    return maximo

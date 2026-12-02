"""Pruebas unitarias de las reglas de dominio (reservas/services.py).

Cada prueba evalúa UNA regla con datos pequeños verificables a mano. Los IDs
(U01…) y los requisitos (R01…) están en docs/pruebas/PLAN_DE_PRUEBAS.md.
"""
from datetime import date, time, timedelta

from django.utils import timezone

from reservas import services
from reservas.models import (
    Entrega,
    EstadoReserva,
    EstadoTurno,
    EventoReserva,
    Reserva,
    TipoEvento,
    Turno,
)
from .base import BaseReservasTestCase, crear_estudiante

C, E, X, D, EXP = (
    EstadoReserva.CONFIRMADA,
    EstadoReserva.EN_ESPERA,
    EstadoReserva.CANCELADA,
    EstadoReserva.ENTREGADA,
    EstadoReserva.EXPIRADA,
)


def tipos(reserva):
    return list(reserva.eventos.order_by("id").values_list("tipo", flat=True))


class SolicitarTests(BaseReservasTestCase):
    def solicitar(self, turno, estudiante):
        return services.solicitar_cupo(turno_id=turno.id, estudiante_id=estudiante.id)

    def test_u01_confirma_con_cupo(self):
        """U01 · Confirma la reserva cuando hay cupo libre.

        Requisito: R01
        Entrada: turno de 2 cupos vacío; Ana solicita.
        Esperado: Ana CONFIRMADA con confirmada_en; eventos [SOLICITADA, CONFIRMADA]; 1 cupo libre.
        """
        turno = self.crear_turno(cupos=2)
        ana = self.solicitar(turno, self.ana)
        self.obtenido(estado=ana.estado, eventos=tipos(ana), libres=turno.cupos_libres)
        self.assertEqual(ana.estado, C)
        self.assertIsNotNone(ana.confirmada_en)
        self.assertEqual(tipos(ana), [TipoEvento.SOLICITADA, TipoEvento.CONFIRMADA])
        self.assertEqual(turno.cupos_libres, 1)

    def test_u02_limite_ultimo_cupo(self):
        """U02 · Caso límite: el último cupo se confirma y el siguiente espera.

        Requisito: R01, R02
        Entrada: turno de 1 cupo; Ana y luego Bruno solicitan.
        Esperado: Ana CONFIRMADA, Bruno EN_ESPERA; 0 libres.
        """
        turno = self.crear_turno(cupos=1)
        ana, bruno = self.solicitar(turno, self.ana), self.solicitar(turno, self.bruno)
        self.obtenido(estados=[ana.estado, bruno.estado], libres=turno.cupos_libres)
        self.assertEqual([ana.estado, bruno.estado], [C, E])
        self.assertEqual(turno.cupos_libres, 0)

    def test_u03_sin_cupo_va_a_espera(self):
        """U03 · Sin cupo, la solicitud entra a la lista de espera.

        Requisito: R02
        Entrada: turno de 1 cupo ocupado por Ana; Bruno solicita.
        Esperado: Bruno EN_ESPERA, posición 1; eventos [SOLICITADA, PUESTA_EN_ESPERA].
        """
        turno = self.crear_turno(cupos=1)
        self.solicitar(turno, self.ana)
        bruno = self.solicitar(turno, self.bruno)
        pos = services.posicion_en_espera(bruno)
        self.obtenido(estado=bruno.estado, posicion=pos, eventos=tipos(bruno))
        self.assertEqual(bruno.estado, E)
        self.assertEqual(pos, 1)
        self.assertEqual(tipos(bruno), [TipoEvento.SOLICITADA, TipoEvento.PUESTA_EN_ESPERA])

    def test_u04_posiciones_en_orden_de_llegada(self):
        """U04 · Las posiciones de espera siguen el orden de llegada.

        Requisito: R02, R06
        Entrada: turno de 1 cupo; Ana, Bruno y Camila solicitan en ese orden.
        Esperado: posiciones Bruno=1, Camila=2; Ana sin posición (confirmada).
        """
        turno = self.crear_turno(cupos=1)
        ana, bruno, camila = (self.solicitar(turno, e) for e in (self.ana, self.bruno, self.camila))
        pos = [services.posicion_en_espera(r) for r in (ana, bruno, camila)]
        self.obtenido(posiciones=pos)
        self.assertEqual(pos, [None, 1, 2])

    def test_u05_una_sola_solicitud_activa(self):
        """U05 · Rechaza una segunda solicitud activa del mismo estudiante en el turno.

        Requisito: R03
        Entrada: Ana ya tiene reserva CONFIRMADA en el turno; vuelve a solicitar.
        Esperado: Conflicto con reserva_id de la activa; sigue existiendo 1 sola reserva de Ana.
        """
        turno = self.crear_turno(cupos=2)
        ana = self.solicitar(turno, self.ana)
        with self.assertRaises(services.Conflicto) as ctx:
            self.solicitar(turno, self.ana)
        n = Reserva.objects.filter(turno=turno, estudiante=self.ana).count()
        self.obtenido(error=type(ctx.exception).__name__, reserva_id=ctx.exception.datos["reserva_id"], reservas_de_ana=n)
        self.assertEqual(ctx.exception.datos["reserva_id"], ana.id)
        self.assertEqual(n, 1)


class ReasignacionTests(BaseReservasTestCase):
    def preparar(self, cupos=1):
        """Ana confirmada; Bruno y Camila en espera (en ese orden)."""
        turno = self.crear_turno(cupos=cupos)
        rs = [
            services.solicitar_cupo(turno_id=turno.id, estudiante_id=e.id)
            for e in (self.ana, self.bruno, self.camila)
        ]
        return turno, rs

    def cancelar(self, reserva, estudiante):
        return services.cancelar_reserva(reserva_id=reserva.id, estudiante_id=estudiante.id)

    def test_u06_asigna_al_primero_en_espera(self):
        """U06 · Al cancelar una confirmada, el cupo pasa al primero en espera.

        Requisito: R05
        Entrada: 1 cupo; Ana CONFIRMADA, Bruno y Camila EN_ESPERA; se cancela Ana.
        Esperado: Ana CANCELADA, Bruno CONFIRMADA (CUPO_REASIGNADO -> Ana), Camila EN_ESPERA posición 1.
        """
        turno, (ana, bruno, camila) = self.preparar()
        self.cancelar(ana, self.ana)
        ev = bruno.eventos.get(tipo=TipoEvento.CUPO_REASIGNADO)
        camila.refresh_from_db()
        self.obtenido(
            estados=self.estados(ana, bruno, camila),
            reasignado_desde=ev.reserva_relacionada_id == ana.id,
            posicion_camila=services.posicion_en_espera(camila),
        )
        self.assertEqual(self.estados(ana, bruno, camila), [X, C, E])
        self.assertEqual(ev.reserva_relacionada_id, ana.id)
        self.assertEqual(services.posicion_en_espera(camila), 1)

    def test_u07_desempate_primero_por_hora(self):
        """U07 · El desempate usa primero la hora de solicitud, aunque el id sea mayor.

        Requisito: R06
        Entrada: 1 cupo; Ana CONFIRMADA; Bruno (id menor) y Camila (id mayor) en espera, pero Camila con solicitada_en 1 s ANTES.
        Esperado: al cancelar Ana se promueve Camila; Bruno sigue EN_ESPERA.
        """
        turno, (ana, bruno, camila) = self.preparar()
        Reserva.objects.filter(pk=camila.pk).update(solicitada_en=bruno.solicitada_en - timedelta(seconds=1))
        self.cancelar(ana, self.ana)
        self.obtenido(id_bruno_menor=bruno.id < camila.id, estados=self.estados(bruno, camila))
        self.assertLess(bruno.id, camila.id)
        self.assertEqual(self.estados(bruno, camila), [E, C])

    def test_u08_desempate_por_id_con_misma_hora(self):
        """U08 · Con la misma hora de solicitud, gana el id de reserva menor.

        Requisito: R06
        Entrada: 1 cupo; Ana CONFIRMADA; Bruno y Camila en espera con solicitada_en IDÉNTICO.
        Esperado: al cancelar Ana se promueve Bruno (id menor); Camila sigue EN_ESPERA.
        """
        turno, (ana, bruno, camila) = self.preparar()
        mismo = timezone.now()
        Reserva.objects.filter(pk__in=[bruno.pk, camila.pk]).update(solicitada_en=mismo)
        self.cancelar(ana, self.ana)
        self.obtenido(ids=[bruno.id, camila.id], estados=self.estados(bruno, camila))
        self.assertEqual(self.estados(bruno, camila), [C, E])

    def test_u09_cancelar_con_lista_vacia(self):
        """U09 · Cancelar con la lista de espera vacía no reasigna y libera el cupo.

        Requisito: R05
        Entrada: 2 cupos; solo Ana CONFIRMADA; se cancela Ana.
        Esperado: Ana CANCELADA; 0 eventos CUPO_REASIGNADO; 2 cupos libres.
        """
        turno = self.crear_turno(cupos=2)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        self.cancelar(ana, self.ana)
        n = EventoReserva.objects.filter(tipo=TipoEvento.CUPO_REASIGNADO).count()
        self.obtenido(estado=self.estados(ana)[0], reasignaciones=n, libres=turno.cupos_libres)
        self.assertEqual(self.estados(ana), [X])
        self.assertEqual(n, 0)
        self.assertEqual(turno.cupos_libres, 2)

    def test_u10_cancelar_en_espera_no_reasigna(self):
        """U10 · Cancelar una reserva en espera no reasigna y la fila avanza.

        Requisito: R05
        Entrada: 1 cupo; Ana CONFIRMADA, Bruno y Camila EN_ESPERA; se cancela Bruno.
        Esperado: Ana sigue CONFIRMADA; Bruno CANCELADA; Camila pasa a posición 1; 0 reasignaciones.
        """
        turno, (ana, bruno, camila) = self.preparar()
        self.cancelar(bruno, self.bruno)
        camila.refresh_from_db()
        n = EventoReserva.objects.filter(tipo=TipoEvento.CUPO_REASIGNADO).count()
        self.obtenido(estados=self.estados(ana, bruno, camila), posicion_camila=services.posicion_en_espera(camila), reasignaciones=n)
        self.assertEqual(self.estados(ana, bruno, camila), [C, X, E])
        self.assertEqual(services.posicion_en_espera(camila), 1)
        self.assertEqual(n, 0)

    def test_u11_cancelacion_repetida_no_reasigna_dos_veces(self):
        """U11 · Repetir la cancelación es idempotente: no reasigna un segundo cupo.

        Requisito: R07
        Entrada: 1 cupo; Ana CONFIRMADA, Bruno y Camila EN_ESPERA; se cancela Ana DOS veces.
        Esperado: 1 evento CANCELADA de Ana; 1 reasignación (Bruno); Camila sigue EN_ESPERA.
        """
        turno, (ana, bruno, camila) = self.preparar()
        self.cancelar(ana, self.ana)
        self.cancelar(ana, self.ana)
        cancel = ana.eventos.filter(tipo=TipoEvento.CANCELADA).count()
        reasig = EventoReserva.objects.filter(tipo=TipoEvento.CUPO_REASIGNADO).count()
        self.obtenido(eventos_cancelada=cancel, reasignaciones=reasig, estados=self.estados(ana, bruno, camila))
        self.assertEqual((cancel, reasig), (1, 1))
        self.assertEqual(self.estados(ana, bruno, camila), [X, C, E])

    def test_u12_no_promueve_sin_cupo_libre(self):
        """U12 · Defensa de la invariante: no se promueve si no hay cupo libre.

        Requisito: R10
        Entrada: 1 cupo ocupado por Ana; Bruno EN_ESPERA; se invoca promover_siguiente directamente.
        Esperado: no promueve a nadie; Bruno sigue EN_ESPERA.
        """
        turno, (ana, bruno, _) = self.preparar()
        promovido = services.promover_siguiente(turno=turno, reserva_cancelada=ana)
        self.obtenido(promovido=promovido, estado_bruno=self.estados(bruno)[0])
        self.assertIsNone(promovido)
        self.assertEqual(self.estados(bruno), [E])


class RetiroYTitularTests(BaseReservasTestCase):
    def test_u13_retiro_registra_entrega(self):
        """U13 · El retiro de una confirmada registra la entrega.

        Requisito: R08
        Entrada: Ana CONFIRMADA; el personal registra su retiro.
        Esperado: Ana ENTREGADA; 1 Entrega registrada por el personal; evento ENTREGADA.
        """
        turno = self.crear_turno(cupos=1)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        services.registrar_retiro(reserva_id=ana.id, personal=self.personal)
        entrega = Entrega.objects.get(reserva=ana)
        self.obtenido(estado=self.estados(ana)[0], registrada_por=entrega.registrada_por.username, ultimo_evento=tipos(ana)[-1])
        self.assertEqual(self.estados(ana), [D])
        self.assertEqual(entrega.registrada_por, self.personal)
        self.assertEqual(tipos(ana)[-1], TipoEvento.ENTREGADA)

    def test_u14_retiro_repetido_idempotente(self):
        """U14 · Registrar dos veces el mismo retiro no suma entregas.

        Requisito: R08
        Entrada: Ana CONFIRMADA; el personal registra su retiro DOS veces.
        Esperado: 1 Entrega; 1 evento ENTREGADA; Ana ENTREGADA.
        """
        turno = self.crear_turno(cupos=1)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        for _ in range(2):
            services.registrar_retiro(reserva_id=ana.id, personal=self.personal)
        entregas = Entrega.objects.filter(reserva=ana).count()
        eventos = ana.eventos.filter(tipo=TipoEvento.ENTREGADA).count()
        self.obtenido(entregas=entregas, eventos_entregada=eventos, estado=self.estados(ana)[0])
        self.assertEqual((entregas, eventos), (1, 1))
        self.assertEqual(self.estados(ana), [D])

    def test_u15_retiro_de_reserva_en_espera_rechazado(self):
        """U15 · No se puede retirar una reserva que no está confirmada.

        Requisito: R08
        Entrada: 1 cupo; Ana CONFIRMADA, Bruno EN_ESPERA; se intenta el retiro de Bruno.
        Esperado: Conflicto; Bruno sigue EN_ESPERA; 0 entregas.
        """
        turno = self.crear_turno(cupos=1)
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        bruno = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        with self.assertRaises(services.Conflicto):
            services.registrar_retiro(reserva_id=bruno.id)
        self.obtenido(error="Conflicto", estado_bruno=self.estados(bruno)[0], entregas=Entrega.objects.count())
        self.assertEqual(self.estados(bruno), [E])
        self.assertEqual(Entrega.objects.count(), 0)

    def test_u16_cancelar_entregada_rechazado(self):
        """U16 · Una reserva ya retirada no se puede cancelar.

        Requisito: R12
        Entrada: Ana ENTREGADA; Ana intenta cancelar.
        Esperado: Conflicto; Ana sigue ENTREGADA.
        """
        turno = self.crear_turno(cupos=1)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        services.registrar_retiro(reserva_id=ana.id, personal=self.personal)
        with self.assertRaises(services.Conflicto):
            services.cancelar_reserva(reserva_id=ana.id, estudiante_id=self.ana.id)
        self.obtenido(error="Conflicto", estado=self.estados(ana)[0])
        self.assertEqual(self.estados(ana), [D])

    def test_u17_cancelacion_ajena_rechazada(self):
        """U17 · Solo el estudiante titular puede cancelar su reserva.

        Requisito: R12
        Entrada: Ana CONFIRMADA; Bruno intenta cancelar la reserva de Ana.
        Esperado: NoEncontrado (no revela que existe); Ana sigue CONFIRMADA; sin eventos nuevos.
        """
        turno = self.crear_turno(cupos=2)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        antes = ana.eventos.count()
        with self.assertRaises(services.NoEncontrado):
            services.cancelar_reserva(reserva_id=ana.id, estudiante_id=self.bruno.id)
        self.obtenido(error="NoEncontrado", estado=self.estados(ana)[0], eventos_nuevos=ana.eventos.count() - antes)
        self.assertEqual(self.estados(ana), [C])
        self.assertEqual(ana.eventos.count(), antes)

    def test_u18_reserva_inexistente(self):
        """U18 · Cancelar o retirar una reserva inexistente da NoEncontrado.

        Requisito: R12
        Entrada: reserva_id = 999999.
        Esperado: NoEncontrado en cancelar y en registrar_retiro.
        """
        with self.assertRaises(services.NoEncontrado):
            services.cancelar_reserva(reserva_id=999999, estudiante_id=self.ana.id)
        with self.assertRaises(services.NoEncontrado):
            services.registrar_retiro(reserva_id=999999)
        self.obtenido(cancelar="NoEncontrado", retirar="NoEncontrado")


class CierreYReingresoTests(BaseReservasTestCase):
    def test_u19_cierre_pasa_espera_a_expirada(self):
        """U19 · Al cerrar el turno, la lista de espera pasa a EXPIRADA.

        Requisito: R11
        Entrada: 1 cupo; Ana CONFIRMADA, Bruno y Camila EN_ESPERA; el personal cierra el turno.
        Esperado: 2 expiradas; Ana sigue CONFIRMADA; turno CERRADO con cerrado_en; historial de Bruno termina en EXPIRADA.
        """
        turno = self.crear_turno(cupos=1)
        ana, bruno, camila = (
            services.solicitar_cupo(turno_id=turno.id, estudiante_id=e.id)
            for e in (self.ana, self.bruno, self.camila)
        )
        turno, n = services.cerrar_turno(turno_id=turno.id, actor=self.personal)
        self.obtenido(expiradas=n, estados=self.estados(ana, bruno, camila), turno=turno.estado, eventos_bruno=tipos(bruno))
        self.assertEqual(n, 2)
        self.assertEqual(self.estados(ana, bruno, camila), [C, EXP, EXP])
        self.assertEqual(turno.estado, EstadoTurno.CERRADO)
        self.assertIsNotNone(turno.cerrado_en)
        self.assertEqual(tipos(bruno), [TipoEvento.SOLICITADA, TipoEvento.PUESTA_EN_ESPERA, TipoEvento.EXPIRADA])

    def test_u20_cierre_repetido_idempotente(self):
        """U20 · Cerrar dos veces el turno no genera eventos nuevos.

        Requisito: R11
        Entrada: 1 cupo; Ana CONFIRMADA, Bruno EN_ESPERA; se cierra DOS veces.
        Esperado: 1ª vez 1 expirada; 2ª vez 0; 1 solo evento EXPIRADA de Bruno.
        """
        turno = self.crear_turno(cupos=1)
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        bruno = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        n1 = services.cerrar_turno(turno_id=turno.id)[1]
        n2 = services.cerrar_turno(turno_id=turno.id)[1]
        ev = bruno.eventos.filter(tipo=TipoEvento.EXPIRADA).count()
        self.obtenido(primera=n1, segunda=n2, eventos_expirada=ev)
        self.assertEqual((n1, n2, ev), (1, 0, 1))

    def test_u21_cierre_con_lista_vacia(self):
        """U21 · Caso límite: cerrar un turno sin personas en espera.

        Requisito: R11
        Entrada: 2 cupos; solo Ana CONFIRMADA; se cierra el turno.
        Esperado: 0 expiradas; turno CERRADO; Ana CONFIRMADA.
        """
        turno = self.crear_turno(cupos=2)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        turno, n = services.cerrar_turno(turno_id=turno.id)
        self.obtenido(expiradas=n, turno=turno.estado, estado_ana=self.estados(ana)[0])
        self.assertEqual((n, turno.estado), (0, EstadoTurno.CERRADO))
        self.assertEqual(self.estados(ana), [C])

    def test_u22_retiro_permitido_tras_cerrar(self):
        """U22 · Las reservas confirmadas siguen retirables tras el cierre.

        Requisito: R11, R08
        Entrada: Ana CONFIRMADA; se cierra el turno; se registra el retiro de Ana.
        Esperado: Ana ENTREGADA.
        """
        turno = self.crear_turno(cupos=1)
        ana = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        services.cerrar_turno(turno_id=turno.id)
        services.registrar_retiro(reserva_id=ana.id, personal=self.personal)
        self.obtenido(estado=self.estados(ana)[0])
        self.assertEqual(self.estados(ana), [D])

    def test_u23_cancelar_expirada_rechazado(self):
        """U23 · Una reserva expirada no se puede cancelar.

        Requisito: R11, R12
        Entrada: Bruno EXPIRADA tras el cierre; Bruno intenta cancelar.
        Esperado: Conflicto; Bruno sigue EXPIRADA.
        """
        turno = self.crear_turno(cupos=1)
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        bruno = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        services.cerrar_turno(turno_id=turno.id)
        with self.assertRaises(services.Conflicto):
            services.cancelar_reserva(reserva_id=bruno.id, estudiante_id=self.bruno.id)
        self.obtenido(error="Conflicto", estado=self.estados(bruno)[0])
        self.assertEqual(self.estados(bruno), [EXP])

    def test_u24_reingreso_al_final_de_la_fila(self):
        """U24 · Volver a pedir tras cancelar crea una reserva nueva al final de la fila.

        Requisito: R13
        Entrada: 1 cupo; Bruno CONFIRMADA; Ana (espera #1) y Camila (espera #2); Ana cancela y vuelve a solicitar.
        Esperado: reserva nueva de Ana (otro id, solicitada_en posterior) EN_ESPERA en posición 2, detrás de Camila.
        """
        turno = self.crear_turno(cupos=1)
        services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.bruno.id)
        ana1 = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        camila = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.camila.id)
        services.cancelar_reserva(reserva_id=ana1.id, estudiante_id=self.ana.id)
        ana2 = services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        pos = (services.posicion_en_espera(camila), services.posicion_en_espera(ana2))
        self.obtenido(id_nuevo=ana2.id != ana1.id, estado=ana2.estado, posiciones_camila_ana=pos)
        self.assertNotEqual(ana2.id, ana1.id)
        self.assertGreater(ana2.solicitada_en, ana1.solicitada_en)
        self.assertEqual(ana2.estado, E)
        self.assertEqual(pos, (1, 2))


class TurnosNoDisponiblesTests(BaseReservasTestCase):
    def test_u25_bloquea_turno_pasado(self):
        """U25 · No se aceptan solicitudes en un turno cuya fecha ya pasó.

        Requisito: R14
        Entrada: turno del 2020-01-01 12:00 (ABIERTO); Ana solicita.
        Esperado: TurnoNoDisponible; 0 reservas creadas.
        """
        turno = self.crear_turno(cupos=2, fecha=date(2020, 1, 1))
        with self.assertRaises(services.TurnoNoDisponible):
            services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        self.obtenido(error="TurnoNoDisponible", reservas=Reserva.objects.count())
        self.assertEqual(Reserva.objects.count(), 0)

    def test_u26_limite_inicio_del_turno(self):
        """U26 · Caso límite: un turno que inició hace 1 minuto se bloquea; uno que inicia en 2 minutos no.

        Requisito: R14
        Entrada: turno A con inicio = ahora − 1 min; turno B con inicio = ahora + 2 min (hora de Bogotá).
        Esperado: A → TurnoNoDisponible; B → Ana CONFIRMADA.
        """
        ahora = timezone.localtime()
        pasado, futuro = ahora - timedelta(minutes=1), ahora + timedelta(minutes=2)
        a = Turno.objects.create(fecha=pasado.date(), hora=pasado.time().replace(microsecond=0), cupos_totales=1)
        b = Turno.objects.create(fecha=futuro.date(), hora=futuro.time().replace(microsecond=0), cupos_totales=1)
        with self.assertRaises(services.TurnoNoDisponible):
            services.solicitar_cupo(turno_id=a.id, estudiante_id=self.ana.id)
        rb = services.solicitar_cupo(turno_id=b.id, estudiante_id=self.ana.id)
        self.obtenido(turno_iniciado="TurnoNoDisponible", turno_futuro=rb.estado)
        self.assertEqual(rb.estado, C)

    def test_u27_bloquea_turno_cerrado(self):
        """U27 · No se aceptan solicitudes en un turno cerrado.

        Requisito: R14
        Entrada: turno futuro con estado CERRADO; Ana solicita.
        Esperado: TurnoNoDisponible.
        """
        turno = self.crear_turno(cupos=2, estado=EstadoTurno.CERRADO)
        with self.assertRaises(services.TurnoNoDisponible) as ctx:
            services.solicitar_cupo(turno_id=turno.id, estudiante_id=self.ana.id)
        self.obtenido(error=type(ctx.exception).__name__)

    def test_u28_turno_inexistente(self):
        """U28 · Solicitar en un turno inexistente da NoEncontrado.

        Requisito: R14
        Entrada: turno_id = 999999.
        Esperado: NoEncontrado.
        """
        with self.assertRaises(services.NoEncontrado):
            services.solicitar_cupo(turno_id=999999, estudiante_id=self.ana.id)
        self.obtenido(error="NoEncontrado")


class InvarianteYTableroTests(BaseReservasTestCase):
    def test_u29_invariante_en_cada_paso(self):
        """U29 · La invariante entregas + pendientes ≤ cupos se cumple después de cada operación.

        Requisito: R10
        Entrada: 2 cupos; 5 estudiantes solicitan; cancelaciones, retiros y cierre intercalados (9 operaciones).
        Esperado: ocupados ≤ 2 tras cada una de las 9 operaciones.
        """
        turno = self.crear_turno(cupos=2)
        extra = [crear_estudiante(f"e{i}", f"E{i:03d}", f"Extra {i}") for i in (1, 2)]
        est = [self.ana, self.bruno, self.camila, *extra]
        r = {}
        maximos = []

        def paso(fn):
            fn()
            turno.refresh_from_db()
            maximos.append(turno.ocupados)
            self.assertLessEqual(turno.ocupados, turno.cupos_totales)

        for e in est:
            paso(lambda e=e: r.__setitem__(e.id, services.solicitar_cupo(turno_id=turno.id, estudiante_id=e.id)))
        paso(lambda: services.cancelar_reserva(reserva_id=r[self.ana.id].id, estudiante_id=self.ana.id))
        paso(lambda: services.registrar_retiro(reserva_id=r[self.bruno.id].id))
        paso(lambda: services.cancelar_reserva(reserva_id=r[self.camila.id].id, estudiante_id=self.camila.id))
        paso(lambda: services.cerrar_turno(turno_id=turno.id))
        self.obtenido(ocupados_por_paso=maximos, maximo=max(maximos))
        self.assertEqual(len(maximos), 9)

    def test_u30_resumen_del_tablero(self):
        """U30 · El tablero calcula entregas, pendientes, libres, espera y reasignaciones.

        Requisito: R09
        Entrada: 3 cupos; Ana, Bruno, Camila CONFIRMADA y 1 extra EN_ESPERA; Ana cancela (extra reasignado); retiro de Bruno.
        Esperado: entregados=1, pendientes=2, libres=0, espera=0, reasignaciones=1, invariante=True.
        """
        turno = self.crear_turno(cupos=3)
        extra = crear_estudiante("extra", "X001", "Extra")
        rs = {e.id: services.solicitar_cupo(turno_id=turno.id, estudiante_id=e.id) for e in (self.ana, self.bruno, self.camila, extra)}
        services.cancelar_reserva(reserva_id=rs[self.ana.id].id, estudiante_id=self.ana.id)
        services.registrar_retiro(reserva_id=rs[self.bruno.id].id)
        t = services.resumen_tablero(turno)
        got = {
            "entregados": len(t["entregados"]),
            "pendientes": len(t["pendientes"]),
            "libres": t["cupos_libres"],
            "espera": len(t["espera"]),
            "reasignaciones": len(t["reasignaciones"]),
            "invariante": t["cumple_invariante"],
        }
        self.obtenido(**got)
        self.assertEqual(
            got,
            {"entregados": 1, "pendientes": 2, "libres": 0, "espera": 0, "reasignaciones": 1, "invariante": True},
        )

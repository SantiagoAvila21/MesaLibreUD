"""Modelo de datos de MesaLibreUD (ADR 0001, sección 8).

Entidades: Turno, Estudiante, Reserva, Entrega y EventoReserva (bitácora de
solo inserción). Los valores del tablero (entregados, pendientes, cupos libres
y orden de espera) se CALCULAN, no se almacenan (sección 8.1).
"""
from datetime import datetime

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class EstadoTurno(models.TextChoices):
    ABIERTO = "ABIERTO", "Abierto"
    CERRADO = "CERRADO", "Cerrado"


class EstadoReserva(models.TextChoices):
    EN_ESPERA = "EN_ESPERA", "En espera"
    CONFIRMADA = "CONFIRMADA", "Confirmada"
    ENTREGADA = "ENTREGADA", "Entregada"
    CANCELADA = "CANCELADA", "Cancelada"
    EXPIRADA = "EXPIRADA", "Expirada"  # En espera al cerrar el turno (ADR 0001, 7.3)


class TipoEvento(models.TextChoices):
    SOLICITADA = "SOLICITADA", "Solicitada"
    CONFIRMADA = "CONFIRMADA", "Confirmada"
    PUESTA_EN_ESPERA = "PUESTA_EN_ESPERA", "Puesta en espera"
    CANCELADA = "CANCELADA", "Cancelada"
    CUPO_REASIGNADO = "CUPO_REASIGNADO", "Cupo reasignado"
    ENTREGADA = "ENTREGADA", "Entregada"
    EXPIRADA = "EXPIRADA", "Expirada"


# Estados "activos": ocupan el índice único parcial (una solicitud activa por turno).
ESTADOS_ACTIVOS = (
    EstadoReserva.EN_ESPERA,
    EstadoReserva.CONFIRMADA,
    EstadoReserva.ENTREGADA,
)

# Estados que ocupan un cupo del turno (invariante: ocupados <= cupos_totales).
ESTADOS_QUE_OCUPAN_CUPO = (
    EstadoReserva.CONFIRMADA,
    EstadoReserva.ENTREGADA,
)


class Turno(models.Model):
    """Turno del comedor: una fecha/hora con un número limitado de almuerzos."""

    fecha = models.DateField(help_text="Fecha del turno (hora de Bogotá).")
    hora = models.TimeField(help_text="Hora del turno (hora de Bogotá).")
    cupos_totales = models.PositiveIntegerField(help_text="Número de almuerzos disponibles.")
    estado = models.CharField(
        max_length=10, choices=EstadoTurno.choices, default=EstadoTurno.ABIERTO
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    cerrado_en = models.DateTimeField(
        null=True, blank=True, help_text="Instante en que el personal cerró el turno."
    )

    class Meta:
        ordering = ["fecha", "hora"]
        constraints = [
            models.CheckConstraint(
                check=Q(cupos_totales__gt=0), name="turno_cupos_positivos"
            ),
            models.UniqueConstraint(fields=["fecha", "hora"], name="turno_unico_fecha_hora"),
        ]

    def __str__(self):
        return f"{self.fecha} {self.hora} ({self.get_estado_display()})"

    @property
    def inicio(self):
        """Fecha y hora de inicio del turno como datetime consciente (America/Bogota)."""
        return timezone.make_aware(
            datetime.combine(self.fecha, self.hora), timezone.get_default_timezone()
        )

    @property
    def iniciado(self):
        """True si la hora de inicio ya pasó: no se aceptan más solicitudes (7.3)."""
        return self.inicio <= timezone.now()

    @property
    def admite_solicitudes(self):
        return self.estado == EstadoTurno.ABIERTO and not self.iniciado

    # --- Valores calculados (8.1) -------------------------------------
    @property
    def entregados(self):
        return self.reservas.filter(estado=EstadoReserva.ENTREGADA).count()

    @property
    def pendientes_retiro(self):
        return self.reservas.filter(estado=EstadoReserva.CONFIRMADA).count()

    @property
    def cupos_libres(self):
        return self.cupos_totales - (self.entregados + self.pendientes_retiro)

    @property
    def en_espera(self):
        return self.reservas.filter(estado=EstadoReserva.EN_ESPERA).order_by(
            "solicitada_en", "id"
        )

    @property
    def ocupados(self):
        """Entregados + confirmados pendientes de retiro (lado izquierdo de la invariante)."""
        return self.entregados + self.pendientes_retiro

    @property
    def cumple_invariante(self):
        return self.ocupados <= self.cupos_totales


class Estudiante(models.Model):
    """Perfil de estudiante, ligado 1:1 al usuario de Django."""

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil_estudiante"
    )
    codigo = models.CharField(max_length=32, unique=True, help_text="Código estudiantil único.")
    nombre = models.CharField(max_length=255)
    creado_en = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.nombre} ({self.codigo})"


class Reserva(models.Model):
    """Solicitud de cupo de un estudiante para un turno."""

    turno = models.ForeignKey(Turno, on_delete=models.CASCADE, related_name="reservas")
    estudiante = models.ForeignKey(Estudiante, on_delete=models.CASCADE, related_name="reservas")
    estado = models.CharField(
        max_length=12, choices=EstadoReserva.choices, default=EstadoReserva.EN_ESPERA
    )
    solicitada_en = models.DateTimeField(help_text="Instante en que se solicitó (desempate).")
    confirmada_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["solicitada_en", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["turno", "estudiante"],
                condition=Q(estado__in=ESTADOS_ACTIVOS),
                name="reserva_activa_unica_por_turno",
            ),
        ]

    def __str__(self):
        return f"{self.estudiante} @ {self.turno} [{self.get_estado_display()}]"


class Entrega(models.Model):
    """Registro de retiro de un almuerzo. OneToOne hace imposible retirar dos veces."""

    reserva = models.OneToOneField(Reserva, on_delete=models.CASCADE, related_name="entrega")
    entregada_en = models.DateTimeField()
    registrada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="entregas_registradas",
    )

    def __str__(self):
        return f"Entrega de {self.reserva.estudiante} ({self.entregada_en})"


class EventoReserva(models.Model):
    """Bitácora de solo inserción: nunca se edita ni se borra."""

    reserva = models.ForeignKey(Reserva, on_delete=models.CASCADE, related_name="eventos")
    tipo = models.CharField(max_length=20, choices=TipoEvento.choices)
    ocurrido_en = models.DateTimeField()
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eventos_registrados",
    )
    # En CUPO_REASIGNADO apunta a la reserva cancelada que liberó el cupo.
    reserva_relacionada = models.ForeignKey(
        Reserva,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eventos_relacionados",
    )

    class Meta:
        ordering = ["ocurrido_en", "id"]
        verbose_name = "Evento de reserva"
        verbose_name_plural = "Eventos de reserva"

    def __str__(self):
        return f"{self.tipo} de reserva #{self.reserva_id}"

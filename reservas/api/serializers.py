"""Serializadores de la API. Solo forma de los datos: las reglas están en services."""
from datetime import datetime

from django.db.models import Count, Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from reservas import services
from reservas.models import EstadoReserva, Estudiante, EventoReserva, Reserva, Turno


def turnos_con_conteos(queryset=None):
    """Turnos anotados con sus conteos en una sola consulta (sin N+1)."""
    qs = queryset if queryset is not None else Turno.objects.all()
    return qs.annotate(
        n_entregados=Count("reservas", filter=Q(reservas__estado=EstadoReserva.ENTREGADA)),
        n_pendientes=Count("reservas", filter=Q(reservas__estado=EstadoReserva.CONFIRMADA)),
        n_espera=Count("reservas", filter=Q(reservas__estado=EstadoReserva.EN_ESPERA)),
    ).order_by("fecha", "hora")


# ---------------------------------------------------------------------------
# Errores (documentación del contrato)
# ---------------------------------------------------------------------------
class ErrorSerializer(serializers.Serializer):
    codigo = serializers.CharField(help_text="Código estable del error, p. ej. `conflicto`.")
    detalle = serializers.CharField(help_text="Mensaje legible.")
    reserva_id = serializers.IntegerField(
        required=False, help_text="En un 409 por solicitud duplicada: la reserva activa."
    )
    errores = serializers.DictField(required=False, help_text="Errores por campo (400).")


class TokenSerializer(serializers.Serializer):
    token = serializers.CharField(help_text="Usar como `Authorization: Token <token>`.")


# ---------------------------------------------------------------------------
# Turnos
# ---------------------------------------------------------------------------
class TurnoSerializer(serializers.ModelSerializer):
    inicio = serializers.DateTimeField(read_only=True)
    admite_solicitudes = serializers.BooleanField(read_only=True)
    entregados = serializers.IntegerField(source="n_entregados", read_only=True)
    pendientes_retiro = serializers.IntegerField(source="n_pendientes", read_only=True)
    en_espera = serializers.IntegerField(source="n_espera", read_only=True)
    cupos_libres = serializers.SerializerMethodField()

    class Meta:
        model = Turno
        fields = [
            "id",
            "fecha",
            "hora",
            "cupos_totales",
            "estado",
            "inicio",
            "admite_solicitudes",
            "entregados",
            "pendientes_retiro",
            "cupos_libres",
            "en_espera",
            "cerrado_en",
        ]
        read_only_fields = ["estado", "cerrado_en"]

    @extend_schema_field(serializers.IntegerField())
    def get_cupos_libres(self, turno):
        return turno.cupos_totales - (turno.n_entregados + turno.n_pendientes)


class TurnoCrearSerializer(serializers.ModelSerializer):
    cupos_totales = serializers.IntegerField(min_value=1, max_value=10000)

    class Meta:
        model = Turno
        fields = ["fecha", "hora", "cupos_totales"]

    def validate(self, attrs):
        inicio = timezone.make_aware(
            datetime.combine(attrs["fecha"], attrs["hora"]), timezone.get_default_timezone()
        )
        if inicio <= timezone.now():
            raise serializers.ValidationError({"hora": "El turno debe iniciar en el futuro."})
        if Turno.objects.filter(fecha=attrs["fecha"], hora=attrs["hora"]).exists():
            raise serializers.ValidationError("Ya existe un turno en esa fecha y hora.")
        return attrs


class TurnoResumenSerializer(serializers.ModelSerializer):
    class Meta:
        model = Turno
        fields = ["id", "fecha", "hora", "estado"]


# ---------------------------------------------------------------------------
# Reservas
# ---------------------------------------------------------------------------
class EstudianteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Estudiante
        fields = ["id", "codigo", "nombre"]


class ReservaSerializer(serializers.ModelSerializer):
    turno = TurnoResumenSerializer(read_only=True)
    estudiante = EstudianteSerializer(read_only=True)
    posicion_en_espera = serializers.SerializerMethodField(
        help_text="Puesto en la lista de espera (1 = siguiente); null si no está en espera."
    )

    class Meta:
        model = Reserva
        fields = [
            "id",
            "turno",
            "estudiante",
            "estado",
            "solicitada_en",
            "confirmada_en",
            "posicion_en_espera",
        ]

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_posicion_en_espera(self, reserva):
        return services.posicion_en_espera(reserva)


class EventoSerializer(serializers.ModelSerializer):
    reserva_relacionada = serializers.PrimaryKeyRelatedField(
        read_only=True,
        allow_null=True,
        help_text="En CUPO_REASIGNADO: la reserva cancelada que liberó el cupo; null en los demás.",
    )

    class Meta:
        model = EventoReserva
        fields = ["tipo", "ocurrido_en", "reserva_relacionada"]


class ReservaDetalleSerializer(ReservaSerializer):
    historial = EventoSerializer(source="eventos", many=True, read_only=True)

    class Meta(ReservaSerializer.Meta):
        fields = ReservaSerializer.Meta.fields + ["historial"]


# ---------------------------------------------------------------------------
# Tablero y cierre
# ---------------------------------------------------------------------------
class FilaEntregaSerializer(serializers.Serializer):
    reserva_id = serializers.IntegerField(source="id")
    estudiante = EstudianteSerializer()
    entregada_en = serializers.DateTimeField(source="entrega.entregada_en")


class FilaPendienteSerializer(serializers.Serializer):
    reserva_id = serializers.IntegerField(source="id")
    estudiante = EstudianteSerializer()
    confirmada_en = serializers.DateTimeField()


class FilaEsperaSerializer(serializers.Serializer):
    posicion = serializers.IntegerField()
    reserva_id = serializers.IntegerField(source="id")
    estudiante = EstudianteSerializer()
    solicitada_en = serializers.DateTimeField()


class FilaReasignacionSerializer(serializers.Serializer):
    reserva_id = serializers.IntegerField(source="reserva.id")
    estudiante = EstudianteSerializer(source="reserva.estudiante")
    cupo_liberado_por_reserva = serializers.IntegerField(
        source="reserva_relacionada.id", allow_null=True
    )
    cupo_liberado_por = EstudianteSerializer(source="reserva_relacionada.estudiante", allow_null=True)
    ocurrido_en = serializers.DateTimeField()


class TableroSerializer(serializers.Serializer):
    turno = TurnoResumenSerializer()
    cupos_totales = serializers.IntegerField(source="turno.cupos_totales")
    entregados = serializers.IntegerField(source="n_entregados")
    pendientes_retiro = serializers.IntegerField(source="n_pendientes")
    cupos_libres = serializers.IntegerField()
    en_espera = serializers.IntegerField(source="n_espera")
    reasignaciones = serializers.IntegerField(source="n_reasignaciones")
    cumple_invariante = serializers.BooleanField(
        help_text="entregados + pendientes_retiro <= cupos_totales"
    )
    detalle_entregas = FilaEntregaSerializer(source="entregados_lista", many=True)
    detalle_pendientes = FilaPendienteSerializer(source="pendientes", many=True)
    detalle_espera = FilaEsperaSerializer(source="espera", many=True)
    detalle_reasignaciones = FilaReasignacionSerializer(source="reasignaciones_lista", many=True)

    @staticmethod
    def desde_resumen(resumen):
        """Adapta el dict de services.resumen_tablero() a los nombres del contrato."""
        for i, r in enumerate(resumen["espera"], start=1):
            r.posicion = i
        return {
            **resumen,
            "entregados_lista": resumen["entregados"],
            "reasignaciones_lista": resumen["reasignaciones"],
            "n_entregados": len(resumen["entregados"]),
            "n_pendientes": len(resumen["pendientes"]),
            "n_espera": len(resumen["espera"]),
            "n_reasignaciones": len(resumen["reasignaciones"]),
        }


class CierreSerializer(serializers.Serializer):
    turno = TurnoResumenSerializer()
    expiradas = serializers.IntegerField(help_text="Reservas EN_ESPERA que pasaron a EXPIRADA.")

"""Vistas de la API /api/v1/ (ADR 0001 §10, ADR 0002).

No contienen reglas de negocio: validan la forma de la petición, llaman a
``reservas.services`` y serializan el resultado. Los errores de dominio se
traducen a HTTP en ``excepciones.manejar_excepcion``.
"""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.authtoken.serializers import AuthTokenSerializer
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from reservas import services
from reservas.models import EstadoTurno, Reserva, Turno

from . import serializers as s
from .permisos import EsAdministrador, EsEstudiante, EsPersonal, EsPersonalOAdministrador

ERR = s.ErrorSerializer
R401 = OpenApiResponse(ERR, description="Sin credenciales o token inválido.")
R403 = OpenApiResponse(ERR, description="El rol no permite la acción.")
R404 = OpenApiResponse(ERR, description="No existe o no pertenece al solicitante.")
R409 = OpenApiResponse(ERR, description="Estado incompatible con la operación.")
R422 = OpenApiResponse(ERR, description="Turno cerrado o ya iniciado.")
R429 = OpenApiResponse(ERR, description="Demasiados intentos; reintentar más tarde.")


class ObtenerToken(ObtainAuthToken):
    """POST usuario/contraseña -> token. Limitado por tasa (scope `auth`)."""

    throttle_scope = "auth"
    throttle_classes = [ScopedRateThrottle]

    @extend_schema(
        summary="Obtener token de acceso",
        description="Público. Devuelve el token para la cabecera `Authorization: Token <token>`.",
        auth=[],
        request=AuthTokenSerializer,
        responses={
            200: s.TokenSerializer,
            400: OpenApiResponse(ERR, description="Credenciales inválidas o incompletas."),
            429: R429,
        },
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)


class TurnoViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet
):
    queryset = Turno.objects.all()
    serializer_class = s.TurnoSerializer
    lookup_value_regex = r"\d+"  # ids enteros: /turnos/abc/ responde 404, no 500

    def get_queryset(self):
        qs = s.turnos_con_conteos()
        estado = self.request.query_params.get("estado")
        if estado in EstadoTurno.values:
            qs = qs.filter(estado=estado)
        return qs

    def get_permissions(self):
        permisos = {
            "create": [EsAdministrador],
            "solicitudes": [EsEstudiante],
            "tablero": [EsPersonalOAdministrador],
            "cerrar": [EsPersonalOAdministrador],
        }.get(self.action)
        if permisos:
            return [p() for p in permisos]
        return super().get_permissions()

    @extend_schema(
        summary="Listar turnos",
        parameters=[OpenApiParameter("estado", enum=EstadoTurno.values, required=False)],
        responses={200: s.TurnoSerializer(many=True), 401: R401},
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @extend_schema(summary="Consultar un turno", responses={200: s.TurnoSerializer, 401: R401, 404: R404})
    def retrieve(self, request, *args, **kwargs):
        return super().retrieve(request, *args, **kwargs)

    @extend_schema(
        summary="Crear turno (Administrador)",
        request=s.TurnoCrearSerializer,
        responses={
            201: s.TurnoSerializer,
            400: OpenApiResponse(ERR, description="Datos inválidos."),
            401: R401,
            403: R403,
        },
    )
    def create(self, request, *args, **kwargs):
        entrada = s.TurnoCrearSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        turno = entrada.save()
        turno = s.turnos_con_conteos().get(pk=turno.pk)
        return Response(s.TurnoSerializer(turno).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        summary="Solicitar cupo en el turno (Estudiante)",
        description=(
            "Confirma la reserva si hay cupo libre; si no, la pone EN_ESPERA al final de la "
            "fila (orden: solicitada_en, id). Máximo una solicitud activa por turno."
        ),
        request=None,
        responses={201: s.ReservaSerializer, 401: R401, 403: R403, 404: R404, 409: R409, 422: R422},
    )
    @action(detail=True, methods=["post"])
    def solicitudes(self, request, pk=None):
        reserva = services.solicitar_cupo(
            turno_id=int(pk), estudiante_id=request.user.perfil_estudiante.id, actor=request.user
        )
        return Response(s.ReservaSerializer(reserva).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        summary="Tablero del turno (Personal / Administrador)",
        responses={200: s.TableroSerializer, 401: R401, 403: R403, 404: R404},
    )
    @action(detail=True, methods=["get"])
    def tablero(self, request, pk=None):
        turno = get_object_or_404(Turno, pk=pk)
        datos = s.TableroSerializer.desde_resumen(services.resumen_tablero(turno))
        return Response(s.TableroSerializer(datos).data)

    @extend_schema(
        summary="Cerrar el turno (Personal / Administrador)",
        description="Idempotente. Las reservas EN_ESPERA pasan a EXPIRADA; las confirmadas siguen retirables.",
        request=None,
        responses={200: s.CierreSerializer, 401: R401, 403: R403, 404: R404},
    )
    @action(detail=True, methods=["post"])
    def cerrar(self, request, pk=None):
        turno, expiradas = services.cerrar_turno(turno_id=int(pk), actor=request.user)
        return Response(s.CierreSerializer({"turno": turno, "expiradas": expiradas}).data)


class ReservaViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = s.ReservaSerializer
    lookup_value_regex = r"\d+"

    def get_queryset(self):
        # Un estudiante solo ve sus propias reservas; las ajenas responden 404.
        perfil = getattr(self.request.user, "perfil_estudiante", None)
        qs = Reserva.objects.select_related("turno", "estudiante").order_by("-solicitada_en", "-id")
        return qs.filter(estudiante=perfil) if perfil else qs.none()

    def get_serializer_class(self):
        return s.ReservaDetalleSerializer if self.action == "retrieve" else s.ReservaSerializer

    def get_permissions(self):
        if self.action == "retiro":
            return [EsPersonal()]
        return [EsEstudiante()]

    @extend_schema(
        summary="Mis reservas (Estudiante)",
        responses={200: s.ReservaSerializer(many=True), 401: R401, 403: R403},
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @extend_schema(
        summary="Estado e historial de una reserva propia (Estudiante)",
        responses={200: s.ReservaDetalleSerializer, 401: R401, 403: R403, 404: R404},
    )
    def retrieve(self, request, *args, **kwargs):
        return super().retrieve(request, *args, **kwargs)

    @extend_schema(
        summary="Cancelar una reserva propia (Estudiante titular)",
        description=(
            "CONFIRMADA: se cancela y el cupo pasa al primero en espera en la misma transacción. "
            "EN_ESPERA: se cancela sin reasignar. CANCELADA: 200 idempotente sin cambios. "
            "ENTREGADA/EXPIRADA: 409."
        ),
        request=None,
        responses={200: s.ReservaSerializer, 401: R401, 403: R403, 404: R404, 409: R409},
    )
    @action(detail=True, methods=["post"])
    def cancelar(self, request, pk=None):
        reserva = services.cancelar_reserva(
            reserva_id=int(pk), estudiante_id=request.user.perfil_estudiante.id, actor=request.user
        )
        return Response(s.ReservaSerializer(reserva).data)

    @extend_schema(
        summary="Registrar retiro (Personal)",
        description="Idempotente: repetirlo devuelve 200 sin sumar entregas. Solo reservas CONFIRMADA.",
        request=None,
        responses={200: s.ReservaSerializer, 401: R401, 403: R403, 404: R404, 409: R409},
    )
    @action(detail=True, methods=["post"])
    def retiro(self, request, pk=None):
        reserva = services.registrar_retiro(reserva_id=int(pk), personal=request.user)
        return Response(s.ReservaSerializer(reserva).data)

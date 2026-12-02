from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import ObtenerToken, ReservaViewSet, TurnoViewSet

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False
router.register("turnos", TurnoViewSet, basename="api-turnos")
router.register("reservas", ReservaViewSet, basename="api-reservas")

urlpatterns = [
    path("auth/token/", ObtenerToken.as_view(), name="api-token"),
    *router.urls,
]

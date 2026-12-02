from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    # Estudiante
    path("estudiante/", views.home_estudiante, name="estudiante_home"),
    path(
        "estudiante/turnos/<int:turno_id>/solicitar/",
        views.solicitar,
        name="estudiante_solicitar",
    ),
    path(
        "estudiante/reservas/<int:reserva_id>/cancelar/",
        views.cancelar,
        name="estudiante_cancelar",
    ),
    path(
        "estudiante/reservas/<int:reserva_id>/",
        views.detalle_reserva,
        name="estudiante_detalle",
    ),
    # Personal
    path("personal/", views.home_personal, name="personal_home"),
    path("personal/turnos/<int:turno_id>/tablero/", views.tablero, name="personal_tablero"),
    path(
        "personal/turnos/<int:turno_id>/cerrar/", views.cerrar_turno, name="personal_cerrar_turno"
    ),
    path("personal/reservas/<int:reserva_id>/retirar/", views.retirar, name="personal_retirar"),
]

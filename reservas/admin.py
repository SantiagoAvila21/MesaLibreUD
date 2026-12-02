from django.contrib import admin

from .models import Entrega, Estudiante, EventoReserva, Reserva, Turno


@admin.register(Turno)
class TurnoAdmin(admin.ModelAdmin):
    list_display = ("fecha", "hora", "cupos_totales", "estado", "creado_en")
    list_filter = ("estado", "fecha")
    search_fields = ("fecha",)
    ordering = ("-fecha", "-hora")


@admin.register(Estudiante)
class EstudianteAdmin(admin.ModelAdmin):
    list_display = ("codigo", "nombre", "usuario")
    search_fields = ("codigo", "nombre", "usuario__username")


@admin.register(Reserva)
class ReservaAdmin(admin.ModelAdmin):
    list_display = ("id", "estudiante", "turno", "estado", "solicitada_en", "confirmada_en")
    list_filter = ("estado",)
    search_fields = ("estudiante__codigo", "estudiante__nombre")
    # Los cambios de estado deben pasar por la capa de dominio (services).
    readonly_fields = ("estado", "solicitada_en", "confirmada_en")


@admin.register(Entrega)
class EntregaAdmin(admin.ModelAdmin):
    list_display = ("reserva", "entregada_en", "registrada_por")
    readonly_fields = ("reserva", "entregada_en", "registrada_por")

    def has_add_permission(self, request):
        return False


@admin.register(EventoReserva)
class EventoReservaAdmin(admin.ModelAdmin):
    list_display = ("id", "reserva", "tipo", "ocurrido_en", "actor", "reserva_relacionada")
    list_filter = ("tipo",)
    readonly_fields = ("reserva", "tipo", "ocurrido_en", "actor", "reserva_relacionada")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

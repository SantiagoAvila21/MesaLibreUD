from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from . import salud

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("django.contrib.auth.urls")),
    # API REST (ADR 0002) y su contrato OpenAPI 3.
    path("api/v1/", include("reservas.api.urls")),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="api-schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="api-schema"), name="api-docs"),
    # Sondas de salud.
    path("healthz", salud.healthz, name="healthz"),
    path("readyz", salud.readyz, name="readyz"),
    path("", include("reservas.urls")),
]

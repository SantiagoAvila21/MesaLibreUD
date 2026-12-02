"""Configuración de Django para MesaLibreUD.

La configuración sensible (SECRET_KEY, credenciales de PostgreSQL) se inyecta
por variables de entorno. Los valores por defecto son SOLO para desarrollo
local y deben sobreescribirse en producción (ver .env.example y README).
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env(key, default=None):
    """Lee una variable de entorno con un valor por defecto."""
    return os.environ.get(key, default)


def env_bool(key, default=False):
    val = env(key, str(default)).lower()
    return val in ("1", "true", "yes", "on")


# --- Seguridad -------------------------------------------------------------
SECRET_KEY = env("DJANGO_SECRET_KEY", "clave-insegura-solo-desarrollo")
DEBUG = env_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = [
    h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()
]

# --- Aplicaciones ----------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework.authtoken",
    "drf_spectacular",
    "reservas",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "mesalibre.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "mesalibre.wsgi.application"

# --- Base de datos ---------------------------------------------------------
# PostgreSQL es la base para las solicitudes y transacciones (ver ADR 0001).
# En local, por defecto se apunta a un contenedor en el puerto 5433 para no
# chocar con otros servicios. Docker Compose sobreescribe HOST/PORT a db/5432.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB", "mesalibre"),
        "USER": env("POSTGRES_USER", "mesalibre"),
        "PASSWORD": env("POSTGRES_PASSWORD", "mesalibre"),
        "HOST": env("POSTGRES_HOST", "127.0.0.1"),
        "PORT": env("POSTGRES_PORT", "5433"),
        "CONN_MAX_AGE": int(env("CONN_MAX_AGE", "60")),
    }
}

# --- Autenticación ---------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "login"

# --- Internacionalización --------------------------------------------------
LANGUAGE_CODE = "es-co"
TIME_ZONE = "America/Bogota"  # Fecha/hora de los turnos en hora de Bogotá.
USE_I18N = True
USE_TZ = True

# --- Archivos estáticos ----------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Runner con informe de ejecución opcional (--informe DIR). Ver docs/pruebas/.
TEST_RUNNER = "reservas.tests.runner.RunnerConInforme"

# --- API REST (ADR 0002) ---------------------------------------------------
REST_FRAMEWORK = {
    # Token primero: sin credenciales la API responde 401 (no 403).
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.TokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "reservas.api.excepciones.manejar_excepcion",
    # Limita intentos de obtención de token (fuerza bruta). Ajustable para la
    # prueba de carga, donde todos los usuarios virtuales salen de una IP.
    "DEFAULT_THROTTLE_RATES": {"auth": env("DRF_THROTTLE_AUTH", "20/min")},
}

SPECTACULAR_SETTINGS = {
    "TITLE": "MesaLibreUD API",
    "DESCRIPTION": (
        "Reservas de almuerzos del comedor universitario: turnos, solicitudes, "
        "lista de espera con reasignación (ADR 0001) y retiros."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "SCHEMA_PATH_PREFIX": r"/api/v1",
    "ENUM_NAME_OVERRIDES": {
        "EstadoTurnoEnum": "reservas.models.EstadoTurno",
        "EstadoReservaEnum": "reservas.models.EstadoReserva",
        "TipoEventoEnum": "reservas.models.TipoEvento",
    },
}

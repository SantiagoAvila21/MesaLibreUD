# Imagen de la aplicación Django (gunicorn). Sin secretos: se inyectan por
# variables de entorno al arrancar (ADR 0001 §12.1).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Parches de seguridad de Debian publicados después de la imagen base (Trivy
# los reporta como "fixed"; p. ej. libzstd1 CVE-2026-124851 en la Fase 5b).
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*

# Usuario sin privilegios para ejecutar la aplicación.
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

COPY requirements.txt .
# pip no se usa en ejecución: se desinstala tras instalar las dependencias. Así
# la imagen no arrastra sus CVE (Trivy, Fase 5b: pip 25.0.1 y el setuptools
# que trae incluido) y hay menos superficie de ataque.
RUN pip install -r requirements.txt && pip uninstall -y pip

COPY --chown=app:app . .
RUN mkdir -p /app/staticfiles && chown app:app /app/staticfiles

USER app

# Versión desplegada (trazabilidad): la fija el build (CI o deploy.sh).
ARG GIT_SHA=desconocido
ENV GIT_SHA=${GIT_SHA} \
    GUNICORN_WORKERS=2

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
  CMD python -c "import sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2).status == 200 else 1)"

CMD ["sh", "-c", "exec gunicorn mesalibre.wsgi:application --bind 0.0.0.0:8000 --workers ${GUNICORN_WORKERS} --access-logfile - --error-logfile -"]

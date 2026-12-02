#!/usr/bin/env bash
# Despliegue EN la EC2 (ADR 0001 §9.5 y §12.1). Lo invoca deploy/aws/desplegar.sh
# (operador) o el workflow de CI por SSH, con la versión ya copiada en
# /opt/mesalibre/current.
#
# Secretos: se reciben en memoria por variables de entorno (POSTGRES_PASSWORD,
# DJANGO_SECRET_KEY) desde el operador, que los lee de SSM Parameter Store.
# Si no llegan y la instancia tiene un rol con acceso a SSM, los lee ella misma.
# Nunca se escriben en disco.
#
# Variables opcionales:
#   IMAGE=ghcr.io/...:sha   usa una imagen ya construida (CI); si no, construye aquí.
#   GIT_SHA                 versión desplegada (etiqueta de la imagen local).
#   ESCALA=2                número de réplicas de `web` (ensayo de escalamiento).
#   GUNICORN_WORKERS=2      workers por réplica.
set -euo pipefail
# Ruta FÍSICA de la versión (no el enlace /opt/mesalibre/current): así los
# montajes (p. ej. la configuración de Nginx) apuntan a esta versión y Compose
# recrea los contenedores cuando cambia.
cd "$(cd "$(dirname "$0")/.." && pwd -P)"

REGION="${AWS_REGION:-us-east-1}"
CERTS_DIR="${CERTS_DIR:-/opt/mesalibre/certs}"
export DATA_DIR="${DATA_DIR:-/data}" CERTS_DIR
log() { printf '[deploy] %s\n' "$*"; }

# --- Secretos -------------------------------------------------------------------
if [[ -z "${POSTGRES_PASSWORD:-}" || -z "${DJANGO_SECRET_KEY:-}" ]]; then
  log "Secretos no recibidos: intentando leerlos de SSM con el rol de la instancia..."
  ssm() { aws ssm get-parameter --region "$REGION" --name "$1" --with-decryption --query Parameter.Value --output text; }
  POSTGRES_PASSWORD="$(ssm /mesalibre/db/password)"
  DJANGO_SECRET_KEY="$(ssm /mesalibre/django/secret_key)"
fi
export POSTGRES_PASSWORD DJANGO_SECRET_KEY

# --- IP pública (IMDSv2) y configuración de Django ------------------------------
TOKEN="$(curl -fsS -m 3 -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')"
PUBLIC_IP="$(curl -fsS -m 3 -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/public-ipv4)"
export DJANGO_ALLOWED_HOSTS="${PUBLIC_IP},localhost,127.0.0.1"
export DJANGO_CSRF_TRUSTED_ORIGINS="https://${PUBLIC_IP}"
export GUNICORN_WORKERS="${GUNICORN_WORKERS:-2}"
export GIT_SHA="${GIT_SHA:-$(cat REVISION 2>/dev/null || echo local)}"
[[ -n "${DRF_THROTTLE_AUTH:-}" ]] && export DRF_THROTTLE_AUTH

# --- Certificado TLS autofirmado para la IP pública ------------------------------
mkdir -p "$CERTS_DIR"
if ! openssl x509 -in "$CERTS_DIR/cert.pem" -noout -ext subjectAltName 2>/dev/null | grep -q "IP Address:${PUBLIC_IP}"; then
  log "Generando certificado autofirmado para ${PUBLIC_IP}"
  openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj "/CN=${PUBLIC_IP}" \
    -addext "subjectAltName=IP:${PUBLIC_IP}" \
    -keyout "$CERTS_DIR/key.pem" -out "$CERTS_DIR/cert.pem" 2>/dev/null
  chmod 600 "$CERTS_DIR/key.pem"; chmod 644 "$CERTS_DIR/cert.pem"
fi

# --- Docker Compose --------------------------------------------------------------
COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml -p mesalibre)
ESCALA_ARGS=(--scale "web=${ESCALA:-1}")
if [[ -n "${IMAGE:-}" ]]; then
  export IMAGE
  log "Usando imagen publicada: $IMAGE"
  if [[ -n "${REGISTRY_TOKEN:-}" ]]; then
    printf '%s' "$REGISTRY_TOKEN" | docker login "${IMAGE%%/*}" -u "${REGISTRY_USER:-token}" --password-stdin >/dev/null
  fi
  "${COMPOSE[@]}" pull migrate web
  if [[ -n "${REGISTRY_TOKEN:-}" ]]; then docker logout "${IMAGE%%/*}" >/dev/null; fi
  "${COMPOSE[@]}" up -d --no-build --remove-orphans "${ESCALA_ARGS[@]}"
else
  export IMAGE="mesalibre-web:${GIT_SHA}"
  log "Construyendo la imagen en la instancia: $IMAGE"
  "${COMPOSE[@]}" up -d --build --remove-orphans "${ESCALA_ARGS[@]}"
fi

# --- Verificación ----------------------------------------------------------------
for _ in $(seq 1 45); do
  if curl -fsSk -m 3 https://127.0.0.1/readyz >/dev/null 2>&1; then
    log "Listo: https://${PUBLIC_IP}/  (versión ${GIT_SHA}, réplicas web=${ESCALA:-1})"
    "${COMPOSE[@]}" ps --format 'table {{.Service}}\t{{.Status}}'
    exit 0
  fi
  sleep 2
done
log "La aplicación no respondió /readyz"; "${COMPOSE[@]}" logs --tail 50; exit 1

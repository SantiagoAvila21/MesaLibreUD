#!/usr/bin/env bash
# Despliegue en la EC2 del sandbox (ADR 0001, secciones 9.4 y 10.3).
#
# Lee los secretos de SSM Parameter Store (SecureString) usando el LabRole y
# levanta los contenedores con Docker Compose. Los secretos no tocan disco:
# se pasan por variables de entorno al proceso de Compose.
set -euo pipefail

REGION="${AWS_REGION:-us-east-1}"
cd "$(dirname "$0")/.."   # raíz del proyecto

get_secret() {
  aws ssm get-parameter --region "$REGION" --name "$1" \
    --with-decryption --query Parameter.Value --output text
}

# IP pública de esta instancia (para ALLOWED_HOSTS). IMDSv2.
TOKEN="$(curl -s -m 3 -X PUT "http://169.254.169.254/latest/api/token" \
  -H "X-aws-ec2-metadata-token-ttl-seconds: 60" || true)"
PUBLIC_IP="$(curl -s -m 3 -H "X-aws-ec2-metadata-token: $TOKEN" \
  http://169.254.169.254/latest/meta-data/public-ipv4 || true)"

export POSTGRES_PASSWORD="$(get_secret /mesalibre/db/password)"
export DJANGO_SECRET_KEY="$(get_secret /mesalibre/django/secret_key)"
export DJANGO_ALLOWED_HOSTS="${PUBLIC_IP},localhost,127.0.0.1"
export GUNICORN_WORKERS="${GUNICORN_WORKERS:-1}"

echo "Desplegando con ALLOWED_HOSTS=${DJANGO_ALLOWED_HOSTS} y ${GUNICORN_WORKERS} worker(s)..."
docker compose up -d --build

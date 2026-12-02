#!/usr/bin/env bash
# Despliega una versión del repositorio en la EC2 aprovisionada (desde el
# equipo del operador). Lo desplegado es una COPIA LIMPIA del commit indicado
# (`git archive`): no viajan archivos sin versionar ni secretos locales.
#
#   1. Copia el árbol del commit a /opt/mesalibre/releases/<sha> y apunta
#      /opt/mesalibre/current a esa versión.
#   2. Lee los secretos de SSM Parameter Store y los entrega por SSH en memoria
#      (stdin) a deploy/deploy.sh: no quedan en disco ni en la línea de comandos.
#   3. Verifica desde fuera /healthz (HTTP) y /readyz (HTTPS).
#
# Uso:  bash deploy/aws/desplegar.sh [ref=HEAD]
#       ESCALA=2 bash deploy/aws/desplegar.sh          # dos réplicas de web
#       IMAGE=ghcr.io/<owner>/mesalibreud:sha-<commit> bash deploy/aws/desplegar.sh <commit>
#       (REGISTRY_USER/REGISTRY_TOKEN si la imagen es privada; viajan por stdin)
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
source "$DIR/config.env"
[[ -f "$ESTADO" ]] || { echo "Falta $ESTADO: ejecuta primero deploy/aws/aprovisionar.sh"; exit 1; }
source "$ESTADO"
AWS_CMD="${AWS_CMD:-aws}"
aws_() { MSYS_NO_PATHCONV=1 $AWS_CMD --region "$REGION" "$@"; }
log() { printf '\033[36m[desplegar]\033[0m %s\n' "$*"; }

REF="${1:-HEAD}"
SHA="$(git rev-parse --short=12 "$REF")"
# La IP puede cambiar si la instancia se detuvo: se consulta de nuevo.
IP="$(aws_ ec2 describe-instances --instance-ids "$INSTANCIA_ID" --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)"
SSH=(ssh -i "$LLAVE_SSH" -o StrictHostKeyChecking=accept-new -o BatchMode=yes "ec2-user@$IP")

log "Copiando el commit $SHA (git archive) a la instancia..."
git -c core.autocrlf=false archive --format=tar "$REF" | "${SSH[@]}" \
  "set -e; d=/opt/mesalibre/releases/$SHA; rm -rf \$d; mkdir -p \$d; tar -x -C \$d; echo $SHA > \$d/REVISION; ln -sfn \$d /opt/mesalibre/current; ls -dt /opt/mesalibre/releases/* | tail -n +4 | xargs -r rm -rf"

log "Leyendo secretos de SSM y desplegando (en memoria, vía stdin)..."
PW="$(aws_ ssm get-parameter --name "$SSM_DB_PASSWORD" --with-decryption --query Parameter.Value --output text)"
SK="$(aws_ ssm get-parameter --name "$SSM_SECRET_KEY" --with-decryption --query Parameter.Value --output text)"
{
  printf 'export POSTGRES_PASSWORD=%q DJANGO_SECRET_KEY=%q GIT_SHA=%q\n' "$PW" "$SK" "$SHA"
  [[ -n "${IMAGE:-}" ]] && printf 'export IMAGE=%q\n' "$IMAGE"
  [[ -n "${ESCALA:-}" ]] && printf 'export ESCALA=%q\n' "$ESCALA"
  [[ -n "${GUNICORN_WORKERS:-}" ]] && printf 'export GUNICORN_WORKERS=%q\n' "$GUNICORN_WORKERS"
  [[ -n "${DRF_THROTTLE_AUTH:-}" ]] && printf 'export DRF_THROTTLE_AUTH=%q\n' "$DRF_THROTTLE_AUTH"
  [[ -n "${REGISTRY_TOKEN:-}" ]] && printf 'export REGISTRY_USER=%q REGISTRY_TOKEN=%q\n' "${REGISTRY_USER:-}" "$REGISTRY_TOKEN"
  echo 'cd /opt/mesalibre/current && exec bash deploy/deploy.sh'
} | "${SSH[@]}" 'bash -s'
unset PW SK

log "Verificación externa:"
printf '  HTTP  /healthz -> %s\n' "$(curl -s -o /dev/null -w '%{http_code}' "http://$IP/healthz")"
printf '  HTTP  /        -> %s (redirige a HTTPS)\n' "$(curl -s -o /dev/null -w '%{http_code}' "http://$IP/")"
printf '  HTTPS /readyz  -> %s\n' "$(curl -sk "https://$IP/readyz")"
log "Aplicación: https://$IP/  (certificado autofirmado: el navegador pedirá aceptar el riesgo)"

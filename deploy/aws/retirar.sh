#!/usr/bin/env bash
# Retira TODOS los recursos de MesaLibreUD creados en el sandbox y verifica que
# no quede ninguno (ADR 0001 §3: retiro de recursos al terminar).
#
#   - Instancias EC2 con la etiqueta Project=<proyecto> (y sus volúmenes,
#     creados con DeleteOnTermination=true; los sueltos también se borran).
#   - Security groups con la etiqueta Project=<proyecto> (aplicación y generador).
#   - Parámetros SSM /<proyecto>/* (salvo --conservar-secretos).
#   - Estado local deploy/aws/.estado.env.
#
# Uso:  bash deploy/aws/retirar.sh [--si] [--conservar-secretos]
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
source "$DIR/config.env"
AWS_CMD="${AWS_CMD:-aws}"
aws_() { MSYS_NO_PATHCONV=1 $AWS_CMD --region "$REGION" "$@"; }
log() { printf '\033[33m[retirar]\033[0m %s\n' "$*"; }
CONFIRMADO=no; CONSERVAR=no
for a in "$@"; do
  case "$a" in --si) CONFIRMADO=si ;; --conservar-secretos) CONSERVAR=si ;; esac
done

INSTANCIAS=$(aws_ ec2 describe-instances --filters "Name=tag:Project,Values=$PROYECTO" \
  "Name=instance-state-name,Values=pending,running,stopping,stopped" --query 'Reservations[].Instances[].InstanceId' --output text)
SGS=$(aws_ ec2 describe-security-groups --filters "Name=tag:Project,Values=$PROYECTO" --query 'SecurityGroups[].GroupId' --output text)
PARAMS=$(aws_ ssm describe-parameters --parameter-filters "Key=Name,Option=BeginsWith,Values=/${PROYECTO}/" --query 'Parameters[].Name' --output text)

log "Se eliminarán: instancias [${INSTANCIAS:-ninguna}] · security groups [${SGS:-ninguno}] · secretos SSM [$([[ $CONSERVAR == si ]] && echo 'se conservan' || echo "${PARAMS:-ninguno}")]"
if [[ "$CONFIRMADO" != si ]]; then
  read -r -p "¿Confirmas el retiro? (escribe 'si'): " r
  [[ "$r" == si ]] || { log "Cancelado."; exit 1; }
fi

if [[ -n "$INSTANCIAS" ]]; then
  aws_ ec2 terminate-instances --instance-ids $INSTANCIAS >/dev/null
  log "Terminando instancias..."
  aws_ ec2 wait instance-terminated --instance-ids $INSTANCIAS
  log "Instancias terminadas."
fi

for v in $(aws_ ec2 describe-volumes --filters "Name=tag:Project,Values=$PROYECTO" "Name=status,Values=available" --query 'Volumes[].VolumeId' --output text); do
  aws_ ec2 delete-volume --volume-id "$v" && log "Volumen suelto eliminado."
done

for sg in $SGS; do
  for _ in $(seq 1 12); do
    if aws_ ec2 delete-security-group --group-id "$sg" 2>/dev/null; then log "Security group eliminado."; break; fi
    sleep 10  # las interfaces de red tardan en liberarse tras terminar la instancia
  done
done

if [[ "$CONSERVAR" != si && -n "$PARAMS" ]]; then
  aws_ ssm delete-parameters --names $PARAMS >/dev/null && log "Secretos SSM eliminados."
fi
rm -f "$ESTADO"

# --- Verificación: no debe quedar nada ----------------------------------------
quedan_i=$(aws_ ec2 describe-instances --filters "Name=tag:Project,Values=$PROYECTO" "Name=instance-state-name,Values=pending,running,stopping,stopped" --query 'length(Reservations[].Instances[])' --output text)
quedan_v=$(aws_ ec2 describe-volumes --filters "Name=tag:Project,Values=$PROYECTO" --query 'length(Volumes[])' --output text)
quedan_sg=$(aws_ ec2 describe-security-groups --filters "Name=tag:Project,Values=$PROYECTO" --query 'length(SecurityGroups[])' --output text)
quedan_p=$(aws_ ssm describe-parameters --parameter-filters "Key=Name,Option=BeginsWith,Values=/${PROYECTO}/" --query 'length(Parameters[])' --output text)
echo "Verificación tras el retiro:"
printf '  instancias activas: %s\n  volúmenes:          %s\n  security groups:    %s\n  parámetros SSM:     %s%s\n' \
  "$quedan_i" "$quedan_v" "$quedan_sg" "$quedan_p" "$([[ $CONSERVAR == si ]] && echo ' (conservados a propósito)')"
if [[ "$quedan_i" == 0 && "$quedan_v" == 0 && "$quedan_sg" == 0 && ( "$quedan_p" == 0 || "$CONSERVAR" == si ) ]]; then
  log "RETIRO COMPLETO. Confírmalo también en la consola (EC2 > Instancias/Volúmenes/Security groups y Systems Manager > Parameter Store)."
else
  log "Quedan recursos: revisar en la consola."; exit 1
fi

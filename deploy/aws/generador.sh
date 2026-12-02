#!/usr/bin/env bash
# EC2 generadora de carga (ADR 0001 §9.5): una segunda instancia pequeña con k6,
# en la misma VPC, para que la carga no compita por CPU con la aplicación.
# Idempotente. Añade GEN_ID y GEN_IP a deploy/aws/.estado.env.
#
# Uso:  bash deploy/aws/generador.sh
#       (se retira con deploy/aws/retirar.sh junto con el resto de recursos)
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
source "$DIR/config.env"
source "$ESTADO"
AWS_CMD="${AWS_CMD:-aws}"
aws_() { MSYS_NO_PATHCONV=1 $AWS_CMD --region "$REGION" "$@"; }
ruta_local() { command -v cygpath >/dev/null && cygpath -m "$1" || echo "$1"; }
log() { printf '\033[36m[generador]\033[0m %s\n' "$*"; }
TIPO_GENERADOR="${TIPO_GENERADOR:-t3.micro}"
TAGS="Key=Project,Value=$PROYECTO"

SG_GEN=$(aws_ ec2 describe-security-groups --filters "Name=group-name,Values=${PROYECTO}-carga-sg" "Name=vpc-id,Values=$VPC_ID" \
  --query 'SecurityGroups[0].GroupId' --output text)
if [[ "$SG_GEN" == "None" ]]; then
  SG_GEN=$(aws_ ec2 create-security-group --group-name "${PROYECTO}-carga-sg" --vpc-id "$VPC_ID" \
    --description "MesaLibreUD generador de carga: solo SSH desde la IP del desarrollador" \
    --tag-specifications "ResourceType=security-group,Tags=[{$TAGS},{Key=Name,Value=${PROYECTO}-carga-sg}]" \
    --query GroupId --output text)
  log "Security group del generador creado (sin puertos públicos salvo SSH)."
fi
MI_IP=$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')
aws_ ec2 authorize-security-group-ingress --group-id "$SG_GEN" --ip-permissions \
  "IpProtocol=tcp,FromPort=22,ToPort=22,IpRanges=[{CidrIp=${MI_IP}/32,Description=SSH-desarrollador}]" >/dev/null 2>&1 || true

GEN_ID=$(aws_ ec2 describe-instances --filters "Name=tag:Name,Values=${PROYECTO}-carga" "Name=instance-state-name,Values=pending,running" \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)
if [[ "$GEN_ID" == "None" ]]; then
  AMI_ID=$(aws_ ssm get-parameter --name "$AMI_PARAM" --query Parameter.Value --output text)
  GEN_ID=$(aws_ ec2 run-instances --image-id "$AMI_ID" --instance-type "$TIPO_GENERADOR" \
    --key-name "$NOMBRE_LLAVE" --subnet-id "$SUBNET_ID" --security-group-ids "$SG_GEN" \
    --metadata-options "HttpTokens=required,HttpEndpoint=enabled" \
    --block-device-mappings "DeviceName=/dev/xvda,Ebs={VolumeSize=8,VolumeType=$TIPO_VOLUMEN,DeleteOnTermination=true,Encrypted=true}" \
    --user-data "file://$(ruta_local "$DIR/user-data-carga.sh")" \
    --tag-specifications "ResourceType=instance,Tags=[{$TAGS},{Key=Name,Value=${PROYECTO}-carga}]" \
                         "ResourceType=volume,Tags=[{$TAGS},{Key=Name,Value=${PROYECTO}-carga-disco}]" \
    --query 'Instances[0].InstanceId' --output text)
  log "Generador $TIPO_GENERADOR lanzado."
fi
aws_ ec2 wait instance-running --instance-ids "$GEN_ID"
GEN_IP=$(aws_ ec2 describe-instances --instance-ids "$GEN_ID" --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)
sed -i '/^GEN_ID=\|^GEN_IP=\|^SG_GEN=/d' "$ESTADO"
printf 'GEN_ID=%s\nGEN_IP=%s\nSG_GEN=%s\n' "$GEN_ID" "$GEN_IP" "$SG_GEN" >> "$ESTADO"

SSH_OPTS=(-i "$LLAVE_SSH" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=8 -o BatchMode=yes)
for _ in $(seq 1 60); do
  if ssh "${SSH_OPTS[@]}" "ec2-user@$GEN_IP" 'test -f /var/lib/cloud/instance/mesalibre-listo' 2>/dev/null; then
    log "Generador listo: $(ssh "${SSH_OPTS[@]}" "ec2-user@$GEN_IP" 'docker run --rm grafana/k6:latest version | head -1')"
    exit 0
  fi
  sleep 10
done
echo "El generador no terminó el user-data a tiempo"; exit 1

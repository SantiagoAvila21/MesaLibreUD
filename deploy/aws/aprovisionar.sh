#!/usr/bin/env bash
# Aprovisiona desde cero la infraestructura de MesaLibreUD en el sandbox de
# AWS Academy (ADR 0001 §9.5). Idempotente: si un recurso ya existe, lo reutiliza.
#
#   1. Verifica identidad, región, VPC/subred pública, perfil IAM y llave.
#   2. Crea los secretos en SSM Parameter Store (SecureString) si no existen.
#      Se generan al azar y NUNCA se imprimen.
#   3. Crea el security group: 80/443 abiertos, 22 solo desde tu IP pública.
#   4. Lanza la EC2 (Amazon Linux 2023, IMDSv2, disco raíz + volumen EBS de datos)
#      con deploy/aws/user-data.sh y espera a que Docker esté listo.
#   5. Guarda los IDs en deploy/aws/.estado.env (ignorado por git).
#
# Requisitos: AWS CLI configurada (AWS_PROFILE opcional), ssh, openssl.
# Uso:  bash deploy/aws/aprovisionar.sh
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
source "$DIR/config.env"
AWS_CMD="${AWS_CMD:-aws}"
# MSYS_NO_PATHCONV: en Git Bash (Windows) evita que "/mesalibre/..." se convierta en ruta de disco.
aws_() { MSYS_NO_PATHCONV=1 $AWS_CMD --region "$REGION" "$@"; }
ruta_local() { command -v cygpath >/dev/null && cygpath -m "$1" || echo "$1"; }
log() { printf '\033[36m[aprovisionar]\033[0m %s\n' "$*"; }
TAGS="Key=Project,Value=$PROYECTO"

log "Identidad: $(aws_ sts get-caller-identity --query Arn --output text | sed -E 's/[0-9]{12}/<AWS_ACCOUNT_ID>/')"

VPC_ID=$(aws_ ec2 describe-vpcs --filters "Name=tag:Name,Values=$VPC_NOMBRE" --query 'Vpcs[0].VpcId' --output text)
[[ "$VPC_ID" == "None" ]] && { echo "No existe la VPC '$VPC_NOMBRE'"; exit 1; }
SUBNET_ID=$(aws_ ec2 describe-subnets --filters "Name=vpc-id,Values=$VPC_ID" "Name=map-public-ip-on-launch,Values=true" \
  --query 'Subnets[0].SubnetId' --output text)
[[ "$SUBNET_ID" == "None" ]] && { echo "La VPC no tiene subred pública"; exit 1; }
ARGS_PERFIL=()
if [[ -n "$PERFIL_IAM" ]]; then
  aws_ iam get-instance-profile --instance-profile-name "$PERFIL_IAM" >/dev/null
  ARGS_PERFIL=(--iam-instance-profile "Name=$PERFIL_IAM")
fi
aws_ ec2 describe-key-pairs --key-names "$NOMBRE_LLAVE" >/dev/null
log "VPC y subred pública encontradas; llave $NOMBRE_LLAVE disponible; perfil IAM: ${PERFIL_IAM:-ninguno (sin iam:PassRole)}."

# --- Secretos en SSM (SecureString) ------------------------------------------
crear_secreto() {
  if aws_ ssm get-parameter --name "$1" >/dev/null 2>&1; then
    log "Secreto $1 ya existe (se conserva)."
  else
    aws_ ssm put-parameter --name "$1" --type SecureString --value "$(openssl rand -base64 48 | tr -d '\n/+=' | cut -c1-50)" \
      --tags "$TAGS" >/dev/null
    log "Secreto $1 creado (valor aleatorio, no se muestra)."
  fi
}
crear_secreto "$SSM_DB_PASSWORD"
crear_secreto "$SSM_SECRET_KEY"

# --- Security group ------------------------------------------------------------
MI_IP=$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')
SG_ID=$(aws_ ec2 describe-security-groups --filters "Name=group-name,Values=${PROYECTO}-app-sg" "Name=vpc-id,Values=$VPC_ID" \
  --query 'SecurityGroups[0].GroupId' --output text)
if [[ "$SG_ID" == "None" ]]; then
  SG_ID=$(aws_ ec2 create-security-group --group-name "${PROYECTO}-app-sg" --vpc-id "$VPC_ID" \
    --description "MesaLibreUD: HTTP/HTTPS publico, SSH solo IP del desarrollador" \
    --tag-specifications "ResourceType=security-group,Tags=[{$TAGS},{Key=Name,Value=${PROYECTO}-app-sg}]" \
    --query GroupId --output text)
  aws_ ec2 authorize-security-group-ingress --group-id "$SG_ID" --ip-permissions \
    "IpProtocol=tcp,FromPort=80,ToPort=80,IpRanges=[{CidrIp=0.0.0.0/0,Description=HTTP}]" \
    "IpProtocol=tcp,FromPort=443,ToPort=443,IpRanges=[{CidrIp=0.0.0.0/0,Description=HTTPS}]" >/dev/null
  log "Security group creado (80/443 públicos)."
fi
# SSH solo desde la IP actual del desarrollador (se agrega si cambió).
aws_ ec2 authorize-security-group-ingress --group-id "$SG_ID" --ip-permissions \
  "IpProtocol=tcp,FromPort=22,ToPort=22,IpRanges=[{CidrIp=${MI_IP}/32,Description=SSH-desarrollador}]" >/dev/null 2>&1 \
  && log "SSH permitido solo desde tu IP pública (/32)." || log "Regla SSH para tu IP ya existía."

# --- Instancia EC2 -------------------------------------------------------------
INSTANCIA_ID=$(aws_ ec2 describe-instances \
  --filters "Name=tag:Name,Values=${PROYECTO}-app" "Name=instance-state-name,Values=pending,running,stopped" \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)
if [[ "$INSTANCIA_ID" == "None" ]]; then
  AMI_ID=$(aws_ ssm get-parameter --name "$AMI_PARAM" --query Parameter.Value --output text)
  INSTANCIA_ID=$(aws_ ec2 run-instances --image-id "$AMI_ID" --instance-type "$TIPO_INSTANCIA" \
    --key-name "$NOMBRE_LLAVE" --subnet-id "$SUBNET_ID" --security-group-ids "$SG_ID" \
    "${ARGS_PERFIL[@]}" \
    --metadata-options "HttpTokens=required,HttpEndpoint=enabled" \
    --block-device-mappings \
      "DeviceName=/dev/xvda,Ebs={VolumeSize=$DISCO_RAIZ_GB,VolumeType=$TIPO_VOLUMEN,DeleteOnTermination=true,Encrypted=true}" \
      "DeviceName=/dev/sdf,Ebs={VolumeSize=$DISCO_DATOS_GB,VolumeType=$TIPO_VOLUMEN,DeleteOnTermination=true,Encrypted=true}" \
    --user-data "file://$(ruta_local "$DIR/user-data.sh")" \
    --tag-specifications "ResourceType=instance,Tags=[{$TAGS},{Key=Name,Value=${PROYECTO}-app}]" \
                         "ResourceType=volume,Tags=[{$TAGS},{Key=Name,Value=${PROYECTO}-app-disco}]" \
    --query 'Instances[0].InstanceId' --output text)
  log "Instancia $TIPO_INSTANCIA lanzada (AMI Amazon Linux 2023)."
else
  log "Instancia ${PROYECTO}-app ya existe (se reutiliza)."
fi
aws_ ec2 wait instance-running --instance-ids "$INSTANCIA_ID"
IP=$(aws_ ec2 describe-instances --instance-ids "$INSTANCIA_ID" --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)

cat > "$ESTADO" <<EOT
# Generado por aprovisionar.sh — NO versionar.
INSTANCIA_ID=$INSTANCIA_ID
SG_ID=$SG_ID
VPC_ID=$VPC_ID
SUBNET_ID=$SUBNET_ID
IP_PUBLICA=$IP
EOT
log "Estado guardado en deploy/aws/.estado.env"

log "Esperando a que el user-data instale Docker (2–4 min)..."
SSH_OPTS=(-i "$LLAVE_SSH" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=8 -o BatchMode=yes)
for _ in $(seq 1 60); do
  if ssh "${SSH_OPTS[@]}" "ec2-user@$IP" 'test -f /var/lib/cloud/instance/mesalibre-listo' 2>/dev/null; then
    log "Instancia lista: $(ssh "${SSH_OPTS[@]}" "ec2-user@$IP" 'docker --version; docker compose version --short; df -h /data | tail -1' | tr '\n' ' ')"
    log "Siguiente paso: bash deploy/aws/desplegar.sh"
    exit 0
  fi
  sleep 10
done
echo "La instancia no terminó el user-data a tiempo; revisar /var/log/mesalibre-user-data.log"; exit 1

#!/usr/bin/env bash
# Reúne la evidencia del despliegue (infraestructura, seguridad, versión y
# datos) en Markdown, con identificadores de AWS e IPs reemplazados por
# marcadores, para poder versionarla.
#
# Uso:  bash deploy/aws/verificar.sh > docs/despliegue/EVIDENCIA_DESPLIEGUE.md
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
source "$DIR/config.env"
source "$ESTADO"
AWS_CMD="${AWS_CMD:-aws}"
aws_() { MSYS_NO_PATHCONV=1 $AWS_CMD --region "$REGION" "$@"; }
IP="$(aws_ ec2 describe-instances --instance-ids "$INSTANCIA_ID" --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)"
SSH=(ssh -i "$LLAVE_SSH" -o StrictHostKeyChecking=accept-new -o BatchMode=yes "ec2-user@$IP")
MI_IP="$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')"

sanear() {
  sed -E \
    -e "s/${IP//./\\.}/<IP_PUBLICA_EC2>/g" \
    -e "s#${MI_IP//./\\.}/32#<IP_DESARROLLADOR>/32#g" \
    -e 's/\b[0-9]{12}\b/<AWS_ACCOUNT_ID>/g' \
    -e 's/\bi-[0-9a-f]{8,17}\b/<INSTANCE_ID>/g' \
    -e 's/\bvol-[0-9a-f]{8,17}\b/<VOLUME_ID>/g' \
    -e 's/\bsg-[0-9a-f]{8,17}\b/<SG_ID>/g' \
    -e 's/\bvpc-[0-9a-f]{8,17}\b/<VPC_ID>/g' \
    -e 's/\bsubnet-[0-9a-f]{8,17}\b/<SUBNET_ID>/g' \
    -e 's/\b10\.[0-9]+\.[0-9]+\.[0-9]+\b/<IP_PRIVADA>/g'
}
bloque() { echo '```'; cat; echo '```'; echo; }

{
echo "# Evidencia del despliegue en AWS Academy"
echo
echo "> Generado con \`bash deploy/aws/verificar.sh\`. Identificadores e IPs reemplazados por marcadores."
echo
echo "- Fecha: $(date -Iseconds)"
echo "- Versión desplegada: \`$("${SSH[@]}" 'cat /opt/mesalibre/current/REVISION')\`"
echo "- Región: \`$REGION\`"
echo

echo "## 1. Infraestructura (AWS CLI)"
echo
echo "### Instancia EC2"
aws_ ec2 describe-instances --instance-ids "$INSTANCIA_ID" --query 'Reservations[0].Instances[0].{Tipo:InstanceType,Estado:State.Name,AMI:ImageId,Zona:Placement.AvailabilityZone,IMDSv2:MetadataOptions.HttpTokens,PerfilIAM:IamInstanceProfile.Arn,Llave:KeyName,IP:PublicIpAddress,VPC:VpcId}' --output table | bloque
echo "### Volúmenes EBS"
aws_ ec2 describe-volumes --filters "Name=attachment.instance-id,Values=$INSTANCIA_ID" --query 'Volumes[].{Dispositivo:Attachments[0].Device,GB:Size,Tipo:VolumeType,Cifrado:Encrypted,BorrarAlTerminar:Attachments[0].DeleteOnTermination}' --output table | bloque
echo "### Security group (reglas de entrada)"
aws_ ec2 describe-security-groups --group-ids "$SG_ID" --query 'SecurityGroups[0].IpPermissions[].{Puerto:FromPort,Origen:IpRanges[0].CidrIp,Desc:IpRanges[0].Description}' --output table | bloque
echo "### Secretos en SSM Parameter Store (solo metadatos; los valores nunca se imprimen)"
aws_ ssm describe-parameters --parameter-filters "Key=Name,Option=BeginsWith,Values=/${PROYECTO}/" --query 'Parameters[].{Nombre:Name,Tipo:Type,Version:Version}' --output table | bloque

echo "## 2. Verificación externa (desde el equipo del desarrollador)"
echo
{
  printf 'HTTP  /healthz           -> %s\n' "$(curl -s -o /dev/null -w '%{http_code}' "http://$IP/healthz")"
  printf 'HTTP  /                  -> %s %s\n' "$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' "http://$IP/")"
  printf 'HTTPS /readyz            -> %s\n' "$(curl -sk "https://$IP/readyz")"
  printf 'HTTPS /api/v1/turnos/    -> %s (sin token)\n' "$(curl -sk -o /dev/null -w '%{http_code}' "https://$IP/api/v1/turnos/")"
  printf 'HTTPS /api/docs/         -> %s\n' "$(curl -sk -o /dev/null -w '%{http_code}' "https://$IP/api/docs/")"
} | bloque
echo "### Cabeceras de seguridad (HTTPS)"
curl -skI "https://$IP/accounts/login/" | grep -iE '^(HTTP|server|x-content-type|x-frame|referrer-policy|x-request-id|set-cookie)' | sed -E 's/(csrftoken=)[^;]+/\1<valor>/I' | bloque
echo "### Certificado TLS"
echo | openssl s_client -connect "$IP:443" 2>/dev/null | openssl x509 -noout -subject -dates -ext subjectAltName 2>/dev/null | bloque

echo "## 3. Dentro de la instancia"
echo
"${SSH[@]}" 'set -e
echo "== Sistema"; . /etc/os-release; echo "$PRETTY_NAME · kernel $(uname -r) · $(nproc) vCPU · $(free -h | awk "/Mem/{print \$2}") RAM"
echo "== Docker"; docker --version; docker compose version
echo "== Contenedores"; docker ps -a --filter label=com.docker.compose.project=mesalibre --format "table {{.Names}}\t{{.Image}}\t{{.Status}}"
echo "== Usuario del proceso Django (no root)"; docker exec mesalibre-web-1 id
echo "== Datos de PostgreSQL en el volumen EBS"; findmnt -no SOURCE,TARGET,FSTYPE /data; sudo du -sh /data/postgres
echo "== Consumo de recursos"; docker stats --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}"
echo "== Disco"; df -h / /data | sed 1d
echo "== Archivos de secretos en disco (.env) bajo /opt/mesalibre"; find /opt/mesalibre -name "*.env" -o -name ".env" | grep -v "config.env" || echo "ninguno"
echo "== Migraciones aplicadas"; docker exec mesalibre-db-1 psql -U mesalibre -d mesalibre -tAc "SELECT concat_ws(chr(46), app, name) FROM django_migrations WHERE app = chr(114)||chr(101)||chr(115)||chr(101)||chr(114)||chr(118)||chr(97)||chr(115) ORDER BY id"
' 2>&1 | bloque
} | sanear

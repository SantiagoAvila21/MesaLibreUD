#!/usr/bin/env bash
# Respaldo de PostgreSQL con prueba de restauración (Fase 5b, RA9).
# Se ejecuta desde el equipo del operador contra la EC2 de deploy/aws/.estado.env.
#
#   1. pg_dump (formato custom) a /data/respaldos/ en el volumen EBS de datos.
#   2. Restaura ese archivo en una base temporal y compara la huella
#      (reservas, eventos y md5 de la bitácora) con la base original.
#   3. Borra la base temporal y conserva los 7 respaldos más recientes.
#
# Uso:  bash ops/respaldo.sh             (DESCARGAR=1 también lo copia a ./respaldos/, ignorado por git)
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
source "$RAIZ/deploy/aws/config.env"
source "$ESTADO"
AWS_CMD="${AWS_CMD:-aws}"
IP="$(MSYS_NO_PATHCONV=1 $AWS_CMD --region "$REGION" ec2 describe-instances --instance-ids "$INSTANCIA_ID" \
  --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)"
SSH=(ssh -i "$LLAVE_SSH" -o StrictHostKeyChecking=accept-new -o BatchMode=yes "ec2-user@$IP")

ARCHIVO="$("${SSH[@]}" 'bash -s' <<'REMOTO'
set -euo pipefail
DB=mesalibre-db-1
sudo mkdir -p /data/respaldos
F=/data/respaldos/mesalibre-$(date -u +%Y%m%dT%H%M%SZ).dump
docker exec "$DB" pg_dump -U mesalibre -d mesalibre -Fc | sudo tee "$F" >/dev/null
Q="SELECT (SELECT count(*) FROM reservas_reserva) || ' reservas, '
   || (SELECT count(*) FROM reservas_eventoreserva) || ' eventos, md5='
   || coalesce((SELECT md5(string_agg(id || ':' || reserva_id || ':' || tipo, ',' ORDER BY id))
               FROM reservas_eventoreserva), '-')"
docker exec "$DB" psql -U mesalibre -d postgres -qc "DROP DATABASE IF EXISTS restauracion_prueba" >/dev/null 2>&1
docker exec "$DB" psql -U mesalibre -d postgres -qc "CREATE DATABASE restauracion_prueba"
sudo cat "$F" | docker exec -i "$DB" pg_restore -U mesalibre -d restauracion_prueba --no-owner
ORIG="$(docker exec "$DB" psql -U mesalibre -d mesalibre -Atc "$Q")"
REST="$(docker exec "$DB" psql -U mesalibre -d restauracion_prueba -Atc "$Q")"
docker exec "$DB" psql -U mesalibre -d postgres -qc "DROP DATABASE restauracion_prueba"
ls -1t /data/respaldos/*.dump | tail -n +8 | xargs -r sudo rm -f
echo "respaldo $(basename "$F") ($(sudo du -h "$F" | cut -f1))" >&2
echo "  original:   $ORIG" >&2
echo "  restaurada: $REST" >&2
[[ "$ORIG" == "$REST" ]] || { echo "  RESTAURACIÓN FALLIDA: la huella no coincide" >&2; exit 1; }
echo "  RESTAURACIÓN OK" >&2
echo "$F"
REMOTO
)"
if [[ "${DESCARGAR:-0}" == 1 ]]; then
  mkdir -p "$RAIZ/respaldos"
  "${SSH[@]}" "sudo cat $ARCHIVO" > "$RAIZ/respaldos/$(basename "$ARCHIVO")"
  echo "Copiado a respaldos/$(basename "$ARCHIVO")"
fi

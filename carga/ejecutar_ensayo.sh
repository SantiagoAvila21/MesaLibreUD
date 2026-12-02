#!/usr/bin/env bash
# Ensayo de escalamiento (Fase 5a): 2 niveles de demanda × 2 capacidades.
# Se varía UN solo recurso: el número de réplicas de `web` (1 → 2), con los
# mismos workers de Gunicorn por réplica, la misma EC2 y la misma base.
#
# Por cada ejecución: turnos nuevos (preparar_carga), muestreo de `docker stats`
# en la EC2 de la aplicación, k6 desde la EC2 generadora, distribución entre
# réplicas según el log de Nginx (upstream=) y verificación de la invariante en
# el historial (verificar_invariante).
#
# Uso:  bash carga/ejecutar_ensayo.sh
#   Variables: TASA_BAJA=40 TASA_ALTA=110 DURACION=2m CAPACIDADES="1 2"
#              NIVELES="bajo alto" SALIDA=docs/escalamiento/datos
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
source "$RAIZ/deploy/aws/config.env"
source "$ESTADO"
: "${GEN_IP:?Falta el generador: ejecutar deploy/aws/generador.sh}"
AWS_CMD="${AWS_CMD:-aws}"
aws_() { MSYS_NO_PATHCONV=1 $AWS_CMD --region "$REGION" "$@"; }

TASA_BAJA="${TASA_BAJA:-40}"
TASA_ALTA="${TASA_ALTA:-110}"
DURACION="${DURACION:-2m}"
CAPACIDADES="${CAPACIDADES:-1 2}"
NIVELES="${NIVELES:-bajo alto}"
SALIDA="${SALIDA:-$RAIZ/docs/escalamiento/datos}"
TMP="$(mktemp -d)"   # aquí van los tokens de prueba: nunca al repositorio
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$SALIDA"

APP_IP="$(aws_ ec2 describe-instances --instance-ids "$INSTANCIA_ID" --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)"
OPTS=(-i "$LLAVE_SSH" -o StrictHostKeyChecking=accept-new -o BatchMode=yes)
APP=(ssh "${OPTS[@]}" "ec2-user@$APP_IP")
GEN=(ssh "${OPTS[@]}" "ec2-user@$GEN_IP")
log() { printf '\033[35m[ensayo]\033[0m %s\n' "$*"; }

scp "${OPTS[@]}" -q "$RAIZ/carga/k6/escenario.js" "ec2-user@$GEN_IP:/opt/carga/escenario.js"
"${GEN[@]}" 'mkdir -p /opt/carga/resultados && chmod a+rwx /opt/carga/resultados'  # k6 corre con otro uid en el contenedor

dia=0
for escala in $CAPACIDADES; do
  log "Capacidad: $escala réplica(s) de web"
  ESCALA="$escala" bash "$RAIZ/deploy/aws/desplegar.sh" >/dev/null
  "${APP[@]}" "docker ps --filter label=com.docker.compose.service=web --format '{{.Names}}'" | tee "$TMP/replicas"
  [[ "$(wc -l < "$TMP/replicas")" -eq "$escala" ]] || { log "Número de réplicas inesperado"; exit 1; }

  for nivel in $NIVELES; do
    dia=$((dia + 1))
    tasa=$([[ $nivel == bajo ]] && echo "$TASA_BAJA" || echo "$TASA_ALTA")
    etiqueta="r${escala}-${nivel}"
    log "Ejecución $etiqueta: $tasa op/s durante $DURACION"

    "${APP[@]}" "docker exec mesalibre-web-1 python manage.py preparar_carga --estudiantes 300 --turnos 4 --cupos 30 --dia $dia" > "$TMP/datos.json"
    scp "${OPTS[@]}" -q "$TMP/datos.json" "ec2-user@$GEN_IP:/opt/carga/datos.json"

    T0="$("${APP[@]}" 'date -u +%Y-%m-%dT%H:%M:%SZ')"
    "${APP[@]}" "nohup sh -c 'while :; do docker stats --no-stream --format \"{{.Name}},{{.CPUPerc}},{{.MemUsage}}\" | sed \"s/^/\$(date +%s),/\" >> /tmp/stats-$etiqueta.csv; sleep 3; done' >/dev/null 2>&1 & echo \$! > /tmp/stats.pid"

    "${GEN[@]}" "docker run --rm -v /opt/carga:/carga -e BASE_URL=https://$APP_IP -e TASA=$tasa -e DURACION=$DURACION \
      -e ETIQUETA=$etiqueta -e DATOS=/carga/datos.json grafana/k6:latest run --quiet /carga/escenario.js" \
      > "$SALIDA/$etiqueta.k6.txt" 2>&1 || log "k6 terminó con umbrales incumplidos (se registra igual)"

    "${APP[@]}" 'kill $(cat /tmp/stats.pid) 2>/dev/null || true'
    "${APP[@]}" "cat /tmp/stats-$etiqueta.csv" > "$SALIDA/$etiqueta.stats.csv"
    "${APP[@]}" "docker logs --since $T0 mesalibre-nginx-1 2>/dev/null | grep -o 'upstream=[0-9.:]*' | sort | uniq -c" \
      | sed -E 's/upstream=([0-9]+\.){3}([0-9]+):8000/upstream=replica-.\2/' > "$SALIDA/$etiqueta.distribucion.txt"
    "${APP[@]}" "docker exec mesalibre-web-1 python manage.py verificar_invariante --anio 2035 --json" > "$SALIDA/$etiqueta.invariante.json" \
      || log "¡La invariante NO se cumple! (ver $etiqueta.invariante.json)"
    "${GEN[@]}" "cat /opt/carga/resultados/$etiqueta.json" > "$SALIDA/$etiqueta.json"
    log "  -> $(python -X utf8 -c "import json,sys;d=json.load(open(sys.argv[1]));print(f\"{d['ops_por_segundo']:.1f} op/s · p95 {d['p95_ms']:.0f} ms · errores {d['tasa_errores']*100:.2f} %\")" "$SALIDA/$etiqueta.json")"
  done
done

log "Comprobación funcional posterior (ficha por HTTPS)..."
BASE_URL="https://$APP_IP" CURL_OPTS=-k bash "$RAIZ/scripts/ficha_api.sh" > "$SALIDA/ficha_posterior.txt" 2>&1 \
  && log "Ficha OK" || log "Ficha FALLÓ (ver ficha_posterior.txt)"
sed -i -E "s/([0-9]{1,3}\.){3}[0-9]{1,3}/<IP_PUBLICA_EC2>/g" "$SALIDA"/*.txt
RESULTADOS="${RESULTADOS:-$RAIZ/docs/escalamiento/RESULTADOS.md}"
python -X utf8 "$RAIZ/carga/resumen.py" "$SALIDA" > "$RESULTADOS"
log "Resultados: $RESULTADOS"

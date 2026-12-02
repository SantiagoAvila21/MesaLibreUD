#!/usr/bin/env bash
# Fallo controlado y recuperación (Fase 5b, RA9). Se ejecuta desde el equipo
# del operador contra la EC2 de deploy/aws/.estado.env.
#
# Mientras ops/sonda.py mide desde fuera (/healthz, /readyz y una lectura real
# de la API), se inyecta un fallo y se registra la línea de tiempo:
#
#   replica   mata (SIGKILL) una de las 2 réplicas de `web`  → Nginx debe seguir
#             atendiendo con la otra y Docker reinicia la caída.
#   bd        detiene PostgreSQL 30 s y lo vuelve a arrancar  → /readyz 503 y API
#             503/500 durante el corte; recuperación sola, sin reiniciar `web`.
#   reinicio  reinicia la EC2 completa                          → los datos
#             persisten (huella de reservas y eventos antes = después).
#
# Evidencia en docs/operacion/datos/<experimento>.*
# Uso:  bash ops/fallo_controlado.sh replica|bd|reinicio
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
source "$RAIZ/deploy/aws/config.env"
source "$ESTADO"
AWS_CMD="${AWS_CMD:-aws}"
aws_() { MSYS_NO_PATHCONV=1 $AWS_CMD --region "$REGION" "$@"; }
EXP="${1:?uso: fallo_controlado.sh replica|bd|reinicio}"
PY="${PYTHON:-python}"
OUT="$RAIZ/docs/operacion/datos"; mkdir -p "$OUT"
IP="$(aws_ ec2 describe-instances --instance-ids "$INSTANCIA_ID" --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)"
SSH=(ssh -i "$LLAVE_SSH" -o StrictHostKeyChecking=accept-new -o BatchMode=yes -o ConnectTimeout=5 "ec2-user@$IP")
DC="cd /opt/mesalibre/current && docker compose -f docker-compose.yml -f docker-compose.prod.yml -p mesalibre"
LINEA="$OUT/$EXP.linea_de_tiempo.txt"; : > "$LINEA"
marca() { printf '%s  %s\n' "$(date -u +%H:%M:%S)" "$*" | tee -a "$LINEA"; }
oculta_ip() { sed -E "s/${IP//./\\.}/<IP_PUBLICA_EC2>/g; s/([0-9]{1,3}\.){3}[0-9]{1,3}/<IP>/g"; }

# Huella de los datos: conteos y md5 de la bitácora completa (detecta cualquier pérdida o cambio).
huella() {
  "${SSH[@]}" "$DC exec -T db psql -U mesalibre -d mesalibre -At -c \"
    SELECT 'turnos=' || count(*) FROM reservas_turno
    UNION ALL SELECT 'reservas=' || count(*) FROM reservas_reserva
    UNION ALL SELECT 'entregas=' || count(*) FROM reservas_entrega
    UNION ALL SELECT 'eventos=' || count(*) FROM reservas_eventoreserva
    UNION ALL SELECT 'md5_eventos=' || md5(string_agg(id || ':' || reserva_id || ':' || tipo, ',' ORDER BY id))
      FROM reservas_eventoreserva\""
}

marca "Experimento '$EXP' contra https://<IP_PUBLICA_EC2>/ (commit $("${SSH[@]}" 'cat /opt/mesalibre/current/REVISION'))"
"${SSH[@]}" "$DC exec -T web python manage.py crear_datos_demo >/dev/null"
TOKEN="$(curl -fsSk -X POST "https://$IP/api/v1/auth/token/" -d username=ana -d password=demo12345 | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["token"])')"
marca "Estado inicial: $("${SSH[@]}" "$DC ps --format '{{.Name}}={{.Status}}'" | tr '\n' ' ')"

case "$EXP" in
  replica) DURACION=90 ;;
  bd) DURACION=100 ;;
  reinicio) DURACION=240; huella > "$OUT/reinicio.huella_antes.txt"; marca "Huella antes: $(tr '\n' ' ' < "$OUT/reinicio.huella_antes.txt")" ;;
  *) echo "Experimento desconocido: $EXP"; exit 1 ;;
esac

"$PY" "$RAIZ/ops/sonda.py" --url "https://$IP" --token "$TOKEN" --segundos "$DURACION" --intervalo 1 \
  --csv "$OUT/$EXP.sonda.csv" > "$OUT/$EXP.sonda.json" &
SONDA=$!
INICIO_UTC="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
sleep 15
marca "Línea base de 15 s tomada; se inyecta el fallo (segundo ~15 de la sonda)."

case "$EXP" in
  replica)
    VICTIMA="$("${SSH[@]}" "$DC ps -q web | head -1")"
    marca "SIGKILL al proceso principal de la réplica ${VICTIMA:0:12} (simula una caída abrupta)."
    "${SSH[@]}" "sudo kill -9 \$(docker inspect -f '{{.State.Pid}}' $VICTIMA)"
    for _ in $(seq 1 40); do
      sleep 2
      E="$("${SSH[@]}" "docker inspect -f '{{.State.Status}} reinicios={{.RestartCount}} salud={{if .State.Health}}{{.State.Health.Status}}{{end}}' $VICTIMA")"
      [[ "$E" == running*healthy ]] && break
    done
    marca "Réplica ${VICTIMA:0:12}: $E"
    ;;
  bd)
    marca "docker compose stop db"
    "${SSH[@]}" "$DC stop db" 2>&1 | tail -1
    sleep 30
    marca "docker compose start db (30 s después)"
    "${SSH[@]}" "$DC start db" 2>&1 | tail -1
    ;;
  reinicio)
    marca "sudo reboot de la EC2"
    "${SSH[@]}" "sudo systemctl reboot" || true
    sleep 20
    for _ in $(seq 1 60); do
      curl -fsSk -m 3 "https://$IP/readyz" >/dev/null 2>&1 && break
      sleep 3
    done
    marca "/readyz responde de nuevo tras el reinicio."
    ;;
esac

wait "$SONDA"
marca "Sonda terminada. Estado final: $("${SSH[@]}" "$DC ps --format '{{.Name}}={{.Status}}'" | tr '\n' ' ')"
if [[ "$EXP" == reinicio ]]; then
  huella > "$OUT/reinicio.huella_despues.txt"
  marca "Huella después: $(tr '\n' ' ' < "$OUT/reinicio.huella_despues.txt")"
  if diff -q "$OUT/reinicio.huella_antes.txt" "$OUT/reinicio.huella_despues.txt" >/dev/null; then
    marca "PERSISTENCIA OK: huella idéntica antes y después del reinicio."
  else
    marca "PERSISTENCIA FALLIDA: la huella cambió."
  fi
fi

# Logs del incidente (JSON con request_id) y SLI minuto a minuto desde Nginx.
"${SSH[@]}" "$DC logs web --no-log-prefix --since $INICIO_UTC 2>&1 | grep -E '\"nivel\": \"(WARNING|ERROR)\"' | grep -v '/healthz' | tail -n 15" \
  | oculta_ip > "$OUT/$EXP.logs_web.jsonl" || true
"${SSH[@]}" "$DC logs nginx --no-log-prefix --since $INICIO_UTC 2>/dev/null" | "$PY" "$RAIZ/ops/sli.py" --por-minuto > "$OUT/$EXP.sli.json"
marca "Resumen de la sonda: $(tr -d ' \n' < "$OUT/$EXP.sonda.json" | cut -c1-400)"

#!/usr/bin/env bash
# Caso obligatorio de la ficha (ADR 0001 §14) ejecutado contra la API real.
#
#   Turno de 2 almuerzos; Ana, Bruno y Camila solicitan en ese orden;
#   se cancela Ana (dos veces); se registra dos veces el retiro de Bruno;
#   tablero esperado: 1 entregado, 1 pendiente, 0 libres, 0 en espera,
#   1 reasignación (Ana -> Camila).
#
# Uso:  BASE_URL=http://localhost:8000 bash scripts/ficha_api.sh
#       BASE_URL=https://<IP_PUBLICA_EC2> CURL_OPTS=-k bash scripts/ficha_api.sh   # cert. autofirmado
# Requiere: curl y jq. Usuarios demo de `manage.py crear_datos_demo`
# (contraseñas configurables por variables de entorno).
set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:8000}"
API="$BASE_URL/api/v1"
PASS_EST="${PASS_EST:-demo12345}"
PASS_PERSONAL="${PASS_PERSONAL:-personal123}"
PASS_ADMIN="${PASS_ADMIN:-admin123}"
read -r -a CURL_EXTRA <<<"${CURL_OPTS:-}"

fallos=0
ok()   { printf '  \033[32m✔\033[0m %s\n' "$1"; }
mal()  { printf '  \033[31m✘\033[0m %s (obtenido: %s)\n' "$1" "$2"; fallos=$((fallos + 1)); }
esperar() { # esperar <descripcion> <esperado> <obtenido>
  if [[ "$2" == "$3" ]]; then ok "$1 = $2"; else mal "$1 = $2" "$3"; fi
}

token() {
  curl "${CURL_EXTRA[@]}" -fsS -X POST "$API/auth/token/" -d "username=$1" -d "password=$2" | jq -r .token
}
# llamar <token> <método> <ruta> [json] -> imprime "<código>\n<cuerpo>"
llamar() {
  local args=(-sS -o /tmp/ficha_body.$$ -w '%{http_code}' -X "$2" -H "Authorization: Token $1")
  [[ $# -ge 4 ]] && args+=(-H 'Content-Type: application/json' -d "$4")
  local code; code=$(curl "${CURL_EXTRA[@]}" "${args[@]}" "$API$3")
  echo "$code"; cat /tmp/ficha_body.$$; rm -f /tmp/ficha_body.$$
}
codigo() { head -n1 <<<"$1"; }
cuerpo() { tail -n +2 <<<"$1"; }

echo "== Ficha contra $API"
T_ADMIN=$(token admin "$PASS_ADMIN")
T_ANA=$(token ana "$PASS_EST"); T_BRUNO=$(token bruno "$PASS_EST"); T_CAMILA=$(token camila "$PASS_EST")
T_PERSONAL=$(token personal "$PASS_PERSONAL")

# Turno nuevo con 2 cupos en una fecha futura única (repetible sin limpiar la BD).
FECHA=$(date -d "+$((RANDOM % 3000 + 400)) days" +%F 2>/dev/null || date -v+"$((RANDOM % 3000 + 400))"d +%F)
HORA=$(printf '%02d:%02d' $((RANDOM % 10 + 8)) $((RANDOM % 60)))
R=$(llamar "$T_ADMIN" POST /turnos/ "{\"fecha\":\"$FECHA\",\"hora\":\"$HORA\",\"cupos_totales\":2}")
esperar "crear turno (HTTP)" 201 "$(codigo "$R")"
TURNO=$(cuerpo "$R" | jq -r .id)
echo "   turno #$TURNO  ($FECHA $HORA, 2 cupos)"

echo "-- Solicitudes en orden: Ana, Bruno, Camila"
R=$(llamar "$T_ANA" POST "/turnos/$TURNO/solicitudes/");    ANA=$(cuerpo "$R" | jq -r .id)
esperar "Ana" CONFIRMADA "$(cuerpo "$R" | jq -r .estado)"
R=$(llamar "$T_BRUNO" POST "/turnos/$TURNO/solicitudes/");  BRUNO=$(cuerpo "$R" | jq -r .id)
esperar "Bruno" CONFIRMADA "$(cuerpo "$R" | jq -r .estado)"
R=$(llamar "$T_CAMILA" POST "/turnos/$TURNO/solicitudes/"); CAMILA=$(cuerpo "$R" | jq -r .id)
esperar "Camila" EN_ESPERA "$(cuerpo "$R" | jq -r .estado)"

echo "-- Cancelar la reserva de Ana (dos veces)"
R=$(llamar "$T_ANA" POST "/reservas/$ANA/cancelar/")
esperar "1ª cancelación (HTTP)" 200 "$(codigo "$R")"
R=$(llamar "$T_ANA" POST "/reservas/$ANA/cancelar/")
esperar "2ª cancelación idempotente (HTTP)" 200 "$(codigo "$R")"

R=$(llamar "$T_CAMILA" GET "/reservas/$CAMILA/")
esperar "Camila tras la cancelación" CONFIRMADA "$(cuerpo "$R" | jq -r .estado)"
esperar "último evento de Camila" CUPO_REASIGNADO "$(cuerpo "$R" | jq -r '.historial[-1].tipo')"
esperar "cupo liberado por la reserva de Ana" "$ANA" "$(cuerpo "$R" | jq -r '.historial[-1].reserva_relacionada')"

echo "-- Registrar dos veces el retiro de Bruno"
R=$(llamar "$T_PERSONAL" POST "/reservas/$BRUNO/retiro/")
esperar "1er retiro (HTTP)" 200 "$(codigo "$R")"
R=$(llamar "$T_PERSONAL" POST "/reservas/$BRUNO/retiro/")
esperar "2º retiro idempotente (HTTP)" 200 "$(codigo "$R")"

echo "-- Tablero"
TAB=$(cuerpo "$(llamar "$T_PERSONAL" GET "/turnos/$TURNO/tablero/")")
esperar "entregados" 1 "$(jq -r .entregados <<<"$TAB")"
esperar "pendientes de retiro" 1 "$(jq -r .pendientes_retiro <<<"$TAB")"
esperar "cupos libres" 0 "$(jq -r .cupos_libres <<<"$TAB")"
esperar "en espera" 0 "$(jq -r .en_espera <<<"$TAB")"
esperar "reasignaciones" 1 "$(jq -r .reasignaciones <<<"$TAB")"
esperar "invariante" true "$(jq -r .cumple_invariante <<<"$TAB")"

echo
if [[ $fallos -eq 0 ]]; then echo "RESULTADO: OK (turno #$TURNO)"; else echo "RESULTADO: $fallos fallo(s)"; exit 1; fi

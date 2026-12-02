#!/usr/bin/env bash
# Genera los PNG de los diagramas Mermaid de los ADR en docs/adr/img/.
# Requiere Node.js (usa npx @mermaid-js/mermaid-cli). Si MMDC apunta a un
# binario mmdc ya instalado, se usa ese.
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
MMDC="${MMDC:-npx -y @mermaid-js/mermaid-cli}"
OUT="$DIR/img"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$OUT"

# Nombres de los diagramas de ADR_0001, en el orden en que aparecen.
NOMBRES=(estados_reserva modelo_datos c4_contexto c4_contenedores \
         secuencia_cancelar_A secuencia_cancelar_B despliegue_aws)

# Extrae cada bloque ```mermaid a un archivo .mmd.
awk -v tmp="$TMP" '
  /^```mermaid/ {n++; f=sprintf("%s/%02d.mmd", tmp, n); inblk=1; next}
  /^```/ && inblk {inblk=0; close(f); next}
  inblk {print > f}
' "$DIR/ADR_0001_reasignacion_de_cupos.md"

i=0
for mmd in "$TMP"/*.mmd; do
  nombre="${NOMBRES[$i]:-diagrama_$i}"
  echo "-> $nombre.png"
  $MMDC -q -i "$mmd" -o "$OUT/$nombre.png" -b white -s 2
  i=$((i + 1))
done
echo "Listo: $i diagramas en $OUT"

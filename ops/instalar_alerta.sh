#!/usr/bin/env bash
# Alerta de SLO en la EC2 (Fase 6, RA8): un temporizador de systemd ejecuta
# ops/sli.py --alertar cada 5 minutos sobre los últimos 5 minutos del log de
# Nginx. Si se incumple un SLO, escribe "ALERTA SLO ..." en el journal con la
# etiqueta mesalibre-alerta (Amazon Linux 2023 no trae cron).
#
# Se ejecuta EN la EC2 (lo invoca el operador por SSH):
#   ssh ec2-user@<IP> 'sudo bash /opt/mesalibre/current/ops/instalar_alerta.sh'
# Ver alertas:   journalctl -t mesalibre-alerta --since today
# Probar ahora:  sudo systemctl start mesalibre-alerta.service
set -euo pipefail

cat > /etc/systemd/system/mesalibre-alerta.service <<'UNIDAD'
[Unit]
Description=MesaLibreUD: evalúa los SLO de los últimos 5 minutos (log de Nginx)

[Service]
Type=oneshot
# Código 2 = SLO incumplido: no es un fallo del servicio de systemd.
SuccessExitStatus=2
ExecStart=/bin/bash -c 'docker logs --since 5m mesalibre-nginx-1 2>/dev/null \
  | python3 /opt/mesalibre/current/ops/sli.py --alertar --minimo 20 2>&1 >/dev/null \
  | logger -t mesalibre-alerta'
UNIDAD

cat > /etc/systemd/system/mesalibre-alerta.timer <<'UNIDAD'
[Unit]
Description=MesaLibreUD: alerta de SLO cada 5 minutos

[Timer]
OnBootSec=5min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
UNIDAD

systemctl daemon-reload
systemctl enable --now mesalibre-alerta.timer
systemctl list-timers mesalibre-alerta.timer --no-pager

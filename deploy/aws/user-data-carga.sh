#!/bin/bash
# Arranque de la EC2 generadora de carga (Amazon Linux 2023): Docker + imagen de k6.
set -euxo pipefail
exec > >(tee /var/log/mesalibre-user-data.log) 2>&1
dnf install -y docker jq
systemctl enable --now docker
usermod -aG docker ec2-user
docker pull grafana/k6:latest
mkdir -p /opt/carga && chown ec2-user:ec2-user /opt/carga
touch /var/lib/cloud/instance/mesalibre-listo

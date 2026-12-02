#!/bin/bash
# Arranque de la EC2 de la aplicación (Amazon Linux 2023). Se ejecuta UNA vez
# como root al crear la instancia. Instala Docker + Compose, crea swap y monta
# el volumen EBS de datos en /data (PostgreSQL vive en /data/postgres).
set -euxo pipefail
exec > >(tee /var/log/mesalibre-user-data.log) 2>&1

dnf install -y docker git jq tar openssl
systemctl enable --now docker
usermod -aG docker ec2-user

# Plugins de Docker: Compose v2 y Buildx (AL2023 no los trae por dnf).
PLUGINS=/usr/local/lib/docker/cli-plugins
mkdir -p "$PLUGINS"
curl -fsSL https://github.com/docker/compose/releases/latest/download/docker-compose-linux-x86_64 -o "$PLUGINS/docker-compose"
BUILDX=$(curl -fsSL https://api.github.com/repos/docker/buildx/releases/latest | jq -r .tag_name)
curl -fsSL "https://github.com/docker/buildx/releases/download/${BUILDX}/buildx-${BUILDX}.linux-amd64" -o "$PLUGINS/docker-buildx"
chmod +x "$PLUGINS"/docker-*

# Swap de 1 GB (holgura para builds en instancias pequeñas).
if [ ! -f /swapfile ]; then
  fallocate -l 1G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

# Volumen EBS de datos: el disco que no es el raíz.
RAIZ=$(lsblk -no PKNAME "$(findmnt -no SOURCE /)")
DATOS=$(lsblk -dpno NAME,TYPE | awk '$2=="disk"{print $1}' | grep -v "/dev/${RAIZ}$" | head -1 || true)
mkdir -p /data
if [ -n "$DATOS" ]; then
  blkid "$DATOS" || mkfs.xfs "$DATOS"
  UUID=$(blkid -s UUID -o value "$DATOS")
  grep -q "$UUID" /etc/fstab || echo "UUID=$UUID /data xfs defaults,nofail 0 2" >> /etc/fstab
  mount -a
fi
mkdir -p /data/postgres /opt/mesalibre
chown ec2-user:ec2-user /opt/mesalibre

docker --version; docker compose version; docker buildx version
touch /var/lib/cloud/instance/mesalibre-listo

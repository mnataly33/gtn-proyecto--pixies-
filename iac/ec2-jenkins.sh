#!/bin/bash
# Instalación de la EC2 de Jenkins + Docker del proyecto (Debian, AWS Academy Learner Lab).
#
# Uso: al lanzar la instancia, pegar este archivo completo en
#   EC2 → Lanzar instancia → Detalles avanzados → Datos de usuario.
# Se ejecuta solo, una vez, en el primer arranque (unos 5-6 minutos) y al final reinicia la instancia.
# Ver docs/guia-despliegue.md, "Paso previo: crear la EC2 de Jenkins".
#
# Incluye los arreglos que necesitó el proyecto en Debian 13 con una t3.small:
#   - /tmp fuera de la RAM: Debian monta /tmp en memoria (~950 MB en 2 GB de RAM) y Jenkins marca
#     su nodo como fuera de línea por "espacio temporal" bajo.
#   - 2 GB de swap: con 2 GB de RAM, Jenkins + docker build + pruebas pueden dejar la instancia sin memoria.
#   - Docker con el plugin "docker compose" (lo usa el pipeline).
#   - Llave de firma de Jenkins vigente (la de 2023 expiró).
# cfn-lint, awscli y las herramientas de prueba las instala el propio pipeline (Jenkinsfile).
set -eux

export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y fontconfig default-jre-headless git curl python3-pip

# Docker (incluye docker compose)
curl -fsSL https://get.docker.com | sh

# Jenkins (repositorio estable con la llave de 2026)
mkdir -p /etc/apt/keyrings
curl -fsSL -o /etc/apt/keyrings/jenkins-keyring.asc https://pkg.jenkins.io/debian-stable/jenkins.io-2026.key
echo "deb [signed-by=/etc/apt/keyrings/jenkins-keyring.asc] https://pkg.jenkins.io/debian-stable binary/" \
  > /etc/apt/sources.list.d/jenkins.list
apt-get update -y
apt-get install -y jenkins
usermod -aG docker jenkins

# /tmp en disco en lugar de RAM (se aplica tras el reinicio del final)
systemctl mask tmp.mount

# 2 GB de swap
if [ ! -f /swapfile ]; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

systemctl enable jenkins docker

# Reinicio para aplicar /tmp en disco, el swap y el grupo docker del usuario jenkins
reboot

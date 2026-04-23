#!/usr/bin/env bash
# install_gpu_support.sh
# ======================
# Installs nvidia-container-toolkit so Docker can access your GPU.
# Run once as root / with sudo, then restart Docker.
#
# Your GPU: NVIDIA T600 Laptop (driver 581.95 already installed via WSL2)

set -euo pipefail

echo "==> Installing nvidia-container-toolkit …"

curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
  | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg

curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
  | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
  | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list

sudo apt-get update -q
sudo apt-get install -y nvidia-container-toolkit

echo "==> Configuring Docker runtime …"
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker

echo "==> Verifying GPU in Docker …"
docker run --rm --gpus all nvidia/cuda:12.0.0-base-ubuntu22.04 nvidia-smi

echo ""
echo "✓ nvidia-container-toolkit installed and Docker configured."
echo "  You can now run:  docker compose up -d"

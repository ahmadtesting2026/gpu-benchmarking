#!/usr/bin/env bash
# [VM] One-time setup on a fresh Nebius GPU VM (Ubuntu + NVIDIA driver image). CPU-only steps:
# safe to run before any model is loaded. Idempotent.
set -euo pipefail
cd "$(dirname "$0")/../.."
echo "== GPU / driver"; nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
echo "== Docker + NVIDIA container toolkit"
if ! command -v docker >/dev/null; then curl -fsSL https://get.docker.com | sudo sh; fi
sudo usermod -aG docker "$USER" || true
if ! docker info 2>/dev/null | grep -qi nvidia; then
  if ! dpkg -l | grep -q nvidia-container-toolkit; then
    curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --batch --yes --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
    curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
      | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
      | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list >/dev/null
    sudo apt-get update -q && sudo apt-get install -y -q nvidia-container-toolkit
  fi
  sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker
fi
sudo docker run --rm --gpus all ubuntu:22.04 nvidia-smi -L
echo "== tools"; sudo apt-get install -y -q tmux git curl jq rsync >/dev/null
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
echo "== Python 3.12 env from the lock file"
uv venv -p 3.12 .venv -q
VIRTUAL_ENV=.venv uv pip install -q -r requirements.lock
VIRTUAL_ENV=.venv uv pip install -q --no-deps -e .
.venv/bin/cbench --help >/dev/null && echo "cbench OK"
echo "== disk"; df -h / | tail -1
echo "bootstrap done. Next: ops/scripts/prepare_harnesses.sh, then cbench resolve (re-downloads pinned data)"

#!/usr/bin/env bash
set -euo pipefail
source /home/edy/miniconda3/etc/profile.d/conda.sh
conda activate cosyvoice
cd /mnt/d/digital-human/CosyVoice
export PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 USE_TF=0
export PYTHONPATH="$PWD:$PWD/third_party/Matcha-TTS:${PYTHONPATH:-}"
exec python /mnt/d/autoMoney/scripts/ip_revision_speech.py "$1"

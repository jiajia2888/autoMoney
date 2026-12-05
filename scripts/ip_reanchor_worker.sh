#!/usr/bin/env bash
set -euo pipefail
source /home/edy/miniconda3/etc/profile.d/conda.sh
conda activate echomimic_v3
cd /mnt/d/digital-human/echomimic_v3
export PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 USE_TF=0
export MODEL_ROOT=/home/edy/dh_models/flash
export PYTHONPATH="$PWD:${PYTHONPATH:-}"
exec python /mnt/d/autoMoney/scripts/ip_reanchor_worker.py "$1"

#!/bin/bash
# run.sh jobs.json [id,id] : 글 → 밑그림 → 생성 → 복원
export HF_HUB_DISABLE_PROGRESS_BARS=1 WAN_HOME="${WAN_HOME:-$HOME/wan}"
D="$(cd "$(dirname "$0")" && pwd)"
for s in text image gen dec; do "$WAN_HOME/venv/bin/python" "$D/wan.py" $s "$@" 2>&1 | grep --line-buffered "^[0-9][0-9]:\|rror" || true; done

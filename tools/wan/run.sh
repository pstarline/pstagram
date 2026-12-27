#!/bin/bash
# run.sh jobs.json [id,id] : 글 → 밑그림 → 생성 → 복원. 한 단계라도 실패하면 멈춘다.
set -uo pipefail
export HF_HUB_DISABLE_PROGRESS_BARS=1 WAN_HOME="${WAN_HOME:-$HOME/wan}"
D="$(cd "$(dirname "$0")" && pwd)"
[ -x "$WAN_HOME/venv/bin/python" ] || { echo "Wan 이 $WAN_HOME 에 없습니다. WAN_HOME 을 지정하거나 tools/wan/setup.sh 를 먼저 실행하세요." >&2; exit 1; }
LOG="$WAN_HOME/work/run.log"
for s in text image gen dec; do
  "$WAN_HOME/venv/bin/python" "$D/wan.py" $s "$@" 2>&1 | tee "$LOG" | grep --line-buffered "^[0-9][0-9]:"
  [ "${PIPESTATUS[0]}" = 0 ] || { echo "$s 단계 실패:" >&2; tail -15 "$LOG" >&2; exit 1; }
done

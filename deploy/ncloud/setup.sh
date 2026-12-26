#!/bin/bash
# 첫 설치와 업데이트에 같이 쓴다. 여러 번 실행해도 대화와 설정(키)은 건드리지 않는다.
# astral 의 이미지, 서비스, 저장소는 읽지도 바꾸지도 않는다.
set -euo pipefail
umask 077
stop() { echo "중단: $1" >&2; exit 2; }

[ "$(id -u)" -eq 0 ] || stop "sudo 로 실행하세요."
for p in docker flock install systemctl openssl; do command -v "$p" >/dev/null || stop "$p 가 없습니다."; done
docker info >/dev/null 2>&1 || stop "Docker 가 실행 중이 아닙니다."

# 1GB 서버에서 astral 빌드와 겹치면 메모리가 부족해지므로 astral 과 같은 잠금을 쓴다.
exec 9>/run/astral-crypto-prepare.lock
flock -n 9 || stop "astral 업데이트가 진행 중입니다. 끝난 뒤 다시 실행하세요."

src=$(cd -- "$(dirname -- "$0")/../.." && pwd -P)
data=/var/lib/pstagram-group conf=/etc/pstagram-group
for t in "$data" "$conf" "$conf/group.env"; do [ ! -L "$t" ] || stop "$t 가 심볼릭 링크입니다."; done

root=$(docker info --format '{{.DockerRootDir}}')
disk=$(df --output=avail -m "$root" | tail -1 | tr -d ' ')
mem=$(awk '/^MemAvailable/{print int($2/1024)}' /proc/meminfo)
echo "여유: 디스크 ${disk}MB, 메모리 ${mem}MB"
[ "$disk" -ge 1200 ] || stop "디스크 여유가 1200MB 보다 적습니다."
[ "$mem" -ge 200 ] || stop "메모리 여유가 200MB 보다 적습니다."

nice -n 10 docker build -f "$src/deploy/ncloud/Dockerfile" -t pstagram-group:local "$src"
# 빌드 캐시가 10GB 디스크를 채운 적이 있어 astral 의 update-image.sh 와 똑같이 정리한다.
docker builder prune -af >/dev/null 2>&1 || true
docker image prune -f >/dev/null 2>&1 || true

install -d -m 0700 -o 10002 -g 10002 "$data"
install -d -m 0700 "$conf"
if [ ! -e "$conf/group.env" ]; then
  key=$(openssl rand -hex 12)
  sed "s/^GROUP_WEB_KEY=.*/GROUP_WEB_KEY=$key/" "$src/deploy/ncloud/group.env.example" > "$conf/group.env.new"
  chmod 0600 "$conf/group.env.new"
  mv "$conf/group.env.new" "$conf/group.env"
fi
install -m 0644 "$src/deploy/ncloud/pstagram-group.service" /etc/systemd/system/pstagram-group.service
systemctl daemon-reload

if systemctl is-enabled --quiet pstagram-group 2>/dev/null; then
  systemctl reset-failed pstagram-group 2>/dev/null || true
  systemctl restart pstagram-group
  echo "업데이트 완료: 새 버전으로 다시 켰습니다."
else
  echo "설치 완료: 아직 켜지 않았습니다. 다음은 sudo nano $conf/group.env"
fi

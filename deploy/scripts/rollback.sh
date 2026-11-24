#!/usr/bin/env bash
# 바로 전 버전으로 되돌리기 (root) — bash rollback.sh was | web
set -euo pipefail
case "${1:-}" in
  was) BASE=/opt/hdp; SVC="systemctl restart hdp-api" ;;
  web) BASE=/opt/hdp/web; SVC="systemctl reload nginx" ;;
  *) echo "사용: rollback.sh was|web"; exit 1 ;;
esac
CUR="$(readlink -f $BASE/current)"
PREV="$(ls -1dt $BASE/releases/* | grep -v "^$CUR$" | head -1)"
[ -z "$PREV" ] && { echo "되돌릴 이전 버전이 없습니다"; exit 1; }
ln -sfn "$PREV" $BASE/current && $SVC
echo "되돌림: $(basename "$CUR") → $(basename "$PREV")"

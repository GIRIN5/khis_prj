#!/usr/bin/env bash
# 접속 서버(bastion)에서 전체 순차 배포 — WAS 한 대씩 → WEB 한 대씩. 앞 서버가 정상이어야 다음으로 넘어감
#   VER=20261124-1530-abc123 FEATURES=search,ai_search bash deploy_all.sh
set -euo pipefail
: "${VER:?VER 필요}"; FEAT="${FEATURES:-search,ai_search}"; D=$(dirname "$0")
WAS=(hdbp-prd-was-a hdbp-prd-was-b); WEB=(hdbp-prd-web-a hdbp-prd-web-b)
for h in "${WAS[@]}"; do
  echo "== WAS $h"; scp "dist/hdp-was-$VER.tar.gz" "$D/deploy_was.sh" "$h:/tmp/"
  ssh "$h" "sudo bash /tmp/deploy_was.sh /tmp/hdp-was-$VER.tar.gz"
done
for h in "${WEB[@]}"; do
  echo "== WEB $h"; scp "dist/hdp-web-$VER.tar.gz" "$D/deploy_web.sh" "$h:/tmp/"
  ssh "$h" "sudo FEATURES=$FEAT bash /tmp/deploy_web.sh /tmp/hdp-web-$VER.tar.gz"
done
echo "전체 배포 완료 — 배포 후 확인: python -m batch.search_check --base https://<도메인>"

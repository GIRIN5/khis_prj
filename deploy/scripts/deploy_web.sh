#!/usr/bin/env bash
# WEB 한 대 배포 (root) — 화면 묶음 풀기 → config.js(기능 스위치) 쓰기 → current 바꾸기 → nginx 다시 읽기
#   FEATURES=search,ai_search bash deploy_web.sh /tmp/hdp-web-<버전>.tar.gz
# FEATURES 는 WAS 의 /etc/hdp/hdp.env 와 같게 (화면은 버튼만 막고, 실제 차단은 WAS 가 함)
set -euo pipefail
PKG="$1"; VER="$(basename "$PKG" .tar.gz | sed 's/^hdp-web-//')"; FEAT="${FEATURES:-search,ai_search}"
REL=/opt/hdp/web/releases/$VER
install -d "$REL"; tar xzf "$PKG" -C "$REL"
LIST=$(echo "$FEAT" | tr -d ' ' | awk -F, '{for(i=1;i<=NF;i++) printf "%s\"%s\"", (i>1?",":""), $i}')
echo "window.__HDP_CONFIG__ = { env: \"prod\", features: [$LIST] };" > "$REL/config.js"
ln -sfn "$REL" /opt/hdp/web/current.new && mv -T /opt/hdp/web/current.new /opt/hdp/web/current
nginx -t && systemctl reload nginx
curl -fsS http://127.0.0.1/nginx-health >/dev/null && echo "정상 — $VER (기능: $FEAT)"
ls -1dt /opt/hdp/web/releases/* | tail -n +6 | xargs -r rm -rf

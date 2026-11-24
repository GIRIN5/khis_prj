#!/usr/bin/env bash
# WEB 서버 최초 준비 (Rocky Linux 9, root) — hdbp-prd-web-a / web-b 에서 한 번
set -euo pipefail
dnf install -y nginx tar
install -d -m 755 /opt/hdp/web/releases /etc/nginx/snippets
echo "다음: hdp.conf(WAS 주소 확인) · hdp-security-headers.conf 를 /etc/nginx/conf.d · /etc/nginx/snippets 에 두고"
echo "      nginx -t && systemctl enable --now nginx, 이어서 deploy_web.sh <묶음>"

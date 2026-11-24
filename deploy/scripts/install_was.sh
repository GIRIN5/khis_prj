#!/usr/bin/env bash
# WAS 서버 최초 준비 (Rocky Linux 9, root) — hdbp-prd-was-a / was-b 에서 한 번
set -euo pipefail
dnf install -y python3.11 python3.11-pip tar curl
id hdp >/dev/null 2>&1 || useradd --system --home /opt/hdp --shell /sbin/nologin hdp
install -d -o hdp -g hdp -m 755 /opt/hdp /opt/hdp/releases
install -d -o root -g hdp -m 750 /etc/hdp
[ -f /etc/hdp/hdp.env ] || { echo "/etc/hdp/hdp.env 를 먼저 만드세요 (deploy/env/hdp.env.example 참고, 권한 640 root:hdp)"; }
echo "다음: deploy_was.sh <묶음> 으로 첫 배포 후 systemd 등록"
echo "  cp /opt/hdp/current/deploy/systemd/hdp-api.service /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now hdp-api"
echo "  (was-a 만) cp /opt/hdp/current/deploy/systemd/hdp-batch.{service,timer} /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now hdp-batch.timer"

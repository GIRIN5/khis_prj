#!/usr/bin/env bash
# WAS 한 대 배포 (root) — 새 버전 풀기 → 패키지 설치 → current 바꾸기 → 재시작 → /readyz 확인, 실패하면 이전 버전으로 되돌림
#   bash deploy_was.sh /tmp/hdp-was-<버전>.tar.gz
# 두 대는 한 대씩 차례로 (deploy_all.sh) — 한 대가 내려가 있는 동안 다른 한 대가 서비스 (A4 설명서 11쪽)
set -euo pipefail
PKG="$1"; VER="$(basename "$PKG" .tar.gz | sed 's/^hdp-was-//')"
REL=/opt/hdp/releases/$VER; PREV="$(readlink -f /opt/hdp/current 2>/dev/null || true)"
echo "[1/5] 풀기 → $REL"
install -d -o hdp -g hdp "$REL"; tar xzf "$PKG" -C "$REL"; chown -R hdp:hdp "$REL"
echo "[2/5] 파이썬 패키지"
sudo -u hdp python3.11 -m venv "$REL/.venv"
sudo -u hdp "$REL/.venv/bin/pip" install -q --upgrade pip
sudo -u hdp "$REL/.venv/bin/pip" install -q -r "$REL/requirements.txt"
echo "[3/5] current → $VER"
ln -sfn "$REL" /opt/hdp/current.new && mv -T /opt/hdp/current.new /opt/hdp/current
echo "[4/5] 재시작"
systemctl restart hdp-api
echo "[5/5] 준비 상태 확인"
for i in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:8000/readyz >/dev/null; then echo "정상 — $VER"; ls -1dt /opt/hdp/releases/* | tail -n +6 | xargs -r rm -rf; exit 0; fi
  sleep 2
done
echo "준비 확인 실패 — 이전 버전으로 되돌림: $PREV"
[ -n "$PREV" ] && ln -sfn "$PREV" /opt/hdp/current && systemctl restart hdp-api
journalctl -u hdp-api -n 50 --no-pager
exit 1

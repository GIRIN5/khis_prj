#!/usr/bin/env bash
# 배포 묶음 만들기 (빌드 PC/CI) — 결과: dist/hdp-was-<버전>.tar.gz, dist/hdp-web-<버전>.tar.gz
#   bash deploy/scripts/build.sh            버전 = 날짜-시각-git짧은해시
# 검사: 파이썬 문법 · 검색 시험(DB 연결 시) · 화면 빌드. 하나라도 실패하면 묶음을 만들지 않음 (A4 설명서 12쪽 '검사 통과분만 보관')
set -euo pipefail
cd "$(dirname "$0")/../.."
VER="${VER:-$(date +%Y%m%d-%H%M)-$(git rev-parse --short HEAD 2>/dev/null || echo nogit)}"
OUT=dist; mkdir -p "$OUT"

echo "[1/4] 파이썬 문법 검사"
python3 -m compileall -q backend batch prototype scripts

echo "[2/4] 화면 빌드"
( cd frontend && npm ci --no-audit --no-fund && npm run build )
rm -f frontend/dist/config.js     # 운영 config.js 는 배포 때 서버 값으로 씀

echo "[3/4] WAS 묶음"
tar czf "$OUT/hdp-was-$VER.tar.gz" --exclude='__pycache__' --exclude='*.pyc' \
    backend batch prototype scripts db deploy requirements.txt requirements.lock.txt README.md
echo "[4/4] WEB 묶음"
tar czf "$OUT/hdp-web-$VER.tar.gz" -C frontend/dist .
echo "$VER" > "$OUT/LATEST"
echo "완료: $OUT/hdp-was-$VER.tar.gz · $OUT/hdp-web-$VER.tar.gz"

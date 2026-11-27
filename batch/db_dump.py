"""포털 DB 덤프 (백업 파일 만들기) — 11/25

  python -m batch.db_dump              hdp_portal 전체(구조+데이터)를 data/dump/ 에 저장
  python -m batch.db_dump --schema     구조만 (테이블 정의·인덱스 등, 데이터 없음)

· 형식: pg_dump 사용자 지정 형식(.dump, 압축됨). 되살릴 때는 pg_restore 를 씀 (아래 RESTORE 참고)
· 대상: 포털 DB(PORTAL_DB, 기본 hdp_portal) 하나. 외부 DB(pmd, kci)는 넣지 않음
· 접속 정보는 .env 에서 읽고, 비밀번호는 화면에 찍지 않음 (PGPASSWORD 환경변수로만 넘김)

RESTORE (새 빈 DB에 되살리기 예시):
  createdb -U postgres hdp_portal_restore
  pg_restore -U postgres -d hdp_portal_restore --no-owner 파일.dump
"""
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from backend.core import config

OUT = config.ROOT / "data" / "dump"


def find_pg_dump():
    exe = shutil.which("pg_dump")
    if exe:
        return exe
    found = sorted(Path("C:/Program Files/PostgreSQL").glob("*/bin/pg_dump.exe"), reverse=True)
    return str(found[0]) if found else None


def main(argv):
    schema_only = "--schema" in argv
    exe = find_pg_dump()
    if not exe:
        print("pg_dump 를 찾을 수 없습니다 (PostgreSQL bin 폴더를 PATH 에 추가)")
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%y%m%d_%H%M")
    path = OUT / f"{config.PORTAL_DB}_{'구조_' if schema_only else ''}{stamp}.dump"
    cmd = [exe, "-h", str(config.PGHOST), "-p", str(config.PGPORT), "-U", str(config.PGUSER),
           "-d", config.PORTAL_DB, "-Fc", "--no-owner", "-f", str(path)]
    if schema_only:
        cmd.append("--schema-only")
    env = dict(os.environ, PGPASSWORD=config.PGPASSWORD or "")
    print(f"덤프 시작: {config.PORTAL_DB} @ {config.PGHOST}:{config.PGPORT} → {path.name}")
    r = subprocess.run(cmd, env=env)
    if r.returncode != 0 or not path.exists():
        print("덤프 실패 (위 pg_dump 메시지 확인)")
        return 1
    mb = path.stat().st_size / 1024 / 1024
    print(f"완료: {path}  ({mb:.1f} MB)")
    # 들어간 테이블 수 확인 (pg_restore --list 로 목차만 읽음)
    rest = Path(exe).with_name("pg_restore" + (".exe" if exe.endswith(".exe") else ""))
    if rest.exists() or shutil.which("pg_restore"):
        lst = subprocess.run([str(rest) if rest.exists() else "pg_restore", "-l", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        n_tab = sum(1 for l in lst.stdout.splitlines() if " TABLE " in l and " TABLE DATA " not in l)
        n_dat = sum(1 for l in lst.stdout.splitlines() if " TABLE DATA " in l)
        print(f"목차: 테이블 {n_tab}개 · 데이터 {n_dat}개")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

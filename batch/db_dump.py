"""포털 DB 덤프 (백업 파일 만들기) — 11/25

  python -m batch.db_dump              hdp_portal 전체(구조+데이터)를 data/dump/ 에 저장
  python -m batch.db_dump --schema     구조만 (테이블 정의·인덱스 등, 데이터 없음)
  python -m batch.db_dump --only 스키마 [스키마 ...]   지정한 스키마만 (예: 지우기 전 v02_* 백업, 12/7)
  python -m batch.db_dump --upload     서버 DB에 올릴 파일 두 개 — ① 포털 스키마(hdp) ② 적용 기록(public.schema_migration)
                                       소유자 · 권한 정보 없이 (kci · pmd · 확장 기능은 넣지 않음, 12/7)

· 형식: pg_dump 사용자 지정 형식(.dump, 압축됨). 되살릴 때는 pg_restore 를 씀 (아래 RESTORE 참고)
· 대상: 포털 DB(PORTAL_DB, 기본 hdp_portal) 하나. 외부 DB(pmd, kci)는 넣지 않음
· 접속 정보는 .env 에서 읽고, 비밀번호는 화면에 찍지 않음 (PGPASSWORD 환경변수로만 넘김)

RESTORE (새 빈 DB에 되살리기 예시):
  createdb -U postgres hdp_portal_restore
  pg_restore -U postgres -d hdp_portal_restore --no-owner 파일.dump
"""
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from backend.core import config

OUT = config.ROOT / "data" / "dump"


def _ver(exe):
    """pg_dump --version → (주, 부) 버전. 예: 'pg_dump (PostgreSQL) 17.12' → (17, 12)"""
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True).stdout
        m = re.search(r"(\d+)\.(\d+)", out)
        return (int(m.group(1)), int(m.group(2))) if m else None
    except OSError:
        return None


def find_pg_dump():
    """접속할 DB 서버와 주 버전이 같은 pg_dump 를 고름 (12/7)
    · 예전에는 PATH 의 pg_dump(18.4)를 먼저 써서, 17.12 서버의 컬럼 속성 버전(pg_attver)이 덤프에 섞임
      → 17.10 서버에 복원할 때 'unrecognized parameter "pg_attver"' 로 실패
    · 서버보다 부 버전이 낮은 pg_dump 면 경고만 함"""
    import psycopg
    with psycopg.connect(config.portal_dsn(), connect_timeout=5) as c:
        num = int(c.execute("SHOW server_version_num").fetchone()[0])
    srv = (num // 10000, num % 100)
    cands = [shutil.which("pg_dump")] + [str(p) for p in Path("C:/Program Files/PostgreSQL").glob("*/bin/pg_dump.exe")]
    for exe in dict.fromkeys(x for x in cands if x):
        v = _ver(exe)
        if v and v[0] == srv[0]:
            if v[1] < srv[1]:
                print(f"경고: pg_dump {v[0]}.{v[1]} 가 서버 {srv[0]}.{srv[1]} 보다 낮음 — 같은 버전으로 맞추는 것을 권장")
            print(f"pg_dump: {exe} ({v[0]}.{v[1]}) · 서버 {srv[0]}.{srv[1]}")
            return exe
    print(f"서버({srv[0]}.{srv[1]})와 주 버전이 같은 pg_dump 가 없습니다 — PostgreSQL {srv[0]} 의 bin 폴더 확인")
    return None


UPLOAD_SCHEMAS = ["hdp"]   # batch.db_migrate.SCHEMAS 와 같게 (12/7 V0013: 스키마 하나로)


def main(argv):
    schema_only = "--schema" in argv
    upload = "--upload" in argv
    only = argv[argv.index("--only") + 1:] if "--only" in argv else []
    only = [a for a in only if not a.startswith("--")]
    if "--only" in argv and not only:
        print("--only 뒤에 스키마 이름을 적어 주세요 (예: --only v02_cmm v02_meta)")
        return 1
    exe = find_pg_dump()
    if not exe:
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%y%m%d_%H%M")
    tag = ("_".join(only) + "_" if only else "") + ("구조_" if schema_only else "")
    base = [exe, "-h", str(config.PGHOST), "-p", str(config.PGPORT), "-U", str(config.PGUSER),
            "-d", config.PORTAL_DB, "-Fc", "--no-owner"] + (["--schema-only"] if schema_only else [])
    if upload:
        # pg_dump 는 -t 와 -n 을 같이 주면 -t 에 맞는 테이블만 뽑음 → 파일 두 개로 나눔 (12/7)
        jobs = [(OUT / f"{config.PORTAL_DB}_업로드1_포털_{stamp}.dump",
                 ["--no-privileges"] + sum([["-n", x] for x in UPLOAD_SCHEMAS], [])),
                (OUT / f"{config.PORTAL_DB}_업로드2_적용기록_{stamp}.dump",
                 ["--no-privileges", "-t", "public.schema_migration"])]
    else:
        jobs = [(OUT / f"{config.PORTAL_DB}_{tag}{stamp}.dump", sum([["-n", x] for x in only], []))]
    env = dict(os.environ, PGPASSWORD=config.PGPASSWORD or "")
    rest = Path(exe).with_name("pg_restore" + (".exe" if exe.endswith(".exe") else ""))
    rest = str(rest) if rest.exists() else shutil.which("pg_restore")
    toc = re.compile(r"^\d+; \d+ \d+ (TABLE DATA|TABLE) ")
    for path, extra in jobs:
        print(f"덤프 시작: {config.PORTAL_DB} @ {config.PGHOST}:{config.PGPORT} → {path.name}")
        r = subprocess.run(base + extra + ["-f", str(path)], env=env)
        if r.returncode != 0 or not path.exists():
            print("덤프 실패 (위 pg_dump 메시지 확인)")
            return 1
        mb = path.stat().st_size / 1024 / 1024
        print(f"완료: {path}  ({mb:.1f} MB)")
        # 들어간 테이블 수 확인 (pg_restore --list 로 목차만 읽음)
        if rest:
            lst = subprocess.run([rest, "-l", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace")
            kinds = [m.group(1) for m in map(toc.match, lst.stdout.splitlines()) if m]
            print(f"목차: 테이블 {kinds.count('TABLE')}개 · 데이터 {kinds.count('TABLE DATA')}개")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""DB 변경 이력 (마이그레이션) — 11/24 운영 구조

DB 구조를 바꿀 때는 db/migrations/ 에 번호 붙은 SQL 파일을 하나 더 만들고(이미 적용된 파일은 절대 고치지 않음),
모든 서버에 같은 순서로 적용한다. 적용 기록은 public.schema_migration (파일명 · 체크섬 · 적용 시각 · 적용자).

  python -m batch.db_migrate status          적용됨 / 안 됨 목록 (고쳐진 파일 경고)
  python -m batch.db_migrate up              안 된 파일을 번호 순서대로 적용 (파일 하나 = 트랜잭션 하나)
  python -m batch.db_migrate baseline        지금 DB 를 V0001 기준선으로 표시만 (이미 운영 중인 개발 DB에 처음 한 번)
  python -m batch.db_migrate make-baseline   지금 DB 의 구조를 V0001__baseline.sql 로 뽑음 (pg_dump 필요, 개발 PC에서 한 번)
  python -m batch.db_migrate schema-dump     지금 DB 구조만 data/db/스키마_YYMMDD.sql 로 뽑음 (데이터 없음 · 마이그레이션 시험용, 12/7)

파일 이름: V0002__짧은_설명.sql  (V + 4자리 번호 + 밑줄 두 개)
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import psycopg

from backend.core import config

DIR = Path(__file__).resolve().parent.parent / "db" / "migrations"
SCHEMAS = ["hdp"]   # 12/7 V0013: com · mtdt · srch · rsch · aply · ai → hdp 하나로 (이름은 임시)
NAME = re.compile(r"^V(\d{4})__[\w가-힣]+\.sql$")


def files():
    out = sorted(p for p in DIR.glob("V*.sql") if NAME.match(p.name))
    return [(p.name, p, hashlib.sha256(p.read_bytes()).hexdigest()[:16]) for p in out]


def ensure(c):
    c.execute("""CREATE TABLE IF NOT EXISTS public.schema_migration (
                   file_nm VARCHAR(200) PRIMARY KEY, checksum_cd VARCHAR(16) NOT NULL,
                   applied_at TIMESTAMP NOT NULL DEFAULT now(), applied_by VARCHAR(64) NOT NULL DEFAULT current_user,
                   is_baseline BOOLEAN NOT NULL DEFAULT FALSE)""")
    c.execute("COMMENT ON TABLE public.schema_migration IS 'DB 변경 이력 — db/migrations 파일 적용 기록 (batch.db_migrate)'")


def applied(c):
    return {r[0]: (r[1], r[2]) for r in c.execute("SELECT file_nm, checksum_cd, is_baseline FROM public.schema_migration")}


def status(c):
    done = applied(c)
    for name, _, ck in files():
        if name in done:
            mark = "적용됨" + (" (기준선 표시)" if done[name][1] else "") + ("" if done[name][0] == ck else "  ※ 적용 뒤 파일이 바뀜 — 새 번호 파일로 고칠 것")
        else:
            mark = "안 됨"
        print(f"{name:<50} {mark}")


def up(c):
    done = applied(c)
    todo = [f for f in files() if f[0] not in done]
    if not todo:
        print("적용할 파일 없음"); return 0
    for name, p, ck in todo:
        print(f"적용: {name}")
        with c.transaction():
            c.execute(p.read_text(encoding="utf-8"))
            c.execute("INSERT INTO public.schema_migration (file_nm, checksum_cd) VALUES (%s,%s)", (name, ck))
    print(f"{len(todo)}개 적용 완료"); return 0


def baseline(c):
    fs = [f for f in files() if f[0].startswith("V0001__")]
    if not fs:
        print("V0001__ 파일이 없습니다 — 먼저 make-baseline"); return 1
    name, _, ck = fs[0]
    c.execute("INSERT INTO public.schema_migration (file_nm, checksum_cd, is_baseline) VALUES (%s,%s,TRUE) ON CONFLICT DO NOTHING", (name, ck))
    print(f"기준선 표시: {name} (실행하지 않음)"); return 0


def make_baseline():
    exe = shutil.which("pg_dump") or next((str(p) for p in Path("C:/Program Files/PostgreSQL").glob("*/bin/pg_dump.exe")), None)
    if not exe:
        print("pg_dump 를 찾을 수 없습니다 (PostgreSQL bin 폴더를 PATH 에 추가)"); return 1
    out = DIR / "V0001__baseline.sql"
    if out.exists():
        print(f"{out.name} 가 이미 있습니다 — 기준선은 한 번만 만듭니다"); return 1
    env = {**os.environ, "PGPASSWORD": config.PGPASSWORD}
    args = [exe, "-h", config.PGHOST, "-p", str(config.PGPORT), "-U", config.PGUSER, "-d", config.PORTAL_DB,
            "--schema-only", "--no-owner", "--no-privileges"] + sum([["-n", s] for s in SCHEMAS], [])
    sql = subprocess.run(args, env=env, capture_output=True, check=True).stdout.decode("utf-8")
    sql = re.sub(r"^SELECT pg_catalog.set_config\('search_path'.*$", "", sql, flags=re.M)   # 적용 중 검색 경로를 비우지 않게
    sql = re.sub(r"^\\(un)?restrict .*$", "", sql, flags=re.M)   # 최신 pg_dump 의 psql 전용 줄 (\restrict) 제거 — 파이썬으로 적용하므로
    head = ("-- V0001 기준선: 2026-11-24 개발 DB 구조 (pg_dump --schema-only, 스키마 " + " · ".join(SCHEMAS) + ")\n"
            "-- 이후 구조 변경은 V0002__ 부터 새 파일로. 이 파일은 고치지 않음\n"
            "CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public;\n\n")
    DIR.mkdir(parents=True, exist_ok=True)
    out.write_text(head + sql, encoding="utf-8")
    print(f"만듦: {out} ({len(sql):,}자) — 이어서 이 개발 DB에는 'baseline' 으로 표시만 하세요"); return 0


def schema_dump():
    """지금 DB 구조(데이터 없음)를 파일로 — 새 마이그레이션을 다른 PC의 빈 DB에서 미리 시험할 때 (12/7)"""
    import datetime as dt
    exe = shutil.which("pg_dump") or next((str(p) for p in sorted(Path("C:/Program Files/PostgreSQL").glob("*/bin/pg_dump.exe"), reverse=True)), None)
    if not exe:
        print("pg_dump 를 찾을 수 없습니다 (PostgreSQL bin 폴더를 PATH 에 추가)"); return 1
    out = DIR.parent.parent / "data" / "db" / f"스키마_{dt.date.today():%y%m%d}.sql"
    env = {**os.environ, "PGPASSWORD": config.PGPASSWORD}
    args = [exe, "-h", config.PGHOST, "-p", str(config.PGPORT), "-U", config.PGUSER, "-d", config.PORTAL_DB,
            "--schema-only", "--no-owner", "--no-privileges", "-f", str(out)]
    subprocess.run(args, env=env, check=True)
    print(f"만듦: {out} ({out.stat().st_size:,}바이트)"); return 0


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "make-baseline":
        return make_baseline()
    if cmd == "schema-dump":
        return schema_dump()
    with psycopg.connect(config.portal_dsn(), autocommit=True) as c:
        ensure(c)
        return {"status": lambda: status(c) or 0, "up": lambda: up(c), "baseline": lambda: baseline(c)}.get(cmd, lambda: print(__doc__) or 1)()


if __name__ == "__main__":
    sys.exit(main())

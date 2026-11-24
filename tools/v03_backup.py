"""v0.3 전환 1단계 — 백업과 현황 기록 (DB는 바꾸지 않음, 읽기만)

실행 (hdp-proto 폴더에서):
  .\\.venv\\Scripts\\python -m tools.v03_backup
  .\\.venv\\Scripts\\python -m tools.v03_backup --sql     (개발 확인용 평문 SQL, pmd·kci 제외)

하는 일
  1) 포털 DB(hdp_portal)를 pg_dump 로 통째 백업 — 단, pmd(PubMed 대량)·kci(KCI) 스키마는
     v0.3 전환 때 지우지 않고 보존하므로 '구조만' 백업하고 데이터는 뺌 (크기 · 시간 절약)
  2) 가상 병원 DB 3곳(hdp_hosp_*)도 백업 (전환 때 건드리지 않지만 만일을 위해)
  3) 스키마 · 테이블별 행 수를 data/backup_20261118/inventory_v02.json 에 기록
     → 전환 후 이 숫자와 대조해 빠진 것이 없는지 확인
  4) pmd · kci 스키마 건수를 따로 찍음 (전환 전후 그대로인지 확인용)

결과 폴더: data/backup_20261118/
"""
import datetime as dt
import glob
import json
import os
import shutil
import subprocess
import sys
import time

import psycopg

from common import config

OUT = config.ROOT / "data" / "backup_20261118"
KEEP = ("pmd", "kci")          # v0.3 전환 때 보존하는 스키마 (데이터는 백업에서 제외)
SYS = ("pg_catalog", "information_schema", "pg_toast")


def find_pg_dump():
    p = shutil.which("pg_dump")
    if p:
        return p
    cands = sorted(glob.glob(r"C:\Program Files\PostgreSQL\*\bin\pg_dump.exe"), reverse=True)
    return cands[0] if cands else None


def dump(pg_dump, db, path, exclude_data=()):
    env = dict(os.environ, PGPASSWORD=config.PGPASSWORD or "")
    cmd = [pg_dump, "-h", config.PGHOST, "-p", str(config.PGPORT), "-U", config.PGUSER, "-d", db,
           "-Fc", "-f", str(path)]
    for s in exclude_data:
        cmd += [f"--exclude-table-data={s}.*"]
    t0 = time.time()
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        print(f"  ! {db} 백업 실패: {r.stderr.strip()[:500]}")
        return False
    print(f"  + {db} → {path.name}  ({path.stat().st_size / 1024 / 1024:,.1f}MB, {time.time() - t0:.0f}초)")
    return True


def inventory(db):
    with psycopg.connect(config.dsn(db)) as c:
        tabs = c.execute("""SELECT table_schema, table_name FROM information_schema.tables
                            WHERE table_type='BASE TABLE' AND table_schema <> ALL(%s) ORDER BY 1,2""", (list(SYS),)).fetchall()
        inv = {}
        for s, t in tabs:
            n = c.execute(f'SELECT count(*) FROM "{s}"."{t}"').fetchone()[0]
            inv.setdefault(s, {})[t] = n
    return inv


def sql_only(pg_dump):
    """개발 확인용 평문 SQL 백업 (pmd · kci 제외) — 클라우드 작업 환경의 PostgreSQL 16 에서 읽기 위함"""
    env = dict(os.environ, PGPASSWORD=config.PGPASSWORD or "")
    path = OUT / "hdp_portal_v02_nopmd.sql"
    cmd = [pg_dump, "-h", config.PGHOST, "-p", str(config.PGPORT), "-U", config.PGUSER, "-d", config.PORTAL_DB,
           "-Fp", "--no-owner", "--no-privileges", "-N", "pmd", "-N", "kci", "-f", str(path)]
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    print(("  + " + path.name + f" ({path.stat().st_size / 1024 / 1024:,.1f}MB)") if r.returncode == 0 else "  ! 실패: " + r.stderr[:400])


def main():
    if "--sql" in sys.argv:
        OUT.mkdir(parents=True, exist_ok=True)
        sql_only(find_pg_dump())
        return
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"[{dt.datetime.now():%H:%M:%S}] v0.3 전환 1단계 — 백업 (DB 변경 없음)")
    pg_dump = find_pg_dump()
    if not pg_dump:
        print("  ! pg_dump 를 찾지 못했습니다. PostgreSQL bin 폴더를 PATH에 넣거나 경로를 알려 주세요.")
        sys.exit(1)
    print(f"  pg_dump: {pg_dump}")

    # 현황 먼저 (백업 전 숫자)
    inv = {"at": dt.datetime.now().isoformat(timespec="seconds"), "portal": inventory(config.PORTAL_DB), "hospitals": {}}
    for code, (_, db, _) in config.HOSPITALS.items():
        try:
            inv["hospitals"][db] = {s: sum(v.values()) for s, v in inventory(db).items()}
        except psycopg.Error as e:
            inv["hospitals"][db] = f"접속 실패: {e}"
    (OUT / "inventory_v02.json").write_text(json.dumps(inv, ensure_ascii=False, indent=1), encoding="utf-8")

    print("\n■ 포털 DB 스키마별 테이블 · 행 수")
    for s, tabs in inv["portal"].items():
        mark = "  (보존 — 전환 때 안 지움)" if s in KEEP else ""
        print(f"  {s:<6} 테이블 {len(tabs):>3}개 · 행 {sum(tabs.values()):>12,}{mark}")
    for s in KEEP:
        if s not in inv["portal"]:
            print(f"  {s:<6} (없음)")

    print("\n■ 백업")
    ok = dump(pg_dump, config.PORTAL_DB, OUT / "hdp_portal_v02.dump", exclude_data=[s for s in KEEP if s in inv["portal"]])
    for code, (_, db, _) in config.HOSPITALS.items():
        if isinstance(inv["hospitals"].get(db), dict):
            ok &= dump(pg_dump, db, OUT / f"{db}.dump")

    print(f"\n현황 기록: {OUT / 'inventory_v02.json'}")
    print("결과: " + ("백업 완료 — 위 내용을 복사해서 붙여 주세요" if ok else "일부 실패 — 위 메시지를 복사해서 붙여 주세요"))


if __name__ == "__main__":
    main()

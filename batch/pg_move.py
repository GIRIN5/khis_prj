"""DB 서버 옮기기 (PostgreSQL 18 → 17, 12/3) — 운영 DB 버전(17)에 개발 DB를 맞춤

  python -m batch.pg_move check [DB …]  옮기기 전 점검만 (두 서버 버전 · 옮길 DB · 확장 · 이미 있는 DB)
  python -m batch.pg_move run [DB …]  옮기기 (DB 이름을 주면 그 DB만. DB마다 구조 + 데이터를 한 번에, 실패하면 그 DB는 지움)
  python -m batch.pg_move compare [DB …]  두 서버의 표별 행 수 비교

· 원본: 18 (포트 PG_OLD_PORT, 기본 5433 — 18을 5433으로 옮긴 뒤) / 대상: 17 (포트 PG_NEW_PORT, 기본 5432)
· 주소 · 계정은 .env 의 PGHOST · PGUSER
· 비밀번호: 두 서버 모두 .env 의 PGPASSWORD (17 설치 때 같은 비밀번호로)
· 원본 서버는 읽기만 함 — 바뀌는 것 없음. 대상 서버에 같은 이름 DB가 있으면 그 DB는 건너뜀
· 대상에 없는 확장: 원본에서 그 확장을 쓰는 컬럼이 없으면 빼고 옮김(--exclude-extension), 쓰고 있으면 멈춤
· 방법: 18의 pg_dump 로 SQL 형식 출력 → 17의 psql 로 바로 넣음 (파일 안 만듦)
  18 의 사용자 지정 형식(.dump)은 17 의 pg_restore 가 읽지 못해 SQL 형식을 씀
· 다 옮긴 뒤: compare 로 확인 → 백엔드 시작 (.env 의 PGPORT 5432 = 17 이라 바꿀 것 없음)
"""
import os
import re
import subprocess
import sys
from pathlib import Path

from backend.core import config

OLD_PORT = int(os.getenv("PG_OLD_PORT", "5433"))
NEW_PORT = int(os.getenv("PG_NEW_PORT", "5432"))
SKIP_DB = {"postgres", "template0", "template1"}


def bin_of(major, name):
    """C:/Program Files/PostgreSQL/<major>/bin/<name>.exe — 없으면 PATH (리눅스 시험용 PG_BIN_<major>)"""
    d = os.getenv(f"PG_BIN_{major}") or f"C:/Program Files/PostgreSQL/{major}/bin"
    for n in (name + ".exe", name):
        p = Path(d) / n
        if p.exists():
            return str(p)
    return None


def env():
    return dict(os.environ, PGPASSWORD=config.PGPASSWORD or "", PGCLIENTENCODING="UTF8")


def q(port, sql, db="postgres", psql=None):
    """한 줄 결과 목록 (구분자 |)"""
    exe = psql or bin_of(17, "psql") or bin_of(18, "psql")
    r = subprocess.run([exe, "-h", config.PGHOST, "-p", str(port), "-U", config.PGUSER, "-d", db, "-XAtq", "-c", sql],
                       env=env(), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    return [l.split("|") for l in r.stdout.splitlines() if l]


def version(port):
    return int(q(port, "SHOW server_version_num")[0][0]) // 10000


def dbs(port):
    return [r for r in q(port, "SELECT datname, pg_encoding_to_char(encoding), datcollate, datctype FROM pg_database "
                                "WHERE NOT datistemplate ORDER BY datname") if r[0] not in SKIP_DB]


USED_SQL = """SELECT count(*) FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
  JOIN pg_type t ON t.oid = a.atttypid
  JOIN pg_depend d ON d.classid = 'pg_type'::regclass AND d.deptype = 'e'
       AND d.objid IN (t.oid, t.typelem)
  JOIN pg_extension e ON e.oid = d.refobjid
 WHERE e.extname = '%s' AND a.attnum > 0 AND NOT a.attisdropped AND c.relkind IN ('r', 'p', 'm')"""


def check(only=None):
    src, dst = OLD_PORT, NEW_PORT
    ok = True
    for major, port, label in ((18, src, "원본"), (17, dst, "대상")):
        need = [n for n in ("pg_dump", "psql") if not bin_of(major, n)]
        if need:
            print(f"✗ PostgreSQL {major} 프로그램 없음: {', '.join(need)} — C:/Program Files/PostgreSQL/{major}/bin"); ok = False
        try:
            v = version(port)
            print(f"{'✓' if v == major else '✗'} {label} 서버 {config.PGHOST}:{port} = PostgreSQL {v}" + ("" if v == major else f" (예상 {major})"))
            ok &= v == major
        except Exception as e:
            print(f"✗ {label} 서버 {config.PGHOST}:{port} 접속 실패 — {e}"); ok = False
    if not ok:
        return False, []
    have = {r[0] for r in dbs(dst)}
    avail = {r[0] for r in q(dst, "SELECT name FROM pg_available_extensions")}
    todo = []
    for name, enc, coll, ctype in dbs(src):
        if only and name not in only:
            continue
        ext = [r[0] for r in q(src, "SELECT extname FROM pg_extension WHERE extname <> 'plpgsql'", db=name)]
        miss = [e for e in ext if e not in avail]
        used = [e for e in miss if int(q(src, USED_SQL % e, db=name)[0][0])]
        size = q(src, f"SELECT pg_size_pretty(pg_database_size('{name}'))")[0][0]
        if name in have:
            print(f"  - {name} ({size}) — 대상에 이미 있음, 건너뜀")
        elif used:
            print(f"✗ {name} ({size}) — 대상 17에 없는 확장을 컬럼이 씀: {', '.join(used)} (17에 먼저 설치)"); ok = False
        else:
            skip = f" · 안 쓰는 확장 {', '.join(miss)}은 빼고 옮김" if miss else ""
            print(f"  · {name} ({size}) — 옮길 대상 · 확장 {', '.join(e for e in ext if e not in miss) or '없음'}{skip}")
            todo.append((name, enc, coll, ctype, miss))
    if only:
        for n in set(only) - {r[0] for r in dbs(src)}:
            print(f"✗ {n} — 원본에 없는 DB"); ok = False
    return ok, todo


def run(only=None):
    ok, todo = check(only)
    if not ok:
        print("점검에 걸려 옮기지 않음"); return 1
    if not todo:
        print("옮길 DB 없음"); return 0
    dump, psql = bin_of(18, "pg_dump"), bin_of(17, "psql")
    base = ["-h", config.PGHOST, "-U", config.PGUSER]
    for name, enc, coll, ctype, skip in todo:
        print(f"\n▶ {name} 옮기는 중 …")
        q(NEW_PORT, f"CREATE DATABASE \"{name}\" TEMPLATE template0 ENCODING '{enc}' LC_COLLATE '{coll}' LC_CTYPE '{ctype}'")
        p1 = subprocess.Popen([dump, *base, "-p", str(OLD_PORT), "-d", name, "--no-owner", "--no-privileges", "--no-statistics",
                               *[f"--exclude-extension={e}" for e in skip]],
                              env=env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        p2 = subprocess.run([psql, *base, "-p", str(NEW_PORT), "-d", name, "-X", "-q", "-1", "-v", "ON_ERROR_STOP=1"],
                            env=env(), stdin=p1.stdout, capture_output=True, text=True, encoding="utf-8", errors="replace")
        p1.stdout.close()
        err1 = p1.stderr.read().decode("utf-8", "replace"); p1.wait()
        if p1.returncode != 0 or p2.returncode != 0:
            print("✗ 실패 — 이 DB는 대상에서 지움 (원본은 그대로)")
            print((err1 + p2.stderr)[-2000:])
            q(NEW_PORT, f"DROP DATABASE IF EXISTS \"{name}\"")
            return 1
        print(f"✓ {name} 완료")
    print("\n다음: python -m batch.pg_move compare")
    return 0


COUNT_SQL = r"""SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE c.relkind IN ('r', 'p') AND n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname !~ '^pg_toast' ORDER BY 1"""


def counts(port, db):
    tabs = [r[0] for r in q(port, COUNT_SQL, db=db)]
    if not tabs:
        return {}
    sql = " UNION ALL ".join(f"SELECT '{t}', count(*) FROM {'.'.join(chr(34) + x + chr(34) for x in t.split('.', 1))}" for t in tabs)
    return {r[0]: int(r[1]) for r in q(port, sql, db=db)}


def compare(only=None):
    bad = 0
    have = {r[0] for r in dbs(NEW_PORT)}
    for name, *_ in dbs(OLD_PORT):
        if only and name not in only:
            continue
        if name not in have:
            print(f"✗ {name}: 대상에 없음"); bad += 1; continue
        a, b = counts(OLD_PORT, name), counts(NEW_PORT, name)
        diff = [(t, a.get(t), b.get(t)) for t in sorted(set(a) | set(b)) if a.get(t) != b.get(t)]
        print(f"{'✓' if not diff else '✗'} {name}: 표 {len(a)}개 · 행 {sum(a.values()):,}" + ("" if not diff else f" — 다른 표 {len(diff)}개"))
        for t, x, y in diff[:20]:
            print(f"    {t}: 원본 {x} / 대상 {y}")
        bad += bool(diff)
    print("\n모두 같음 — 백엔드 시작 (17 = 포트 %d)" % NEW_PORT if not bad else "\n다른 곳이 있음 — 위 목록 확인")
    return 1 if bad else 0


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    only = sys.argv[2:] or None
    if cmd == "check":
        return 0 if check(only)[0] else 1
    fn = {"run": run, "compare": compare}.get(cmd)
    return fn(only) if fn else (print(__doc__) or 1)


if __name__ == "__main__":
    sys.exit(main())

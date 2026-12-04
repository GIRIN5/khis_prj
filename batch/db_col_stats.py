"""컬럼별 값 채움 정도 뽑기 (읽기 전용 — 12/4, DB 표준화 때 '안 쓰는 컬럼' 근거용)

  python -m batch.db_col_stats            → data/db/컬럼통계_YYMMDD.csv

· 대상: 우리 스키마(ai · aply · cmm · meta · rsch · srch · public)의 테이블. kci · pmd(외부 원천) · v02_*(예전 사본)는 뺌
· 컬럼마다: 행 수 · 값 있는 행 수 · 서로 다른 값 수(벡터 · json · 배열은 생략) · 가장 긴 글자 수(문자 · 배열) · 값 예시 1개(앞 60자)
· 값을 바꾸지 않음
"""
import csv
from datetime import datetime

import psycopg
from psycopg import sql

from backend.core import config

SCHEMAS = ("ai", "aply", "cmm", "meta", "rsch", "srch", "public")
COLS = """SELECT n.nspname s, c.relname t, a.attname col, format_type(a.atttypid, a.atttypmod) typ
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
           WHERE c.relkind IN ('r', 'p') AND n.nspname = ANY(%s) ORDER BY 1, 2, a.attnum"""


def main():
    out = config.ROOT / "data" / "db" / f"컬럼통계_{datetime.now():%y%m%d}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with psycopg.connect(config.portal_dsn(), autocommit=True) as c:
        cols = c.execute(COLS, (list(SCHEMAS),)).fetchall()
        by_tab = {}
        for s, t, col, typ in cols:
            by_tab.setdefault((s, t), []).append((col, typ))
        for (s, t), cs in by_tab.items():
            tab = sql.Identifier(s, t)
            n = c.execute(sql.SQL("SELECT count(*) FROM {}").format(tab)).fetchone()[0]
            for col, typ in cs:
                ident = sql.Identifier(col)
                skip = typ.startswith(("vector", "json", "jsonb", "bytea", "tsvector")) or typ.endswith("[]")
                txt = typ.startswith(("character", "text")) or typ.endswith("[]")
                q = sql.SQL("SELECT count({c}), {d}, (SELECT left({c}::text, 60) FROM {t} WHERE {c} IS NOT NULL LIMIT 1), {m} FROM {t}").format(
                    c=ident, t=tab, d=sql.SQL("NULL") if skip else sql.SQL("count(DISTINCT {})").format(ident),
                    m=sql.SQL("max(length({}::text))").format(ident) if txt else sql.SQL("NULL"))
                nn, dist, ex, mx = c.execute(q).fetchone()
                rows.append([s, t, col, typ, n, nn, dist, mx, ex])
            print(f"  {s}.{t} · {n}행 · 컬럼 {len(cs)}개")
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["schema_nm", "table_nm", "column_nm", "data_type", "rows", "non_null", "distinct", "max_len", "example"])
        w.writerows(rows)
    print(f"컬럼 {len(rows)}개 → {out}")


if __name__ == "__main__":
    main()

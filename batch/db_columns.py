"""DB 컬럼 목록 뽑기 (읽기 전용 — 12/3, DB 표준 대조용)

  python -m batch.db_columns            → data/db/컬럼목록_YYMMDD.csv

· 포털 DB의 모든 스키마 · 테이블 · 컬럼 · 타입 · NULL 여부 · 기본값 · PK · 컬럼 코멘트 · 테이블 코멘트 · 행 수(추정)
· 시스템 스키마(pg_catalog 등)만 뺌. 값(데이터)은 읽지 않음
"""
import csv
from datetime import datetime

import psycopg

from backend.core import config

SQL = """
SELECT n.nspname schema_nm, c.relname table_nm, CASE c.relkind WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MVIEW' ELSE 'TABLE' END kind,
       obj_description(c.oid, 'pg_class') table_comment, c.reltuples::bigint est_rows,
       a.attnum col_no, a.attname column_nm, format_type(a.atttypid, a.atttypmod) data_type, a.attnotnull not_null,
       pg_get_expr(d.adbin, d.adrelid) default_expr,
       EXISTS (SELECT 1 FROM pg_index i WHERE i.indrelid = c.oid AND i.indisprimary AND a.attnum = ANY(i.indkey)) is_pk,
       col_description(c.oid, a.attnum) column_comment
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
  LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
 WHERE c.relkind IN ('r', 'p', 'v', 'm') AND n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname !~ '^pg_'
 ORDER BY 1, 2, a.attnum"""


def main():
    out = config.ROOT / "data" / "db" / f"컬럼목록_{datetime.now():%y%m%d}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with psycopg.connect(config.portal_dsn()) as c:
        cur = c.execute(SQL)
        cols = [d.name for d in cur.description]
        rows = cur.fetchall()
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(rows)
    tabs = {(r[0], r[1]) for r in rows}
    print(f"스키마 {len({r[0] for r in rows})}개 · 테이블/뷰 {len(tabs)}개 · 컬럼 {len(rows)}개 → {out}")


if __name__ == "__main__":
    main()

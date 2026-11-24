"""pmd 스키마(PubMed 적재분) 일부를 CSV로 내보내기 — HealthDCAT-KR 매핑 시험용

실행 (hdp-proto 폴더에서):
  .\\.venv\\Scripts\\python -m tools.export_pmd                 최근 등록 1,000건 (기본)
  .\\.venv\\Scripts\\python -m tools.export_pmd --limit 300     건수 지정
  .\\.venv\\Scripts\\python -m tools.export_pmd --year 2023     발행연도 지정

결과: data/pmd_export/ 아래 CSV (pm_article.csv + 하위 테이블 10개, 같은 PMID만) + summary.txt
DB는 읽기만 함 (수정 없음)
"""
import argparse
import psycopg
from common import config

SCHEMA = "pmd"
CHILD = ["pm_author", "pm_mesh", "pm_keyword", "pm_grant", "pm_reference", "pm_chemical",
         "pm_databank", "pm_correction", "pm_other_abstract"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=1000)
    ap.add_argument("--year", type=int, default=None)
    a = ap.parse_args()
    out = config.ROOT / "data" / "pmd_export"
    out.mkdir(parents=True, exist_ok=True)
    where = f"WHERE pub_year = {int(a.year)}" if a.year else ""
    pick = f"SELECT pmid FROM {SCHEMA}.pm_article {where} ORDER BY entrez_date DESC NULLS LAST, pmid LIMIT {int(a.limit)}"
    lines = []
    with psycopg.connect(config.portal_dsn()) as conn:
        cur = conn.cursor()
        total = cur.execute(f"SELECT count(*) FROM {SCHEMA}.pm_article").fetchone()[0]
        lines.append(f"pm_article 전체 건수: {total:,}")
        cur.execute(f"CREATE TEMP TABLE _pick AS {pick}")
        n = cur.execute("SELECT count(*) FROM _pick").fetchone()[0]
        lines.append(f"내보낸 논문 수: {n:,} (조건: {where or '전체'}, 최근 등록순 {a.limit}건)")
        for t in ["pm_article"] + CHILD:
            try:
                q = f"COPY (SELECT x.* FROM {SCHEMA}.{t} x JOIN _pick p USING (pmid)) TO STDOUT WITH CSV HEADER"
                with open(out / f"{t}.csv", "wb") as f, cur.copy(q) as cp:
                    for chunk in cp:
                        f.write(chunk)
                c = cur.execute(f"SELECT count(*) FROM {SCHEMA}.{t} x JOIN _pick p USING (pmid)").fetchone()[0]
                lines.append(f"{t}: {c:,}행")
            except Exception as e:  # 테이블이 없을 때 등
                conn.rollback(); cur = conn.cursor(); cur.execute(f"CREATE TEMP TABLE IF NOT EXISTS _pick AS {pick}")
                lines.append(f"{t}: 건너뜀 ({e.__class__.__name__})")
    (out / "summary.txt").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\n저장 위치: {out}")


if __name__ == "__main__":
    main()

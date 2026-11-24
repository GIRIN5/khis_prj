"""KCI 적재 후 점검 — 검색 범위 규모 · PubMed(pmd 전체 · 연구정보 rsch)와 같은 논문 겹침 (11/18). DB는 읽기만

실행:  .\\.venv\\Scripts\\python -m tools.kci_check      결과를 그대로 붙여 주세요 (수 분)
"""
import time

import psycopg

from common import config
from tools import kci_scope as S

NT = "regexp_replace(lower({c}), '[^0-9a-z]', '', 'g')"   # 영문 제목 비교용 (소문자 · 영숫자만)


def main():
    t0 = time.time()
    with psycopg.connect(config.portal_dsn()) as c:
        q = lambda s: c.execute(s).fetchall()  # noqa: E731
        print("■ KCI 적재 (kci 스키마)")
        n, nm, ny = q("SELECT count(*), count(*) FILTER (WHERE is_med), count(*) FILTER (WHERE pub_year >= 2022) FROM kci.kci_article")[0]
        print(f"  고유 논문 {n:,} · 의약학 학술지 {nm:,} · 2022년 이후 발행 {ny:,}")

        print(f"\n■ 검색 범위 (tools/kci_scope.py — {S.MIN_YEAR}년 이후 · 의약학 + 보건 관련 분야)")
        c.execute(f"CREATE TEMP TABLE sc AS SELECT a.article_id, a.pub_year, a.doi, a.title_en, {S.label_sql('a')} lbl FROM kci.kci_article a WHERE {S.where_sql('a')}")
        for lbl, k in q("SELECT lbl, count(*) FROM sc GROUP BY 1 ORDER BY 2 DESC"):
            print(f"  {lbl:<20} {k:>8,}")
        tot = q("SELECT count(*) FROM sc")[0][0]
        print(f"  {'합계':<20} {tot:>8,}")
        for y, k in q("SELECT pub_year, count(*) FROM sc GROUP BY 1 ORDER BY 1"):
            print(f"    {y}년 {k:>7,}")
        d, e = q("SELECT count(*) FILTER (WHERE doi IS NOT NULL), count(*) FILTER (WHERE title_en IS NOT NULL) FROM sc")[0]
        print(f"  DOI 있음 {d / tot * 100:.1f}% · 영문 제목 있음 {e / tot * 100:.1f}%")

        print("\n■ 같은 논문 겹침 — 검색 범위 기준")
        c.execute("CREATE INDEX ON sc (lower(doi))")
        r = q("SELECT count(DISTINCT s.article_id) FROM sc s JOIN rsch.document d ON lower(d.doi) = lower(s.doi)")[0][0]
        r2 = q(f"""SELECT count(DISTINCT s.article_id) FROM sc s JOIN rsch.document d ON d.pub_yr = s.pub_year
                   AND {NT.format(c='d.title')} = {NT.format(c='s.title_en')}
                   WHERE length(s.title_en) > 20 AND NOT EXISTS (SELECT 1 FROM rsch.document x WHERE lower(x.doi) = lower(s.doi))""")[0][0]
        print(f"  연구정보(rsch.document {q('SELECT count(*) FROM rsch.document')[0][0]:,}편)와: DOI {r:,} + 영문 제목·연도 {r2:,}")
        if q("SELECT to_regclass('pmd.pm_article') IS NOT NULL")[0][0]:
            c.execute("CREATE TEMP TABLE pm AS SELECT pmid, lower(doi) doi, pub_year, title FROM pmd.pm_article WHERE pub_year >= %s" % S.MIN_YEAR)
            c.execute("CREATE INDEX ON pm (doi)")
            p1 = q("SELECT count(DISTINCT s.article_id) FROM sc s JOIN pm ON pm.doi = lower(s.doi)")[0][0]
            c.execute(f"CREATE TEMP TABLE pmt AS SELECT pub_year, {NT.format(c='title')} t FROM pm WHERE length(title) > 20")
            c.execute("CREATE INDEX ON pmt (t, pub_year)")
            p2 = q(f"""SELECT count(DISTINCT s.article_id) FROM sc s JOIN pmt ON pmt.pub_year = s.pub_year AND pmt.t = {NT.format(c='s.title_en')}
                       WHERE length(s.title_en) > 20 AND NOT EXISTS (SELECT 1 FROM pm WHERE pm.doi = lower(s.doi))""")[0][0]
            print(f"  PubMed 전체(pmd, {S.MIN_YEAR}년 이후 {q('SELECT count(*) FROM pm')[0][0]:,}편)와: DOI {p1:,} + 영문 제목·연도 {p2:,} "
                  f"→ KCI에만 있는 논문 약 {tot - p1 - p2:,}편 ({(tot - p1 - p2) / tot * 100:.0f}%)")
            print("  겹침이 많은 학술지 (PubMed에도 실리는 국내 학술지):")
            for j, k in q("""SELECT a.journal_name, count(*) FROM sc s JOIN kci.kci_article a USING (article_id) JOIN pm ON pm.doi = lower(s.doi)
                             GROUP BY 1 ORDER BY 2 DESC LIMIT 8"""):
                print(f"    {k:>6,}  {j}")
        else:
            print("  (pmd 없음 — PubMed 전체 겹침은 건너뜀)")
    print(f"\n({time.time() - t0:.0f}초)")


if __name__ == "__main__":
    main()

"""KCI 검색 범위 구분별 건수 — 전체 기간과 2022년 이후를 나란히 (11/18). DB는 읽기만

실행:  .\\.venv\\Scripts\\python -m tools.kci_count
"""
import psycopg

from common import config
from tools import kci_scope as S


def main():
    with psycopg.connect(config.portal_dsn()) as c:
        rows = c.execute(f"""SELECT {S.label_sql('a')} lbl, count(*) all_n, count(*) FILTER (WHERE a.pub_year >= {S.MIN_YEAR}) recent
                             FROM kci.kci_article a WHERE {S.where_sql('a', None)} GROUP BY 1""").fetchall()
        tot = c.execute("SELECT count(*), count(*) FILTER (WHERE pub_year >= %s) FROM kci.kci_article", (S.MIN_YEAR,)).fetchone()
        sub = c.execute(f"""SELECT split_part(a.journal_field, ' > ', 1) || ' > ' || split_part(a.journal_field, ' > ', 2) f, count(*),
                                   count(*) FILTER (WHERE a.pub_year >= {S.MIN_YEAR})
                            FROM kci.kci_article a WHERE {S.where_sql('a', None)} AND a.is_med IS NOT TRUE AND a.journal_field IS NOT NULL
                            GROUP BY 1 ORDER BY 2 DESC""").fetchall()
    order = {'의약학': 0, '보건 관련 분야': 1, '학술지 목록에 없는 보건 학술지': 2}
    print(f"{'구분':<24}{'전체 기간':>12}{'2022년 이후':>12}")
    print(f"{'KCI 전체':<24}{tot[0]:>12,}{tot[1]:>12,}")
    for lbl, a, r in sorted(rows, key=lambda x: order.get(x[0], 9)):
        print(f"{lbl:<24}{a:>12,}{r:>12,}")
    print(f"{'범위 합계':<24}{sum(x[1] for x in rows):>12,}{sum(x[2] for x in rows):>12,}")
    print("\n보건 관련 분야 세부 (학술지 연구분야 2단계)")
    for f, a, r in sub:
        print(f"  {f:<30}{a:>10,}{r:>10,}")


if __name__ == "__main__":
    main()

"""'보건 관련 분야'(의약학 아닌 학술지)를 세부 분야 단위로 펼쳐 보기 — 범위 결정용 (11/18). DB는 읽기만

실행:  .\\.venv\\Scripts\\python -m tools.kci_health_fields
세부 분야(학술지 연구분야 전체 단계)마다: 전체 기간 · 2022년 이후 건수 + 2022년 이후 논문 제목 예시 3건
"""
import psycopg

from common import config
from tools import kci_scope as S


def main():
    pats = " OR ".join(f"a.journal_field ~ '{p}'" for p in S.FIELD_PATTERNS)
    with psycopg.connect(config.portal_dsn()) as c:
        rows = c.execute(f"""SELECT a.journal_field, count(*), count(*) FILTER (WHERE a.pub_year >= {S.MIN_YEAR}),
                                    (SELECT array_agg(t) FROM (SELECT b.title t FROM kci.kci_article b WHERE b.journal_field = a.journal_field
                                       AND b.pub_year >= {S.MIN_YEAR} ORDER BY b.article_id DESC LIMIT 3) x)
                             FROM kci.kci_article a WHERE a.is_med IS NOT TRUE AND ({pats}) GROUP BY 1 ORDER BY 1""").fetchall()
    for f, n, r, ex in rows:
        print(f"{n:>7,} {r:>6,}  {f}")
        for t in ex or []:
            print(f"                 - {(t or '')[:70]}")


if __name__ == "__main__":
    main()

"""PubMed 'humans[mh]' 조건으로 빠지는 국내 소속 논문 분석 (건수만 셈, DB 저장 안 함)
실행: .\\.venv\\Scripts\\python -m tools.probe_humans_gap
  1) 빠진 논문을 MeSH 색인 여부 / 연구 대상(사람·동물·기타)으로 나눠 셈
  2) MeSH가 없어 판정 자체가 안 된 논문이 어느 학술지에 실렸는지 (표본 500건)
결과를 그대로 복사해서 붙여주세요.
"""
import collections
import os
import sys
import time

from common import config  # noqa: F401  (.env 로드)
from ai import pubmed_client as C

ES = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
SUM = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
WAIT = 0.15 if os.getenv("NCBI_API_KEY") else 0.4
BASE = '(Korea[ad] NOT "Democratic People\'s Republic of Korea"[ad]) AND 2016:2026[dp]'


def esearch(c, term, retmax=0, sort=None):
    p = {"db": "pubmed", "term": term, "retmax": retmax, "retmode": "json", **C._ncbi_params()}
    if sort:
        p["sort"] = sort
    r = c.get(ES, params=p)
    time.sleep(WAIT)
    r.raise_for_status()
    res = r.json()["esearchresult"]
    return int(res["count"]), res.get("idlist", [])


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    with C._client() as c:
        n = lambda q: esearch(c, (f"({BASE}) {q}" if q.startswith("NOT") else f"({BASE}) AND {q}") if q else BASE)[0]  # noqa: E731
        total = n("")
        rows = [
            ("국내 소속 전체", "", None),
            ("├ MEDLINE 색인 (MeSH 있음)", "medline[sb]", None),
            ("│ ├ 사람 (humans) = 현재 수집분", "medline[sb] AND humans[mh]", None),
            ("│ ├ 동물만 (animals, 사람 아님)", "medline[sb] AND animals[mh] NOT humans[mh]", None),
            ("│ └ 사람·동물 둘 다 아님 (세포·화학·공학 등)", "medline[sb] NOT humans[mh] NOT animals[mh]", None),
            ("└ MeSH 없음 (판정 불가)", "NOT medline[sb]", None),
            ("  ├ 그중 MEDLINE 미색인 학술지", "pubmednotmedline[sb]", None),
            ("  ├ 그중 처리 중 (곧 MeSH 부여)", '("in process"[sb] OR "in data review"[sb] OR publisher[sb])', None),
            ("  └ 그중 PMC 무료 본문 있음", "NOT medline[sb] AND pmc[sb]", None),
        ]
        print(f"PubMed 'humans' 조건 누락 분석 · 기간 2016~2026 · API 키 {'있음' if os.getenv('NCBI_API_KEY') else '없음'}\n")
        print("■ 1. 국내 소속 논문 구성")
        for label, q, _ in rows:
            v = total if not q else n(q)
            print(f"  {label:<34} {v:>9,}건  {v / total * 100:5.1f}%")

        print("\n■ 2. MeSH 없는 논문의 연도별 (최근일수록 '처리 중' 비중이 큼)")
        for y in range(2016, 2027):
            a = esearch(c, f'(Korea[ad] NOT "Democratic People\'s Republic of Korea"[ad]) AND {y}[dp] NOT medline[sb]')[0]
            b = esearch(c, f'(Korea[ad] NOT "Democratic People\'s Republic of Korea"[ad]) AND {y}[dp]')[0]
            print(f"  {y}  {a:>7,} / {b:>7,}건  ({a / b * 100:4.1f}%)")

        print("\n■ 3. MeSH 없는 논문의 학술지 상위 20 (최근 표본 500건)")
        _, ids = esearch(c, f"({BASE}) NOT medline[sb]", retmax=500, sort="pub_date")
        cnt = collections.Counter()
        titles = []
        for i in range(0, len(ids), 200):
            r = c.post(SUM, data={"db": "pubmed", "id": ",".join(ids[i:i + 200]), "retmode": "json", **C._ncbi_params()})
            time.sleep(WAIT)
            r.raise_for_status()
            res = r.json()["result"]
            for pid in res.get("uids", []):
                j = res[pid].get("fulljournalname") or res[pid].get("source")
                cnt[j] += 1
                if len(titles) < 12:
                    titles.append(f"[{res[pid].get('source')}] {res[pid].get('title', '')[:90]}")
        for j, k in cnt.most_common(20):
            print(f"  {k:>4}  {j}")
        print("\n■ 4. MeSH 없는 논문 제목 예시")
        for t in titles:
            print(f"  - {t}")


if __name__ == "__main__":
    main()

"""PubMed '국내 기관 소속 저자 논문, 최근 10년' 범위 실측 (건수만 셈, DB 저장 안 함, API 키 출력 안 함).
실행: .\\.venv\\Scripts\\python -m tools.probe_pubmed_scope [--from 2016]
  1) 범위 검색식별 전체 건수
  2) 연도별 건수 (E-utilities esearch 는 한 검색에 1만 건까지만 목록을 줌 → 월 단위로 나눠 받으면 되는지 확인)
  3) 주간 갱신량 (최근 7일 신규 등록 · 수정)
  4) 표본 1건의 소속 기록 방식 (어느 저자 소속에 Korea 가 들어 있는지)
결과를 그대로 복사해서 붙여주세요.
"""
import argparse
import datetime as dt
import os
import time

from common import config  # noqa: F401  (.env 로드)
from ai import pubmed_client as C

ES = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
EF = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
WAIT = 0.15 if os.getenv("NCBI_API_KEY") else 0.4
KR = 'Korea[ad] NOT "Democratic People\'s Republic of Korea"[ad]'


def count(c, term, **extra):
    r = c.get(ES, params={"db": "pubmed", "term": term, "retmax": 0, "retmode": "json", **extra, **C._ncbi_params()})
    time.sleep(WAIT)
    r.raise_for_status()
    return int(r.json()["esearchresult"]["count"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="y0", type=int, default=2016)
    a = ap.parse_args()
    y1 = dt.date.today().year
    rng = f"{a.y0}:{y1}[dp]"
    print(f"PubMed 범위 실측 · 기간 {a.y0}~{y1} · API 키 {'있음' if os.getenv('NCBI_API_KEY') else '없음'}\n")
    with C._client() as c:
        print("■ 1. 범위 검색식별 전체 건수")
        for label, term in [
            ("PubMed 전체 (같은 기간)", rng),
            ("국내 소속 (Korea[ad])", f"Korea[ad] AND {rng}"),
            ("국내 소속 (북한 제외)", f"({KR}) AND {rng}"),
            ("국내 소속 + 사람 대상(humans)", f"({KR}) AND {rng} AND humans[mh]"),
            ("국내 소속 + 데이터 활용 연구", f"({KR}) AND {rng} AND (cohort OR registry OR \"claims\" OR \"electronic health records\" "
                                       f"OR \"real-world\" OR \"national health insurance\" OR \"common data model\")"),
            ("참고: 해외 포함 데이터 활용 연구 전체", f"{rng} AND (\"electronic health records\"[tiab] OR \"claims data\"[tiab] "
                                           f"OR \"real-world data\"[tiab] OR \"common data model\"[tiab] OR \"national health insurance\"[tiab])"),
        ]:
            print(f"  {label:<28} {count(c, term):>10,}건   {term[:90]}")

        print("\n■ 2. 연도별 (국내 소속, 북한 제외) - 월평균이 9,999 미만이면 월 단위로 나눠 받기 가능")
        mx = 0
        for y in range(a.y0, y1 + 1):
            n = count(c, f"({KR}) AND {y}[dp]")
            mx = max(mx, n)
            print(f"  {y}  {n:>8,}건  (월평균 {n / 12:>6,.0f})")
        print(f"  → 최대 연도 월평균 {mx / 12:,.0f}건: {'월 단위 분할로 충분' if mx / 12 < 9000 else '주 단위 분할 필요'}")

        print("\n■ 3. 주간 갱신량 (최근 7일, 국내 소속)")
        today = dt.date.today()
        mind, maxd = (today - dt.timedelta(days=7)).strftime("%Y/%m/%d"), today.strftime("%Y/%m/%d")
        for label, dtype in (("신규 등록 (edat)", "edat"), ("수정 (mdat)", "mdat")):
            n = count(c, f"({KR})", datetype=dtype, mindate=mind, maxdate=maxd)
            print(f"  {label:<16} {n:>8,}건  ({mind}~{maxd})")

        print("\n■ 4. 표본 1건 소속 기록 (최근 국내 소속 논문)")
        r = c.get(ES, params={"db": "pubmed", "term": f"({KR}) AND {y1}[dp]", "retmax": 1, "retmode": "json",
                              **C._ncbi_params()})
        time.sleep(WAIT)
        pmid = (r.json()["esearchresult"].get("idlist") or [None])[0]
        if pmid:
            x = c.get(EF, params={"db": "pubmed", "id": pmid, "retmode": "xml", **C._ncbi_params()})
            root = C.ET.fromstring(x.text)
            print(f"  PMID {pmid} · {(root.findtext('.//ArticleTitle') or '')[:70]}")
            for i, au in enumerate(root.findall(".//AuthorList/Author")[:8], 1):
                affs = [e.text or "" for e in au.findall("AffiliationInfo/Affiliation")]
                kr = any("korea" in s.lower() for s in affs)
                print(f"   저자{i} {au.findtext('LastName') or au.findtext('CollectiveName') or ''} "
                      f"{'[국내]' if kr else '      '} {(affs[0] if affs else '(소속 없음)')[:80]}")
            doi = root.find(".//ArticleIdList/ArticleId[@IdType='doi']")
            print(f"  DOI {doi.text if doi is not None else '-'} · 발행 {root.findtext('.//PubDate/Year') or root.findtext('.//PubDate/MedlineDate')}")


if __name__ == "__main__":
    main()

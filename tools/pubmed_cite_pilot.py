"""인용 기반 연관 논문 찾기 — 시범 (2026-11-17)

생각: 국건영·KoGES·표본코호트처럼 '공식 소개 논문(Cohort Profile · Data Resource Profile)'이 있는 데이터는,
그 데이터를 쓴 논문이 보통 소개 논문을 인용한다. 소개 논문을 인용한 논문을 모으면 데이터 이름을 어떻게 썼든 찾을 수 있다.

실행 (hdp-proto 폴더, 인터넷 필요 · tools.pubmed_trial 을 먼저 돌린 뒤):
  .\\.venv\\Scripts\\python -m tools.pubmed_cite_pilot

  * 소개 논문: PubMed 제목 검색으로 찾음 (결과의 '소개논문' 시트에서 맞는 논문인지 꼭 확인)
  * 인용 목록: Europe PMC 공개 API (https://www.ebi.ac.uk/europepmc/webservices/rest/MED/{PMID}/citations)
  * 비교 기간: 의정원과 같은 기간 (의정원이 2025:2026 으로 한정한 데이터는 2025~, 나머지는 최근 5년)
  * 비교 대상: 의정원 '확인' 논문 · 우리 키워드 검색(가장 최근 결과 ours.csv) · 인용

결과: data/pubmed_trial/인용시범_YYMMDD.xlsx  (요약 · 소개논문 · 인용에만(표본))
"""
import csv
import json
import random
import sys
import time
from collections import defaultdict
from datetime import date

import httpx
import psycopg
from psycopg.rows import dict_row

from common import config
from tools.pubmed_trial import CACHE, OUT, YEAR_FROM, YEAR_TO, PubMed, kd_queries, log

EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest"

# (이름, 비교할 제공 코드, 소개 논문을 찾는 PubMed 제목 검색식)
PILOT = [
    ("국민건강영양조사 (KNHANES)", "CD001",
     '(profile[ti] OR "data resource"[ti]) AND (KNHANES[ti] OR "National Health and Nutrition Examination Survey"[ti]) AND Korea*[ti]'),
    ("한국인유전체역학조사 (KoGES)", "CD034",
     '"cohort profile"[ti] AND (KoGES[ti] OR "Genome and Epidemiology Study"[ti])'),
    ("건보 표본코호트 (NHIS-NSC)", "CD006",
     '"cohort profile"[ti] AND ("National Sample Cohort"[ti] OR NHIS-NSC[ti])'),
    ("건보 검진코호트 (NHIS-HEALS)", "CD022",
     '"cohort profile"[ti] AND ("National Health Screening Cohort"[ti] OR NHIS-HEALS[ti])'),
    ("건보 노인코호트 (NHIS-Senior)", "CD023",
     '"cohort profile"[ti] AND "Senior Cohort"[ti]'),
    ("지역사회건강조사 (KCHS)", "CD017",
     '"Community Health Survey"[ti] AND Korea*[ti] AND (profile[ti] OR profiles[ti])'),
    ("장기이식 코호트 (KOTRY)", "CD033",
     'KOTRY[ti] AND (design[ti] OR rationale[ti] OR profile[ti] OR "cohort profile"[ti])'),
]


def citations(http, pmid):
    f = CACHE / f"cite_{pmid}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    out, page = [], 1
    while True:
        for i in range(4):
            try:
                r = http.get(f"{EPMC}/MED/{pmid}/citations", params={"page": page, "pageSize": 1000, "format": "json"})
                r.raise_for_status()
                break
            except httpx.HTTPError as e:
                log(f"  ! Europe PMC 재시도 {i + 1}/4: {e}")
                time.sleep(2 + 3 * i)
        else:
            raise RuntimeError("Europe PMC 실패")
        j = r.json()
        got = (j.get("citationList") or {}).get("citation") or []
        out += [{"pmid": c.get("id"), "src": c.get("source"), "year": int(c.get("pubYear") or 0), "title": c.get("title") or ""} for c in got]
        if len(got) < 1000:
            break
        page += 1
        time.sleep(0.3)
    f.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    conn = psycopg.connect(config.portal_dsn(), row_factory=dict_row)
    kd = kd_queries(conn)
    off2ds = {r["offering_cd"]: r["dataset_id"] for r in conn.execute("SELECT offering_cd, dataset_id FROM meta.offering")}
    ds_from = defaultdict(lambda: YEAR_FROM)
    for k in kd:
        if "2025:2026[dp]" in k["term"]:
            for d in k["ds"]:
                ds_from[d] = 2025
    jd = defaultdict(dict)
    for r in conn.execute("""SELECT dp.dataset_id, p.source_key pmid, dp.verdict_cd, p.pub_yr FROM rsch.dataset_publication dp
                             JOIN rsch.publication p USING (pub_id) WHERE p.source_cd='PUBMED'"""):
        jd[r["dataset_id"]][r["pmid"]] = (r["verdict_cd"], r["pub_yr"] or 0)
    # 우리 키워드 검색 결과: v2 가 있으면 v2, 없으면 v1
    src = OUT / "v2" / "ours.csv"
    src = src if src.exists() else OUT / "ours.csv"
    kw = defaultdict(set)
    with open(src, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            kw[r["offering_cd"]].add(r["pmid"])
    log(f"우리 키워드 검색 결과: {src}")
    pm = PubMed()
    http = httpx.Client(timeout=60, headers={"User-Agent": "hdp-proto/1.0 (cite_pilot)"})
    rows, prof_rows, only_rows = [], [], []
    rnd = random.Random(20261117)
    for name, off, pq in PILOT:
        d = off2ds.get(off)
        y0 = ds_from[d]
        n, ids, _ = pm.search(pq, window=False)
        ids = ids[:5]
        profs = pm.fetch(ids) if ids else []
        for p in profs:
            prof_rows.append((name, p["pmid"], p["year"], p["journal"], p["title"]))
        cite = {}
        for p in profs:
            for c in citations(http, p["pmid"]):
                if c["src"] == "MED" and y0 <= c["year"] <= YEAR_TO:
                    cite[c["pmid"]] = c
        conf = {p for p, (v, y) in jd[d].items() if v == "확인" and y >= y0}
        rej = {p for p, (v, y) in jd[d].items() if v in ("제외", "보류")}
        k = {p for p in kw[off]}
        C = set(cite)
        only = C - k - conf
        rows.append((name, off, f"{y0}~{YEAR_TO}", len(profs), len(C), len(k), len(conf),
                     len(conf & k), f"{len(conf & k) / len(conf):.0%}" if conf else "-",
                     len(conf & C), f"{len(conf & C) / len(conf):.0%}" if conf else "-",
                     len(conf & (k | C)), f"{len(conf & (k | C)) / len(conf):.0%}" if conf else "-",
                     len(C & k), len(only), len(only & rej)))
        for p in rnd.sample(sorted(only), min(15, len(only))):
            only_rows.append((name, p, f"https://pubmed.ncbi.nlm.nih.gov/{p}/", cite[p]["year"], cite[p]["title"],
                              jd[d].get(p, ("의정원 목록 없음",))[0], "", ""))
        log(f"{name}: 소개논문 {len(profs)} · 인용 {len(C)} · 의정원 확인 {len(conf)} → 키워드 {len(conf & k)} / 인용 {len(conf & C)} / 합 {len(conf & (k | C))} · 인용에만 {len(only)}")
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    hd, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3864")

    def sheet(title, header, data, widths):
        ws = wb.active if wb.active.title == "Sheet" else wb.create_sheet()
        ws.title = title
        ws.append(header)
        for c in ws[1]:
            c.font, c.fill = hd, fill
        for r in data:
            ws.append(list(r))
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[chr(64 + i)].width = w
        ws.freeze_panes = "A2"

    sheet("요약", ["데이터", "제공", "비교 기간", "소개논문", "인용 논문", "키워드 검색", "의정원 확인", "키워드로 찾음", "재현율(키워드)",
                 "인용으로 찾음", "재현율(인용)", "둘 중 하나로 찾음", "재현율(합)", "키워드∩인용", "인용에만 (키워드·의정원 없음)", "그중 의정원 제외·보류"],
          rows, [26, 8, 11, 9, 9, 10, 10, 12, 12, 12, 12, 14, 11, 11, 18, 16])
    sheet("소개논문", ["데이터", "PMID", "연도", "학술지", "제목 (맞는 소개 논문인지 확인)"], prof_rows, [26, 11, 6, 20, 110])
    sheet("인용에만(표본)", ["데이터", "PMID", "PubMed", "연도", "제목", "의정원 판정", "판정(확인/제외/보류)", "근거"], only_rows, [26, 11, 36, 6, 100, 14, 18, 40])
    f = OUT / f"인용시범_{date.today():%y%m%d}.xlsx"
    wb.save(f)
    log(f"보고서: {f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

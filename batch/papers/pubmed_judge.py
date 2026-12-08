"""논문 × 데이터 '실제 사용' 자동 판정 실행 (2026-11-17) — 규칙은 batch.papers.judge_rules

실행 (hdp-proto 폴더, 인터넷 불필요 · batch.papers.pubmed_match --set v2c 를 먼저 돌린 뒤):
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_judge            (기본: v2c 결과)
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_judge --set v2b

  1) 검증: 의정원이 이미 판정한 논문(확인·제외·보류)에 같은 규칙을 돌려, 의정원 판정과 얼마나 맞는지 잰다
  2) 적용: 우리 검색 결과(공공 데이터 검색식)의 논문 × 검색식 쌍을 확인 / 제외 / 검토 로 나눈다

결과: data/papers_work/pubmed_match/<set>/판정_<set>_YYMMDD.xlsx  (요약 · 의정원검증 · 검증_어긋남 · 우리판정 · 검토목록)
"""
import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import date

import psycopg
from psycopg.rows import dict_row

from backend.core import config
from batch.papers import pubmed_match as T
from batch.papers.judge_rules import judge
from batch.papers.pubmed_query_rules import S


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="v2c", choices=["v2", "v2b", "v2c"])
    a = ap.parse_args()
    prox, strict = a.set in ("v2b", "v2c"), a.set == "v2c"
    _, rule_log = T.build_v2(prox=prox, strict=strict)            # 건수는 저장된 것 사용 (새 조회 없음)
    generic = frozenset(r["term"].lower() for r in rule_log if r["kind"] in ("이름", "이름(파생)") and "한국 조건" in r["decision"])
    T.log(f"규칙 ②에서 '한국 조건 필요' 판정을 받은 이름 {len(generic)}개 → 판정 때 한국 언급이 있어야 이름으로 인정")
    conn = psycopg.connect(config.portal_dsn(), row_factory=dict_row)
    off2code = {}
    for d in S:
        for o in d["offs"]:
            off2code.setdefault(o, d["code"])
    # 1) 의정원 판정으로 검증
    best = {}
    for r in conn.execute("""SELECT o.pvsn_cd offering_cd, p.src_idntf_no pmid, dp.jgmt_cd v, coalesce(p.ttl,'') t, coalesce(p.abst_cn,'') ab
                             FROM hdp.rsch_datst_ltrt dp JOIN hdp.rsch_ltrt p USING (ltrt_sn) JOIN hdp.mtdt_pvsn o USING (datst_sn)
                             WHERE p.src_cd = 'PUBMED' AND dp.jgmt_mnbd_cd = '의정원'"""):     # 12/4 v0.3 테이블
        code = off2code.get(r["offering_cd"])
        if code and ((code, r["pmid"]) not in best or r["v"] == "확인"):
            best[(code, r["pmid"])] = r
    conf, bad = Counter(), []
    for (code, pmid), r in best.items():
        j, why, ev = judge(code, r["t"], r["ab"], generic)
        conf[(r["v"], j)] += 1
        if (r["v"] == "확인" and j == "제외") or (r["v"] == "제외" and j == "확인"):
            bad.append((r["v"], j, code, pmid, why, r["t"], ev))
    # 2) 우리 결과에 적용
    out = T.OUT / a.set
    arts = json.loads((T.CACHE / "articles.json").read_text(encoding="utf-8"))
    kd_pairs = {k for k in best}
    # 구분: 의정원 영역(같은 기간) / 의정원 영역(의정원 수집 기간 밖) / 보류 영역(의정원이 연결하지 않은 데이터)
    kd = T.kd_queries(conn)
    kd_ds = set().union(*[k["ds"] for k in kd])
    ds_from = defaultdict(lambda: T.YEAR_FROM)
    for k in kd:
        if "2025:2026[dp]" in k["term"]:
            for d in k["ds"]:
                ds_from[d] = 2025
    off2ds = {r["offering_cd"]: r["dataset_id"] for r in conn.execute("SELECT pvsn_cd offering_cd, datst_sn dataset_id FROM hdp.mtdt_pvsn")}
    offs_of = defaultdict(set)
    with open(out / "ours.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            offs_of[(r["query_cd"], r["pmid"])].add(r["offering_cd"])
    codes = {d["code"] for d in S}
    rows = []
    for k, offs in offs_of.items():
        if k[0] not in codes:
            continue
        ar = arts.get(k[1], {})
        y = int(ar.get("year") or 0) or T.YEAR_TO
        dss = {off2ds[o] for o in offs if o in off2ds}
        in_kd = [d for d in dss if d in kd_ds]
        area = ("의정원 영역 · 같은 기간" if any(y >= ds_from[d] for d in in_kd) else "의정원 영역 · 의정원 수집 기간 밖") if in_kd else "보류 영역"
        j, why, ev = judge(k[0], ar.get("title", ""), ar.get("abstract", ""), generic)
        ev_kd = best.get(k, {}).get("v", "") if k in kd_pairs else ""
        rows.append((k[0], k[1], ar.get("year", ""), area, j, why, ev_kd or "의정원 목록 없음", ar.get("title", ""), ev))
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

    summ = [("[검증] 의정원 판정 vs 자동 판정 (논문 × 검색식)", "", "", "", "")]
    for v in ("확인", "제외", "보류"):
        tot = sum(n for (x, _), n in conf.items() if x == v)
        summ.append((f"의정원 '{v}' {tot}건 →", *[f"{conf[(v, j)]} ({conf[(v, j)] / max(tot, 1):.0%})" for j in ("확인", "제외", "검토")], ""))
    auto_ok = sum(conf[(v, "확인")] for v in ("확인", "제외", "보류"))
    summ.append(("자동 '확인' 중 의정원도 '확인' (정밀도)", f"{conf[('확인', '확인')] / max(auto_ok, 1):.1%}", "", "", ""))
    summ += [("", "", "", "", ""), ("[적용] 우리 검색 결과 (논문 × 검색식, 공공 데이터 검색식만)", "확인", "제외", "검토", "합계")]
    for area in ("의정원 영역 · 같은 기간", "의정원 영역 · 의정원 수집 기간 밖", "보류 영역"):
        for lab, cond in (("", lambda r: True), ("   └ 그중 의정원 목록에 없는 논문 (우리만)", lambda r: r[6] == "의정원 목록 없음")):
            c = Counter(r[4] for r in rows if r[3] == area and cond(r))
            if lab and area != "의정원 영역 · 같은 기간":
                continue
            summ.append((lab or area, c["확인"], c["제외"], c["검토"], sum(c.values())))
    c = Counter(r[4] for r in rows)
    summ.append(("전체", c["확인"], c["제외"], c["검토"], len(rows)))
    sheet("요약", ["항목", "확인", "제외", "검토", "비고"], summ, [44, 16, 16, 16, 12])
    by = defaultdict(Counter)
    for r in rows:
        by[r[0]][r[4]] += 1
    sheet("검색식별", ["검색식", "확인", "제외", "검토", "합계"], sorted(((c, n["확인"], n["제외"], n["검토"], sum(n.values())) for c, n in by.items()),
                                                         key=lambda x: -x[4]), [16, 10, 10, 10, 10])
    sheet("검증_어긋남", ["의정원", "자동", "검색식", "PMID", "자동 판정 사유", "제목", "근거 문장"], bad, [8, 8, 14, 11, 30, 80, 100])
    H = ["검색식", "PMID", "연도", "구분", "자동 판정", "사유", "의정원 판정", "제목", "근거 문장"]
    W = [14, 11, 6, 26, 9, 34, 14, 80, 100]
    sheet("우리판정", H, rows, W)
    sheet("검토목록", H, [r for r in rows if r[4] == "검토"], W)
    f = out / f"판정_{a.set}_{date.today():%y%m%d}.xlsx"
    wb.save(f)
    for r in summ:
        T.log("  " + " | ".join(str(x) for x in r if x != ""))
    T.log(f"보고서: {f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""규칙 판정에서 '검토'로 남은 논문을 AI 로 판정 — 시범 (2026-11-17)

실행 (hdp-proto 폴더, 인터넷 필요 · batch.papers.pubmed_judge 를 먼저 돌린 뒤):
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_ai_judge                 기본: 검증 215건 + 미판정 100건
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_ai_judge --check 50 --new 30   (적게 먼저 돌려 보기)
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_ai_judge --all         '검토' 전체 판정 (50건마다 중간 저장 · 다시 실행하면 이어서)
                                                              → AI판정_전체_YYMMDD.xlsx

  * AI: 포털의 업무 모델 'paper-review' (관리자 > AI 모델 관리에 등록된 연결 순서 그대로 · 호출 기록은 tb_ai_call_log)
  * 보내는 내용: 데이터셋 이름·기관·설명 + 논문 제목·초록 (모두 공개 정보). 판정만 받고 DB 판정 칸은 바꾸지 않음
  * 검증: '검토'로 남은 논문 중 의정원이 이미 판정한 것 — 의정원 제외·보류 전부 + 의정원 확인 무작위 → AI 판정과 비교
  * 적용 시범: '검토'로 남은 우리만 찾은 논문(의정원 영역 · 같은 기간) 무작위 — 검색식별로 고르게

결과: data/papers_work/pubmed_match/v2c/AI판정_시범_YYMMDD.xlsx  (요약 · 검증 · 적용)
"""
import argparse
import os
import json
import random
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import date

import psycopg
from psycopg.rows import dict_row

from backend.services.ai_gateway import AIError, chain_endpoints, check_endpoint, generate, get_model
from backend.core import config
from batch.papers import pubmed_match as T
from batch.papers.pubmed_query_rules import S

SYSTEM = """보건의료 논문 검수자. 질문은 하나: '이 논문이 [데이터]의 원자료를 분석 자료로 실제로 썼는가'.
- [데이터]에 여러 제공(연도판·하위 DB·신청 창구)이 나열되면 같은 데이터 계열이다. 그중 어느 것이든 원자료를 분석에 썼으면 '확인'.
- 논문은 데이터를 공식 이름 대신 약어·영문 표기·운영 기관이나 조사·등록체계 이름으로 부르기도 한다. [논문에서 쓰이는 이름]과 기관 설명을 참고하라.
- 초록에 그 데이터(또는 그 데이터를 만드는 기관·조사·등록체계)의 자료를 분석했다는 근거가 있으면 '확인'.
- 통계·연보·선행연구·공개 요약통계(GWAS summary statistics 등)를 인용만 했거나, 다른 자료(단일 병원 의무기록·외국 자료·다른 국가 DB)만 썼으면 '제외'.
- 데이터 자체를 소개하는 논문(data profile·cohort profile·조사 설계·운영 계획·체계 구축)과 리뷰는 분석 연구가 아니므로 '제외'.
- 약어가 전혀 다른 뜻(다른 학회·기관·알고리즘 이름 등)으로 쓰였으면 '제외'.
- 초록만으로 판단할 수 없으면 '보류'.
reason 에는 판단 근거가 된 초록 구절을 영어 원문 그대로 짧게 인용하고 한국어로 한 줄 설명.
JSON만 출력: {"verdict": "확인|제외|보류", "reason": "..."}"""


def write_all(rows, res, out):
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
        for x in data:
            ws.append(list(x))
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[chr(64 + i)].width = w
        ws.freeze_panes = "A2"

    get = lambda r: res.get((r[0], str(r[1])), ("미판정", "", ""))  # noqa: E731
    summ = [("[구분별] 규칙 '검토' → AI 판정", "AI 확인", "AI 제외", "AI 보류", "오류·미판정", "합계")]
    for area in ("의정원 영역 · 같은 기간", "의정원 영역 · 의정원 수집 기간 밖", "보류 영역"):
        c = Counter(get(r)[0] for r in rows if r[3] == area)
        summ.append((area, c["확인"], c["제외"], c["보류"], c["오류"] + c["미판정"], sum(c.values())))
    c = Counter(get(r)[0] for r in rows)
    summ.append(("전체", c["확인"], c["제외"], c["보류"], c["오류"] + c["미판정"], len(rows)))
    conf = Counter((r[6], get(r)[0]) for r in rows if r[6] in ("확인", "제외", "보류"))
    summ += [("", "", "", "", "", ""), ("[검증] 의정원이 판정한 논문", "AI 확인", "AI 제외", "AI 보류", "오류·미판정", "합계")]
    for v in ("확인", "제외", "보류"):
        tot = sum(n for (x, _), n in conf.items() if x == v)
        if tot:
            summ.append((f"의정원 '{v}'", conf[(v, "확인")], conf[(v, "제외")], conf[(v, "보류")], conf[(v, "오류")] + conf[(v, "미판정")], tot))
    sheet("요약", ["항목", "AI 확인", "AI 제외", "AI 보류", "오류·미판정", "합계"], summ, [40, 12, 12, 12, 14, 10])
    bq = defaultdict(Counter)
    for r in rows:
        bq[r[0]][get(r)[0]] += 1
    sheet("검색식별", ["검색식", "AI 확인", "AI 제외", "AI 보류", "오류·미판정", "합계"],
          sorted(((k, v["확인"], v["제외"], v["보류"], v["오류"] + v["미판정"], sum(v.values())) for k, v in bq.items()), key=lambda x: -x[5]),
          [16, 10, 10, 10, 12, 10])
    sheet("전체", ["검색식", "PMID", "PubMed", "구분", "의정원 판정", "규칙 사유", "AI 판정", "AI 근거", "모델", "제목"],
          [(r[0], r[1], f"https://pubmed.ncbi.nlm.nih.gov/{r[1]}/", r[3], r[6], r[5], get(r)[0], get(r)[1], str(get(r)[2]).split("/")[-1], r[7])
           for r in rows], [14, 11, 36, 26, 12, 30, 9, 80, 22, 70])
    f = out / f"AI판정_전체_{date.today():%y%m%d}.xlsx"
    wb.save(f)
    for x in summ:
        T.log("  " + " | ".join(str(y) for y in x if y != ""))
    T.log(f"보고서: {f}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="v2c")
    ap.add_argument("--check", type=int, default=100, help="검증: 의정원 '확인' 중 무작위 건수 (의정원 제외·보류는 전부)")
    ap.add_argument("--new", type=int, default=100, help="적용 시범: 우리만 찾은 '검토' 논문 무작위 건수")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--all", action="store_true", help="'검토' 전체를 판정 (중간 저장 · 이어서 실행)")
    ap.add_argument("--redo", action="store_true", help="--all 과 함께: 이미 판정한 것도 처음부터 다시 (예전 결과는 ai_judge_<set>_이전_YYMMDD.json 으로 보관, 12/4)")
    ap.add_argument("--timeout", type=float, default=180, help="AI 호출 1건 최대 대기(초). 기본 180")
    ap.add_argument("--max-tokens", type=int, default=4000,
                    help="AI 답변 최대 길이(토큰). 추론형 모델은 '생각'에도 토큰을 쓰므로 업무 모델 기본값(700)보다 크게. 기본 4000")
    a = ap.parse_args()
    out = T.OUT / a.set
    src = sorted(out.glob(f"판정_{a.set}_*.xlsx"))[-1]
    from openpyxl import Workbook, load_workbook
    rows = list(load_workbook(src, read_only=True)["검토목록"].iter_rows(values_only=True))[1:]
    T.log(f"규칙 판정 결과: {src.name} · 검토 {len(rows):,}건")
    rnd = random.Random(20261117)
    same = [r for r in rows if r[3] == "의정원 영역 · 같은 기간"]
    chk = [r for r in same if r[6] in ("제외", "보류")]
    ok = [r for r in same if r[6] == "확인"]
    chk += rnd.sample(ok, min(a.check, len(ok)))
    mine = [r for r in same if r[6] == "의정원 목록 없음"]
    by = defaultdict(list)
    for r in mine:
        by[r[0]].append(r)
    new, i = [], 0
    while len(new) < min(a.new, len(mine)):                 # 검색식별로 돌아가며 하나씩 → 고르게
        for k in sorted(by):
            if by[k] and len(new) < a.new:
                new.append(by[k].pop(rnd.randrange(len(by[k]))))
        i += 1
    if a.all:
        chk, new = [], []
    T.log(f"검증 {len(chk)}건 (의정원 제외·보류 {len(chk) - min(a.check, len(ok))} + 확인 {min(a.check, len(ok))}) · 적용 시범 {len(new)}건")

    config.AI_TIMEOUT = 30                     # 연결 점검은 짧은 질문이라 30초면 충분
    conn = psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True)
    # 연결 점검: 'paper-review' 모델의 연결 순서대로 짧은 질문 1회씩
    T.log("AI 연결 점검 (업무 모델 paper-review) …")
    m = get_model(conn, "paper-review")
    alive = set()
    for ep in chain_endpoints(conn, m):
        if ep["kind"] != "chat":
            continue
        if ep["status"] != "사용":
            T.log(f"  - {ep['endpoint_id']}: 연결 중지 상태 (건너뜀)")
            continue
        r = check_endpoint(conn, ep["endpoint_id"])
        ok_, msg = (r.get("ok"), r.get("msg") or r.get("message")) if isinstance(r, dict) else (r[0], r[1])
        T.log(f"  - {ep['endpoint_id']}: {'정상' if ok_ else '실패'} · {str(msg)[:120]}")
        if ok_:
            alive.add(ep["endpoint_id"])
    if not alive:
        T.log("사용할 수 있는 AI 연결이 없습니다. .env 의 API 키와 관리자 > AI 모델 관리의 연결 상태를 확인하세요.")
        return 1
    config.AI_TIMEOUT = a.timeout
    # 이번 실행에서는 점검을 통과한 연결만 쓴다 (실패하는 연결에서 매번 대기 시간을 버리지 않도록)
    import backend.services.ai_gateway as G
    _orig = G.chain_endpoints
    G.chain_endpoints = lambda c, mm: [e for e in _orig(c, mm) if e["endpoint_id"] in alive]
    T.log(f"  → 이번 실행에 쓸 연결: {', '.join(sorted(alive))}")
    arts = json.loads((T.CACHE / "articles.json").read_text(encoding="utf-8"))
    db_ab = {r["k"]: (r["t"], r["ab"]) for r in conn.execute(
        "SELECT src_idntf_no k, coalesce(ttl,'') t, coalesce(abst_cn,'') ab FROM hdp.rsch_ltrt WHERE src_cd='PUBMED'")}   # 12/4 v0.3 테이블
    # 데이터 설명: 검색식에 묶인 제공 전체(연도판은 하나로) + 메타데이터의 키워드·설명 + 검색식 규칙의 공식 이름·약어
    import re as _re
    doc = {}
    for d in S:
        rs = conn.execute("""SELECT pvsn_cd offering_cd, ttl title, inst_nm org_nm, expln_cn description_txt, kywd_list keywords FROM hdp.srch_doc WHERE pvsn_cd = ANY(%s)
                             ORDER BY array_position(%s::text[], pvsn_cd)""", (d["offs"], d["offs"])).fetchall()
        seen, lines = set(), []
        for r in rs:
            base = _re.sub(r"\s*\((?:\d{4}(?:~\d{4})?)\)\s*$", "", r["title"] or "").strip()
            if base in seen:
                continue
            seen.add(base)
            kw = ", ".join((r["keywords"] or [])[:6])
            lines.append(f"- {base} ({r['org_nm']}){' · 키워드: ' + kw if kw else ''}\n  {(r['description_txt'] or '')[:220]}")
            if len(lines) >= 6:
                break
        names = ", ".join(d["names"] + d["acr"])
        doc[d["code"]] = ("\n".join(lines) or d["code"]) + (f"\n[논문에서 쓰이는 이름] {names}" if names else "")
    local = threading.local()

    def call(r):
        if not hasattr(local, "c"):
            local.c = psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True)
        code, pmid = r[0], str(r[1])
        t, ab = db_ab.get(pmid) or (arts.get(pmid, {}).get("title", ""), arts.get(pmid, {}).get("abstract", ""))
        user = f"[데이터]\n{doc[code]}\n\n[논문] PMID {pmid}\n제목: {t}\n초록: {ab[:3500]}"
        for i in range(3):
            try:
                j, meta = generate(local.c, "paper-review", SYSTEM, user, want_json=True, ref_type="pubmed_trial", ref_id=None,
                                   params={"max_tokens": a.max_tokens})
                v = str(j.get("verdict") or "").strip()
                return r, (v if v in ("확인", "제외", "보류") else "보류"), (j.get("reason") or "")[:500], meta["model_name"]
            except AIError as e:
                err = str(e)
                time.sleep(5 + 10 * i)
        return r, "오류", err[:300], ""

    res = {}
    todo = chk + new
    ck = T.CACHE / f"ai_judge_{a.set}.json"
    if a.all:
        with psycopg.connect(config.portal_dsn()) as _c:
            saved = T.ai_cache(_c, a.set)         # 파일이 없으면 DB 의 AI 판정으로 복원 — 이미 판정한 것은 다시 안 부름 (12/4)
        if a.redo:                                # 처음부터 다시: 예전 결과는 따로 보관 (같은 날 다시 돌리면 덮지 않음)
            bk = T.CACHE / f"ai_judge_{a.set}_이전_{date.today():%y%m%d}.json"
            if not bk.exists():
                bk.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
            if not (T.CACHE / f".redo_{a.set}_{date.today():%y%m%d}").exists():
                saved = {}
                ck.write_text("{}", encoding="utf-8")
                (T.CACHE / f".redo_{a.set}_{date.today():%y%m%d}").write_text("", encoding="utf-8")
            T.log(f"다시 판정: 예전 결과 {bk.name} 보관 — 오늘 이미 시작했으면 이어서 함")
        res = {tuple(k.split("|", 1)): tuple(v) for k, v in saved.items()}
        todo = [r for r in rows if (r[0], str(r[1])) not in res or res[(r[0], str(r[1]))][0] == "오류"]
        T.log(f"전체 판정: 검토 {len(rows):,}건 중 이미 판정 {len(rows) - len(todo):,}건 · 이번에 {len(todo):,}건 (예상 {len(todo) * 3.5 / 60:.0f}분 안팎)")

    def save_ck():
        if a.all:
            ck.write_text(json.dumps({f"{k[0]}|{k[1]}": list(v) for k, v in res.items()}, ensure_ascii=False), encoding="utf-8")
    t0 = time.time()
    # 진행 표시 + Ctrl+C 로 바로 멈출 수 있게 (Windows 에서는 결과를 하염없이 기다리는 동안 Ctrl+C 가 먹지 않으므로 1초마다 깨어남)
    ex = ThreadPoolExecutor(a.workers)
    pending = {ex.submit(call, r) for r in todo}
    n = 0
    try:
        while pending:
            done, pending = wait(pending, timeout=1, return_when=FIRST_COMPLETED)
            for fu in done:
                r, v, why, model = fu.result()
                res[(r[0], str(r[1]))] = (v, why, model)
                n += 1
                if n % 50 == 0:
                    save_ck()
                if n <= 5 or n % 10 == 0 or n == len(todo) or v == "오류":
                    T.log(f"  {n}/{len(todo)} ({time.time() - t0:.0f}초) {r[0]} {r[1]} → {v}" + (f" · {why[:120]}" if v == "오류" else f" · {model.split('/')[-1]}"))
    except KeyboardInterrupt:
        T.log("Ctrl+C — 중단합니다 (보고서는 만들지 않음)")
        os._exit(1)
    ex.shutdown(wait=False)
    save_ck()
    if a.all:
        return write_all(rows, res, out)
    wb = Workbook()
    from openpyxl.styles import Font, PatternFill
    hd, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3864")

    def sheet(title, header, data, widths):
        ws = wb.active if wb.active.title == "Sheet" else wb.create_sheet()
        ws.title = title
        ws.append(header)
        for c in ws[1]:
            c.font, c.fill = hd, fill
        for x in data:
            ws.append(list(x))
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[chr(64 + i)].width = w
        ws.freeze_panes = "A2"

    conf = Counter((r[6], res[(r[0], str(r[1]))][0]) for r in chk)
    summ = [("[검증] 의정원 판정 vs AI 판정 ('검토'로 남은 논문)", "AI 확인", "AI 제외", "AI 보류", "오류")]
    for v in ("확인", "제외", "보류"):
        tot = sum(n for (x, _), n in conf.items() if x == v)
        if tot:
            summ.append((f"의정원 '{v}' {tot}건 →", *[f"{conf[(v, j)]} ({conf[(v, j)] / tot:.0%})" for j in ("확인", "제외", "보류", "오류")]))
    c2 = Counter(res[(r[0], str(r[1]))][0] for r in new)
    summ += [("", "", "", "", ""), ("[적용 시범] 우리만 찾은 '검토' 논문", "AI 확인", "AI 제외", "AI 보류", "오류"),
             (f"{len(new)}건", c2["확인"], c2["제외"], c2["보류"], c2["오류"])]
    bq = defaultdict(Counter)
    for r in new:
        bq[r[0]][res[(r[0], str(r[1]))][0]] += 1
    for k in sorted(bq):
        summ.append((f"   {k}", bq[k]["확인"], bq[k]["제외"], bq[k]["보류"], bq[k]["오류"]))
    sheet("요약", ["항목", "AI 확인", "AI 제외", "AI 보류", "오류"], summ, [46, 14, 14, 14, 10])
    H = ["검색식", "PMID", "PubMed", "의정원 판정", "규칙 사유", "AI 판정", "AI 근거", "모델", "제목", "사람 판정(확인/제외/보류)"]
    W = [14, 11, 36, 12, 34, 9, 80, 22, 70, 18]
    mk = lambda r: (r[0], r[1], f"https://pubmed.ncbi.nlm.nih.gov/{r[1]}/", r[6], r[5], *res[(r[0], str(r[1]))][:2],  # noqa: E731
                    res[(r[0], str(r[1]))][2].split("/")[-1], r[7], "")
    sheet("검증", H, [mk(r) for r in chk], W)
    sheet("적용", H, [mk(r) for r in new], W)
    f = out / f"AI판정_시범_{date.today():%y%m%d}.xlsx"
    wb.save(f)
    for x in summ:
        T.log("  " + " | ".join(str(y) for y in x if y != ""))
    T.log(f"보고서: {f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

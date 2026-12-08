"""KCI 후보 중 규칙이 '검토'로 남긴 연결을 AI 로 판정 (11/19) — PubMed 때(batch.papers.pubmed_ai_judge)와 같은 질문 · 같은 AI 업무 모델

실행 (hdp-proto 폴더, 인터넷 필요 · batch.papers.kci_judge --apply 뒤):
  .\\.venv\\Scripts\\python -m batch.papers.kci_ai_judge --limit 30     먼저 30건만 판정해 보기 (DB 그대로, 결과 엑셀만)
  .\\.venv\\Scripts\\python -m batch.papers.kci_ai_judge                '검토' 전체 판정 (50건마다 중간 저장 · 멈췄다 다시 실행하면 이어서) — DB 그대로
  .\\.venv\\Scripts\\python -m batch.papers.kci_ai_judge --apply        저장된 AI 판정을 rsch.dataset_document 에 기록 (AI 를 다시 부르지 않음)

  * 대상: 메모 'KCI 검색식 k1 후보' · 판정 '미검수' · 사유가 '규칙 검토: …' 인 연결 (병원 단독 데이터 · 이미 판정된 것은 제외)
  * 같은 논문이 같은 검색식으로 여러 제공(연도판 · 세부 DB)에 연결돼 있으면 AI 는 한 번만 부르고 결과를 모두에 씀
  * AI: 업무 모델 'paper-review' (관리자 > AI 모델 관리의 연결 순서 그대로 · 호출 기록은 ai.call_log)
  * 보내는 내용: 데이터 이름 · 기관 · 설명 + 논문 제목 · 초록(국문 · 영문) — 모두 공개 정보
  * 기록: 확인 · 제외 · 보류 → 판정 주체 'AI' · 사유 '규칙 검토 → AI 판정' · 근거 · 모델 이름 (승인은 비워 둠)
결과: data/papers_work/kci_query/KCI_AI판정_k1.xlsx (요약 · 검색식별 · 전체)
"""
import argparse
import json
import os
import random
import re
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from backend.core import config
from batch.papers import kci_query_rules as SP
from batch.papers.kci_judge import MEMO, ko_names
from batch.papers.pubmed_query_rules import S

OUT = config.ROOT / "data" / "papers_work" / "kci_query"
CACHE = OUT / f"ai_judge_{SP.SET_CD}.json"

SYSTEM = """보건의료 논문 검수자. 질문은 하나: '이 논문이 [데이터]의 원자료를 분석 자료로 실제로 썼는가'.
- 논문은 국내 학술지(KCI) 논문이며 국문 · 영문 제목과 초록이 함께 주어진다. 둘 중 어느 쪽 근거든 쓴다.
- [데이터]에 여러 제공(연도판 · 하위 DB · 신청 창구)이 나열되면 같은 데이터 계열이다. 그중 어느 것이든 원자료를 분석에 썼으면 '확인'.
- 논문은 데이터를 공식 이름 대신 약어 · 영문 표기 · 운영 기관이나 조사 · 등록체계 이름으로 부르기도 한다. [논문에서 쓰이는 이름]과 기관 설명을 참고하라.
- 초록에 그 데이터(또는 그 데이터를 만드는 기관 · 조사 · 등록체계)의 자료를 분석했다는 근거가 있으면 '확인'.
- 통계 · 연보 · 선행연구 · 공개 요약통계를 인용만 했거나, 다른 자료(단일 병원 의무기록 · 자체 설문 · 외국 자료 · 다른 국가 DB)만 썼으면 '제외'.
- 데이터 자체를 소개하는 논문(데이터 소개 · 조사 설계 · 운영 계획 · 체계 구축)과 리뷰 · 정책 제언 · 법률 논문은 분석 연구가 아니므로 '제외'.
- 약어가 전혀 다른 뜻으로 쓰였으면 '제외'.
- 초록만으로 판단할 수 없으면 '보류'.
reason 에는 판단 근거가 된 초록 구절을 원문 그대로 짧게 인용하고 한국어로 한 줄 설명.
JSON만 출력: {"verdict": "확인|제외|보류", "reason": "..."}"""


def describe(conn, code, offs):
    rs = conn.execute("""SELECT pvsn_cd offering_cd, ttl title, inst_nm org_nm, expln_cn description_txt, kywd_list keywords FROM hdp.srch_doc WHERE pvsn_cd = ANY(%s)
                         ORDER BY array_position(%s::text[], pvsn_cd)""", (offs, offs)).fetchall()
    seen, lines = set(), []
    for r in rs:
        base = re.sub(r"\s*\((?:\d{4}(?:~\d{4})?)\)\s*$", "", r["title"] or "").strip()
        if base in seen:
            continue
        seen.add(base)
        kw = ", ".join((r["keywords"] or [])[:6])
        lines.append(f"- {base} ({r['org_nm']}){' · 키워드: ' + kw if kw else ''}\n  {(r['description_txt'] or '')[:220]}")
        if len(lines) >= 6:
            break
    d = next((x for x in S if x["code"] == code), {"names": [], "acr": []})
    kn = ko_names(code)
    names = list(dict.fromkeys(d["names"] + d["acr"] + (kn[0] if kn else [])))
    return ("\n".join(lines) or code) + (f"\n[논문에서 쓰이는 이름] {', '.join(names)}" if names else "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="이번에 판정할 최대 건수 (시범용). 0 = 전체")
    ap.add_argument("--apply", action="store_true", help="저장된 AI 판정을 DB에 기록 (AI 호출 없음)")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--timeout", type=float, default=180)
    ap.add_argument("--max-tokens", type=int, default=4000)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    conn = psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True)
    links = conn.execute("""SELECT dd.datst_sn dataset_id, dd.ltrt_sn document_id, sq.srch_cnd_cd query_cd, sq.rul_inpt_cn spec_json, dd.jgmt_rsn_cn judge_reason_txt, d.ttl title, d.eng_ttl title_en, d.src_idntf_no source_key, d.src_cd source_cd,
                                   a.title k_title, a.title_en k_title_en, a.abstract k_abs, a.abstract_en k_abs_en, d.abst_cn abstract_txt
                            FROM hdp.rsch_datst_ltrt dd JOIN hdp.rsch_srch_cnd sq USING (srch_cnd_sn) JOIN hdp.rsch_ltrt d USING (ltrt_sn)
                            LEFT JOIN kci.kci_article a ON a.article_id = coalesce(CASE WHEN d.src_cd = 'KCI' THEN d.src_idntf_no END,
                                 (SELECT substr(k, 5) FROM unnest(d.etc_src_idntf_no_list) k WHERE k LIKE 'KCI:%%' LIMIT 1))
                            WHERE dd.memo_cn = %s AND dd.jgmt_cd = '미검수' AND dd.jgmt_mnbd_cd IS NULL
                              AND dd.jgmt_rsn_cn LIKE '규칙 검토:%%'""", (MEMO,)).fetchall()
    pairs = defaultdict(list)                      # (검색식, 문서) → 연결들
    for r in links:
        pairs[(r["query_cd"], r["document_id"])].append(r)
    saved = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    res = {tuple(k.split("|")): tuple(v) for k, v in saved.items()}
    res = {(k[0], int(k[1])): v for k, v in res.items()}
    print(f"■ 대상 연결 {len(links):,}건 = (검색식 × 논문) {len(pairs):,}쌍 · 이미 AI 판정 {sum(1 for k in pairs if k in res and res[k][0] != '오류'):,}쌍")

    if a.apply:
        n = Counter()
        for k, rows in pairs.items():
            v = res.get(k)
            if not v or v[0] not in ("확인", "제외", "보류"):
                n["AI 판정 없음 (그대로 미검수)"] += len(rows); continue
            for r in rows:
                conn.execute("""UPDATE hdp.rsch_datst_ltrt SET jgmt_cd = %s, jgmt_mnbd_cd = 'AI', jgmt_rsn_cn = '규칙 검토 → AI 판정',
                                       bss_cn = %s, jgmt_mdl_nm = %s, jgmt_dt = now()
                                WHERE datst_sn = %s AND ltrt_sn = %s AND jgmt_cd = '미검수' AND jgmt_mnbd_cd IS NULL""",
                             (v[0], v[1] or None, (v[2] or "")[:100] or None, r["dataset_id"], r["document_id"]))
                n[f"AI {v[0]}"] += 1
        print("■ DB 기록 완료")
        for k, c in n.items():
            print(f"  {k}: {c:,}")
        return 0

    from backend.services.ai_gateway import AIError, chain_endpoints, check_endpoint, generate, get_model
    import backend.services.ai_gateway as G
    config.AI_TIMEOUT = 30
    print("■ AI 연결 점검 (업무 모델 paper-review)")
    m = get_model(conn, "paper-review")
    alive = set()
    for ep in chain_endpoints(conn, m):
        if ep["kind"] != "chat":
            continue
        if ep["status"] != "사용":
            print(f"  - {ep['endpoint_id']}: 연결 중지 상태 (건너뜀)"); continue
        r = check_endpoint(conn, ep["endpoint_id"])
        ok_, msg = (r.get("ok"), r.get("msg") or r.get("message")) if isinstance(r, dict) else (r[0], r[1])
        print(f"  - {ep['endpoint_id']}: {'정상' if ok_ else '실패'} · {str(msg)[:100]}")
        if ok_:
            alive.add(ep["endpoint_id"])
    if not alive:
        print("사용할 수 있는 AI 연결이 없습니다. .env 의 API 키와 관리자 > AI 모델 관리의 연결 상태를 확인하세요."); return 1
    config.AI_TIMEOUT = a.timeout
    _orig = G.chain_endpoints
    G.chain_endpoints = lambda c, mm: [e for e in _orig(c, mm) if e["endpoint_id"] in alive]

    desc = {}
    for (code, _), rows in pairs.items():
        if code not in desc:
            desc[code] = describe(conn, code, (rows[0]["spec_json"] or {}).get("offerings", []))
    todo = [k for k in pairs if k not in res or res[k][0] == "오류"]
    random.Random(19).shuffle(todo)                 # 시범(--limit)일 때 검색식이 고르게 섞이도록
    if a.limit:
        todo = todo[:a.limit]
    print(f"■ 이번에 판정 {len(todo):,}쌍 (예상 {len(todo) * 6 / a.workers / 60:.0f}분 안팎, 모델 응답 속도에 따라 다름)")
    local = threading.local()

    def call(k):
        if not hasattr(local, "c"):
            local.c = psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True)
        r = pairs[k][0]
        t_ko = r["k_title"] or r["title"] or ""
        t_en = r["k_title_en"] or r["title_en"] or ""
        ab_ko = (r["k_abs"] or r["abstract_txt"] or "")[:2500]
        ab_en = (r["k_abs_en"] or "")[:2500]
        user = (f"[데이터]\n{desc[k[0]]}\n\n[논문] KCI {r['source_key'] if r['source_cd'] == 'KCI' else ''}\n"
                f"제목: {t_ko}\n영문 제목: {t_en}\n초록: {ab_ko}\n영문 초록: {ab_en}")
        err = ""
        for i in range(3):
            try:
                j, meta = generate(local.c, "paper-review", SYSTEM, user, want_json=True, ref_type="kci_judge", ref_id=k[1],
                                   params={"max_tokens": a.max_tokens})
                v = str(j.get("verdict") or "").strip()
                return k, (v if v in ("확인", "제외", "보류") else "보류"), (j.get("reason") or "")[:500], meta["model_name"]
            except AIError as e:
                err = str(e)
                time.sleep(5 + 10 * i)
        return k, "오류", err[:300], ""

    def save():
        CACHE.write_text(json.dumps({f"{k[0]}|{k[1]}": list(v) for k, v in res.items()}, ensure_ascii=False), encoding="utf-8")

    t0, n = time.time(), 0
    ex = ThreadPoolExecutor(a.workers)
    pending = {ex.submit(call, k) for k in todo}
    try:
        while pending:
            done, pending = wait(pending, timeout=1, return_when=FIRST_COMPLETED)
            for fu in done:
                k, v, why, model = fu.result()
                res[k] = (v, why, model)
                n += 1
                if n % 50 == 0:
                    save()
                if n <= 5 or n % 25 == 0 or n == len(todo) or v == "오류":
                    print(f"  {n}/{len(todo)} ({time.time() - t0:.0f}초) {k[0]} → {v}" + (f" · {why[:120]}" if v == "오류" else f" · {model.split('/')[-1]}"),
                          flush=True)
    except KeyboardInterrupt:
        save()
        print("Ctrl+C — 여기까지 저장했습니다. 다시 실행하면 이어서 판정합니다."); os._exit(1)
    ex.shutdown(wait=False)
    save()
    report(pairs, res, desc)
    print("DB에 기록하려면:  .\\.venv\\Scripts\\python -m batch.papers.kci_ai_judge --apply")
    return 0


def report(pairs, res, desc):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    hd, fill = Font(name="맑은 고딕", bold=True), PatternFill("solid", fgColor="D9D9D9")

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
    got = {k: res[k] for k in pairs if k in res}
    c = Counter(v[0] for v in got.values())
    links = Counter()
    for k, v in got.items():
        links[v[0]] += len(pairs[k])
    sheet("요약", ["AI 판정", "검색식 × 논문", "연결 건수"],
          [(x, c[x], links[x]) for x in ("확인", "제외", "보류", "오류")] + [("아직 안 함", len(pairs) - len(got), sum(len(pairs[k]) for k in pairs if k not in got))],
          [14, 16, 12])
    bq = defaultdict(Counter)
    for k, v in got.items():
        bq[k[0]][v[0]] += 1
    sheet("검색식별", ["검색식", "확인", "제외", "보류", "오류", "합계"],
          sorted(((q, x["확인"], x["제외"], x["보류"], x["오류"], sum(x.values())) for q, x in bq.items()), key=lambda y: -y[5]), [16, 8, 8, 8, 8, 8])
    rows = []
    for k, v in got.items():
        r = pairs[k][0]
        rows.append((k[0], r["source_key"] if r["source_cd"] == "KCI" else "", v[0], v[1], r["judge_reason_txt"], (v[2] or "").split("/")[-1],
                     r["k_title"] or r["title"], ""))
    sheet("전체", ["검색식", "KCI 논문ID", "AI 판정", "AI 근거", "규칙 사유", "모델", "제목", "사람 판정(맞음/아님)"], rows, [14, 14, 8, 80, 40, 22, 60, 12])
    f = OUT / f"KCI_AI판정_{SP.SET_CD}.xlsx"
    wb.save(f)
    for x in ("확인", "제외", "보류", "오류"):
        print(f"  AI {x}: {c[x]:,}쌍 (연결 {links[x]:,}건)")
    print(f"■ 결과 엑셀: {f}")


if __name__ == "__main__":
    sys.exit(main())

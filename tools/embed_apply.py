"""의미검색 켜기 — gemini-embedding-2 로 검색 문서 벡터 저장 + 기준 점수 정하기 (11/23)

실행 (hdp-proto 폴더):
  .\\.venv\\Scripts\\python -m tools.embed_apply                        기준 점수 후보별 '더해지는 결과' 엑셀 (DB 그대로, API 호출 거의 없음)
  .\\.venv\\Scripts\\python -m tools.embed_apply --apply --min-sim 0.6  반영: 연결 등록 · 업무 모델 지정 · 기준 점수 저장 · 358건 벡터 저장

반영(--apply)하면
  1) AI 연결 'gemini:embedding-2' 등록 (3072차원, 키 = .env 의 LLM_API_KEY/GEMINI_API_KEY)
  2) 업무 모델 '검색 임베딩'의 연결을 이것으로 바꾸고, 호출 설정에 기준 점수 저장
       min_sim   : 키워드에 안 걸린 데이터셋을 결과에 더하는 최소 유사도
       sim_floor : 점수 가산 시작점 (min_sim - 0.15), sim_weight: 가산 비율 6
       max_extra : 키워드 결과에 더하는 의미검색 결과 최대 건수 (기본 10, 가까운 순)
  3) 검색 문서 358건 벡터 저장 — tools/embed_compare 때 받아 둔 벡터를 먼저 쓰고, 없는 것만 API (분당 한도면 기다렸다 이어서)
  4) 변경 이력(cmm.audit_log)에 남김
  검색 시험(키워드 점수)은 영향 없음. 화면 검색은 '키워드 결과 + 의미검색으로 더한 결과'가 됨. 되돌리려면 --off
  .\\.venv\\Scripts\\python -m tools.embed_apply --off                  의미검색 끄기 (벡터 지움 — 키워드 검색만)
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from common import config
from ai.meta_store import embed_doc_text
from tools.embed_compare import CACHE, QUERIES, h, keyword_top

EP = "gemini:embedding-2"
MODEL = "gemini-embedding-2"
DIMS = 3072
WHO = "의미검색 켜기"
OUT = Path(__file__).resolve().parent.parent / "data" / "ai"


def load_cache(kind):
    f = CACHE / f"{MODEL}_{kind}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def preview(conn):
    docs = conn.execute("""SELECT offering_id, offering_cd, title, org_nm, themes, keywords, period_txt, description_txt
                           FROM srch.search_doc ORDER BY offering_id""").fetchall()
    dc, qc = load_cache("passage"), load_cache("query")
    miss = [d for d in docs if h(embed_doc_text(d)) not in dc]
    if miss or any(h(q) not in qc for q, _ in QUERIES):
        print(f"! 비교 때 받아 둔 벡터가 모자랍니다 (문서 {len(miss)}건). 먼저: python -m tools.embed_compare --local none"); return 1
    th = [0.50, 0.55, 0.60, 0.65, 0.70]
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook(); ws = wb.active; ws.title = "기준 점수별 요약"
    ws.append(["검색어", "키워드 결과 수", "가장 가까운 유사도"] + [f"≥{t:.2f} 일 때 더해지는 수" for t in th])
    ws2 = wb.create_sheet("더해지는 결과")
    ws2.append(["검색어", "유사도", "데이터셋 (키워드 결과에 없던 것)", "기관", "맞는 결과? (O/X 직접 표시)"])
    allsims = []
    for q, _ in QUERIES:
        kw = set(keyword_top(conn, q)[0])
        qv = qc[h(q)]
        sims = sorted(((dot(qv, dc[h(embed_doc_text(d))]), d) for d in docs), key=lambda x: -x[0])
        allsims += [s for s, _ in sims]
        extra = [(s, d) for s, d in sims if d["offering_cd"] not in kw]
        ws.append([q, len(kw), round(sims[0][0], 3)] + [sum(1 for s, _ in extra if s >= t) for t in th])
        for s, d in extra[:12]:
            if s < th[0] - 0.05:
                break
            ws2.append([q, round(s, 3), d["title"], d["org_nm"], None])
        ws2.append([])
    allsims.sort()
    pct = lambda p: round(allsims[int(len(allsims) * p)], 3)
    ws.append([])
    ws.append(["전체 유사도 분포 (검색어 20 × 문서 358)", "", f"중앙 {pct(0.5)} · 상위 10% {pct(0.9)} · 상위 1% {pct(0.99)} · 최고 {allsims[-1]:.3f}"])
    ws.append(["읽는 법", "", "'더해지는 결과' 시트에서 유사도가 어디부터 엉뚱한 데이터셋이 나오는지 보고, 그 바로 위 값을 기준 점수로"])
    for w in (ws, ws2):
        for c in w[1]:
            c.font = Font(bold=True); c.fill = PatternFill("solid", fgColor="D9D9D9")
    ws.column_dimensions["A"].width = 30; ws.column_dimensions["C"].width = 20
    for col, wd in zip("ABCDE", [28, 9, 60, 28, 18]):
        ws2.column_dimensions[col].width = wd
    ws2.freeze_panes = "A2"
    OUT.mkdir(parents=True, exist_ok=True)
    f = OUT / f"의미검색_기준점수_{date.today():%y%m%d}.xlsx"
    wb.save(f)
    print(f"■ 유사도 분포: 중앙 {pct(0.5)} · 상위 10% {pct(0.9)} · 상위 1% {pct(0.99)} · 최고 {allsims[-1]:.3f}")
    print(f"■ 결과: {f}")
    print("  기준 점수를 정한 뒤:  python -m tools.embed_apply --apply --min-sim 값")
    return 0


def apply(conn, min_sim, max_extra=10):
    conn.autocommit = False
    if not conn.execute("SELECT 1 FROM ai.endpoint WHERE endpoint_cd = %s", (EP,)).fetchone():
        conn.execute("""INSERT INTO ai.endpoint (endpoint_cd, provider_cd, model_nm, kind_cd, status_cd, key_env_nm, dims, note_txt)
                        VALUES (%s, 'gemini', %s, 'embed', '사용', 'GEMINI_API_KEY', %s, %s)""",
                     (EP, MODEL, DIMS, f"검색 임베딩 ({date.today():%Y-%m-%d} 3개 모델 비교 후 지정). 바꾸면 전체 재임베딩 필요"))
        print(f"  - AI 연결 등록: {EP}")
    m = conn.execute("SELECT chain, params_json FROM ai.model WHERE model_cd = 'embedding'").fetchone()
    new_p = {**(m["params_json"] or {}), "min_sim": min_sim, "sim_floor": round(min_sim - 0.15, 3), "sim_weight": 6, "max_extra": max_extra}
    conn.execute("UPDATE ai.model SET chain = %s, params_json = %s, updated_at = now() WHERE model_cd = 'embedding'", ([EP], Jsonb(new_p)))
    conn.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_val, after_val, reason_txt, changed_by)
                    VALUES ('ai.model', 0, 'chain · params_json', '수정', %s, %s, %s, %s)""",
                 (Jsonb({"model": "embedding", "chain": m["chain"], "params": m["params_json"]}), Jsonb({"chain": [EP], "params": new_p}),
                  "검색 임베딩을 gemini-embedding-2 로 지정 (Gemini · Nemotron · BGE-M3 비교 결과 성능 동일, 서비스 인지도 고려)", WHO))
    print(f"  - 업무 모델 '검색 임베딩' → {EP} · 기준 점수 {min_sim} · 더하는 결과 최대 {max_extra}건")
    # 벡터: 받아 둔 것 먼저
    dc = load_cache("passage")
    docs = conn.execute("""SELECT offering_id, title, org_nm, themes, keywords, period_txt, description_txt FROM srch.search_doc
                           ORDER BY offering_id""").fetchall()
    conn.execute("UPDATE srch.search_doc SET embedding = NULL, embed_model_nm = NULL WHERE embed_model_nm IS DISTINCT FROM %s", (EP,))
    n = 0
    for d in docs:
        v = dc.get(h(embed_doc_text(d)))
        if v:
            conn.execute("UPDATE srch.search_doc SET embedding = %s, embed_model_nm = %s WHERE offering_id = %s", (v, EP, d["offering_id"]))
            n += 1
    conn.commit()
    print(f"  - 받아 둔 벡터로 저장: {n}건")
    conn.autocommit = True
    from ai.meta_store import embed_search_index
    left = embed_search_index(conn, only_missing=True)
    print(f"  - API로 새로 받아 저장: {left}건")
    t = conn.execute("SELECT count(*) n, count(embedding) e FROM srch.search_doc").fetchone()
    print(f"■ 완료: 검색 문서 {t['n']}건 중 벡터 {t['e']}건. 화면 검색에 바로 반영 (백엔드 재시작 불필요)")
    r = conn.execute("SELECT count(*) FILTER (WHERE is_pass) p, count(*) n FROM srch.eval_tests()").fetchone()
    print(f"  검색 시험(키워드 점수): {r['p']}/{r['n']} 통과 — 의미검색과 무관, 참고용")


def off(conn):
    m = conn.execute("SELECT chain, params_json FROM ai.model WHERE model_cd = 'embedding'").fetchone()
    n = conn.execute("UPDATE srch.search_doc SET embedding = NULL, embed_model_nm = NULL WHERE embedding IS NOT NULL").rowcount
    conn.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_val, after_val, reason_txt, changed_by)
                    VALUES ('srch.search_doc', 0, 'embedding', '삭제', %s, NULL, '의미검색 끄기', %s)""",
                 (Jsonb({"vectors": n, "chain": m["chain"] if m else None}), WHO))
    print(f"■ 의미검색 끔: 벡터 {n}건 지움 (키워드 검색만). 다시 켜려면 --apply")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--min-sim", type=float)
    ap.add_argument("--max-extra", type=int, default=10, help="키워드 결과에 더하는 의미검색 결과 최대 건수")
    ap.add_argument("--off", action="store_true")
    a = ap.parse_args()
    conn = psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True)
    if a.off:
        off(conn); return 0
    if a.apply:
        if a.min_sim is None:
            print("--min-sim 값을 넣어 주세요 (먼저 --apply 없이 돌려 기준 점수 엑셀 확인)"); return 1
        apply(conn, a.min_sim, a.max_extra); return 0
    return preview(conn)


if __name__ == "__main__":
    sys.exit(main())

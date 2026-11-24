"""AI 연결 점검 · 대체 모델 비교 · 정리 (11/19)

실행 (hdp-proto 폴더, 인터넷 필요):
  .\\.venv\\Scripts\\python -m tools.ai_endpoint_review                      점검 + 후보 모델 비교 (DB 그대로, 결과 엑셀만)
  .\\.venv\\Scripts\\python -m tools.ai_endpoint_review --try 모델ID,모델ID   후보를 직접 지정해 비교
  .\\.venv\\Scripts\\python -m tools.ai_endpoint_review --apply             종료된 연결(HTTP 410) 중지 + 연결 순서에서 빼기 + 논문 검수 답변 한도 4000
  .\\.venv\\Scripts\\python -m tools.ai_endpoint_review --apply --backup 모델ID   위 + 그 모델을 새 연결로 등록해 빠진 자리(예비)에 넣기

  1. 우리 연결 점검: 등록된 대화형 연결마다 짧은 질문 1회 — 정상 / 실패 / 종료(410, 공급사가 모델을 내림)
  2. NVIDIA 무료 목록(/v1/models)에서 대화형 후보를 골라, 논문 검수(paper-review) 실제 문제 12건으로 비교
       정답 대용: 같은 문제에 대한 지금 주력 모델(Nemotron 3.5 Super)의 판정 (KCI AI 판정 결과)
       보는 것: 응답 성공률 · JSON 형식 · 주력과 같은 판정 비율 · 평균 응답 시간
  3. --apply 는 변경 이력(cmm.audit_log)에 남김. 키는 .env 그대로 (NVIDIA_API_KEY)
결과: data/ai/AI_연결_점검_YYMMDD.xlsx
"""
import argparse
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from datetime import date
from pathlib import Path

import httpx
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from common import config

OUT = Path(__file__).resolve().parent.parent / "data" / "ai"
NV = "https://integrate.api.nvidia.com/v1"
PICK = ["glm", "gemma", "nemotron-3-ultra", "nemotron-3.5", "qwen", "deepseek", "llama-4", "mistral", "kimi", "gpt-oss"]
SKIP = ["embed", "rerank", "guard", "safety", "reward", "parse", "ocr", "retriever", "nemoretriever", "clip", "vila", "cosmos", "asr", "tts"]
WHO = "AI 연결 점검"


def nv_key():
    import os
    return (getattr(config, "NVIDIA_API_KEY", None) or os.getenv("NVIDIA_API_KEY", "") or "").strip()


def catalog():
    try:
        r = httpx.get(f"{NV}/models", headers={"Authorization": f"Bearer {nv_key()}"}, timeout=30)
        r.raise_for_status()
        return sorted(m["id"] for m in r.json().get("data", []))
    except Exception as e:  # noqa: BLE001
        print(f"  ! NVIDIA 목록을 받지 못함: {e}")
        return []


def samples(conn, n=12):
    """KCI AI 판정에서 주력 모델이 '확인'/'제외'로 답한 문제를 반반 뽑음"""
    from tools.kci_judge import MEMO
    rows = conn.execute("""SELECT DISTINCT ON (sq.query_cd, dd.document_id) sq.query_cd, dd.document_id, dd.verdict_cd, sq.spec_json,
                                  d.title, d.title_en, d.source_cd, d.source_key, d.abstract_txt,
                                  a.title k_title, a.title_en k_title_en, a.abstract k_abs, a.abstract_en k_abs_en
                           FROM rsch.dataset_document dd JOIN rsch.search_query sq USING (query_id) JOIN rsch.document d USING (document_id)
                           LEFT JOIN kci.kci_article a ON a.article_id = coalesce(CASE WHEN d.source_cd = 'KCI' THEN d.source_key END,
                                (SELECT substr(k, 5) FROM unnest(d.alt_keys) k WHERE k LIKE 'KCI:%%' LIMIT 1))
                           WHERE dd.memo_txt = %s AND dd.judged_by_cd = 'AI' AND dd.verdict_cd IN ('확인', '제외')""",
                        (MEMO,)).fetchall()
    rnd = random.Random(1119)
    pos = [r for r in rows if r["verdict_cd"] == "확인"]
    neg = [r for r in rows if r["verdict_cd"] == "제외"]
    return rnd.sample(pos, min(n // 2, len(pos))) + rnd.sample(neg, min(n - n // 2, len(neg)))


def user_msg(r, desc):
    ab_ko = (r["k_abs"] or r["abstract_txt"] or "")[:2500]
    return (f"[데이터]\n{desc}\n\n[논문] KCI {r['source_key'] if r['source_cd'] == 'KCI' else ''}\n"
            f"제목: {r['k_title'] or r['title'] or ''}\n영문 제목: {r['k_title_en'] or r['title_en'] or ''}\n"
            f"초록: {ab_ko}\n영문 초록: {(r['k_abs_en'] or '')[:2500]}")


SUPER, ULTRA, LIGHT, BOLT = "nv:nemotron-3.5-super-120b", "nv:nemotron-3-ultra-550b", "nv:nemotron-3.5-lightning-30b", "nv:nemotron-3.5-bolt-e4b"
G38, G35 = "gemini:3.8-flash", "gemini:3.5-flash-lite"


def reorder(conn):
    """11/19 합의안
    - 논문 검수: Super → Ultra → Lightning → Bolt (Lightning은 논문 검수에서 느리고 형식 오류가 있어 Ultra 뒤로)
    - Gemini 3.8 Flash: 점검 때마다 40초 시간 초과 → '중지' (지우지 않음, 다시 되면 되돌림)
      AI 검색 · 검색 도우미: 그 자리에 Gemini 3.5 Flash Lite
      연구 설계 · 문서 작성 · 코호트 해석: 3.8 Flash를 빼고, 맨 끝에 3.5 Flash Lite (NVIDIA 전체가 막힐 때 대비)"""
    have = {r["endpoint_cd"]: r["status_cd"] for r in conn.execute("SELECT endpoint_cd, status_cd FROM ai.endpoint")}
    miss = [x for x in (SUPER, ULTRA, LIGHT, BOLT, G35) if x not in have]
    if miss:
        print("등록되지 않은 연결이 있어 멈춥니다:", ", ".join(miss)); return 1
    n = Counter()
    for m in conn.execute("SELECT model_cd, chain FROM ai.model WHERE cardinality(chain) > 0 ORDER BY 1").fetchall():
        old = list(m["chain"])
        if m["model_cd"] == "paper-review":
            new = [SUPER, ULTRA, LIGHT, BOLT]
        elif m["model_cd"] in ("ai-search", "query-assist"):
            new = [G35 if x == G38 else x for x in old]
        else:
            new = [x for x in old if x != G38]
            if G38 in old and G35 not in new:
                new.append(G35)
        new = list(dict.fromkeys(new))
        if new != old:
            conn.execute("UPDATE ai.model SET chain = %s WHERE model_cd = %s", (new, m["model_cd"]))
            conn.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_val, after_val, reason_txt, changed_by)
                            VALUES ('ai.model', 0, 'chain', '수정', %s, %s, '연결 순서 재정리 (Gemini 3.8 Flash 시간 초과)', %s)""",
                         (Jsonb({"model": m["model_cd"], "chain": old}), Jsonb({"chain": new}), WHO))
            n["순서 바꾼 업무 모델"] += 1
    if have.get(G38) == "사용":
        conn.execute("UPDATE ai.endpoint SET status_cd = '중지', note_txt = coalesce(note_txt,'') || %s WHERE endpoint_cd = %s",
                     (f" · {date.today():%Y-%m-%d} 점검마다 40초 시간 초과로 중지 (되살아나면 '사용'으로)", G38))
        conn.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_val, after_val, reason_txt, changed_by)
                        VALUES ('ai.endpoint', 0, 'status_cd', '상태변경', %s, %s, '점검마다 40초 시간 초과', %s)""",
                     (Jsonb({"endpoint": G38, "status": "사용"}), Jsonb({"endpoint": G38, "status": "중지"}), WHO))
        n["연결 중지"] += 1
    print("■ 반영:", dict(n) or "바꿀 것 없음")
    for m in conn.execute("SELECT model_cd, chain FROM ai.model WHERE cardinality(chain) > 0 ORDER BY 1").fetchall():
        print(f"  {m['model_cd']:16} {' → '.join(m['chain'])}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--try", dest="try_", default="", help="비교할 모델 ID (쉼표로)")
    ap.add_argument("--max", type=int, default=8, help="목록에서 자동으로 고를 후보 수")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--order", action="store_true", help="연결 순서 재정리 (11/19 합의안): 점검 없이 바로 반영")
    ap.add_argument("--backup", default="", help="--apply 때 예비로 넣을 모델 ID (쉼표로 여러 개, 적은 순서대로 뒤에 붙음)")
    a = ap.parse_args()
    from ai import gateway as G
    from tools.kci_ai_judge import SYSTEM, describe
    conn = psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True)
    config.AI_TIMEOUT = 40
    if a.order:
        return reorder(conn)

    print("■ 1. 우리 연결 점검")
    eps = conn.execute("SELECT endpoint_cd, model_nm, kind_cd, status_cd FROM ai.endpoint WHERE kind_cd = 'chat' ORDER BY endpoint_cd").fetchall()
    state = {}
    for e in eps:
        if e["status_cd"] != "사용":
            state[e["endpoint_cd"]] = ("중지 상태", ""); print(f"  - {e['endpoint_cd']}: 중지 상태 (건너뜀)"); continue
        r = G.check_endpoint(conn, e["endpoint_cd"])
        msg = str(r.get("message"))
        st = "정상" if r.get("ok") else ("종료(410)" if "410" in msg else ("종료(404)" if "404" in msg else "실패"))
        state[e["endpoint_cd"]] = (st, msg[:200])
        print(f"  - {e['endpoint_cd']}: {st} · {r.get('latency_ms')}ms · {msg[:90]}")
    dead = [k for k, (s, _) in state.items() if s.startswith("종료")]

    if a.apply:
        n = Counter()
        for k in dead:
            conn.execute("UPDATE ai.endpoint SET status_cd = '중지', note_txt = coalesce(note_txt,'') || %s WHERE endpoint_cd = %s",
                         (f" · {date.today():%Y-%m-%d} 공급사 종료(HTTP {state[k][0][3:6]})로 중지", k))
            for m in conn.execute("SELECT model_cd, chain FROM ai.model WHERE %s = ANY(chain)", (k,)).fetchall():
                new = [x for x in m["chain"] if x != k]
                conn.execute("UPDATE ai.model SET chain = %s WHERE model_cd = %s", (new, m["model_cd"]))
                conn.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_val, after_val, reason_txt, changed_by)
                                VALUES ('ai.model', 0, 'chain', '수정', %s, %s, %s, %s)""",
                             (Jsonb({"model": m["model_cd"], "chain": m["chain"]}), Jsonb({"chain": new}), f"{k} 공급사 종료", WHO))
                n["연결 순서에서 뺌"] += 1
            n["연결 중지"] += 1
        for mid in [x.strip() for x in a.backup.split(",") if x.strip()]:
            hit = conn.execute("SELECT endpoint_cd FROM ai.endpoint WHERE model_nm = %s AND kind_cd = 'chat'", (mid,)).fetchone()
            cd = hit["endpoint_cd"] if hit else "nv:" + mid.split("/")[-1][:56]
            if not hit:
                conn.execute("""INSERT INTO ai.endpoint (endpoint_cd, provider_cd, model_nm, kind_cd, status_cd, key_env_nm, note_txt)
                                VALUES (%s, 'nvidia', %s, 'chat', '사용', 'NVIDIA_API_KEY', %s)""",
                             (cd, mid, f"{date.today():%Y-%m-%d} 예비 연결로 추가 (AI 연결 점검 비교 결과)"))
                n["새 연결 등록"] += 1
            for m in conn.execute("SELECT model_cd, chain FROM ai.model WHERE model_cd IN ('paper-review', 'doc-writer', 'research-design', 'cohort-parse') "
                                  "AND NOT (%s = ANY(chain))", (cd,)).fetchall():
                conn.execute("UPDATE ai.model SET chain = array_append(chain, %s) WHERE model_cd = %s", (cd, m["model_cd"]))
                conn.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_val, after_val, reason_txt, changed_by)
                                VALUES ('ai.model', 0, 'chain', '수정', %s, %s, '예비 연결 추가', %s)""",
                             (Jsonb({"model": m["model_cd"], "chain": m["chain"]}), Jsonb({"chain": m["chain"] + [cd]}), WHO))
                n["예비로 넣은 업무 모델"] += 1
        p = conn.execute("SELECT params_json FROM ai.model WHERE model_cd = 'paper-review'").fetchone()
        if p and (p["params_json"] or {}).get("max_tokens", 0) < 4000:
            new = {**(p["params_json"] or {}), "max_tokens": 4000}
            conn.execute("UPDATE ai.model SET params_json = %s WHERE model_cd = 'paper-review'", (Jsonb(new),))
            conn.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_val, after_val, reason_txt, changed_by)
                            VALUES ('ai.model', 0, 'params_json', '수정', %s, %s, %s, %s)""",
                         (Jsonb(p["params_json"]), Jsonb(new), "논문 검수 답변 한도 700 → 4000 (추론형 모델이 생각에 토큰을 써 빈 응답이 나던 문제)", WHO))
            n["논문 검수 답변 한도 4000"] += 1
        print("■ 반영:", dict(n) or "바꿀 것 없음")
        for m in conn.execute("SELECT model_cd, chain FROM ai.model WHERE cardinality(chain) > 0 ORDER BY 1").fetchall():
            print(f"  {m['model_cd']:16} {' → '.join(m['chain'])}")
        return 0

    print("■ 2. NVIDIA 목록에서 후보 고르기")
    ids = catalog()
    ours = {e["model_nm"] for e in eps}
    if a.try_:
        cands = [x.strip() for x in a.try_.split(",") if x.strip()]
    else:
        cands = [i for i in ids if any(k in i.lower() for k in PICK) and not any(s in i.lower() for s in SKIP) and i not in ours][:a.max]
    print(f"  목록 {len(ids)}개 · 후보 {len(cands)}개: {', '.join(cands)}")
    base = [e["model_nm"] for e in eps if state.get(e["endpoint_cd"], ("",))[0] == "정상" and e["endpoint_cd"].startswith("nv:")]
    S = samples(conn)
    print(f"■ 3. 논문 검수 문제 {len(S)}건으로 비교 (주력 판정: 확인 {sum(1 for x in S if x['verdict_cd'] == '확인')} · 제외 {sum(1 for x in S if x['verdict_cd'] == '제외')})")
    desc = {}
    res = []
    for mid in base + cands:
        ep = {"provider": "nvidia", "model_name": mid, "base_url": None, "key_env": "NVIDIA_API_KEY"}
        for x in S:
            if x["query_cd"] not in desc:
                desc[x["query_cd"]] = describe(conn, x["query_cd"], (x["spec_json"] or {}).get("offerings", []))

        def one(x, ep=ep):
            t0 = time.time()
            try:
                text, _, _ = G._chat_openai(ep, nv_key(), SYSTEM, user_msg(x, desc[x["query_cd"]]), {"temperature": 0, "max_tokens": 4000}, True)
            except Exception as e:  # noqa: BLE001
                m = str(e)
                return None, "종료(410)" if "410" in m else ("없는 모델(404)" if "404" in m else ("시간 초과" if "imeout" in m else m[:40]))
            try:
                j = G.parse_json(text)
            except Exception:  # noqa: BLE001
                return time.time() - t0, "JSON 아님"
            return time.time() - t0, str(j.get("verdict", "")).strip() == x["verdict_cd"]
        with ThreadPoolExecutor(3) as ex:
            outs = list(ex.map(one, S))
        times = [t for t, _ in outs if t is not None]
        ok = len(times)
        js = sum(1 for t, v in outs if t is not None and v != "JSON 아님")
        agree = sum(1 for _, v in outs if v is True)
        errs = Counter(v for _, v in outs if isinstance(v, str))
        avg = sum(times) / len(times) if times else None
        role = "지금 쓰는 연결" if mid in base else "후보"
        res.append((mid, role, f"{ok}/{len(S)}", js, f"{agree}/{len(S)}", round(avg, 1) if avg else None, ", ".join(f"{k} {v}" for k, v in errs.items())))
        print(f"  {mid:48} {role:8} 응답 {ok}/{len(S)} · JSON {js} · 주력과 같은 판정 {agree}/{len(S)} · 평균 {avg or 0:.1f}초 {dict(errs) or ''}")
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    OUT.mkdir(parents=True, exist_ok=True)
    wb = Workbook(); ws = wb.active; ws.title = "우리 연결"
    ws.append(["연결", "모델", "상태", "점검 메시지"])
    for e in eps:
        st = state.get(e["endpoint_cd"], ("", ""))
        ws.append([e["endpoint_cd"], e["model_nm"], st[0], st[1]])
    ws2 = wb.create_sheet("후보 비교")
    ws2.append(["모델", "구분", "응답 성공", "JSON 형식", "주력과 같은 판정", "평균 응답(초)", "오류"])
    for r in res:
        ws2.append(list(r))
    ws3 = wb.create_sheet("NVIDIA 목록")
    for i in ids:
        ws3.append([i])
    for w in wb.worksheets:
        for c in w[1]:
            c.font = Font(bold=True); c.fill = PatternFill("solid", fgColor="D9D9D9")
        for col, wd in zip("ABCDEFG", [46, 14, 12, 10, 14, 12, 40]):
            w.column_dimensions[col].width = wd
    f = OUT / f"AI_연결_점검_{date.today():%y%m%d}.xlsx"; wb.save(f)
    print(f"■ 결과 엑셀: {f}")
    if dead:
        print(f"■ 종료된 연결 {', '.join(dead)} → '--apply' (필요하면 '--backup 모델ID' 함께) 로 정리")
    return 0


if __name__ == "__main__":
    sys.exit(main())

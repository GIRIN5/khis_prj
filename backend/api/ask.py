"""대화형 AI 검색 (1차 오픈) — 질문 해석 → 검색(키워드 규칙 + 의미검색) → 답변 생성 → 근거 확인, 그리고 화면 상단 AI 상태

의미검색(임베딩)은 여기서만 씀 — 일반 검색(/api/v1)은 키워드 규칙만 (11/24)
기능 스위치: ai_search (backend/core/ops.py)
"""
import json
import logging
import re
import time

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse

from backend.core import config
from backend.core.db import Borrow, db as _db
from backend.core.guard import RateLimit
from backend.services import ai_gateway as G
from backend.services import metadata as M
from backend.services import papers as P
from backend.services import search as SR
from backend.services import chat_search as CS
from backend.api import v1 as V1
from backend.services.ai_gateway import AIError, generate

log = logging.getLogger("hdp.chat")

router = APIRouter(tags=["ai-search"])
LIMIT = RateLimit(config.CHAT_LIMIT_MIN, config.CHAT_LIMIT_DAY)
LIMIT_MESSAGE = "짧은 시간에 질문이 많아 잠시 멈췄습니다. 잠시 후 다시 시도해 주세요."
FAIL_MESSAGE = "지금은 AI 답변을 만들 수 없습니다. 잠시 후 다시 질문해 주세요."     # 원인(연결 이름 · 오류 원문)은 로그에만
MAX_Q = 1000


INTENT_PAPER = r"논문|선행\s*연구|문헌|연구\s*(성과|사례|결과|실적|동향)|publication|paper"
STOP = r"(을|를|이|가|은|는|에서|으로|로|의|와|과|에|도|만)$"
ASK_SYSTEM = """보건의료데이터 중개포털의 검색 도우미. 아래 [근거 목록]에 있는 데이터셋·논문만 근거로 답한다.
목록에 없는 데이터셋·논문·기관·수치는 절대 만들지 않는다. 확실하지 않으면 '확인되지 않습니다'라고 쓴다.
'근거 목록'·'목록'이라는 말은 답에 쓰지 않는다(사용자는 이 목록을 보지 못함).
수치는 근거 목록에 적힌 값만 쓰고, 여러 값을 더하거나 계산해 새 숫자를 만들지 않는다. 근거 목록의 개수('총 n개')나 '가장 많이 활용되는'처럼 목록에 없는 평가도 쓰지 않는다.

형식 — 화면이 이 형식으로 나눠 보여 주므로 반드시 아래 순서와 모양을 지킨다:
1) 맨 첫 줄: '[요약] '으로 시작하는 2~3문장 (12/21 포괄형). 이번 질문에 대한 직접 답과, 찾은 데이터 전체가 어떻게 구성돼 있는지
   (어떤 성격의 데이터가 · 어떤 기관 · 기간 · 규모로 있는지)를 아울러 정리한다. 데이터셋을 하나씩 나열하지 않는다.
   그다음 줄부터 '· 소제목: 내용' 모양으로 2~4줄. 줄마다 줄바꿈. 내용은 1~2문장.
   이 줄들은 전체를 아우르는 내용만 쓴다 — 데이터셋 하나만 설명하는 줄은 쓰지 않는다(그건 아래 데이터셋 설명이 함).
   쓸 만한 것: 데이터끼리의 차이와 함께 보면 좋은 점, 근거 논문으로 본 연구 동향, 이용할 때 공통으로 알아둘 점(신청 창구 · IRB 등 근거에 적힌 것만).
   소제목은 이번 질문과 근거에 맞게 정한다 — 정해진 소제목은 없다(2~8자 명사). 줄 수를 채우려고 쓰지 않는다.
   연구 동향 · 배경 설명(질환 · 연구 결과)은 근거 목록 논문의 '요약' · '초록'에 적힌 사실만 쓴다. 연구 결과 수치는 '~연구에서'처럼 그 연구 대상임을 밝힌다.
   데이터셋 이름은 작은따옴표로. 일반 상식 · 다른 출처 내용, 출처 번호, 논문 제목, D번호, 개수('총 n개')는 쓰지 않는다. 이전 답변의 문장을 되풀이하지 않는다. 줄 앞 '- '는 데이터셋 줄에만 쓴다.
2) 빈 줄 하나, 그다음 질문에 맞는 데이터셋을 최대 5개(6개 이상 쓰지 않는다, 같은 번호를 두 번 쓰지 않는다). 맞는 것만 쓰고 개수를 채우려고 관계가 먼 데이터를 넣지 않는다. 맞는 게 없으면(근거 목록이 비어 있으면) 1)만 쓴다 — 이때 [요약]은 질문에 맞는 데이터셋을 찾지 못했다는 것을 한 문장으로, 소제목 줄에는 다시 물어볼 방법(정확한 명칭 · 기관 · 질환 · 주제 등)만. 논문은 언급하지 않는다.
   데이터셋 하나는 한 줄: '- [D번호] ' 다음에 같은 줄로 설명 2~3문장을 꼭 쓴다(설명 없이 번호만 쓰면 안 됨).
   - 데이터셋 이름·기관명은 쓰지 않는다 — 화면이 번호로 이름·기관을 채워 바로 위에 보여 줌. 설명은 이름이 아니라 내용으로 시작한다.
   - 설명은 3~4문장: ① 대상 · 기간 · 대상자 수(규모) ② 담긴 주요 항목(포함 테이블 · 키워드에서 구체적으로) ③ 쓸 수 있는 연구와 이번 질문에 맞는 점 ④ 신청 방법(신청 창구 · IRB 필요 여부 · 바로 내려받기 등 — '상세'의 신청 절차에 그 말이 적혀 있을 때만, 없으면 쓰지 않는다).
   - 근거 목록의 설명 · 키워드 · '상세' 줄에 있는 사실만 쓴다. 없는 항목은 건너뛴다(지어내지 않음).
   - '다양한 연구에 활용 가능'처럼 막연한 말로 채우지 않는다.
   데이터셋 사이는 빈 줄 하나.
3) 논문 제목 · '관련 연구' 줄은 쓰지 않는다 — 근거 논문은 화면이 따로 목록으로 보여 줌 (12/9).

예시(모양만 참고 — 문장 · 내용을 베끼지 말고 이번 근거 목록으로 쓴다):
[요약] (이번 질문에 대한 직접 답 + 찾은 데이터 전체 구성, 2~3문장)
· (전체를 아우르는 소제목): (내용 1~2문장)
· (전체를 아우르는 소제목): (내용 1~2문장)

- [D1] 2013~2024년 법정 신고된 결핵 환자의 인적 사항 · 진단 · 치료 결과를 담은 자료입니다. 연도 · 지역별 발생 추이와 치료 성공률 분석에 쓸 수 있어, 국내 결핵 현황을 묻는 이번 질문에 가장 직접 맞습니다.

- [D4] 2015~2021년 공동(cavity) 병변이 있는 성인 결핵 환자 7,382명의 임상 데이터입니다. 영상 · 검사 소견과 치료 경과가 있어 중증 결핵의 예후 연구에 적합합니다.


데이터셋 ID·코드·URL·표(|)는 쓰지 않는다. 한국어, 2,200자 이내.
[이전 대화]가 있으면 그 흐름을 이어 받는 질문으로 이해하고 답하되, 사실은 이번 [근거 목록]에서만 가져온다."""


def topic_terms(q):
    t = re.sub(r"(찾아\s*줘|알려\s*줘|보여\s*줘|있어\??|있나요\??|궁금해|추천해\s*줘|해\s*줘)", " ", q)
    t = re.sub(INTENT_PAPER + r"|연구자|데이터셋|데이터|자료|정보|관련|대한|어떤|좀|어디|무슨", " ", t)
    words = [re.sub(STOP, "", w) for w in t.split()]
    return " ".join(w for w in words if len(w) >= 2)


FOLLOW = r"그\s*중|그중에|그거|그것|이거|이것|위\s*(데이터|자료|내용|것)|앞(에서|의)|방금|해당|거기|여기서|그\s*데이터|그\s*논문|더\s*(알려|자세|보여)|다른\s*(것|건|데이터)|또\s*(있|뭐)"
MAX_TURNS = 10         # 이어서 묻기: 직전 10번까지 (12/1) — 이전 답변은 앞 800자, 합계 8,000자 넘으면 오래된 것부터 버림
HIST_CHARS = 8000


def _history(b):
    """화면이 보낸 직전 대화 [{q, a, terms}] — 형식이 이상한 것은 버리고 최근 MAX_TURNS 개만, 답변은 600자까지"""
    out = []
    items = b.get("history")
    for h in (items if isinstance(items, list) else [])[-MAX_TURNS:]:
        if isinstance(h, dict) and str(h.get("q") or "").strip():
            out.append({"q": str(h["q"]).strip()[:300], "a": str(h.get("a") or "")[:800], "terms": str(h.get("terms") or "")[:100]})
    while out and sum(len(h["q"]) + len(h["a"]) for h in out) > HIST_CHARS:   # 너무 길면 오래된 문답부터 뺌
        out.pop(0)
    return out


def _terms(q, hist):
    """검색에 쓸 주제어. 이어서 묻는 질문('그중 2020년 이후만')처럼 주제어가 없거나 앞 대화를 가리키면 직전 주제어를 이어 씀"""
    t = topic_terms(re.sub(FOLLOW, " ", q) if hist else q)     # '그중' 같은 가리키는 말은 주제어에서 뺌
    if hist and (not t or re.search(FOLLOW, q)):
        prev = hist[-1]["terms"] or topic_terms(hist[-1]["q"])
        t = " ".join(dict.fromkeys((prev + " " + t).split()))
    return t or q


def _prepare(conn, q, hist=()):
    """질문 → 근거 데이터셋·논문(시스템이 먼저 고름) + AI 에게 줄 글. 근거가 하나도 없으면 user=None"""
    # 12/9 V0017: 질문 해석(AI, 저장) → 후보 20 → 등급(AI) → 서버가 0.7 이상 최대 5개 확정(저장) — backend/services/chat_search.py
    prev = (hist[-1]["terms"] or topic_terms(hist[-1]["q"])) if hist else ""
    def _side(terms, intent):            # 주제어로 논문 찾기 — 근거 데이터셋 고르는 동안 같이 (12/9 속도). 번역(AI)은 논문 질문일 때만
        return P.search_linked(Borrow("read"), terms, limit=6, translate=(intent == "paper"))
    res = CS.pick(conn, q, prev, side=_side)
    if res["datasets"] is None:          # 해석 실패 · 데이터 질문 아님 → 예전 규칙(주제어 규칙 + 후보 8건을 답변 AI 가 고름)
        terms = _terms(q, hist)
        ds = SR.search(conn, terms, limit=8, use_ai=True, sem_q=q)["items"]
        res["trace"].update(slctn_mnbd_cd="ai", rmrk_cn="해석 없음 — 규칙 주제어로 후보 8건")
        res["selection"] = "ai"
    else:
        terms, ds = res["terms"], res["datasets"]
    intent = "paper" if (res.get("intent") == "paper" or re.search(INTENT_PAPER, q)) else "dataset"
    res["intent"] = res.get("intent") if res.get("intent") in ("dataset", "paper", "researcher") else intent
    _t0 = time.time()
    linked = []
    for d in ds:
        rows = P.dataset_papers(conn, d["dataset_id"], limit=3)
        for p in rows:
            linked.append({**p, "dataset_title": d["title"]})
        # 12/18: 데이터셋마다 논문 최대 3건 · 전체 수 (화면: 데이터셋 설명 아래)
        # 12/21: 논문마다 저자(앞 2명 · 첫 저자 소속) · 출처 · AI 한 줄 요약도
        d["papers"] = [{**{k: p.get(k) for k in ("pmid", "title", "title_en", "journal", "pub_year", "source", "ai_summary", "author_cnt")},
                        "authors": (p.get("authors") or [])[:2]} for p in rows]
        d["paper_total"] = P.dataset_paper_counts(conn, d["dataset_id"])["total"] if rows else 0
        # 12/21: 주요 연구자 — 이 데이터셋 관련 논문 전체에서 논문이 많은 저자 최대 3명 (2편 이상만, AI 아님 · DB 집계)
        d["researchers"] = [{"researcher_id": x["researcher_id"], "name": x["name"], "org": x["org"], "n": x["n"]}
                            for x in P.dataset_researchers(conn, d["dataset_id"], limit=3) if x["n"] >= 2] if rows else []
    # 논문은 포털 게시 논문(데이터셋을 썼다고 판정 · 공개된 논문)에서만 찾음 — 연구정보 탭과 같은 기준, 원본(pmd · kci)은 서버에 없음 (12/7 결정)
    # 데이터셋 질문에서도 함께 찾음 (12/7) — 이때는 한국어 낱말로만 찾고 영어 번역(AI 호출)은 생략해 응답을 늦추지 않음
    pres = None
    if res.get("side") is not None:
        try:
            pres = res["side"].result(timeout=30)
        except Exception:  # noqa: BLE001 - 같이 돌린 논문 찾기가 실패하면 아래에서 다시
            pres = None
    if pres is None or (not ds and intent != "paper"):   # 데이터셋이 0건이면 영어 번역까지 넣어 다시 (예전과 같음)
        pres = P.search_linked(conn, terms, limit=6, translate=True)
    res.setdefault("trace", {}).setdefault("tt", {})["paper_wait"] = time.time() - _t0
    if not ds:   # 12/18: 맞는 데이터셋이 없으면 논문도 보이지 않음 (데이터셋 없이 논문만 나오는 건 이상함 — 검색어와 먼 논문이 붙음)
        pres = {"items": [], "total": 0, "query_used": pres.get("query_used")}
    out = {"intent": intent, "terms": terms, "datasets": ds, "linked_papers": linked, "papers": pres["items"],
           "paper_total": pres["total"], "paper_query": pres.get("query_used"), "selection": res["selection"], "answer": None, "ai": None}
    CS.save_trace(q, res, CS.timing(res))
    # 12/18: 데이터셋이 없어도 AI가 '찾지 못함 + 다시 물을 방법'을 정리해 답함 (고정 문구 대신)
    lines = ["[근거 목록]"]
    for k, d in enumerate(ds, 1):            # [D번호] — AI는 번호만 쓰고 이름·기관은 화면이 채움 (이름을 바꿔 쓰는 문제 방지, 11/30)
        lines.append(f'- [D{k}] 데이터셋: {d["title"]} | 제공기관: {d["org_name"]} | 수집기간: {d["temporal_start"] or "?"}~{d["temporal_end"] or "?"} '
                     f'| 대상자: {int(d["persons"]) if d["persons"] else "미기재"} | 키워드: {d["keywords"] or "-"} | 설명: {(d["description"] or "")[:600]}')
        try:                                  # 상세 화면 '주요 항목' 값(대상 · 테이블 · 신청 방법 등) — 설명을 구체적으로 쓰게 (12/1)
            f = V1.ai_facts(conn, d["dataset_id"], d.get("offering_id"))
            if f:
                lines.append(f"    상세: {f}")
        except Exception as e:  # noqa: BLE001 - 상세를 못 읽어도 답변은 진행
            log.warning("AI 근거용 상세 읽기 실패 (dataset_id=%s): %s", d.get("dataset_id"), e)
    refs, seen = [], set()               # 근거 논문 (같은 논문 한 번만) — 요약의 배경 사실은 이 논문들의 요약 · 초록에서만 (12/17)
    for p in linked + out["papers"]:
        k2 = (p.get("source"), p.get("pmid"))
        if k2 not in seen:
            seen.add(k2); refs.append(p)
    refs = refs[:8]
    abst = {}
    if refs:                              # 배경 사실은 논문 초록에서만 — 앞 500자 (12/17)
        for a in conn.execute("SELECT src_cd, src_idntf_no, left(abst_cn, 500) a FROM hdp.rsch_ltrt WHERE src_idntf_no = ANY(%s)",
                              ([p["pmid"] for p in refs],)).fetchall():
            abst[(a["src_cd"], a["src_idntf_no"])] = a["a"]
    for k, p in enumerate(refs, 1):
        a = (abst.get((p.get("source"), p.get("pmid"))) or "").replace("\n", " ")
        lines.append(f'- 논문: {p["title"]} ({p.get("journal") or ""}, {p.get("pub_year") or ""})'
                     + (f' | 사용 데이터: {p["dataset_title"]}' if p.get("dataset_title") else "")
                     + (f' | 요약: {p["ai_summary"]}' if p.get("ai_summary") else "")
                     + (f' | 초록: {a}' if a else ""))
    prev = ""
    if hist:
        prev = "[이전 대화 — 참고만, 근거는 아래 목록만]\n" + "\n".join(f"질문: {h['q']}\n답변: {h['a']}" for h in hist) + "\n\n"
    return out, prev + "\n".join(lines) + f"\n\n[질문] {q}"


def _q(b):
    q = str(b.get("q") or "").replace("\x00", " ").strip()
    if not q:
        raise HTTPException(422, "질문을 입력하세요")
    if len(q) > MAX_Q:
        raise HTTPException(422, f"질문은 {MAX_Q}자 이내로 입력해 주세요")
    return q


@router.post("/api/v2/ask")
def ask(request: Request, b: dict = Body(...)):
    """한 번에 받기 — 답변이 다 만들어진 뒤 응답 (외부 연계·시험용)"""
    if not LIMIT.allow(request.client.host if request.client else None):
        raise HTTPException(429, LIMIT_MESSAGE)
    conn = Borrow("write")
    out, user = _prepare(conn, _q(b), _history(b))
    if user is None:
        return out
    try:
        text, meta = generate(conn, "ai-search", ASK_SYSTEM, user, ref_type="ask")
        out["answer"], out["ai"] = text, {k: meta[k] for k in ("model_name", "latency_ms", "fallback")}
    except AIError as e:
        log.warning("대화형 AI 답변 실패: %s", str(e)[:300])
        out["answer"], out["ai_error"] = None, FAIL_MESSAGE
    return out


def _sse(event, data):
    return f"event: {event}\ndata: {json.dumps(jsonable_encoder(data), ensure_ascii=False)}\n\n"


@router.post("/api/v2/ask/stream")
def ask_stream(request: Request, b: dict = Body(...)):
    """실시간 받기 (11/26, 화면에서 씀) — Server-Sent Events(text/event-stream)
    요청: {"q": 질문, "history": [{"q": 앞 질문, "a": 앞 답변, "terms": 앞 주제어}, …]} — history 는 이어서 묻기용(선택, 최근 3개만 씀, 서버에 저장 안 함)
    event: meta  → 근거 데이터셋·논문 (answer 는 null)  ·  event: delta → 답변 글 조각 {"t": "..."} (여러 번)
    event: done  → {"ai": {model_name, latency_ms, first_token_ms, fallback}}  ·  event: error → {"message": "..."}"""
    q, conn = _q(b), Borrow("write")
    if not LIMIT.allow(request.client.host if request.client else None):
        return StreamingResponse(iter([_sse("error", {"message": LIMIT_MESSAGE})]), media_type="text/event-stream")
    out, user = _prepare(conn, q, _history(b))

    def gen():
        yield _sse("meta", out)
        if user is None:
            yield _sse("delta", {"t": out["answer"]})
            yield _sse("done", {"ai": None})
            return
        try:
            for kind, val in G.generate_stream(conn, "ai-search", ASK_SYSTEM, user, ref_type="ask"):
                yield _sse("delta", {"t": val}) if kind == "delta" else _sse("done", {"ai": val})
        except Exception as e:  # noqa: BLE001
            log.warning("대화형 AI 답변 실패: %s", str(e)[:300])
            yield _sse("error", {"message": FAIL_MESSAGE})

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})   # nginx 가 모아 보내지 않게


# ================================================================ 관리자: 데이터셋 ↔ 논문 연결 검수


@router.get("/api/ai/status")
def ai_status(conn=Depends(_db)):
    out = {}
    for mid in ("doc-writer", "research-design", "embedding", "ai-search", "rerank"):
        try:
            out[mid] = G.model_status(conn, mid)
        except G.AIError as e:
            out[mid] = {"model_id": mid, "error": str(e)}
    last = conn.execute("""SELECT (scs_yn = 'Y') ok, mdl_lnkg_cd endpoint_id, clot_dt created_at FROM hdp.ai_clot_log WHERE task_mdl_cd IS NOT NULL
                           ORDER BY clot_sn DESC LIMIT 1""").fetchone()
    out["last_call"] = last
    return out


@router.get("/api/ai/chat-log")
def chat_log(limit: int = 5, conn=Depends(_db)):
    """관리자 점검용: 대화형 AI 단계별 기록(srch_cnvrs_log) 최근 n건 + 최근 AI 호출 (12/9)"""
    limit = max(1, min(limit, 50))
    logs = conn.execute("""SELECT log_sn, reg_dt, qstn_cn, srch_cnd_cn, srch_trgt_cd, slctn_mnbd_cd, anls_stts_cd, anls_cn,
                                  kywd_list, mnng_srch_cn, intg_list, grd_cn, slctn_list, ruse_yn, rmrk_cn, rspns_hr_ms
                           FROM hdp.srch_cnvrs_log ORDER BY log_sn DESC LIMIT %s""", (limit,)).fetchall()
    calls = conn.execute("""SELECT clot_sn, task_mdl_cd, mdl_lnkg_cd, (scs_yn = 'Y') ok, rspns_hr_ms, left(err_cn, 300) err, task_se_nm, clot_dt
                            FROM hdp.ai_clot_log ORDER BY clot_sn DESC LIMIT %s""", (limit * 5,)).fetchall()
    return {"logs": logs, "calls": calls}


@router.get("/api/ai/endpoints")
def ai_endpoints(conn=Depends(_db)):
    """관리자 점검용: AI 연결 목록 (키 값은 보내지 않음 — 키가 설정돼 있는지만) (12/9)"""
    rows = conn.execute(G.EP_SQL + " ORDER BY mdl_lnkg_cd").fetchall()
    return [{"endpoint_id": r["endpoint_id"], "provider": r["provider"], "model_name": r["model_name"], "kind": r["kind"],
             "status": r["status"], "has_key": bool(G._key(r)), "last_check_ok": r["last_check_ok"], "last_check_ms": r["last_check_ms"]}
            for r in rows]


@router.get("/api/ai/chat-eval")
def chat_eval(q: str, n: int = 2, interp_ep: str = None, grade_ep: str = None, conn=Depends(_db)):
    """시험용: 저장 · 기록 없이 근거 고르기를 새로 돌려 등급 방식별(1번 · 여러 번 최댓값 · 평균) 선정 결과 비교 (12/9)
    interp_ep · grade_ep: 특정 AI 연결로 바로 (모델 비교용)"""
    return CS.evaluate(conn, q, n_grade=max(1, min(n, 3)), interp_ep=interp_ep, grade_ep=grade_ep)


@router.post("/api/dev/save-capture")
def dev_save_capture(name: str, b: dict = Body(...)):
    """개발 PC 전용(임시, 12/9): 화면 캡처용 API 응답 묶음을 _xfer/{name}.json 으로 저장 — 운영(APP_ENV=prod)에서는 막힘"""
    from pathlib import Path
    from backend.core import config as _cfg
    if _cfg.IS_PROD or not re.fullmatch(r"[\w-]{1,40}", name):
        raise HTTPException(404)
    p = Path(__file__).resolve().parents[2] / "_xfer" / f"{name}.json"
    p.write_text(json.dumps(b, ensure_ascii=False), encoding="utf-8")
    return {"saved": str(p.name), "bytes": p.stat().st_size}

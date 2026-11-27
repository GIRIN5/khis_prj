"""대화형 AI 검색 (1차 오픈) — 질문 해석 → 검색(키워드 규칙 + 의미검색) → 답변 생성 → 근거 확인, 그리고 화면 상단 AI 상태

의미검색(임베딩)은 여기서만 씀 — 일반 검색(/api/v1)은 키워드 규칙만 (11/24)
기능 스위치: ai_search (backend/core/ops.py)
"""
import json
import re

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse

from backend.core.db import db as _db, write_conn
from backend.services import ai_gateway as G
from backend.services import metadata as M
from backend.services import papers as P
from backend.services import search as SR
from backend.services.ai_gateway import AIError, generate

router = APIRouter(tags=["ai-search"])


def _ai_fail(e):
    raise HTTPException(503, {"message": str(e), "attempts": getattr(e, "attempts", [])})


INTENT_PAPER = r"논문|선행\s*연구|문헌|연구\s*(성과|사례|결과|실적|동향)|publication|paper"
STOP = r"(을|를|이|가|은|는|에서|으로|로|의|와|과|에|도|만)$"
ASK_SYSTEM = """보건의료데이터 중개포털의 검색 도우미. 아래 [근거 목록]에 있는 데이터셋·논문만 근거로 답한다.
목록에 없는 데이터셋·논문·기관·수치는 절대 만들지 않는다. 확실하지 않으면 '목록에서 확인되지 않습니다'라고 쓴다.
형식: 첫 줄에 한 문장 요약. 이어서 데이터셋마다 '- 데이터셋명 (제공기관, 수집기간)' 줄과 그 아래 1~2문장 설명.
논문이 있으면 '관련 연구:' 줄에 제목을 영어 원문 그대로 1~2개. 데이터셋 ID·코드·URL은 쓰지 않는다. 한국어로, 600자 이내.
[이전 대화]가 있으면 그 흐름을 이어 받는 질문으로 이해하고 답하되, 사실은 이번 [근거 목록]에서만 가져온다."""


def topic_terms(q):
    t = re.sub(r"(찾아\s*줘|알려\s*줘|보여\s*줘|있어\??|있나요\??|궁금해|추천해\s*줘|해\s*줘)", " ", q)
    t = re.sub(INTENT_PAPER + r"|연구자|데이터셋|데이터|자료|정보|관련|대한|어떤|좀|어디|무슨", " ", t)
    words = [re.sub(STOP, "", w) for w in t.split()]
    return " ".join(w for w in words if len(w) >= 2)


FOLLOW = r"그\s*중|그중에|그거|그것|이거|이것|위\s*(데이터|자료|내용|것)|앞(에서|의)|방금|해당|거기|여기서|그\s*데이터|그\s*논문|더\s*(알려|자세|보여)|다른\s*(것|건|데이터)|또\s*(있|뭐)"
MAX_TURNS = 3          # 이어서 묻기: 직전 3번까지의 대화만 참고 (11/26)


def _history(b):
    """화면이 보낸 직전 대화 [{q, a, terms}] — 형식이 이상한 것은 버리고 최근 MAX_TURNS 개만, 답변은 600자까지"""
    out = []
    for h in (b.get("history") or [])[-MAX_TURNS:]:
        if isinstance(h, dict) and str(h.get("q") or "").strip():
            out.append({"q": str(h["q"]).strip()[:300], "a": str(h.get("a") or "")[:600], "terms": str(h.get("terms") or "")[:100]})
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
    intent = "paper" if re.search(INTENT_PAPER, q) else "dataset"
    terms = _terms(q, hist)
    ds = SR.search(conn, terms, limit=6, use_ai=True, sem_q=q)["items"]   # 근거 데이터셋은 시스템이 먼저 고른다 (AI가 고르지 않음). 의미검색은 여기서만 (11/24)
    linked = []
    for d in ds:
        for p in P.dataset_papers(conn, d["dataset_id"], limit=3):
            linked.append({**p, "dataset_title": d["title"]})
    pres = P.search(conn, terms, limit=6) if intent == "paper" or not ds else {"items": [], "total": 0, "query_used": "", "mode": ""}
    out = {"intent": intent, "terms": terms, "datasets": ds, "linked_papers": linked, "papers": pres["items"],
           "paper_total": pres["total"], "paper_query": pres.get("query_used"), "answer": None, "ai": None}
    if not ds and not pres["items"]:
        out["answer"] = "질문과 맞는 데이터셋이나 논문을 찾지 못했습니다. 다른 단어로 다시 물어보세요."
        return out, None
    lines = ["[근거 목록]"]
    for d in ds:
        lines.append(f'- 데이터셋: {d["title"]} | 제공기관: {d["org_name"]} | 수집기간: {d["temporal_start"] or "?"}~{d["temporal_end"] or "?"} '
                     f'| 대상자: {int(d["persons"]) if d["persons"] else "미기재"} | 키워드: {d["keywords"] or "-"} | 설명: {(d["description"] or "")[:300]}')
    for p in (linked + out["papers"])[:8]:
        lines.append(f'- 논문: {p["title"]} ({p.get("journal") or ""}, {p.get("pub_year") or ""})'
                     + (f' | 사용 데이터: {p["dataset_title"]}' if p.get("dataset_title") else ""))
    prev = ""
    if hist:
        prev = "[이전 대화 — 참고만, 근거는 아래 목록만]\n" + "\n".join(f"질문: {h['q']}\n답변: {h['a']}" for h in hist) + "\n\n"
    return out, prev + "\n".join(lines) + f"\n\n[질문] {q}"


def _q(b):
    q = (b.get("q") or "").strip()
    if not q:
        raise HTTPException(422, "질문을 입력하세요")
    return q


@router.post("/api/v2/ask")
def ask(b: dict = Body(...), conn=Depends(_db)):
    """한 번에 받기 — 답변이 다 만들어진 뒤 응답 (외부 연계·시험용)"""
    out, user = _prepare(conn, _q(b), _history(b))
    if user is None:
        return out
    try:
        text, meta = generate(conn, "ai-search", ASK_SYSTEM, user, ref_type="ask")
        out["answer"], out["ai"] = text, {k: meta[k] for k in ("model_name", "latency_ms", "fallback")}
    except AIError as e:
        out["answer"], out["ai_error"] = None, str(e)[:300]
    return out


def _sse(event, data):
    return f"event: {event}\ndata: {json.dumps(jsonable_encoder(data), ensure_ascii=False)}\n\n"


@router.post("/api/v2/ask/stream")
def ask_stream(b: dict = Body(...), conn=Depends(_db)):
    """실시간 받기 (11/26, 화면에서 씀) — Server-Sent Events(text/event-stream)
    요청: {"q": 질문, "history": [{"q": 앞 질문, "a": 앞 답변, "terms": 앞 주제어}, …]} — history 는 이어서 묻기용(선택, 최근 3개만 씀, 서버에 저장 안 함)
    event: meta  → 근거 데이터셋·논문 (answer 는 null)  ·  event: delta → 답변 글 조각 {"t": "..."} (여러 번)
    event: done  → {"ai": {model_name, latency_ms, first_token_ms, fallback}}  ·  event: error → {"message": "..."}"""
    q = _q(b)
    out, user = _prepare(conn, q, _history(b))

    def gen():
        yield _sse("meta", out)
        if user is None:
            yield _sse("delta", {"t": out["answer"]})
            yield _sse("done", {"ai": None})
            return
        try:
            with write_conn() as c2:                      # 응답을 보내는 동안 쓸 연결 (요청용 연결은 이미 반납됨)
                for kind, val in G.generate_stream(c2, "ai-search", ASK_SYSTEM, user, ref_type="ask"):
                    yield _sse("delta", {"t": val}) if kind == "delta" else _sse("done", {"ai": val})
        except AIError as e:
            yield _sse("error", {"message": str(e)[:300]})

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
    last = conn.execute("""SELECT is_ok ok, endpoint_cd endpoint_id, called_at created_at FROM ai.call_log WHERE model_cd IS NOT NULL
                           ORDER BY call_id DESC LIMIT 1""").fetchone()
    out["last_call"] = last
    return out

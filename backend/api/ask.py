"""대화형 AI 검색 (1차 오픈) — 질문 해석 → 검색(키워드 규칙 + 의미검색) → 답변 생성 → 근거 확인, 그리고 화면 상단 AI 상태

의미검색(임베딩)은 여기서만 씀 — 일반 검색(/api/v1)은 키워드 규칙만 (11/24)
기능 스위치: ai_search (backend/core/ops.py)
"""
import re

from fastapi import APIRouter, Body, Depends, HTTPException

from backend.core.db import db as _db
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
논문이 있으면 '관련 연구:' 줄에 제목을 영어 원문 그대로 1~2개. 데이터셋 ID·코드·URL은 쓰지 않는다. 한국어로, 600자 이내."""


def topic_terms(q):
    t = re.sub(r"(찾아\s*줘|알려\s*줘|보여\s*줘|있어\??|있나요\??|궁금해|추천해\s*줘|해\s*줘)", " ", q)
    t = re.sub(INTENT_PAPER + r"|연구자|데이터셋|데이터|자료|정보|관련|대한|어떤|좀|어디|무슨", " ", t)
    words = [re.sub(STOP, "", w) for w in t.split()]
    return " ".join(w for w in words if len(w) >= 2)


@router.post("/api/v2/ask")
def ask(b: dict = Body(...), conn=Depends(_db)):
    q = (b.get("q") or "").strip()
    if not q:
        raise HTTPException(422, "질문을 입력하세요")
    intent = "paper" if re.search(INTENT_PAPER, q) else "dataset"
    terms = topic_terms(q) or q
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
        return out
    lines = ["[근거 목록]"]
    for d in ds:
        lines.append(f'- 데이터셋: {d["title"]} | 제공기관: {d["org_name"]} | 수집기간: {d["temporal_start"] or "?"}~{d["temporal_end"] or "?"} '
                     f'| 대상자: {int(d["persons"]) if d["persons"] else "미기재"} | 키워드: {d["keywords"] or "-"} | 설명: {(d["description"] or "")[:300]}')
    for p in (linked + out["papers"])[:8]:
        lines.append(f'- 논문: {p["title"]} ({p.get("journal") or ""}, {p.get("pub_year") or ""})'
                     + (f' | 사용 데이터: {p["dataset_title"]}' if p.get("dataset_title") else ""))
    try:
        text, meta = generate(conn, "ai-search", ASK_SYSTEM, "\n".join(lines) + f"\n\n[질문] {q}", ref_type="ask")
        out["answer"], out["ai"] = text, {k: meta[k] for k in ("model_name", "latency_ms", "fallback")}
    except AIError as e:
        out["answer"], out["ai_error"] = None, str(e)[:300]
    return out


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

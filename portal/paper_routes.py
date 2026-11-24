"""논문(PubMed) API + 대화형 AI 검색 (SFR-004 · SFR-011)"""
import re

import psycopg
from psycopg.types.json import Jsonb
from fastapi import APIRouter, Body, Depends, HTTPException
from psycopg.rows import dict_row

from ai import meta_store as M
from ai import papers as P
from ai.gateway import AIError, generate
from common import config

router = APIRouter(prefix="/api/v2", tags=["papers"])
admin = APIRouter(prefix="/api/admin/papers", tags=["admin-papers"])


def _db():
    """주 DB 연결 (커넥션 풀, common.db — 11/24 운영 구조)"""
    from common.db import write_db
    yield from write_db()


def _ai_fail(e):
    raise HTTPException(503, {"message": str(e), "attempts": getattr(e, "attempts", [])})


@router.get("/papers")
def papers(q: str = "", years: int | None = None, limit: int = 20, offset: int = 0, conn=Depends(_db)):
    return P.search(conn, q, years, min(limit, 50), offset)


@router.get("/papers/{pmid}")
def paper(pmid: str, conn=Depends(_db)):
    a = P.detail(conn, pmid)
    if not a:
        raise HTTPException(404, "논문을 찾을 수 없습니다")
    return a


# ================================================================ 대화형 AI 검색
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


@router.post("/ask")
def ask(b: dict = Body(...), conn=Depends(_db)):
    q = (b.get("q") or "").strip()
    if not q:
        raise HTTPException(422, "질문을 입력하세요")
    intent = "paper" if re.search(INTENT_PAPER, q) else "dataset"
    terms = topic_terms(q) or q
    ds = M.search(conn, terms, limit=6, use_ai=True, sem_q=q)["items"]   # 근거 데이터셋은 시스템이 먼저 고른다 (AI가 고르지 않음). 의미검색은 여기서만 (11/24)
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
@admin.get("/datasets/{dataset_id}")
def link_view(dataset_id: int, verdict: str = "", approval: str = "", conn=Depends(_db)):
    rule = P.rule_of(conn, dataset_id)
    ds = conn.execute("""SELECT coalesce(s.title, d.dataset_cd) title, s.org_nm publisher, d.dataset_cd dataset_code FROM meta.dataset d
                         LEFT JOIN LATERAL (SELECT title, org_nm FROM srch.search_doc x WHERE x.dataset_id=d.dataset_id
                                            ORDER BY (x.offering_cd=d.dataset_cd) DESC LIMIT 1) s ON TRUE
                         WHERE d.dataset_id=%s""", (dataset_id,)).fetchone()
    cnt = conn.execute("""SELECT verdict_cd verdict, coalesce(approval_cd,'대기') approval, count(*) n FROM rsch.dataset_document
                          WHERE dataset_id=%s GROUP BY 1,2""", (dataset_id,)).fetchall()
    cond, p = "", {"d": dataset_id}
    if verdict:
        cond += " AND dp.verdict_cd=%(v)s"
        p["v"] = verdict
    if approval:
        cond += " AND coalesce(dp.approval_cd,'대기')=%(a)s"
        p["a"] = approval
    rows = conn.execute(f"""SELECT dp.dataset_id, pb.source_key pmid, dp.verdict_cd verdict,
                                   concat_ws(' — ', dp.judge_reason_txt, dp.evidence_txt) reason, pb.summary_ko,
                                   concat_ws(' ', dp.judged_by_cd, '(' || dp.judge_model_nm || ')') reviewer, dp.judged_at reviewed_at,
                                   dp.judged_by_cd, dp.link_level_cd, dp.approval_cd approval, dp.approved_by, dp.approved_at, dp.found_at,
                                   pb.title, pb.venue_nm journal, pb.pub_yr pub_year, left(pb.abstract_txt, 600) abstract
                            FROM rsch.dataset_document dp JOIN rsch.document pb USING (document_id)
                            WHERE dp.dataset_id=%(d)s {cond} ORDER BY (dp.verdict_cd='확인' AND dp.approval_cd IS NULL) DESC,
                            pb.pub_dt DESC NULLS LAST, pb.pub_yr DESC NULLS LAST LIMIT 200""", p).fetchall()
    return {"dataset": ds, "rule": rule, "counts": cnt, "rows": rows}


@admin.put("/datasets/{dataset_id}/rule")
def rule_save(dataset_id: int, b: dict = Body(...), conn=Depends(_db)):
    r = P.rule_of(conn, dataset_id)
    yrs = int(b.get("years") or P.YEARS)
    if r:
        conn.execute("""UPDATE rsch.search_query SET query_txt=%s, criteria_txt=%s, author_cd='사람',
                        spec_json = coalesce(spec_json, '{}'::jsonb) || jsonb_build_object('recent_yrs', %s::int),
                        period_from_yr=%s, period_to_yr=%s WHERE query_id=%s""",
                     (b.get("query") or "", b.get("criteria"), yrs, P.year_from(yrs), P.year_from(1), r["query_id"]))
    else:
        cd = conn.execute("SELECT dataset_cd FROM meta.dataset WHERE dataset_id=%s", (dataset_id,)).fetchone()["dataset_cd"]
        st = conn.execute("SELECT query_set_cd FROM rsch.search_query WHERE is_active AND source_cd='PUBMED' LIMIT 1").fetchone()
        conn.execute("""INSERT INTO rsch.search_query (query_cd, query_set_cd, source_cd, author_cd, dataset_ids, query_txt, criteria_txt,
                        spec_json, period_from_yr, period_to_yr) VALUES (%s,%s,'PUBMED','사람',%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (query_set_cd, source_cd, query_cd) DO NOTHING""",
                     (f"D{dataset_id}", st["query_set_cd"] if st else "사람", [dataset_id], b.get("query") or "", b.get("criteria"),
                      Jsonb({"recent_yrs": yrs, "dataset_cd": cd}), P.year_from(yrs), P.year_from(1)))
    return {"ok": True}


@admin.post("/datasets/{dataset_id}/find")
def find(dataset_id: int, conn=Depends(_db)):
    try:
        n = P.find_candidates(conn, dataset_id)
    except ValueError as e:
        raise HTTPException(409, str(e))
    return {"added": n}


@admin.post("/datasets/{dataset_id}/ai-review")
def review(dataset_id: int, b: dict = Body(default={}), conn=Depends(_db)):
    try:
        n = P.ai_review(conn, dataset_id, int(b.get("limit") or 10))
    except AIError as e:
        _ai_fail(e)
    return {"reviewed": n}


@admin.post("/datasets/{dataset_id}/decide")
def decide(dataset_id: int, b: dict = Body(...), conn=Depends(_db)):
    pmids = [str(x) for x in b.get("pmids") or []]
    if not pmids:
        raise HTTPException(422, "대상 논문이 없습니다")
    try:
        P.set_verdict(conn, dataset_id, pmids, verdict=b.get("verdict"), approval=b.get("approval"), reason=b.get("reason"))
    except ValueError as e:
        raise HTTPException(409, str(e))
    return {"ok": True}

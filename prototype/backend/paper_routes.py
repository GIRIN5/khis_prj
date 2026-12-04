"""논문(PubMed) API + 대화형 AI 검색 (SFR-004 · SFR-011)"""
import re

import psycopg
from psycopg.types.json import Jsonb
from fastapi import APIRouter, Body, Depends, HTTPException
from psycopg.rows import dict_row

from backend.services import metadata as M
from backend.services import papers as P
from backend.services.ai_gateway import AIError, generate
from backend.core import config

router = APIRouter(prefix="/api/v2", tags=["papers"])
admin = APIRouter(prefix="/api/admin/papers", tags=["admin-papers"])


def _db():
    """주 DB 연결 (커넥션 풀, backend.core.db — 11/24 운영 구조)"""
    from backend.core.db import write_db
    yield from write_db()


def _ai_fail(e):
    raise HTTPException(503, {"message": str(e), "attempts": getattr(e, "attempts", [])})


@router.get("/papers")
def papers(q: str = "", years: int | None = None, limit: int = 20, offset: int = 0, linked: bool = False, conn=Depends(_db)):
    if linked:      # 연구정보 탭 (12/1): 포털 데이터로 연구했다고 판정된 논문만
        return P.search_linked(conn, q, min(limit, 50), offset)
    return P.search(conn, q, years, min(limit, 50), offset)


@router.get("/papers/{pmid}")
def paper(pmid: str, conn=Depends(_db)):
    a = P.detail(conn, pmid)
    if not a:
        raise HTTPException(404, "논문을 찾을 수 없습니다")
    return a


# ================================================================ 대화형 AI 검색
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
                                   concat_ws(' — ', dp.judge_reason_txt, dp.evidence_txt) reason, pb.oneline_ko ai_summary,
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

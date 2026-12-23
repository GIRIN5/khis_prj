"""논문(PubMed) API + 대화형 AI 검색 (SFR-004 · SFR-011)"""
import logging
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
    logging.getLogger("hdp.ai").warning("AI 호출 실패: %s", str(e)[:300])      # 원인은 로그에만
    raise HTTPException(503, {"message": "지금은 AI 기능을 사용할 수 없습니다. 잠시 후 다시 시도해 주세요."})


@router.get("/papers")
def papers(q: str = "", years: int | None = None, limit: int = 20, offset: int = 0, linked: bool = False, conn=Depends(_db)):
    if linked:      # 연구정보 탭 (12/1): 포털 데이터로 연구했다고 판정된 논문만
        return P.search_linked(conn, q, min(limit, 50), offset, similar=(offset == 0))   # 12/8: 결과 5건 미만이면 비슷한 논문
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
    ds = conn.execute("""SELECT coalesce(s.title, d.datst_cd) title, s.org_nm publisher, d.datst_cd dataset_code FROM hdp.mtdt_datst d
                         LEFT JOIN LATERAL (SELECT ttl title, inst_nm org_nm FROM hdp.srch_doc x WHERE x.datst_sn=d.datst_sn
                                            ORDER BY (x.pvsn_cd=d.datst_cd) DESC LIMIT 1) s ON TRUE
                         WHERE d.datst_sn=%s""", (dataset_id,)).fetchone()
    cnt = conn.execute("""SELECT jgmt_cd verdict, coalesce(aprv_cd,'대기') approval, count(*) n FROM hdp.rsch_datst_ltrt
                          WHERE datst_sn=%s GROUP BY 1,2""", (dataset_id,)).fetchall()
    cond, p = "", {"d": dataset_id}
    if verdict:
        cond += " AND dp.jgmt_cd=%(v)s"
        p["v"] = verdict
    if approval:
        cond += " AND coalesce(dp.aprv_cd,'대기')=%(a)s"
        p["a"] = approval
    rows = conn.execute(f"""SELECT dp.datst_sn dataset_id, pb.src_idntf_no pmid, dp.jgmt_cd verdict,
                                   concat_ws(' — ', dp.jgmt_rsn_cn, dp.bss_cn) reason, pb.smry_cn ai_summary,
                                   concat_ws(' ', dp.jgmt_mnbd_cd, '(' || dp.jgmt_mdl_nm || ')') reviewer, dp.jgmt_dt reviewed_at,
                                   dp.jgmt_mnbd_cd judged_by_cd, dp.lnkg_level_cd link_level_cd, dp.aprv_cd approval, dp.autzr_id approved_by, dp.aprv_dt approved_at, dp.lnkg_dt found_at,
                                   pb.ttl title, pb.ispl_nm journal, (pb.pblcn_yr)::int pub_year, left(pb.abst_cn, 600) abstract
                            FROM hdp.rsch_datst_ltrt dp JOIN hdp.rsch_ltrt pb USING (ltrt_sn)
                            WHERE dp.datst_sn=%(d)s {cond} ORDER BY (dp.jgmt_cd='확인' AND dp.aprv_cd IS NULL) DESC,
                            to_date(pb.pblcn_ymd, 'YYYYMMDD') DESC NULLS LAST, (pb.pblcn_yr)::int DESC NULLS LAST LIMIT 200""", p).fetchall()
    return {"dataset": ds, "rule": rule, "counts": cnt, "rows": rows}


@admin.put("/datasets/{dataset_id}/rule")
def rule_save(dataset_id: int, b: dict = Body(...), conn=Depends(_db)):
    r = P.rule_of(conn, dataset_id)
    yrs = int(b.get("years") or P.YEARS)
    if r:
        conn.execute("""UPDATE hdp.rsch_srch_cnd SET srch_cnd_cn=%s, jgmt_crtr_cn=%s, wrt_mnbd_cd='사람',
                        rul_inpt_cn = coalesce(rul_inpt_cn, '{}'::jsonb) || jsonb_build_object('recent_yrs', %s::int),
                        clct_bgng_yr=(%s)::text, clct_end_yr=(%s)::text WHERE srch_cnd_sn=%s""",
                     (b.get("query") or "", b.get("criteria"), yrs, P.year_from(yrs), P.year_from(1), r["query_id"]))
    else:
        cd = conn.execute("SELECT datst_cd dataset_cd FROM hdp.mtdt_datst WHERE datst_sn=%s", (dataset_id,)).fetchone()["dataset_cd"]
        st = conn.execute("SELECT srch_cnd_bndl_cd query_set_cd FROM hdp.rsch_srch_cnd WHERE (use_yn = 'Y') AND src_cd='PUBMED' LIMIT 1").fetchone()
        conn.execute("""INSERT INTO hdp.rsch_srch_cnd (srch_cnd_cd, srch_cnd_bndl_cd, src_cd, wrt_mnbd_cd, datst_sn_list, srch_cnd_cn, jgmt_crtr_cn,
                        rul_inpt_cn, clct_bgng_yr, clct_end_yr) VALUES (%s,%s,'PUBMED','사람',%s,%s,%s,%s,(%s)::text,(%s)::text)
                        ON CONFLICT (srch_cnd_bndl_cd, src_cd, srch_cnd_cd) DO NOTHING""",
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

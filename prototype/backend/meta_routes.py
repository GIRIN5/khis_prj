"""데이터셋(메타데이터) API - 연구자 검색·상세 / 관리자 등록·수정·버전·속성·검색 갱신 관리 (SFR-004 · SFR-047 · SFR-021)
DB 설계 v0.2: 검색 카드 = 제공(창구) 단위, 상세 = 데이터셋(실체) 단위 + 창구 선택(?offering_id=)"""
import psycopg
from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row

from backend.services import metadata as M
from backend.services import orgs as OG

from backend.services import search as SR
from backend.services import papers as P
from backend.core import config

router = APIRouter(prefix="/api/v2", tags=["datasets"])
admin = APIRouter(prefix="/api/admin/meta", tags=["admin-meta"])


def _db():
    """주 DB 연결 (커넥션 풀, backend.core.db — 11/24 운영 구조)"""
    from backend.core.db import write_db
    yield from write_db()


from backend.api.detail_extra import _event, _split  # noqa: F401
from backend.core import dbstd as std   # 12/7 DB 표준화: 동적 SET 절의 컬럼 이름 · 값 형식


# ================================================================ 연구자: 검색·상세
@router.get("/stats")
def stats(conn=Depends(_db)):
    r = conn.execute("""SELECT (SELECT count(*) FROM hdp.srch_doc) offerings,
                               (SELECT count(DISTINCT datst_sn) FROM hdp.srch_doc) datasets,
                               (SELECT count(DISTINCT inst_sn) FROM hdp.srch_doc) orgs,
                               (SELECT count(*) FROM hdp.mtdt_datst_artcl e JOIN hdp.mtdt_datst_tbl t USING (datst_tbl_sn)
                                  JOIN hdp.mtdt_datst d ON d.now_ver_sn=t.datst_ver_sn) elements,
                               (SELECT count(*) FROM hdp.v_rsch_rls_ltrt) linked_papers,
                               (SELECT count(*) FROM hdp.aply_utztn_aply WHERE stts_cd <> '작성중') applications""").fetchone()
    r["papers"] = conn.execute(f"SELECT count(*) n FROM pmd.pmd_article WHERE pub_year >= {P.year_from()}").fetchone()["n"] \
        if P.has_pmd(conn) else conn.execute("SELECT count(*) n FROM hdp.rsch_ltrt WHERE doc_type_cd='논문'").fetchone()["n"]
    r["paper_years"] = P.YEARS
    r["researchers"] = conn.execute("SELECT count(*) n FROM hdp.rsch_rscr").fetchone()["n"] \
        if conn.execute("SELECT to_regclass('hdp.rsch_rscr') IS NOT NULL ok").fetchone()["ok"] else 0
    return r


@router.get("/datasets")
def datasets(q: str = "", category: str = "", topic: str = "", org: str = "", access: str = "", channel: str = "",
             year_from: int | None = None, year_to: int | None = None, sort: str = "relevance", limit: int = 200, conn=Depends(_db)):
    if len(q.strip()) > 100:
        raise HTTPException(422, "검색어는 100자 이내로 입력해 주세요")
    if q.strip():
        _event(conn, "SEARCH", None, q[:500])
    return SR.search(conn, q, _split(category), _split(topic), _split(org), year_from, year_to, _split(access), sort, limit,
                    channel=_split(channel))


@router.get("/datasets/{dataset_id}")
def dataset_detail(dataset_id: int, version_id: int | None = None, offering_id: int | None = None, conn=Depends(_db)):
    d = conn.execute("SELECT datst_sn dataset_id, datst_cd dataset_cd, up_datst_sn parent_dataset_id, datst_knd_cd dataset_kind_cd, datst_se_cd category_cd, datst_type_cd dataset_type_cd, oper_stts_cd lifecycle_cd, now_ver_sn current_version_id, sou_lnkg_nm lv3_source_ref, reg_dt created_at, rgtr_id created_by FROM hdp.mtdt_datst WHERE datst_sn=%s", (dataset_id,)).fetchone()
    if not d or not d["current_version_id"]:
        raise HTTPException(404, "데이터셋을 찾을 수 없습니다")
    vid = version_id or d["current_version_id"]
    v = M.version_detail(conn, vid, offering_id=offering_id)
    if not v or v["dataset_id"] != dataset_id:
        raise HTTPException(404, "버전을 찾을 수 없습니다")
    if not version_id and v["offering"]:
        _event(conn, "VIEW", v["offering"]["offering_cd"])
        conn.execute("UPDATE hdp.srch_doc SET inq_cnt = inq_cnt + 1 WHERE pvsn_sn=%s", (v["offering_id"],))
    v.pop("sensitive_check", None)
    v.pop("sensitive", None)
    v["stat"] = conn.execute("""SELECT coalesce(sum(inq_cnt),0) view_cnt, coalesce(sum(aply_cnt),0) apply_cnt
                                FROM hdp.srch_doc WHERE datst_sn=%s""", (dataset_id,)).fetchone()
    v["versions"] = conn.execute("""SELECT datst_ver_sn dataset_version_id, ver_seq version_seq, stts_cd status, aplcn_bgng_dt valid_from,
                                    aplcn_end_dt valid_to, chg_cn change_note, coalesce(mdfcn_dt, reg_dt) updated_at
                                    FROM hdp.mtdt_datst_ver WHERE datst_sn=%s AND stts_cd IN ('적용','종료')
                                    ORDER BY ver_seq DESC""", (dataset_id,)).fetchall()
    v["papers"] = P.dataset_papers(conn, dataset_id, limit=10)     # 나머지는 /datasets/{id}/papers 로 나눠 받음 (전체를 한 번에 주면 수 MB)
    v["paper_counts"] = P.dataset_paper_counts(conn, dataset_id)
    v["researchers"] = P.dataset_researchers(conn, dataset_id)
    v["related"] = conn.execute("""SELECT DISTINCT ON (s.datst_sn) s.datst_sn dataset_id, s.pvsn_sn offering_id, s.ttl title, s.inst_nm org_name, s.datst_se_cd category,
                                          (s.clct_bgng_yr)::int temporal_start, (s.clct_end_yr)::int temporal_end, s.thss_cnt paper_cnt
                                   FROM hdp.srch_doc s JOIN hdp.mtdt_datst x ON x.datst_sn = s.datst_sn
                                   WHERE s.inst_sn = (SELECT inst_sn org_id FROM hdp.srch_doc WHERE datst_sn=%s LIMIT 1)
                                     AND s.datst_sn <> %s AND x.up_datst_sn IS NULL AND x.datst_sn IS DISTINCT FROM %s
                                   ORDER BY s.datst_sn""", (dataset_id, dataset_id, d["parent_dataset_id"])).fetchall()
    v["related"] = sorted(v["related"], key=lambda r: -(r["paper_cnt"] or 0))[:3]
    v["is_current"] = vid == d["current_version_id"]
    return v


@router.get("/researchers")
def researchers(q: str = "", limit: int = 12, conn=Depends(_db)):
    return P.researcher_search(conn, q, min(limit, 50))


@router.get("/researchers/{researcher_id}")
def researcher(researcher_id: int, conn=Depends(_db)):
    r = P.researcher_detail(conn, researcher_id)
    if not r:
        raise HTTPException(404, "연구자를 찾을 수 없습니다")
    return r


@router.get("/elements")
def elements(q: str, limit: int = 200, conn=Depends(_db)):
    """Lv2 항목 검색 (현재 적용 버전의 항목정의서)"""
    like = f"%{q}%"
    return conn.execute("""SELECT d.datst_sn dataset_id, coalesce(s.title, d.datst_cd) title, o.inst_nm org_name, t.tbl_eng_nm table_name,
                                  t.tbl_korn_nm table_name_ko, e.col_nm column_name, e.col_korn_nm column_name_ko, e.expln_cn description,
                                  e.data_frm_nm data_type, CASE WHEN (e.pvsn_yn = 'Y') = FALSE THEN '제공불가' ELSE '제공' END provide_yn,
                                  cs.cd_group_nm code_set_name, cs.cd_group_sn code_set_id, cs.src_nm system_name
                           FROM hdp.mtdt_datst_artcl e JOIN hdp.mtdt_datst_tbl t USING (datst_tbl_sn)
                           JOIN hdp.mtdt_datst d ON d.now_ver_sn=t.datst_ver_sn
                           JOIN hdp.mtdt_datst_ver v ON v.datst_ver_sn=d.now_ver_sn
                           LEFT JOIN LATERAL (SELECT ttl title FROM hdp.srch_doc x WHERE x.datst_sn=d.datst_sn ORDER BY pvsn_sn LIMIT 1) s ON TRUE
                           LEFT JOIN hdp.com_inst o ON o.inst_sn=v.pvsn_inst_sn
                           LEFT JOIN hdp.com_cd_group cs ON cs.cd_group_sn=e.cd_group_sn
                           WHERE e.col_korn_nm ILIKE %(l)s OR e.col_nm ILIKE %(l)s OR e.expln_cn ILIKE %(l)s
                              OR t.tbl_korn_nm ILIKE %(l)s
                           ORDER BY d.datst_sn, t.tbl_seq, e.artcl_seq LIMIT %(n)s""", {"l": like, "n": limit}).fetchall()


# ================================================================ 관리자: 데이터셋·버전
def _ve(e):
    raise HTTPException(409, str(e))


def _hold_response(conn, e, note=None):
    rid = M.log_hold(conn, e, note)
    return JSONResponse(status_code=409, content={"detail": str(e), "hold": True, "refresh_id": rid,
                                                  "tests": [{k: t[k] for k in ("case_cd", "query_txt", "expected_cnt", "actual_cnt", "is_pass",
                                                                               "is_blocking")} for t in e.tests]})


ADMIN_DS_SQL = """
    SELECT d.datst_sn dataset_id, d.datst_cd dataset_code, d.datst_se_cd category, d.datst_type_cd dataset_type, d.datst_knd_cd dataset_kind,
           d.up_datst_sn parent_dataset_id, d.oper_stts_cd lifecycle, d.now_ver_sn current_version_id,
           coalesce(s.title, (SELECT m.vl_cn value_txt FROM hdp.mtdt_vl m JOIN hdp.mtdt_atrb a USING (atrb_sn)
                              WHERE m.datst_ver_sn = coalesce(d.now_ver_sn, (SELECT max(datst_ver_sn) FROM hdp.mtdt_datst_ver x
                                                                                          WHERE x.datst_sn=d.datst_sn))
                                AND a.atrb_cd='DS_TITLE' AND m.vl_cn IS NOT NULL ORDER BY m.pvsn_sn NULLS FIRST LIMIT 1)) title,
           o.inst_nm org_name,
           (SELECT string_agg(DISTINCT x.aply_mth_cd, ',') FROM hdp.mtdt_pvsn x WHERE x.datst_sn=d.datst_sn) access_cds,
           (SELECT json_agg(json_build_object('id', x.pvsn_sn, 'cd', x.pvsn_cd, 'channel', xc.cnter_cd, 'status', x.stts_cd)
                   ORDER BY x.pvsn_sn) FROM hdp.mtdt_pvsn x JOIN hdp.mtdt_ctlg xc USING (ctlg_sn) WHERE x.datst_sn=d.datst_sn) offerings,
           (SELECT json_agg(json_build_object('id', v.datst_ver_sn, 'seq', v.ver_seq, 'status', v.stts_cd,
                   'updated_at', coalesce(v.mdfcn_dt, v.reg_dt), 'sensitive', jsonb_array_length(coalesce(v.prvc_insp_cn->'items','[]'::jsonb)))
                   ORDER BY v.ver_seq DESC) FROM hdp.mtdt_datst_ver v WHERE v.datst_sn=d.datst_sn) versions,
           (SELECT count(*) FROM hdp.rsch_datst_ltrt p WHERE p.datst_sn=d.datst_sn AND p.jgmt_cd='확인' AND p.aprv_cd IS NULL) papers_wait
    FROM hdp.mtdt_datst d
    LEFT JOIN LATERAL (SELECT ttl title FROM hdp.srch_doc x WHERE x.datst_sn=d.datst_sn ORDER BY (x.pvsn_cd = d.datst_cd) DESC LIMIT 1) s ON TRUE
    LEFT JOIN hdp.mtdt_datst_ver cv ON cv.datst_ver_sn=coalesce(d.now_ver_sn,
                                         (SELECT max(datst_ver_sn) FROM hdp.mtdt_datst_ver x WHERE x.datst_sn=d.datst_sn))
    LEFT JOIN hdp.com_inst o ON o.inst_sn=cv.pvsn_inst_sn
    ORDER BY d.datst_sn"""


@admin.get("/datasets")
def admin_datasets(status: str = "", q: str = "", conn=Depends(_db)):
    rows = conn.execute(ADMIN_DS_SQL).fetchall()
    for r in rows:
        cds = (r.pop("access_cds") or "LINK").split(",")
        r["access_type"] = M.ACCESS_KO["PORTAL" if "PORTAL" in cds else "LINK"]
    if q:
        rows = [r for r in rows if q.lower() in f"{r['title']} {r['org_name']} {r['dataset_code']}".lower()]
    if status:
        rows = [r for r in rows if any(v["status"] == status for v in r["versions"] or [])]
    return rows


@admin.get("/queue")
def queue(conn=Depends(_db)):
    """처리할 일: 검증·승인 대기 버전, 민감정보 알림, 논문 승인 대기, 검색 갱신 보류"""
    return {
        "versions": conn.execute("""SELECT v.datst_ver_sn dataset_version_id, v.datst_sn dataset_id, v.ver_seq version_seq, v.stts_cd status,
                                           coalesce(s.title, d.datst_cd) title, coalesce(v.mdfcn_dt, v.reg_dt) updated_at,
                                           v.mdfr_id updated_by, d.datst_cd dataset_code, jsonb_array_length(coalesce(v.prvc_insp_cn->'items','[]'::jsonb)) sensitive
                                    FROM hdp.mtdt_datst_ver v JOIN hdp.mtdt_datst d USING (datst_sn)
                                    LEFT JOIN LATERAL (SELECT ttl title FROM hdp.srch_doc x WHERE x.datst_sn=d.datst_sn LIMIT 1) s ON TRUE
                                    WHERE v.stts_cd IN ('작성','검증','승인','반려') ORDER BY coalesce(v.mdfcn_dt, v.reg_dt) DESC""").fetchall(),
        "papers": conn.execute("""SELECT p.datst_sn dataset_id, coalesce(s.title, d.datst_cd) title, count(*) FILTER (WHERE p.jgmt_cd='미검수') unreviewed,
                                         count(*) FILTER (WHERE p.jgmt_cd='확인' AND p.aprv_cd IS NULL) waiting
                                  FROM hdp.rsch_datst_ltrt p JOIN hdp.mtdt_datst d USING (datst_sn)
                                  LEFT JOIN LATERAL (SELECT ttl title FROM hdp.srch_doc x WHERE x.datst_sn=d.datst_sn LIMIT 1) s ON TRUE
                                  GROUP BY 1,2 HAVING count(*) FILTER (WHERE p.jgmt_cd='미검수' OR (p.jgmt_cd='확인' AND p.aprv_cd IS NULL)) > 0
                                  ORDER BY waiting DESC""").fetchall(),
        "search_holds": search_holds_rows(conn),
        "orgs_pending": OG.pending_count(conn)}


@admin.get("/options")
def options(conn=Depends(_db)):
    return {"catalogs": conn.execute("SELECT ctlg_sn catalog_id, ctlg_cd catalog_code, ttl title, cnter_cd channel_cd FROM hdp.mtdt_ctlg ORDER BY ctlg_sn").fetchall(),
            "orgs": conn.execute("SELECT inst_sn org_id, inst_nm org_name, inst_type_cd org_type FROM hdp.com_inst ORDER BY inst_nm").fetchall(),
            "categories": ["공공", "임상", "R&D"], "access_types": ["포털신청", "링크연결"], "provider_types": ["결합", "단독", "공통"],
            "docs": conn.execute("""SELECT sou_doc_sn doc_id, file_nm file_name, doc_knd_cd doc_type, (doc_yr)::int doc_year FROM hdp.mtdt_sou_doc
                                    ORDER BY sou_doc_sn DESC LIMIT 300""").fetchall()}


@admin.post("/datasets")
def create_dataset(b: dict = Body(...), conn=Depends(_db)):
    """새 데이터셋 + 제공 1건 (+ 1번 버전 '작성' 상태)"""
    if b.get("provider_org_id"):            # 등록 화면 기관 칸: 기존 기관을 골랐으면 그 이름으로
        r = conn.execute("SELECT inst_nm org_nm FROM hdp.com_inst WHERE inst_sn=%s AND (use_yn = 'Y')", (b["provider_org_id"],)).fetchone()
        if not r:
            raise HTTPException(422, "고른 기관을 찾을 수 없습니다")
        b["provider"] = r["org_nm"]
    elif b.get("new_org"):
        b["provider"] = (b["new_org"].get("display_nm") or "").strip()
    need = [k for k in ("dataset_code", "catalog_id", "title", "provider") if not b.get(k)]
    if need:
        raise HTTPException(422, f"필수 입력 누락: {', '.join(need)}")
    with conn.transaction():
        if conn.execute("SELECT 1 FROM hdp.mtdt_datst WHERE datst_cd=%s UNION ALL SELECT 1 FROM hdp.mtdt_pvsn WHERE pvsn_cd=%s",
                        (b["dataset_code"], b["dataset_code"])).fetchone():
            raise HTTPException(409, "같은 데이터셋 코드가 있습니다")
        did = conn.execute("""INSERT INTO hdp.mtdt_datst (datst_cd, datst_se_cd, datst_type_cd, rgtr_id)
                              VALUES (%s,%s,%s,'관리자') RETURNING datst_sn dataset_id""",
                           (b["dataset_code"], b.get("category") or "임상", b.get("dataset_type"))).fetchone()["dataset_id"]
        conn.execute("""INSERT INTO hdp.mtdt_pvsn (pvsn_cd, datst_sn, ctlg_sn, pvsn_type_cd, aply_mth_cd, acs_url_addr, rgtr_id)
                        VALUES (%s,%s,%s,%s,%s,%s,'관리자')""",   # 창구는 카탈로그가 정함 (11/17 #6)
                     (b["dataset_code"], did, b["catalog_id"], b.get("provider_type") or "단독",
                      M.ACCESS_CD.get(b.get("access_type") or "링크연결", "LINK"), b.get("access_url")))
        if b.get("provider_org_id"):
            org = int(b["provider_org_id"])
        elif b.get("new_org"):
            try:
                org = OG.create(conn, dict(b["new_org"], raw_nm=b["new_org"].get("raw_nm")), user="관리자")
            except OG.OrgError as e:
                raise HTTPException(422, str(e))
        else:
            org = M.ensure_org(conn, b["provider"], user="관리자", source=f"데이터셋 등록 {b['dataset_code']}")
        vid = conn.execute("""INSERT INTO hdp.mtdt_datst_ver (datst_sn, ver_seq, std_ver_sn, pvsn_inst_sn, stts_cd,
                              rgtr_id, mdfr_id, chg_cn) VALUES (%s,1,%s,%s,'작성','관리자','관리자','신규 등록')
                              RETURNING datst_ver_sn dataset_version_id""", (did, M.profile_id(conn), org)).fetchone()["dataset_version_id"]
        a = {x["attr_cd"]: x["attribute_id"] for x in M.attrs(conn)}
        M.save_values(conn, vid, [{"attribute_id": a["DS_TITLE"], "value": b["title"], "value_origin": "원문"},
                                  {"attribute_id": a["DS_PUBLISHER"], "value": b["provider"], "value_origin": "가공"}])
        M.audit(conn, "dataset", did, "등록", after={k: b.get(k) for k in ("dataset_code", "title", "provider", "catalog_id")})
    return {"dataset_id": did, "dataset_version_id": vid}


@admin.put("/datasets/{dataset_id}")
def update_dataset(dataset_id: int, b: dict = Body(...), conn=Depends(_db)):
    dcols = {"category": "category_cd", "dataset_type": "dataset_type_cd", "lifecycle": "lifecycle_cd"}
    sets = {dcols[k]: b[k] for k in dcols if k in b}
    ocols = {k: b[k] for k in ("catalog_id", "access_url") if k in b}
    if "access_type" in b:
        ocols["access_type_cd"] = M.ACCESS_CD.get(b["access_type"], b["access_type"])
    with conn.transaction():
        if sets:
            conn.execute(f"UPDATE hdp.mtdt_datst SET {std.set_sql('meta.dataset', sets)} WHERE datst_sn=%s", [*sets.values(), dataset_id])
        if ocols:
            oid = b.get("offering_id") or M.main_offering(conn, dataset_id)
            conn.execute(f"UPDATE hdp.mtdt_pvsn SET {std.set_sql('meta.offering', ocols)}, mdfcn_dt=now(), mdfr_id='관리자' WHERE pvsn_sn=%s",
                         [*ocols.values(), oid])
        M.audit(conn, "dataset", dataset_id, "수정", after={k: str(v) for k, v in b.items()})
    try:
        M.refresh_search(conn, [dataset_id], f"데이터셋 {dataset_id} 기본 정보 수정")
    except RuntimeError as e:
        raise HTTPException(500, str(e))
    return {"ok": True}


@admin.post("/datasets/{dataset_id}/versions")
def new_version(dataset_id: int, b: dict = Body(default={}), conn=Depends(_db)):
    with conn.transaction():
        vid = M.copy_version(conn, dataset_id, note=b.get("note"))
    return {"dataset_version_id": vid}


@admin.get("/versions/{version_id}")
def version_get(version_id: int, conn=Depends(_db)):
    v = M.version_detail(conn, version_id, public=False)
    if not v:
        raise HTTPException(404)
    v["attrs"] = M.attrs(conn)
    v["orgs"] = conn.execute("SELECT inst_sn org_id, inst_nm org_name FROM hdp.com_inst ORDER BY inst_nm").fetchall()
    cur = conn.execute("SELECT now_ver_sn current_version_id FROM hdp.mtdt_datst WHERE datst_sn=%s", (v["dataset_id"],)).fetchone()["current_version_id"]
    if cur and cur != version_id:   # 현재 적용본과 달라진 속성 표시
        old = {(x["attribute_id"], x["value_seq"]): x["value"] for x in M.version_values(conn, cur, v["offering_id"])}
        new = {(x["attribute_id"], x["value_seq"]): x["value"] for x in M.version_values(conn, version_id, v["offering_id"])}
        v["changed"] = sorted({k[0] for k in set(old) | set(new) if old.get(k) != new.get(k)})
    else:
        v["changed"] = []
    return v


@admin.put("/versions/{version_id}/values")
def version_values(version_id: int, b: dict = Body(...), conn=Depends(_db)):
    try:
        with conn.transaction():
            r = M.save_values(conn, version_id, b.get("rows") or [], user=b.get("user") or "관리자")
            if "provider_org_id" in b or "change_note" in b:
                conn.execute("""UPDATE hdp.mtdt_datst_ver SET pvsn_inst_sn=coalesce(%s, pvsn_inst_sn),
                                chg_cn=coalesce(%s, chg_cn) WHERE datst_ver_sn=%s""",
                             (b.get("provider_org_id"), b.get("change_note"), version_id))
    except ValueError as e:
        _ve(e)
    return r


@admin.post("/versions/{version_id}/status")
def version_status(version_id: int, b: dict = Body(...), conn=Depends(_db)):
    """적용(apply)은 검색 시험을 통과해야 반영. 실패하면 409 + hold=true (버전은 '승인' 그대로).
    force=true + reason 이면 실패를 알고도 강제 적용 (기록 남음)"""
    force = bool(b.get("force"))
    if force and not (b.get("reason") or "").strip():
        raise HTTPException(422, "강제 적용 사유를 입력하세요")
    try:
        with conn.transaction():
            st = M.set_status(conn, version_id, b.get("action"), user=b.get("user") or "관리자", reason=b.get("reason"), force=force)
            if force and b.get("action") == "apply":   # 이번 갱신 + 이 데이터셋의 열린 보류를 함께 '처리됨'으로
                did = conn.execute("SELECT datst_sn dataset_id FROM hdp.mtdt_datst_ver WHERE datst_ver_sn=%s", (version_id,)).fetchone()["dataset_id"]
                conn.execute("""UPDATE hdp.srch_updt_hstry SET prcs_cn=%s, prcr_id=%s, prcs_dt=now()
                                WHERE prcs_dt IS NULL AND (updt_sn=(SELECT max(updt_sn) FROM hdp.srch_updt_hstry)
                                      OR (stts_cd='보류' AND %s = ANY(datst_sn_list)))""",
                             (f"강제 적용: {b.get('reason')}", b.get("user") or "관리자", did))
    except M.SearchHold as e:
        return _hold_response(conn, e, f"버전 {version_id}")
    except ValueError as e:
        _ve(e)
    return {"status": st}


@admin.delete("/versions/{version_id}")
def version_delete(version_id: int, conn=Depends(_db)):
    v = conn.execute("SELECT datst_ver_sn dataset_version_id, datst_sn dataset_id, ver_seq version_no, std_ver_sn profile_id, load_sn batch_id, pvsn_inst_sn provider_org_id, stts_cd status_cd, rjct_rsn_cn reject_reason_txt, prvc_insp_cn sensitive_check, aplcn_bgng_dt valid_from_at, aplcn_end_dt valid_to_at, chg_cn change_txt, reg_dt created_at, rgtr_id created_by, mdfcn_dt updated_at, mdfr_id updated_by FROM hdp.mtdt_datst_ver WHERE datst_ver_sn=%s", (version_id,)).fetchone()
    if not v or v["status_cd"] not in ("작성", "반려"):
        raise HTTPException(409, "작성·반려 상태의 버전만 지울 수 있습니다")
    if conn.execute("SELECT 1 FROM hdp.aply_trgt WHERE datst_ver_sn=%s", (version_id,)).fetchone():
        raise HTTPException(409, "신청서가 가리키는 버전은 지울 수 없습니다")
    with conn.transaction():
        conn.execute("DELETE FROM hdp.mtdt_vl WHERE datst_ver_sn=%s", (version_id,))
        conn.execute("DELETE FROM hdp.mtdt_datst_artcl WHERE datst_tbl_sn IN (SELECT datst_tbl_sn table_id FROM hdp.mtdt_datst_tbl WHERE datst_ver_sn=%s)",
                     (version_id,))
        conn.execute("DELETE FROM hdp.mtdt_datst_tbl WHERE datst_ver_sn=%s", (version_id,))
        conn.execute("DELETE FROM hdp.mtdt_datst_ver WHERE datst_ver_sn=%s", (version_id,))
        left = conn.execute("SELECT count(*) n FROM hdp.mtdt_datst_ver WHERE datst_sn=%s", (v["dataset_id"],)).fetchone()["n"]
        if not left:   # 버전이 하나도 안 남으면 데이터셋·제공도 정리 (새로 등록하다 그만둔 경우)
            conn.execute("DELETE FROM hdp.srch_doc WHERE datst_sn=%s", (v["dataset_id"],))
            conn.execute("DELETE FROM hdp.rsch_datst_ltrt WHERE datst_sn=%s", (v["dataset_id"],))
            conn.execute("UPDATE hdp.rsch_srch_cnd SET datst_sn_list = array_remove(datst_sn_list, %s) WHERE %s = ANY(datst_sn_list)",
                         (v["dataset_id"], v["dataset_id"]))
            conn.execute("DELETE FROM hdp.mtdt_datst_jgmt WHERE pvsn_sn IN (SELECT pvsn_sn offering_id FROM hdp.mtdt_pvsn WHERE datst_sn=%s)",
                         (v["dataset_id"],))
            conn.execute("DELETE FROM hdp.mtdt_pvsn WHERE datst_sn=%s", (v["dataset_id"],))
            conn.execute("DELETE FROM hdp.mtdt_datst WHERE datst_sn=%s", (v["dataset_id"],))
        M.audit(conn, "dataset_version", version_id, "삭제", before={"dataset_id": v["dataset_id"], "version_no": v["version_no"]})
    return {"ok": True}


# ================================================================ 관리자: 기관 관리 (기관 확인 관문 — 11/27)
def _org_err(e):
    raise HTTPException(422 if isinstance(e, OG.OrgError) else 409, str(e))


def _refresh_orgs(conn, ds, note):
    if not ds:
        return None
    try:
        r = M.refresh_search(conn, ds, note)
        return r.get("status_cd")
    except RuntimeError as e:
        return f"검색 갱신 실패: {e}"


@admin.get("/orgs")
def org_list(status: str = "", q: str = "", conn=Depends(_db)):
    try:
        return OG.list_orgs(conn, status, q)
    except OG.OrgError as e:
        _org_err(e)


@admin.get("/orgs/lookup")
def org_lookup(q: str = "", conn=Depends(_db)):
    return OG.lookup(conn, q)


@admin.get("/orgs/{org_id}")
def org_detail(org_id: int, conn=Depends(_db)):
    try:
        r = OG.detail(conn, org_id)
    except OG.OrgError as e:
        _org_err(e)
    if not r:
        raise HTTPException(404)
    r["all_orgs"] = conn.execute("SELECT inst_sn org_id, inst_nm org_nm, fndn_se_cd found_type_cd FROM hdp.com_inst WHERE (use_yn = 'Y') AND inst_sn <> %s ORDER BY inst_nm",
                                 (org_id,)).fetchall()
    return r


@admin.post("/orgs/{org_id}/confirm")
def org_confirm(org_id: int, b: dict = Body(...), conn=Depends(_db)):
    try:
        with conn.transaction():
            r = OG.confirm(conn, org_id, b, user=b.get("user") or "관리자")
    except (OG.OrgError, psycopg.errors.UniqueViolation) as e:
        _org_err(e)
    r["search"] = _refresh_orgs(conn, OG.datasets_of(conn, [org_id]), f"기관 확정 #{org_id}") if r["renamed"] else None
    return r


@admin.post("/orgs/{org_id}/merge")
def org_merge(org_id: int, b: dict = Body(...), conn=Depends(_db)):
    if not b.get("target_org_id"):
        raise HTTPException(422, "합칠 기관을 고르세요")
    try:
        with conn.transaction():
            r = OG.merge(conn, org_id, int(b["target_org_id"]), user=b.get("user") or "관리자", reason=b.get("reason") or "")
    except (OG.OrgError, psycopg.errors.UniqueViolation) as e:
        _org_err(e)
    r["search"] = _refresh_orgs(conn, r["datasets"], f"기관 합침 #{org_id} → #{b['target_org_id']}")
    return r


@admin.post("/orgs")
def org_create(b: dict = Body(...), conn=Depends(_db)):
    try:
        with conn.transaction():
            oid = OG.create(conn, b, user=b.get("user") or "관리자")
    except (OG.OrgError, psycopg.errors.UniqueViolation) as e:
        _org_err(e)
    return {"org_id": oid}


# ================================================================ 관리자: 검색 문서 갱신 · 시험
@admin.post("/search-index")
def search_index(b: dict = Body(default={}), conn=Depends(_db)):
    try:
        run = M.refresh_search(conn, None, "관리자 전체 갱신", b.get("user") or "관리자", force=bool(b.get("force")))
    except RuntimeError as e:
        raise HTTPException(500, str(e))
    if run["status_cd"] == "보류":
        return {"message": f"검색 시험 실패로 보류 (화면은 이전 그대로): {', '.join(run['fail_cases'] or [])} — 처리할 일에서 확인", "run": run}
    msg = f"검색 문서 {run['doc_cnt']}건 갱신 · 시험 통과 {run['pass_cnt']}건" + (
        f" (참고 케이스 실패 {', '.join(run['fail_cases'])})" if run["fail_cases"] else "")
    try:
        e = SR.embed_search_index(conn, only_missing=not b.get("all"))
        msg += f" · 의미검색 임베딩 {e}건"
    except Exception as ex:  # noqa: BLE001
        msg += f" · 의미검색 임베딩은 실패: {str(ex)[:150]}"
    return {"message": msg, "run": run}


def search_holds_rows(conn):
    # 실패 케이스별 결과는 갱신 기록의 실패 내용(fail_txt)에서 읽음 (11/17 #3 — 시험 실행 기록 표 없음)
    return conn.execute("""SELECT r.updt_sn refresh_id, r.scp_cn scope_txt, r.datst_sn_list dataset_ids, r.updt_rsn_cn trigger_txt, r.bgng_dt started_at, r.end_dt finished_at, r.stts_cd status_cd, r.srch_doc_cnt doc_cnt, r.pass_case_cnt pass_cnt, r.fail_case_cnt fail_cnt, r.fail_case_cd_list fail_cases, r.fail_cn fail_txt, (r.frc_rflt_yn = 'Y') is_forced, r.rqstr_id requested_by, r.err_cn error_txt, r.prcs_cn resolved_txt, r.prcr_id resolved_by, r.prcs_dt resolved_at, (SELECT json_agg(json_build_object('case', c.test_case_cd, 'query', c.srwrd_cn, 'expected', c.expt_nocs,
                                     'actual', (regexp_match(r.fail_cn, c.test_case_cd || ' .*?실제 (\\d+)'))[1]::int, 'blocking', (c.shtot_yn = 'Y'))
                                     ORDER BY c.test_case_cd)
                                     FROM hdp.srch_test_case c WHERE c.test_case_cd = ANY(r.fail_case_cd_list)) fails
                           FROM hdp.srch_updt_hstry r WHERE r.stts_cd IN ('보류','실패') AND r.prcs_dt IS NULL
                           ORDER BY r.updt_sn DESC""").fetchall()


@admin.get("/search")
def search_admin(conn=Depends(_db)):
    """검색 관리: 갱신 기록 · 보류 · 시험 케이스(정답지) · 점수"""
    return {"holds": search_holds_rows(conn),
            "runs": conn.execute("SELECT updt_sn refresh_id, scp_cn scope_txt, datst_sn_list dataset_ids, updt_rsn_cn trigger_txt, bgng_dt started_at, end_dt finished_at, stts_cd status_cd, srch_doc_cnt doc_cnt, pass_case_cnt pass_cnt, fail_case_cnt fail_cnt, fail_case_cd_list fail_cases, fail_cn fail_txt, (frc_rflt_yn = 'Y') is_forced, rqstr_id requested_by, err_cn error_txt, prcs_cn resolved_txt, prcr_id resolved_by, prcs_dt resolved_at FROM hdp.srch_updt_hstry ORDER BY updt_sn DESC LIMIT 30").fetchall(),
            "cases": conn.execute("""SELECT c.test_case_cd case_cd, c.case_type_cd, c.srwrd_cn query_txt, c.fltr_cn filters, c.expt_nocs expected_cnt, c.expt_pvsn_cd_list expected_cds, c.src_cn source_txt, c.crtr_data_cd snapshot_cd, to_date(c.acrd_ymd, 'YYYYMMDD') agreed_dt, (c.use_yn = 'Y') is_active, (c.shtot_yn = 'Y') is_blocking, c.rmrk_cn note_txt, (SELECT row_to_json(t) FROM (SELECT e.actual_cnt, e.is_pass, now() run_at FROM hdp.eval_tests() e
                                     WHERE e.case_cd=c.test_case_cd) t) last FROM hdp.srch_test_case c ORDER BY test_case_cd""").fetchall(),
            "weights": conn.execute("SELECT srch_artcl_cd field_cd, artcl_nm field_nm, wgvl_scr weight_num FROM hdp.srch_wgvl ORDER BY wgvl_scr DESC").fetchall(),
            "schedule": config.NIGHTLY_REFRESH_AT}


@admin.post("/search/holds/{refresh_id}/resolve")
def hold_resolve(refresh_id: int, b: dict = Body(...), conn=Depends(_db)):
    if not (b.get("note") or "").strip():
        raise HTTPException(422, "처리 내용을 입력하세요")
    conn.execute("UPDATE hdp.srch_updt_hstry SET prcs_cn=%s, prcr_id=%s, prcs_dt=now() WHERE updt_sn=%s",
                 (b["note"], b.get("user") or "관리자", refresh_id))
    return {"ok": True}


@admin.put("/search/cases/{case_cd}")
def case_update(case_cd: str, b: dict = Body(...), conn=Depends(_db)):
    """정답지 수정 (의정원 합의 후). 기대 건수·목록·차단 여부·사용 여부·비고"""
    old = conn.execute("SELECT test_case_cd case_cd, case_type_cd, srwrd_cn query_txt, fltr_cn filters, expt_nocs expected_cnt, expt_pvsn_cd_list expected_cds, src_cn source_txt, crtr_data_cd snapshot_cd, to_date(acrd_ymd, 'YYYYMMDD') agreed_dt, (use_yn = 'Y') is_active, (shtot_yn = 'Y') is_blocking, rmrk_cn note_txt FROM hdp.srch_test_case WHERE test_case_cd=%s", (case_cd,)).fetchone()
    if not old:
        raise HTTPException(404)
    cols = {k: b[k] for k in ("expected_cnt", "expected_cds", "is_blocking", "is_active", "note_txt", "agreed_dt", "snapshot_cd") if k in b}
    if not cols:
        return {"ok": True}
    with conn.transaction():
        conn.execute(f"UPDATE hdp.srch_test_case SET {std.set_sql('srch.test_case', cols)} WHERE test_case_cd=%s", [*cols.values(), case_cd])
        M.audit(conn, "test_case", 0, "수정", before={k: str(old[k]) for k in cols}, after={k: str(v) for k, v in cols.items()},
                user=b.get("user") or "관리자", field=case_cd)
    return {"ok": True}


@admin.post("/search/cases")
def case_add(b: dict = Body(...), conn=Depends(_db)):
    if not b.get("case_cd") or not b.get("query_txt"):
        raise HTTPException(422, "케이스 코드와 검색어는 필수입니다")
    conn.execute("""INSERT INTO hdp.srch_test_case (test_case_cd, case_type_cd, srwrd_cn, expt_nocs, expt_pvsn_cd_list, src_cn, shtot_yn, rmrk_cn)
                    VALUES (%s,%s,%s,%s,%s,%s,CASE (%s)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END,%s)""",
                 (b["case_cd"], b.get("case_type") or "회귀", b["query_txt"], b.get("expected_cnt"), b.get("expected_cds"),
                  b.get("source_txt") or "관리자 등록", bool(b.get("is_blocking", True)), b.get("note_txt")))
    return {"ok": True}


@admin.post("/search/run-tests")
def run_tests(conn=Depends(_db)):
    conn.execute("CALL hdp.run_tests('관리자 수동 시험')")     # 갱신 기록에 상태 '시험' 1행 (실패 내용 포함)
    return conn.execute("""SELECT e.*, c.srwrd_cn query_txt, c.expt_nocs expected_cnt, now() run_at FROM hdp.eval_tests() e JOIN hdp.srch_test_case c ON c.test_case_cd = e.case_cd
                           ORDER BY e.case_cd""").fetchall()


# ================================================================ 관리자: 표준 항목(속성) 관리 - 11/04 '관리자가 항목 추가·관리'
@admin.get("/attributes")
def attributes(conn=Depends(_db)):
    rows = M.attrs(conn, active_only=False)
    use = {r["attribute_id"]: r["n"] for r in conn.execute("""SELECT atrb_sn attribute_id, count(DISTINCT datst_ver_sn) n FROM hdp.mtdt_vl
                                                               WHERE stsf_stts_cd='확보' GROUP BY 1""")}
    for r in rows:
        r["used"] = use.get(r["attribute_id"], 0)
    prof = conn.execute("""SELECT p.std_ver_sn profile_id, p.std_nm profile_nm, p.ver_nm version_txt, to_date(p.pblcn_ymd, 'YYYYMMDD') released_dt, p.stts_cd status_cd, p.chg_cn change_txt, p.mng_inst_sn owner_org_id, p.orgtxt_url_addr source_url, p.std_ver_sn profile_ver_id, p.stts_cd status, p.std_nm profile_name, p.ver_nm ver_major, '' ver_minor
                           FROM hdp.mtdt_std_ver p ORDER BY std_ver_sn DESC""").fetchall()
    for p in prof:      # 화면 표시 '{profile_name} {ver_major}.{ver_minor}' 호환
        p["ver_major"], p["ver_minor"] = p["version_txt"], ""
    sets = conn.execute("""SELECT cs.cd_group_sn code_set_id, cs.cd_group_nm code_set_name, cs.src_nm system_name FROM hdp.com_cd_group cs
                           WHERE cs.src_type_cd IN ('LV1_VOCAB','PORTAL')
                           ORDER BY cs.cd_group_sn""").fetchall()
    hist = conn.execute("""SELECT chg_hstry_sn hist_id, chg_se_cd action, chg_aftr_cn after_json, chg_dt changed_at FROM hdp.com_chg_hstry
                           WHERE trgt_tbl_nm IN ('attribute','profile_attribute') ORDER BY chg_hstry_sn DESC LIMIT 30""").fetchall()
    return {"attributes": rows, "profiles": prof, "code_sets": sets, "history": hist}


@admin.post("/attributes")
def attribute_add(b: dict = Body(...), conn=Depends(_db)):
    if not b.get("attr_code") or not b.get("label_ko"):
        raise HTTPException(422, "속성 코드와 한글 이름은 필수입니다")
    code = b["attr_code"].upper().strip()
    with conn.transaction():
        r = conn.execute("""INSERT INTO hdp.mtdt_atrb (atrb_cd, src_se_cd, cls_cd, rdf_atrb_nm, korn_nm, dfn_cn, mtdt_level_cd,
                            vl_type_cd, rept_prm_yn, cd_group_sn, strg_pstn_cd)
                            VALUES (%s,'HDP_EXT',%s,%s,%s,%s,%s,%s,CASE (%s)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END,%s,'VALUE') RETURNING *""",
                         (code, b.get("class_name") if b.get("class_name") not in (None, "Extension") else "포털확장",
                          b.get("rdf_property") or f"hdp:{code.lower()}", b["label_ko"], b.get("definition"), b.get("meta_level") or "LV1",
                          b.get("value_type") or "TEXT", bool(b.get("is_repeatable")), b.get("code_set_id"))).fetchone()
        conn.execute("INSERT INTO hdp.mtdt_std_ver_atrb (std_ver_sn, atrb_sn, rqt_level_cd, indct_seq) VALUES (%s,%s,%s,%s)",
                     (M.profile_id(conn), r["attribute_id"], b.get("requirement") or "선택", b.get("display_order") or 900))
        M.audit(conn, "attribute", r["attribute_id"], "등록", after={k: str(v) for k, v in r.items()})
    return r


ATTR_COLS = {"label_ko": "label_ko", "definition": "definition_txt", "value_type": "value_type_cd", "is_repeatable": "is_repeatable",
             "code_set_id": "code_set_id", "common_note": "common_note_txt"}
PA_COLS = {"requirement": "requirement_cd", "display_order": "display_no", "is_active": "is_active"}


@admin.put("/attributes/{attribute_id}")
def attribute_update(attribute_id: int, b: dict = Body(...), conn=Depends(_db)):
    old = conn.execute("""SELECT a.atrb_sn attribute_id, a.atrb_cd attr_cd, a.src_se_cd namespace_cd, a.cls_cd class_cd, a.rdf_atrb_nm rdf_property, a.eng_nm en_nm, a.korn_nm label_ko, a.dfn_cn definition_txt, a.mtdt_level_cd meta_level_cd, a.vl_type_cd value_type_cd, (a.rept_prm_yn = 'Y') is_repeatable, a.cd_group_sn code_set_id, a.strg_pstn_cd store_target_cd, a.strg_col_nm store_column_txt, a.com_rmrk_cn common_note_txt, pa.rqt_level_cd requirement_cd, pa.indct_seq display_no, (pa.use_yn = 'Y') is_active FROM hdp.mtdt_atrb a
                          JOIN hdp.mtdt_std_ver_atrb pa USING (atrb_sn) WHERE atrb_sn=%s AND pa.std_ver_sn=%s""",
                       (attribute_id, M.profile_id(conn))).fetchone()
    a_sets = {ATTR_COLS[k]: b[k] for k in ATTR_COLS if k in b}
    p_sets = {PA_COLS[k]: b[k] for k in PA_COLS if k in b}
    if not old or not (a_sets or p_sets):
        raise HTTPException(404)
    with conn.transaction():
        if a_sets:   # 속성의 뜻(개념) — 판이 바뀌어도 같은 행
            conn.execute(f"UPDATE hdp.mtdt_atrb SET {std.set_sql('meta.attribute', a_sets)} WHERE atrb_sn=%s", [*a_sets.values(), attribute_id])
        if p_sets:   # 이 판에서의 요구 수준·순서·사용 여부
            conn.execute(f"UPDATE hdp.mtdt_std_ver_atrb SET {std.set_sql('meta.profile_attribute', p_sets)} WHERE atrb_sn=%s AND std_ver_sn=%s",
                         [*p_sets.values(), attribute_id, M.profile_id(conn)])
        M.audit(conn, "attribute", attribute_id, "수정", before={k: str(old[k]) for k in {**a_sets, **p_sets}},
                after={k: str(v) for k, v in {**a_sets, **p_sets}.items()})
    return {"ok": True}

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


# ================================================================ 연구자: 검색·상세
@router.get("/stats")
def stats(conn=Depends(_db)):
    r = conn.execute("""SELECT (SELECT count(*) FROM srch.search_doc) offerings,
                               (SELECT count(DISTINCT dataset_id) FROM srch.search_doc) datasets,
                               (SELECT count(DISTINCT org_id) FROM srch.search_doc) orgs,
                               (SELECT count(*) FROM meta.data_element e JOIN meta.data_table t USING (table_id)
                                  JOIN meta.dataset d ON d.current_version_id=t.dataset_version_id) elements,
                               (SELECT count(*) FROM rsch.v_public_document) linked_papers,
                               (SELECT count(*) FROM aply.application WHERE status_cd <> '작성중') applications""").fetchone()
    r["papers"] = conn.execute(f"SELECT count(*) n FROM pmd.pm_article WHERE pub_year >= {P.year_from()}").fetchone()["n"] \
        if P.has_pmd(conn) else conn.execute("SELECT count(*) n FROM rsch.document WHERE doc_type_cd='논문'").fetchone()["n"]
    r["paper_years"] = P.YEARS
    r["researchers"] = conn.execute("SELECT count(*) n FROM rsch.researcher").fetchone()["n"] \
        if conn.execute("SELECT to_regclass('rsch.researcher') IS NOT NULL ok").fetchone()["ok"] else 0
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
    d = conn.execute("SELECT * FROM meta.dataset WHERE dataset_id=%s", (dataset_id,)).fetchone()
    if not d or not d["current_version_id"]:
        raise HTTPException(404, "데이터셋을 찾을 수 없습니다")
    vid = version_id or d["current_version_id"]
    v = M.version_detail(conn, vid, offering_id=offering_id)
    if not v or v["dataset_id"] != dataset_id:
        raise HTTPException(404, "버전을 찾을 수 없습니다")
    if not version_id and v["offering"]:
        _event(conn, "VIEW", v["offering"]["offering_cd"])
        conn.execute("UPDATE srch.search_doc SET view_cnt = view_cnt + 1 WHERE offering_id=%s", (v["offering_id"],))
    v.pop("sensitive_check", None)
    v.pop("sensitive", None)
    v["stat"] = conn.execute("""SELECT coalesce(sum(view_cnt),0) view_cnt, coalesce(sum(apply_cnt),0) apply_cnt
                                FROM srch.search_doc WHERE dataset_id=%s""", (dataset_id,)).fetchone()
    v["versions"] = conn.execute("""SELECT dataset_version_id, version_no version_seq, status_cd status, valid_from_at valid_from,
                                    valid_to_at valid_to, change_txt change_note, coalesce(updated_at, created_at) updated_at
                                    FROM meta.dataset_version WHERE dataset_id=%s AND status_cd IN ('적용','종료')
                                    ORDER BY version_no DESC""", (dataset_id,)).fetchall()
    v["papers"] = P.dataset_papers(conn, dataset_id, limit=10)     # 나머지는 /datasets/{id}/papers 로 나눠 받음 (전체를 한 번에 주면 수 MB)
    v["paper_counts"] = P.dataset_paper_counts(conn, dataset_id)
    v["researchers"] = P.dataset_researchers(conn, dataset_id)
    v["related"] = conn.execute("""SELECT DISTINCT ON (s.dataset_id) s.dataset_id, s.offering_id, s.title, s.org_nm org_name, s.category_cd category,
                                          s.period_start_yr temporal_start, s.period_end_yr temporal_end, s.paper_cnt
                                   FROM srch.search_doc s JOIN meta.dataset x ON x.dataset_id = s.dataset_id
                                   WHERE s.org_id = (SELECT org_id FROM srch.search_doc WHERE dataset_id=%s LIMIT 1)
                                     AND s.dataset_id <> %s AND x.parent_dataset_id IS NULL AND x.dataset_id IS DISTINCT FROM %s
                                   ORDER BY s.dataset_id""", (dataset_id, dataset_id, d["parent_dataset_id"])).fetchall()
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
    return conn.execute("""SELECT d.dataset_id, coalesce(s.title, d.dataset_cd) title, o.org_nm org_name, t.table_nm table_name,
                                  t.table_ko_nm table_name_ko, e.column_nm column_name, e.column_ko_nm column_name_ko, e.description_txt description,
                                  e.data_type_txt data_type, CASE WHEN e.is_provided = FALSE THEN '제공불가' ELSE '제공' END provide_yn,
                                  cs.set_nm code_set_name, cs.code_set_id, cs.system_nm system_name
                           FROM meta.data_element e JOIN meta.data_table t USING (table_id)
                           JOIN meta.dataset d ON d.current_version_id=t.dataset_version_id
                           JOIN meta.dataset_version v ON v.dataset_version_id=d.current_version_id
                           LEFT JOIN LATERAL (SELECT title FROM srch.search_doc x WHERE x.dataset_id=d.dataset_id ORDER BY offering_id LIMIT 1) s ON TRUE
                           LEFT JOIN cmm.organization o ON o.org_id=v.provider_org_id
                           LEFT JOIN cmm.code_set cs ON cs.code_set_id=e.code_set_id
                           WHERE e.column_ko_nm ILIKE %(l)s OR e.column_nm ILIKE %(l)s OR e.description_txt ILIKE %(l)s
                              OR t.table_ko_nm ILIKE %(l)s
                           ORDER BY d.dataset_id, t.table_no, e.element_no LIMIT %(n)s""", {"l": like, "n": limit}).fetchall()


# ================================================================ 관리자: 데이터셋·버전
def _ve(e):
    raise HTTPException(409, str(e))


def _hold_response(conn, e, note=None):
    rid = M.log_hold(conn, e, note)
    return JSONResponse(status_code=409, content={"detail": str(e), "hold": True, "refresh_id": rid,
                                                  "tests": [{k: t[k] for k in ("case_cd", "query_txt", "expected_cnt", "actual_cnt", "is_pass",
                                                                               "is_blocking")} for t in e.tests]})


ADMIN_DS_SQL = """
    SELECT d.dataset_id, d.dataset_cd dataset_code, d.category_cd category, d.dataset_type_cd dataset_type, d.dataset_kind_cd dataset_kind,
           d.parent_dataset_id, d.lifecycle_cd lifecycle, d.current_version_id,
           coalesce(s.title, (SELECT m.value_txt FROM meta.metadata_value m JOIN meta.attribute a USING (attribute_id)
                              WHERE m.dataset_version_id = coalesce(d.current_version_id, (SELECT max(dataset_version_id) FROM meta.dataset_version x
                                                                                          WHERE x.dataset_id=d.dataset_id))
                                AND a.attr_cd='DS_TITLE' AND m.value_txt IS NOT NULL ORDER BY m.offering_id NULLS FIRST LIMIT 1)) title,
           o.org_nm org_name,
           (SELECT string_agg(DISTINCT x.access_type_cd, ',') FROM meta.offering x WHERE x.dataset_id=d.dataset_id) access_cds,
           (SELECT json_agg(json_build_object('id', x.offering_id, 'cd', x.offering_cd, 'channel', xc.channel_cd, 'status', x.status_cd)
                   ORDER BY x.offering_id) FROM meta.offering x JOIN meta.catalog xc USING (catalog_id) WHERE x.dataset_id=d.dataset_id) offerings,
           (SELECT json_agg(json_build_object('id', v.dataset_version_id, 'seq', v.version_no, 'status', v.status_cd,
                   'updated_at', coalesce(v.updated_at, v.created_at), 'sensitive', jsonb_array_length(coalesce(v.sensitive_check->'items','[]'::jsonb)))
                   ORDER BY v.version_no DESC) FROM meta.dataset_version v WHERE v.dataset_id=d.dataset_id) versions,
           (SELECT count(*) FROM rsch.dataset_document p WHERE p.dataset_id=d.dataset_id AND p.verdict_cd='확인' AND p.approval_cd IS NULL) papers_wait
    FROM meta.dataset d
    LEFT JOIN LATERAL (SELECT title FROM srch.search_doc x WHERE x.dataset_id=d.dataset_id ORDER BY (x.offering_cd = d.dataset_cd) DESC LIMIT 1) s ON TRUE
    LEFT JOIN meta.dataset_version cv ON cv.dataset_version_id=coalesce(d.current_version_id,
                                         (SELECT max(dataset_version_id) FROM meta.dataset_version x WHERE x.dataset_id=d.dataset_id))
    LEFT JOIN cmm.organization o ON o.org_id=cv.provider_org_id
    ORDER BY d.dataset_id"""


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
        "versions": conn.execute("""SELECT v.dataset_version_id, v.dataset_id, v.version_no version_seq, v.status_cd status,
                                           coalesce(s.title, d.dataset_cd) title, coalesce(v.updated_at, v.created_at) updated_at,
                                           v.updated_by, d.dataset_cd dataset_code, jsonb_array_length(coalesce(v.sensitive_check->'items','[]'::jsonb)) sensitive
                                    FROM meta.dataset_version v JOIN meta.dataset d USING (dataset_id)
                                    LEFT JOIN LATERAL (SELECT title FROM srch.search_doc x WHERE x.dataset_id=d.dataset_id LIMIT 1) s ON TRUE
                                    WHERE v.status_cd IN ('작성','검증','승인','반려') ORDER BY coalesce(v.updated_at, v.created_at) DESC""").fetchall(),
        "papers": conn.execute("""SELECT p.dataset_id, coalesce(s.title, d.dataset_cd) title, count(*) FILTER (WHERE p.verdict_cd='미검수') unreviewed,
                                         count(*) FILTER (WHERE p.verdict_cd='확인' AND p.approval_cd IS NULL) waiting
                                  FROM rsch.dataset_document p JOIN meta.dataset d USING (dataset_id)
                                  LEFT JOIN LATERAL (SELECT title FROM srch.search_doc x WHERE x.dataset_id=d.dataset_id LIMIT 1) s ON TRUE
                                  GROUP BY 1,2 HAVING count(*) FILTER (WHERE p.verdict_cd='미검수' OR (p.verdict_cd='확인' AND p.approval_cd IS NULL)) > 0
                                  ORDER BY waiting DESC""").fetchall(),
        "search_holds": search_holds_rows(conn),
        "orgs_pending": OG.pending_count(conn)}


@admin.get("/options")
def options(conn=Depends(_db)):
    return {"catalogs": conn.execute("SELECT catalog_id, catalog_cd catalog_code, title, channel_cd FROM meta.catalog ORDER BY catalog_id").fetchall(),
            "orgs": conn.execute("SELECT org_id, org_nm org_name, org_type_cd org_type FROM cmm.organization ORDER BY org_nm").fetchall(),
            "categories": ["공공", "임상", "R&D"], "access_types": ["포털신청", "링크연결"], "provider_types": ["결합", "단독", "공통"],
            "docs": conn.execute("""SELECT source_doc_id doc_id, file_nm file_name, doc_kind_cd doc_type, doc_yr doc_year FROM meta.source_doc
                                    ORDER BY source_doc_id DESC LIMIT 300""").fetchall()}


@admin.post("/datasets")
def create_dataset(b: dict = Body(...), conn=Depends(_db)):
    """새 데이터셋 + 제공 1건 (+ 1번 버전 '작성' 상태)"""
    if b.get("provider_org_id"):            # 등록 화면 기관 칸: 기존 기관을 골랐으면 그 이름으로
        r = conn.execute("SELECT org_nm FROM cmm.organization WHERE org_id=%s AND is_active", (b["provider_org_id"],)).fetchone()
        if not r:
            raise HTTPException(422, "고른 기관을 찾을 수 없습니다")
        b["provider"] = r["org_nm"]
    elif b.get("new_org"):
        b["provider"] = (b["new_org"].get("display_nm") or "").strip()
    need = [k for k in ("dataset_code", "catalog_id", "title", "provider") if not b.get(k)]
    if need:
        raise HTTPException(422, f"필수 입력 누락: {', '.join(need)}")
    with conn.transaction():
        if conn.execute("SELECT 1 FROM meta.dataset WHERE dataset_cd=%s UNION ALL SELECT 1 FROM meta.offering WHERE offering_cd=%s",
                        (b["dataset_code"], b["dataset_code"])).fetchone():
            raise HTTPException(409, "같은 데이터셋 코드가 있습니다")
        did = conn.execute("""INSERT INTO meta.dataset (dataset_cd, category_cd, dataset_type_cd, created_by)
                              VALUES (%s,%s,%s,'관리자') RETURNING dataset_id""",
                           (b["dataset_code"], b.get("category") or "임상", b.get("dataset_type"))).fetchone()["dataset_id"]
        conn.execute("""INSERT INTO meta.offering (offering_cd, dataset_id, catalog_id, provider_type_cd, access_type_cd, access_url, created_by)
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
        vid = conn.execute("""INSERT INTO meta.dataset_version (dataset_id, version_no, profile_id, provider_org_id, status_cd,
                              created_by, updated_by, change_txt) VALUES (%s,1,%s,%s,'작성','관리자','관리자','신규 등록')
                              RETURNING dataset_version_id""", (did, M.profile_id(conn), org)).fetchone()["dataset_version_id"]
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
            conn.execute(f"UPDATE meta.dataset SET {', '.join(f'{k}=%s' for k in sets)} WHERE dataset_id=%s", [*sets.values(), dataset_id])
        if ocols:
            oid = b.get("offering_id") or M.main_offering(conn, dataset_id)
            conn.execute(f"UPDATE meta.offering SET {', '.join(f'{k}=%s' for k in ocols)}, updated_at=now(), updated_by='관리자' WHERE offering_id=%s",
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
    v["orgs"] = conn.execute("SELECT org_id, org_nm org_name FROM cmm.organization ORDER BY org_nm").fetchall()
    cur = conn.execute("SELECT current_version_id FROM meta.dataset WHERE dataset_id=%s", (v["dataset_id"],)).fetchone()["current_version_id"]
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
                conn.execute("""UPDATE meta.dataset_version SET provider_org_id=coalesce(%s, provider_org_id),
                                change_txt=coalesce(%s, change_txt) WHERE dataset_version_id=%s""",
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
                did = conn.execute("SELECT dataset_id FROM meta.dataset_version WHERE dataset_version_id=%s", (version_id,)).fetchone()["dataset_id"]
                conn.execute("""UPDATE srch.refresh_run SET resolved_txt=%s, resolved_by=%s, resolved_at=now()
                                WHERE resolved_at IS NULL AND (refresh_id=(SELECT max(refresh_id) FROM srch.refresh_run)
                                      OR (status_cd='보류' AND %s = ANY(dataset_ids)))""",
                             (f"강제 적용: {b.get('reason')}", b.get("user") or "관리자", did))
    except M.SearchHold as e:
        return _hold_response(conn, e, f"버전 {version_id}")
    except ValueError as e:
        _ve(e)
    return {"status": st}


@admin.delete("/versions/{version_id}")
def version_delete(version_id: int, conn=Depends(_db)):
    v = conn.execute("SELECT * FROM meta.dataset_version WHERE dataset_version_id=%s", (version_id,)).fetchone()
    if not v or v["status_cd"] not in ("작성", "반려"):
        raise HTTPException(409, "작성·반려 상태의 버전만 지울 수 있습니다")
    if conn.execute("SELECT 1 FROM aply.application_item WHERE dataset_version_id=%s", (version_id,)).fetchone():
        raise HTTPException(409, "신청서가 가리키는 버전은 지울 수 없습니다")
    with conn.transaction():
        conn.execute("DELETE FROM meta.metadata_value WHERE dataset_version_id=%s", (version_id,))
        conn.execute("DELETE FROM meta.data_element WHERE table_id IN (SELECT table_id FROM meta.data_table WHERE dataset_version_id=%s)",
                     (version_id,))
        conn.execute("DELETE FROM meta.data_table WHERE dataset_version_id=%s", (version_id,))
        conn.execute("DELETE FROM meta.dataset_version WHERE dataset_version_id=%s", (version_id,))
        left = conn.execute("SELECT count(*) n FROM meta.dataset_version WHERE dataset_id=%s", (v["dataset_id"],)).fetchone()["n"]
        if not left:   # 버전이 하나도 안 남으면 데이터셋·제공도 정리 (새로 등록하다 그만둔 경우)
            conn.execute("DELETE FROM srch.search_doc WHERE dataset_id=%s", (v["dataset_id"],))
            conn.execute("DELETE FROM rsch.dataset_document WHERE dataset_id=%s", (v["dataset_id"],))
            conn.execute("UPDATE rsch.search_query SET dataset_ids = array_remove(dataset_ids, %s) WHERE %s = ANY(dataset_ids)",
                         (v["dataset_id"], v["dataset_id"]))
            conn.execute("DELETE FROM meta.dataset_match WHERE offering_id IN (SELECT offering_id FROM meta.offering WHERE dataset_id=%s)",
                         (v["dataset_id"],))
            conn.execute("DELETE FROM meta.offering WHERE dataset_id=%s", (v["dataset_id"],))
            conn.execute("DELETE FROM meta.dataset WHERE dataset_id=%s", (v["dataset_id"],))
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
    r["all_orgs"] = conn.execute("SELECT org_id, org_nm, found_type_cd FROM cmm.organization WHERE is_active AND org_id <> %s ORDER BY org_nm",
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
    return conn.execute("""SELECT r.*, (SELECT json_agg(json_build_object('case', c.case_cd, 'query', c.query_txt, 'expected', c.expected_cnt,
                                     'actual', (regexp_match(r.fail_txt, c.case_cd || ' .*?실제 (\\d+)'))[1]::int, 'blocking', c.is_blocking)
                                     ORDER BY c.case_cd)
                                     FROM srch.test_case c WHERE c.case_cd = ANY(r.fail_cases)) fails
                           FROM srch.refresh_run r WHERE r.status_cd IN ('보류','실패') AND r.resolved_at IS NULL
                           ORDER BY r.refresh_id DESC""").fetchall()


@admin.get("/search")
def search_admin(conn=Depends(_db)):
    """검색 관리: 갱신 기록 · 보류 · 시험 케이스(정답지) · 점수"""
    return {"holds": search_holds_rows(conn),
            "runs": conn.execute("SELECT * FROM srch.refresh_run ORDER BY refresh_id DESC LIMIT 30").fetchall(),
            "cases": conn.execute("""SELECT c.*, (SELECT row_to_json(t) FROM (SELECT e.actual_cnt, e.is_pass, now() run_at FROM srch.eval_tests() e
                                     WHERE e.case_cd=c.case_cd) t) last FROM srch.test_case c ORDER BY case_cd""").fetchall(),
            "weights": conn.execute("SELECT * FROM srch.search_weight ORDER BY weight_num DESC").fetchall(),
            "schedule": config.NIGHTLY_REFRESH_AT}


@admin.post("/search/holds/{refresh_id}/resolve")
def hold_resolve(refresh_id: int, b: dict = Body(...), conn=Depends(_db)):
    if not (b.get("note") or "").strip():
        raise HTTPException(422, "처리 내용을 입력하세요")
    conn.execute("UPDATE srch.refresh_run SET resolved_txt=%s, resolved_by=%s, resolved_at=now() WHERE refresh_id=%s",
                 (b["note"], b.get("user") or "관리자", refresh_id))
    return {"ok": True}


@admin.put("/search/cases/{case_cd}")
def case_update(case_cd: str, b: dict = Body(...), conn=Depends(_db)):
    """정답지 수정 (의정원 합의 후). 기대 건수·목록·차단 여부·사용 여부·비고"""
    old = conn.execute("SELECT * FROM srch.test_case WHERE case_cd=%s", (case_cd,)).fetchone()
    if not old:
        raise HTTPException(404)
    cols = {k: b[k] for k in ("expected_cnt", "expected_cds", "is_blocking", "is_active", "note_txt", "agreed_dt", "snapshot_cd") if k in b}
    if not cols:
        return {"ok": True}
    with conn.transaction():
        conn.execute(f"UPDATE srch.test_case SET {', '.join(f'{k}=%s' for k in cols)} WHERE case_cd=%s", [*cols.values(), case_cd])
        M.audit(conn, "test_case", 0, "수정", before={k: str(old[k]) for k in cols}, after={k: str(v) for k, v in cols.items()},
                user=b.get("user") or "관리자", field=case_cd)
    return {"ok": True}


@admin.post("/search/cases")
def case_add(b: dict = Body(...), conn=Depends(_db)):
    if not b.get("case_cd") or not b.get("query_txt"):
        raise HTTPException(422, "케이스 코드와 검색어는 필수입니다")
    conn.execute("""INSERT INTO srch.test_case (case_cd, case_type_cd, query_txt, expected_cnt, expected_cds, source_txt, is_blocking, note_txt)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                 (b["case_cd"], b.get("case_type") or "회귀", b["query_txt"], b.get("expected_cnt"), b.get("expected_cds"),
                  b.get("source_txt") or "관리자 등록", bool(b.get("is_blocking", True)), b.get("note_txt")))
    return {"ok": True}


@admin.post("/search/run-tests")
def run_tests(conn=Depends(_db)):
    conn.execute("CALL srch.run_tests('관리자 수동 시험')")     # 갱신 기록에 상태 '시험' 1행 (실패 내용 포함)
    return conn.execute("""SELECT e.*, c.query_txt, c.expected_cnt, now() run_at FROM srch.eval_tests() e JOIN srch.test_case c USING (case_cd)
                           ORDER BY e.case_cd""").fetchall()


# ================================================================ 관리자: 표준 항목(속성) 관리 - 11/04 '관리자가 항목 추가·관리'
@admin.get("/attributes")
def attributes(conn=Depends(_db)):
    rows = M.attrs(conn, active_only=False)
    use = {r["attribute_id"]: r["n"] for r in conn.execute("""SELECT attribute_id, count(DISTINCT dataset_version_id) n FROM meta.metadata_value
                                                               WHERE fill_status_cd='확보' GROUP BY 1""")}
    for r in rows:
        r["used"] = use.get(r["attribute_id"], 0)
    prof = conn.execute("""SELECT p.*, p.profile_id profile_ver_id, p.status_cd status, p.profile_nm profile_name, p.version_txt ver_major, '' ver_minor
                           FROM meta.profile p ORDER BY profile_id DESC""").fetchall()
    for p in prof:      # 화면 표시 '{profile_name} {ver_major}.{ver_minor}' 호환
        p["ver_major"], p["ver_minor"] = p["version_txt"], ""
    sets = conn.execute("""SELECT cs.code_set_id, cs.set_nm code_set_name, cs.system_nm system_name FROM cmm.code_set cs
                           WHERE cs.system_type_cd IN ('LV1_VOCAB','PORTAL')
                           ORDER BY cs.code_set_id""").fetchall()
    hist = conn.execute("""SELECT audit_id hist_id, action_cd action, after_json, changed_at FROM cmm.audit_log
                           WHERE entity_nm IN ('attribute','profile_attribute') ORDER BY audit_id DESC LIMIT 30""").fetchall()
    return {"attributes": rows, "profiles": prof, "code_sets": sets, "history": hist}


@admin.post("/attributes")
def attribute_add(b: dict = Body(...), conn=Depends(_db)):
    if not b.get("attr_code") or not b.get("label_ko"):
        raise HTTPException(422, "속성 코드와 한글 이름은 필수입니다")
    code = b["attr_code"].upper().strip()
    with conn.transaction():
        r = conn.execute("""INSERT INTO meta.attribute (attr_cd, namespace_cd, class_cd, rdf_property, label_ko, definition_txt, meta_level_cd,
                            value_type_cd, is_repeatable, code_set_id, store_target_cd)
                            VALUES (%s,'HDP_EXT',%s,%s,%s,%s,%s,%s,%s,%s,'VALUE') RETURNING *""",
                         (code, b.get("class_name") if b.get("class_name") not in (None, "Extension") else "포털확장",
                          b.get("rdf_property") or f"hdp:{code.lower()}", b["label_ko"], b.get("definition"), b.get("meta_level") or "LV1",
                          b.get("value_type") or "TEXT", bool(b.get("is_repeatable")), b.get("code_set_id"))).fetchone()
        conn.execute("INSERT INTO meta.profile_attribute (profile_id, attribute_id, requirement_cd, display_no) VALUES (%s,%s,%s,%s)",
                     (M.profile_id(conn), r["attribute_id"], b.get("requirement") or "선택", b.get("display_order") or 900))
        M.audit(conn, "attribute", r["attribute_id"], "등록", after={k: str(v) for k, v in r.items()})
    return r


ATTR_COLS = {"label_ko": "label_ko", "definition": "definition_txt", "value_type": "value_type_cd", "is_repeatable": "is_repeatable",
             "code_set_id": "code_set_id", "common_note": "common_note_txt"}
PA_COLS = {"requirement": "requirement_cd", "display_order": "display_no", "is_active": "is_active"}


@admin.put("/attributes/{attribute_id}")
def attribute_update(attribute_id: int, b: dict = Body(...), conn=Depends(_db)):
    old = conn.execute("""SELECT a.*, pa.requirement_cd, pa.display_no, pa.is_active FROM meta.attribute a
                          JOIN meta.profile_attribute pa USING (attribute_id) WHERE attribute_id=%s AND pa.profile_id=%s""",
                       (attribute_id, M.profile_id(conn))).fetchone()
    a_sets = {ATTR_COLS[k]: b[k] for k in ATTR_COLS if k in b}
    p_sets = {PA_COLS[k]: b[k] for k in PA_COLS if k in b}
    if not old or not (a_sets or p_sets):
        raise HTTPException(404)
    with conn.transaction():
        if a_sets:   # 속성의 뜻(개념) — 판이 바뀌어도 같은 행
            conn.execute(f"UPDATE meta.attribute SET {', '.join(f'{k}=%s' for k in a_sets)} WHERE attribute_id=%s", [*a_sets.values(), attribute_id])
        if p_sets:   # 이 판에서의 요구 수준·순서·사용 여부
            conn.execute(f"UPDATE meta.profile_attribute SET {', '.join(f'{k}=%s' for k in p_sets)} WHERE attribute_id=%s AND profile_id=%s",
                         [*p_sets.values(), attribute_id, M.profile_id(conn)])
        M.audit(conn, "attribute", attribute_id, "수정", before={k: str(old[k]) for k in {**a_sets, **p_sets}},
                after={k: str(v) for k, v in {**a_sets, **p_sets}.items()})
    return {"ok": True}

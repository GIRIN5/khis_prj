"""신청(aply) 저장소 - v0.3 테이블을 화면이 쓰던 모양(appl_id, request_type, meta_dataset_ids …)으로 읽고 쓴다.

v0.3 저장 방식
  aply.application        신청 1건 (신청 유형 = 지원 사업: 중개포털 / AI바우처 / 테스트베드)
  aply.application_item   신청 대상 = 제공(offering) 1행 + 그 시점 데이터셋 버전.
                          작성 중에는 담을 때의 현재 버전, 제출하면 제출 시점 현재 버전으로 다시 고정
  aply.application_hist   진행 이력
  aply.application_doc    신청 문서 — 저장(스냅숏)마다 1행, 현재본 is_current
"""
from psycopg.types.json import Jsonb
from backend.core import dbstd as std   # 12/7 DB 표준화: 동적 SET 절의 컬럼 이름 · 값 형식

# 화면 이름 → v0.3 칸
COLS = {"request_type": "request_type_cd", "applicant_nm": "applicant_nm", "affiliation": "affiliation_txt",
        "title": "title", "purpose": "purpose_txt", "design_id": "design_id", "cohort_query_id": "cohort_query_id",
        "provide_type": "provide_type_cd", "status": "status_cd"}

APPL_SQL = """SELECT a.aply_sn appl_id, a.aply_type_cd request_type, a.aplcnt_nm applicant_nm, a.ogdp_cn affiliation,
       a.ttl title, a.prps_cn purpose, a.rsch_design_sn design_id, a.cohrt_inq_sn cohort_query_id, a.pvsn_mth_cd provide_type, a.stts_cd status,
       a.sbmsn_dt submitted_at, a.reg_dt created_at, a.mdfcn_dt updated_at,
       coalesce((SELECT array_agg(DISTINCT o.datst_sn) FROM hdp.aply_trgt i JOIN hdp.mtdt_pvsn o USING (pvsn_sn)
                 WHERE i.aply_sn=a.aply_sn), '{}') meta_dataset_ids,
       coalesce((SELECT array_agg(DISTINCT i.datst_ver_sn) FROM hdp.aply_trgt i
                 WHERE i.aply_sn=a.aply_sn AND i.datst_ver_sn IS NOT NULL), '{}') meta_version_ids
FROM hdp.aply_utztn_aply a"""


def get(conn, appl_id):
    return conn.execute(APPL_SQL + " WHERE a.aply_sn=%s", (appl_id,)).fetchone()


def list_all(conn, where="TRUE", order="a.aply_sn DESC"):
    return conn.execute(f"{APPL_SQL} WHERE {where} ORDER BY {order}").fetchall()


def _offering_of(conn, dataset_ids):
    """데이터셋 → 대표 제공(제공 코드 = 데이터셋 코드, 없으면 첫 제공)과 현재 버전"""
    return conn.execute("""SELECT DISTINCT ON (d.datst_sn) d.datst_sn dataset_id, o.pvsn_sn offering_id, d.now_ver_sn current_version_id
                           FROM hdp.mtdt_datst d JOIN hdp.mtdt_pvsn o USING (datst_sn) WHERE d.datst_sn = ANY(%s)
                           ORDER BY d.datst_sn, (o.pvsn_cd = d.datst_cd) DESC, o.pvsn_sn""",
                        (list(dataset_ids),)).fetchall()


def set_datasets(conn, appl_id, dataset_ids):
    """신청 대상 교체 (작성 중)"""
    conn.execute("DELETE FROM hdp.aply_trgt WHERE aply_sn=%s", (appl_id,))
    for r in _offering_of(conn, dataset_ids or []):
        conn.execute("INSERT INTO hdp.aply_trgt (aply_sn, pvsn_sn, datst_ver_sn) VALUES (%s,%s,%s)",
                     (appl_id, r["offering_id"], r["current_version_id"]))


def pin_versions(conn, appl_id):
    """제출: 신청 대상의 버전을 제출 시점 현재 버전으로 고정. 반환: 버전 목록"""
    conn.execute("""UPDATE hdp.aply_trgt i SET datst_ver_sn = d.now_ver_sn
                    FROM hdp.mtdt_pvsn o JOIN hdp.mtdt_datst d USING (datst_sn)
                    WHERE o.pvsn_sn = i.pvsn_sn AND i.aply_sn=%s""", (appl_id,))
    return [r["v"] for r in conn.execute("SELECT DISTINCT datst_ver_sn v FROM hdp.aply_trgt "
                                         "WHERE aply_sn=%s AND datst_ver_sn IS NOT NULL", (appl_id,))]


def create(conn, vals: dict):
    ds = vals.pop("meta_dataset_ids", None) or []
    cols = {COLS[k]: v for k, v in vals.items() if k in COLS}
    cols.setdefault("status_cd", "작성중")
    cols["applicant_nm"] = cols.get("applicant_nm") or ""
    cols["title"] = cols.get("title") or ""
    aid = conn.execute(f"INSERT INTO hdp.aply_utztn_aply ({', '.join(cols)}) VALUES ({', '.join('%s' for _ in cols)}) "
                       "RETURNING aply_sn application_id", list(cols.values())).fetchone()["application_id"]
    set_datasets(conn, aid, ds)
    return aid


def update(conn, appl_id, sets: dict):
    ds = sets.pop("meta_dataset_ids", None)
    cols = {COLS[k]: v for k, v in sets.items() if k in COLS}
    for k in ("applicant_nm", "title"):
        if k in cols and cols[k] is None:
            cols[k] = ""
    if cols:
        conn.execute(f"UPDATE hdp.aply_utztn_aply SET {std.set_sql('aply.application', cols)}, mdfcn_dt=now() "
                     "WHERE aply_sn=%s", [*cols.values(), appl_id])
    if ds is not None:
        set_datasets(conn, appl_id, [int(x) for x in ds])


def add_hist(conn, appl_id, status, memo, by=None):
    conn.execute("INSERT INTO hdp.aply_hstry (aply_sn, stts_cd, memo_cn, chnrg_id) VALUES (%s,%s,%s,%s)",
                 (appl_id, status, memo, by))


def history(conn, appl_id):
    return conn.execute("SELECT stts_cd status, memo_cn memo, chg_dt changed_at FROM hdp.aply_hstry "
                        "WHERE aply_sn=%s ORDER BY aply_hstry_sn", (appl_id,)).fetchall()


# ------------------------------------------------------------------ 신청 문서 (현재본 + 저장본)
# 화면 모양: doc_id(문서 번호 = 현재본 app_doc_id), appl_id, doc_type, template_id, template_version, sections, refs, ext_refs, updated_at
DOC_SQL = """SELECT d.aply_doc_sn doc_id, d.aply_sn appl_id, d.doc_type_cd doc_type, d.tmplt_cd template_id,
       d.tmplt_ver_seq template_version, d.sect_cn sections, coalesce(d.qtn_ltrt_sn_list, '{}') refs,
       coalesce(d.otsd_qtn_cn, '[]') ext_refs, d.ver_seq version_no, d.reg_dt updated_at
FROM hdp.aply_doc d"""


def doc(conn, doc_id):
    return conn.execute(DOC_SQL + " WHERE d.aply_doc_sn=%s AND (d.now_yn = 'Y')", (doc_id,)).fetchone()


def docs_of(conn, appl_id, doc_type=None):
    if doc_type:
        return conn.execute(DOC_SQL + " WHERE d.aply_sn=%s AND (d.now_yn = 'Y') AND d.doc_type_cd=%s",
                            (appl_id, doc_type)).fetchall()
    return conn.execute(DOC_SQL + " WHERE d.aply_sn=%s AND (d.now_yn = 'Y') ORDER BY d.doc_type_cd DESC", (appl_id,)).fetchall()


def doc_create(conn, appl_id, doc_type, tpl, sections):
    return conn.execute("""INSERT INTO hdp.aply_doc (aply_sn, tmplt_cd, tmplt_ver_seq, doc_type_cd,
                              ver_seq, now_yn, sect_cn) VALUES (%s,%s,%s,%s,0,CASE (TRUE)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END,%s) RETURNING aply_doc_sn doc_id""",
                        (appl_id, tpl["template_id"], tpl["version"], doc_type, Jsonb(sections))).fetchone()


def doc_save(conn, doc_id, sections=None, refs=None, ext_refs=None):
    """현재본 고쳐 쓰기 (작성 중 자동 저장)"""
    sets, vals = [], []
    if sections is not None:
        sets.append("sections_json=%s"); vals.append(Jsonb(sections))
    if refs is not None:
        sets.append("ref_document_ids=%s"); vals.append(list(refs))
    if ext_refs is not None:
        sets.append("ext_refs_json=%s"); vals.append(Jsonb(ext_refs))
    if sets:
        conn.execute(f"UPDATE hdp.aply_doc SET {', '.join(sets)}, reg_dt=now() WHERE aply_doc_sn=%s",
                     [*vals, doc_id])


def doc_delete(conn, doc_id):
    conn.execute("DELETE FROM hdp.aply_doc_mdfcn_hstry WHERE aply_doc_sn=%s", (doc_id,))
    conn.execute("DELETE FROM hdp.aply_doc WHERE aply_doc_sn=%s", (doc_id,))


def snapshot(conn, d, memo):
    """저장본 1행 추가 (현재본 번호는 그대로 — 화면의 문서 번호가 바뀌지 않도록). 반환: 저장 버전 번호"""
    ver = conn.execute("""SELECT coalesce(max(ver_seq),0)+1 v FROM hdp.aply_doc
                          WHERE aply_sn=%s AND doc_type_cd=%s""", (d["appl_id"], d["doc_type"])).fetchone()["v"]
    conn.execute("""INSERT INTO hdp.aply_doc (aply_sn, tmplt_cd, tmplt_ver_seq, doc_type_cd, ver_seq,
                       now_yn, sect_cn, qtn_ltrt_sn_list, otsd_qtn_cn, memo_cn)
                    VALUES (%s,%s,%s,%s,%s,CASE (FALSE)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END,%s,%s,%s,%s)""",
                 (d["appl_id"], d["template_id"], d["template_version"], d["doc_type"], ver, Jsonb(d["sections"]),
                  list(d["refs"] or []), Jsonb(d.get("ext_refs") or []), memo))
    return ver


def versions(conn, d):
    return conn.execute("""SELECT aply_doc_sn ver_id, ver_seq version, memo_cn memo, reg_dt created_at FROM hdp.aply_doc
                           WHERE aply_sn=%s AND doc_type_cd=%s AND NOT (now_yn = 'Y') ORDER BY ver_seq DESC""",
                        (d["appl_id"], d["doc_type"])).fetchall()


def version_get(conn, d, version):
    return conn.execute("""SELECT aply_doc_sn ver_id, %s::bigint doc_id, ver_seq version, sect_cn sections,
                                  qtn_ltrt_sn_list refs, otsd_qtn_cn ext_refs, memo_cn memo, reg_dt created_at
                           FROM hdp.aply_doc WHERE aply_sn=%s AND doc_type_cd=%s AND ver_seq=%s AND NOT (now_yn = 'Y')""",
                        (d["doc_id"], d["appl_id"], d["doc_type"], version)).fetchone()

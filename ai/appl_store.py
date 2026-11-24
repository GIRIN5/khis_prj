"""신청(aply) 저장소 - v0.3 테이블을 화면이 쓰던 모양(appl_id, request_type, meta_dataset_ids …)으로 읽고 쓴다.

v0.3 저장 방식
  aply.application        신청 1건 (신청 유형 = 지원 사업: 중개포털 / AI바우처 / 테스트베드)
  aply.application_item   신청 대상 = 제공(offering) 1행 + 그 시점 데이터셋 버전.
                          작성 중에는 담을 때의 현재 버전, 제출하면 제출 시점 현재 버전으로 다시 고정
  aply.application_hist   진행 이력
  aply.application_doc    신청 문서 — 저장(스냅숏)마다 1행, 현재본 is_current
"""
from psycopg.types.json import Jsonb

# 화면 이름 → v0.3 칸
COLS = {"request_type": "request_type_cd", "applicant_nm": "applicant_nm", "affiliation": "affiliation_txt",
        "title": "title", "purpose": "purpose_txt", "design_id": "design_id", "cohort_query_id": "cohort_query_id",
        "provide_type": "provide_type_cd", "status": "status_cd"}

APPL_SQL = """SELECT a.application_id appl_id, a.request_type_cd request_type, a.applicant_nm, a.affiliation_txt affiliation,
       a.title, a.purpose_txt purpose, a.design_id, a.cohort_query_id, a.provide_type_cd provide_type, a.status_cd status,
       a.submitted_at, a.created_at, a.updated_at,
       coalesce((SELECT array_agg(DISTINCT o.dataset_id) FROM aply.application_item i JOIN meta.offering o USING (offering_id)
                 WHERE i.application_id=a.application_id), '{}') meta_dataset_ids,
       coalesce((SELECT array_agg(DISTINCT i.dataset_version_id) FROM aply.application_item i
                 WHERE i.application_id=a.application_id AND i.dataset_version_id IS NOT NULL), '{}') meta_version_ids
FROM aply.application a"""


def get(conn, appl_id):
    return conn.execute(APPL_SQL + " WHERE a.application_id=%s", (appl_id,)).fetchone()


def list_all(conn, where="TRUE", order="a.application_id DESC"):
    return conn.execute(f"{APPL_SQL} WHERE {where} ORDER BY {order}").fetchall()


def _offering_of(conn, dataset_ids):
    """데이터셋 → 대표 제공(제공 코드 = 데이터셋 코드, 없으면 첫 제공)과 현재 버전"""
    return conn.execute("""SELECT DISTINCT ON (d.dataset_id) d.dataset_id, o.offering_id, d.current_version_id
                           FROM meta.dataset d JOIN meta.offering o USING (dataset_id) WHERE d.dataset_id = ANY(%s)
                           ORDER BY d.dataset_id, (o.offering_cd = d.dataset_cd) DESC, o.offering_id""",
                        (list(dataset_ids),)).fetchall()


def set_datasets(conn, appl_id, dataset_ids):
    """신청 대상 교체 (작성 중)"""
    conn.execute("DELETE FROM aply.application_item WHERE application_id=%s", (appl_id,))
    for r in _offering_of(conn, dataset_ids or []):
        conn.execute("INSERT INTO aply.application_item (application_id, offering_id, dataset_version_id) VALUES (%s,%s,%s)",
                     (appl_id, r["offering_id"], r["current_version_id"]))


def pin_versions(conn, appl_id):
    """제출: 신청 대상의 버전을 제출 시점 현재 버전으로 고정. 반환: 버전 목록"""
    conn.execute("""UPDATE aply.application_item i SET dataset_version_id = d.current_version_id
                    FROM meta.offering o JOIN meta.dataset d USING (dataset_id)
                    WHERE o.offering_id = i.offering_id AND i.application_id=%s""", (appl_id,))
    return [r["v"] for r in conn.execute("SELECT DISTINCT dataset_version_id v FROM aply.application_item "
                                         "WHERE application_id=%s AND dataset_version_id IS NOT NULL", (appl_id,))]


def create(conn, vals: dict):
    ds = vals.pop("meta_dataset_ids", None) or []
    cols = {COLS[k]: v for k, v in vals.items() if k in COLS}
    cols.setdefault("status_cd", "작성중")
    cols["applicant_nm"] = cols.get("applicant_nm") or ""
    cols["title"] = cols.get("title") or ""
    aid = conn.execute(f"INSERT INTO aply.application ({', '.join(cols)}) VALUES ({', '.join('%s' for _ in cols)}) "
                       "RETURNING application_id", list(cols.values())).fetchone()["application_id"]
    set_datasets(conn, aid, ds)
    return aid


def update(conn, appl_id, sets: dict):
    ds = sets.pop("meta_dataset_ids", None)
    cols = {COLS[k]: v for k, v in sets.items() if k in COLS}
    for k in ("applicant_nm", "title"):
        if k in cols and cols[k] is None:
            cols[k] = ""
    if cols:
        conn.execute(f"UPDATE aply.application SET {', '.join(f'{k}=%s' for k in cols)}, updated_at=now() "
                     "WHERE application_id=%s", [*cols.values(), appl_id])
    if ds is not None:
        set_datasets(conn, appl_id, [int(x) for x in ds])


def add_hist(conn, appl_id, status, memo, by=None):
    conn.execute("INSERT INTO aply.application_hist (application_id, status_cd, memo_txt, changed_by) VALUES (%s,%s,%s,%s)",
                 (appl_id, status, memo, by))


def history(conn, appl_id):
    return conn.execute("SELECT status_cd status, memo_txt memo, changed_at FROM aply.application_hist "
                        "WHERE application_id=%s ORDER BY hist_id", (appl_id,)).fetchall()


# ------------------------------------------------------------------ 신청 문서 (현재본 + 저장본)
# 화면 모양: doc_id(문서 번호 = 현재본 app_doc_id), appl_id, doc_type, template_id, template_version, sections, refs, ext_refs, updated_at
DOC_SQL = """SELECT d.app_doc_id doc_id, d.application_id appl_id, d.doc_type_cd doc_type, d.template_cd template_id,
       d.template_version_no template_version, d.sections_json sections, coalesce(d.ref_document_ids, '{}') refs,
       coalesce(d.ext_refs_json, '[]') ext_refs, d.version_no, d.created_at updated_at
FROM aply.application_doc d"""


def doc(conn, doc_id):
    return conn.execute(DOC_SQL + " WHERE d.app_doc_id=%s AND d.is_current", (doc_id,)).fetchone()


def docs_of(conn, appl_id, doc_type=None):
    if doc_type:
        return conn.execute(DOC_SQL + " WHERE d.application_id=%s AND d.is_current AND d.doc_type_cd=%s",
                            (appl_id, doc_type)).fetchall()
    return conn.execute(DOC_SQL + " WHERE d.application_id=%s AND d.is_current ORDER BY d.doc_type_cd DESC", (appl_id,)).fetchall()


def doc_create(conn, appl_id, doc_type, tpl, sections):
    return conn.execute("""INSERT INTO aply.application_doc (application_id, template_cd, template_version_no, doc_type_cd,
                              version_no, is_current, sections_json) VALUES (%s,%s,%s,%s,0,TRUE,%s) RETURNING app_doc_id doc_id""",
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
        conn.execute(f"UPDATE aply.application_doc SET {', '.join(sets)}, created_at=now() WHERE app_doc_id=%s",
                     [*vals, doc_id])


def doc_delete(conn, doc_id):
    conn.execute("DELETE FROM aply.doc_edit WHERE app_doc_id=%s", (doc_id,))
    conn.execute("DELETE FROM aply.application_doc WHERE app_doc_id=%s", (doc_id,))


def snapshot(conn, d, memo):
    """저장본 1행 추가 (현재본 번호는 그대로 — 화면의 문서 번호가 바뀌지 않도록). 반환: 저장 버전 번호"""
    ver = conn.execute("""SELECT coalesce(max(version_no),0)+1 v FROM aply.application_doc
                          WHERE application_id=%s AND doc_type_cd=%s""", (d["appl_id"], d["doc_type"])).fetchone()["v"]
    conn.execute("""INSERT INTO aply.application_doc (application_id, template_cd, template_version_no, doc_type_cd, version_no,
                       is_current, sections_json, ref_document_ids, ext_refs_json, memo_txt)
                    VALUES (%s,%s,%s,%s,%s,FALSE,%s,%s,%s,%s)""",
                 (d["appl_id"], d["template_id"], d["template_version"], d["doc_type"], ver, Jsonb(d["sections"]),
                  list(d["refs"] or []), Jsonb(d.get("ext_refs") or []), memo))
    return ver


def versions(conn, d):
    return conn.execute("""SELECT app_doc_id ver_id, version_no version, memo_txt memo, created_at FROM aply.application_doc
                           WHERE application_id=%s AND doc_type_cd=%s AND NOT is_current ORDER BY version_no DESC""",
                        (d["appl_id"], d["doc_type"])).fetchall()


def version_get(conn, d, version):
    return conn.execute("""SELECT app_doc_id ver_id, %s::bigint doc_id, version_no version, sections_json sections,
                                  ref_document_ids refs, ext_refs_json ext_refs, memo_txt memo, created_at
                           FROM aply.application_doc WHERE application_id=%s AND doc_type_cd=%s AND version_no=%s AND NOT is_current""",
                        (d["doc_id"], d["appl_id"], d["doc_type"], version)).fetchone()

"""의료기관 Agent → HealthDCAT-KR 버전 (SFR-056, 2·3차 — 꺼 둠)"""
import hashlib
from datetime import date

from psycopg.types.json import Jsonb

from backend.services.metadata import *  # noqa: F401,F403
from backend.services.metadata import SearchHold, attrs, log_hold, profile_id, sensitive_scan, set_status, typed  # noqa: F401

# ------------------------------------------------------------------ 의료기관 Agent → HealthDCAT-KR 버전 (SFR-056)
def ensure_agent_catalog(conn):
    """Agent 카탈로그 — 병원 Agent 3곳이 동시에 처음 전송해도 하나만 만들어지도록 ON CONFLICT (11/16 경북대 누락 원인)"""
    kheis = ensure_org(conn, "한국보건의료정보원", "공공기관")
    conn.execute("""INSERT INTO meta.catalog (catalog_cd, parent_catalog_id, title, description_txt, publisher_org_id, channel_cd)
                    VALUES ('AGENT-BASELINE', (SELECT catalog_id FROM meta.catalog WHERE catalog_cd='PORTAL'),
                            '의료기관 Baseline (OMOP CDM)', '의료기관 배포SW가 생성한 메타데이터', %s, 'Agent')
                    ON CONFLICT (catalog_cd) DO NOTHING""", (kheis,))
    return conn.execute("SELECT catalog_id FROM meta.catalog WHERE catalog_cd='AGENT-BASELINE'").fetchone()


def sync_agent(conn, org_id, org_nm, p):
    """Agent 가 보낸 메타데이터·항목정의서를 등록 (데이터셋 + 제공 1건 'Agent' 창구).
    처음이면 1번 버전을 바로 '적용', 이후 내용이 바뀌면 새 버전을 '검증' 상태로 만들어 관리자 승인을 기다린다."""
    code = f"AGENT-{org_id}-{p['dataset_key']}"[:40]
    a = {x["attr_cd"]: x for x in attrs(conn)}
    if "DS_TITLE" not in a:
        return None
    oid = ensure_org(conn, org_nm, "의료기관")
    cat = ensure_agent_catalog(conn)
    d = conn.execute("SELECT * FROM meta.dataset WHERE dataset_cd=%s", (code,)).fetchone()
    if not d:
        d = conn.execute("""INSERT INTO meta.dataset (dataset_cd, dataset_kind_cd, category_cd, dataset_type_cd, lv3_source_ref, created_by)
                            VALUES (%s,'단일','임상','Baseline DB',%s,'Agent') RETURNING *""",
                         (code, f"agent:{org_id}:{p['dataset_key']}")).fetchone()
        conn.execute("""INSERT INTO meta.offering (offering_cd, dataset_id, catalog_id, provider_type_cd, access_type_cd, created_by)
                        VALUES (%s,%s,%s,'단독','PORTAL','Agent')""", (code, d["dataset_id"], cat["catalog_id"]))
    period = f'{p.get("temporal_start") or ""} ~ {p.get("temporal_end") or ""}'
    rows = [("DS_TITLE", p["title"]), ("DS_DESCRIPTION", p.get("description")), ("DS_PUBLISHER", org_nm),
            ("DS_PUBLISHER_MANAGER", org_nm), ("DS_TEMPORAL", period if p.get("temporal_start") else None),
            ("DS_NUMBEROFUNIQUEINDIVIDUALS", p.get("person_cnt")), ("DS_NUMBEROFRECORDS", p.get("record_cnt")),
            ("DS_ACCESSRIGHTS", "제한 공개"), ("DS_HASPERSONALDATA", "가명정보 (Agent가 개인정보 컬럼 탐지·제외)"),
            ("DS_HASCODINGSYSTEM", "OMOP CDM (SNOMED · LOINC · RxNorm · KCD)")]
    rows += [("DS_KEYWORD", k) for k in (p.get("keywords") or [])[:12]]
    rows += [("DS_HEALTHTHEME", t) for t in (p.get("themes") or [])[:6]]
    rows = [(c, v) for c, v in rows if c in a]
    new_sig = repr(sorted((k, str(v)) for k, v in rows if v)) + repr(sorted(
        (t["table_nm"], e["column_nm"], e.get("data_type")) for t in p["tables"] for e in t["elements"]))
    h = hashlib.md5(new_sig.encode()).hexdigest()[:12]
    cur = d["current_version_id"]
    if cur:
        old = conn.execute("SELECT change_txt FROM meta.dataset_version WHERE dataset_version_id=%s", (cur,)).fetchone()
        if old and (old["change_txt"] or "").endswith(h):
            return cur
        pend = conn.execute("""SELECT dataset_version_id FROM meta.dataset_version WHERE dataset_id=%s AND status_cd IN ('검증','승인')
                               AND created_by='Agent'""", (d["dataset_id"],)).fetchone()
        if pend:
            if (conn.execute("SELECT change_txt FROM meta.dataset_version WHERE dataset_version_id=%s",
                             (pend["dataset_version_id"],)).fetchone()["change_txt"] or "").endswith(h):
                return pend["dataset_version_id"]
            conn.execute("DELETE FROM meta.dataset_version WHERE dataset_version_id=%s", (pend["dataset_version_id"],))
    seq = conn.execute("SELECT coalesce(max(version_no),0)+1 s FROM meta.dataset_version WHERE dataset_id=%s", (d["dataset_id"],)).fetchone()["s"]
    batch = conn.execute("""INSERT INTO meta.load_batch (batch_nm, upload_type_cd, source_type_cd, status_cd, created_by)
                            VALUES (%s,'Agent','Agent','적용','Agent') RETURNING batch_id""", (f"{org_nm} Agent 메타데이터 전송",)).fetchone()["batch_id"]
    doc = conn.execute("""INSERT INTO meta.source_doc (batch_id, org_id, file_nm, doc_kind_cd, doc_yr, use_cd)
                          VALUES (%s,%s,%s,'Agent 스캔',%s,'주원천') RETURNING source_doc_id""",
                       (batch, oid, f"Agent 스캔 ({org_nm} OMOP CDM)", date.today().year)).fetchone()["source_doc_id"]
    vid = conn.execute("""INSERT INTO meta.dataset_version (dataset_id, version_no, profile_id, batch_id, provider_org_id, status_cd,
                          created_by, updated_by, change_txt) VALUES (%s,%s,%s,%s,%s,'작성','Agent','Agent',%s)
                          RETURNING dataset_version_id""",
                       (d["dataset_id"], seq, profile_id(conn), batch, oid, f"Agent 자동 생성 · {h}")).fetchone()["dataset_version_id"]
    seqs = {}
    for code_, val in rows:
        if val in (None, ""):
            continue
        seqs[code_] = seqs.get(code_, 0) + 1
        col, _ = typed(conn, a[code_], val)
        conn.execute("""INSERT INTO meta.metadata_value (dataset_version_id, attribute_id, value_no, value_txt, value_num, value_dt,
                             value_end_dt, value_uri, code_value_id, org_id, raw_value, origin_cd, fill_status_cd, evidence_doc_id,
                             evidence_loc_txt, created_by)
                             VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'시스템','시스템 부여',%s,'Agent 스캔 (OMOP CDM)','Agent')""",
                          (vid, a[code_]["attribute_id"], seqs[code_], col["value_txt"], col["value_num"], col["value_dt"],
                           col["value_end_dt"], col["value_uri"], col["code_value_id"], col["org_id"], str(val), doc))
    for i, t in enumerate(p["tables"], 1):
        tid = conn.execute("""INSERT INTO meta.data_table (dataset_version_id, table_no, table_nm, table_ko_nm, detail_level_cd, row_cnt,
                              column_cnt, source_doc_id) VALUES (%s,%s,%s,%s,'항목정의서',%s,%s,%s) RETURNING table_id""",
                           (vid, i, t["table_nm"], t.get("table_kor") or t["table_nm"], t.get("row_cnt"), len(t["elements"]), doc)).fetchone()["table_id"]
        for j, e in enumerate(t["elements"], 1):
            # 항목 통계(빈 값 비율 · 고유값 · 최소/최대 · 상위 값, 10명 미만은 Agent가 이미 숨김)도 같은 행에 (v0.3 — 옛 hdp.tb_data_element 흡수)
            conn.execute("""INSERT INTO meta.data_element (table_id, element_no, column_nm, column_ko_nm, description_txt, data_type_txt, is_provided,
                            unit_txt, null_ratio, distinct_cnt, min_value, max_value, top_values, profiled_at, std_code_value_id)
                            VALUES (%s,%s,%s,%s,%s,%s,TRUE,%s,%s,%s,%s,%s,%s,now(),
                                    (SELECT v.code_value_id FROM cmm.code_value v JOIN cmm.code_set s USING (code_set_id)
                                     WHERE s.set_cd='STD_TERM' AND v.code=%s))""",
                         (tid, j, e["column_nm"], e.get("element_nm"), e.get("description"), e.get("data_type"), e.get("unit"),
                          e.get("null_ratio"), e.get("distinct_cnt"), e.get("min_val"), e.get("max_val"),
                          Jsonb(e["top_values"]) if e.get("top_values") else None, e.get("std_term_id")))
    sens = sensitive_scan([(x, str(v)) for x, v in rows])
    conn.execute("UPDATE meta.dataset_version SET sensitive_check=%s WHERE dataset_version_id=%s",
                 (Jsonb({"checked_at": str(date.today()), "items": sens}), vid))
    set_status(conn, vid, "submit", "Agent")
    if not cur:
        set_status(conn, vid, "approve", "Agent")
        try:
            with conn.transaction():
                set_status(conn, vid, "apply", "Agent")
        except SearchHold as e:     # 검색 시험이 막으면 '승인'으로 두고 관리자 판단
            log_hold(conn, e, "Agent 첫 등록")
    return vid

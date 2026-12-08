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
    conn.execute("""INSERT INTO hdp.mtdt_ctlg (ctlg_cd, up_ctlg_sn, ttl, expln_cn, pblcn_inst_sn, cnter_cd)
                    VALUES ('AGENT-BASELINE', (SELECT ctlg_sn catalog_id FROM hdp.mtdt_ctlg WHERE ctlg_cd='PORTAL'),
                            '의료기관 Baseline (OMOP CDM)', '의료기관 배포SW가 생성한 메타데이터', %s, 'Agent')
                    ON CONFLICT (ctlg_cd) DO NOTHING""", (kheis,))
    return conn.execute("SELECT ctlg_sn catalog_id FROM hdp.mtdt_ctlg WHERE ctlg_cd='AGENT-BASELINE'").fetchone()


def sync_agent(conn, org_id, org_nm, p):
    """Agent 가 보낸 메타데이터·항목정의서를 등록 (데이터셋 + 제공 1건 'Agent' 창구).
    처음이면 1번 버전을 바로 '적용', 이후 내용이 바뀌면 새 버전을 '검증' 상태로 만들어 관리자 승인을 기다린다."""
    code = f"AGENT-{org_id}-{p['dataset_key']}"[:40]
    a = {x["attr_cd"]: x for x in attrs(conn)}
    if "DS_TITLE" not in a:
        return None
    oid = ensure_org(conn, org_nm, "의료기관")
    cat = ensure_agent_catalog(conn)
    d = conn.execute("SELECT datst_sn dataset_id, datst_cd dataset_cd, up_datst_sn parent_dataset_id, datst_knd_cd dataset_kind_cd, datst_se_cd category_cd, datst_type_cd dataset_type_cd, oper_stts_cd lifecycle_cd, now_ver_sn current_version_id, sou_lnkg_nm lv3_source_ref, reg_dt created_at, rgtr_id created_by FROM hdp.mtdt_datst WHERE datst_cd=%s", (code,)).fetchone()
    if not d:
        d = conn.execute("""INSERT INTO hdp.mtdt_datst (datst_cd, datst_knd_cd, datst_se_cd, datst_type_cd, sou_lnkg_nm, rgtr_id)
                            VALUES (%s,'단일','임상','Baseline DB',%s,'Agent') RETURNING *""",
                         (code, f"agent:{org_id}:{p['dataset_key']}")).fetchone()
        conn.execute("""INSERT INTO hdp.mtdt_pvsn (pvsn_cd, datst_sn, ctlg_sn, pvsn_type_cd, aply_mth_cd, rgtr_id)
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
        old = conn.execute("SELECT chg_cn change_txt FROM hdp.mtdt_datst_ver WHERE datst_ver_sn=%s", (cur,)).fetchone()
        if old and (old["change_txt"] or "").endswith(h):
            return cur
        pend = conn.execute("""SELECT datst_ver_sn dataset_version_id FROM hdp.mtdt_datst_ver WHERE datst_sn=%s AND stts_cd IN ('검증','승인')
                               AND rgtr_id='Agent'""", (d["dataset_id"],)).fetchone()
        if pend:
            if (conn.execute("SELECT chg_cn change_txt FROM hdp.mtdt_datst_ver WHERE datst_ver_sn=%s",
                             (pend["dataset_version_id"],)).fetchone()["change_txt"] or "").endswith(h):
                return pend["dataset_version_id"]
            conn.execute("DELETE FROM hdp.mtdt_datst_ver WHERE datst_ver_sn=%s", (pend["dataset_version_id"],))
    seq = conn.execute("SELECT coalesce(max(ver_seq),0)+1 s FROM hdp.mtdt_datst_ver WHERE datst_sn=%s", (d["dataset_id"],)).fetchone()["s"]
    batch = conn.execute("""INSERT INTO hdp.mtdt_load_bndl (load_nm, load_type_cd, sou_shp_cd, stts_cd, rgtr_id)
                            VALUES (%s,'Agent','Agent','적용','Agent') RETURNING load_sn batch_id""", (f"{org_nm} Agent 메타데이터 전송",)).fetchone()["batch_id"]
    doc = conn.execute("""INSERT INTO hdp.mtdt_sou_doc (load_sn, inst_sn, file_nm, doc_knd_cd, doc_yr, utlz_se_cd)
                          VALUES (%s,%s,%s,'Agent 스캔',(%s)::text,'주원천') RETURNING sou_doc_sn source_doc_id""",
                       (batch, oid, f"Agent 스캔 ({org_nm} OMOP CDM)", date.today().year)).fetchone()["source_doc_id"]
    vid = conn.execute("""INSERT INTO hdp.mtdt_datst_ver (datst_sn, ver_seq, std_ver_sn, load_sn, pvsn_inst_sn, stts_cd,
                          rgtr_id, mdfr_id, chg_cn) VALUES (%s,%s,%s,%s,%s,'작성','Agent','Agent',%s)
                          RETURNING datst_ver_sn dataset_version_id""",
                       (d["dataset_id"], seq, profile_id(conn), batch, oid, f"Agent 자동 생성 · {h}")).fetchone()["dataset_version_id"]
    seqs = {}
    for code_, val in rows:
        if val in (None, ""):
            continue
        seqs[code_] = seqs.get(code_, 0) + 1
        col, _ = typed(conn, a[code_], val)
        conn.execute("""INSERT INTO hdp.mtdt_vl (datst_ver_sn, atrb_sn, vl_seq, vl_cn, vl_cnt, vl_ymd,
                             vl_end_ymd, vl_url_addr, cd_sn, inst_sn, orgtxt_cn, vl_src_cd, stsf_stts_cd, bss_doc_sn,
                             bss_pstn_cn, rgtr_id)
                             VALUES (%s,%s,%s,%s,%s,to_char((%s)::date, 'YYYYMMDD'),to_char((%s)::date, 'YYYYMMDD'),%s,%s,%s,%s,'시스템','시스템 부여',%s,'Agent 스캔 (OMOP CDM)','Agent')""",
                          (vid, a[code_]["attribute_id"], seqs[code_], col["value_txt"], col["value_num"], col["value_dt"],
                           col["value_end_dt"], col["value_uri"], col["code_value_id"], col["org_id"], str(val), doc))
    for i, t in enumerate(p["tables"], 1):
        tid = conn.execute("""INSERT INTO hdp.mtdt_datst_tbl (datst_ver_sn, tbl_seq, tbl_eng_nm, tbl_korn_nm, dtl_level_cd, row_cnt,
                              col_cnt, sou_doc_sn) VALUES (%s,%s,%s,%s,'항목정의서',%s,%s,%s) RETURNING datst_tbl_sn table_id""",
                           (vid, i, t["table_nm"], t.get("table_kor") or t["table_nm"], t.get("row_cnt"), len(t["elements"]), doc)).fetchone()["table_id"]
        for j, e in enumerate(t["elements"], 1):
            # 항목 통계(빈 값 비율 · 고유값 · 최소/최대 · 상위 값, 10명 미만은 Agent가 이미 숨김)도 같은 행에 (v0.3 — 옛 hdp.tb_data_element 흡수)
            conn.execute("""INSERT INTO hdp.mtdt_datst_artcl (datst_tbl_sn, artcl_seq, col_nm, col_korn_nm, expln_cn, data_frm_nm, pvsn_yn,
                            unit_nm, omsn_rt, unq_vl_cnt, min_cn, max_cn, freq_vl_cn, dgns_dt, std_cd_sn)
                            VALUES (%s,%s,%s,%s,%s,%s,CASE (TRUE)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END,%s,%s,%s,%s,%s,%s,now(),
                                    (SELECT v.cd_sn code_value_id FROM hdp.com_cd v JOIN hdp.com_cd_group s USING (cd_group_sn)
                                     WHERE s.cd_group_cd='STD_TERM' AND v.cd=%s))""",
                         (tid, j, e["column_nm"], e.get("element_nm"), e.get("description"), e.get("data_type"), e.get("unit"),
                          e.get("null_ratio"), e.get("distinct_cnt"), e.get("min_val"), e.get("max_val"),
                          Jsonb(e["top_values"]) if e.get("top_values") else None, e.get("std_term_id")))
    sens = sensitive_scan([(x, str(v)) for x, v in rows])
    conn.execute("UPDATE hdp.mtdt_datst_ver SET prvc_insp_cn=%s WHERE datst_ver_sn=%s",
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

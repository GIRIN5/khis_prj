"""메타데이터 저장 — 기관 · 속성 · 버전(작성→검증→승인→적용) · 값 · 검색 문서 안전 갱신 · 상세 조회

구조
  * cmm  공통: 기관(organization·org_name) · 코드(code_set → code_value) · 변경 이력(audit_log) · 이벤트 기록(event_log)
  * meta 메타데이터: 데이터셋(dataset) ↔ 제공(offering, 창구별 = 의정원 리스트 1행) · 버전(dataset_version)
         속성(attribute) ↔ 판별 구성(profile_attribute) · 값(metadata_value, 칸 하나 = 1행 + 충족 상태 + 근거)
  * srch 검색 문서(search_doc)는 refresh_search 가 만들고(시험 통과 시 반영), 검색 자체는 backend/services/search.py

  값 고르는 규칙: 그 창구(제공)가 쓴 값 → 없으면 데이터셋 공통 대표값 (hdp.pick_txt 와 같음)
  버전 흐름: 작성 → 검증 → 승인/반려 → 적용(이전 적용본은 종료)
  적용 = 검색 시험을 통과해야 반영 (차단 케이스 실패 시 적용 보류 · 관리자 강제 적용 가능)
"""
import hashlib
import re
from datetime import date

from psycopg.types.json import Jsonb

S = "meta"
ACCESS_KO = {"PORTAL": "포털신청", "LINK": "링크연결"}
ACCESS_CD = {v: k for k, v in ACCESS_KO.items()}

# ------------------------------------------------------------------ 값 변환
CODE_MATCH = {  # 가공값 → 코드 (code_set.set_cd 기준)
    "ACCESS_RIGHTS": [(r"^제한|신청|심의|restricted", "RESTRICTED"), (r"^비공개|non.?public", "NON_PUBLIC"), (r"^공개|개방|public", "PUBLIC")],
}
# 주제 분류 판정 단어는 cmm.code_value(THEME).match_terms 에 있음 (C-06). 아래는 코드표가 없을 때만 씀
TOPICS = {
    "암": ["암", "종양", "cancer", "백혈병", "림프종"],
    "심뇌혈관": ["심장", "심혈관", "뇌졸중", "뇌혈관", "심근", "심정지", "고혈압", "부정맥", "심부전", "관상동맥"],
    "감염병": ["감염", "결핵", "코로나", "covid", "인플루엔자", "예방접종", "백신", "폐렴", "패혈증", "간염", "hpv"],
}
SENSITIVE = [
    ("주민등록번호", r"\b\d{6}\s*-\s*[1-8]\d{6}\b"),
    ("휴대전화번호", r"\b01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}\b"),
    ("전화번호", r"\b0\d{1,2}[-.)]\s?\d{3,4}[-.]\d{4}\b"),
    ("이메일", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    ("여권·운전면허 의심", r"\b[A-Z]{1,2}\d{7,8}\b"),
    ("환자 식별 의심", r"(환자|성명|이름)\s*[:：]\s*[가-힣]{2,4}\b"),
]


class SearchHold(Exception):
    """검색 시험(차단 케이스) 실패로 반영 보류 — run: refresh_run 행, tests: 케이스별 결과(eval_tests)"""

    def __init__(self, run, tests):
        self.run, self.tests = run, tests
        fails = [t for t in tests if not t["is_pass"] and t.get("is_blocking")]
        super().__init__("검색 시험 실패로 적용을 보류했습니다: " + ", ".join(
            f'{t["case_cd"]} \'{t["query_txt"]}\' 기대 {t["expected_cnt"]}건 · 실제 {t["actual_cnt"]}건' for t in fails))


def processed(note, prefix):
    """수집 양식 비고 '가공: X. 설명' / '가공 제안: X' 에서 X만 꺼냄"""
    if not note:
        return None
    pat = prefix + (r"(?! 제안)" if prefix == "가공" else "") + r"(?:\([^)]*\))?\s*:\s*(.+)"
    m = re.search(pat, note.strip(), re.S)
    if not m:
        return None
    v = re.split(r"(?<!\d)\.\s|(?<!\d)\.$|\n| — ", m.group(1).strip())[0].strip()
    return v.strip("'\"‘’“” ") or None


def to_num(s):
    if s is None:
        return None
    t = re.sub(r"[,\s]", "", str(s))
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)(명|건|세|개|년)?", t)
    return float(m.group(1)) if m else None


def to_period(*cands):
    for s in cands:
        if not s:
            continue
        m = re.search(r"(\d{4})[.-](\d{1,2})[.-](\d{1,2})\.?\s*[~/]\s*(\d{4})[.-](\d{1,2})[.-](\d{1,2})", str(s))
        if m:
            g = list(map(int, m.groups()))
            try:
                return date(g[0], g[1], g[2]), date(g[3], g[4], g[5])
            except ValueError:
                return None
    return None


def code_lookup(conn, code_set_id, text):
    if not code_set_id or not text:
        return None
    t = str(text).strip()
    r = conn.execute("""SELECT cd_sn code_value_id FROM hdp.com_cd WHERE cd_group_sn=%s
                        AND (lower(cd)=lower(%s) OR cd_nm=%s OR indct_nm=%s)""", (code_set_id, t, t, t)).fetchone()
    if r:
        return r["code_value_id"]
    cs = conn.execute("SELECT cd_group_cd set_cd FROM hdp.com_cd_group WHERE cd_group_sn=%s", (code_set_id,)).fetchone()
    for pat, code in CODE_MATCH.get(cs["set_cd"] if cs else "", []):
        if re.search(pat, t, re.I):
            r = conn.execute("SELECT cd_sn code_value_id FROM hdp.com_cd WHERE cd_group_sn=%s AND cd=%s", (code_set_id, code)).fetchone()
            return r["code_value_id"] if r else None
    return None


def typed(conn, attr, val, raw=None):
    """값 문자열 → 값 컬럼 dict (v0.2 컬럼명). 바꾸지 못하면 value_txt 로 남기고 problem 을 돌려줌"""
    col = dict(value_txt=None, value_num=None, value_dt=None, value_end_dt=None, value_uri=None, code_value_id=None, org_id=None)
    if val is None or str(val).strip() == "":
        return col, None
    vt, s = attr["value_type_cd"], str(val).strip()
    problem = None
    if vt == "NUM":
        col["value_num"] = to_num(s)
        if col["value_num"] is None:
            col["value_txt"], problem = s, "숫자로 바꾸지 못함"
    elif vt == "PERIOD":
        p = to_period(s, raw)
        if p:
            col["value_dt"], col["value_end_dt"] = p
        else:
            col["value_txt"], problem = s, "기간(YYYY-MM-DD ~ YYYY-MM-DD)으로 바꾸지 못함"
    elif vt == "DATE":
        p = re.search(r"(\d{4})[.-](\d{1,2})[.-](\d{1,2})", s)
        try:
            col["value_dt"] = date(*map(int, p.groups())) if p else None
        except ValueError:
            col["value_dt"] = None
        if not col["value_dt"]:
            col["value_txt"], problem = s, "날짜로 바꾸지 못함"
    elif vt in ("URI", "LINK"):
        m = re.search(r"https?://\S+", s)
        if m:
            col["value_uri"] = m.group(0).rstrip(").,")
        else:
            col["value_txt"], problem = s, "URL 형식 아님"
    elif vt == "CODE" and attr.get("code_set_id"):
        col["code_value_id"] = code_lookup(conn, attr.get("code_set_id"), s)
        if not col["code_value_id"]:
            col["value_txt"], problem = s, "허용된 코드값이 아님"
    elif vt == "ORG":
        col["org_id"] = find_org(conn, s)
        if not col["org_id"]:
            col["value_txt"] = s
    else:
        col["value_txt"] = s
    return col, problem


def sensitive_scan(items):
    """items: [(라벨, 문자열)] → [{label, kind, sample}]"""
    out = []
    for label, text in items:
        for kind, rx in SENSITIVE:
            m = re.search(rx, str(text or ""))
            if m:
                s = m.group(0)
                out.append({"label": label, "kind": kind, "sample": s[:3] + "***" + s[-2:] if len(s) > 6 else "***"})
    return out


def audit(conn, entity, entity_id, action, before=None, after=None, user="관리자", field=None, reason=None):
    conn.execute("""INSERT INTO hdp.com_chg_hstry (trgt_tbl_nm, trgt_sn, artcl_nm, chg_se_cd, chg_bfr_cn, chg_aftr_cn, chg_rsn_cn, chnrg_id)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                 (entity, entity_id, field, action, Jsonb(before) if before is not None else None,
                  Jsonb(after) if after is not None else None, reason, user or "관리자"))


# ------------------------------------------------------------------ 기관
def find_org(conn, name):
    name = (name or "").strip()
    if not name:
        return None
    r = conn.execute("""SELECT inst_sn org_id FROM hdp.com_inst WHERE inst_nm=%s
                        UNION ALL SELECT inst_sn org_id FROM hdp.com_inst_nm_list WHERE inst_nm=%s LIMIT 1""", (name, name)).fetchone()
    return r["org_id"] if r else None


def ensure_org(conn, name, org_type=None, agent_cd=None, user="시스템", source=None):
    """기관명 → org_id (기관 확인 관문 backend.services.orgs.resolve — 11/27)
    같은 이름 → 그 기관 / 띄어쓰기·법인 표기만 다름 → 그 기관(표기를 별칭으로) / 처음 보는 이름 → 미확정 기관 (관리자 › 기관 관리에서 확인)"""
    from backend.services import orgs
    return orgs.resolve(conn, name, org_type=org_type, user=user, source=source)


# ------------------------------------------------------------------ 속성 (개념 attribute + 판별 구성 profile_attribute)
STORE_COMPAT = {"VALUE": "METADATA_VALUE", "CATALOG": "CATALOG", "VERSION": "DATASET_VERSION", "DATASET": "DATASET",
                "OFFERING": "OFFERING", "SYSTEM": "SYSTEM", "CONTS": "CONTS"}
WEIGHT_OF = {"DS_TITLE": 5, "DS_PUBLISHER": 5, "DS_PUBLISHER_MANAGER": 5, "DS_KEYWORD": 4, "DS_DESCRIPTION": 2, "HDP_ITEM_INFO": 2}


def profile_id(conn):
    return conn.execute("""SELECT std_ver_sn profile_id FROM hdp.mtdt_std_ver WHERE stts_cd='적용'
                           ORDER BY to_date(pblcn_ymd, 'YYYYMMDD') DESC NULLS LAST, std_ver_sn DESC LIMIT 1""").fetchone()["profile_id"]


def attrs(conn, active_only=True):
    """현재 적용 판의 속성 목록. 화면 호환용 별칭(attr_code·class_name·requirement·value_type·display_order·store_target)을 함께 돌려줌"""
    rows = conn.execute(f"""SELECT a.atrb_sn attribute_id, a.atrb_cd attr_cd, a.src_se_cd namespace_cd, a.cls_cd class_cd, a.rdf_atrb_nm rdf_property, a.eng_nm en_nm, a.korn_nm label_ko, a.dfn_cn definition_txt, a.mtdt_level_cd meta_level_cd, a.vl_type_cd value_type_cd, (a.rept_prm_yn = 'Y') is_repeatable, a.cd_group_sn code_set_id, a.strg_pstn_cd store_target_cd, a.strg_col_nm store_column_txt, a.com_rmrk_cn common_note_txt, pa.rqt_level_cd requirement_cd, pa.indct_seq display_no, (pa.use_yn = 'Y') is_active, cs.cd_group_nm code_set_name
                            FROM hdp.mtdt_atrb a JOIN hdp.mtdt_std_ver_atrb pa USING (atrb_sn)
                            LEFT JOIN hdp.com_cd_group cs ON cs.cd_group_sn = a.cd_group_sn
                            WHERE pa.std_ver_sn = %s {"AND pa.use_yn = 'Y'" if active_only else ""}
                            ORDER BY pa.indct_seq, a.atrb_sn""", (profile_id(conn),)).fetchall()
    for a in rows:
        a.update(attr_code=a["attr_cd"], class_name=a["class_cd"], requirement=a["requirement_cd"], value_type=a["value_type_cd"],
                 definition=a["definition_txt"], display_order=a["display_no"], store_target=STORE_COMPAT.get(a["store_target_cd"]),
                 search_weight=WEIGHT_OF.get(a["attr_cd"], 1))
    return rows


# ------------------------------------------------------------------ 값 읽기
VALUE_SQL = """
SELECT m.vl_sn value_id, m.datst_ver_sn dataset_version_id, m.atrb_sn attribute_id, m.pvsn_sn offering_id, m.vl_seq value_no, m.lang_cd, m.vl_cn value_txt, m.vl_cnt value_num, to_date(m.vl_ymd, 'YYYYMMDD') value_dt, to_date(m.vl_end_ymd, 'YYYYMMDD') value_end_dt, m.vl_url_addr value_uri, m.cd_sn code_value_id, m.inst_sn org_id, m.orgtxt_cn raw_value, m.vl_src_cd origin_cd, m.stsf_stts_cd fill_status_cd, (m.rprs_yn = 'Y') is_preferred, m.rvw_stts_cd review_cd, m.rmrk_cn note_txt, m.bss_doc_sn evidence_doc_id, m.bss_pstn_cn evidence_loc_txt, m.bss_orgtxt_cn evidence_quote_txt, m.reg_dt created_at, m.rgtr_id created_by, a.atrb_cd attr_code, a.cls_cd class_name, a.korn_nm label_ko, a.rdf_atrb_nm rdf_property, a.vl_type_cd value_type,
       pa.indct_seq display_order, pa.rqt_level_cd requirement, cv.cd code,
       COALESCE(cv.cd_nm, og.inst_nm, m.vl_cn, trim_scale(m.vl_cnt)::text,
                to_date(m.vl_ymd, 'YYYYMMDD')::text || COALESCE(' ~ ' || to_date(m.vl_end_ymd, 'YYYYMMDD')::text, ''), m.vl_url_addr,
                (SELECT max(t.ttl) FROM hdp.srch_doc t WHERE t.datst_sn = m.trgt_datst_sn)) AS value,   -- 12/23: 값이 다른 데이터셋이면 그 이름
       o.pvsn_cd offering_cd, m.bss_doc_sn doc_id, sd.file_nm file_name, m.bss_pstn_cn evidence_loc,
       CASE WHEN m.bss_doc_sn IS NULL THEN 0 ELSE 1 END evidence_cnt,
       m.rmrk_cn own_note_txt, COALESCE(m.rmrk_cn, a.com_rmrk_cn) note_txt
FROM hdp.mtdt_vl m
JOIN hdp.mtdt_atrb a USING (atrb_sn)
JOIN hdp.mtdt_datst_ver v USING (datst_ver_sn)
LEFT JOIN hdp.mtdt_std_ver_atrb pa ON pa.atrb_sn = m.atrb_sn AND pa.std_ver_sn = v.std_ver_sn
LEFT JOIN hdp.com_cd cv ON cv.cd_sn = m.cd_sn
LEFT JOIN hdp.com_inst og ON og.inst_sn = m.inst_sn
LEFT JOIN hdp.mtdt_pvsn o ON o.pvsn_sn = m.pvsn_sn
LEFT JOIN hdp.mtdt_sou_doc sd ON sd.sou_doc_sn = m.bss_doc_sn
WHERE m.datst_ver_sn = %s
ORDER BY pa.indct_seq, m.atrb_sn, (m.pvsn_sn IS NULL), m.vl_seq"""


def _row_compat(x):
    x["value_seq"], x["value_origin"], x["note"] = x["value_no"], x["origin_cd"], x["note_txt"]
    x["value_text"], x["value_date"], x["value_date_end"] = x["value_txt"], x["value_dt"], x["value_end_dt"]
    x["fill_status"] = x["fill_status_cd"]
    x["scope"] = "창구" if x["offering_id"] else "공통"
    st = "원천에 있음 · 아직 입력 안 됨" if x["fill_status_cd"] == "확보" else x["fill_status_cd"]
    x["missing_reason"] = None if x["value"] else (st + (f' — {x["note_txt"]}' if x["note_txt"] else ""))
    return x


def version_values(conn, version_id, offering_id=None, scoped=True):
    """버전의 값. scoped=True 면 속성마다 '그 창구가 쓴 값 → 없으면 공통 대표값' 하나의 묶음만 남김"""
    rows = [_row_compat(r) for r in conn.execute(VALUE_SQL, (version_id,)).fetchall()]
    if not scoped:
        return rows
    by = {}
    for r in rows:
        by.setdefault(r["attribute_id"], []).append(r)
    out = []
    for aid, xs in by.items():
        mine = [x for x in xs if offering_id and x["offering_id"] == offering_id]
        common = [x for x in xs if x["offering_id"] is None and (x["is_preferred"] or not x["value"])]
        pick = next((g for g in (mine, common) if any(x["value"] for x in g)), None)
        if pick is None:   # 값이 없으면 충족 상태(왜 비었는지)만
            pick = (mine or common or xs)[:1]
        out += [x for x in pick if x["value"]] or pick[:1]
    return out


def standard_links(conn, dataset_id, offering_id):
    """HealthDCAT-KR 연결 항목 — 다른 표에 이미 있는 값 (12/23): 묶음 · 연도판 · 게시 논문 수 · 자료집 · 제한 정보 · 카탈로그 상하위"""
    return conn.execute("""
        SELECT d.datst_knd_cd kind,
               (SELECT max(s.ttl) FROM hdp.srch_doc s WHERE s.datst_sn = d.up_datst_sn) parent_title,
               (SELECT array_agg(x.ttl ORDER BY x.datst_cd) FROM (SELECT c.datst_cd, max(s.ttl) ttl FROM hdp.mtdt_datst c
                  JOIN hdp.srch_doc s ON s.datst_sn = c.datst_sn
                 WHERE c.up_datst_sn = d.datst_sn AND c.datst_knd_cd = '연도판' AND c.oper_stts_cd = '운영' GROUP BY 1) x) edition_titles,
               (SELECT count(DISTINCT p.ltrt_sn) FROM hdp.rsch_datst_ltrt dp JOIN hdp.rsch_ltrt p USING (ltrt_sn)
                 WHERE dp.datst_sn = d.datst_sn AND dp.jgmt_cd = '확인' AND coalesce(dp.aprv_cd, '') <> '반려' AND NOT (p.rcntt_yn = 'Y')) paper_cnt,
               (SELECT g.ttl FROM hdp.mtdt_dtbk g WHERE g.dtbk_cd = o.dtbk_cd) guide_title, o.lmt_cn restriction_txt,
               (SELECT u.ttl FROM hdp.mtdt_ctlg u WHERE u.ctlg_sn = k.up_ctlg_sn) catalog_parent,
               (SELECT array_agg(u.ttl ORDER BY u.ctlg_sn) FROM hdp.mtdt_ctlg u WHERE u.up_ctlg_sn = k.ctlg_sn) catalog_children,
               (SELECT c.cd_nm FROM hdp.com_cd c WHERE c.cd_sn = k.tpc_cd_sn) catalog_theme, k.lang_cd,
               (SELECT count(*) FROM hdp.mtdt_pvsn x WHERE x.ctlg_sn = k.ctlg_sn AND x.stts_cd = '게시') record_cnt
          FROM hdp.mtdt_datst d LEFT JOIN hdp.mtdt_pvsn o ON o.pvsn_sn = %s LEFT JOIN hdp.mtdt_ctlg k ON k.ctlg_sn = o.ctlg_sn
         WHERE d.datst_sn = %s""", (offering_id, dataset_id)).fetchone() or {}


def main_offering(conn, dataset_id):
    """데이터셋의 대표 제공 (데이터셋 코드와 같은 제공 → 없으면 첫 제공)"""
    r = conn.execute("""SELECT o.pvsn_sn offering_id FROM hdp.mtdt_pvsn o JOIN hdp.mtdt_datst d USING (datst_sn) WHERE o.datst_sn=%s
                        ORDER BY (o.pvsn_cd = d.datst_cd) DESC, (o.stts_cd='게시') DESC, o.pvsn_sn LIMIT 1""",
                     (dataset_id,)).fetchone()
    return r["offering_id"] if r else None


# ------------------------------------------------------------------ 버전 만들기·저장
def copy_version(conn, dataset_id, user="관리자", note=None):
    """현재 적용본(없으면 최신본)을 복사해 '작성' 상태 새 버전을 만든다 (값 · 근거 · 테이블·항목 모두 복사)"""
    d = conn.execute("SELECT datst_sn dataset_id, datst_cd dataset_cd, up_datst_sn parent_dataset_id, datst_knd_cd dataset_kind_cd, datst_se_cd category_cd, datst_type_cd dataset_type_cd, oper_stts_cd lifecycle_cd, now_ver_sn current_version_id, sou_lnkg_nm lv3_source_ref, reg_dt created_at, rgtr_id created_by FROM hdp.mtdt_datst WHERE datst_sn=%s", (dataset_id,)).fetchone()
    src = d["current_version_id"] or conn.execute(
        "SELECT max(datst_ver_sn) v FROM hdp.mtdt_datst_ver WHERE datst_sn=%s", (dataset_id,)).fetchone()["v"]
    open_ = conn.execute("SELECT datst_ver_sn dataset_version_id FROM hdp.mtdt_datst_ver WHERE datst_sn=%s AND stts_cd IN ('작성','검증','반려')",
                         (dataset_id,)).fetchone()
    if open_:
        return open_["dataset_version_id"]
    seq = conn.execute("SELECT coalesce(max(ver_seq),0)+1 s FROM hdp.mtdt_datst_ver WHERE datst_sn=%s", (dataset_id,)).fetchone()["s"]
    sv = conn.execute("SELECT datst_ver_sn dataset_version_id, datst_sn dataset_id, ver_seq version_no, std_ver_sn profile_id, load_sn batch_id, pvsn_inst_sn provider_org_id, stts_cd status_cd, rjct_rsn_cn reject_reason_txt, prvc_insp_cn sensitive_check, aplcn_bgng_dt valid_from_at, aplcn_end_dt valid_to_at, chg_cn change_txt, reg_dt created_at, rgtr_id created_by, mdfcn_dt updated_at, mdfr_id updated_by FROM hdp.mtdt_datst_ver WHERE datst_ver_sn=%s", (src,)).fetchone() if src else None
    vid = conn.execute("""INSERT INTO hdp.mtdt_datst_ver (datst_sn, ver_seq, std_ver_sn, pvsn_inst_sn, stts_cd, chg_cn,
                          rgtr_id, mdfr_id) VALUES (%s,%s,%s,%s,'작성',%s,%s,%s) RETURNING datst_ver_sn dataset_version_id""",
                       (dataset_id, seq, profile_id(conn), sv["provider_org_id"] if sv else None, note, user, user)).fetchone()["dataset_version_id"]
    if src:
        cols = [c["column_name"] for c in conn.execute("""SELECT column_name FROM information_schema.columns WHERE table_schema='hdp'
                    AND table_name='mtdt_vl' AND column_name NOT IN ('vl_sn','datst_ver_sn','reg_dt','rgtr_id')
                    ORDER BY ordinal_position""").fetchall()]
        for r in conn.execute("SELECT * FROM hdp.mtdt_vl WHERE datst_ver_sn=%s ORDER BY vl_sn", (src,)).fetchall():   # 표준 이름 그대로 복사
            conn.execute(f"""INSERT INTO hdp.mtdt_vl (datst_ver_sn, {', '.join(cols)}, rgtr_id)
                             VALUES (%s, {', '.join('%s' for _ in cols)}, %s)""", [vid, *[r[c] for c in cols], user])   # 근거 3칸도 함께 복사
        tcols = [c["column_name"] for c in conn.execute("""SELECT column_name FROM information_schema.columns WHERE table_schema='hdp'
                    AND table_name='mtdt_datst_tbl' AND column_name NOT IN ('datst_tbl_sn','datst_ver_sn') ORDER BY ordinal_position""").fetchall()]
        for t in conn.execute("SELECT * FROM hdp.mtdt_datst_tbl WHERE datst_ver_sn=%s", (src,)).fetchall():   # 표준 이름 그대로 복사
            nt = conn.execute(f"""INSERT INTO hdp.mtdt_datst_tbl (datst_ver_sn, {', '.join(tcols)}) VALUES (%s, {', '.join('%s' for _ in tcols)})
                                  RETURNING datst_tbl_sn table_id""", [vid, *[t[c] for c in tcols]]).fetchone()["table_id"]
            conn.execute("""INSERT INTO hdp.mtdt_datst_artcl (datst_tbl_sn, artcl_seq, col_nm, col_korn_nm, expln_cn, data_frm_nm,
                            exm_cn, pvsn_yn, cd_group_sn, cd_lnkg_mthd_cd, std_cd_sn, unit_nm, omsn_rt, unq_vl_cnt,
                            min_cn, max_cn, freq_vl_cn, dgns_dt)
                            SELECT %s, artcl_seq, col_nm, col_korn_nm, expln_cn, data_frm_nm, exm_cn, pvsn_yn,
                                   cd_group_sn, cd_lnkg_mthd_cd, std_cd_sn, unit_nm, omsn_rt, unq_vl_cnt, min_cn, max_cn,
                                   freq_vl_cn, dgns_dt FROM hdp.mtdt_datst_artcl WHERE datst_tbl_sn=%s""", (nt, t["datst_tbl_sn"]))
    audit(conn, "dataset_version", vid, "등록", after={"dataset_id": dataset_id, "version_no": seq, "from": src}, user=user)
    return vid


def _own_note(a, note):
    """속성 공통 비고와 같은 내용이면 값에는 남기지 않음 (11/17 #2)"""
    note = (note or "").strip() or None
    return None if note and note == (a.get("common_note_txt") or "").strip() else note


def _display(rows):
    return [str(r.get("value") or "").strip() for r in rows]


def save_values(conn, version_id, rows, user="관리자"):
    """rows: [{attribute_id, value_seq, value, raw_value, value_origin, missing_reason, evidence_loc, note, doc_id}]
    값이 바뀐 속성만 바꾼다 — 대표 창구 값·공통 값을 지우고 '공통 대표값'으로 새로 넣음 (다른 창구가 쓴 값은 그대로).
    값이 그대로인 속성은 행·근거를 건드리지 않음. 반환: {problems, sensitive}"""
    v = conn.execute("SELECT datst_ver_sn dataset_version_id, datst_sn dataset_id, ver_seq version_no, std_ver_sn profile_id, load_sn batch_id, pvsn_inst_sn provider_org_id, stts_cd status_cd, rjct_rsn_cn reject_reason_txt, prvc_insp_cn sensitive_check, aplcn_bgng_dt valid_from_at, aplcn_end_dt valid_to_at, chg_cn change_txt, reg_dt created_at, rgtr_id created_by, mdfcn_dt updated_at, mdfr_id updated_by FROM hdp.mtdt_datst_ver WHERE datst_ver_sn=%s", (version_id,)).fetchone()
    if v["status_cd"] not in ("작성", "반려"):
        raise ValueError("작성·반려 상태의 버전만 고칠 수 있습니다")
    amap = {a["attribute_id"]: a for a in attrs(conn, active_only=False)}
    main = main_offering(conn, v["dataset_id"])
    cur = {}
    for x in version_values(conn, version_id, main):
        cur.setdefault(x["attribute_id"], []).append(x)
    req = {}
    for r in rows:
        req.setdefault(int(r["attribute_id"]), []).append(r)
    problems = []
    for aid, xs in req.items():
        a = amap[aid]
        new_disp = [str(x.get("value") or "").strip() for x in sorted(xs, key=lambda y: int(y.get("value_seq") or 1))]
        old = cur.get(aid, [])
        if [d for d in new_disp if d] == [d for d in _display(old) if d] and \
                all(not x.get("missing_reason") or not new_disp[0] for x in xs):
            continue                          # 값이 그대로 → 행·근거 유지
        conn.execute("""DELETE FROM hdp.mtdt_vl WHERE datst_ver_sn=%s AND atrb_sn=%s
                        AND (pvsn_sn IS NULL OR pvsn_sn IS NOT DISTINCT FROM %s)""", (version_id, aid, main))
        for i, r in enumerate(sorted(xs, key=lambda y: int(y.get("value_seq") or 1)), 1):
            col, prob = typed(conn, a, r.get("value"), r.get("raw_value"))
            if prob:
                problems.append({"label": a["label_ko"], "msg": prob})
            has_val = any(x is not None for x in col.values())
            if not has_val and i > 1:
                continue
            fill = "확보" if has_val else ("원본 필요" if not r.get("missing_reason") else
                                          next((f for f in ("유추 가능", "룰 정의", "원본 필요", "시스템 부여", "해당 없음")
                                                if str(r["missing_reason"]).startswith(f)), "원본 필요"))
            vid = conn.execute("""INSERT INTO hdp.mtdt_vl (datst_ver_sn, atrb_sn, pvsn_sn, vl_seq, vl_cn, vl_cnt,
                                  vl_ymd, vl_end_ymd, vl_url_addr, cd_sn, inst_sn, orgtxt_cn, vl_src_cd, stsf_stts_cd, rprs_yn,
                                  rvw_stts_cd, rmrk_cn, bss_doc_sn, bss_pstn_cn, bss_orgtxt_cn, rgtr_id)
                                  VALUES (%s,%s,NULL,%s,%s,%s,to_char((%s)::date, 'YYYYMMDD'),to_char((%s)::date, 'YYYYMMDD'),%s,%s,%s,%s,%s,%s,CASE (TRUE)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END,'수정',%s,%s,%s,%s,%s) RETURNING vl_sn value_id""",
                               (version_id, aid, i, col["value_txt"], col["value_num"], col["value_dt"], col["value_end_dt"], col["value_uri"],
                                col["code_value_id"], col["org_id"], r.get("raw_value") or None,
                                (r.get("value_origin") or "가공") if has_val else None, fill,
                                _own_note(a, r.get("note") if has_val else (r.get("missing_reason") or r.get("note"))),
                                r.get("doc_id") or None, r.get("evidence_loc") if r.get("doc_id") else None,
                                r.get("raw_value") if r.get("doc_id") else None, user)).fetchone()["value_id"]
        audit(conn, "metadata_value", version_id, "수정", before={"values": _display(old)}, after={"values": new_disp},
              user=user, field=a["attr_cd"])
    vals = version_values(conn, version_id, main)
    sens = sensitive_scan([(x["label_ko"], x["value"]) for x in vals] + [(x["label_ko"] + "(원문)", x["raw_value"]) for x in vals])
    conn.execute("""UPDATE hdp.mtdt_datst_ver SET prvc_insp_cn=%s, mdfcn_dt=now(), mdfr_id=%s WHERE datst_ver_sn=%s""",
                 (Jsonb({"checked_at": str(date.today()), "items": sens}), user, version_id))
    return {"problems": problems, "sensitive": sens}


# 필수지만 시스템이 만들거나(식별자·배포 연결) 기준이 아직 없는(주제 분류체계) 속성 - 제출을 막지 않음
SYSTEM_ATTRS = ("DS_IDENTIFIER", "DS_IDENTIFIER_ADMS", "DS_DISTRIBUTION", "DS_THEME")

FLOW = {  # 동작 → (가능한 현재 상태, 다음 상태)
    "submit": (("작성", "반려"), "검증"),
    "approve": (("검증",), "승인"),
    "reject": (("검증",), "반려"),
    "apply": (("승인",), "적용"),
    "withdraw": (("검증", "승인"), "작성"),
}


def set_status(conn, version_id, action, user="관리자", reason=None, force=False):
    """버전 흐름 처리. 'apply'는 검색 문서를 시험과 함께 갱신 — 차단 케이스가 실패하면 SearchHold (force=True면 강제 적용)"""
    v = conn.execute("SELECT datst_ver_sn dataset_version_id, datst_sn dataset_id, ver_seq version_no, std_ver_sn profile_id, load_sn batch_id, pvsn_inst_sn provider_org_id, stts_cd status_cd, rjct_rsn_cn reject_reason_txt, prvc_insp_cn sensitive_check, aplcn_bgng_dt valid_from_at, aplcn_end_dt valid_to_at, chg_cn change_txt, reg_dt created_at, rgtr_id created_by, mdfcn_dt updated_at, mdfr_id updated_by FROM hdp.mtdt_datst_ver WHERE datst_ver_sn=%s", (version_id,)).fetchone()
    if action not in FLOW:
        raise ValueError("알 수 없는 동작")
    allowed, nxt = FLOW[action]
    if v["status_cd"] not in allowed:
        raise ValueError(f"'{v['status_cd']}' 상태에서는 할 수 없습니다")
    if action == "submit":
        have = {x["attribute_id"] for x in version_values(conn, version_id, scoped=False) if x["value"]}
        missing = [a["label_ko"] for a in attrs(conn) if a["requirement_cd"] == "필수" and a["store_target_cd"] == "VALUE"
                   and a["class_cd"] == "데이터셋" and a["attr_cd"] not in SYSTEM_ATTRS and a["attribute_id"] not in have]
        if missing:
            raise ValueError("필수 항목이 비어 있습니다: " + ", ".join(missing))
    if action == "apply":
        conn.execute("UPDATE hdp.mtdt_datst_ver SET stts_cd='종료', aplcn_end_dt=now() WHERE datst_sn=%s AND stts_cd='적용'",
                     (v["dataset_id"],))
        conn.execute("UPDATE hdp.mtdt_datst_ver SET aplcn_bgng_dt=now() WHERE datst_ver_sn=%s", (version_id,))
        conn.execute("UPDATE hdp.mtdt_datst SET now_ver_sn=%s WHERE datst_sn=%s", (version_id, v["dataset_id"]))
    conn.execute("""UPDATE hdp.mtdt_datst_ver SET stts_cd=%s, rjct_rsn_cn=%s, mdfcn_dt=now(), mdfr_id=%s
                    WHERE datst_ver_sn=%s""", (nxt, reason if action == "reject" else None, user, version_id))
    audit(conn, "dataset_version", version_id, "상태변경", before={"status": v["status_cd"]}, after={"status": nxt, "force": force},
          user=user, reason=reason)
    if action == "apply":
        refresh_search(conn, [v["dataset_id"]], f"적용: 데이터셋 {v['dataset_id']} v{v['version_no']}", user, force=force, raise_hold=True)
    return nxt


# ------------------------------------------------------------------ 검색 문서 (안전 갱신)
def refresh_search(conn, dataset_ids=None, trigger="수동", user="관리자", force=False, raise_hold=False):
    """검색 문서를 만들고 시험을 돌려 통과하면 반영 (hdp.refresh_search_safe).
    반환: refresh_run 행 + tests. raise_hold=True 이고 보류면 SearchHold 를 던짐 (호출한 트랜잭션은 되돌려야 함)"""
    if isinstance(dataset_ids, int):
        dataset_ids = [dataset_ids]
    conn.execute("CALL hdp.refresh_search_safe(%s::bigint[], %s, %s, %s)", (dataset_ids, trigger, user, force))
    run = conn.execute("SELECT updt_sn refresh_id, scp_cn scope_txt, datst_sn_list dataset_ids, updt_rsn_cn trigger_txt, bgng_dt started_at, end_dt finished_at, stts_cd status_cd, srch_doc_cnt doc_cnt, pass_case_cnt pass_cnt, fail_case_cnt fail_cnt, fail_case_cd_list fail_cases, fail_cn fail_txt, (frc_rflt_yn = 'Y') is_forced, rqstr_id requested_by, err_cn error_txt, prcs_cn resolved_txt, prcr_id resolved_by, prcs_dt resolved_at FROM hdp.srch_updt_hstry ORDER BY updt_sn DESC LIMIT 1").fetchone()
    # 케이스별 결과는 표로 남기지 않고(11/17 #3) 실패 내용만 refresh_run.fail_txt 에 — 화면용으로는 지금 채점을 다시 돌려 보여 줌
    run["tests"] = tests_now(conn) if run["status_cd"] != "반영" else []
    if run["status_cd"] == "실패":
        raise RuntimeError(f"검색 문서 갱신 오류: {run['error_txt']}")
    if run["status_cd"] == "보류" and raise_hold:
        raise SearchHold(run, run["tests"])
    return run


def tests_now(conn):
    return conn.execute("""SELECT e.case_cd, c.srwrd_cn query_txt, c.expt_nocs expected_cnt, e.actual_cnt, e.is_pass, e.is_blocking
                           FROM hdp.eval_tests() e JOIN hdp.srch_test_case c ON c.test_case_cd = e.case_cd ORDER BY 1""").fetchall()


def log_hold(conn, hold, trigger_note=None):
    """적용이 되돌려진 뒤(트랜잭션 밖) 보류 기록을 다시 남김 — 관리자 '처리할 일'에 뜸"""
    r = hold.run
    rid = conn.execute("""INSERT INTO hdp.srch_updt_hstry (scp_cn, datst_sn_list, updt_rsn_cn, stts_cd, pass_case_cnt, fail_case_cnt, fail_case_cd_list,
                          fail_cn, rqstr_id, err_cn, end_dt) VALUES (%s,%s,%s,'보류',%s,%s,%s,%s,%s,%s, clock_timestamp())
                          RETURNING updt_sn refresh_id""",
                       (r["scope_txt"], r["dataset_ids"], r["trigger_txt"] + (f" · {trigger_note}" if trigger_note else ""),
                        r["pass_cnt"], r["fail_cnt"], r["fail_cases"], r.get("fail_txt"), r["requested_by"],
                        "적용 보류 — 버전은 '승인' 상태로 남음")).fetchone()["refresh_id"]
    return rid


# ------------------------------------------------------------------ 상세
CLASS_ORDER = ["데이터셋", "배포", "데이터서비스", "카탈로그 레코드", "데이터상품", "데이터 큐레이션", "데이터 품질", "카탈로그", "포털확장"]   # 12/22: 138개 확장 대비 (데이터 큐레이션 · 데이터 품질 묶음)
CLASS_KO = {"데이터상품": "데이터상품(ndi)", "포털확장": "포털 확장 (의정원 정의서)"}
OFFERING_SQL = """
  SELECT o.pvsn_sn offering_id, o.pvsn_cd offering_cd, c.cnter_cd channel_cd, o.pvsn_type_cd provider_type_cd, o.aply_mth_cd access_type_cd, o.acs_url_addr access_url, o.aply_cnter_nm apply_channel_nm, o.aply_prcdr_cn apply_txt,
         o.dfclt_cd difficulty_cd, o.dlbr_cn irb_txt, o.cst_cn cost_txt, o.lmt_cn restriction_txt, o.dtbk_cd guide_cd, o.stts_cd status_cd, c.ttl catalog_title,
         s.ttl title, s.inst_nm org_nm, g.ttl guide_title
  FROM hdp.mtdt_pvsn o JOIN hdp.mtdt_ctlg c USING (ctlg_sn) LEFT JOIN hdp.srch_doc s USING (pvsn_sn)
  LEFT JOIN hdp.mtdt_dtbk g ON g.dtbk_cd = o.dtbk_cd
  WHERE o.datst_sn=%s ORDER BY o.pvsn_sn"""


def version_detail(conn, version_id, public=True, offering_id=None):
    v = conn.execute("""SELECT v.datst_ver_sn dataset_version_id, v.datst_sn dataset_id, v.ver_seq version_no, v.std_ver_sn profile_id, v.load_sn batch_id, v.pvsn_inst_sn provider_org_id, v.stts_cd status_cd, v.rjct_rsn_cn reject_reason_txt, v.prvc_insp_cn sensitive_check, v.aplcn_bgng_dt valid_from_at, v.aplcn_end_dt valid_to_at, v.chg_cn change_txt, v.reg_dt created_at, v.rgtr_id created_by, v.mdfcn_dt updated_at, v.mdfr_id updated_by, v.ver_seq version_seq, v.stts_cd status, v.aplcn_bgng_dt valid_from, v.aplcn_end_dt valid_to,
                               v.chg_cn change_note, v.rjct_rsn_cn reject_reason, coalesce(v.mdfcn_dt, v.reg_dt) updated_at,
                               o.inst_nm provider, d.datst_cd dataset_code, d.datst_se_cd category, d.datst_type_cd dataset_type,
                               d.datst_knd_cd dataset_kind, d.up_datst_sn parent_dataset_id, d.now_ver_sn current_version_id, d.sou_lnkg_nm src_ref,
                               p.std_nm profile_name, p.ver_nm profile_ver, b.load_nm batch_name
                        FROM hdp.mtdt_datst_ver v JOIN hdp.mtdt_datst d USING (datst_sn)
                        LEFT JOIN hdp.com_inst o ON o.inst_sn=v.pvsn_inst_sn
                        LEFT JOIN hdp.mtdt_std_ver p ON p.std_ver_sn=v.std_ver_sn
                        LEFT JOIN hdp.mtdt_load_bndl b ON b.load_sn=v.load_sn
                        WHERE v.datst_ver_sn=%s""", (version_id,)).fetchone()
    if not v:
        return None
    offs = conn.execute(OFFERING_SQL, (v["dataset_id"],)).fetchall()
    for o in offs:
        o["access_type"] = ACCESS_KO.get(o["access_type_cd"], "링크연결")
    sel = next((o for o in offs if o["offering_id"] == offering_id), None) or \
        next((o for o in offs if o["offering_id"] == main_offering(conn, v["dataset_id"])), None)
    v["offerings"], v["offering"] = offs, sel
    v["offering_id"] = sel["offering_id"] if sel else None
    v["access_type"] = sel["access_type"] if sel else "링크연결"
    v["access_url"] = sel["access_url"] if sel else None
    cat = conn.execute("""SELECT c.ctlg_sn catalog_id, c.ttl title, po.inst_nm org_nm FROM hdp.mtdt_ctlg c LEFT JOIN hdp.com_inst po ON po.inst_sn=c.pblcn_inst_sn
                          WHERE c.ctlg_sn = %s""", (conn.execute("SELECT ctlg_sn catalog_id FROM hdp.mtdt_pvsn WHERE pvsn_sn=%s",
                                                                      (v["offering_id"],)).fetchone()["catalog_id"] if sel else None,)).fetchone()
    v["catalog_id"], v["catalog_title"], v["catalog_publisher"] = (cat["catalog_id"], cat["title"], cat["org_nm"]) if cat else (None, None, None)
    vals = version_values(conn, version_id, v["offering_id"])
    v["title"] = next((x["value"] for x in vals if x["attr_code"] == "DS_TITLE" and x["value"]), v["dataset_code"])
    by = {}
    for a in attrs(conn):
        if a["store_target_cd"] != "VALUE":
            continue
        xs = [x for x in vals if x["attribute_id"] == a["attribute_id"]]
        item = {"attribute_id": a["attribute_id"], "attr_code": a["attr_cd"], "label": a["label_ko"], "rdf": a["rdf_property"],
                "requirement": a["requirement_cd"], "value_type": a["value_type_cd"], "repeatable": a["is_repeatable"],
                "code_set_id": a["code_set_id"], "definition": a["definition_txt"],
                "values": [{k: x[k] for k in ("value_seq", "value", "raw_value", "value_origin", "missing_reason", "file_name", "evidence_loc",
                                              "note", "doc_id", "code", "fill_status", "scope", "offering_cd", "evidence_cnt", "value_id")}
                           for x in xs if public is False or x["value"] or x["missing_reason"]]}
        by.setdefault(a["class_cd"], []).append(item)
    v["groups"] = [{"class": c, "label": CLASS_KO.get(c, c), "items": by[c]} for c in CLASS_ORDER if c in by]
    v["record"] = {"issued": v["created_at"], "modified": v["updated_at"], "status": v["status"],
                   "conformsTo": f'{v["profile_name"]} {v["profile_ver"]}'}
    v["fill"] = conn.execute("""SELECT stsf_stts_cd k, count(DISTINCT atrb_sn) n FROM hdp.mtdt_vl WHERE datst_ver_sn=%s
                                AND (pvsn_sn IS NULL OR pvsn_sn IS NOT DISTINCT FROM %s) GROUP BY 1 ORDER BY 2 DESC""",
                             (version_id, v["offering_id"])).fetchall()
    v["parent"] = conn.execute("""SELECT d.datst_sn dataset_id, d.datst_cd dataset_cd, d.datst_knd_cd dataset_kind_cd, coalesce(s.title, d.datst_cd) title FROM hdp.mtdt_datst d
                                  LEFT JOIN LATERAL (SELECT ttl title FROM hdp.srch_doc x WHERE x.datst_sn=d.datst_sn LIMIT 1) s ON TRUE
                                  WHERE d.datst_sn=%s""", (v["parent_dataset_id"],)).fetchone() if v["parent_dataset_id"] else None
    v["children"] = conn.execute("""SELECT d.datst_sn dataset_id, d.datst_cd dataset_cd, d.datst_knd_cd dataset_kind_cd,
                                    coalesce(s.title, (SELECT m.vl_cn value_txt FROM hdp.mtdt_vl m JOIN hdp.mtdt_atrb a USING (atrb_sn)
                                      WHERE m.datst_ver_sn=d.now_ver_sn AND a.atrb_cd='DS_TITLE' AND m.vl_cn IS NOT NULL LIMIT 1),
                                      d.datst_cd) title
                                    FROM hdp.mtdt_datst d LEFT JOIN LATERAL (SELECT ttl title FROM hdp.srch_doc x WHERE x.datst_sn=d.datst_sn LIMIT 1) s ON TRUE
                                    WHERE d.up_datst_sn=%s ORDER BY d.datst_cd""", (v["dataset_id"],)).fetchall()
    tables = conn.execute("""SELECT t.datst_tbl_sn table_id, t.datst_ver_sn dataset_version_id, t.pvsn_sn offering_id, t.tbl_seq table_no, t.tbl_eng_nm table_nm, t.tbl_korn_nm table_ko_nm, t.dtl_level_cd detail_level_cd, (t.cmbn_pvsn_yn = 'Y') is_combined, (t.sngl_pvsn_yn = 'Y') is_solo, (t.bgng_yr)::int start_yr, (t.end_yr)::int end_yr, to_date(t.min_ymd, 'YYYYMMDD') min_dt, to_date(t.max_ymd, 'YYYYMMDD') max_dt, t.ptn_cnt patient_cnt, t.row_cnt, t.col_cnt column_cnt, t.crtr_ymd_col_nm base_date_col, t.expln_cn description_txt, t.sou_doc_sn source_doc_id, t.tbl_seq table_seq, t.tbl_eng_nm table_name, t.tbl_korn_nm table_name_ko FROM hdp.mtdt_datst_tbl t
                             WHERE t.datst_ver_sn=%s AND (t.pvsn_sn IS NULL OR t.pvsn_sn IS NOT DISTINCT FROM %s)
                             ORDER BY (t.dtl_level_cd='항목정의서') DESC, t.tbl_seq, t.datst_tbl_sn""", (version_id, v["offering_id"])).fetchall()
    for t in tables:
        t["elements"] = conn.execute("""SELECT e.artcl_sn element_id, e.datst_tbl_sn table_id, e.artcl_seq element_no, e.col_nm column_nm, e.col_korn_nm column_ko_nm, e.expln_cn description_txt, e.data_frm_nm data_type_txt, e.exm_cn sample_value, (e.pvsn_yn = 'Y') is_provided, e.cd_group_sn code_set_id, e.cd_lnkg_mthd_cd code_link_cd, e.std_cd_sn std_code_value_id, e.unit_nm unit_txt, e.omsn_rt null_ratio, e.unq_vl_cnt distinct_cnt, e.min_cn min_value, e.max_cn max_value, e.freq_vl_cn top_values, e.dgns_dt profiled_at, e.artcl_seq element_seq, e.col_nm column_name, e.col_korn_nm column_name_ko,
                                        e.expln_cn description, e.data_frm_nm data_type, e.cd_lnkg_mthd_cd code_link_method,
                                        CASE WHEN (e.pvsn_yn = 'Y') = FALSE THEN '제공불가' ELSE '제공' END provide_yn,
                                        cs.cd_group_nm code_set_name, cs.orgtxt_cd_id src_code_id, cs.src_nm code_system_name
                                        FROM hdp.mtdt_datst_artcl e LEFT JOIN hdp.com_cd_group cs USING (cd_group_sn)
                                        WHERE datst_tbl_sn=%s ORDER BY artcl_seq, artcl_sn""", (t["table_id"],)).fetchall()
    v["tables"] = tables
    v["sensitive"] = (v.get("sensitive_check") or {}).get("items") or []
    return v


def code_values(conn, code_set_id):
    cs = conn.execute("""SELECT cs.cd_group_sn code_set_id, cs.cd_group_cd set_cd, cs.cd_group_nm set_nm, cs.src_type_cd system_type_cd, cs.src_nm system_nm, cs.ver_nm version_txt, cs.mng_inst_sn owner_org_id, cs.src_cn source_txt, cs.orgtxt_cd_id src_code_id, cs.cd_group_nm code_set_name, cs.src_nm system_name, cs.src_type_cd system_type
                         FROM hdp.com_cd_group cs WHERE cd_group_sn=%s""", (code_set_id,)).fetchone()
    cs["values"] = conn.execute("""SELECT cd code, coalesce(indct_nm, cd_nm) code_name FROM hdp.com_cd WHERE cd_group_sn=%s AND (use_yn = 'Y')
                                   ORDER BY sort_seq, cd""", (code_set_id,)).fetchall()
    return cs


# ------------------------------------------------------------------ 문서 작성용 (연구계획서 근거)
def doc_inputs(conn, version_ids):
    """신청 문서 AI 작성 컨텍스트: 버전별 핵심 값 + Lv2 테이블 요약"""
    out = []
    for vid in version_ids or []:
        v = version_detail(conn, vid)
        if not v:
            continue
        flat = {i["attr_code"]: [x["value"] for x in i["values"] if x["value"]] for g in v["groups"] for i in g["items"]}
        one = lambda c: (flat.get(c) or [None])[0]  # noqa: E731
        out.append({"dataset_version_id": vid, "dataset_id": v["dataset_id"], "title": one("DS_TITLE") or v["title"],
                    "org_nm": v["provider"], "category": v["category"], "dataset_type": v["dataset_type"],
                    "description": one("DS_DESCRIPTION"), "temporal": one("DS_TEMPORAL"),
                    "persons": one("DS_NUMBEROFUNIQUEINDIVIDUALS") or one("HDP_PATIENT_TXT"), "records": one("DS_NUMBEROFRECORDS"),
                    "population": one("DS_POPULATIONCOVERAGE"), "access": one("DS_ACCESSRIGHTS"),
                    "personal": one("DS_HASPERSONALDATA"), "legal": one("DS_HASLEGALBASIS"),
                    "keywords": flat.get("DS_KEYWORD") or [], "version_seq": v["version_seq"], "src_ref": v["src_ref"],
                    "tables": [{"table_nm": t["table_name"], "table_kor": t["table_name_ko"],
                                "items": ", ".join(e["column_name_ko"] or e["column_name"] for e in t["elements"][:40])}
                               for t in v["tables"]]})
    return out

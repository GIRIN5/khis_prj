"""메타데이터 저장·버전·검색 공통 로직 — DB 설계 v0.2 (261116)

구조 (setup/meta_schema.sql)
  * cmm  공통: 기관(organization·org_name) · 코드(code_set → code_value, 2단) · 변경 이력(audit_log) · 이벤트 기록(event_log) · Agent
  * meta 메타데이터: 데이터셋(dataset, 실체) ↔ 제공(offering, 창구별 = 의정원 리스트 1행) · 버전(dataset_version)
         속성(attribute, 개념) ↔ 판별 구성(profile_attribute) · 값(metadata_value, 칸 하나 = 1행 + 충족 상태 + 근거 3칸)
  * srch 검색: 검색 문서(search_doc, 제공 단위 사본) · 점수(search_weight) · 시험 정답지(test_case) · 갱신·시험 기록(refresh_run)
  * rsch 연구정보: 문서(document) · 데이터셋–문서 판정(dataset_document) · 검색식(search_query)   (DB 설계 v0.3, 11/18 전환)

  값 고르는 규칙: 그 창구(제공)가 쓴 값 → 없으면 데이터셋 공통 대표값 (srch.pick_txt 와 같음)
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
    r = conn.execute("""SELECT code_value_id FROM cmm.code_value WHERE code_set_id=%s
                        AND (lower(code)=lower(%s) OR code_nm=%s OR display_nm=%s)""", (code_set_id, t, t, t)).fetchone()
    if r:
        return r["code_value_id"]
    cs = conn.execute("SELECT set_cd FROM cmm.code_set WHERE code_set_id=%s", (code_set_id,)).fetchone()
    for pat, code in CODE_MATCH.get(cs["set_cd"] if cs else "", []):
        if re.search(pat, t, re.I):
            r = conn.execute("SELECT code_value_id FROM cmm.code_value WHERE code_set_id=%s AND code=%s", (code_set_id, code)).fetchone()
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
    conn.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_val, after_val, reason_txt, changed_by)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                 (entity, entity_id, field, action, Jsonb(before) if before is not None else None,
                  Jsonb(after) if after is not None else None, reason, user or "관리자"))


# ------------------------------------------------------------------ 기관
def find_org(conn, name):
    name = (name or "").strip()
    if not name:
        return None
    r = conn.execute("""SELECT org_id FROM cmm.organization WHERE org_nm=%s
                        UNION ALL SELECT org_id FROM cmm.org_name WHERE name_nm=%s LIMIT 1""", (name, name)).fetchone()
    return r["org_id"] if r else None


def ensure_org(conn, name, org_type=None, agent_cd=None):
    name = (name or "").strip()
    if not name:
        return None
    oid = find_org(conn, name)
    if oid:
        return oid
    if not org_type:
        org_type = "중개포털" if "보건의료정보원" in name else "공공기관" if re.search(
            r"중앙암등록|통계청|국가데이터처|심사평가원|심평원|건강보험|공단|질병관리청|국립", name) else "의료기관"
    oid = conn.execute("INSERT INTO cmm.organization (org_nm, org_type_cd, created_by) VALUES (%s,%s,'시스템') RETURNING org_id",
                       (name, org_type)).fetchone()["org_id"]
    conn.execute("INSERT INTO cmm.org_name (org_id, name_nm, name_type_cd) VALUES (%s,%s,'공식')", (oid, name))
    return oid


# ------------------------------------------------------------------ 속성 (개념 attribute + 판별 구성 profile_attribute)
STORE_COMPAT = {"VALUE": "METADATA_VALUE", "CATALOG": "CATALOG", "VERSION": "DATASET_VERSION", "DATASET": "DATASET",
                "OFFERING": "OFFERING", "SYSTEM": "SYSTEM"}
WEIGHT_OF = {"DS_TITLE": 5, "DS_PUBLISHER": 5, "DS_PUBLISHER_MANAGER": 5, "DS_KEYWORD": 4, "DS_DESCRIPTION": 2, "HDP_ITEM_INFO": 2}


def profile_id(conn):
    return conn.execute("""SELECT profile_id FROM meta.profile WHERE status_cd='적용'
                           ORDER BY released_dt DESC NULLS LAST, profile_id DESC LIMIT 1""").fetchone()["profile_id"]


def attrs(conn, active_only=True):
    """현재 적용 판의 속성 목록. 화면 호환용 별칭(attr_code·class_name·requirement·value_type·display_order·store_target)을 함께 돌려줌"""
    rows = conn.execute(f"""SELECT a.*, pa.requirement_cd, pa.display_no, pa.is_active, cs.set_nm code_set_name
                            FROM meta.attribute a JOIN meta.profile_attribute pa USING (attribute_id)
                            LEFT JOIN cmm.code_set cs ON cs.code_set_id = a.code_set_id
                            WHERE pa.profile_id = %s {"AND pa.is_active" if active_only else ""}
                            ORDER BY pa.display_no, a.attribute_id""", (profile_id(conn),)).fetchall()
    for a in rows:
        a.update(attr_code=a["attr_cd"], class_name=a["class_cd"], requirement=a["requirement_cd"], value_type=a["value_type_cd"],
                 definition=a["definition_txt"], display_order=a["display_no"], store_target=STORE_COMPAT.get(a["store_target_cd"]),
                 search_weight=WEIGHT_OF.get(a["attr_cd"], 1))
    return rows


# ------------------------------------------------------------------ 값 읽기
VALUE_SQL = """
SELECT m.*, a.attr_cd attr_code, a.class_cd class_name, a.label_ko, a.rdf_property, a.value_type_cd value_type,
       pa.display_no display_order, pa.requirement_cd requirement, cv.code,
       COALESCE(cv.code_nm, og.org_nm, m.value_txt, trim(trailing '.' from trim(trailing '0' from m.value_num::text)),
                m.value_dt::text || COALESCE(' ~ ' || m.value_end_dt::text, ''), m.value_uri) AS value,
       o.offering_cd, m.evidence_doc_id doc_id, sd.file_nm file_name, m.evidence_loc_txt evidence_loc,
       CASE WHEN m.evidence_doc_id IS NULL THEN 0 ELSE 1 END evidence_cnt,
       m.note_txt own_note_txt, COALESCE(m.note_txt, a.common_note_txt) note_txt
FROM meta.metadata_value m
JOIN meta.attribute a USING (attribute_id)
JOIN meta.dataset_version v USING (dataset_version_id)
LEFT JOIN meta.profile_attribute pa ON pa.attribute_id = m.attribute_id AND pa.profile_id = v.profile_id
LEFT JOIN cmm.code_value cv ON cv.code_value_id = m.code_value_id
LEFT JOIN cmm.organization og ON og.org_id = m.org_id
LEFT JOIN meta.offering o ON o.offering_id = m.offering_id
LEFT JOIN meta.source_doc sd ON sd.source_doc_id = m.evidence_doc_id
WHERE m.dataset_version_id = %s
ORDER BY pa.display_no, m.attribute_id, (m.offering_id IS NULL), m.value_no"""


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


def main_offering(conn, dataset_id):
    """데이터셋의 대표 제공 (데이터셋 코드와 같은 제공 → 없으면 첫 제공)"""
    r = conn.execute("""SELECT o.offering_id FROM meta.offering o JOIN meta.dataset d USING (dataset_id) WHERE o.dataset_id=%s
                        ORDER BY (o.offering_cd = d.dataset_cd) DESC, (o.status_cd='게시') DESC, o.offering_id LIMIT 1""",
                     (dataset_id,)).fetchone()
    return r["offering_id"] if r else None


# ------------------------------------------------------------------ 버전 만들기·저장
def copy_version(conn, dataset_id, user="관리자", note=None):
    """현재 적용본(없으면 최신본)을 복사해 '작성' 상태 새 버전을 만든다 (값 · 근거 · 테이블·항목 모두 복사)"""
    d = conn.execute("SELECT * FROM meta.dataset WHERE dataset_id=%s", (dataset_id,)).fetchone()
    src = d["current_version_id"] or conn.execute(
        "SELECT max(dataset_version_id) v FROM meta.dataset_version WHERE dataset_id=%s", (dataset_id,)).fetchone()["v"]
    open_ = conn.execute("SELECT dataset_version_id FROM meta.dataset_version WHERE dataset_id=%s AND status_cd IN ('작성','검증','반려')",
                         (dataset_id,)).fetchone()
    if open_:
        return open_["dataset_version_id"]
    seq = conn.execute("SELECT coalesce(max(version_no),0)+1 s FROM meta.dataset_version WHERE dataset_id=%s", (dataset_id,)).fetchone()["s"]
    sv = conn.execute("SELECT * FROM meta.dataset_version WHERE dataset_version_id=%s", (src,)).fetchone() if src else None
    vid = conn.execute("""INSERT INTO meta.dataset_version (dataset_id, version_no, profile_id, provider_org_id, status_cd, change_txt,
                          created_by, updated_by) VALUES (%s,%s,%s,%s,'작성',%s,%s,%s) RETURNING dataset_version_id""",
                       (dataset_id, seq, profile_id(conn), sv["provider_org_id"] if sv else None, note, user, user)).fetchone()["dataset_version_id"]
    if src:
        cols = [c["column_name"] for c in conn.execute("""SELECT column_name FROM information_schema.columns WHERE table_schema='meta'
                    AND table_name='metadata_value' AND column_name NOT IN ('value_id','dataset_version_id','created_at','created_by')
                    ORDER BY ordinal_position""").fetchall()]
        for r in conn.execute("SELECT * FROM meta.metadata_value WHERE dataset_version_id=%s ORDER BY value_id", (src,)).fetchall():
            conn.execute(f"""INSERT INTO meta.metadata_value (dataset_version_id, {', '.join(cols)}, created_by)
                             VALUES (%s, {', '.join('%s' for _ in cols)}, %s)""", [vid, *[r[c] for c in cols], user])   # 근거 3칸도 함께 복사
        tcols = [c["column_name"] for c in conn.execute("""SELECT column_name FROM information_schema.columns WHERE table_schema='meta'
                    AND table_name='data_table' AND column_name NOT IN ('table_id','dataset_version_id') ORDER BY ordinal_position""").fetchall()]
        for t in conn.execute("SELECT * FROM meta.data_table WHERE dataset_version_id=%s", (src,)).fetchall():
            nt = conn.execute(f"""INSERT INTO meta.data_table (dataset_version_id, {', '.join(tcols)}) VALUES (%s, {', '.join('%s' for _ in tcols)})
                                  RETURNING table_id""", [vid, *[t[c] for c in tcols]]).fetchone()["table_id"]
            conn.execute("""INSERT INTO meta.data_element (table_id, element_no, column_nm, column_ko_nm, description_txt, data_type_txt,
                            sample_value, is_provided, code_set_id, code_link_cd, std_code_value_id, unit_txt, null_ratio, distinct_cnt,
                            min_value, max_value, top_values, profiled_at)
                            SELECT %s, element_no, column_nm, column_ko_nm, description_txt, data_type_txt, sample_value, is_provided,
                                   code_set_id, code_link_cd, std_code_value_id, unit_txt, null_ratio, distinct_cnt, min_value, max_value,
                                   top_values, profiled_at FROM meta.data_element WHERE table_id=%s""", (nt, t["table_id"]))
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
    v = conn.execute("SELECT * FROM meta.dataset_version WHERE dataset_version_id=%s", (version_id,)).fetchone()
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
        conn.execute("""DELETE FROM meta.metadata_value WHERE dataset_version_id=%s AND attribute_id=%s
                        AND (offering_id IS NULL OR offering_id IS NOT DISTINCT FROM %s)""", (version_id, aid, main))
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
            vid = conn.execute("""INSERT INTO meta.metadata_value (dataset_version_id, attribute_id, offering_id, value_no, value_txt, value_num,
                                  value_dt, value_end_dt, value_uri, code_value_id, org_id, raw_value, origin_cd, fill_status_cd, is_preferred,
                                  review_cd, note_txt, evidence_doc_id, evidence_loc_txt, evidence_quote_txt, created_by)
                                  VALUES (%s,%s,NULL,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,TRUE,'수정',%s,%s,%s,%s,%s) RETURNING value_id""",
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
    conn.execute("""UPDATE meta.dataset_version SET sensitive_check=%s, updated_at=now(), updated_by=%s WHERE dataset_version_id=%s""",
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
    v = conn.execute("SELECT * FROM meta.dataset_version WHERE dataset_version_id=%s", (version_id,)).fetchone()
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
        conn.execute("UPDATE meta.dataset_version SET status_cd='종료', valid_to_at=now() WHERE dataset_id=%s AND status_cd='적용'",
                     (v["dataset_id"],))
        conn.execute("UPDATE meta.dataset_version SET valid_from_at=now() WHERE dataset_version_id=%s", (version_id,))
        conn.execute("UPDATE meta.dataset SET current_version_id=%s WHERE dataset_id=%s", (version_id, v["dataset_id"]))
    conn.execute("""UPDATE meta.dataset_version SET status_cd=%s, reject_reason_txt=%s, updated_at=now(), updated_by=%s
                    WHERE dataset_version_id=%s""", (nxt, reason if action == "reject" else None, user, version_id))
    audit(conn, "dataset_version", version_id, "상태변경", before={"status": v["status_cd"]}, after={"status": nxt, "force": force},
          user=user, reason=reason)
    if action == "apply":
        refresh_search(conn, [v["dataset_id"]], f"적용: 데이터셋 {v['dataset_id']} v{v['version_no']}", user, force=force, raise_hold=True)
    return nxt


# ------------------------------------------------------------------ 검색 문서 (안전 갱신)
def refresh_search(conn, dataset_ids=None, trigger="수동", user="관리자", force=False, raise_hold=False):
    """검색 문서를 만들고 시험을 돌려 통과하면 반영 (srch.refresh_search_safe).
    반환: refresh_run 행 + tests. raise_hold=True 이고 보류면 SearchHold 를 던짐 (호출한 트랜잭션은 되돌려야 함)"""
    if isinstance(dataset_ids, int):
        dataset_ids = [dataset_ids]
    conn.execute("CALL srch.refresh_search_safe(%s::bigint[], %s, %s, %s)", (dataset_ids, trigger, user, force))
    run = conn.execute("SELECT * FROM srch.refresh_run ORDER BY refresh_id DESC LIMIT 1").fetchone()
    # 케이스별 결과는 표로 남기지 않고(11/17 #3) 실패 내용만 refresh_run.fail_txt 에 — 화면용으로는 지금 채점을 다시 돌려 보여 줌
    run["tests"] = tests_now(conn) if run["status_cd"] != "반영" else []
    if run["status_cd"] == "실패":
        raise RuntimeError(f"검색 문서 갱신 오류: {run['error_txt']}")
    if run["status_cd"] == "보류" and raise_hold:
        raise SearchHold(run, run["tests"])
    return run


def tests_now(conn):
    return conn.execute("""SELECT e.case_cd, c.query_txt, c.expected_cnt, e.actual_cnt, e.is_pass, e.is_blocking
                           FROM srch.eval_tests() e JOIN srch.test_case c USING (case_cd) ORDER BY 1""").fetchall()


def log_hold(conn, hold, trigger_note=None):
    """적용이 되돌려진 뒤(트랜잭션 밖) 보류 기록을 다시 남김 — 관리자 '처리할 일'에 뜸"""
    r = hold.run
    rid = conn.execute("""INSERT INTO srch.refresh_run (scope_txt, dataset_ids, trigger_txt, status_cd, pass_cnt, fail_cnt, fail_cases,
                          fail_txt, requested_by, error_txt, finished_at) VALUES (%s,%s,%s,'보류',%s,%s,%s,%s,%s,%s, clock_timestamp())
                          RETURNING refresh_id""",
                       (r["scope_txt"], r["dataset_ids"], r["trigger_txt"] + (f" · {trigger_note}" if trigger_note else ""),
                        r["pass_cnt"], r["fail_cnt"], r["fail_cases"], r.get("fail_txt"), r["requested_by"],
                        "적용 보류 — 버전은 '승인' 상태로 남음")).fetchone()["refresh_id"]
    return rid


def embed_doc_text(r):
    """검색 문서 1건 → 임베딩할 글. 첫 줄 = 데이터명 (gemini-embedding-2 는 첫 줄을 title 로 씀).
    tools/embed_compare.py 와 같은 글이어야 비교 때 받아 둔 벡터를 그대로 쓸 수 있음 (11/23)"""
    kw = r["keywords"] if isinstance(r["keywords"], list) else [x.strip() for x in str(r["keywords"] or "").split(",") if x.strip()]
    parts = [r["title"] or "",
             f"기관: {r['org_nm'] or ''}",
             f"주제: {', '.join(r['themes'] or [])}",
             f"키워드: {', '.join(kw)}",
             f"기간: {r['period_txt'] or ''}",
             (r["description_txt"] or "")[:1500]]
    return "\n".join(x for x in parts if x.strip())


def embed_search_index(conn, only_missing=True, wait_on_limit=True):
    """검색 문서 임베딩 (관리자 '검색 색인 갱신' 버튼). 버전이 그대로인 문서는 갱신해도 임베딩 유지. 실패 시 AIError
    무료 등급 분당 한도(429)에 걸리면 기다렸다 이어서 (받은 것은 바로 저장)"""
    import time
    from ai.gateway import AIUnavailable, embed
    rows = conn.execute(f"""SELECT offering_id, title, org_nm, themes, keywords, period_txt, description_txt
                            FROM srch.search_doc {"WHERE embedding IS NULL" if only_missing else ""} ORDER BY offering_id""").fetchall()
    i, tries = 0, 0
    while i < len(rows):
        b = rows[i:i + 20]
        try:
            vecs, model_id = embed(conn, [embed_doc_text(r) for r in b], kind="passage", ref_type="meta_search")
        except AIUnavailable as e:
            if wait_on_limit and "429" in str(e) and tries < 30:
                tries += 1
                time.sleep(62)
                continue
            raise
        for r, v in zip(b, vecs):
            conn.execute("UPDATE srch.search_doc SET embedding=%s, embed_model_nm=%s WHERE offering_id=%s", (v, model_id, r["offering_id"]))
        i += len(b)
    return len(rows)


_QVEC = {}    # 검색어 벡터 재사용 (같은 검색어를 다시 찾으면 임베딩 호출 안 함 — 무료 한도 절약)


def _embed_params(conn):
    """의미검색 기준값 — AI 모델 관리 > 검색 임베딩의 호출 설정(params_json)에서 (모델마다 유사도 눈금이 달라서)"""
    p = (conn.execute("SELECT params_json p FROM ai.model WHERE model_cd = 'embedding'").fetchone() or {}).get("p") or {}
    return (float(p.get("min_sim", 0.35)), float(p.get("sim_floor", 0.2)), float(p.get("sim_weight", 6)),
            int(p.get("max_extra", 10)))


# ------------------------------------------------------------------ 검색 (카드 = 제공 단위)
CARD_SQL = """
  SELECT s.offering_id, s.offering_cd, s.dataset_id, d.dataset_cd, s.offering_cd dataset_code, s.category_cd category,
         d.dataset_type_cd dataset_type, d.dataset_kind_cd dataset_kind, o.access_type_cd, o.access_url, d.lifecycle_cd lifecycle,
         s.title, s.org_nm publisher, s.org_nm org_name, array_to_string(s.keywords, ', ') keywords, s.description_txt description,
         s.period_start_yr temporal_start, s.period_end_yr temporal_end, s.period_txt, s.persons_num persons, s.records_num records,
         s.themes, s.channel_cd channel, s.provider_type_cd provider_type, s.same_data_cnt, s.patient_txt,
         v.version_no version_seq, v.dataset_version_id, v.valid_from_at valid_from, coalesce(v.updated_at, v.created_at) updated_at,
         s.view_cnt, s.apply_cnt, coalesce(s.table_cnt, (SELECT count(*) FROM meta.data_table t WHERE t.dataset_version_id=v.dataset_version_id)) table_cnt,
         s.paper_cnt, c.title catalog_title, s.updated_norm, s.updated_raw
  FROM srch.search_doc s JOIN meta.offering o USING (offering_id) JOIN meta.dataset d ON d.dataset_id = s.dataset_id
  JOIN meta.dataset_version v ON v.dataset_version_id = s.dataset_version_id
  LEFT JOIN meta.catalog c ON c.catalog_id = o.catalog_id
  WHERE d.lifecycle_cd = '운영'"""


def terms_of(q):
    return [t for t in re.split(r"\s+", (q or "").lower().strip()) if t]


# 0건일 때 넓혀 찾기는 DB 함수 srch.search_full (설명서 4쪽 ⑥ 순서: 하나라도 → 끝말 떼고 하나라도, 11/24). 아래 strip_suffix 는 DB 함수 srch.strip_suffix 와 같은 규칙(참고용)
# 의정원 기준의 마지막 단계 '기관 줄임말'은 평소 검색에서 이미 표준명·별칭(cmm.org_name)으로 찾으므로 넓히기 단계로 두지 않음
# (의정원 기준 대비 차이 기록 D-03)
SUFFIX = re.compile(r"(에서|으로|에게|이며|이고|은|는|이|가|을|를|의|에|로|와|과|도|만)$")
SUFFIX_WORDS = ("데이터", "자료", "db", "정보", "현황")


def strip_suffix(q):
    out = []
    for t in terms_of(q):
        x = SUFFIX.sub("", t) if len(t) > 2 else t
        for w in SUFFIX_WORDS:
            if x.endswith(w) and len(x) > len(w) + 1:
                x = x[: -len(w)]
        out.append(x or t)
    return " ".join(out)


def search(conn, q="", category=None, topic=None, org=None, year_from=None, year_to=None, access=None, sort="relevance",
           limit=200, use_ai=False, channel=None, sem_q=None):
    """반환: {items, facets, mode, relax, total}. 키워드 검색·0건 넓혀 찾기는 DB 함수 srch.search_full (검색 시험과 같은 함수)
    의미검색(임베딩)은 대화형 AI 검색에서만 씀 — use_ai=True 는 /ask 만 넘김, sem_q = 임베딩할 원래 질문 (11/24 결정)
    같은 조건이면 언제나 같은 결과(재현성): 결과에 들어갈지는 키워드 규칙 + 고정된 임베딩 모델로만 정하고,
    그날 살아 있는 AI 연결에 따라 달라질 수 있는 리랭킹은 쓰지 않음 (11/18, 의정원 기준 대비 차이 기록 D-04)"""
    rows = conn.execute(CARD_SQL + " ORDER BY s.offering_id").fetchall()
    for r in rows:
        r["access_type"] = ACCESS_KO.get(r.pop("access_type_cd"), "링크연결")
    by_cd = {r["offering_cd"]: r for r in rows}
    all_rows = rows      # 필터 목록은 전체 카탈로그 기준으로 고정 (검색·선택에 따라 항목이 사라지지 않게, 11/16 — 차이 기록 D-05)
    mode, relax = "전체 목록", None
    if terms_of(q):
        hits = conn.execute("SELECT offering_cd, score, matched, relax_cd, used_q FROM srch.search_full(%s)", (q,)).fetchall()
        step, used = (hits[0]["relax_cd"], hits[0]["used_q"]) if hits else (None, None)
        mode = {"끝말제거": f"키워드 (조사·접미어를 떼고 '{used}'의 일부 단어로 넓힘)", "일부일치": "키워드 (일부 단어 포함으로 넓힘)"}.get(step, "키워드 (모든 단어 포함)")
        if step == "끝말제거":
            relax = {"step": step, "used_q": used,
                     "notice": f"'{q.strip()}'와(과) 일치하는 데이터가 없어, 조사·끝말을 뗀 '{used}'(으)로 찾은 결과를 보여 드립니다."}
        elif step == "일부일치":
            relax = {"step": step, "used_q": used,
                     "notice": f"'{q.strip()}'의 단어가 모두 들어간 데이터가 없어, 일부 단어만 일치하는 결과를 보여 드립니다."}
        found = []
        for h in hits:
            r = by_cd.get(h["offering_cd"])
            if r:
                r["score"], r["matched"] = float(h["score"] or 0), h["matched"]
                found.append(r)
        doc_model = conn.execute("SELECT embed_model_nm m FROM srch.search_doc WHERE embedding IS NOT NULL LIMIT 1").fetchone()
        if use_ai and doc_model:
            try:
                from ai.gateway import cosine, embed, embed_endpoint
                min_sim, floor, weight, max_extra = _embed_params(conn)
                sq = (sem_q or q).strip()
                ck = (embed_endpoint(conn)["endpoint_id"], sq)
                if ck in _QVEC:
                    qv, model_id = _QVEC[ck]
                else:
                    qv, model_id = embed(conn, [sq], kind="query", ref_type="meta_search")
                    if len(_QVEC) > 2000:
                        _QVEC.clear()
                    _QVEC[ck] = (qv, model_id)
                if model_id != doc_model["m"]:     # 주 모델이 아닌 예비 모델로 넘어갔으면 의미검색을 하지 않음 (결과가 날마다 달라지지 않게)
                    raise RuntimeError(f"임베딩 모델이 검색 문서와 다름 ({model_id})")
                emb = {r["offering_id"]: r["embedding"] for r in conn.execute(
                    "SELECT offering_id, embedding FROM srch.search_doc WHERE embed_model_nm=%s", (model_id,))}
                extra = []
                for r in rows:
                    sim = cosine(qv[0], emb[r["offering_id"]]) if r["offering_id"] in emb else 0
                    r["sim"] = round(sim, 3)
                    if sim >= min_sim and r not in found:       # 키워드에 안 걸린 것 중 충분히 가까운 것만 더함
                        extra.append(r)
                for r in sorted(extra, key=lambda x: -x["sim"])[:max_extra]:   # 더하는 건 가까운 순 최대 N건
                    r["score"] = 0
                    found.append(r)
                for r in found:
                    r["score"] = round(r.get("score", 0) + weight * max(r.get("sim", 0) - floor, 0), 2)
                mode += f" + 의미검색({model_id})"
            except Exception as e:  # noqa: BLE001 - 임베딩 실패 시 키워드 결과 그대로
                mode += f" (의미검색 생략: {str(e)[:60]})"
        rows = found
    for r in rows:
        r.setdefault("score", 0)

    def keep(r, skip=None):
        if skip != "category" and category and r["category"] not in category:
            return False
        if skip != "topic" and topic and not set(topic) & set(r["themes"] or []):
            return False
        if skip != "org" and org and (r["org_name"] or "") not in org:
            return False
        if skip != "access" and access and r["access_type"] not in access:
            return False
        if skip != "channel" and channel and r["channel"] not in channel:
            return False
        if skip != "year" and (year_from or year_to):
            s, e = r["temporal_start"], r["temporal_end"]
            if not s:
                return False
            if year_from and e and e < int(year_from):
                return False
            if year_to and s > int(year_to):
                return False
        return True
    def facet(key, vals_of, limit=None, chosen=None):
        """전체 카탈로그의 값 목록(전체 건수 많은 순, 고정) + 지금 조건의 건수 (0이어도 남김)"""
        order = [v for v, _ in _count([v for r in all_rows for v in vals_of(r) if v])]
        if limit:
            order = order[:limit] + [v for v in (chosen or []) if v in order[limit:]]
        now = dict(_count([v for r in rows if keep(r, key) for v in vals_of(r) if v]))
        return [(v, now.get(v, 0)) for v in order]
    facets = {
        "category": facet("category", lambda r: [r["category"]]),
        "topic": facet("topic", lambda r: r["themes"] or []),
        "org": facet("org", lambda r: [r["org_name"]], 12, org),
        "access": facet("access", lambda r: [r["access_type"]]),
        "channel": facet("channel", lambda r: [r["channel"]]),
    }
    items = [r for r in rows if keep(r)]
    # 최신 = 원천의 '최종 업데이트 일자'(정규화값), 동점은 최신 → 가나다 → ID (의정원 S-04 · R-05와 같음, 11/18)
    def newest(r):
        return "".join(ch for ch in (r.get("updated_norm") or "") if ch.isdigit()).ljust(8, "0")
    items.sort(key=lambda r: (r["title"] or "", r["offering_cd"]))
    items.sort(key=newest, reverse=True)
    items.sort(key={"recent": lambda r: 0, "name": lambda r: r["title"] or "",
                    "views": lambda r: -(r["view_cnt"] or 0), "papers": lambda r: -(r["paper_cnt"] or 0)}.get(sort, lambda r: -r["score"]))
    if sort == "name":
        items.sort(key=lambda r: (r["title"] or "", r["offering_cd"]))
    return {"items": items[:limit], "total": len(items), "facets": facets, "mode": mode, "relax": relax}


def _count(xs):
    c = {}
    for x in xs:
        c[x] = c.get(x, 0) + 1
    return sorted(c.items(), key=lambda kv: -kv[1])


# ------------------------------------------------------------------ 상세
CLASS_ORDER = ["데이터셋", "배포", "데이터서비스", "카탈로그 레코드", "데이터상품", "카탈로그", "포털확장"]
CLASS_KO = {"데이터상품": "데이터상품(ndi)", "포털확장": "포털 확장 (의정원 정의서)"}
OFFERING_SQL = """
  SELECT o.offering_id, o.offering_cd, c.channel_cd, o.provider_type_cd, o.access_type_cd, o.access_url, o.apply_channel_nm, o.apply_txt,
         o.difficulty_cd, o.irb_txt, o.cost_txt, o.restriction_txt, o.guide_cd, o.status_cd, c.title catalog_title,
         s.title, s.org_nm, g.title guide_title
  FROM meta.offering o JOIN meta.catalog c USING (catalog_id) LEFT JOIN srch.search_doc s USING (offering_id)
  LEFT JOIN meta.guide g ON g.guide_cd = o.guide_cd
  WHERE o.dataset_id=%s ORDER BY o.offering_id"""


def version_detail(conn, version_id, public=True, offering_id=None):
    v = conn.execute("""SELECT v.*, v.version_no version_seq, v.status_cd status, v.valid_from_at valid_from, v.valid_to_at valid_to,
                               v.change_txt change_note, v.reject_reason_txt reject_reason, coalesce(v.updated_at, v.created_at) updated_at,
                               o.org_nm provider, d.dataset_cd dataset_code, d.category_cd category, d.dataset_type_cd dataset_type,
                               d.dataset_kind_cd dataset_kind, d.parent_dataset_id, d.current_version_id, d.lv3_source_ref src_ref,
                               p.profile_nm profile_name, p.version_txt profile_ver, b.batch_nm batch_name
                        FROM meta.dataset_version v JOIN meta.dataset d USING (dataset_id)
                        LEFT JOIN cmm.organization o ON o.org_id=v.provider_org_id
                        LEFT JOIN meta.profile p ON p.profile_id=v.profile_id
                        LEFT JOIN meta.load_batch b ON b.batch_id=v.batch_id
                        WHERE v.dataset_version_id=%s""", (version_id,)).fetchone()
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
    cat = conn.execute("""SELECT c.catalog_id, c.title, po.org_nm FROM meta.catalog c LEFT JOIN cmm.organization po ON po.org_id=c.publisher_org_id
                          WHERE c.catalog_id = %s""", (conn.execute("SELECT catalog_id FROM meta.offering WHERE offering_id=%s",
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
    v["fill"] = conn.execute("""SELECT fill_status_cd k, count(DISTINCT attribute_id) n FROM meta.metadata_value WHERE dataset_version_id=%s
                                AND (offering_id IS NULL OR offering_id IS NOT DISTINCT FROM %s) GROUP BY 1 ORDER BY 2 DESC""",
                             (version_id, v["offering_id"])).fetchall()
    v["parent"] = conn.execute("""SELECT d.dataset_id, d.dataset_cd, d.dataset_kind_cd, coalesce(s.title, d.dataset_cd) title FROM meta.dataset d
                                  LEFT JOIN LATERAL (SELECT title FROM srch.search_doc x WHERE x.dataset_id=d.dataset_id LIMIT 1) s ON TRUE
                                  WHERE d.dataset_id=%s""", (v["parent_dataset_id"],)).fetchone() if v["parent_dataset_id"] else None
    v["children"] = conn.execute("""SELECT d.dataset_id, d.dataset_cd, d.dataset_kind_cd,
                                    coalesce(s.title, (SELECT m.value_txt FROM meta.metadata_value m JOIN meta.attribute a USING (attribute_id)
                                      WHERE m.dataset_version_id=d.current_version_id AND a.attr_cd='DS_TITLE' AND m.value_txt IS NOT NULL LIMIT 1),
                                      d.dataset_cd) title
                                    FROM meta.dataset d LEFT JOIN LATERAL (SELECT title FROM srch.search_doc x WHERE x.dataset_id=d.dataset_id LIMIT 1) s ON TRUE
                                    WHERE d.parent_dataset_id=%s ORDER BY d.dataset_cd""", (v["dataset_id"],)).fetchall()
    tables = conn.execute("""SELECT t.*, t.table_no table_seq, t.table_nm table_name, t.table_ko_nm table_name_ko FROM meta.data_table t
                             WHERE t.dataset_version_id=%s AND (t.offering_id IS NULL OR t.offering_id IS NOT DISTINCT FROM %s)
                             ORDER BY (t.detail_level_cd='항목정의서') DESC, t.table_no, t.table_id""", (version_id, v["offering_id"])).fetchall()
    for t in tables:
        t["elements"] = conn.execute("""SELECT e.*, e.element_no element_seq, e.column_nm column_name, e.column_ko_nm column_name_ko,
                                        e.description_txt description, e.data_type_txt data_type, e.code_link_cd code_link_method,
                                        CASE WHEN e.is_provided = FALSE THEN '제공불가' ELSE '제공' END provide_yn,
                                        cs.set_nm code_set_name, cs.src_code_id, cs.system_nm code_system_name
                                        FROM meta.data_element e LEFT JOIN cmm.code_set cs USING (code_set_id)
                                        WHERE table_id=%s ORDER BY element_no, element_id""", (t["table_id"],)).fetchall()
    v["tables"] = tables
    v["sensitive"] = (v.get("sensitive_check") or {}).get("items") or []
    return v


def code_values(conn, code_set_id):
    cs = conn.execute("""SELECT cs.*, cs.set_nm code_set_name, cs.system_nm system_name, cs.system_type_cd system_type
                         FROM cmm.code_set cs WHERE code_set_id=%s""", (code_set_id,)).fetchone()
    cs["values"] = conn.execute("""SELECT code, coalesce(display_nm, code_nm) code_name FROM cmm.code_value WHERE code_set_id=%s AND is_active
                                   ORDER BY sort_no, code""", (code_set_id,)).fetchall()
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


# ------------------------------------------------------------------ 의료기관 Agent → HealthDCAT-KR 버전 (SFR-056)
def ensure_agent_catalog(conn):
    """Agent 카탈로그 — 병원 Agent 3곳이 동시에 처음 전송해도 하나만 만들어지도록 ON CONFLICT (11/16 경북대 누락 원인)"""
    kheis = ensure_org(conn, "한국보건의료정보원", "중개포털")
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

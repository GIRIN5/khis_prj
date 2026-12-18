"""메타데이터 영역 설치 + 초기 적재 — DB 설계 v0.2 (261116). 여러 번 실행해도 안전.

실행:  python -m prototype.setup.setup_meta            v0.2 구조가 없으면 만들고(옛 ERD v2 meta 스키마는 지움), 비어 있으면 초기 적재
       python -m prototype.setup.setup_meta --reset    cmm·meta·srch·rsch 스키마를 지우고 처음부터 (신청서가 가리키던 버전 번호는 무효)

스키마  setup/meta_schema.sql (테이블 36개) + setup/meta_search.sql (검색 문서·기준선 검색·시험·안전 갱신)
초기 적재
  ① data/meta_seed/v02_base_20261116.sql.gz — 「261116 DB설계/hdp_v02_load.py」로 만든 기준 데이터
       의정원 355 리스트(260828, 제공 355 · 데이터셋 328) · 자료입력양식(자료집 G01~G40) · 319 HealthDCAT 판정(충족 상태)
       · 논문DB(공개 논문 1,701편 · 판정 7,629쌍) · 검색 점수 · 시험 케이스(E 시트) — 담당자 연락처는 가림
  ② data/meta_seed/meta_seed.json — K-CURE 2023·2025 사업종료보고서 정리분(수집 양식 261105)을 같은 데이터셋에 합침
       · 보고서 연도별로 이전 버전(종료)을 만들고, 현재 버전(355 리스트)에는 최신 보고서 값을 '공통 대표값'으로 더함 (근거 문서·위치 포함)
       · K-CURE 공공 라이브러리 구성 DB(암등록·사망·진료·검진 등)는 상위 데이터셋 아래 '구성' 데이터셋으로
       · 국립암센터 간암 항목정의서(260715) → Lv2 테이블·항목 (코드표는 'K-CURE 공통코드' 체계에 한 번만)
  ③ 검색 문서 만들기 + 시험 (srch.refresh_search_safe)
"""
import gzip
import json
import re
import sys
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from backend.services import metadata as M

from prototype.backend import agent_sync as AS
from backend.core import config

HERE = Path(__file__).resolve().parent
SEED_DIR = config.ROOT / "data" / "meta_seed"
BASE = SEED_DIR / "v02_base_20261116.sql.gz"
SEED = SEED_DIR / "meta_seed.json"
SCHEMAS = ("rsch", "srch", "meta", "cmm")
KHEIS = "한국보건의료정보원"

# 데이터셋별 논문 후보 검색어(PubMed DB 안 검색)와 검수 기준 - 관리자 화면에서 고칠 수 있음 (구성 데이터셋용)
PAPER_RULES = {
    "중앙암등록_암등록DB": ('"Korea Central Cancer Registry" OR KCCR OR "national cancer registry" Korea',
                      "국가암등록자료(중앙암등록본부)를 분석 자료로 쓴 연구. 암 통계를 인용만 한 연구, 외국 등록자료만 쓴 연구는 해당 없음"),
    "통계청_사망DB": ('"cause of death" Korea Statistics OR "Statistics Korea" mortality',
                  "통계청(국가데이터처) 사망원인 자료를 연계·분석한 연구. 사망 통계 인용만 한 연구는 해당 없음"),
    "심평원_진료DB": ('"Health Insurance Review and Assessment" OR HIRA claims',
                  "건강보험심사평가원 청구자료를 분석 자료로 쓴 연구"),
    "공단_건강검진DB": ('"National Health Insurance Service" OR NHIS health screening',
                    "국민건강보험공단 건강검진·자격 자료를 분석 자료로 쓴 연구"),
}
KCURE_RULE = ('K-CURE OR "Korea Cancer Big Data" OR "cancer public library" OR "Clinical Library" cancer Korea',
              "K-CURE(암 공공·임상 라이브러리) 데이터를 분석 자료로 썼다고 명시한 연구. 단일 병원 자체 자료만 쓴 연구는 해당 없음")
# 보고서 정리분 중 355 리스트에 따로 없는 공공 라이브러리 구성 DB → 상위 제공(의정원 리스트 ID)
PARENT_OF = {"중앙암등록_암등록DB": "k-1", "통계청_사망DB": "k-1", "국가데이터처_사망DB": "k-1", "심평원_진료DB": "k-1", "공단_건강검진DB": "k-1",
             "질병관리청_COVID-19접종DB": "k-1", "질병관리청_HPV예방접종DB": "k-1",
             "중앙암등록_표본유방암암등록사망": "k-10", "심평원_표본유방암진료DB": "k-10", "공단_표본유방암건강검진DB": "k-10",
             "중앙암등록_표본위암암등록사망": "k-9", "심평원_표본위암진료DB": "k-9", "공단_표본위암건강검진DB": "k-9"}
SAME_AS = {"국립암센터_표본췌장암DB": "k-11", "국립암센터_표본폐암DB": "k-12"}     # 같은 데이터 → 값만 합침
CANCERS = ["전립선암", "대장암", "유방암", "췌장암", "신장암", "간암", "위암", "폐암", "Baseline"]


# ------------------------------------------------------------------ 설치
def has_v02(conn):
    return conn.execute("SELECT to_regclass('meta.offering') IS NOT NULL AND to_regclass('srch.refresh_run') IS NOT NULL ok").fetchone()["ok"]


def ddl(conn, log=print):
    for s in SCHEMAS:
        conn.execute(f"DROP SCHEMA IF EXISTS {s} CASCADE")
    conn.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    conn.execute((HERE / "meta_schema.sql").read_text(encoding="utf-8"))
    conn.execute((HERE / "meta_search.sql").read_text(encoding="utf-8"))
    conn.execute("CREATE INDEX IF NOT EXISTS ix_de_name_trgm ON meta.data_element USING gin (column_ko_nm gin_trgm_ops)")
    log("  + v0.2 스키마 생성 (cmm 공통 · meta 메타데이터 · srch 검색 · rsch 연구정보)")


def load_base(conn):
    """기준 데이터 (pg_dump 데이터, INSERT 문). 세션 설정 줄은 빼고 실행"""
    text = gzip.decompress(BASE.read_bytes()).decode("utf-8")
    keep = [ln for ln in text.splitlines() if not re.match(r"^(SET |SELECT pg_catalog\.set_config|\\)", ln)]
    conn.execute("\n".join(keep))
    return conn.execute("SELECT (SELECT count(*) FROM meta.offering) o, (SELECT count(*) FROM meta.dataset) d").fetchone()


# ------------------------------------------------------------------ K-CURE 보고서 정리분 합치기
def _org3(name):
    return re.sub(r"\s|\(.*?\)", "", name or "")[:3]


def dataset_for_key(conn, key, org=None, kind=None, title=None):
    """보고서 정리분 키(예: 건양대_간암) → (dataset_id, 방식: 같음/구성)"""
    if key in SAME_AS or key in PARENT_OF:
        cd = SAME_AS.get(key) or PARENT_OF[key]
        r = conn.execute("SELECT dataset_id FROM meta.offering WHERE offering_cd=%s", (cd,)).fetchone()
        return (r["dataset_id"], "같음" if key in SAME_AS else "구성") if r else (None, None)
    org = org or key.split("_")[0]
    c = next((x for x in CANCERS if x in (title or "") + key), None)
    if not c:
        return None, None
    rows = conn.execute("""SELECT o.dataset_id, s.title, s.org_nm FROM meta.offering o JOIN srch.search_doc s USING (offering_id)
                           WHERE o.channel_cd='K-CURE' AND o.offering_cd ~ '^k-\\d+$'""").fetchall()
    hit = [r for r in rows if _org3(r["org_nm"]) == _org3(org) and c in r["title"]]
    return (hit[0]["dataset_id"], "같음") if hit else (None, None)


def _src_doc(conn, cache, batch, year, name, orgname):
    if not name:
        return None
    if (year, name) not in cache:
        minutes = name.endswith(".docx")
        cache[(year, name)] = conn.execute(
            """INSERT INTO meta.source_doc (batch_id, org_id, file_nm, doc_format_cd, doc_kind_cd, doc_yr, use_cd)
               VALUES (%s,%s,%s,%s,%s,%s,'주원천') RETURNING source_doc_id""",
            (batch, M.ensure_org(conn, KHEIS if minutes else orgname), name, name.rsplit(".", 1)[-1][:10],
             "회의록" if minutes else "사업종료보고서", year)).fetchone()["source_doc_id"]
    return cache[(year, name)]


MOBILE = re.compile(r"01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}")


def _mask(t):
    """휴대전화 번호는 가림 (기관 대표 전화·이메일은 원문 유지 → 관리자 화면 민감정보 알림으로 확인)"""
    return MOBILE.sub("[휴대전화 가림]", t) if isinstance(t, str) else t


def _insert_values(conn, vid, d, attr, doc_of, stats, scope_note=None, preferred=True):
    """보고서 정리분 값 → metadata_value(+근거). 반환: 값이 들어간 attribute_id 집합"""
    filled = set()
    for v in d["values"]:
        v = {**v, "raw": _mask(v["raw"]), "note": _mask(v["note"])}
        a = attr.get(v["attr_code"])
        if not a or a["store_target_cd"] != "VALUE":
            continue
        note = v["note"]
        if v["missing"]:
            val, origin = M.processed(note, "가공 제안"), "제안"
            fill = "유추 가능" if val is not None else ("시스템 부여" if (v["missing_reason"] or "").startswith("시스템") else "원본 필요")
        else:
            val = M.processed(note, "가공")
            origin = "가공" if val is not None else "원문"
            val = v["raw"] if val is None else val
            fill = "확보"
        parts = [val]
        if val and v["attr_code"] == "DS_KEYWORD":
            parts = [p.strip() for p in re.split(r"[,;/#]", str(val)) if p.strip()]   # 12/15: 의데중 일부는 '#키워드#키워드' 형식
        doc = doc_of(v["doc"])
        for i, p in enumerate(parts, 1):
            col, prob = M.typed(conn, a, p, v["raw"])
            if prob and not v["missing"]:     # '가공 제안'(값 없음 → 제안) 은 세지 않음
                stats["problems"].append(f'{d["key"]} {a["label_ko"]}: {prob} ({str(p)[:40]})')
            has = any(x is not None for x in col.values())
            mv = conn.execute("""INSERT INTO meta.metadata_value (dataset_version_id, attribute_id, offering_id, value_no, value_txt, value_num,
                                 value_dt, value_end_dt, value_uri, code_value_id, org_id, raw_value, origin_cd, fill_status_cd, is_preferred,
                                 note_txt, created_by) VALUES (%s,%s,NULL,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'이강산') RETURNING value_id""",
                              (vid, a["attribute_id"], i, col["value_txt"], col["value_num"], col["value_dt"], col["value_end_dt"],
                               col["value_uri"], col["code_value_id"], col["org_id"], v["raw"], origin if has else None,
                               fill if has or fill != "확보" else "원본 필요", preferred,
                               "; ".join(filter(None, [v["missing_reason"] if not has else None, note, scope_note])) or None)).fetchone()["value_id"]
            if doc:
                conn.execute("INSERT INTO meta.value_evidence (value_id, source_doc_id, location_txt, quote_txt) VALUES (%s,%s,%s,%s)",
                             (mv, doc, v["evidence_loc"], (v["raw"] or "")[:1000] or None))
            stats["values"] += 1
            if has:
                filled.add(a["attribute_id"])
    return filled


def merge_kcure(conn, seed, log=print):
    pv = M.profile_id(conn)
    attr = {a["attr_cd"]: a for a in M.attrs(conn, active_only=False)}
    batch = {y: conn.execute("""INSERT INTO meta.load_batch (batch_nm, upload_type_cd, source_type_cd, status_cd, applied_at, created_by)
                                VALUES (%s,'초기적재','보고서','적용',now(),'이강산') RETURNING batch_id""",
                             (f"{y} K-CURE 사업종료보고서 (수집 양식 261105)",)).fetchone()["batch_id"] for y in (2023, 2025)}
    docs = {}
    stats = {"values": 0, "problems": [], "merged": 0, "children": 0, "unmatched": []}
    groups = {}
    for d in sorted(seed["datasets"], key=lambda x: x["year"]):
        groups.setdefault(d["key"], []).append(d)
    for key, ds in groups.items():
        last = ds[-1]
        title = next((v["raw"] for v in last["values"] if v["attr_code"] == "DS_TITLE"), None)
        target, how = dataset_for_key(conn, key, last["org"], last["kind"], title)
        if not target:
            stats["unmatched"].append(key)
            continue
        org_id = M.ensure_org(conn, last["org"])
        if how == "구성":     # 상위 데이터셋 아래 새 '구성' 데이터셋 (자체 제공 없음 — 상위 제공으로 신청)
            did = conn.execute("""INSERT INTO meta.dataset (dataset_cd, parent_dataset_id, dataset_kind_cd, category_cd, dataset_type_cd, created_by)
                                  VALUES (%s,%s,'구성','공공',%s,'이강산') RETURNING dataset_id""",
                               (("KCURE-" + key)[:40], target, last["kind"][:20])).fetchone()["dataset_id"]
            stats["children"] += 1
            base_vid, n0 = None, 0
            q, crit = PAPER_RULES.get(key, KCURE_RULE)
            conn.execute("INSERT INTO rsch.pub_query (dataset_id, query_txt, criteria_txt, recent_yrs) VALUES (%s,%s,%s,5)", (did, q, crit))
        else:
            did = target
            cur = conn.execute("SELECT * FROM meta.dataset_version WHERE dataset_version_id=(SELECT current_version_id FROM meta.dataset WHERE dataset_id=%s)",
                               (did,)).fetchone()
            base_vid, n0 = cur["dataset_version_id"], len(ds)
            conn.execute("UPDATE meta.dataset_version SET version_no=version_no+100 WHERE dataset_id=%s", (did,))
            stats["merged"] += 1
            if not conn.execute("SELECT 1 FROM rsch.pub_query WHERE dataset_id=%s", (did,)).fetchone():
                conn.execute("INSERT INTO rsch.pub_query (dataset_id, query_txt, criteria_txt, recent_yrs) VALUES (%s,%s,%s,5)",
                             (did, *KCURE_RULE))
        vids = []
        for i, d in enumerate(ds, 1):   # 보고서 연도별 버전 (이전 이력)
            vid = conn.execute("""INSERT INTO meta.dataset_version (dataset_id, version_no, profile_ver_id, batch_id, provider_org_id, status_cd,
                                  valid_from_at, valid_to_at, change_txt, created_by, updated_by)
                                  VALUES (%s,%s,%s,%s,%s,'종료',%s,%s,%s,'이강산','이강산') RETURNING dataset_version_id""",
                               (did, i, pv, batch[d["year"]], org_id, f"{d['year'] + 1}-01-01",
                                f"{ds[i]['year'] + 1}-01-01" if i < len(ds) else "2026-08-28",
                                f"{d['year']} K-CURE 사업종료보고서 기준")).fetchone()["dataset_version_id"]
            _insert_values(conn, vid, d, attr, lambda nm, d=d: _src_doc(conn, docs, batch[d["year"]], d["year"], nm, d["org"]), stats)
            vids.append(vid)
        if base_vid:   # 현재 버전(355 리스트)에 최신 보고서 값을 공통 대표값으로 더함 — 창구가 쓴 값(리스트)은 그대로 우선
            conn.execute("UPDATE meta.dataset_version SET version_no=%s, change_txt=%s WHERE dataset_version_id=%s",
                         (n0 + 1, f"의정원 355 리스트(260828) 기준 + {last['year']} K-CURE 보고서 값 병합", base_vid))
            filled = _insert_values(conn, base_vid, last, attr,
                                    lambda nm: _src_doc(conn, docs, batch[last["year"]], last["year"], nm, last["org"]), stats,
                                    scope_note=None)
            if filled:   # 보고서로 채워진 속성은 '판정만 있던 빈 행'(319 판정 원본 필요 등)을 지움
                conn.execute("""DELETE FROM meta.metadata_value WHERE dataset_version_id=%s AND attribute_id = ANY(%s)
                                AND value_txt IS NULL AND value_num IS NULL AND value_dt IS NULL AND value_uri IS NULL
                                AND code_value_id IS NULL AND org_id IS NULL""", (base_vid, list(filled)))
        else:
            conn.execute("UPDATE meta.dataset_version SET status_cd='적용', valid_to_at=NULL WHERE dataset_version_id=%s", (vids[-1],))
            conn.execute("UPDATE meta.dataset SET current_version_id=%s WHERE dataset_id=%s", (vids[-1], did))
        sens = M.sensitive_scan([(attr[v["attr_code"]]["label_ko"], _mask(v["raw"])) for v in last["values"] if v["attr_code"] in attr])
        if sens:
            conn.execute("UPDATE meta.dataset_version SET sensitive_check=%s WHERE dataset_version_id=%s",
                         (json.dumps({"checked_at": "초기 적재", "items": sens}, ensure_ascii=False), base_vid or vids[-1]))
    lv2 = seed["lv2"]
    did, _ = dataset_for_key(conn, lv2["key"], lv2["org"])
    stats["lv2"] = load_lv2(conn, lv2, did) if did else "대상 데이터셋 없음"
    return stats


EXTERNAL = [("KCD", r"KCD"), ("SNOMED CT", r"SNOMED"), ("LOINC", r"LOINC"), ("EDI", r"EDI"), ("ATC", r"ATC")]


def code_system(conn, cd, name, typ, version=None, owner=None):
    r = conn.execute("SELECT code_system_id FROM cmm.code_system WHERE system_cd=%s", (cd,)).fetchone()
    if r:
        return r["code_system_id"]
    return conn.execute("""INSERT INTO cmm.code_system (system_cd, system_nm, system_type_cd, version_txt, owner_org_id)
                           VALUES (%s,%s,%s,%s,%s) RETURNING code_system_id""", (cd, name, typ, version, owner)).fetchone()["code_system_id"]


def code_set(conn, sys_id, cd, name, src=None):
    r = conn.execute("SELECT code_set_id FROM cmm.code_set WHERE code_system_id=%s AND set_cd=%s", (sys_id, cd)).fetchone()
    if r:
        return r["code_set_id"]
    return conn.execute("INSERT INTO cmm.code_set (code_system_id, set_cd, set_nm, src_code_id) VALUES (%s,%s,%s,%s) RETURNING code_set_id",
                        (sys_id, cd[:60], name, src)).fetchone()["code_set_id"]


def load_lv2(conn, lv2, did):
    """항목정의서 → 현재 버전의 data_table(항목정의서 수준)·data_element. 같은 버전의 항목정의서 수준 테이블은 교체"""
    vid = conn.execute("SELECT current_version_id v FROM meta.dataset WHERE dataset_id=%s", (did,)).fetchone()["v"]
    org = M.ensure_org(conn, lv2["org"])
    b = conn.execute("""INSERT INTO meta.load_batch (batch_nm, upload_type_cd, source_type_cd, status_cd, applied_at, created_by)
                        VALUES (%s,'갱신','항목정의서','적용',now(),'이강산') RETURNING batch_id""", (f"{lv2['key']} 항목정의서",)).fetchone()["batch_id"]
    doc = conn.execute("""INSERT INTO meta.source_doc (batch_id, org_id, file_nm, doc_format_cd, doc_kind_cd, doc_yr, use_cd)
                          VALUES (%s,%s,%s,'xlsx','항목정의서',2026,'주원천') RETURNING source_doc_id""", (b, org, lv2["file"])).fetchone()["source_doc_id"]
    old = conn.execute("DELETE FROM meta.data_table WHERE dataset_version_id=%s AND detail_level_cd='항목정의서'", (vid,)).rowcount
    kc = code_system(conn, "KCURE_COMMON", "K-CURE 공통코드", "LV2_CODE", "260715", org)
    conn.execute("UPDATE cmm.code_system SET source_txt=%s WHERE code_system_id=%s", (lv2["file"], kc))
    ext = {n: code_system(conn, re.sub(r"\W", "_", n).upper(), n, "EXTERNAL") for n, _ in EXTERNAL}
    sets, order = {}, {}
    for c in lv2["codes"]:
        if c["set_id"] not in sets:
            sets[c["set_id"]] = (code_set(conn, kc, f'KC_{c["set_id"]}', c["set_name"], c["set_id"]), c["set_name"])
        sid = sets[c["set_id"]][0]
        order[sid] = order.get(sid, 0) + 1
        conn.execute("""INSERT INTO cmm.code_value (code_set_id, code, code_nm, sort_no) SELECT %s,%s,%s,%s
                        WHERE NOT EXISTS (SELECT 1 FROM cmm.code_value WHERE code_set_id=%s AND code=%s)""",
                     (sid, c["code"], c["name"] or c["code"], order[sid], sid, c["code"]))
    by_name = sorted(sets.values(), key=lambda x: -len(x[1]))
    tid = {}
    for t in lv2["tables"]:
        tid[t["name"]] = conn.execute("""INSERT INTO meta.data_table (dataset_version_id, table_no, table_nm, table_ko_nm, detail_level_cd, source_doc_id)
                                         VALUES (%s,%s,%s,%s,'항목정의서',%s) RETURNING table_id""",
                                      (vid, 100 + int(t["seq"] or 0), t["name"], t["name_ko"] or t["name"], doc)).fetchone()["table_id"]
    n = linked = external = 0
    for e in lv2["elements"]:
        sid = sysid = method = None
        ko = e["name_ko"] or ""
        if (e["sample"] or "").startswith("코드정의서") or ko.endswith("코드"):
            sysid = next((ext[nm] for nm, rx in EXTERNAL if re.search(rx, ko, re.I)), None)
            if sysid:
                external += 1
                method = "이름매칭"
            else:
                sid = next((s for s, nm in by_name if ko == nm), None) or next((s for s, nm in by_name if ko.endswith(nm)), None)
                if sid:
                    linked += 1
                    method = "이름매칭"
        conn.execute("""INSERT INTO meta.data_element (table_id, element_no, column_nm, column_ko_nm, description_txt, data_type_txt,
                        sample_value, is_provided, code_set_id, code_system_id, code_link_cd) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                     (tid[e["table"]], e["seq"], e["name"], e["name_ko"], e["desc"], e["dtype"], e["sample"],
                      e["apply"] != "제공불가", sid, sysid, method))
        n += 1
    return f"테이블 {len(tid)} · 항목 {n} · 내부 코드표 연결 {linked} · 외부 표준코드 {external}" + (f" (기존 {old}개 교체)" if old else "")


_N = "\uae40\ub3c4\uc601"   # 바꿀 개인 이름 (소스에 이름을 남기지 않으려고 코드값으로 씀)
NAME_FIX = [(_N + " 연구원", "의정원"), (_N + "님", "의정원"), (_N + " 「", "의정원 「"), (f"({_N}, ", "(의정원, "), (f"({_N})", "(의정원)"),
            (_N + " ID", "의정원 리스트 ID"), (_N, "의정원")]


def scrub_names(conn):
    """화면에 나오는 글에서 개인 이름을 기관명(의정원)으로 (11/16). cmm·meta·srch 의 글 컬럼 전체, 이미 바뀌었으면 아무것도 안 함"""
    n = 0
    cols = conn.execute("""SELECT table_schema s, table_name t, column_name c FROM information_schema.columns c
                           JOIN information_schema.tables x USING (table_schema, table_name)
                           WHERE table_schema IN ('cmm','meta','srch') AND x.table_type='BASE TABLE'
                             AND data_type IN ('text','character varying')""").fetchall()
    for r in cols:
        expr = f'"{r["c"]}"'
        for a, b in NAME_FIX:
            expr = f"replace({expr}, '{a}', '{b}')"
        n += conn.execute(f'UPDATE {r["s"]}.{r["t"]} SET "{r["c"]}" = {expr} WHERE "{r["c"]}" LIKE %s', (f"%{_N}%",)).rowcount
    return n


def pmd_index(conn):
    if not conn.execute("SELECT to_regclass('pmd.pm_article') IS NOT NULL ok").fetchone()["ok"]:
        return "pmd 스키마 없음 (PubMed 적재 전) - 공개 논문은 기준 데이터(의정원 논문DB)로 표시, 후보 찾기는 적재 후 가능"
    conn.execute("""CREATE INDEX IF NOT EXISTS ix_pm_article_fts ON pmd.pm_article
                    USING gin (to_tsvector('simple', coalesce(title,'') || ' ' || coalesce(abstract,'')))""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_pm_article_year ON pmd.pm_article (pub_year)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_pm_author_pmid ON pmd.pm_author (pmid)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_pm_mesh_pmid ON pmd.pm_mesh (pmid)")
    n = conn.execute("SELECT count(*) n FROM pmd.pm_article").fetchone()["n"]
    return f"pmd 논문 {n:,}건 전문검색 색인 확인"


def main(reset=False, quiet=False):
    if config.v03_installed():
        print(config.V03_STOP)
        return 1
    conn = psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True)
    log = (lambda *a: None) if quiet else print
    if reset or not has_v02(conn):
        if conn.execute("SELECT to_regclass('meta.attribute_def') IS NOT NULL ok").fetchone()["ok"]:
            log("  - 옛 meta 스키마(ERD v2, 11/06) 삭제 → v0.2로 교체")
        with conn.transaction():
            ddl(conn, log)
    if not conn.execute("SELECT count(*) n FROM meta.offering").fetchone()["n"]:
        if not BASE.exists():
            log(f"  ! 기준 데이터 파일이 없습니다: {BASE}")
            return 1
        with conn.transaction():
            n = load_base(conn)
            log(f"  + 기준 데이터: 제공 {n['o']}건 · 데이터셋 {n['d']}개 (의정원 355 리스트 · 319 판정 · 논문DB)")
            conn.execute("CALL srch.build_search_doc(NULL)")      # 보고서 합칠 때 데이터셋 찾기용 (시험 전)
            AS.ensure_agent_catalog(conn)                         # 병원 Agent 3곳이 동시에 첫 전송할 때 충돌하지 않도록 미리
            if SEED.exists():
                st = merge_kcure(conn, json.loads(SEED.read_text(encoding="utf-8")), log)
                log(f"  + K-CURE 보고서 정리분: 기존 데이터셋 {st['merged']}개에 합침 · 구성 데이터셋 {st['children']}개 추가 · 값 {st['values']:,}행")
                log(f"  + Lv2: {st['lv2']}")
                if st["unmatched"]:
                    log(f"  ! 연결 못 한 보고서 데이터셋 {len(st['unmatched'])}개: {', '.join(st['unmatched'])}")
                if st["problems"]:
                    log(f"  ! 원문 그대로 둔 값 {len(st['problems'])}건 (숫자·기간으로 못 바꿈, 관리자 화면에서 확인)")
        run = M.refresh_search(conn, None, "초기 적재", "setup", force=True)
        fails = [f'{t["case_cd"]}(기대 {t["expected_cnt"]}·실제 {t["actual_cnt"]})' for t in run["tests"] if not t["is_pass"]]
        log(f"  + 검색 문서 {run['doc_cnt']}건 · 시험 통과 {run['pass_cnt']}/{len(run['tests'])}" + (f" · 실패 {', '.join(fails)}" if fails else ""))
        conn.execute("UPDATE srch.refresh_run SET resolved_txt='초기 적재 (참고 케이스 TC-E02는 의정원 확인 중)', resolved_by='setup', "
                     "resolved_at=now() WHERE refresh_id=%s", (run["refresh_id"],))
    AS.ensure_agent_catalog(conn)
    n = scrub_names(conn)
    if n:
        log(f"  + 화면 표시 글의 개인 이름을 '의정원'으로 바꿈: {n}행")
    log("  + " + pmd_index(conn))
    return 0


if __name__ == "__main__":
    sys.exit(main(reset="--reset" in sys.argv))

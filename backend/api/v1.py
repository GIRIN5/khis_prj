"""검색 API v1 — 「261123_1차오픈_시스템구성_설명서_A4」 5쪽 'API 5종' (11/24)

화면(포털)은 이 5개만 부른다. 검색·점수·정렬·필터 건수·페이지 나누기는 모두 여기서 계산하고, 화면에서 다시 하지 않는다.
  API-01 GET /api/v1/datasets/search        검색 결과 · 필터별 건수 · 넓혀 찾았는지 여부
  API-02 GET /api/v1/datasets/{dataset_id}  데이터셋 상세 (구성 · 이용 방법 · 논문)
  API-03 GET /api/v1/topics                 주제 바로가기 (범주 · 주제별 건수)
  API-04 GET /api/v1/search/suggest         검색어 자동완성
  API-05 GET /api/v1/stats/summary          등록 규모
조회는 대기 DB(read_db), 이용 기록·조회수만 주 DB(write_conn) — 대기 DB를 따로 두지 않으면 둘 다 주 DB (11/24)
속은 /api/v2(프로토타입 화면용)와 같은 함수를 쓴다 — 결과는 같고 응답 모양만 약속된 형태로 정리.
형식은 확정 후 '추가만 허용' (설명서 5쪽). 명세: docs/API_v1_명세.md
오류: HTTP 상태 코드 + {"detail": "사용자에게 보여 줄 문장"}
"""
import logging
import re
import time

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.services import metadata as M

from backend.services import search as SR
from backend.services import papers as P
from backend.services import related as RL
from backend.core import config
from backend.core.db import read_db, write_conn
from backend.api.detail_extra import _event, _split
from backend.services.chat_search import has_pii

log = logging.getLogger("hdp.api")

router = APIRouter(prefix="/api/web", tags=["웹 화면용 검색 API"])   # 12/3: /api/v1 은 API 정의서(KHIS_META-SD-22) 모양으로 따로 — backend/api/spec_v1.py

SORTS = {"relevance": "정확도", "views": "조회수", "latest": "최신"}   # 12/02 의정원 회신: 정확도(기본) · 조회수 · 최신순
MAX_Q = 100


def _kw(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


# 카드 '요약 설명' (C-14) — 설명(dct:description) 앞부분을 다듬어 120자 안쪽으로 (11/30 가안)
# 카드에 이미 있는 말(데이터명 · 기관 · 수집기간 · 환자 수 · 테이블 수)을 되풀이하는 틀 문장과 '제공기관:' 줄은 뺌. 남는 게 너무 짧으면 None
_SUM_DROP = [r"본\s*데이터셋은\s*「[^」]*」\s*입니다\.?", r"[^.]*를\s*통해\s*[^.]*구축\s*·?\s*제공합니다\.?",
             r"데이터\s*수집\s*기간은.*?입니다\.?", r"[^.]*\d+\s*개\s*데이터셋을\s*포함합니다\.?", r"\([^)]*(검수|확인\s*필요|추정치)[^)]*\)", r"환자\s*[\d,]+\s*명\s*,?\s*총[^.]*구성됩니다\.?",
             r"\(\s*용량[^)]*\)", r"테이블명\s*[A-Z0-9_]+"]


def _summary(desc, limit=120):
    if not desc:
        return None
    lines = [ln.strip(" ·•-\t") for ln in str(desc).splitlines()]
    t = " ".join(ln for ln in lines if ln and not re.match(r"^(제공\s*기관|기관명|데이터명)\s*[:：]", ln))
    for pat in _SUM_DROP:
        t = re.sub(pat, " ", t)
    t = re.sub(r"\s+", " ", t).strip(" ,.")
    if len(t) < 20:
        return None
    if len(t) > limit:
        cut = t[:limit]
        end = max(cut.rfind(". "), cut.rfind("다."))
        t = cut[:end + (2 if cut[end:end + 2] == "다." else 1)] if end > limit * 0.5 else cut.rsplit(" ", 1)[0] + "…"
    elif not t.endswith((".", "…")):
        t += "."
    return t


def _badges(r):
    """신규: 1차 오픈일 이후 포털에 새로 등록되고 30일 이내 (처음 적재분 제외) — 공식 API-01 badges 와 같은 규칙 (12/21)"""
    t = r.get("issued_at")
    if not t or t.date().isoformat() < config.OPEN_DATE:
        return []
    return ["신규"] if (time.time() - t.timestamp()) <= 30 * 86400 else []


def _card(r):
    return {
        "dataset_id": r["dataset_id"], "offering_id": r["offering_id"], "offering_code": r["offering_cd"],
        "title": r["title"], "organization": r["org_name"], "catalog": r.get("catalog_title"), "channel": r["channel"],
        "channel_name": r.get("channel_nm"),   # 12/21 신청 창구 이름 (코드표 APPLY_CHANNEL, 의정원 C-03) — 화면 변환표 대신
        "provider_type": r["provider_type"], "category": r["category"], "categories": r.get("categories") or [],   # 12/18 다중값
        "description": r["description"], "summary": _summary(r["description"]), "keywords": _kw(r["keywords"]), "themes": r["themes"] or [],
        "period": {"start_year": r["temporal_start"], "end_year": r["temporal_end"], "text": r["period_txt"]},
        "updated": r.get("updated_norm"), "persons": r["persons"], "records": r["records"],
        "apply_type": r["access_type"], "table_count": r["table_cnt"], "paper_count": r["paper_cnt"] or 0,
        "paper_reviewed_count": r.get("paper_reviewed_cnt") or 0, "view_count": r["view_cnt"] or 0, "same_data_count": r["same_data_cnt"],
        "score": r.get("score"), "matched_fields": r.get("matched"), "badges": _badges(r),
    }


def _facet(pairs):
    return [{"value": v, "count": n} for v, n in pairs]


def _org_facet(pairs, chosen):
    """제공 기관: 지금 조건에서 건수 많은 순, 0건은 뺌 — 이미 고른 기관은 0건이어도 남김(해제할 수 있게). 상위 9곳 + 기타로 나누는 것은 화면 (12/23)"""
    return _facet([(v, n) for v, n in pairs if n or v in (chosen or [])])


# ------------------------------------------------------------------ API-01 검색
@router.get("/datasets/search")
def search(q: str = "", category: str = "", topic: str = "", org: str = "", channel: str = "", apply_type: str = "",
           health_category: str = "", health_theme: str = "",
           year_from: int | None = None, year_to: int | None = None, sort: str = "relevance",
           page: int = Query(1, ge=1), size: int = Query(10, ge=1, le=100), conn=Depends(read_db)):
    q = " ".join(q.split())
    if len(q) > MAX_Q:
        raise HTTPException(422, f"검색어는 {MAX_Q}자 이내로 입력해 주세요")
    # 검색어·조건이 모두 없으면 전체 목록 (11/24 담당자 결정 — 설명서 4쪽 '빈 검색어 오류 안내'와 다름, 자료 수정 요청 대상)
    sort = {"recent": "latest"}.get(sort, sort)
    if sort not in SORTS:
        raise HTTPException(422, "정렬은 relevance · views · latest 중 하나입니다")
    if year_from and year_to and year_from > year_to:      # 화면에서는 고를 수 없음 — 주소로 직접 부른 경우 (공식 API 는 400.02)
        raise HTTPException(422, "수집 기간의 시작 연도가 종료 연도보다 늦습니다")
    if q:
        try:
            with write_conn() as w:        # 조회는 대기 DB, 이용 기록만 주 DB (A4 설명서 4쪽)
                _event(w, "SEARCH", None, None if has_pii(q) else q[:500])   # 주민번호 · 전화번호 · 메일로 보이면 검색어는 남기지 않음
        except Exception as e:  # noqa: BLE001 - 기록 실패가 검색을 막지 않게
            log.warning("검색 기록 실패: %s", str(e)[:120])
    r = SR.search(conn, q, _split(category), _split(topic), _split(org), year_from, year_to, _split(apply_type), sort,
                 limit=100000, channel=_split(channel), similar=True,
                 health_category=_split(health_category), health_theme=_split(health_theme))
    items = r["items"][(page - 1) * size: page * size]
    f = r["facets"]
    kcd = SR.code_map(conn, "KCD_CHAPTER", short=True)
    return {
        "query": q, "total": r["total"], "page": page, "size": size, "sort": sort,
        "relaxed": None if not r.get("relax") else {"step": r["relax"]["step"], "used_query": r["relax"]["used_q"],
                                                    "message": r["relax"]["notice"]},
        "items": [_card(x) for x in items],
        # 결과가 5건 미만일 때 따로 보여 줄 유사한 데이터셋 (의미검색, 기준값 이상 가까운 순 최대 50건 — 화면은 5건 먼저, 없으면 빈 목록 → 영역 숨김) — 12/8
        "similar": [{**_card(x), "similarity": x["sim"]} for x in r.get("similar") or []],
        "facets": {"category": _facet(f["category"]), "topic": [{**x, "code": kcd.get(x["value"])} for x in _facet(f["topic"])],   # 12/16: 질환 옆 KCD 범위
                   "organization": _org_facet(f["org"], SR.join_org(_split(org), [v for v, _ in f["org"]])),
                   "health_category": _facet(f["hcat"]), "health_theme": _facet(f["htheme"]),   # 12/15: 데이터 범주 · 보건 주제
                   "channel": _facet(f["channel"]), "apply_type": _facet(f["access"])},
    }


# ------------------------------------------------------------------ 상세: HealthDCAT-KR 55개 전체 (11/26)
EMPTY_TEXT = "-"          # 값이 없을 때 화면·API 에 같이 쓰는 표시 — 형식과 상관없이 '-' 로 통일 (11/26)


def _sysval(value, loc=None):
    xs = [x for x in (value if isinstance(value, list) else [value]) if x not in (None, "")]
    return [{"value_seq": i, "value": str(x), "code": None, "fill_status": "확보", "value_origin": "시스템",
             "missing_reason": None, "scope": "공통", "offering_cd": None, "file_name": None, "evidence_loc": loc,
             "raw_value": None, "note": None, "evidence_cnt": 0} for i, x in enumerate(xs, 1)]


def _full_meta(conn, d, v, stat, base_url):
    """메타데이터 값(metadata_value) 항목 + 다른 테이블·시스템에 저장된 항목까지 HealthDCAT-KR 속성 전체를 같은 모양으로.
    값이 없으면 values=[] 이고 empty_text 로 표시. 연계 인증키(ndi:pltfrmAccessToken)는 값을 절대 내보내지 않음"""
    have = {i["attr_code"]: i for g in v.get("groups") or [] for i in g["items"]}
    cat = conn.execute("""SELECT c.ctlg_sn catalog_id, c.ctlg_cd catalog_cd, c.up_ctlg_sn parent_catalog_id, c.ttl title, c.expln_cn description_txt, c.pblcn_inst_sn publisher_org_id, c.cnter_cd channel_cd, c.hmpg_url_addr homepage_url, c.lcn_nm license_txt, c.lang_cd language_cd, c.rgn_scp_nm spatial_txt, c.tpc_cd_group_sn theme_code_set_id, c.reg_dt created_at, c.mdfcn_dt updated_at, o.inst_nm org_nm, cs.cd_group_nm theme_set,
                                 (SELECT count(DISTINCT x.datst_sn) FROM hdp.mtdt_pvsn x WHERE x.ctlg_sn=c.ctlg_sn AND x.stts_cd='게시') n
                          FROM hdp.mtdt_ctlg c LEFT JOIN hdp.com_inst o ON o.inst_sn=c.pblcn_inst_sn
                          LEFT JOIN hdp.com_cd_group cs ON cs.cd_group_sn=c.tpc_cd_group_sn WHERE c.ctlg_sn=%s""",
                       (v.get("catalog_id"),)).fetchone() or {}
    o, rec = v.get("offering") or {}, v.get("record") or {}
    lk = M.standard_links(conn, v["dataset_id"], v.get("offering_id"))
    day = lambda x: str(x)[:10] if x else None  # noqa: E731
    sysv = {
        "CAT_TITLE": cat.get("title"), "CAT_DESCRIPTION": cat.get("description_txt"), "CAT_PUBLISHER": cat.get("org_nm"),
        "CAT_DATASET": f"{cat['n']}개 데이터셋" if cat.get("n") else None, "CAT_HOMEPAGE": cat.get("homepage_url"),
        "CAT_LANGUAGE": cat.get("language_cd"), "CAT_LICENSE": cat.get("license_txt"), "CAT_ISSUED": day(cat.get("created_at")),
        "CAT_MODIFIED": day(cat.get("updated_at") or cat.get("created_at")), "CAT_SPATIAL": cat.get("spatial_txt"),
        "CAT_THEMETAXONOMY": cat.get("theme_set"), "CAT_SERVICE": None,
        "DS_IDENTIFIER": d["dataset_cd"],
        "DS_DISTRIBUTION": " · ".join(x for x in (v.get("access_type"), cat.get("title")) if x) or None,
        "DIST_ACCESSURL": v.get("access_url") or base_url, "DS_PUBLISHER_MANAGER": v.get("provider"),
        "SVC_SERVESDATASET": None,
        "REC_MODIFIED": day(rec.get("modified")), "REC_ISSUED": day(rec.get("issued")), "REC_CONFORMSTO": rec.get("conformsTo"),
        "REC_STATUS": rec.get("status"),
        "NDI_VIEWCNT": stat["view_cnt"], "NDI_DOWNLOADCNT": 0, "NDI_PLTFRMACCESSTOKEN": None, "NDI_SRVCTYPE": "dataset",
        # 12/23 연결 항목 13개 중 11개 (갱신 주기 · 최근 수정일 · 레코드 원천은 값 테이블에 있음)
        "CAT_HASPART": lk.get("catalog_children"), "CAT_ISPARTOF": lk.get("catalog_parent"), "CAT_THEME": lk.get("catalog_theme"),
        "CAT_RECORD": f"{lk['record_cnt']}개 레코드" if lk.get("record_cnt") else None, "REC_LANGUAGE": lk.get("lang_cd"),
        "DS_RELATION": lk.get("parent_title") if lk.get("kind") == "구성" else None,
        "DS_ISVERSIONOF": lk.get("parent_title") if lk.get("kind") == "연도판" else None, "DS_HASVERSION": lk.get("edition_titles"),
        "DS_ISREFERENCEDBY": f"포털 게시 논문 {lk['paper_cnt']:,}편" if lk.get("paper_cnt") else None,
        "DS_PAGE": lk.get("guide_title"), "DIST_RIGHTS": lk.get("restriction_txt"),
    }
    by = {}
    for a in M.attrs(conn):
        code = a["attr_cd"]
        if code in have:
            it = dict(have[code])
        else:
            vals = _sysval(sysv.get(code), a.get("store_column_txt"))
            it = {"attribute_id": a["attribute_id"], "attr_code": code, "label": a["label_ko"], "rdf": a["rdf_property"],
                  "requirement": a["requirement_cd"], "code_set_id": a["code_set_id"], "values": vals}
            if code == "NDI_PLTFRMACCESSTOKEN":
                it["values"], it["empty_text"] = [], "비공개"
        it["store"] = a["store_target_cd"]
        it.setdefault("empty_text", EMPTY_TEXT)
        by.setdefault(a["class_cd"], []).append(it)
    return [{"class": c, "label": M.CLASS_KO.get(c, c), "items": by[c]} for c in M.CLASS_ORDER if c in by]


# 상세 화면 '데이터셋 상세 정보' — 연구자(이용자)에게 도움이 되는 항목만 골라 이용자 말로 묶음 (11/30)
# HealthDCAT-KR 원 항목(55개)·표준 코드·필수 여부는 내부(관리자 화면·DB)에만 둠. 값 없는 행은 보내지 않음.
# 수집 기간·대상자 수·갱신 주기·개요·키워드·기관명·데이터명은 화면 위쪽에 따로 있으므로 여기서 뺌
INFO_GROUPS = [   # 12/18 의정원 결정 반영 (「261218_SCR-04_주요항목_구성안_최종」) — 연구자의 판단 순서 4개 묶음 · 18개, 값이 있는 항목만
    # 대상과 규모 → 주제와 코드(신설) → 이용 조건 → 관리와 문의. API 제공(데이터서비스) · 주제 · 라이선스 · 보관 기간 · 법적 근거 ·
    # 신청 창구 · 신청 절차 · 발행 기관 · 관리 기관 · 정보 수정일은 뺌 (HealthDCAT-KR 전체 · 신청 카드 · 상단에 그대로)
    ("대상과 규모", [("DS_POPULATIONCOVERAGE", "대상"), ("@PERSONS", "대상자 수"), ("DS_TEMPORAL", "수집 기간"), ("@AGE", "연령 범위"),
                    ("DS_NUMBEROFRECORDS", "전체 행(레코드) 수"), ("DS_SPATIAL", "지역 범위")]),
    ("주제와 코드", [("DS_HEALTHCATEGORY", "보건 범주"), ("DS_HEALTHTHEME", "보건 주제"), ("@DISEASE", "질환 분류"), ("DS_HASCODINGSYSTEM", "코딩 체계")]),
    ("이용 조건", [("DS_ACCESSRIGHTS", "접근 조건"), ("@DIST", "제공 방식"), ("DIST_ACCESSURL", "접근 URL"), ("DS_HASPERSONALDATA", "개인정보 포함")]),
    ("관리와 문의", [("DS_CONTACTPOINT", "담당자 연락처"), ("HDP_LAST_UPDATE", "최종 업데이트"), ("CAT_TITLE", "카탈로그"),
                    ("DS_HASQUALITYANNOTATION", "품질 정보")]),
]
LINK_OF = {"CAT_TITLE": "CAT_HOMEPAGE"}   # 12/18: 카탈로그 이름에 홈페이지 주소를 url 로 (자료집 홈페이지 행은 합침)
# 비고(HDP_NOTE)는 담당자 작업 메모('[확인필요] …')가 들어 있어 이용자 화면에 내보내지 않음


def _table_chips(lines):
    """'간암_환자_건강정보(LVCN_PT_HLINF) · 59개 컬럼' 줄들 → 칩 이름 ['환자 건강정보', …] (모든 줄에 같은 앞말 '간암_'은 뗌)"""
    names = [re.split(r"[(·]", ln)[0].strip() for ln in lines if ln.strip()]
    names = [n for n in names if n]
    if len(names) > 1:
        first = names[0].split("_")[0] + "_"
        if all(n.startswith(first) for n in names):
            names = [n[len(first):] for n in names]
    return [n.replace("_", " ") for n in names]


def _info(groups, access=None):
    vals = {i["attr_code"]: [x["value"] for x in i["values"] if x["value"] not in (None, "")] for g in groups for i in g["items"]}
    lo, hi = (vals.get("DS_MINTYPICALAGE") or [None])[0], (vals.get("DS_MAXTYPICALAGE") or [None])[0]
    vals["@AGE"] = [f"{lo}~{hi}세" if lo and hi else f"{lo}세 이상" if lo else f"{hi}세 이하"] if lo or hi else []
    access = access or {}
    # 대상자 수 (12/1): 위쪽 숫자 칸과 같은 값(검색 문서 persons) — 그게 없으면 HealthDCAT-KR '고유 개인 수', 그것도 없으면 데이터 리스트 '환자 수'(확장 항목)에서 숫자만
    n = (access or {}).get("persons") or next((x for x in (vals.get("DS_NUMBEROFUNIQUEINDIVIDUALS") or []) if x), None)
    if n is None:
        t = re.sub(r"[,\s명]", "", str((vals.get("HDP_PATIENT_TXT") or [""])[0]))
        n = t if t.isdigit() else None
    try:
        vals["@PERSONS"] = [f"{int(float(str(n).replace(',', ''))):,}명"] if n not in (None, "") else []
    except ValueError:
        vals["@PERSONS"] = []
    vals["@CHANNEL"] = [access["apply_channel"]] if access.get("apply_channel") else []
    vals["@GUIDE"] = [access["apply_guide"]] if access.get("apply_guide") else []
    vals["@DIST"] = list(dict.fromkeys((vals.get("DS_DISTRIBUTION") or []) + (vals.get("DIST_DESCRIPTION") or [])))   # 12/18: 배포방식 + 배포 설명 둘 다
    kcd = access.get("kcd") or {}
    vals["@DISEASE"] = [f"{v[4:]} {kcd[v[4:]]}" if v.startswith("KCD:") and v[4:] in kcd else v
                        for v in (vals.get("DS_HASCODEVALUES") or [])]   # 12/18: 'KCD:C00-D48' → 'C00-D48 신생물(암)'
    out = []
    for name, rows in INFO_GROUPS:
        items = []
        for code, lb in rows:
            it = {"label": lb, "values": vals.get(code) or []}
            if code in LINK_OF and vals.get(LINK_OF[code]):
                it["url"] = vals[LINK_OF[code]][0]
            items.append(it)
        g = {"group": name, "items": [i for i in items if i["values"]]}
        # 제공 테이블 칩은 뺌 (12/1) — 이용자에게 필요 없고 실제 데이터에선 거의 비어 있음
        if g["items"]:
            out.append(g)
    return out


def _meta_val(groups, code):
    for g in groups:
        for i in g["items"]:
            if i["attr_code"] == code:
                return next((x["value"] for x in i["values"] if x["value"] not in (None, "")), None)


# ------------------------------------------------------------------ API-02 상세
@router.get("/datasets/{dataset_id}")
def detail(dataset_id: int, offering_id: int | None = None, version_id: int | None = None, conn=Depends(read_db)):
    d = conn.execute("SELECT datst_sn dataset_id, datst_cd dataset_cd, up_datst_sn parent_dataset_id, datst_knd_cd dataset_kind_cd, datst_se_cd category_cd, datst_type_cd dataset_type_cd, oper_stts_cd lifecycle_cd, now_ver_sn current_version_id, sou_lnkg_nm lv3_source_ref, reg_dt created_at, rgtr_id created_by FROM hdp.mtdt_datst WHERE datst_sn=%s AND oper_stts_cd='운영'", (dataset_id,)).fetchone()
    if not d or not d["current_version_id"]:
        raise HTTPException(404, "데이터셋을 찾을 수 없습니다")
    v = M.version_detail(conn, version_id or d["current_version_id"], offering_id=offering_id)
    if not v or v["dataset_id"] != dataset_id or v.get("status") not in ("적용", "종료"):
        raise HTTPException(404, "데이터셋을 찾을 수 없습니다")
    o = v.get("offering") or {}
    if o and not version_id:
        try:
            with write_conn() as w:        # 조회수·이용 기록만 주 DB
                _event(w, "VIEW", o["offering_cd"])
                w.execute("UPDATE hdp.srch_doc SET inq_cnt = inq_cnt + 1 WHERE pvsn_sn=%s", (v["offering_id"],))
        except Exception as e:  # noqa: BLE001 - 기록 실패가 상세 조회를 막지 않게
            log.warning("조회 기록 실패: %s", str(e)[:120])
    card = conn.execute(SR.CARD_SQL + " AND s.pvsn_sn=%s", (v["offering_id"],)).fetchone() if v.get("offering_id") else None
    if card:
        card["access_type"] = M.ACCESS_KO.get(card.pop("access_type_cd"), "링크연결")
    stat = conn.execute("""SELECT coalesce(sum(inq_cnt),0) view_cnt, coalesce(sum(aply_cnt),0) apply_cnt
                           FROM hdp.srch_doc WHERE datst_sn=%s""", (dataset_id,)).fetchone()
    pc = P.dataset_paper_counts(conn, dataset_id)
    base_url = (conn.execute("SELECT hmpg_url_addr homepage_url FROM hdp.mtdt_ctlg WHERE ctlg_sn=%s", (v.get("catalog_id"),)).fetchone() or {}).get("homepage_url")
    related = RL.related(conn, v["offering_id"]) if v.get("offering_id") else []     # 메타데이터가 비슷한 데이터 (12/3, 예전: 같은 기관)
    groups = _full_meta(conn, d, v, stat, base_url)
    # 12/21: 의정원 목록(제공테이블 시트 = '목록')만. K-CURE 참고 파일에서 잘못 들어온 간암 항목정의서(22개 · 항목 546개)는 화면에 내보내지 않음 (공식 API-02 와 같게)
    v["tables"] = [t for t in v.get("tables") or [] if t.get("detail_level_cd") != "항목정의서"]
    return {
        **(_card(card) if card else {"dataset_id": dataset_id, "offering_id": v.get("offering_id"), "title": v["title"]}),
        "kind": v["dataset_kind"],
        "catalog": {"title": v.get("catalog_title"), "publisher": v.get("catalog_publisher")},
        "access": {"apply_type": v.get("access_type"), "url": v.get("access_url") or base_url,
                   # 보빅 비회원 비공개·여러 기관 묶음은 데이터셋별 칸에 기관 카탈로그 목록 주소를 넣었으므로 '창구 기본'으로 표시 (11/24)
                   "url_source": ("창구 기본" if "catalogList" in (v.get("access_url") or "") else "데이터셋") if v.get("access_url")
                                 else ("창구 기본" if base_url else None),
                   "apply_channel": o.get("apply_channel_nm"),
                   "apply_guide": o.get("apply_txt"), "irb": o.get("irb_txt"), "cost": o.get("cost_txt"),
                   "restriction": o.get("restriction_txt"), "difficulty": o.get("difficulty_cd"), "guide_title": o.get("guide_title")},
        "offerings": [{"offering_id": x["offering_id"], "offering_code": x["offering_cd"], "channel": x["channel_cd"],
                       "provider_type": x["provider_type_cd"], "apply_type": x["access_type"]} for x in v.get("offerings") or []],
        "structure": {
            "parent": None if not v.get("parent") else {"dataset_id": v["parent"]["dataset_id"], "title": v["parent"]["title"]},
            "children": [{"dataset_id": c["dataset_id"], "title": c["title"], "kind": c["dataset_kind_cd"]} for c in v.get("children") or []],
            "tables": [{"table_id": t["table_id"], "name": t["table_name"], "name_ko": t["table_name_ko"], "level": t.get("detail_level_cd"),
                        "row_count": t.get("row_cnt"), "element_count": len(t.get("elements") or []),
                        "elements": [{"element_id": e["element_id"], "seq": e["element_seq"], "name": e["column_name"], "name_ko": e["column_name_ko"],
                                      "description": e["description"], "data_type": e["data_type"], "sample_value": e.get("sample_value"),
                                      "code_set_id": e.get("code_set_id"), "code_set": e["code_set_name"], "code_system": e["code_system_name"],
                                      "code_link_method": e["code_link_method"], "provided": e["provide_yn"] == "제공"}
                                     for e in t.get("elements") or []]} for t in v.get("tables") or []],
        },
        "update_cycle": _meta_val(groups, "DS_ACCRUALPERIODICITY") or _meta_val(groups, "HDP_UPDATE_CYCLE"),   # 12/23: 표기를 맞춘 갱신 주기(연 1회)를 먼저
        "info": _info(groups, {"apply_channel": o.get("apply_channel_nm"), "apply_guide": o.get("apply_txt"), "persons": (card or {}).get("persons"),
                               "kcd": {r["cd"]: r["nm"] for r in conn.execute("""SELECT c.cd, coalesce(c.indct_nm, c.cd_nm) nm FROM hdp.com_cd c
                                        JOIN hdp.com_cd_group g USING (cd_group_sn) WHERE g.cd_group_cd = 'KCD_CHAPTER'""").fetchall()}}),
        "purpose": _meta_val(groups, "DS_HASPURPOSE"),     # 구축 목적 — 화면은 개요 아래에          # 이용자용 상세 정보 (HealthDCAT-KR 전체 항목은 관리자 API)
        # HealthDCAT-KR 전체 항목 — 화면 맨 아래 '전체 항목 보기'(접힘)용. 항목명 · 값만 (표준 코드 · 필수 여부 · 순번은 내부용) 11/30 가안
        # 12/23 임시 (의정원과 논의 후 확정): 필수 · 권장은 값이 없어도 빈 배열로 보내 화면에서 '-', 선택은 값이 있을 때만.
        #   공식 API(API-02 standard[])와 같은 규칙
        "standard": [sg for sg in ({"group": g["label"], "items": [{"label": i["label"], "values": vs} for i in g["items"]
                                                                for vs in [[x["value"] for x in i["values"] if x["value"] not in (None, "")]] if vs or i.get("requirement") in ("필수", "권장")]}
                                 for g in groups if g["class"] != "포털확장") if sg["items"]],
        "version": {"version_id": v["dataset_version_id"], "seq": v["version_seq"], "status": v["status"],
                    "is_current": v["dataset_version_id"] == d["current_version_id"],
                    "list": conn.execute("""SELECT datst_ver_sn version_id, ver_seq seq, stts_cd status, aplcn_bgng_dt valid_from,
                                            coalesce(mdfcn_dt, reg_dt) updated_at FROM hdp.mtdt_datst_ver
                                            WHERE datst_sn=%s AND stts_cd IN ('적용','종료') ORDER BY ver_seq DESC""", (dataset_id,)).fetchall()},
        "papers": {"total": pc["total"], "reviewed": pc["checked"], "auto": pc["total"] - pc["checked"],
                   "items": P.dataset_papers(conn, dataset_id, limit=10)},
        "researchers": P.dataset_researchers(conn, dataset_id),
        "related": [{"dataset_id": r["dataset_id"], "offering_id": r["offering_id"], "title": r["title"],
                     "organization": r["org_nm"], "paper_count": r["paper_cnt"] or 0,
                     "temporal_start": r.get("temporal_start"), "temporal_end": r.get("temporal_end"),
                     "persons": int(r["persons"]) if r.get("persons") else None} for r in related],   # 카드: 기관 · 수집 기간 · 대상자 (12/9, 논문 수 표시 안 함)
        "stats": {"view_count": stat["view_cnt"], "apply_count": stat["apply_cnt"]},
        "record": v.get("record"),
    }


# ------------------------------------------------------------------ API-03 주제 바로가기
def _cd_desc(conn, group_cd, by="cd"):
    """코드표 설명 (12/17 V0022 com_cd.expln_cn) — {코드 또는 이름: 설명}, 묶음 설명"""
    rows = conn.execute(f"""SELECT v.{by} k, v.expln_cn d FROM hdp.com_cd v JOIN hdp.com_cd_group s USING (cd_group_sn)
                            WHERE s.cd_group_cd = %s AND v.use_yn = 'Y'""", (group_cd,)).fetchall()
    g = conn.execute("SELECT expln_cn d FROM hdp.com_cd_group WHERE cd_group_cd = %s ORDER BY cd_group_sn DESC LIMIT 1", (group_cd,)).fetchone()
    return {r["k"]: r["d"] for r in rows}, (g["d"] if g else None)


@router.get("/topics")
def topics(conn=Depends(read_db)):
    r = SR.search(conn, "", limit=100000)
    f = r["facets"]
    dt, dt_g = _cd_desc(conn, "CATEGORY")             # 12/17: 홈 카드 설명은 코드표에서 (화면 고정 문구 대신)
    th, th_g = _cd_desc(conn, "HEALTH_THEME", "cd_nm")
    return {
        "total": r["total"],
        "total_desc": dt_g,
        "groups": [
            {"key": "category", "label": "구분", "items": [{"value": v, "count": n, "desc": dt.get(v), "search": {"category": v}} for v, n in f["category"]]},
            {"key": "topic", "label": "질환", "items": [{"value": v, "count": n, "search": {"topic": v}} for v, n in f["topic"]]},
            {"key": "health_category", "label": "데이터 범주", "items": [{"value": v, "count": n, "search": {"health_category": v}} for v, n in f["hcat"]]},
            # 12/15: 첫 화면 바로가기 = 보건 주제 (건수 많은 순)
            {"key": "health_theme", "label": "보건 주제", "desc": th_g, "items": [{"value": v, "count": n, "desc": th.get(v), "search": {"health_theme": v}}
                                                                   for v, n in sorted(f["htheme"], key=lambda x: -x[1])]},
        ],
    }


# ------------------------------------------------------------------ API-04 자동완성
_SUG = {"key": None, "rows": []}


def _plain(s):
    """띄어쓰기·기호를 뺀 비교용 글자 (K-CURE = kcure, 국민건강 영양조사 = 국민건강영양조사)"""
    return re.sub(r"[^0-9a-z가-힣]", "", s.lower())


def _suggest_rows(conn):
    key = conn.execute("SELECT max(updt_dt)::text k, count(*) n FROM hdp.srch_doc").fetchone()
    key = (key["k"], key["n"])
    if _SUG["key"] == key:
        return _SUG["rows"]
    rows, seen = [], set()

    def add(text, typ, cnt, standard=None):
        t = (text or "").strip()
        k = t.lower()
        if len(t) < 2 or k in seen:
            return
        seen.add(k)
        rows.append({"text": t, "type": typ, "count": int(cnt or 0), "standard": standard, "_k": k, "_ns": _plain(k)})

    for r in conn.execute("SELECT ttl title, count(*) n FROM hdp.srch_doc GROUP BY ttl"):
        add(r["title"], "데이터명", r["n"])
    for r in conn.execute("""SELECT inst_nm org_nm, count(*) n FROM hdp.srch_doc WHERE inst_nm IS NOT NULL GROUP BY inst_nm"""):
        add(r["org_nm"], "기관", r["n"])
    for r in conn.execute("""SELECT n.inst_nm org_nm, min(s.inst_nm) std, count(*) n FROM hdp.com_inst_nm_list n JOIN hdp.srch_doc s ON s.inst_sn = n.inst_sn
                             WHERE (n.srch_use_yn = 'Y') GROUP BY n.inst_nm"""):
        add(r["org_nm"], "기관", r["n"], r["std"] if r["std"] != r["org_nm"] else None)
    for r in conn.execute("""SELECT k, count(*) n FROM hdp.srch_doc, unnest(kywd_list) k GROUP BY k"""):
        add(r["k"], "키워드", r["n"])
    _SUG.update(key=key, rows=rows)
    return rows


@router.get("/search/suggest")
def suggest(q: str = "", limit: int = Query(10, ge=1, le=20), conn=Depends(read_db)):
    t0 = time.perf_counter()
    k = " ".join(q.split()).lower()
    if len(k) > 50:
        raise HTTPException(422, "자동완성 검색어는 50자 이내입니다")
    if not k:
        return {"query": q, "items": [], "elapsed_ms": 0}
    ns = _plain(k)
    hit = []
    for r in _suggest_rows(conn):
        if r["_k"].startswith(k) or (ns and r["_ns"].startswith(ns)):
            hit.append((0, r))
        elif k in r["_k"] or (ns and ns in r["_ns"]):
            hit.append((1, r))
    order = {"키워드": 0, "기관": 1, "데이터명": 2}
    hit.sort(key=lambda x: (x[0], -x[1]["count"], order[x[1]["type"]], len(x[1]["text"])))
    items = [{"text": r["text"], "type": r["type"], "count": r["count"], "standard": r["standard"]} for _, r in hit[:limit]]
    return {"query": q, "items": items, "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1)}


# ------------------------------------------------------------------ API-05 등록 규모
@router.get("/stats/summary")
def stats(conn=Depends(read_db)):
    s = conn.execute("""SELECT count(*) datasets, count(DISTINCT inst_sn) organizations, max(updt_dt) as_of,
                               count(*) FILTER (WHERE pvsn_type_cd='결합') combined, count(*) FILTER (WHERE pvsn_type_cd='공통') common
                        FROM hdp.srch_doc""").fetchone()
    p = conn.execute(f"""SELECT count(DISTINCT dd.ltrt_sn) papers,
                                count(DISTINCT dd.ltrt_sn) FILTER (WHERE dd.aprv_cd='승인' OR dd.jgmt_mnbd_cd='의정원') reviewed
                         FROM hdp.rsch_datst_ltrt dd JOIN hdp.rsch_ltrt d USING (ltrt_sn)
                         WHERE dd.jgmt_cd='확인' AND coalesce(dd.aprv_cd,'') <> '반려' AND NOT (d.rcntt_yn = 'Y')""").fetchone()
    extra = conn.execute("SELECT count(DISTINCT datst_sn) uniq FROM hdp.srch_doc").fetchone()
    return {"datasets": s["datasets"], "by_provider_type": {"결합": s["combined"], "공통": s["common"]},
            "organizations": s["organizations"], "papers": p["papers"], "papers_reviewed": p["reviewed"],
            "datasets_unique": extra["uniq"], "as_of": s["as_of"]}   # 연구자 수는 회원 수로 오해될 수 있어 제외 (11/26)


# ------------------------------------------------------------------ 대화형 AI 근거용 요약 (12/1)
_AI_LABELS = ("대상", "연령 범위", "지역 범위", "주제", "보건 주제", "전체 행(레코드) 수", "코딩 체계", "파일 형식",
              "접근 조건", "개인정보 포함", "제공 방식", "신청 창구", "신청 절차", "최종 업데이트", "자료집")


def ai_facts(conn, dataset_id, offering_id=None):
    """AI 답변 설명을 채울 사실 묶음 — 상세 화면 '주요 항목'과 같은 값에서 연락처 · URL을 뺀 것. 조회수는 올리지 않음"""
    d = conn.execute("SELECT datst_sn dataset_id, datst_cd dataset_cd, up_datst_sn parent_dataset_id, datst_knd_cd dataset_kind_cd, datst_se_cd category_cd, datst_type_cd dataset_type_cd, oper_stts_cd lifecycle_cd, now_ver_sn current_version_id, sou_lnkg_nm lv3_source_ref, reg_dt created_at, rgtr_id created_by FROM hdp.mtdt_datst WHERE datst_sn=%s AND oper_stts_cd='운영'", (dataset_id,)).fetchone()
    if not d or not d["current_version_id"]:
        return ""
    v = M.version_detail(conn, d["current_version_id"], offering_id=offering_id)
    if not v:
        return ""
    o = v.get("offering") or {}
    groups = _full_meta(conn, d, v, {"view_cnt": 0, "apply_cnt": 0}, None)
    v["tables"] = [t for t in v.get("tables") or [] if t.get("detail_level_cd") != "항목정의서"]   # 12/21: 위와 같은 기준
    parts = []
    for g in _info(groups, {"apply_channel": o.get("apply_channel_nm"), "apply_guide": o.get("apply_txt")}):
        for i in g["items"]:
            if i["label"] in _AI_LABELS:
                val = re.sub(r"https?://\S+|\S+@\S+", "", " / ".join(i["values"]))
                val = re.sub(r"\s+", " ", val).strip()[:220]
                parts.append(i["label"] + ": " + val)
    if not any(p.startswith("포함 테이블") for p in parts):
        names = [t.get("table_name_ko") or t.get("table_name") for t in v.get("tables") or []]
        if len([n for n in names if n]) >= 2:
            parts.append("포함 테이블: " + ", ".join(n for n in names if n)[:300])
    purpose = _meta_val(groups, "DS_HASPURPOSE")
    if purpose:
        parts.append("구축 목적: " + re.sub(r"\s+", " ", purpose)[:200])
    return " | ".join(parts)


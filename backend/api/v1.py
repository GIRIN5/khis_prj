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
import re
import time

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.services import metadata as M

from backend.services import search as SR
from backend.services import papers as P
from backend.core.db import read_db, write_conn
from backend.api.detail_extra import _event, _split

router = APIRouter(prefix="/api/v1", tags=["검색 API v1"])

SORTS = {"relevance": "관련도", "recent": "최신", "name": "이름", "views": "조회", "papers": "활용 논문"}   # papers 는 설명서 4종에 더한 것
MAX_Q = 100


def _kw(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def _card(r):
    return {
        "dataset_id": r["dataset_id"], "offering_id": r["offering_id"], "offering_code": r["offering_cd"],
        "title": r["title"], "organization": r["org_name"], "catalog": r.get("catalog_title"), "channel": r["channel"],
        "provider_type": r["provider_type"], "category": r["category"],
        "description": r["description"], "keywords": _kw(r["keywords"]), "themes": r["themes"] or [],
        "period": {"start_year": r["temporal_start"], "end_year": r["temporal_end"], "text": r["period_txt"]},
        "updated": r.get("updated_norm"), "persons": r["persons"], "records": r["records"],
        "apply_type": r["access_type"], "table_count": r["table_cnt"], "paper_count": r["paper_cnt"] or 0,
        "view_count": r["view_cnt"] or 0, "same_data_count": r["same_data_cnt"],
        "score": r.get("score"), "matched_fields": r.get("matched"),
    }


def _facet(pairs):
    return [{"value": v, "count": n} for v, n in pairs]


# ------------------------------------------------------------------ API-01 검색
@router.get("/datasets/search")
def search(q: str = "", category: str = "", topic: str = "", org: str = "", channel: str = "", apply_type: str = "",
           year_from: int | None = None, year_to: int | None = None, sort: str = "relevance",
           page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100), conn=Depends(read_db)):
    q = " ".join(q.split())
    if len(q) > MAX_Q:
        raise HTTPException(422, f"검색어는 {MAX_Q}자 이내로 입력해 주세요")
    # 검색어·조건이 모두 없으면 전체 목록 (11/24 담당자 결정 — 설명서 4쪽 '빈 검색어 오류 안내'와 다름, 자료 수정 요청 대상)
    if sort not in SORTS:
        raise HTTPException(422, "정렬은 relevance · recent · name · views · papers 중 하나입니다")
    if q:
        with write_conn() as w:            # 조회는 대기 DB, 이용 기록만 주 DB (A4 설명서 4쪽)
            _event(w, "SEARCH", None, q[:500])
    r = SR.search(conn, q, _split(category), _split(topic), _split(org), year_from, year_to, _split(apply_type), sort,
                 limit=100000, channel=_split(channel))
    items = r["items"][(page - 1) * size: page * size]
    f = r["facets"]
    return {
        "query": q, "total": r["total"], "page": page, "size": size, "sort": sort,
        "relaxed": None if not r.get("relax") else {"step": r["relax"]["step"], "used_query": r["relax"]["used_q"],
                                                    "message": r["relax"]["notice"]},
        "items": [_card(x) for x in items],
        "facets": {"category": _facet(f["category"]), "topic": _facet(f["topic"]), "organization": _facet(f["org"]),
                   "channel": _facet(f["channel"]), "apply_type": _facet(f["access"])},
    }


# ------------------------------------------------------------------ 상세: HealthDCAT-KR 55개 전체 (11/26)
EMPTY_TEXT = "-"          # 값이 없을 때 화면·API 에 같이 쓰는 표시 — 형식과 상관없이 '-' 로 통일 (11/26)


def _sysval(value, loc=None):
    ok = value not in (None, "")
    return [{"value_seq": 1, "value": str(value) if ok else None, "code": None, "fill_status": "확보", "value_origin": "시스템",
             "missing_reason": None, "scope": "공통", "offering_cd": None, "file_name": None, "evidence_loc": loc,
             "raw_value": None, "note": None, "evidence_cnt": 0}] if ok else []


def _full_meta(conn, d, v, stat, base_url):
    """메타데이터 값(metadata_value) 항목 + 다른 테이블·시스템에 저장된 항목까지 HealthDCAT-KR 속성 전체를 같은 모양으로.
    값이 없으면 values=[] 이고 empty_text 로 표시. 연계 인증키(ndi:pltfrmAccessToken)는 값을 절대 내보내지 않음"""
    have = {i["attr_code"]: i for g in v.get("groups") or [] for i in g["items"]}
    cat = conn.execute("""SELECT c.*, o.org_nm, cs.set_nm theme_set,
                                 (SELECT count(DISTINCT x.dataset_id) FROM meta.offering x WHERE x.catalog_id=c.catalog_id AND x.status_cd='게시') n
                          FROM meta.catalog c LEFT JOIN cmm.organization o ON o.org_id=c.publisher_org_id
                          LEFT JOIN cmm.code_set cs ON cs.code_set_id=c.theme_code_set_id WHERE c.catalog_id=%s""",
                       (v.get("catalog_id"),)).fetchone() or {}
    o, rec = v.get("offering") or {}, v.get("record") or {}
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


# ------------------------------------------------------------------ API-02 상세
@router.get("/datasets/{dataset_id}")
def detail(dataset_id: int, offering_id: int | None = None, version_id: int | None = None, conn=Depends(read_db)):
    d = conn.execute("SELECT * FROM meta.dataset WHERE dataset_id=%s AND lifecycle_cd='운영'", (dataset_id,)).fetchone()
    if not d or not d["current_version_id"]:
        raise HTTPException(404, "데이터셋을 찾을 수 없습니다")
    v = M.version_detail(conn, version_id or d["current_version_id"], offering_id=offering_id)
    if not v or v["dataset_id"] != dataset_id or v.get("status") not in ("적용", "종료"):
        raise HTTPException(404, "데이터셋을 찾을 수 없습니다")
    o = v.get("offering") or {}
    if o and not version_id:
        with write_conn() as w:            # 조회수·이용 기록만 주 DB
            _event(w, "VIEW", o["offering_cd"])
            w.execute("UPDATE srch.search_doc SET view_cnt = view_cnt + 1 WHERE offering_id=%s", (v["offering_id"],))
    card = conn.execute(SR.CARD_SQL + " AND s.offering_id=%s", (v["offering_id"],)).fetchone() if v.get("offering_id") else None
    if card:
        card["access_type"] = M.ACCESS_KO.get(card.pop("access_type_cd"), "링크연결")
    stat = conn.execute("""SELECT coalesce(sum(view_cnt),0) view_cnt, coalesce(sum(apply_cnt),0) apply_cnt
                           FROM srch.search_doc WHERE dataset_id=%s""", (dataset_id,)).fetchone()
    pc = P.dataset_paper_counts(conn, dataset_id)
    base_url = (conn.execute("SELECT homepage_url FROM meta.catalog WHERE catalog_id=%s", (v.get("catalog_id"),)).fetchone() or {}).get("homepage_url")
    related = conn.execute("""SELECT DISTINCT ON (s.dataset_id) s.dataset_id, s.offering_id, s.title, s.org_nm, s.paper_cnt
                              FROM srch.search_doc s JOIN meta.dataset x ON x.dataset_id = s.dataset_id
                              WHERE s.org_id = (SELECT org_id FROM srch.search_doc WHERE dataset_id=%s LIMIT 1)
                                AND s.dataset_id <> %s AND x.parent_dataset_id IS NULL AND x.dataset_id IS DISTINCT FROM %s
                              ORDER BY s.dataset_id""", (dataset_id, dataset_id, d["parent_dataset_id"])).fetchall()
    related = sorted(related, key=lambda r: -(r["paper_cnt"] or 0))[:3]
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
        "metadata": [{"class": g["class"], "label": g["label"],
                      "items": [{"attribute_id": i["attribute_id"], "code": i["attr_code"], "label": i["label"], "rdf": i["rdf"],
                                 "requirement": i["requirement"], "code_set_id": i["code_set_id"], "store": i["store"],
                                 "empty_text": i["empty_text"],
                                 # 값만 공개 (11/26) — 채움 상태·값 출처·근거 파일·비운 사유 같은 내부 작업 정보는 관리자 API 에서만. 값이 없으면 values=[]
                                 "values": [{"seq": x["value_seq"], "value": x["value"], "code": x["code"]}
                                            for x in i["values"] if x["value"] not in (None, "")]} for i in g["items"]]}
                     for g in _full_meta(conn, d, v, stat, base_url)],
        "version": {"version_id": v["dataset_version_id"], "seq": v["version_seq"], "status": v["status"],
                    "is_current": v["dataset_version_id"] == d["current_version_id"],
                    "list": conn.execute("""SELECT dataset_version_id version_id, version_no seq, status_cd status, valid_from_at valid_from,
                                            coalesce(updated_at, created_at) updated_at FROM meta.dataset_version
                                            WHERE dataset_id=%s AND status_cd IN ('적용','종료') ORDER BY version_no DESC""", (dataset_id,)).fetchall()},
        "papers": {"total": pc["total"], "reviewed": pc["checked"], "auto": pc["total"] - pc["checked"],
                   "items": P.dataset_papers(conn, dataset_id, limit=10)},
        "researchers": P.dataset_researchers(conn, dataset_id),
        "related": [{"dataset_id": r["dataset_id"], "offering_id": r["offering_id"], "title": r["title"],
                     "organization": r["org_nm"], "paper_count": r["paper_cnt"] or 0} for r in related],
        "stats": {"view_count": stat["view_cnt"], "apply_count": stat["apply_cnt"]},
        "record": v.get("record"),
    }


# ------------------------------------------------------------------ API-03 주제 바로가기
@router.get("/topics")
def topics(conn=Depends(read_db)):
    r = SR.search(conn, "", limit=100000)
    f = r["facets"]
    return {
        "total": r["total"],
        "groups": [
            {"key": "category", "label": "구분", "items": [{"value": v, "count": n, "search": {"category": v}} for v, n in f["category"]]},
            {"key": "topic", "label": "주제", "items": [{"value": v, "count": n, "search": {"topic": v}} for v, n in f["topic"]]},
        ],
        "note": "보건 범주(17)·질환(KCD 대분류) 값은 준비 중 — 확정되면 같은 형식(groups)에 추가",
    }


# ------------------------------------------------------------------ API-04 자동완성
_SUG = {"key": None, "rows": []}


def _plain(s):
    """띄어쓰기·기호를 뺀 비교용 글자 (K-CURE = kcure, 국민건강 영양조사 = 국민건강영양조사)"""
    return re.sub(r"[^0-9a-z가-힣]", "", s.lower())


def _suggest_rows(conn):
    key = conn.execute("SELECT max(refreshed_at)::text k, count(*) n FROM srch.search_doc").fetchone()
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

    for r in conn.execute("SELECT title, count(*) n FROM srch.search_doc GROUP BY title"):
        add(r["title"], "데이터명", r["n"])
    for r in conn.execute("""SELECT org_nm, count(*) n FROM srch.search_doc WHERE org_nm IS NOT NULL GROUP BY org_nm"""):
        add(r["org_nm"], "기관", r["n"])
    for r in conn.execute("""SELECT n.org_nm, min(s.org_nm) std, count(*) n FROM cmm.org_name n JOIN srch.search_doc s ON s.org_id = n.org_id
                             WHERE n.is_search GROUP BY n.org_nm"""):
        add(r["org_nm"], "기관", r["n"], r["std"] if r["std"] != r["org_nm"] else None)
    for r in conn.execute("""SELECT k, count(*) n FROM srch.search_doc, unnest(keywords) k GROUP BY k"""):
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
    s = conn.execute("""SELECT count(*) datasets, count(DISTINCT org_id) organizations, max(refreshed_at) as_of,
                               count(*) FILTER (WHERE provider_type_cd='결합') combined, count(*) FILTER (WHERE provider_type_cd='공통') common
                        FROM srch.search_doc""").fetchone()
    p = conn.execute(f"""SELECT count(DISTINCT dd.document_id) papers,
                                count(DISTINCT dd.document_id) FILTER (WHERE dd.approval_cd='승인' OR dd.judged_by_cd='의정원') reviewed
                         FROM rsch.dataset_document dd JOIN rsch.document d USING (document_id)
                         WHERE dd.verdict_cd='확인' AND coalesce(dd.approval_cd,'') <> '반려' AND NOT d.is_retracted""").fetchone()
    extra = conn.execute("SELECT count(DISTINCT dataset_id) uniq FROM srch.search_doc").fetchone()
    return {"datasets": s["datasets"], "by_provider_type": {"결합": s["combined"], "공통": s["common"]},
            "organizations": s["organizations"], "papers": p["papers"], "papers_reviewed": p["reviewed"],
            "datasets_unique": extra["uniq"], "as_of": s["as_of"]}   # 연구자 수는 회원 수로 오해될 수 있어 제외 (11/26)

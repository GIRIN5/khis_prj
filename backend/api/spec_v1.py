"""검색 API v1 — 「KHIS_META-SD-22-API정의서-데이터검색-v0.6」 모양 그대로 (12/3)

DKI 화면이 부르는 약속된 API. 계산은 우리 웹 화면용(/api/web, backend/api/v1.py)과 같은 함수를 쓰고 응답 모양만 정의서대로.
  공통 응답: {status, message, timestamp, success, path, data, error}  · 필드 이름 camelCase
  결과코드: 정의서 '결과코드' 시트 (HTTP 상태는 200 / 400 / 401 / 500 — 세부는 status 값)
  API-01 GET /api/v1/datasets/search   API-03 GET /api/v1/topics
  API-04 GET /api/v1/search/suggest    API-05 GET /api/v1/stats/summary
  API-09 GET /api/v1/notice (공지 팝업, 12/9)
  (API-02 · 06 · 07 · 08 은 이어서 추가)
"""
import time
from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from backend.api import v1 as WEB
from backend.api.detail_extra import _event
from backend.core import config
from backend.core.db import read_db, write_conn
from backend.services import search as SR
from backend.services.chat_search import has_pii

class UTF8JSON(JSONResponse):
    media_type = "application/json; charset=utf-8"     # 문자 집합을 밝혀 둠 — 안 밝히면 일부 도구(PowerShell 5 등)가 한글을 깨뜨림


router = APIRouter(prefix="/api/v1", tags=["검색 API v1 (API 정의서)"], default_response_class=UTF8JSON)

CODES = {
    "SUCCESS": ("200", "성공"),
    "ERR_DATA_NOT_FOUND": ("200.01", "조회하신 데이터가 없습니다."),
    "ERR_PARAM_MISSING": ("400.01", "파라미터가 부족합니다."),
    "ERR_PARAM_OUTOF_RANGE": ("400.02", "파라미터 값이 범위를 벗어났습니다."),
    "ERR_DATA_FORMAT": ("400.03", "데이터의 형식이 잘못되었습니다."),
    "ERR_INVALID_PARAM_VALUE": ("400.05", "유효하지 않은 파라미터 값입니다."),
    "ERR_UNAUTHORIZED": ("401.03", "비인가 사용자입니다."),
    "ERR_TOKEN_EXPIRED": ("401.91", "토큰의 유효기간이 종료되어 인증에 실패하였습니다."),
    "ERR_SYSTEM": ("500.01", "시스템에 문제가 발생했습니다.\n관리자에게 문의해 주세요."),
    "ERR_SEARCH_UNAVAILABLE": ("500.06", "검색 서비스가 일시적으로 원활하지 않습니다.\n잠시 후 다시 시도해 주세요."),
}
SORTS = ("relevance", "views", "latest")


class ApiError(Exception):
    def __init__(self, code, field=None):
        super().__init__(code)
        self.code, self.field = code, field


def body(request, code="SUCCESS", data=None, field=None):
    st, msg = CODES[code]
    return {"status": st, "message": msg, "timestamp": int(time.time() * 1000), "success": code == "SUCCESS",
            "path": request.url.path, "data": data, "error": {"field": field} if field else None}


def ok(request, data):
    return body(request, "SUCCESS", data)


def error_response(request, code, field=None):
    st = CODES[code][0]
    http = 200 if st.startswith("200") else int(st.split(".")[0])
    return UTF8JSON(body(request, code, None, field), status_code=http)


def install(app):
    """/api/v1 아래의 오류도 정의서 모양으로 (main.py 에서 한 번 부름)"""
    from fastapi.exceptions import RequestValidationError

    @app.exception_handler(ApiError)
    async def _api_error(request: Request, e: ApiError):
        return error_response(request, e.code, e.field)

    prev = app.exception_handlers.get(RequestValidationError)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, e: RequestValidationError):
        if not request.url.path.startswith("/api/v1/"):
            if prev:
                return await prev(request, e)
            return JSONResponse({"detail": e.errors()}, status_code=422)
        err = (e.errors() or [{}])[0]
        loc = [x for x in err.get("loc", []) if x not in ("query", "body", "path")]
        code = "ERR_PARAM_MISSING" if err.get("type") == "missing" else "ERR_DATA_FORMAT"
        return error_response(request, code, str(loc[0]) if loc else None)


def _list(request, name):
    """배열 파라미터: 같은 이름 반복(dataType=임상&dataType=공공) — 쉼표로 이어 보내도 받음"""
    out = []
    for v in request.query_params.getlist(name):
        out += [x.strip() for x in v.split(",") if x.strip()]
    return out or None


def _int(request, name, lo=None, hi=None, default=None):
    v = request.query_params.get(name)
    if v in (None, ""):
        return default
    try:
        n = int(v)
    except ValueError:
        raise ApiError("ERR_DATA_FORMAT", name)
    if (lo is not None and n < lo) or (hi is not None and n > hi):
        raise ApiError("ERR_PARAM_OUTOF_RANGE", name)
    return n


def _themes(conn):
    """주제 코드 ↔ 이름 (공통코드 THEME). 코드표에 없으면 이름을 코드로"""
    rows = conn.execute("""SELECT v.cd code, v.cd_nm code_nm FROM hdp.com_cd v JOIN hdp.com_cd_group s USING (cd_group_sn)
                           WHERE s.cd_group_cd = 'THEME' AND (v.use_yn = 'Y')""").fetchall()
    return {r["code_nm"]: r["code"] for r in rows}


def _new_badge(r):
    """신규: 1차 오픈일(config.OPEN_DATE) 이후 포털에 새로 등록되고 30일 이내 — 처음 적재한 데이터셋은 제외 (12/3)"""
    t = r.get("issued_at")
    if not t or t.date().isoformat() < config.OPEN_DATE:
        return []
    return ["신규"] if (time.time() - t.timestamp()) <= 30 * 86400 else []


def _item(r):
    p = {"start": r["temporal_start"], "end": r["temporal_end"],
         "text": None if (r["temporal_start"] or r["temporal_end"]) else r["period_txt"]}
    return {
        "datasetId": r["offering_cd"], "title": r["title"], "orgName": r["org_name"], "dataType": r["category"],
        "badges": _new_badge(r), "period": p if any(p.values()) else None, "updatedAt": r.get("updated_norm"),
        "keywords": WEB._kw(r["keywords"]), "summary": WEB._summary(r["description"]),
        "persons": int(r["persons"]) if r.get("persons") else None,     # 대상자 수 — 없으면 null, 화면은 '· 대상자 n명'을 숨김 (12/9)
        "applyChannel": r.get("channel_nm"),   # 12/21 신청 창구 = 코드표 APPLY_CHANNEL (의정원 C-03) — 공식 API 와 같게
        "viewCount": r["view_cnt"] or 0,     # 논문 수(paperCount)는 카드에서 빼면서 응답에서도 뺌 (12/9)
        "score": int(round(r.get("score") or 0)), "matchedFields": r.get("matched") or [],
    }


def _org_alias(conn, tokens):
    """검색어 단어 중 기관 줄임말 · 다른 이름 → {input, name} (첫 번째 하나)"""
    for t in tokens:
        r = conn.execute("""SELECT o.inst_nm org_nm FROM hdp.com_inst_nm_list n JOIN hdp.com_inst o USING (inst_sn)
                            WHERE lower(n.inst_nm) = %s AND (n.srch_use_yn = 'Y') AND (o.use_yn = 'Y') AND n.inst_nm <> o.inst_nm LIMIT 1""", (t,)).fetchone()
        if r:
            return {"input": t, "name": r["org_nm"]}
    return None


def _year(tokens):
    for t in tokens:
        d = "".join(ch for ch in t if ch.isdigit())
        if len(d) == 4 and 1900 <= int(d) <= 2100 and len(t) <= 5:
            return int(d)
    return None


# ------------------------------------------------------------------ API-01 데이터셋 검색
@router.get("/datasets/search")
def datasets_search(request: Request, conn=Depends(read_db)):
    q = " ".join((request.query_params.get("q") or "").split())
    if len(q) > 100:
        raise ApiError("ERR_PARAM_OUTOF_RANGE", "q")
    sort = request.query_params.get("sort") or "relevance"
    if sort not in SORTS:
        raise ApiError("ERR_INVALID_PARAM_VALUE", "sort")
    page = _int(request, "page", 1, None, 1)
    size = _int(request, "size", 1, 100, 10)        # 12/10: 기본 10건(번호형 페이지)
    y1, y2 = _int(request, "yearFrom", 1900, 2100), _int(request, "yearTo", 1900, 2100)
    if y1 and y2 and y1 > y2:
        raise ApiError("ERR_PARAM_OUTOF_RANGE", "yearFrom")
    code2nm = {c: n for n, c in _themes(conn).items()}
    topic = [code2nm.get(c, c) for c in (_list(request, "disease") or []) + ([request.query_params["category"]]
                                                                           if request.query_params.get("category") else [])] or None
    if q:
        with write_conn() as w:
            _event(w, "SEARCH", None, None if has_pii(q) else q[:500])
    try:
        r = SR.search(conn, q, _list(request, "dataType"), topic, _list(request, "org"), y1, y2, None, sort, limit=100000, similar=True)
    except Exception:  # noqa: BLE001 - 검색 함수 장애
        raise ApiError("ERR_SEARCH_UNAVAILABLE")
    nm2code = _themes(conn)
    f = r["facets"]
    tokens = SR.terms_of(q)
    return ok(request, {
        "query": q,
        "normalized": {"tokens": tokens, "orgAlias": _org_alias(conn, tokens), "year": _year(tokens)},
        # 0건 넓혀 찾기(일반어 빼고 다시)는 서버 안에서만 — 화면 안내가 없으므로 relaxed 필드도 보내지 않음 (12/9)
        "total": r["total"], "page": page, "size": size, "sort": sort,
        "facets": {
            "dataType": [{"value": v, "count": n} for v, n in f["category"] if n],
            "org": sorted([{"value": v, "count": n} for v, n in f["org"] if n], key=lambda x: -x["count"]),
            "disease": [{"value": nm2code.get(v, v), "name": v, "count": n} for v, n in f["topic"] if n],
        },
        "items": [_item(x) for x in r["items"][(page - 1) * size: page * size]],
        "similarItems": [{**_item(x), "similarity": x["sim"]} for x in r.get("similar") or []],   # 결과 5건 미만일 때 유사한 데이터셋 (기준값 이상 최대 50건, 화면은 5건 먼저) (12/8)
    })


# ------------------------------------------------------------------ API-03 주제 바로가기
@router.get("/topics")
def topics(request: Request, conn=Depends(read_db)):
    r = SR.search(conn, "", limit=100000)
    f = r["facets"]
    nm2code = _themes(conn)
    return ok(request, {
        "categories": [{"code": nm2code.get(v, v), "name": v, "count": n} for v, n in f["topic"] if n],
        "dataTypes": [{"code": v, "name": v, "count": n} for v, n in f["category"] if n],
        "asOf": date.today().isoformat(),
    })


# ------------------------------------------------------------------ API-04 검색어 자동완성
TYPE_EN = {"데이터명": "title", "기관": "org", "키워드": "keyword"}


@router.get("/search/suggest")
def suggest(request: Request, conn=Depends(read_db)):
    q = request.query_params.get("q")
    if q is None or not q.strip():
        raise ApiError("ERR_PARAM_MISSING", "q")
    if len(q.strip()) > 50:
        raise ApiError("ERR_PARAM_OUTOF_RANGE", "q")
    size = _int(request, "size", 1, 10, 8)
    r = WEB.suggest(q=q, limit=size, conn=conn)
    out = []
    for x in r["items"]:
        if not x["count"]:
            continue
        if x["standard"]:          # 줄임말로 친 경우 → 표준명으로 제안, 원래 입력은 alias
            out.append({"text": x["standard"], "type": "org", "alias": x["text"], "count": x["count"]})
        else:
            out.append({"text": x["text"], "type": TYPE_EN[x["type"]], "alias": None, "count": x["count"]})
    return ok(request, {"suggestions": out})


# ------------------------------------------------------------------ API-05 등록 규모
@router.get("/stats/summary")
def stats(request: Request, conn=Depends(read_db)):
    s = WEB.stats(conn=conn)
    as_of = s["as_of"]
    return ok(request, {"datasets": s["datasets"], "orgs": s["organizations"], "papers": s["papers_reviewed"], "papersAll": s["papers"],
                        "asOf": (as_of.date() if hasattr(as_of, "date") else date.today()).isoformat()})


# ------------------------------------------------------------------ API-09 공지 팝업 (12/9 V0017)
@router.get("/notice")
def notice(request: Request, conn=Depends(read_db)):
    """게시 중인 공지 가운데 가장 최근 1건 — 없으면 data null (화면은 팝업을 띄우지 않음).
    관리자 화면 없이 hdp.com_ntc 한 행으로 관리 · '오늘 하루 창 띄우지 않기'는 화면이 noticeId 로 브라우저에 저장"""
    if not conn.execute("SELECT to_regclass('hdp.com_ntc') IS NOT NULL ok").fetchone()["ok"]:
        return ok(request, None)
    r = conn.execute("""SELECT ntc_sn, ntc_ttl, ntc_cn, pstg_bgng_dt, pstg_end_dt FROM hdp.com_ntc
                        WHERE use_yn = 'Y' AND (pstg_bgng_dt IS NULL OR pstg_bgng_dt <= now()) AND (pstg_end_dt IS NULL OR pstg_end_dt > now())
                        ORDER BY coalesce(pstg_bgng_dt, reg_dt) DESC, ntc_sn DESC LIMIT 1""").fetchone()
    if not r:
        return ok(request, None)
    iso = lambda t: t.isoformat(timespec="seconds") if t else None  # noqa: E731
    return ok(request, {"noticeId": r["ntc_sn"], "title": r["ntc_ttl"], "content": r["ntc_cn"],
                        "startAt": iso(r["pstg_bgng_dt"]), "endAt": iso(r["pstg_end_dt"])})

"""운영 공통 (11/24 운영 구조) — 로그 · 요청 기록 · 기능 스위치 · 헬스체크

기능 스위치: 주소 앞부분으로 기능을 정하고, 꺼진 기능은 503 + "준비 중" 으로 답함 (화면은 버튼을 보이되 눌리지 않게)
로그: 운영(LOG_JSON=1)은 한 줄 JSON (journald → Log & Crash Search), 개발은 사람이 읽는 한 줄
"""
import json
import logging
import sys
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from backend.core import config, db

# 주소 앞부분 → 기능 (위에서부터 먼저 맞는 것). 목록에 없는 /api 는 proto 로 봄
FEATURE_ROUTES = [
    ("/api/v1/", "search"),
    ("/api/web/", "search"),                        # 우리 웹(프로토타입) 화면용 — /api/v1 은 API 정의서 모양 (12/3)
    ("/api/v2/datasets/", "search_detail_extra"),   # 상세 화면 부가 기능: 논문 더 보기 · 신청 클릭 기록 (아래에서 다시 나눔)
    ("/api/v2/dcat/", "search"),                    # 상세 화면 '메타데이터 내려받기'
    ("/api/v2/code-sets/", "search"),               # 상세 화면 코드표 보기
    ("/api/v2/ask", "ai_search"),
    ("/api/ai/status", "ai_search"),
    ("/api/v2/papers", "research"),
    ("/api/v2/researchers", "research"),
    ("/api/v2/elements", "element"),
    ("/api/cohort", "cohort"), ("/api/concepts", "cohort"),
    ("/api/research", "apply"),
    ("/api/agent", "agent"),
    ("/api/admin", "admin"), ("/api/ops", "admin"),
    ("/api/v2/", "proto"), ("/api/stats", "proto"),
]
OPEN_PATHS = ("/healthz", "/readyz")


def feature_of(path: str, method: str = "GET"):
    if not path.startswith("/api/"):
        return None
    for pre, f in FEATURE_ROUTES:
        if path.startswith(pre):
            if f == "search_detail_extra":   # /api/v2/datasets/{id}/papers · /apply-click 만 상세 부가 기능, 나머지 v2 목록·상세는 proto
                tail = path[len(pre):]
                return "search" if tail.endswith("/papers") or tail.endswith("/apply-click") else "proto"
            return f
    return "proto"


class JsonFormatter(logging.Formatter):
    def format(self, r):
        d = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(r.created)), "level": r.levelname, "logger": r.name, "msg": r.getMessage()}
        d.update(getattr(r, "extra", {}) or {})
        if r.exc_info:
            d["exc"] = self.formatException(r.exc_info)
        return json.dumps(d, ensure_ascii=False)


def setup_logging():
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(JsonFormatter() if config.LOG_JSON else logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [h]
    root.setLevel(logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)      # 바깥 호출 주소를 한 줄씩 남기지 않음


log = logging.getLogger("hdp.access")


def install(app: FastAPI):
    """앱에 운영 공통 기능을 붙인다 (app.py 맨 앞에서 한 번)"""
    setup_logging()

    @app.middleware("http")
    async def gate_and_log(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        t0 = time.perf_counter()
        f = feature_of(request.url.path, request.method)
        if b"%00" in request.scope.get("query_string", b"") or "\x00" in request.url.path:   # 빈 문자는 DB 오류(500)가 되기 전에
            resp = JSONResponse(status_code=400, content={"detail": "사용할 수 없는 문자가 들어 있습니다"})
        elif f and not config.feature_on(f):
            resp = JSONResponse(status_code=503, content={"detail": "준비 중인 기능입니다", "feature": f})
        else:
            try:
                resp = await call_next(request)
            except Exception:  # noqa: BLE001
                logging.getLogger("hdp.error").exception("처리 중 오류 %s %s", request.method, request.url.path,
                                                          extra={"extra": {"rid": rid}})
                resp = JSONResponse(status_code=500, content={"detail": "일시적인 오류가 발생했습니다. 잠시 후 다시 시도해 주세요", "request_id": rid})
        ms = round((time.perf_counter() - t0) * 1000, 1)
        resp.headers["X-Request-ID"] = rid
        if request.url.path not in OPEN_PATHS:
            log.info("%s %s %s %sms", request.method, request.url.path, resp.status_code, ms,
                     extra={"extra": {"rid": rid, "method": request.method, "path": request.url.path, "status": resp.status_code,
                                      "ms": ms, "feature": f, "client": request.headers.get("x-forwarded-for") or (request.client.host if request.client else None)}})
        return resp

    @app.get("/healthz", include_in_schema=False)
    def healthz():
        """살아 있음 (부하분산기 확인용 — DB 안 봄)"""
        return {"status": "ok", "env": config.APP_ENV}

    @app.get("/readyz", include_in_schema=False)
    def readyz():
        """요청 받을 준비 됨 — 주 DB·대기 DB 연결 확인. 하나라도 안 되면 503"""
        r = db.ping()
        ok = all(v == "ok" for v in r.values())
        return JSONResponse(status_code=200 if ok else 503, content={"status": "ok" if ok else "fail", "db": r,
                                                                     "features": sorted(config.FEATURES)})

    @app.on_event("shutdown")
    def _close():
        db.close_all()

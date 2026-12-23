"""보건의료데이터 중개포털 — 웹 서버 시작점 (FastAPI)

실행(개발):  python -m uvicorn backend.main:app --port 8100 --reload      (scripts/dev/run_portal.bat)
실행(운영):  gunicorn -c deploy/gunicorn.conf.py backend.main:app         (deploy/systemd/hdp-api.service)
API 문서(개발만): http://127.0.0.1:8100/docs

1차 오픈(P1) API  : backend/api/  — v1.py(API 5종) · ask.py(대화형 AI) · detail_extra.py(상세 화면 부가)
2·3차 API(꺼 둠)  : prototype/backend/ — 기능 스위치(FEATURES)가 꺼져 있으면 503 '준비 중' (backend/core/ops.py)
"""
import logging
from datetime import datetime
from pathlib import Path

import psycopg
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg.rows import dict_row

from backend.core import config, ops
from backend.core.db import db  # noqa: F401  (예전 경로 호환: from backend.main import db)

# 운영(APP_ENV=prod): API 문서(/docs) 끔 · CORS 끔(화면과 API를 Nginx가 같은 주소로 제공) — 11/24 운영 구조
app = FastAPI(title="보건의료데이터 중개포털 API", version="0.5.0",
              docs_url=None if config.IS_PROD else "/docs", redoc_url=None, openapi_url=None if config.IS_PROD else "/openapi.json")
ops.install(app)   # 로그 · 요청 기록 · 기능 스위치(꺼진 기능은 503 '준비 중') · /healthz · /readyz
if not config.IS_PROD:
    # 개발: React 개발서버(5173)에서 직접 호출하는 경우 대비 (기본은 Vite 프록시를 쓰므로 필요 없음)
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                       allow_methods=["*"], allow_headers=["*"])
FRONT_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"

if not (FRONT_DIST / "index.html").exists() and not config.IS_PROD:
    @app.get("/", include_in_schema=False)
    def index():
        return {"message": "중개포털 API 서버입니다. 화면은 http://127.0.0.1:5173 (frontend: npm run dev)", "docs": "/docs"}


@app.exception_handler(psycopg.errors.UndefinedTable)
@app.exception_handler(psycopg.errors.UndefinedColumn)
def missing_table(request: Request, exc):
    hint = "DB 구조가 최신이 아닙니다. python -m batch.db_migrate up 을 실행한 뒤 서버를 다시 켜세요."
    logging.getLogger("hdp.error").error("DB 구조 오류: %s", str(exc).splitlines()[0])
    return JSONResponse(status_code=503, content={"detail": "일시적인 오류가 발생했습니다" if config.IS_PROD else hint})


# ---------------------------------------------------------------- 1차 오픈(P1)
from backend.api.v1 import router as v1_router  # noqa: E402
from backend.api.ask import router as ask_router  # noqa: E402
from backend.api.detail_extra import router as detail_extra_router  # noqa: E402
from backend.api import spec_v1  # noqa: E402

app.include_router(v1_router)              # 우리 웹 화면용 검색 API (/api/web — 12/3 경로 변경)
app.include_router(spec_v1.router)         # API 정의서(KHIS_META-SD-22 v0.6) 모양 /api/v1 — DKI 화면용 (12/3)
spec_v1.install(app)
app.include_router(ask_router)             # 대화형 AI 검색 · AI 상태
app.include_router(detail_extra_router)    # 상세 화면 부가: 메타데이터 내려받기 · 코드표 · 논문 더 보기 · 신청 클릭 기록

# ---------------------------------------------------------------- 2·3차 (꺼 둠 — 기능 스위치로 503)
from prototype.backend import admin_ai_routes, meta_routes, paper_routes, proto_routes, research_routes  # noqa: E402

for r in (proto_routes.router, research_routes.router, research_routes.admin, admin_ai_routes.router,
          meta_routes.router, meta_routes.admin, paper_routes.router, paper_routes.admin):
    app.include_router(r)

# ---------------------------------------------------------------- 빌드된 React 화면 제공 (있을 때만)
# 반드시 모든 API 라우트 뒤에 둔다 ("/"에 마운트하므로 앞에 두면 API를 가로챔)
if (FRONT_DIST / "index.html").exists():
    app.mount("/", StaticFiles(directory=FRONT_DIST, html=True), name="frontend")


# ---------------------------------------------------------------- 야간 배치 (개발 PC에서만 — BATCH_IN_APP=1)
# 운영은 앱 안에서 돌리지 않음 — WAS가 2대라 중복 실행됨. systemd timer 가 batch.nightly 를 한 대에서만 실행 (11/24)
def _nightly_loop():
    import threading
    import time as _t

    def run():
        from backend.services import metadata as M
        while True:
            try:
                at = config.NIGHTLY_REFRESH_AT
                if at and datetime.now().strftime("%H:%M") == at:
                    with psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True) as c:
                        done = c.execute("""SELECT 1 FROM hdp.srch_updt_hstry WHERE updt_rsn_cn='야간 배치'
                                            AND bgng_dt::date = current_date""").fetchone()
                        if not done:
                            r = M.refresh_search(c, None, "야간 배치", "야간 배치")
                            print(f"[야간 배치] 검색 문서 갱신: {r['status_cd']} (통과 {r['pass_cnt']}, 실패 {r['fail_cases']})")
            except Exception as e:  # noqa: BLE001 - 배치 실패가 서버를 멈추면 안 됨 (refresh_run 에 '실패'로 남음)
                print(f"[야간 배치] 오류: {e}")
            _t.sleep(30)
    threading.Thread(target=run, name="nightly-search-refresh", daemon=True).start()


@app.on_event("startup")
def _start_nightly():
    # 운영은 앱 안에서 돌리지 않음 — WAS가 2대라 중복 실행됨. systemd timer 가 batch.nightly 를 한 대에서만 실행 (11/24)
    if config.BATCH_IN_APP and config.NIGHTLY_REFRESH_AT:
        _nightly_loop()

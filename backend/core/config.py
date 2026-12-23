"""공통 설정: 프로젝트 루트의 .env 파일을 읽어 환경변수로 사용한다 (외부 라이브러리 없이)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # backend/core/config.py → 프로젝트 루트


def _load_env():
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


_load_env()

# ===== 실행 환경 (11/24 운영 구조) =====
# dev : 개발 PC (자동 재시작 · API 문서 · CORS · 앱 안 야간 배치 · 모든 기능)
# prod: 운영 서버 (gunicorn · 문서 끔 · 배치는 systemd timer · FEATURES 로 켠 기능만)
APP_ENV = os.getenv("APP_ENV", "dev").strip().lower()
IS_PROD = APP_ENV == "prod"

# 기능 스위치 — 쉼표로 켤 기능을 적음. all = 전부. 운영 기본값은 1차 오픈 범위(검색: 메인·결과·상세 + 대화형 AI 검색)만
#   search    : 검색 API v1 5종 + 메인·검색 결과·상세 화면 (1차 오픈)
#   ai_search : 대화형 AI 검색 (/api/v2/ask)        research : 연구정보(논문·연구자)
#   element   : 항목 검색                           cohort   : 코호트 탐색(병원 Agent 집계)
#   apply     : 연구설계·활용 신청·문서 작성          datamap  : 데이터 맵     about : 포털 소개
#   proto     : 프로토타입 화면용 /api/v2 목록·상세·현황   agent : 병원 Agent 연계   admin : 관리자 화면(로그인 붙기 전에는 운영에서 끔)
ALL_FEATURES = ("search", "ai_search", "research", "element", "cohort", "apply", "datamap", "about", "proto", "agent", "admin")
_feat = os.getenv("FEATURES", "search,ai_search" if IS_PROD else "all").replace(" ", "")   # 12/7: 1차 오픈에 대화형 AI 검색 포함
FEATURES = set(ALL_FEATURES) if _feat in ("all", "*") else {f for f in _feat.split(",") if f}
FEATURES.add("search")   # 검색은 끌 수 없음


def feature_on(name: str) -> bool:
    return name in FEATURES


BATCH_IN_APP = os.getenv("BATCH_IN_APP", "0" if IS_PROD else "1") == "1"   # 운영은 systemd timer(batch.nightly)로만
LOG_JSON = os.getenv("LOG_JSON", "1" if IS_PROD else "0") == "1"
DB_POOL_MIN = int(os.getenv("DB_POOL_MIN", "2"))
DB_POOL_MAX = int(os.getenv("DB_POOL_MAX", "10"))

PGHOST = os.getenv("PGHOST", "localhost")
PGPORT = int(os.getenv("PGPORT", "5432"))
PGUSER = os.getenv("PGUSER", "postgres")
PGPASSWORD = os.getenv("PGPASSWORD", "")

PORTAL_DB = os.getenv("PORTAL_DB", "hdp_portal")
PORTAL_SCHEMA = os.getenv("PORTAL_SCHEMA", "public")   # v0.3: 테이블은 cmm·meta·srch·rsch·aply·ai 스키마 이름과 함께 씀 (옛 hdp 스키마 없음)
PORTAL_URL = os.getenv("PORTAL_URL", "http://127.0.0.1:8100")
OPEN_DATE = os.getenv("PORTAL_OPEN_DATE", "2026-12-30")   # 1차 오픈일 — 이날 이후 새로 등록된 데이터셋만 '신규' 배지 (처음 적재분 제외, 12/3)

# 의료기관 Agent: 설정 파일에 두지 않음 — 진짜 병원이 붙을 때 cmm.agent 에 등록 (인증키는 해시로만 보관)
#   방법 · API 약속은 docs/가상병원_제거_기록_261127.md (11/27 가상병원 3곳과 시연용 Agent 제거)


def dsn(dbname: str, search_path: str = None) -> str:
    from psycopg.conninfo import make_conninfo  # 빈 비밀번호/특수문자도 안전하게 처리
    extra = {"options": f"-c search_path={search_path}"} if search_path else {}
    return make_conninfo(host=PGHOST, port=PGPORT, user=PGUSER,
                         password=PGPASSWORD or None, dbname=dbname, **extra)


def portal_dsn() -> str:
    """포털 DB 접속: hdp 스키마 우선, 확장(pg_trgm, vector)은 public에 있으므로 함께 지정"""
    return dsn(PORTAL_DB, search_path=f"{PORTAL_SCHEMA},public")


# 대기 DB(읽기 전용) — 검색 조회는 여기로 (A4 설명서 4쪽). 비워 두면 주 DB를 그대로 씀
PGHOST_READ = os.getenv("PGHOST_READ", "").strip()
PGPORT_READ = int(os.getenv("PGPORT_READ", str(PGPORT)))


def portal_read_dsn() -> str:
    if not PGHOST_READ:
        return portal_dsn()
    from psycopg.conninfo import make_conninfo
    return make_conninfo(host=PGHOST_READ, port=PGPORT_READ, user=os.getenv("PGUSER_READ", PGUSER),
                         password=os.getenv("PGPASSWORD_READ", PGPASSWORD) or None, dbname=PORTAL_DB,
                         options=f"-c search_path={PORTAL_SCHEMA},public")


# ===== AI 설정 (.env) =====
# 어떤 모델을 어떤 순서로 쓸지는 코드가 아니라 DB(AI 모델 관리 화면)에서 정한다. 여기에는 키만 둔다.
NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "").strip()                      # build.nvidia.com (주력)
GEMINI_API_KEY = (os.getenv("GEMINI_API_KEY", "") or os.getenv("LLM_API_KEY", "")).strip()  # Google AI Studio (예비)
AI_TIMEOUT = float(os.getenv("AI_TIMEOUT", "120"))                             # 호출 1건 최대 대기(초)
SEARCH_AI_TIMEOUT = float(os.getenv("SEARCH_AI_TIMEOUT", "6"))                 # 검색 화면이 기다리는 AI(검색어 임베딩 · 영어 번역) 최대 대기(초)
CHAT_LIMIT_MIN = int(os.getenv("CHAT_LIMIT_MIN", "30"))                       # 대화형 AI 횟수 제한 — 접속 주소(IP)별 1분, 0 = 제한 없음
CHAT_LIMIT_DAY = int(os.getenv("CHAT_LIMIT_DAY", "1000"))                     #   〃 하루

# ===== 검색 문서 야간 배치 (DB 설계 v0.2 · 안전 갱신) =====
# 매일 이 시각(HH:MM, 서버 시간)에 검색 문서를 전체 다시 만들고 검색 시험을 돌린다. 시험이 막으면 반영하지 않고 '처리할 일'에 보류로 뜸.
# 끄려면 NIGHTLY_REFRESH_AT= (빈 값)
NIGHTLY_REFRESH_AT = os.getenv("NIGHTLY_REFRESH_AT", "03:00").strip()


def v03_installed() -> bool:
    """포털 DB가 이미 DB 설계 v0.3(com·mtdt·srch·rsch·aply·ai — 12/7 V0011 표준 이름)으로 전환됐는지.
    옛 설치·보강 스크립트(setup_db --reset · upgrade · setup_ai · setup_meta)는 v0.2용이라 v0.3 DB에서는 실행을 막는다."""
    import psycopg
    try:
        with psycopg.connect(dsn(PORTAL_DB), connect_timeout=5) as c:
            return bool(c.execute("SELECT to_regclass('hdp.com_agt') IS NOT NULL AND to_regclass('hdp.aply_doc') IS NOT NULL").fetchone()[0])
    except Exception:  # noqa: BLE001 - DB가 없으면 v0.3 아님
        return False


V03_STOP = ("[중지] 이 DB는 이미 v0.3 으로 전환되었습니다. 이 스크립트는 v0.2 용이라 실행하지 않습니다.\n"
            "       상태 확인: python -m tools.v03_migrate --check  /  되돌리기(옛 스키마 보관 중일 때): --rollback")

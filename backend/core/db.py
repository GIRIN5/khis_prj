"""DB 연결 (11/24 운영 구조) — 커넥션 풀 + 주 DB(쓰기)/대기 DB(읽기) 분리

  write_db / read_db : FastAPI Depends 용 (요청마다 풀에서 빌려 쓰고 돌려줌, autocommit)
  write_conn()       : with 문 (읽기 화면에서 이용 기록·조회수만 주 DB에 쓸 때)
psycopg_pool 이 없으면 요청마다 새로 연결(개발 PC 호환)
"""
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from backend.core import config

try:
    from psycopg_pool import ConnectionPool
except ImportError:  # pragma: no cover - 개발 PC에 아직 설치 안 됐을 때
    ConnectionPool = None

_POOLS = {}


def _configure(conn):
    conn.autocommit = True
    conn.row_factory = dict_row


def _pool(kind):
    if ConnectionPool is None:
        return None
    if kind not in _POOLS:
        dsn = config.portal_read_dsn() if kind == "read" else config.portal_dsn()
        _POOLS[kind] = ConnectionPool(dsn, min_size=config.DB_POOL_MIN, max_size=config.DB_POOL_MAX,
                                      configure=_configure, name=f"hdp-{kind}", open=True, timeout=10)
    return _POOLS[kind]


@contextmanager
def _conn(kind):
    p = _pool(kind)
    if p is None:
        dsn = config.portal_read_dsn() if kind == "read" else config.portal_dsn()
        with psycopg.connect(dsn, row_factory=dict_row, autocommit=True) as c:
            yield c
        return
    with p.connection() as c:
        yield c


def write_db():
    with _conn("write") as c:
        yield c


def read_db():
    with _conn("read") as c:
        yield c


write_conn = lambda: _conn("write")   # noqa: E731
read_conn = lambda: _conn("read")     # noqa: E731


def ping():
    """준비 상태 점검용 — 주 DB·대기 DB 각각 SELECT 1"""
    out = {}
    for kind in ("write", "read"):
        try:
            with _conn(kind) as c:
                c.execute("SELECT 1")
            out[kind] = "ok"
        except Exception as e:  # noqa: BLE001
            out[kind] = f"error: {str(e)[:120]}"
    return out


def close_all():
    for p in _POOLS.values():
        p.close()
    _POOLS.clear()


def db():
    """FastAPI 의존성 — 주 DB 연결 (요청 하나 동안)"""
    yield from write_db()

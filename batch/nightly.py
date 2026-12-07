"""운영 배치 (11/24 운영 구조) — systemd timer 가 한 대에서만 실행 (WAS 2대 중복 방지)

실행:  python -m batch.nightly nightly-refresh      검색 문서 전체 갱신 + 검색 시험 (실패하면 반영 안 하고 보류 알림)
       python -m batch.nightly nightly-refresh --force-today   오늘 이미 돌았어도 다시
종료 코드: 0 반영 / 2 보류(시험 실패) / 1 오류 — systemd 가 실패로 표시하고 관제 경보로 이어짐
같은 날 두 번 돌지 않게 refresh_run 기록을 확인하고, 두 서버가 동시에 시작해도 DB 잠금(pg_advisory_lock)으로 한 번만 실행
"""
import logging
import sys

import psycopg
from psycopg.rows import dict_row

from backend.core import config
from backend.core.ops import setup_logging

LOCK_KEY = 2026112401


def nightly_refresh(force=False):
    from backend.services import metadata as M
    log = logging.getLogger("hdp.batch")
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True) as c:
        if not c.execute("SELECT pg_try_advisory_lock(%s) ok", (LOCK_KEY,)).fetchone()["ok"]:
            log.info("다른 서버에서 이미 실행 중 — 건너뜀"); return 0
        try:
            done = c.execute("""SELECT stts_cd status_cd FROM hdp.srch_updt_hstry WHERE updt_rsn_cn='야간 배치'
                                AND bgng_dt::date = current_date ORDER BY updt_sn DESC LIMIT 1""").fetchone()
            if done and not force:
                log.info("오늘 이미 실행함 (%s) — 건너뜀", done["status_cd"]); return 0
            r = M.refresh_search(c, None, "야간 배치", "야간 배치")
            log.info("검색 문서 갱신: %s (통과 %s, 실패 %s)", r["status_cd"], r["pass_cnt"], r["fail_cases"],
                     extra={"extra": {"status": r["status_cd"], "pass": r["pass_cnt"], "fail": r["fail_cases"]}})
            return {"반영": 0, "보류": 2}.get(r["status_cd"], 1)
        finally:
            c.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))


def main():
    setup_logging()
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        if cmd == "nightly-refresh":
            return nightly_refresh("--force-today" in sys.argv)
        print(__doc__)
        return 1
    except Exception:  # noqa: BLE001
        logging.getLogger("hdp.batch").exception("배치 오류")
        return 1


if __name__ == "__main__":
    sys.exit(main())

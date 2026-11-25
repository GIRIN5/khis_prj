"""개발 PC 서버 켜기 전 점검 (start_all.bat 이 먼저 실행)
종료코드: 0 = 정상, 1 = DB 접속 실패 또는 DB 구조가 최신이 아님(python -m batch.db_migrate status 로 확인)
"""
import sys

import psycopg

from backend.core import config


def main():
    try:
        conn = psycopg.connect(config.portal_dsn(), connect_timeout=5)
    except Exception as e:  # noqa: BLE001
        print(f"[점검] DB 접속 실패: {str(e).splitlines()[0]}")
        print("       PostgreSQL 이 켜져 있는지, .env 의 PGHOST/PGPORT/PGUSER/PGPASSWORD 를 확인하세요.")
        return 1
    with conn:
        ok = conn.execute("SELECT to_regclass('meta.offering') IS NOT NULL AND to_regclass('srch.search_doc') IS NOT NULL").fetchone()[0]
        if not ok:
            print("[점검] DB 구조가 없습니다. 빈 DB라면: python -m batch.db_migrate up")
            return 1
        n = conn.execute("SELECT count(*) FROM meta.offering WHERE status_cd='게시'").fetchone()[0]
        ext = {r[0] for r in conn.execute("SELECT nspname FROM pg_namespace WHERE nspname IN ('pmd','kci')")}
    print(f"[점검] DB 정상 — 게시 데이터 {n}건")
    print("[점검] 논문 DB: " + (" · ".join(sorted(ext)) or "없음 (batch.papers 로 적재)"))
    print("[점검] AI 키: " + ", ".join(k for k, v in (("NVIDIA", config.NVIDIA_API_KEY), ("Gemini", config.GEMINI_API_KEY)) if v) or "[점검] ! AI 키 없음 — 대화형 AI는 'AI 연결 실패'로 표시")
    return 0


if __name__ == "__main__":
    sys.exit(main())

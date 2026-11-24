"""start_all.bat 이 서버를 켜기 전에 실행하는 점검.
종료코드: 0 = 정상, 1 = DB 접속 실패, 2 = DB 구조가 아주 옛날 것(재설치 필요),
          3 = 기본 구조는 있으나 2026-11-06 개편 보강 필요 (데이터 유지한 채 setup.upgrade 실행)
"""
import sys

import psycopg

from common import config


def main():
    try:
        conn = psycopg.connect(config.portal_dsn(), connect_timeout=5)
    except Exception as e:  # noqa: BLE001
        print(f"[점검] DB 접속 실패: {str(e).splitlines()[0]}")
        print("       PostgreSQL 이 켜져 있는지, .env 의 PGHOST/PGPORT/PGUSER/PGPASSWORD 를 확인하세요.")
        print("       처음 설치라면 setup.bat 을 먼저 실행하세요.")
        return 1
    with conn:
        # ---- DB 설계 v0.3 (11/18 전환 후) — 옛 보강·재설치로 넘어가지 않게 가장 먼저 판정
        v03 = conn.execute("SELECT to_regclass('cmm.agent') IS NOT NULL AND to_regclass('aply.application_doc') IS NOT NULL").fetchone()[0]
        if v03:
            old = [r[0] for r in conn.execute("SELECT nspname FROM pg_namespace WHERE nspname LIKE 'v02\\_%' ORDER BY 1")]
            ext = {r[0]: r[1] for r in conn.execute("SELECT nspname, 1 FROM pg_namespace WHERE nspname IN ('pmd','kci')")}
            print("[점검] DB 정상 (설계 v0.3: cmm·meta·srch·rsch·aply·ai)")
            if old:
                print(f"[점검] 옛 스키마 보관 중: {', '.join(old)} — 확인이 끝나면 python -m tools.v03_migrate --drop-old")
            print("[점검] PubMed DB 있음 (pmd 스키마)" if "pmd" in ext else "[점검] ! PubMed DB(pmd) 없음 - 논문 검색은 tools/pubmed_bulk.py 적재 후 동작")
            if "kci" in ext:
                print("[점검] KCI DB 있음 (kci 스키마)")
            print("[점검] NVIDIA 키 있음 (주력 AI)" if config.NVIDIA_API_KEY else "[점검] ! NVIDIA_API_KEY 가 .env 에 없습니다")
            return 0
        if conn.execute("SELECT to_regclass('v02_hdp.tb_agent') IS NOT NULL").fetchone()[0]:
            print("[점검] v0.3 전환이 중간 상태입니다 (옛 스키마는 v02_* 로 보관). python -m tools.v03_migrate --check 로 확인하세요.")
            return 1
        if conn.execute("SELECT to_regclass('hdp.tb_agent') IS NOT NULL AND to_regclass('cmm.code_set') IS NOT NULL").fetchone()[0]:
            print("[점검] DB 설계 v0.2 상태입니다. 11/18 전환: python -m tools.v03_backup → python -m tools.v03_migrate → python -m tools.v03_load_papers")
            print("       (자동 보강·재설치는 하지 않습니다)")
            return 1
        ok = conn.execute("""SELECT to_regclass('tb_ai_endpoint') IS NOT NULL AND to_regclass('tb_research_doc') IS NOT NULL
                             AND to_regclass('tb_concept_ancestor') IS NOT NULL
                             AND EXISTS (SELECT 1 FROM information_schema.columns
                                         WHERE table_name='tb_application' AND column_name='request_type')""").fetchone()[0]
        if not ok:
            print("[점검] DB 구조가 이전 버전입니다. 새 화면을 쓰려면 DB를 다시 설치해야 합니다 (PubMed 적재분은 보존).")
            return 2
        fresh = conn.execute("""SELECT to_regclass('meta.offering') IS NOT NULL AND to_regclass('srch.refresh_run') IS NOT NULL
                                AND EXISTS (SELECT 1 FROM information_schema.columns
                                            WHERE table_name='tb_application' AND column_name='meta_dataset_ids')
                                AND EXISTS (SELECT 1 FROM tb_ai_model WHERE model_id='paper-review')
                                AND NOT EXISTS (SELECT 1 FROM tb_kb_document
                                                WHERE source IN ('NTIS','ScienceON','DataON','공공데이터포털'))""").fetchone()[0]
        if fresh:
            fresh = conn.execute("SELECT EXISTS (SELECT 1 FROM meta.offering)").fetchone()[0]
        pmd = conn.execute("SELECT to_regclass('pmd.pm_article') IS NOT NULL").fetchone()[0]
    if not fresh:
        print("[점검] DB 설계 v0.2(11/16) 보강이 필요합니다 (메타데이터 영역을 v0.2 구조로 교체, PubMed·신청 기록 유지).")
        return 3
    print("[점검] DB 정상")
    print("[점검] PubMed DB 있음 (pmd 스키마)" if pmd else "[점검] ! PubMed DB(pmd) 없음 - 논문 검색은 tools/pubmed_bulk.py 적재 후 동작")
    if config.NVIDIA_API_KEY:
        print("[점검] NVIDIA 키 있음 (주력 AI: Nemotron 3.5)")
    else:
        print("[점검] ! NVIDIA_API_KEY 가 .env 에 없습니다 - AI 기능은 예비(Gemini)만 쓰거나 'AI 연결 실패'로 표시됩니다")
    print("[점검] Gemini 키 있음 (예비 AI)" if config.GEMINI_API_KEY else "[점검] ! Gemini 키 없음 (예비 AI 없이 동작)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

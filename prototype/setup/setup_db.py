"""헬스데이터포털 프로토타입 DB 설치 스크립트.

실행:  python -m prototype.setup.setup_db            (최초 설치)
       python -m prototype.setup.setup_db --reset    (4개 DB를 지우고 다시 설치)

하는 일 (v0.2 옛 설치 — v0.3 부터는 db/migrations + 적재 도구. 11/27 가상병원 3곳·합성 데이터 생성은 제거)
 1) 데이터베이스 생성: hdp_portal
 2) 포털 스키마 + 기초데이터(표준어휘, 표준용어)
"""
import argparse
import re
import sys
from datetime import date
from pathlib import Path

import psycopg

from backend.core import config
from prototype.backend import vocab as V
from prototype.backend.vocab import CONCEPTS

HERE = Path(__file__).resolve().parent
END_DATE = date(2024, 12, 31)


def run_sql(conn, sql_text: str):
    """SQL 파일을 문장 단위(;)로 나눠 순서대로 실행"""
    for stmt in re.split(r";\s*(?:\n|$)", sql_text):
        body = "\n".join(l for l in stmt.splitlines() if not l.strip().startswith("--")).strip()
        if body:
            conn.execute(body)


# ---------------------------------------------------------------- DB 생성
def _has_pmd():
    try:
        with psycopg.connect(config.dsn(config.PORTAL_DB), autocommit=True) as c:
            return bool(c.execute("SELECT to_regclass('pmd.pm_article') IS NOT NULL").fetchone()[0])
    except psycopg.Error:
        return False


def create_databases(reset: bool):
    names = [config.PORTAL_DB]
    with psycopg.connect(config.dsn("postgres"), autocommit=True) as conn:
        for db in names:
            exists = conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (db,)).fetchone()
            if exists and reset and db == config.PORTAL_DB and _has_pmd():
                # PubMed 적재분(pmd 스키마, 수십만 건)은 다시 받기 어려우므로 지우지 않고 포털·메타 스키마만 새로 만든다
                with psycopg.connect(config.dsn(db), autocommit=True) as pc:
                    pc.execute(f'DROP SCHEMA IF EXISTS "{config.PORTAL_SCHEMA}" CASCADE')
                    pc.execute("DROP SCHEMA IF EXISTS meta CASCADE")
                print(f"  - {db}: 포털(hdp)·메타데이터(meta) 스키마만 삭제 (PubMed pmd 스키마는 보존)")
                continue
            if exists and reset:
                conn.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()",
                    (db,))
                conn.execute(f'DROP DATABASE "{db}"')
                exists = None
                print(f"  - {db} 삭제")
            if exists:
                print(f"  ! {db} 이미 있음 -> 다시 설치하려면 --reset 옵션 사용")
                return False
            conn.execute(
                f"CREATE DATABASE \"{db}\" TEMPLATE template0 ENCODING 'UTF8' LC_COLLATE 'C' LC_CTYPE 'C'")
            print(f"  + {db} 생성")
    return True


# ---------------------------------------------------------------- 포털
OMOP_TERMS = [
    # (컬럼명, 표준용어명, 도메인, 설명)
    ("person_id", "환자ID(가명키)", "식별키", "CDM 내부 대체키. 원내 환자번호와 연결되지 않음"),
    ("gender_concept_id", "성별", "코드", "OMOP 성별 concept (8507 남, 8532 여)"),
    ("year_of_birth", "출생연도", "연도", "출생 연도"),
    ("month_of_birth", "출생월", "숫자", "출생 월"),
    ("race_concept_id", "인종", "코드", "인종 concept"),
    ("ethnicity_concept_id", "민족", "코드", "민족 concept"),
    ("location_id", "거주지역ID", "식별키", "거주지역 참조키"),
    ("person_source_value", "원내환자번호", "식별자", "병원 원천 환자번호(개인식별정보)"),
    ("gender_source_value", "원천성별값", "문자", "원천 시스템 성별 값"),
    ("observation_period_id", "관찰기간ID", "식별키", "관찰기간 레코드 ID"),
    ("observation_period_start_date", "관찰시작일", "일자", "데이터 관찰 시작일"),
    ("observation_period_end_date", "관찰종료일", "일자", "데이터 관찰 종료일"),
    ("period_type_concept_id", "관찰기간유형", "코드", "관찰기간 출처 유형"),
    ("visit_occurrence_id", "방문ID", "식별키", "방문(내원) 레코드 ID"),
    ("visit_concept_id", "방문유형", "코드", "외래/입원/응급 구분"),
    ("visit_start_date", "방문시작일", "일자", "내원(입원) 시작일"),
    ("visit_end_date", "방문종료일", "일자", "내원(퇴원) 종료일"),
    ("visit_type_concept_id", "방문기록유형", "코드", "방문 기록 출처 유형"),
    ("care_site_id", "진료부서ID", "식별키", "진료과/부서 참조키"),
    ("visit_source_value", "원천방문값", "문자", "원천 시스템 방문 구분 값"),
    ("condition_occurrence_id", "진단ID", "식별키", "진단 레코드 ID"),
    ("condition_concept_id", "진단명(표준)", "코드", "SNOMED 기반 표준 진단 concept"),
    ("condition_start_date", "진단시작일", "일자", "진단(발생) 시작일"),
    ("condition_end_date", "진단종료일", "일자", "진단 종료일"),
    ("condition_type_concept_id", "진단기록유형", "코드", "진단 기록 출처 유형"),
    ("condition_source_value", "원천상병코드(KCD)", "코드", "원천 시스템 상병코드(KCD)"),
    ("measurement_id", "검사ID", "식별키", "검사 레코드 ID"),
    ("measurement_concept_id", "검사항목(표준)", "코드", "LOINC 기반 표준 검사 concept"),
    ("measurement_date", "검사일", "일자", "검사 시행일"),
    ("measurement_type_concept_id", "검사기록유형", "코드", "검사 기록 출처 유형"),
    ("value_as_number", "검사결과값", "수치", "검사 결과 수치"),
    ("unit_concept_id", "단위", "코드", "UCUM 단위 concept"),
    ("range_low", "정상범위하한", "수치", "참고치 하한"),
    ("range_high", "정상범위상한", "수치", "참고치 상한"),
    ("measurement_source_value", "원내검사코드", "코드", "병원 원천 검사코드(기관마다 상이)"),
    ("unit_source_value", "원천단위", "문자", "원천 시스템 단위 값"),
    ("drug_exposure_id", "투약ID", "식별키", "투약 레코드 ID"),
    ("drug_concept_id", "약품(표준)", "코드", "RxNorm 기반 표준 약품 concept"),
    ("drug_exposure_start_date", "투약시작일", "일자", "투약 시작일"),
    ("drug_exposure_end_date", "투약종료일", "일자", "투약 종료일"),
    ("drug_type_concept_id", "투약기록유형", "코드", "투약 기록 출처 유형"),
    ("quantity", "수량", "수치", "처방 수량"),
    ("days_supply", "처방일수", "숫자", "처방 일수"),
    ("drug_source_value", "원내약품코드", "코드", "병원 원천 약품코드"),
    ("procedure_occurrence_id", "처치ID", "식별키", "처치·시술 레코드 ID"),
    ("procedure_concept_id", "처치·시술(표준)", "코드", "표준 처치·시술 concept"),
    ("procedure_date", "처치일", "일자", "처치·시술 시행일"),
    ("procedure_type_concept_id", "처치기록유형", "코드", "처치 기록 출처 유형"),
    ("procedure_source_value", "원내처치코드", "코드", "병원 원천 처치·수술 코드"),
]


def setup_portal():
    with psycopg.connect(config.dsn(config.PORTAL_DB), autocommit=True) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        schema_sql = (HERE / "portal_schema.sql").read_text(encoding="utf-8")
        try:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            print("  + pgvector 사용")
        except psycopg.Error:
            schema_sql = schema_sql.replace("embedding       VECTOR(768),", "")
            print("  ! pgvector 없음 -> embedding 컬럼 없이 진행 (2차 기능만 영향)")
        sch = config.PORTAL_SCHEMA
        conn.execute(f'CREATE SCHEMA IF NOT EXISTS "{sch}"')
        conn.execute(f'SET search_path TO "{sch}", public')
        # DBeaver 등 다른 툴로 접속해도 hdp 스키마가 기본이 되도록
        conn.execute(f'ALTER DATABASE "{config.PORTAL_DB}" SET search_path TO "{sch}", public')
        run_sql(conn, schema_sql)
        print(f"  + 포털 테이블을 '{sch}' 스키마에 생성")

        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO tb_concept VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                [(*c, V.CLASS[c[0]], V.SRC.get(c[0], [])) for c in CONCEPTS])
            cur.executemany("INSERT INTO tb_concept_ancestor VALUES (%s,%s,%s)", V.ancestors())
            cur.executemany(
                "INSERT INTO tb_std_term VALUES (%s,%s,%s,%s,%s,%s)",
                [(f"T{i:03d}", t[1], t[0], t[2], t[3], [t[0]]) for i, t in enumerate(OMOP_TERMS, 1)])
    print("  + 포털 스키마/기초데이터 완료")


def main():
    if config.v03_installed():
        print(config.V03_STOP)
        return 1
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="기존 hdp_* DB를 지우고 다시 설치")
    args = ap.parse_args()

    print(f"[1/2] DB 생성 ({config.PGHOST}:{config.PGPORT}, user={config.PGUSER})")
    try:
        if not create_databases(args.reset):
            sys.exit(1)
    except psycopg.OperationalError as e:
        print("  ! DB 접속 실패. .env 의 PGHOST/PGPORT/PGUSER/PGPASSWORD 를 확인하세요.\n", e)
        sys.exit(1)
    print("[2/2] 포털 DB 설치")
    setup_portal()
    print("[+] AI 영역 설치")
    from prototype.setup.setup_ai import setup_ai
    setup_ai()
    print("[+] 메타데이터 영역 설치 (HealthDCAT-KR · K-CURE 초기 적재)")
    from prototype.setup.setup_meta import main as setup_meta
    setup_meta()
    print("\n완료! 다음 단계: run_portal.bat -> run_frontend.bat -> http://127.0.0.1:5173")


if __name__ == "__main__":
    main()

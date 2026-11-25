"""헬스데이터포털 프로토타입 DB 설치 스크립트.

실행:  python -m prototype.setup.setup_db            (최초 설치)
       python -m prototype.setup.setup_db --reset    (4개 DB를 지우고 다시 설치)

하는 일
 1) 데이터베이스 4개 생성: hdp_portal, hdp_hosp_pnu, hdp_hosp_knu, hdp_hosp_cnu
 2) 포털 스키마 + 기초데이터(기관, Agent 키, 표준어휘, 표준용어)
 3) 병원 3곳: OMOP CDM 테이블 + 합성(가짜) 환자 데이터
"""
import argparse
import random
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from backend.core import config
from prototype.backend import vocab as V
from prototype.backend.vocab import TABLE_KOR, CONCEPTS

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
    names = [config.PORTAL_DB] + [h[1] for h in config.HOSPITALS.values()]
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

        orgs = [(k, v[0], "의료기관", {"PNU": "부산", "KNU": "대구", "CNU": "광주"}[k], "AGENT")
                for k, v in config.HOSPITALS.items()]
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO tb_org VALUES (%s,%s,%s,%s,%s)", orgs)
            cur.executemany("INSERT INTO tb_agent (org_id, api_key) VALUES (%s,%s)",
                            [(k, v[2]) for k, v in config.HOSPITALS.items()])
            cur.executemany(
                "INSERT INTO tb_concept VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                [(*c, V.CLASS[c[0]], V.SRC.get(c[0], [])) for c in CONCEPTS])
            cur.executemany("INSERT INTO tb_concept_ancestor VALUES (%s,%s,%s)", V.ancestors())
            cur.executemany(
                "INSERT INTO tb_std_term VALUES (%s,%s,%s,%s,%s,%s)",
                [(f"T{i:03d}", t[1], t[0], t[2], t[3], [t[0]]) for i, t in enumerate(OMOP_TERMS, 1)])
    print("  + 포털 스키마/기초데이터 완료")


# ---------------------------------------------------------------- 병원 합성데이터
# 임상적으로 그럴듯한 패턴을 흉내 낸 가짜 데이터:
#  - 만성질환은 나이·성별·위험요인(비만→당뇨→콩팥병 등)에 따라 발생
#  - 약은 적응증(질환)에 따라 처방 (1차약 + 일부 2차약)
#  - 급성 사건(심근경색·뇌졸중·심부전·폐렴 …)은 위험요인 진단 '이후'에 발생, 일부 약은 위험을 낮춤
#    (스타틴→심근경색, 항응고제→뇌졸중, SGLT2억제제→심부전)
#  - 급성 사건에는 입원·응급 방문과 시술(PCI·투석·영상 등)이 따라붙음
#  - 품질 오류를 일부러 섞음 (경북대(가상)는 더 많이)
HOSP_PARAM = {
    # 환자수, 데이터 시작연도, 질환 유병 배수, 품질오류 배수
    "PNU": (4000, 2010, 1.0, 1.0),
    "KNU": (3500, 2013, 1.1, 2.5),   # 경북대(가상)는 일부러 품질오류를 더 많이 넣음
    "CNU": (3000, 2015, 0.9, 0.5),
}
K = V.KEY

# 만성질환: (key, 기본확률, 30세 이후 1살당 증가, 남/여 비(또는 'M'/'F'), 위험요인 배수, 상한)
CHRONIC = [
    ("htn", 0.05, 0.008, 1.1, {}, 0.7),
    ("obesity", 0.12, 0.001, 1.2, {}, 0.35),
    ("t2dm", 0.03, 0.0045, 1.15, {"obesity": 2.2, "htn": 1.4}, 0.45),
    ("lipid", 0.08, 0.004, 1.0, {"t2dm": 1.6, "obesity": 1.4}, 0.6),
    ("ckd", 0.008, 0.0015, 1.1, {"t2dm": 3.0, "htn": 2.0}, 0.4),
    ("nafld", 0.08, 0.001, 1.4, {"obesity": 2.5, "t2dm": 1.5}, 0.5),
    ("af", 0.003, 0.0012, 1.3, {"htn": 1.8}, 0.2),
    ("angina", 0.004, 0.0012, 1.4, {"htn": 1.8, "lipid": 1.6, "t2dm": 1.6}, 0.2),
    ("cihd", 0.002, 0.0006, 1.5, {"angina": 4}, 0.2),
    ("hypothy", 0.02, 0.0005, 0.25, {}, 0.1),
    ("hyperthy", 0.008, 0, 0.3, {}, 0.05),
    ("asthma", 0.05, 0, 1.0, {}, 0.1),
    ("copd", 0.004, 0.002, 2.5, {}, 0.25),
    ("gerd", 0.06, 0.001, 1.0, {"obesity": 1.4}, 0.25),
    ("hbv", 0.03, 0, 1.2, {}, 0.05),
    ("cirrhosis", 0.002, 0.0003, 1.8, {"hbv": 8, "nafld": 2}, 0.2),
    ("osteopor", 0.004, 0.003, 0.2, {}, 0.4),
    ("ra", 0.008, 0.0002, 0.35, {}, 0.05),
    ("knee_oa", 0.01, 0.004, 0.6, {"obesity": 1.8}, 0.45),
    ("gout", 0.008, 0.0005, 3.0, {"ckd": 2, "obesity": 1.5}, 0.15),
    ("depression", 0.04, 0, 0.6, {}, 0.12),
    ("dementia", 0.0, 0.0012, 0.8, {"t2dm": 1.5, "htn": 1.3}, 0.3),
    ("parkinson", 0.0, 0.0003, 1.4, {}, 0.05),
    ("pad", 0.001, 0.0006, 1.6, {"t2dm": 2.5}, 0.1),
    ("ca_stomach", 0.002, 0.0004, 2.0, {}, 0.05),
    ("ca_colon", 0.002, 0.0004, 1.4, {"obesity": 1.3}, 0.05),
    ("ca_lung", 0.001, 0.0005, 2.5, {"copd": 3}, 0.05),
    ("ca_breast", 0.004, 0.0002, "F", {"obesity": 1.2}, 0.05),
    ("ca_liver", 0.0005, 0.0002, 3.0, {"hbv": 10, "cirrhosis": 15}, 0.1),
    ("ca_thyroid", 0.005, 0, 0.3, {}, 0.03),
    ("ca_prostate", 0.0, 0.0006, "M", {}, 0.05),
]
# 합병증·세부진단: (key, 원래 질환, 확률)
SUBTYPE = [("dm_neph", "t2dm", 0.15), ("dm_retino", "t2dm", 0.12), ("htn_heart", "htn", 0.05), ("alzheimer", "dementia", 0.5)]
# 급성 사건: (key, 기본확률, 나이 증가, 남/여 비, 위험요인 배수, 약 효과(약 계열 → 배수), 입원 여부)
ACUTE = [
    ("mi", 0.003, 0.0008, 1.6, {"t2dm": 1.8, "htn": 1.6, "lipid": 1.4, "angina": 3, "ckd": 1.5}, {"d_statin": 0.6}, True),
    ("stroke", 0.003, 0.0008, 1.2, {"htn": 2.0, "af": 3.0, "t2dm": 1.5}, {"d_anticoag": 0.5, "d_statin": 0.8}, True),
    ("ich", 0.0005, 0.0002, 1.2, {"htn": 2}, {"d_anticoag": 1.5}, True),
    ("tia", 0.001, 0.0003, 1.0, {"htn": 1.5, "af": 2}, {}, False),
    ("hf", 0.002, 0.0008, 1.2, {"htn": 1.8, "mi": 3, "af": 2, "t2dm": 1.6, "ckd": 1.5}, {"d_sglt2": 0.6}, True),
    ("pneumonia", 0.02, 0.0006, 1.2, {"copd": 3, "asthma": 1.5, "dementia": 2}, {}, True),
    ("sepsis", 0.002, 0.0003, 1.1, {"pneumonia": 4, "t2dm": 1.5, "ckd": 1.5}, {}, True),
    ("aki", 0.003, 0.0004, 1.2, {"ckd": 3, "hf": 2, "sepsis": 4}, {}, True),
    ("dvt", 0.002, 0.0002, 1.0, {"cancer": 3, "knee_oa": 1.5}, {}, False),
    ("pe", 0.0008, 0.0001, 1.0, {"dvt": 6, "cancer": 2}, {}, True),
    ("covid", 0.08, 0, 1.0, {}, {}, False),
]
# 적응증별 처방: 질환 → [(확률, [대안 약 중 1개])]
STATINS = ["atorvastatin", "rosuvastatin", "simvastatin", "pravastatin"]
RX = {
    "t2dm": [(0.85, ["metformin"]), (0.3, ["sitagliptin", "linagliptin"]), (0.22, ["dapagliflozin", "empagliflozin"]),
             (0.18, ["glimepiride", "gliclazide"]), (0.05, ["pioglitazone"]), (0.07, ["semaglutide", "dulaglutide"]),
             (0.12, ["ins_glargine"])],
    "t1dm": [(1.0, ["ins_glargine"]), (0.9, ["ins_aspart"])],
    "htn": [(0.55, ["amlodipine", "nifedipine"]), (0.5, ["losartan", "valsartan", "telmisartan"]),
            (0.12, ["ramipril", "perindopril"]), (0.15, ["hctz"]), (0.1, ["bisoprolol", "carvedilol"])],
    "lipid": [(0.75, STATINS), (0.15, ["ezetimibe"])],
    "angina": [(0.8, ["aspirin"]), (0.6, STATINS), (0.4, ["bisoprolol"])],
    "cihd": [(0.8, ["aspirin"]), (0.6, STATINS)],
    "af": [(0.65, ["warfarin", "apixaban", "rivaroxaban"]), (0.4, ["bisoprolol", "carvedilol"])],
    "asthma": [(0.7, ["budesonide_form"]), (0.6, ["salbutamol"])],
    "copd": [(0.7, ["tiotropium"]), (0.4, ["salbutamol"])],
    "gerd": [(0.7, ["omeprazole", "esomeprazole"])],
    "hypothy": [(0.9, ["levothyroxine"])],
    "gout": [(0.6, ["allopurinol", "febuxostat"])],
    "osteopor": [(0.5, ["alendronate"])],
    "ra": [(0.7, ["methotrexate"]), (0.4, ["prednisolone"])],
    "dementia": [(0.6, ["donepezil"])],
    "parkinson": [(0.8, ["levodopa"])],
    "depression": [(0.6, ["escitalopram"])],
    "hbv": [(0.4, ["entecavir"])],
    "ckd": [(0.3, ["losartan", "valsartan"]), (0.1, ["furosemide"])],
    "pad": [(0.6, ["aspirin", "clopidogrel"])],
    "mi": [(0.9, ["aspirin"]), (0.8, ["clopidogrel", "ticagrelor"]), (0.8, STATINS), (0.5, ["bisoprolol", "carvedilol"])],
    "stroke": [(0.8, ["aspirin", "clopidogrel"]), (0.6, STATINS)],
    "hf": [(0.7, ["furosemide"]), (0.4, ["spironolactone"]), (0.5, ["carvedilol", "bisoprolol"]), (0.25, ["dapagliflozin", "empagliflozin"])],
    "dvt": [(0.9, ["apixaban", "rivaroxaban", "warfarin"])],
    "pe": [(0.9, ["apixaban", "rivaroxaban", "warfarin"])],
}
# 처치·시술: 질환 → [(확률, 처치, 질환 진단일 이후 지연 최대일)]
PX = {
    "mi": [(0.6, "pci", 0), (0.07, "cabg", 30), (0.8, "echo", 7)],
    "angina": [(0.15, "pci", 365)], "hf": [(0.6, "echo", 14)], "af": [(0.5, "echo", 60)],
    "ckd": [(0.06, "hd", 2000), (0.015, "pd", 2000), (0.01, "ktx", 2500)],
    "gerd": [(0.6, "egd", 90)], "ca_stomach": [(1.0, "egd", 0), (0.5, "gastrectomy", 60)], "ca_colon": [(1.0, "colono", 0)],
    "ca_lung": [(1.0, "chest_ct", 0)], "copd": [(0.3, "chest_ct", 365)], "pneumonia": [(0.25, "chest_ct", 2)],
    "stroke": [(0.8, "brain_mri", 1)], "ich": [(0.8, "brain_mri", 1)], "tia": [(0.5, "brain_mri", 7)],
    "dementia": [(0.6, "brain_mri", 90)], "parkinson": [(0.5, "brain_mri", 90)],
    "knee_oa": [(0.12, "tkr", 1500)], "sepsis": [(0.3, "mv", 1)],
}
TYPE_EHR = 32817


def rand_date(rng, start: date, end: date) -> date:
    return start + timedelta(days=rng.randint(0, max(0, (end - start).days)))


def generate_hospital(org: str, n: int, start_year: int, prev: float, err: float, seed: int):
    rng = random.Random(seed)
    start = date(start_year, 1, 1)
    rows = {k: [] for k in ["person", "observation_period", "visit_occurrence", "condition_occurrence",
                            "measurement", "drug_exposure", "procedure_occurrence"]}
    ids = {"visit": 0, "cond": 0, "meas": 0, "drug": 0, "proc": 0}
    lab_code = {mc: {"PNU": f"PL-{l['abbr']}", "KNU": f"{l['abbr']}_K", "CNU": f"LAB{i:04d}"}[org]
                for i, (mc, l) in enumerate(V.LAB.items(), 1)}

    def add_visit(pid, d, kind="O", los=0):
        ids["visit"] += 1
        vc = {"O": 9202, "I": 9201, "E": 9203}[kind]
        end = d + timedelta(days=los)
        if rng.random() < 0.001 * err:          # 오류: 종료일 < 시작일
            end = d - timedelta(days=rng.randint(1, 30))
        rows["visit_occurrence"].append((ids["visit"], pid, vc, d, end, TYPE_EHR, rng.randint(1, 30), kind))
        return ids["visit"]

    for pid in range(1, n + 1):
        yob = int(min(2004, max(1930, rng.gauss(1962, 15))))
        age = 2024 - yob
        male = rng.random() < 0.5
        rows["person"].append((pid, 8507 if male else 8532, yob, rng.randint(1, 12), 0, 0,
                               rng.randint(1, 20), f"{org[0]}{rng.randint(10**7, 10**8 - 1)}", "M" if male else "F"))
        a = max(0, age - 30)
        first = max(start, date(yob + 18, 1, 1)) if yob + 18 > start.year else start
        visits = [(add_visit(pid, d), d) for d in sorted(rand_date(rng, first, END_DATE) for _ in range(rng.randint(2, 25)))]
        has, dx = {}, {}

        def risk(base, slope, sx, deps, cap):
            if sx == "M" and not male or sx == "F" and male:
                return 0
            p = (base + slope * a) * prev
            if isinstance(sx, (int, float)):
                p *= sx ** 0.5 if male else sx ** -0.5
            for dk, mult in deps.items():
                if dk == "cancer":
                    if any(k.startswith("ca_") for k in has):
                        p *= mult
                elif dk in has:
                    p *= mult
            return min(cap, p)

        def diagnose(key, d, vid, n_follow=None):
            has[key] = True
            dx[key] = d
            cid = K[key]
            follow = [v for v in visits if v[1] >= d][: (n_follow if n_follow is not None else rng.randint(1, 6))]
            for vv, dd in [(vid, d)] + [v for v in follow if v[0] != vid]:
                ids["cond"] += 1
                concept, cdate = cid, dd
                if rng.random() < 0.001 * err:      # 오류: 표준코드 매핑 안 됨(0)
                    concept = 0
                if rng.random() < 0.0005 * err:     # 오류: 출생 이전 진단일
                    cdate = date(yob - 1, 6, 1)
                rows["condition_occurrence"].append((ids["cond"], pid, concept, cdate, None, TYPE_EHR, vv, V.KCD[cid]))

        # 1) 만성질환
        for key, base, slope, sx, deps, cap in CHRONIC:
            if rng.random() < risk(base, slope, sx, deps, cap):
                vid, d = visits[rng.randrange(len(visits))]
                anchor = max((dx[k] for k in deps if k in dx), default=None)   # 위험요인 이후에 진단되는 경향
                if anchor and d < anchor and rng.random() < 0.7:
                    later = [v for v in visits if v[1] >= anchor]
                    if later:
                        vid, d = later[rng.randrange(len(later))]
                diagnose(key, d, vid)
        if "t2dm" not in has and rng.random() < 0.004 * prev:
            vid, d = visits[0]
            diagnose("t1dm", d, vid)
        for key, base_key, p in SUBTYPE:
            if base_key in has and rng.random() < p:
                later = [v for v in visits if v[1] >= dx[base_key]]
                vid, d = later[rng.randrange(len(later))]
                diagnose(key, d, vid, n_follow=rng.randint(0, 3))

        # 2) 처방
        on = {}            # 약 계열 key → 첫 처방일

        def prescribe(dkey, d, fills):
            cid = K[dkey]
            for anc, desc, _ in ANC_BY_DESC.get(cid, []):
                on.setdefault(anc, d)
            for _ in range(fills):
                if d > END_DATE:
                    break
                ids["drug"] += 1
                days = rng.choice([30, 60, 90])
                rows["drug_exposure"].append((ids["drug"], pid, cid, d, d + timedelta(days=days - 1), TYPE_EHR,
                                              days, days, None, f"{V.DRUG[cid]}{rng.choice(['', '5', '10', '20'])}"))
                d = d + timedelta(days=days + rng.randint(0, 45))

        def treat(key, acute=False):
            for i, (p, options) in enumerate(RX.get(key, [])):
                if rng.random() < p:
                    delay = 0 if i == 0 or acute else rng.randint(30, 720)
                    prescribe(rng.choice(options), dx[key] + timedelta(days=delay), rng.randint(2, 4) if acute else rng.randint(2, 12))

        for key in list(has):
            treat(key)

        # 3) 급성 사건 (위험요인 진단 이후 발생, 일부 약은 위험 감소)
        for key, base, slope, sx, deps, protect, inpatient in ACUTE:
            p = risk(base, slope, sx, deps, 0.5)
            for drug_class, mult in protect.items():
                if K[drug_class] in on:
                    p *= mult
            if rng.random() >= p:
                continue
            lo = max([dx[k] for k in deps if k in dx] + [visits[0][1]])
            if key == "covid":
                lo, hi = max(lo, date(2020, 3, 1)), date(2023, 6, 30)
                if lo > hi:
                    continue
            else:
                hi = END_DATE
            d = rand_date(rng, lo, hi)
            vid = add_visit(pid, d, "I" if inpatient else rng.choice("EO"), rng.randint(3, 14) if inpatient else 0)
            visits.append((vid, d))
            visits.sort(key=lambda x: x[1])
            diagnose(key, d, vid, n_follow=rng.randint(0, 3))
            treat(key, acute=True)

        # 4) 처치·시술
        for key in list(has):
            for p, pkey, lag in PX.get(key, []):
                if rng.random() < p:
                    d = dx[key] + timedelta(days=rng.randint(0, lag) if lag else 0)
                    if d <= END_DATE:
                        ids["proc"] += 1
                        rows["procedure_occurrence"].append((ids["proc"], pid, K[pkey], d, TYPE_EHR, None, f"{org}-{V.PROC[K[pkey]]}"))
        for p, pkey, cond in [(0.12, "egd", True), (0.08, "colono", age >= 45), (0.06, "cataract", age >= 60), (0.02, "chest_ct", True)]:
            if cond and rng.random() < p:
                vid, d = visits[rng.randrange(len(visits))]
                ids["proc"] += 1
                rows["procedure_occurrence"].append((ids["proc"], pid, K[pkey], d, TYPE_EHR, vid, f"{org}-{V.PROC[K[pkey]]}"))

        # 5) 검사·활력징후 (질환·투약 상태에 따라 값이 달라짐)
        statin = K["d_statin"] in on
        acute_dates = {dx[k] for k in ("mi", "stroke", "hf", "pneumonia", "sepsis", "aki") if k in dx}
        g = rng.gauss

        def val(key, d):
            dm = "t2dm" in has or "t1dm" in has
            if key == "hba1c":
                return g(7.4, 1.1) if dm else g(5.4, 0.35)
            if key == "glu":
                return g(145, 38) if dm else g(95, 11)
            if key == "tchol":
                return g(170, 28) if statin and d >= on[K["d_statin"]] else g(235, 30) if "lipid" in has else g(185, 30)
            if key == "ldl":
                return g(92, 22) if statin and d >= on[K["d_statin"]] else g(155, 28) if "lipid" in has else g(110, 25)
            if key == "hdl":
                return g(52, 12) - (6 if "obesity" in has else 0)
            if key == "tg":
                return g(130, 50) + (50 if dm or "obesity" in has else 0)
            if key == "cr":
                return g(2.2, 0.8) if "ckd" in has else g(1.0 if male else 0.8, 0.17)
            if key == "bun":
                return g(35, 10) if "ckd" in has else g(14, 4)
            if key == "uacr":
                return g(250, 150) if "dm_neph" in has or "ckd" in has else g(12, 8)
            if key in ("ast", "alt"):
                return g(55, 20) if {"nafld", "hbv", "cirrhosis"} & set(has) else g(24, 8)
            if key == "tbil":
                return g(2.2, 0.8) if "cirrhosis" in has else g(0.7, 0.25)
            if key == "alb":
                return g(3.0, 0.4) if "cirrhosis" in has else g(4.3, 0.3)
            if key == "hb":
                return g(10.8, 1.2) if "ckd" in has else g(14.8, 1.1) if male else g(13.2, 1.0)
            if key == "wbc":
                return g(12, 3) if d in acute_dates else g(6.8, 1.8)
            if key == "plt":
                return g(110, 30) if "cirrhosis" in has else g(250, 60)
            if key == "na":
                return g(140, 2.5)
            if key == "k":
                return g(5.0, 0.5) if "ckd" in has else g(4.3, 0.35)
            if key == "crp":
                return g(8, 4) if d in acute_dates else g(0.3, 0.25)
            if key == "ntprobnp":
                return g(1800, 900) if "hf" in has and d >= dx["hf"] else g(60, 40)
            if key == "trop":
                return g(5, 3) if dx.get("mi") == d else g(0.01, 0.008)
            if key == "tsh":
                return g(7, 2.5) if "hypothy" in has else g(0.1, 0.05) if "hyperthy" in has else g(2, 0.8)
            if key == "ua":
                return g(8.8, 1.2) if "gout" in has else g(5.3, 1.2)
            if key == "sbp":
                return g(138, 14) if "htn" in has else g(118, 11)
            if key == "dbp":
                return g(86, 9) if "htn" in has else g(75, 8)
            if key == "bmi":
                return g(30, 2.5) if "obesity" in has else g(23.2, 2.6)
            return None

        dm = "t2dm" in has or "t1dm" in has
        for vid, d in visits:
            panel = []
            if rng.random() < 0.7:
                panel += ["sbp", "dbp"] + (["bmi"] if rng.random() < 0.5 else [])
            if rng.random() < 0.5 or d in acute_dates:
                panel.append("glu")
                if rng.random() < (0.8 if dm else 0.03):
                    panel.append("hba1c")
                if rng.random() < (0.5 if {"lipid", "t2dm", "htn"} & set(has) else 0.15):
                    panel += ["tchol", "ldl", "hdl", "tg"]
                if rng.random() < 0.5:
                    panel += ["cr", "bun"]
                if dm and rng.random() < 0.3:
                    panel.append("uacr")
                if rng.random() < 0.35:
                    panel += ["ast", "alt", "tbil", "alb"]
                if rng.random() < 0.45 or d in acute_dates:
                    panel += ["hb", "wbc", "plt"]
                if rng.random() < 0.3:
                    panel += ["na", "k"]
                if d in acute_dates or rng.random() < 0.08:
                    panel.append("crp")
                if "hf" in has and rng.random() < 0.5:
                    panel.append("ntprobnp")
                if dx.get("mi") == d or rng.random() < 0.01:
                    panel.append("trop")
                if rng.random() < (0.6 if {"hypothy", "hyperthy"} & set(has) else 0.03):
                    panel.append("tsh")
                if rng.random() < (0.6 if "gout" in has else 0.05):
                    panel.append("ua")
            cr_v = None
            for key in panel:
                mc = K[key]
                lab = V.LAB[mc]
                v = val(key, d)
                v = round(max(0.0, v), 3 if key == "trop" else 2 if lab["hi"] < 10 else 1 if lab["hi"] < 100 else 0)
                if key == "cr":
                    cr_v = v
                if rng.random() < 0.005 * err:      # 오류: 결과값 누락
                    v = None
                elif rng.random() < 0.001 * err:    # 오류: 비정상(입력실수) 값
                    v = v * 10
                unit = lab["unit_cid"]
                if rng.random() < 0.003 * err:      # 오류: 단위 누락
                    unit = None
                ids["meas"] += 1
                rows["measurement"].append((ids["meas"], pid, mc, d, TYPE_EHR, v, unit, lab["lo"], lab["hi"], vid,
                                            lab_code[mc], lab["unit"]))
            if cr_v:                                # eGFR 은 크레아티닌으로 계산 (MDRD)
                e = 186 * max(cr_v, 0.3) ** -1.154 * max(age - (2024 - d.year), 18) ** -0.203 * (1 if male else 0.742)
                ids["meas"] += 1
                lab = V.LAB[K["egfr"]]
                rows["measurement"].append((ids["meas"], pid, K["egfr"], d, TYPE_EHR, round(min(e, 150), 1), lab["unit_cid"],
                                            lab["lo"], lab["hi"], vid, lab_code[K["egfr"]], lab["unit"]))

        rows["observation_period"].append((pid, pid, min(v[1] for v in visits), max(v[1] for v in visits), TYPE_EHR))
    return rows


ANC_BY_DESC = {}
for _anc, _desc, _lvl in V.ancestors():
    ANC_BY_DESC.setdefault(_desc, []).append((_anc, _desc, _lvl))


COPY_COLS = {
    "person": "person_id, gender_concept_id, year_of_birth, month_of_birth, race_concept_id, ethnicity_concept_id, location_id, person_source_value, gender_source_value",
    "observation_period": "observation_period_id, person_id, observation_period_start_date, observation_period_end_date, period_type_concept_id",
    "visit_occurrence": "visit_occurrence_id, person_id, visit_concept_id, visit_start_date, visit_end_date, visit_type_concept_id, care_site_id, visit_source_value",
    "condition_occurrence": "condition_occurrence_id, person_id, condition_concept_id, condition_start_date, condition_end_date, condition_type_concept_id, visit_occurrence_id, condition_source_value",
    "measurement": "measurement_id, person_id, measurement_concept_id, measurement_date, measurement_type_concept_id, value_as_number, unit_concept_id, range_low, range_high, visit_occurrence_id, measurement_source_value, unit_source_value",
    "drug_exposure": "drug_exposure_id, person_id, drug_concept_id, drug_exposure_start_date, drug_exposure_end_date, drug_type_concept_id, quantity, days_supply, visit_occurrence_id, drug_source_value",
    "procedure_occurrence": "procedure_occurrence_id, person_id, procedure_concept_id, procedure_date, procedure_type_concept_id, visit_occurrence_id, procedure_source_value",
}


def setup_hospital(org: str, seed: int):
    org_nm, db, _ = config.HOSPITALS[org]
    n, start_year, prev, err = HOSP_PARAM[org]
    with psycopg.connect(config.dsn(db)) as conn:
        run_sql(conn, (HERE / "hospital_schema.sql").read_text(encoding="utf-8"))
        conn.execute(
            "INSERT INTO cdm.cdm_source VALUES (%s,%s,%s,%s,%s,%s,'v5.4','v5.0 subset')",
            (f"{org_nm} OMOP CDM", org, org_nm,
             f"{org_nm}의 전자의무기록(EHR)을 OMOP CDM으로 변환한 연구용 데이터베이스 (합성데이터)",
             END_DATE, date(2025, 3, 1)))
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO cdm.concept VALUES (%s,%s,%s,%s,%s,%s,%s,'1970-01-01','2099-12-31',NULL)",
                [(c[0], c[1], c[3], c[4], V.CLASS[c[0]], "C" if V.CLASS[c[0]] == "계열" else "S", c[5]) for c in CONCEPTS])
            rows = generate_hospital(org, n, start_year, prev, err, seed)
            for tbl, data in rows.items():
                with cur.copy(f"COPY cdm.{tbl} ({COPY_COLS[tbl]}) FROM STDIN") as cp:
                    for r in data:
                        cp.write_row(r)
            conn.execute("ANALYZE")
        summary = ", ".join(f"{k} {len(v):,}" for k, v in rows.items())
        print(f"  + {db}: {summary}")


def main():
    if config.v03_installed():
        print(config.V03_STOP)
        return 1
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="기존 hdp_* DB를 지우고 다시 설치")
    args = ap.parse_args()

    print(f"[1/3] DB 생성 ({config.PGHOST}:{config.PGPORT}, user={config.PGUSER})")
    try:
        if not create_databases(args.reset):
            sys.exit(1)
    except psycopg.OperationalError as e:
        print("  ! DB 접속 실패. .env 의 PGHOST/PGPORT/PGUSER/PGPASSWORD 를 확인하세요.\n", e)
        sys.exit(1)
    print("[2/3] 포털 DB 설치")
    setup_portal()
    print("[3/3] 가상 병원 OMOP CDM 생성 (합성데이터)")
    for i, org in enumerate(config.HOSPITALS, 1):
        setup_hospital(org, seed=1000 + i)
    print("[+] AI 영역 설치")
    from prototype.setup.setup_ai import setup_ai
    setup_ai()
    print("[+] 메타데이터 영역 설치 (HealthDCAT-KR · K-CURE 초기 적재)")
    from prototype.setup.setup_meta import main as setup_meta
    setup_meta()
    print("\n완료! 다음 단계: run_portal.bat -> run_agents.bat -> run_frontend.bat -> http://127.0.0.1:5173")


if __name__ == "__main__":
    main()

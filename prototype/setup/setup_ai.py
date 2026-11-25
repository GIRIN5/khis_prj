"""AI 영역 테이블 설치 + 기초데이터 (기존 포털 DB에 추가 설치, 여러 번 실행해도 안전).

실행:  python -m prototype.setup.setup_ai
 - setup_db.py 로 새로 설치할 때는 자동으로 같이 실행됨
"""
import re
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from backend.core import config

HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------- SFR-006 AI 연결
#  2026-11-06 교체: NVIDIA 무료 엔드포인트의 최신 Nemotron 3.5 계열 (build.nvidia.com 모델 목록 기준)
#   - 실제 응답 속도·한국어 품질은 tools/probe_models.py 로 실측해 관리자 > AI 모델 관리에서 순서를 조정
#  (endpoint_id, provider, 공급자 모델명, kind, key_env, dims, 메모, base_url)
ENDPOINTS = [
    ("nv:nemotron-3.5-super-120b", "nvidia", "nvidia/nemotron-3.5-super-vl-120b-a12b", "chat", "NVIDIA_API_KEY", None,
     "주력. Nemotron 3.5 Super(120B·활성 12B, 2026-10). 텍스트·문서 입력 모두 가능, 무료 엔드포인트", None),
    ("nv:nemotron-3.5-lightning-30b", "nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b", "chat", "NVIDIA_API_KEY", None,
     "예비 1 · 경량 작업 주력. Nemotron 3.5 Lightning(30B·활성 3B), 빠름", None),
    ("gemini:3.8-flash", "gemini", "gemini-3.8-flash", "chat", "GEMINI_API_KEY", None,
     "예비 2 (다른 회사 → 장애 분산). 무료 티어는 입력이 학습에 쓰일 수 있음 - 합성데이터만", None),
    ("nv:gpt-oss-20b", "nvidia", "openai/gpt-oss-20b", "chat", "NVIDIA_API_KEY", None, "예비 3", None),
    ("nv:nemotron-3-super-120b", "nvidia", "nvidia/nemotron-3-super-120b-a12b", "chat", "NVIDIA_API_KEY", None,
     "이전 주력 (2026-10-12 실측 6.0초). 비교용으로만 남김", None),
    ("nv:nemotron-3.5-embed-1b", "nvidia", "nvidia/nemotron-3.5-embed-1b", "embed", "NVIDIA_API_KEY", 2048,
     "검색 임베딩 (2026-10-20 공개, 34개 언어). 바꾸면 전체 재임베딩 필요", None),
    ("nv:nemotron-3-embed-1b", "nvidia", "nvidia/nemotron-3-embed-1b", "embed", "NVIDIA_API_KEY", 2048,
     "이전 임베딩 (비교용)", None),
    ("nv:nemotron-3.5-rerank-8b", "nvidia", "nvidia/nemotron-3.5-rerank-8b", "rerank", "NVIDIA_API_KEY", None,
     "하이브리드 검색 상위 후보 재정렬 (11/03 리랭킹). 실패하면 재정렬 없이 검색",
     "https://ai.api.nvidia.com/v1/retrieval/nvidia/nemotron-3_5-rerank-8b/reranking"),
]
CHAT_CHAIN = ["nv:nemotron-3.5-super-120b", "nv:nemotron-3.5-lightning-30b", "gemini:3.8-flash", "nv:gpt-oss-20b"]
LIGHT_CHAIN = ["nv:nemotron-3.5-lightning-30b", "nv:nemotron-3.5-super-120b", "gemini:3.8-flash"]

# 업무 모델 (model_id, 이름, 하는 일, 적용 영역, 유형, 상태, chain, params, 설명)
MODELS = [
    ("research-design", "연구설계 생성 AI", "연구 의도 → 대상군·비교군·대조군 조건 초안(JSON). 각 군 모수는 코호트 집계로 확인", "SFR-013 비교군·대조군",
     "생성형 LLM", "운영", CHAT_CHAIN, {"temperature": 0.2, "max_tokens": 2500}, "결과는 검증(가드레일) 후 연구자가 확정"),
    ("doc-writer", "신청 문서 작성 AI", "연구계획서·심의신청서 섹션 추천 문구", "SFR-008 · SFR-013 문서 작성",
     "생성형 LLM", "운영", CHAT_CHAIN, {"temperature": 0.4, "max_tokens": 1800},
     "연구자 주도 작성 보조. 저장된 검색 정보(데이터셋·코호트·설계·인용 논문)만 근거로 쓰고 근거를 함께 표시"),
    ("embedding", "검색 임베딩", "데이터셋·문헌 의미검색(하이브리드 검색의 벡터 부분)", "SFR-004 하이브리드 검색",
     "임베딩", "운영", ["nv:nemotron-3.5-embed-1b"], {}, "임베딩은 대체 연결을 쓰지 않음(벡터 호환 불가). 바꾸면 전체 재임베딩"),
    ("rerank", "검색 리랭커", "키워드+의미 검색 상위 후보를 질의와 함께 다시 평가", "SFR-004 하이브리드 검색",
     "리랭커", "운영", ["nv:nemotron-3.5-rerank-8b"], {}, "응답 3초 원칙 - 상위 20건만 재정렬, 실패 시 생략"),
    ("ai-search", "대화형 AI 검색", "시스템이 고른 데이터셋·논문 목록만 근거로 질문에 답함", "SFR-004 대화형 AI 검색",
     "생성형 LLM", "운영", LIGHT_CHAIN, {"temperature": 0.2, "max_tokens": 900}, "근거 목록 밖의 데이터·수치는 쓰지 않도록 지시"),
    ("paper-review", "논문-데이터셋 연결 검수 AI", "초록을 읽고 '이 데이터셋을 분석에 썼는가' 판정(확인/제외/보류)과 근거 구절",
     "SFR-011 PubMed 연계", "생성형 LLM", "운영", CHAT_CHAIN, {"temperature": 0.0, "max_tokens": 700},
     "AI는 판정만, 공개는 관리자 승인 후 (11/03)"),
    ("query-assist", "검색어 변환 AI", "한국어 검색어 → PubMed 영어 검색어", "SFR-004 논문 검색",
     "생성형 LLM", "운영", LIGHT_CHAIN, {"temperature": 0.0, "max_tokens": 200}, "실패하면 원문 검색어로 검색"),
    ("cohort-parse", "자연어 조건 해석 AI", "자연어 대상자 조건 → 표준 개념 조건(JSON)", "SFR-004 · SFR-057 Lv3 검색",
     "생성형 LLM", "운영", CHAT_CHAIN, {"temperature": 0.1, "max_tokens": 1500},
     "결과는 표준 어휘로 검증. 모든 AI 연결 실패 시 규칙 해석기(정규식+동의어사전)로 대체"),
    ("meta-gen", "메타데이터·항목정의서 생성기", "병원 DB 스캔 → 메타데이터·항목정의서 (중개포털에서 HealthDCAT-KR 버전으로 등록)",
     "SFR-056 의료기관 Agent", "규칙기반", "운영", [], {}, "Agent 내장, OMOP 컬럼사전 기반"),
    ("pii-detect", "민감정보 탐지기", "개인정보 의심 컬럼·값 탐지 → 등록·수정 시 즉시 알림 (11/04)", "SFR-047 · SFR-060",
     "규칙기반", "운영", [], {}, "컬럼명·값 패턴"),
    ("form-convert", "서식 변환 AI", "공통 서식 → 기관별 서식 자동 변환", "SFR-050 서식 관리",
     "생성형 LLM", "계획", [], {}, "미구현"),
]
REMOVED_MODELS = ("meta-extract", "topic-recommender")   # 공개정보 수집 정제 / 연구 주제 추천(11/04 제외 확정)
OLD_SOURCES = ("NTIS", "ScienceON", "DataON", "공공데이터포털")

S = lambda key, title, guide, fixed=None: {"key": key, "title": title, "guide": guide, **({"fixed": fixed} if fixed else {})}  # noqa: E731
TEMPLATES = [
    ("RP-PORTAL-v1", "연구계획서 - 중개포털 데이터 활용", "연구계획서", "중개포털", [
        S("title", "연구과제명", "연구 대상·비교·결과가 드러나는 한 문장 (40자 내외, 문장 하나만)"),
        S("background", "연구 배경 및 필요성", "질환 부담, 선행연구 [n] 인용, 국내 다기관 실제 진료 데이터 근거가 필요한 이유"),
        S("objective", "연구 목표", "최종 목표 1개와 세부 목표 2~4개"),
        S("data", "활용 데이터 및 항목", "표의 데이터를 왜 쓰는지, 연구에 필요한 주요 항목(진단·검사·약품), 코호트 탐색 규모", "dataset_table"),
        S("method", "연구 대상 및 방법", "대상자 정의, 기준군(대조군)·비교군 구분 근거, 관찰 시작일·관찰기간, 결과변수 정의", "group_table"),
        S("analysis", "분석 계획", "기술통계, 생존분석·회귀모형, 보정 변수, 성향점수 매칭·민감도 분석"),
        S("expected", "기대 효과 및 활용 방안", "임상·정책적 활용, 후속 연구"),
        S("privacy", "개인정보 보호 및 보안", "가명처리 수준, 분석 장소(안심활용센터·안심존), 반출 범위, 소수 셀 억제"),
        S("schedule", "추진 일정", "단계별 일정 (월 단위, 구체 날짜는 빈칸으로)"),
    ]),
    ("RP-VOUCHER-v1", "연구계획서 - 의료 AI 바우처", "연구계획서", "AI바우처", [
        S("title", "과제명", "개발할 AI 모델과 대상 질환이 드러나는 한 문장"),
        S("background", "개발 배경 및 필요성", "임상 문제, 기존 기술 한계, 선행연구 [n]"),
        S("objective", "개발 목표", "최종 목표(모델·성능)와 단계별 목표"),
        S("data", "학습 데이터 확보 계획", "표의 데이터 활용 방법, 학습에 쓸 항목, 데이터 규모와 분포", "dataset_table"),
        S("labeling", "데이터 가공·라벨링 계획", "가공 절차, 라벨 정의, 전문의 검수·교차검증 방법"),
        S("ai_model", "AI 모델 개발 계획", "모델 구조 후보, 학습/검증/시험 분할(환자 단위), 외부 검증"),
        S("performance", "성능 목표 및 평가 지표", "AUC·민감도·특이도 등 지표와 목표값(숫자는 빈칸)"),
        S("privacy", "개인정보 보호 및 학습 환경", "가명처리, 안심존 학습 환경, 반출 범위"),
        S("schedule", "추진 일정", "데이터 확보→가공→학습→검증 단계별 일정"),
    ]),
    ("RP-TESTBED-v1", "연구계획서 - 의료 AI 실증 테스트베드", "연구계획서", "테스트베드", [
        S("title", "실증 과제명", "실증할 솔루션과 현장이 드러나는 한 문장"),
        S("background", "실증 배경 및 필요성", "현장 문제, 솔루션 근거, 선행연구 [n]"),
        S("objective", "실증 목표", "도입 효과 검증 목표"),
        S("solution", "실증 대상 솔루션", "솔루션 개요, 인허가 현황(모르면 빈칸)"),
        S("site", "실증 기관 및 환경 요구사항", "필요 장비, PACS/EMR 연동, 추론 서버·보안 환경"),
        S("data", "실증 데이터", "표의 데이터를 실증·비교 기준으로 어떻게 쓰는지", "dataset_table"),
        S("protocol", "실증 프로토콜", "절차, 비교 기준(Gold Standard), 기간"),
        S("metrics", "평가 지표", "정확도, 판독 시간 변화, 사용자 만족도 등 (목표값은 빈칸)"),
        S("safety", "환자 안전 및 윤리", "IRB, AI 결과의 참고 사용 원칙, 위해 발생 시 대응"),
        S("schedule", "추진 일정", "설치→실증→평가 단계별 일정"),
    ]),
    ("DRB-COMMON-v1", "데이터심의위원회(DRB) 심의신청서", "심의신청서", "공통", [
        S("title", "연구과제명", "연구 대상·비교·결과가 드러나는 한 문장 (문장 하나만)"),
        S("objective", "연구 목적", "무엇을 밝히려는지와 기대효과"),
        S("background", "연구 배경 및 선행연구", "선행연구를 [n]으로 인용"),
        S("design", "연구 설계", "연구 유형, 자료원, 관찰 시작일(인덱스일)·관찰기간을 포함한 전체 흐름"),
        S("population", "연구 대상 및 선정·제외 기준", "공통 대상 조건과 선정·제외 기준, 그렇게 정한 이유"),
        S("groups", "비교군·대조군 정의 및 비교 논리", "표의 두 군을 이렇게 나눈 이유와 비교 가능성 확보 방안(심의위원이 이해하기 쉽게)", "group_table"),
        S("outcome", "결과변수 및 분석 방법", "결과변수 정의, 통계 방법, 보정 변수, 불균형 보정"),
        S("data_request", "요청 데이터 및 대상 기관", "표의 기관별 규모를 근거로 요청 범위·항목의 최소성 설명", "size_table"),
        S("privacy", "개인정보 보호 및 가명처리 계획", "가명처리 수준, 분석 장소(안심활용센터·안심존), 반출 범위, 소수 셀 억제"),
        S("period", "연구 기간", "데이터 기간과 연구 수행 기간 (모르면 빈칸)"),
    ]),
]



def apply_ai_schema(conn):
    has_vec = bool(conn.execute("SELECT 1 FROM pg_extension WHERE extname='vector'").fetchone())
    sql = (HERE / "ai_schema.sql").read_text(encoding="utf-8").replace("{{VECTOR_TYPE}}",
                                                                       "VECTOR" if has_vec else "REAL[]")
    for stmt in re.split(r";\s*(?:\n|$)", sql):
        body = "\n".join(l for l in stmt.splitlines() if not l.strip().startswith("--")).strip()
        if body:
            conn.execute(body)
    return has_vec


def seed(conn):
    conn.execute("ALTER TABLE tb_ai_endpoint ADD COLUMN IF NOT EXISTS base_url TEXT")
    for (eid, prov, name, kind, key_env, dims, note, base) in ENDPOINTS:
        conn.execute("""INSERT INTO tb_ai_endpoint (endpoint_id, provider, model_name, kind, key_env, dims, note, base_url)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (endpoint_id) DO UPDATE SET model_name=EXCLUDED.model_name,
                        note=EXCLUDED.note, base_url=coalesce(EXCLUDED.base_url, tb_ai_endpoint.base_url)""",
                     (eid, prov, name, kind, key_env, dims, note, base))
    for (mid, nm, purpose, area, mtype, status, chain, params, desc) in MODELS:
        old = conn.execute("SELECT chain FROM tb_ai_model WHERE model_id=%s", (mid,)).fetchone()
        conn.execute("""INSERT INTO tb_ai_model (model_id, model_nm, purpose, area, model_type, status, chain, params, description)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (model_id) DO UPDATE SET model_nm=EXCLUDED.model_nm,
                        purpose=EXCLUDED.purpose, area=EXCLUDED.area, model_type=EXCLUDED.model_type, chain=EXCLUDED.chain,
                        description=EXCLUDED.description, updated_at=now()""",
                     (mid, nm, purpose, area, mtype, status, chain, Jsonb(params), desc))
        if not old:
            conn.execute("INSERT INTO tb_ai_model_hist (model_id, action, after_val, memo) VALUES (%s,'등록',%s,'설치')",
                         (mid, f"{status} · {' → '.join(chain) or '-'}"))
        elif list(old["chain"] or []) != list(chain):
            conn.execute("INSERT INTO tb_ai_model_hist (model_id, action, before_val, after_val, memo) VALUES (%s,'연결변경',%s,%s,%s)",
                         (mid, " → ".join(old["chain"] or []), " → ".join(chain), "Nemotron 3.5 계열로 교체 (2026-11-06)"))
    for mid in REMOVED_MODELS:
        if conn.execute("DELETE FROM tb_ai_model WHERE model_id=%s", (mid,)).rowcount:
            conn.execute("INSERT INTO tb_ai_model_hist (model_id, action, memo) VALUES (%s,'삭제','기능 제외 (11/04 회의)')", (mid,))
    for tid, nm, dtype, apply_to, secs in TEMPLATES:
        conn.execute("""INSERT INTO tb_doc_template (template_id, template_nm, doc_type, apply_to, sections)
                        VALUES (%s,%s,%s,%s,%s) ON CONFLICT (template_id) DO NOTHING""",
                     (tid, nm, dtype, apply_to, Jsonb(secs)))
    ids = [r["doc_id"] for r in conn.execute("SELECT doc_id FROM tb_kb_document WHERE source='예시문서'")]
    if ids:
        conn.execute("DELETE FROM tb_kb_usage WHERE doc_id = ANY(%s)", (ids,))
        conn.execute("DELETE FROM tb_kb_document WHERE doc_id = ANY(%s)", (ids,))
    return len(ids)


def purge_old_sources(conn):
    """ScienceON · NTIS · DataON · 공공데이터포털 에서 받은 자료와 수집 설정을 지움 (2026-11-06 사용 중단)"""
    out = {}
    ids = [r["doc_id"] for r in conn.execute("SELECT doc_id FROM tb_kb_document WHERE source = ANY(%s)", (list(OLD_SOURCES),))]
    if ids:
        conn.execute("DELETE FROM tb_kb_usage WHERE doc_id = ANY(%s)", (ids,))
        conn.execute("UPDATE tb_research_doc SET refs = ARRAY(SELECT x FROM unnest(refs) x WHERE NOT x = ANY(%s))", (ids,))
        out["문서"] = conn.execute("DELETE FROM tb_kb_document WHERE doc_id = ANY(%s)", (ids,)).rowcount
    if conn.execute("SELECT to_regclass('tb_crawl_target') IS NOT NULL ok").fetchone()["ok"]:
        tids = [r["target_id"] for r in conn.execute("SELECT target_id FROM tb_crawl_target WHERE source_type = ANY(%s)", (list(OLD_SOURCES),))]
        out["수집 실행 기록"] = conn.execute("DELETE FROM tb_crawl_job WHERE source = ANY(%s) OR target_id = ANY(%s)",
                                        (list(OLD_SOURCES), tids)).rowcount
        out["수집 대상"] = conn.execute("DELETE FROM tb_crawl_target WHERE target_id = ANY(%s)", (tids,)).rowcount
    conn.execute("UPDATE tb_research_doc SET ext_refs='[]'::jsonb WHERE ext_refs IS NOT NULL AND ext_refs <> '[]'::jsonb")
    # 공공데이터포털에서 데이터 맵(공공)으로 올렸던 데이터셋과 연계 기관
    ds = [r["dataset_id"] for r in conn.execute("""SELECT d.dataset_id FROM tb_dataset d JOIN tb_org o USING (org_id)
                                                   WHERE o.link_method='PORTAL' OR d.dataset_key LIKE 'datagokr:%%'""")]
    if ds:
        conn.execute("UPDATE tb_application SET dataset_ids = ARRAY(SELECT x FROM unnest(dataset_ids) x WHERE NOT x = ANY(%s))", (ds,))
        out["공공데이터포털 데이터셋"] = conn.execute("DELETE FROM tb_dataset WHERE dataset_id = ANY(%s)", (ds,)).rowcount
    conn.execute("DELETE FROM tb_org o WHERE o.link_method='PORTAL' AND NOT EXISTS (SELECT 1 FROM tb_dataset d WHERE d.org_id=o.org_id)")
    return {k: v for k, v in out.items() if v}


def setup_ai():
    if config.v03_installed():
        print(config.V03_STOP)
        return 1
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True) as conn:
        has_vec = apply_ai_schema(conn)
        n = seed(conn)
        purged = purge_old_sources(conn)
    print(f"  + AI 테이블·연결 설치 ({'pgvector' if has_vec else 'real[] (pgvector 없음)'}) - 주력 {CHAT_CHAIN[0]}"
          + (f", 예시문서 {n}건 삭제" if n else ""))
    if purged:
        print("  + 사용 중단 출처(ScienceON·NTIS·DataON·공공데이터포털) 자료 삭제: " + ", ".join(f"{k} {v}건" for k, v in purged.items()))


if __name__ == "__main__":
    setup_ai()

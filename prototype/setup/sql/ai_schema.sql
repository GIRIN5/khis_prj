-- =====================================================================
-- 헬스데이터포털 프로토타입 : AI·연구지원 영역 스키마 (hdp_portal / hdp 스키마)
--   SFR-006 AI 모델 관리 · SFR-008 연구계획서 · SFR-011 공개정보 수집 · SFR-013 연구설계/심의신청서
--   여러 번 실행해도 안전 (IF NOT EXISTS). 구조가 바뀌면 setup.bat --reset 으로 새로 설치
-- =====================================================================

-- ---------- SFR-006 AI 모델 관리 ----------
CREATE TABLE IF NOT EXISTS tb_ai_endpoint (
    endpoint_id    VARCHAR(100) PRIMARY KEY,         -- 예: nv:nemotron-3-super-120b
    provider       VARCHAR(20) NOT NULL,             -- nvidia / gemini / openai_compat(사내 GPU 서버 등)
    model_name     VARCHAR(150) NOT NULL,            -- 공급자 쪽 모델 이름
    kind           VARCHAR(10) NOT NULL,             -- chat / embed
    base_url       TEXT,                             -- openai_compat 일 때 서버 주소
    key_env        VARCHAR(50),                      -- .env 의 키 이름
    status         VARCHAR(10) DEFAULT '사용',       -- 사용 / 중지
    dims           INTEGER,                          -- 임베딩 차원
    note           TEXT,
    last_check_at  TIMESTAMPTZ,
    last_check_ok  BOOLEAN,
    last_check_ms  INTEGER,
    last_check_msg TEXT,
    created_at     TIMESTAMPTZ DEFAULT now()
);
COMMENT ON TABLE tb_ai_endpoint IS 'AI 연결(실제 호출 대상 모델)';

CREATE TABLE IF NOT EXISTS tb_ai_model (
    model_id     VARCHAR(50) PRIMARY KEY,            -- 업무 모델 ID: research-design / doc-writer / embedding ...
    model_nm     VARCHAR(100) NOT NULL,
    purpose      TEXT,                               -- 하는 일
    area         VARCHAR(100),                       -- 적용 영역 (요구사항)
    model_type   VARCHAR(20),                        -- 생성형 LLM / 임베딩 / 규칙기반
    version      VARCHAR(20) DEFAULT '1.0',
    status       VARCHAR(10) DEFAULT '운영',         -- 운영 / 개발 / 계획 / 중지
    chain        TEXT[] DEFAULT '{}',                -- 사용할 연결 순서 (앞이 주력, 뒤는 예비)
    params       JSONB DEFAULT '{}',                 -- temperature, max_tokens
    description  TEXT,
    updated_at   TIMESTAMPTZ DEFAULT now()
);
COMMENT ON TABLE tb_ai_model IS '업무 AI 모델 레지스트리 (SFR-006)';

CREATE TABLE IF NOT EXISTS tb_ai_model_hist (
    hist_id     SERIAL PRIMARY KEY,
    model_id    VARCHAR(50) NOT NULL,
    action      VARCHAR(20),                          -- 등록 / 상태변경 / 버전변경 / 연결변경 / 정보수정
    before_val  TEXT,
    after_val   TEXT,
    memo        TEXT,
    created_at  TIMESTAMPTZ DEFAULT now()
);
COMMENT ON TABLE tb_ai_model_hist IS 'AI 모델 등록·배포·중지 이력 (SFR-006)';

CREATE TABLE IF NOT EXISTS tb_ai_call_log (
    call_id       BIGSERIAL PRIMARY KEY,
    model_id      VARCHAR(50),                       -- 업무 모델 (연결 점검은 NULL)
    endpoint_id   VARCHAR(100),
    provider      VARCHAR(20),
    model_name    VARCHAR(150),
    input_chars   INTEGER,
    output_chars  INTEGER,
    tokens_in     INTEGER,
    tokens_out    INTEGER,
    item_cnt      INTEGER,
    latency_ms    INTEGER,
    ok            BOOLEAN,
    error_msg     TEXT,
    fallback_rank INTEGER DEFAULT 0,                 -- 0=주력 연결, 1 이상=예비 연결로 처리
    ref_type      VARCHAR(30),
    ref_id        INTEGER,
    created_at    TIMESTAMPTZ DEFAULT now()
);
COMMENT ON TABLE tb_ai_call_log IS 'AI 호출 이력 (지연시간·오류율·대체비율 산출, SFR-006)';
CREATE INDEX IF NOT EXISTS ix_ai_call_model ON tb_ai_call_log (model_id, created_at);

CREATE TABLE IF NOT EXISTS tb_ai_dataset (
    ds_id        SERIAL PRIMARY KEY,
    name         VARCHAR(200) NOT NULL,
    purpose      VARCHAR(20),                         -- 학습 / 평가
    model_id     VARCHAR(50),
    source       VARCHAR(100),
    record_cnt   INTEGER,
    items        JSONB,
    quality_note TEXT,
    created_at   TIMESTAMPTZ DEFAULT now()
);
COMMENT ON TABLE tb_ai_dataset IS 'AI 학습·평가 데이터셋 (SFR-006)';

-- ---------- 지식베이스 (인용 문헌 · 제출된 연구계획서 · 예시) ----------
CREATE TABLE IF NOT EXISTS tb_kb_document (
    doc_id        SERIAL PRIMARY KEY,
    source        VARCHAR(30) NOT NULL,              -- PubMed / RSS / 웹페이지 / 포털 / 예시문서
    source_key    VARCHAR(100) NOT NULL,
    doc_type      VARCHAR(30),                       -- 논문 / 정책·공지 / 웹문서 / 포털 연구계획서 / 연구계획서예시 / 심의신청서예시
    title         TEXT NOT NULL,
    authors       TEXT,
    journal       VARCHAR(300),
    pub_year      INTEGER,
    abstract      TEXT,
    keywords      TEXT[] DEFAULT '{}',
    url           TEXT,
    lang          VARCHAR(5),
    title_norm    TEXT,
    quality_flags TEXT[] DEFAULT '{}',
    embedding     {{VECTOR_TYPE}},
    embed_model   VARCHAR(100),
    collected_at  TIMESTAMPTZ DEFAULT now(),
    UNIQUE (source, source_key)
);
COMMENT ON TABLE tb_kb_document IS '지식베이스 문서 (RAG 검색 대상)';
CREATE INDEX IF NOT EXISTS ix_kb_title_norm ON tb_kb_document (title_norm);

CREATE TABLE IF NOT EXISTS tb_kb_usage (
    usage_id    BIGSERIAL PRIMARY KEY,
    doc_id      INTEGER NOT NULL,
    used_in     VARCHAR(30),                          -- 추천 / 연구계획서 / 심의신청서
    ref_id      INTEGER,
    created_at  TIMESTAMPTZ DEFAULT now()
);

-- ---------- 신청 문서 서식 (SFR-008 / SFR-016 연계) ----------
CREATE TABLE IF NOT EXISTS tb_doc_template (
    template_id  VARCHAR(50) PRIMARY KEY,
    template_nm  VARCHAR(100) NOT NULL,
    doc_type     VARCHAR(30),                         -- 연구계획서 / 심의신청서
    apply_to     VARCHAR(30),                         -- 중개포털 / AI바우처 / 테스트베드 / 공통
    sections     JSONB NOT NULL,                      -- [{key, title, guide, fixed?}]
    version      INTEGER DEFAULT 1,
    updated_at   TIMESTAMPTZ DEFAULT now()
);

-- ---------- SFR-013 연구 설계 ----------
CREATE TABLE IF NOT EXISTS tb_research_design (
    design_id       SERIAL PRIMARY KEY,
    intent_text     TEXT,
    cohort_query_id INTEGER,                          -- 코호트 탐색에서 넘어온 경우
    design          JSONB NOT NULL,                   -- 기준군(대조군)·비교군·인덱스일·결과변수
    validation      JSONB,
    size_check      JSONB,
    ai_meta         JSONB,                            -- 생성에 쓴 AI (업무모델·연결·지연시간)
    created_at      TIMESTAMPTZ DEFAULT now(),
    updated_at      TIMESTAMPTZ DEFAULT now()
);
COMMENT ON TABLE tb_research_design IS '연구 설계 (SFR-013)';

-- ---------- SFR-008 / SFR-013 신청 문서 (연구계획서·심의신청서) ----------
CREATE TABLE IF NOT EXISTS tb_research_doc (
    doc_id           SERIAL PRIMARY KEY,
    appl_id          INTEGER NOT NULL REFERENCES tb_application(appl_id) ON DELETE CASCADE,
    doc_type         VARCHAR(20) NOT NULL,            -- 연구계획서 / 심의신청서
    template_id      VARCHAR(50),
    template_version INTEGER,
    sections         JSONB NOT NULL,                  -- [{key,title,content,origin,ai_text,ctx_hash,checks,ai,instruction,updated_at}]
    refs             INTEGER[] DEFAULT '{}',          -- 인용 문헌(tb_kb_document) 순서 = [1],[2]...
    created_at       TIMESTAMPTZ DEFAULT now(),
    updated_at       TIMESTAMPTZ DEFAULT now(),
    UNIQUE (appl_id, doc_type)
);
COMMENT ON TABLE tb_research_doc IS '신청 문서 (현재본)';

CREATE TABLE IF NOT EXISTS tb_doc_version (
    ver_id      SERIAL PRIMARY KEY,
    doc_id      INTEGER NOT NULL REFERENCES tb_research_doc(doc_id) ON DELETE CASCADE,
    version     INTEGER NOT NULL,
    sections    JSONB NOT NULL,
    refs        INTEGER[],
    memo        TEXT,
    created_at  TIMESTAMPTZ DEFAULT now()
);
COMMENT ON TABLE tb_doc_version IS '신청 문서 버전 (저장·제출 시점)';

CREATE TABLE IF NOT EXISTS tb_doc_edit (
    edit_id     SERIAL PRIMARY KEY,
    template_id VARCHAR(50),
    section_key VARCHAR(50),
    doc_id      INTEGER,
    ai_text     TEXT,
    human_text  TEXT,
    edit_ratio  NUMERIC(5,3),                         -- 0 = AI 그대로, 1 = 완전히 새로 씀
    model_id    VARCHAR(50),
    endpoint_id VARCHAR(100),
    created_at  TIMESTAMPTZ DEFAULT now()
);
COMMENT ON TABLE tb_doc_edit IS '연구자 수정 기록 = 다음 작성 예시·품질지표·학습데이터 (SFR-008 피드백)';

-- =====================================================================
-- 지식베이스 보강 컬럼 - 기존 DB에 그대로 추가 가능 (데이터 유지)
-- =====================================================================
ALTER TABLE tb_kb_document  ADD COLUMN IF NOT EXISTS status        VARCHAR(10) DEFAULT '공개'; -- 수집됨 / 검수대기 / 공개 / 반려 / 차단
ALTER TABLE tb_kb_document  ADD COLUMN IF NOT EXISTS org           TEXT;                 -- 기관(발행·소속)
ALTER TABLE tb_kb_document  ADD COLUMN IF NOT EXISTS summary_ko    TEXT;                 -- AI 한국어 요약
ALTER TABLE tb_kb_document  ADD COLUMN IF NOT EXISTS keywords_ko   TEXT[] DEFAULT '{}';  -- AI 한국어 주제어
ALTER TABLE tb_kb_document  ADD COLUMN IF NOT EXISTS concepts      BIGINT[] DEFAULT '{}'; -- 연결된 표준 개념 (데이터맵 연계)
ALTER TABLE tb_kb_document  ADD COLUMN IF NOT EXISTS data_source   TEXT;                 -- 문서가 쓴 데이터 출처
ALTER TABLE tb_kb_document  ADD COLUMN IF NOT EXISTS pub_date      DATE;
ALTER TABLE tb_kb_document  ADD COLUMN IF NOT EXISTS license       TEXT;
ALTER TABLE tb_kb_document  ADD COLUMN IF NOT EXISTS content       TEXT;                 -- 본문 (수집 항목에 '본문'이 있을 때만)
ALTER TABLE tb_kb_document  ADD COLUMN IF NOT EXISTS dcat          JSONB;                -- 표준 메타데이터(DCAT) 정규화본
ALTER TABLE tb_kb_document  ADD COLUMN IF NOT EXISTS relevance     NUMERIC(3,2);         -- AI 판단 보건의료 연구 관련도
ALTER TABLE tb_kb_document  ADD COLUMN IF NOT EXISTS ai_meta       JSONB;                -- AI 추출 원본·모델 정보
ALTER TABLE tb_kb_document  ADD COLUMN IF NOT EXISTS target_id     INTEGER;
ALTER TABLE tb_kb_document  ADD COLUMN IF NOT EXISTS job_id        INTEGER;
ALTER TABLE tb_kb_document  ADD COLUMN IF NOT EXISTS review_note   TEXT;
ALTER TABLE tb_kb_document  ADD COLUMN IF NOT EXISTS reviewed_at   TIMESTAMPTZ;
-- (예전 실시간 출처 인용용 - 2026-11-06 이후 사용 안 함)
ALTER TABLE tb_research_doc ADD COLUMN IF NOT EXISTS ext_refs      JSONB DEFAULT '[]';
ALTER TABLE tb_doc_version  ADD COLUMN IF NOT EXISTS ext_refs      JSONB;
CREATE INDEX IF NOT EXISTS ix_kb_status ON tb_kb_document (status);
CREATE INDEX IF NOT EXISTS ix_kb_concepts ON tb_kb_document USING gin (concepts);

-- 2026-11-06: 활용 신청이 가리키는 데이터셋은 meta 스키마(HealthDCAT-KR). 신청 시점 버전을 함께 저장 (신청 시점 기준 처리)
ALTER TABLE tb_application ADD COLUMN IF NOT EXISTS meta_dataset_ids INTEGER[] DEFAULT '{}';
ALTER TABLE tb_application ADD COLUMN IF NOT EXISTS meta_version_ids INTEGER[] DEFAULT '{}';
ALTER TABLE tb_research_doc ADD COLUMN IF NOT EXISTS show_basis BOOLEAN DEFAULT TRUE;

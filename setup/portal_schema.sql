-- =====================================================================
-- 헬스데이터포털 프로토타입 : 포털 DB 스키마 (hdp_portal)
-- 주제영역: 기관/Agent · 메타데이터(DCAT) · 표준/코드 · 코호트 · 품질 · 연계 · 신청
-- =====================================================================

-- ---------- 기관 / Agent ----------
CREATE TABLE tb_org (
    org_id      VARCHAR(20) PRIMARY KEY,
    org_nm      VARCHAR(100) NOT NULL,
    org_type    VARCHAR(20)  NOT NULL,            -- 의료기관 / 공공기관 / R&D기관
    region      VARCHAR(20),
    link_method VARCHAR(20)  NOT NULL             -- AGENT(자동) / MANUAL(수동등록)
);
COMMENT ON TABLE tb_org IS '데이터 공급기관';

CREATE TABLE tb_agent (
    org_id          VARCHAR(20) PRIMARY KEY REFERENCES tb_org(org_id),
    api_key         VARCHAR(100) NOT NULL,
    agent_version   VARCHAR(20),
    last_heartbeat  TIMESTAMPTZ,
    status          VARCHAR(20) DEFAULT '미접속'
);
COMMENT ON TABLE tb_agent IS '의료기관 설치 Agent 등록/상태';

-- ---------- 메타데이터 (DCAT 2.0 경량) ----------
CREATE TABLE tb_dataset (
    dataset_id      SERIAL PRIMARY KEY,
    org_id          VARCHAR(20) NOT NULL REFERENCES tb_org(org_id),
    dataset_key     VARCHAR(100) NOT NULL,         -- 기관 내 고유키
    catalog_type    VARCHAR(10) NOT NULL,          -- 임상 / 공공
    title           VARCHAR(200) NOT NULL,         -- dct:title
    description     TEXT,                          -- dct:description
    themes          TEXT[] DEFAULT '{}',           -- dcat:theme (질환분류 등)
    keywords        TEXT[] DEFAULT '{}',           -- dcat:keyword
    temporal_start  DATE,                          -- dct:temporal
    temporal_end    DATE,
    person_cnt      INTEGER,                       -- 대상자 수(범주화된 값 권장)
    record_cnt      BIGINT,
    access_rights   VARCHAR(50),                   -- dct:accessRights
    access_method   VARCHAR(50),                   -- 반출/안심활용센터/통계만
    update_freq     VARCHAR(20),                   -- dct:accrualPeriodicity
    quality_score   NUMERIC(5,1),
    meta_version    INTEGER DEFAULT 0,
    status          VARCHAR(20) DEFAULT '게시',    -- 게시 / 검수대기 / 반려
    dcat_json       JSONB,                         -- DCAT 원문(확장 속성 포함)
    embedding       VECTOR(768),                   -- (2차) 의미검색용 임베딩
    created_at      TIMESTAMPTZ DEFAULT now(),
    updated_at      TIMESTAMPTZ DEFAULT now(),
    UNIQUE (org_id, dataset_key)
);
COMMENT ON TABLE tb_dataset IS '데이터셋 메타데이터 (Lv1 검색 대상, dcat:Dataset)';

CREATE TABLE tb_dataset_table (
    table_id    SERIAL PRIMARY KEY,
    dataset_id  INTEGER NOT NULL REFERENCES tb_dataset(dataset_id) ON DELETE CASCADE,
    table_nm    VARCHAR(100) NOT NULL,
    table_kor   VARCHAR(100),
    table_desc  TEXT,
    row_cnt     BIGINT,
    UNIQUE (dataset_id, table_nm)
);
COMMENT ON TABLE tb_dataset_table IS '데이터셋 구성 테이블';

CREATE TABLE tb_data_element (
    element_id   SERIAL PRIMARY KEY,
    table_id     INTEGER NOT NULL REFERENCES tb_dataset_table(table_id) ON DELETE CASCADE,
    column_nm    VARCHAR(100) NOT NULL,
    element_nm   VARCHAR(100),                     -- 한글 항목명
    description  TEXT,
    data_type    VARCHAR(30),
    unit         VARCHAR(30),
    code_system  VARCHAR(30),
    std_term_id  VARCHAR(30),
    null_ratio   NUMERIC(6,4),
    distinct_cnt BIGINT,
    min_val      VARCHAR(50),
    max_val      VARCHAR(50),
    top_values   JSONB,                            -- 범주형 상위값(빈도 10 이상만)
    UNIQUE (table_id, column_nm)
);
COMMENT ON TABLE tb_data_element IS '항목정의서 (Lv2 검색 대상)';

CREATE TABLE tb_element_def_ver (
    ver_id      SERIAL PRIMARY KEY,
    dataset_id  INTEGER NOT NULL REFERENCES tb_dataset(dataset_id) ON DELETE CASCADE,
    version     INTEGER NOT NULL,
    diff        JSONB,                             -- {added:[], removed:[], changed:[]}
    created_at  TIMESTAMPTZ DEFAULT now()
);
COMMENT ON TABLE tb_element_def_ver IS '항목정의서 버전/변경 이력';

CREATE TABLE tb_meta_review (
    review_id    SERIAL PRIMARY KEY,
    dataset_id   INTEGER NOT NULL REFERENCES tb_dataset(dataset_id) ON DELETE CASCADE,
    pii_findings JSONB,                            -- Agent가 탐지/제외한 개인정보 컬럼
    result       VARCHAR(20),                      -- 자동승인 / 반려
    reason       TEXT,
    reviewed_at  TIMESTAMPTZ DEFAULT now()
);
COMMENT ON TABLE tb_meta_review IS '메타데이터 검수(민감정보) 이력';

-- ---------- 표준 / 코드 ----------
CREATE TABLE tb_std_term (
    term_id      VARCHAR(30) PRIMARY KEY,
    term_nm      VARCHAR(100) NOT NULL,            -- 표준용어(한글)
    eng_abbr     VARCHAR(50),
    domain       VARCHAR(30),
    description  TEXT,
    col_patterns TEXT[]                            -- 이 용어로 매핑할 컬럼명 패턴(규칙기반 매핑용)
);
COMMENT ON TABLE tb_std_term IS '표준용어 (규칙 기반 메타 자동생성에 사용)';

CREATE TABLE tb_concept (
    concept_id    BIGINT PRIMARY KEY,              -- OMOP concept_id (2,000,000,000 이상 = 프로토타입 로컬 개념)
    concept_name  VARCHAR(255) NOT NULL,
    concept_kor   VARCHAR(100),                    -- 한글명(화면/자연어 검색용)
    domain_id     VARCHAR(20) NOT NULL,            -- Condition / Measurement / Drug / Procedure / Visit / Gender ...
    vocabulary_id VARCHAR(20),                     -- SNOMED / KCD8 / LOINC / ATC / RxNorm / HDP-LOCAL ...
    concept_code  VARCHAR(50),
    synonyms      TEXT[] DEFAULT '{}',             -- 자연어 검색용 동의어
    unit          VARCHAR(20),
    concept_class VARCHAR(10) DEFAULT '개별',      -- 개별 / 계열(상위 개념)
    source_codes  TEXT[] DEFAULT '{}'              -- 원천코드(KCD·LOINC·ATC 등) 검색용
);

CREATE TABLE tb_concept_ancestor (                  -- OMOP concept_ancestor 와 같은 구조 (자기 자신 포함)
    ancestor_concept_id   BIGINT NOT NULL,
    descendant_concept_id BIGINT NOT NULL,
    levels                INTEGER NOT NULL,
    PRIMARY KEY (ancestor_concept_id, descendant_concept_id)
);
CREATE INDEX ix_concept_anc_desc ON tb_concept_ancestor (descendant_concept_id);
CREATE INDEX ix_concept_kor_trgm ON tb_concept USING gin (concept_kor gin_trgm_ops);

-- ---------- 코호트 (Lv3) ----------
CREATE TABLE tb_cohort_query (
    query_id    SERIAL PRIMARY KEY,
    nl_text     TEXT,                              -- 자연어 원문(있으면)
    criteria    JSONB NOT NULL,                    -- 구조화 조건 (화면에서 고른 그대로)
    criteria_expanded JSONB,                       -- Agent 전송용 (하위 개념까지 펼친 코드 목록)
    requested_by VARCHAR(50) DEFAULT 'demo',
    created_at  TIMESTAMPTZ DEFAULT now()
);
COMMENT ON TABLE tb_cohort_query IS '코호트 질의 요청';

CREATE TABLE tb_cohort_dispatch (
    dispatch_id SERIAL PRIMARY KEY,
    query_id    INTEGER NOT NULL REFERENCES tb_cohort_query(query_id) ON DELETE CASCADE,
    org_id      VARCHAR(20) NOT NULL REFERENCES tb_org(org_id),
    status      VARCHAR(20) DEFAULT 'PENDING',     -- PENDING / SENT / DONE / ERROR
    sent_at     TIMESTAMPTZ,
    done_at     TIMESTAMPTZ,
    elapsed_ms  INTEGER,
    result      JSONB,                             -- {total, by_gender, by_age} (소수셀 억제 적용)
    error_msg   TEXT
);
COMMENT ON TABLE tb_cohort_dispatch IS '기관별 코호트 질의 전달/결과';
CREATE INDEX ix_dispatch_org_status ON tb_cohort_dispatch (org_id, status);

-- ---------- 품질 ----------
CREATE TABLE tb_dq_result (
    dq_id       SERIAL PRIMARY KEY,
    dataset_id  INTEGER NOT NULL REFERENCES tb_dataset(dataset_id) ON DELETE CASCADE,
    run_at      TIMESTAMPTZ DEFAULT now(),
    rule_id     VARCHAR(30),
    rule_nm     VARCHAR(100),
    rule_type   VARCHAR(20),                       -- 완전성/유효성/정합성/일관성
    target      VARCHAR(100),                      -- table.column
    checked_cnt BIGINT,
    error_cnt   BIGINT,
    error_ratio NUMERIC(8,5)
);
COMMENT ON TABLE tb_dq_result IS '데이터 품질 진단 결과';

-- ---------- 연계 ----------
CREATE TABLE tb_if_exec (
    exec_id     SERIAL PRIMARY KEY,
    org_id      VARCHAR(20) REFERENCES tb_org(org_id),
    if_type     VARCHAR(30),                       -- 메타데이터전송 / 코호트결과 / 품질결과
    status      VARCHAR(10),                       -- 성공 / 실패
    record_cnt  INTEGER,
    bytes       INTEGER,
    message     TEXT,
    exec_at     TIMESTAMPTZ DEFAULT now()
);
COMMENT ON TABLE tb_if_exec IS '연계 실행 이력';

-- ---------- 활용 신청 ----------
CREATE TABLE tb_application (
    appl_id       SERIAL PRIMARY KEY,
    request_type  VARCHAR(20) DEFAULT '중개포털',  -- 중개포털 / AI바우처 / 테스트베드
    applicant_nm  VARCHAR(50),
    affiliation   VARCHAR(100),
    title         VARCHAR(200),
    purpose       TEXT,
    dataset_ids   INTEGER[] DEFAULT '{}',
    cohort_query_id INTEGER REFERENCES tb_cohort_query(query_id),
    design_id     INTEGER,                         -- 연구 설계(SFR-013) 연결
    provide_type  VARCHAR(20) DEFAULT '안심활용센터', -- 반출 / 안심활용센터
    status        VARCHAR(20) DEFAULT '작성중',    -- 작성중/접수/서류검토/DRB심의/승인/반려/제공완료
    submitted_at  TIMESTAMPTZ,
    created_at    TIMESTAMPTZ DEFAULT now(),
    updated_at    TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE tb_appl_status_hist (
    hist_id     SERIAL PRIMARY KEY,
    appl_id     INTEGER NOT NULL REFERENCES tb_application(appl_id) ON DELETE CASCADE,
    status      VARCHAR(20),
    memo        TEXT,
    changed_at  TIMESTAMPTZ DEFAULT now()
);
COMMENT ON TABLE tb_appl_status_hist IS '신청 상태 변경 이력';

-- ---------- 검색 인덱스 (pg_trgm) ----------
CREATE INDEX ix_dataset_title_trgm ON tb_dataset USING gin (title gin_trgm_ops);
CREATE INDEX ix_dataset_desc_trgm  ON tb_dataset USING gin (description gin_trgm_ops);
CREATE INDEX ix_element_nm_trgm    ON tb_data_element USING gin (element_nm gin_trgm_ops);
CREATE INDEX ix_element_col_trgm   ON tb_data_element USING gin (column_nm gin_trgm_ops);

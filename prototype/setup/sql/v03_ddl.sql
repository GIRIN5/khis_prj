-- =====================================================================
-- 보건의료데이터 중개 포털 — 통합 DB (설계 v0.3 초안)
-- DBMS PostgreSQL 16 · 2026-11-17 · 미소정보기술
--
-- v0.3 = v0.2(메타데이터 · Lv1 검색 · 연구정보) + hdp-proto 옛 hdp 스키마 29개 테이블 통합 → ALL DROP 후 재구축
--   스키마 6개: cmm 공통 · meta 메타데이터 · srch 검색 · rsch 연구정보 · aply 신청 · ai AI 운영
--   테이블 64 → 46 (통합 기준: 같은 일을 하는 표는 하나로, 한쪽으로 흡수가 어색하면 새 표로)
--   pmd(PubMed 대량 수집 시험 DB)는 외부 DB로 취급 — 코드에서 직접 참조하지 않음
--
-- v0.3에서 바뀐 것 (v0.2 대비)
--  Q1 표준 판 합침        meta.profile + meta.profile_version → meta.profile (판 1개 = 1행)
--  Q2 Agent 원천 흡수     hdp.tb_dataset · tb_dataset_table · tb_data_element → meta.offering · data_table · data_element
--                         (항목 통계 null_ratio·distinct_cnt·min·max·top_values는 data_element 컬럼으로, 품질 진단은 meta.quality_result)
--  Q3 코드 한 곳          코드 그룹(code_set) · 코드(code_value) 2단으로 단순화 — 코드 체계는 그룹의 컬럼으로, 상하위는 상위 코드 칸을 따라 재귀 조회 (11/17 결정)
--                         hdp.tb_concept · tb_std_term · srch.search_term → cmm.code_value
--  Q4 기록 한 곳          srch.usage_event + hdp.tb_kb_usage + tb_if_exec → cmm.event_log
--                         hdp.tb_ai_model_hist · tb_element_def_ver · tb_meta_review → cmm.audit_log
--  Q5 논문 재설계         rsch.publication + hdp.tb_kb_document → rsch.document
--                         dataset_publication → dataset_document (연결 수준 · 판정 주체 · 근거 문장 추가)
--                         pub_query → search_query (검색식 벌·규칙 판정 기록 · 11/17 PubMed 시범 결과 반영)
--  Q6 신청·AI 분리        hdp 신청 계열 → aply, AI 운영 계열 → ai (신청 진행 이력은 별도 유지 · 11/17 결정)
--  Q7 수정 요청 이동      srch.feedback → meta.feedback (고치는 대상이 메타데이터)
--
-- 초안 이후 반영 (11/17 결정 #1~#12, 47 → 46)
--  #1  값 근거 합침        meta.value_evidence → metadata_value 근거 3칸 (근거는 실제로 값마다 1건)
--  #2  속성 공통 비고      meta.attribute.common_note_txt (거의 모든 데이터셋에 같은 비고는 속성에 한 번)
--  #3  시험 실행 기록 합침 srch.test_run → refresh_run.fail_txt (실패 내용만 글로)
--  #4  검색 칸 점수 단순화 srch.search_weight 칸·이름·점수만 (이력은 cmm.audit_log)
--  #5  신청 대상 분리      aply.application_item (신청 × 제공 × 버전) — 목록 칸 2개 대체
--  #6  창구 이중 기록 제거 meta.offering.channel_cd 삭제 (카탈로그가 창구를 정함)
--  #7  품질 규칙 → 코드    meta.quality_result 규칙 이름·유형 삭제 (코드 그룹 QUALITY_RULE)
--  #8~#12 다른 소스 대비   rsch.document 출처·유형 → 코드 그룹, 발행처(venue_nm), 다른 출처 키(alt_keys),
--                         같은 논문 규칙(DOI → 영문 제목+연도), rsch.search_query 출처 칸
--  계정(회원·사용자·관리자)은 SSO 연계 예정 — 정보 수령 후 결정. 지금은 사람을 이름 글자로 기록
--
-- 설계 원칙 1~9 (v0.2부터 유지, 번호 표기만 "원칙 n"으로 — 사업 일정 P1(Prototype1)과 혼동 방지, 11/18 #13)
--  원칙1 데이터와 창구를 나눈다      dataset(데이터 실체) ↔ offering(창구별 제공 = 의정원 리스트 1행 = dcat:Distribution 역할)
--                                 → 같은 데이터가 K-CURE·의데중 두 창구에 있으면 데이터셋 1개 + 제공 2개. 355(제공) / 316(실체)이 구조에서 바로 나옴
--  원칙2 묶음은 계층으로             dataset.parent_dataset_id (시리즈 · 컬렉션 · 연도판) — 국건영 기본 DB(묶음) → 2007~2024 연도판
--  원칙3 속성 '개념'과 '표준 판'을 나눈다   attribute(변하지 않는 속성 개념) ↔ profile_attribute(표준 판별 요구 수준·순서)
--                                 → HealthDCAT-KR이 개정돼도 값은 같은 속성을 가리켜 판 사이 비교 가능 (ISO/IEC 11179 개념/표현 분리)
--  원칙4 값의 원천은 한 곳           모든 메타데이터 값은 metadata_value 한 곳(EAV). 검색·화면용 펼친 표는 재생성(srch.search_doc)
--  원칙5 비어 있는 것도 기록한다     값마다 충족 상태(확보 / 유추 가능 / 룰 정의 / 원본 필요 / 시스템 부여 / 해당 없음 — 319 판정 체계)
--                                 → 값이 없어도 '왜 없는지'가 남아 필수 항목 충족률을 바로 계산
--  원칙6 값마다 근거                 metadata_value 근거 3칸: 원천 문서 · 문서 안 위치 · 원문 구절 (실제 근거는 값마다 1건, 11/17 #1)
--  원칙7 창구가 말하는 값을 지킨다   metadata_value.offering_id — 창구 문서가 기술한 값(의정원 리스트 값)은 그 창구에 묶어 보존, 대표값은 is_preferred
--  원칙8 Lv2 자리를 미리 둔다        data_table(목록 수준 D-02 ~ 항목정의서 수준) → data_element → 코드 묶음
--  원칙9 이력은 하나로               cmm.audit_log 한 곳에 모든 변경 (속성 정의 · 값 · 상태)
--  명명 규칙 _id 일련번호 · _cd 코드 · _nm 이름 · _txt 긴 글 · _no 순번 · _yr 연도 · _dt 날짜 · _at 일시 · _cnt 건수 · is_ 여부
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS cmm;  COMMENT ON SCHEMA cmm  IS '공통 기준정보 (기관 · 코드 · 감사 이력)';
CREATE SCHEMA IF NOT EXISTS meta; COMMENT ON SCHEMA meta IS '메타데이터 (표준 · 데이터셋 · 제공 · 버전 · 값(근거 포함) · Lv2 항목 · 품질)';
CREATE SCHEMA IF NOT EXISTS srch; COMMENT ON SCHEMA srch IS 'Lv1 검색 (검색 문서 · 점수 · 시험 · 갱신 기록)';
CREATE SCHEMA IF NOT EXISTS aply; COMMENT ON SCHEMA aply IS '신청 (연구 설계 · 코호트 질의 · 이용 신청 · 신청 문서)';
CREATE SCHEMA IF NOT EXISTS ai;   COMMENT ON SCHEMA ai   IS 'AI 운영 (업무 모델 · 연결 · 호출 기록 · 학습 데이터)';
CREATE SCHEMA IF NOT EXISTS rsch; COMMENT ON SCHEMA rsch IS '연구정보 (문서·논문 · 검색식 · 데이터셋-문서 판정 · 연구자)';

-- =====================================================================
-- cmm
-- =====================================================================
CREATE TABLE cmm.organization (
  org_id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_nm           VARCHAR(200) NOT NULL UNIQUE,
  org_type_cd      VARCHAR(20),
  parent_org_id    BIGINT REFERENCES cmm.organization,
  successor_org_id BIGINT REFERENCES cmm.organization,
  biz_reg_no       VARCHAR(20),
  ndi_token        VARCHAR(200),
  region_nm        VARCHAR(50),
  link_method_cd   VARCHAR(20),
  homepage_url     VARCHAR(500),
  is_active        BOOLEAN   NOT NULL DEFAULT TRUE,
  created_at       TIMESTAMP NOT NULL DEFAULT now(), created_by VARCHAR(50),
  updated_at       TIMESTAMP, updated_by VARCHAR(50));
COMMENT ON TABLE  cmm.organization IS '기관 — 데이터 제공·관리 기관, 발행기관(의정원), 논문 소속 기관, 연구비 지원기관의 표준 기관';
COMMENT ON COLUMN cmm.organization.org_id IS '기관 일련번호';
COMMENT ON COLUMN cmm.organization.org_nm IS '기관 표준명 (의정원 D-01-02 표준명)';
COMMENT ON COLUMN cmm.organization.org_type_cd IS '기관 유형 (공공기관 / 의료기관 / 학회·연구단 / 플랫폼 / 중개포털)';
COMMENT ON COLUMN cmm.organization.parent_org_id IS '상위 기관 (칠곡경북대병원 → 경북대병원, 동일인 판정의 기관 계열 C-10)';
COMMENT ON COLUMN cmm.organization.successor_org_id IS '승계 기관 (기관 개편: 통계청 → 국가데이터처)';
COMMENT ON COLUMN cmm.organization.biz_reg_no IS '사업자등록번호 (카탈로그 dct:publisher)';
COMMENT ON COLUMN cmm.organization.ndi_token IS '연계 인증키 (ndi:pltfrmAccessToken)';
COMMENT ON COLUMN cmm.organization.region_nm IS '지역 (v0.2 hdp.tb_org 흡수)';
COMMENT ON COLUMN cmm.organization.link_method_cd IS '연계 방식 (Agent / 파일 / API / 링크) — Agent 상세는 cmm.agent';
COMMENT ON COLUMN cmm.organization.homepage_url IS '홈페이지';
COMMENT ON COLUMN cmm.organization.is_active IS '사용 여부';
COMMENT ON COLUMN cmm.organization.created_at IS '등록 일시'; COMMENT ON COLUMN cmm.organization.created_by IS '등록자';
COMMENT ON COLUMN cmm.organization.updated_at IS '수정 일시'; COMMENT ON COLUMN cmm.organization.updated_by IS '수정자';

CREATE TABLE cmm.org_name (
  org_name_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id        BIGINT       NOT NULL REFERENCES cmm.organization,
  name_nm       VARCHAR(200) NOT NULL UNIQUE,
  name_type_cd  VARCHAR(10)  NOT NULL CHECK (name_type_cd IN ('공식','줄임말','표기변형','옛이름','영문')),
  valid_from_dt DATE, valid_to_dt DATE,
  is_search     BOOLEAN      NOT NULL DEFAULT TRUE);
COMMENT ON TABLE  cmm.org_name IS '기관 이름 — 공식명·줄임말·표기 변형·옛 이름·영문을 한 표에. 원천 적재 시 기관명 통일과 검색 정규화(질병청 → 질병관리청)에 사용';
COMMENT ON COLUMN cmm.org_name.org_name_id IS '기관 이름 일련번호';
COMMENT ON COLUMN cmm.org_name.org_id IS '기관 (FK)';
COMMENT ON COLUMN cmm.org_name.name_nm IS '이름 (전체에서 유일 — 같은 이름이 두 기관을 가리키지 않게)';
COMMENT ON COLUMN cmm.org_name.name_type_cd IS '이름 유형: 공식 / 줄임말 / 표기변형 / 옛이름 / 영문';
COMMENT ON COLUMN cmm.org_name.valid_from_dt IS '사용 시작일 (옛 이름일 때)';
COMMENT ON COLUMN cmm.org_name.valid_to_dt IS '사용 종료일';
COMMENT ON COLUMN cmm.org_name.is_search IS '검색어 정규화에 사용 여부';

CREATE TABLE cmm.code_set (
  code_set_id    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  set_cd         VARCHAR(60)  NOT NULL,
  set_nm         VARCHAR(200) NOT NULL,
  system_type_cd VARCHAR(10)  NOT NULL DEFAULT 'PORTAL' CHECK (system_type_cd IN ('PORTAL','LV1_VOCAB','LV2_CODE','EXTERNAL')),
  system_nm      VARCHAR(200),
  version_txt    VARCHAR(50),
  owner_org_id   BIGINT REFERENCES cmm.organization,
  source_txt     VARCHAR(500),
  src_code_id    VARCHAR(50),
  UNIQUE NULLS NOT DISTINCT (set_cd, version_txt));
COMMENT ON TABLE  cmm.code_set IS '코드 그룹 — 선택지 목록 하나 (공통코드 그룹). 출처·버전·관리 기관도 여기에 (v0.2 코드 체계 code_system 통합, 11/17 결정). 예: 제공유형, 주제 분류, KCD-8 진단, K-CURE 성별코드';
COMMENT ON COLUMN cmm.code_set.code_set_id IS '코드 그룹 일련번호';
COMMENT ON COLUMN cmm.code_set.set_cd IS '그룹 코드 (예: PROVIDER_TYPE, THEME, KCD, SEARCH_TERM, STD_TERM)';
COMMENT ON COLUMN cmm.code_set.set_nm IS '그룹 이름';
COMMENT ON COLUMN cmm.code_set.system_type_cd IS '출처 유형: PORTAL(운영 코드) / LV1_VOCAB(메타데이터 어휘) / LV2_CODE(항목정의서 코드) / EXTERNAL(외부 표준)';
COMMENT ON COLUMN cmm.code_set.system_nm IS '출처 이름 (포털 코드 · HealthDCAT-KR · KCD · K-CURE 공통코드 · OMOP)';
COMMENT ON COLUMN cmm.code_set.version_txt IS '버전 (예: KCD-8, 260715)';
COMMENT ON COLUMN cmm.code_set.owner_org_id IS '관리 기관 (FK)';
COMMENT ON COLUMN cmm.code_set.source_txt IS '근거 (정의서 C-01, 원문 URL, 코드정의서 파일명)';
COMMENT ON COLUMN cmm.code_set.src_code_id IS '항목정의서 원문 코드ID (Lv2)';

CREATE TABLE cmm.code_value (
  code_value_id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code_set_id          BIGINT       NOT NULL REFERENCES cmm.code_set,
  code                 VARCHAR(100) NOT NULL,
  code_nm              VARCHAR(500) NOT NULL,
  display_nm           VARCHAR(200),
  parent_code_value_id BIGINT REFERENCES cmm.code_value,
  match_terms          TEXT[],
  eng_nm               VARCHAR(500),
  synonyms             TEXT[],
  domain_cd            VARCHAR(40),
  unit_txt             VARCHAR(40),
  col_patterns         TEXT[],
  is_group             BOOLEAN NOT NULL DEFAULT FALSE,
  sort_no              INTEGER,
  is_active            BOOLEAN NOT NULL DEFAULT TRUE,
  UNIQUE (code_set_id, code));
COMMENT ON TABLE  cmm.code_value IS '코드 — 그룹 안의 선택지 (공통코드). 상위 코드 칸으로 계층 — 하위 전체는 재귀 조회(WITH RECURSIVE)로 찾음. 판정 단어(match_terms)로 자동 분류';
COMMENT ON COLUMN cmm.code_value.code_value_id IS '코드 값 일련번호';
COMMENT ON COLUMN cmm.code_value.code_set_id IS '코드 그룹 (FK)';
COMMENT ON COLUMN cmm.code_value.code IS '코드';
COMMENT ON COLUMN cmm.code_value.code_nm IS '코드 이름';
COMMENT ON COLUMN cmm.code_value.is_group IS '묶음 코드 여부 — 그 자체로는 기록되지 않고 하위 코드 전체를 뜻함 (예: 스타틴 계열, ATC C10AA). 조건에 쓰면 하위를 항상 포함';
COMMENT ON COLUMN cmm.code_value.display_nm IS '화면 표시 이름 (제공유형 공통 → ''단독'', 정의서 C-01)';
COMMENT ON COLUMN cmm.code_value.parent_code_value_id IS '상위 코드 (주제 분류·KCD 계층 — 코호트 "당뇨 전체"는 이 칸을 따라 재귀 조회)';
COMMENT ON COLUMN cmm.code_value.match_terms IS '판정 단어 (주제 분류 C-06)';
COMMENT ON COLUMN cmm.code_value.eng_nm IS '영문 이름 (외부 표준 개념명)';
COMMENT ON COLUMN cmm.code_value.synonyms IS '동의어 (검색 사전 · 개념 동의어, v0.2 srch.search_term·tb_concept 흡수)';
COMMENT ON COLUMN cmm.code_value.domain_cd IS '도메인 (진단·약물·검사 …, 외부 표준)';
COMMENT ON COLUMN cmm.code_value.unit_txt IS '단위 (검사 항목)';
COMMENT ON COLUMN cmm.code_value.col_patterns IS '컬럼명 패턴 (표준용어 → 항목 자동 매칭, v0.2 tb_std_term 흡수)';
COMMENT ON COLUMN cmm.code_value.sort_no IS '정렬 순서';
COMMENT ON COLUMN cmm.code_value.is_active IS '사용 여부';

CREATE TABLE cmm.audit_log (
  audit_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  entity_nm    VARCHAR(60)  NOT NULL,
  entity_id    BIGINT       NOT NULL,
  field_nm     VARCHAR(60),
  action_cd    VARCHAR(10)  NOT NULL CHECK (action_cd IN ('등록','수정','삭제','상태변경','검수','배포')),
  before_val   JSONB,
  after_val    JSONB,
  reason_txt   TEXT,
  feedback_id  BIGINT,
  changed_by   VARCHAR(50)  NOT NULL,
  changed_at   TIMESTAMP    NOT NULL DEFAULT now());
CREATE INDEX ix_audit_entity ON cmm.audit_log (entity_nm, entity_id);
COMMENT ON TABLE  cmm.audit_log IS '변경 이력 — 속성 정의·데이터셋·제공·값·상태 변경, AI 모델 배포·중지, 항목정의서 개정, 민감정보 검수를 한 곳에 (변경 전후·사유·수정자·일시, 10/23 Q32)';
COMMENT ON COLUMN cmm.audit_log.audit_id IS '이력 일련번호';
COMMENT ON COLUMN cmm.audit_log.entity_nm IS '대상 테이블 (예: meta.metadata_value)';
COMMENT ON COLUMN cmm.audit_log.entity_id IS '대상 행 일련번호';
COMMENT ON COLUMN cmm.audit_log.field_nm IS '변경 칸 (행 전체면 NULL)';
COMMENT ON COLUMN cmm.audit_log.action_cd IS '변경 구분: 등록 / 수정 / 삭제 / 상태변경';
COMMENT ON COLUMN cmm.audit_log.before_val IS '변경 전 값';
COMMENT ON COLUMN cmm.audit_log.after_val IS '변경 후 값';
COMMENT ON COLUMN cmm.audit_log.reason_txt IS '변경 사유';
COMMENT ON COLUMN cmm.audit_log.feedback_id IS '반영한 수정 요청 (meta.feedback)';
COMMENT ON COLUMN cmm.audit_log.changed_by IS '변경자';
COMMENT ON COLUMN cmm.audit_log.changed_at IS '변경 일시';

CREATE TABLE cmm.agent (
  agent_id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id           BIGINT NOT NULL REFERENCES cmm.organization,
  agent_cd         VARCHAR(20) NOT NULL UNIQUE,
  api_key_hash     VARCHAR(200),
  agent_version_txt VARCHAR(40),
  catalog_id       BIGINT,
  last_heartbeat_at TIMESTAMP,
  status_cd        VARCHAR(10) NOT NULL DEFAULT '대기' CHECK (status_cd IN ('대기','정상','끊김','중지')),
  created_at       TIMESTAMP NOT NULL DEFAULT now());
COMMENT ON TABLE  cmm.agent IS '의료기관 Agent — 병원에 설치한 배포 SW. 메타데이터(항목정의서·프로파일)를 보내고 코호트 질의에 건수로 답함 (v0.2 tb_agent)';
COMMENT ON COLUMN cmm.agent.agent_id IS 'Agent 일련번호'; COMMENT ON COLUMN cmm.agent.org_id IS '설치 기관 (FK)'; COMMENT ON COLUMN cmm.agent.agent_cd IS 'Agent 코드 (PNU · KNU · CNU)';
COMMENT ON COLUMN cmm.agent.api_key_hash IS '인증키 해시 — 원문은 저장하지 않음, 잃어버리면 재발급 (11/17 결정)'; COMMENT ON COLUMN cmm.agent.agent_version_txt IS 'Agent 버전';
COMMENT ON COLUMN cmm.agent.catalog_id IS '이 Agent가 올리는 카탈로그 (meta.catalog)'; COMMENT ON COLUMN cmm.agent.last_heartbeat_at IS '마지막 연결 확인';
COMMENT ON COLUMN cmm.agent.status_cd IS '상태: 대기 / 정상 / 끊김 / 중지'; COMMENT ON COLUMN cmm.agent.created_at IS '등록 일시';

CREATE TABLE cmm.event_log (
  event_id    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  event_type_cd VARCHAR(10) NOT NULL CHECK (event_type_cd IN ('이용','연계','문서활용')),
  event_cd    VARCHAR(40) NOT NULL,
  target_txt  VARCHAR(200),
  query_txt   VARCHAR(500),
  actor_cd    VARCHAR(64),
  status_cd   VARCHAR(10),
  record_cnt  INTEGER,
  bytes       BIGINT,
  message_txt TEXT,
  occurred_at TIMESTAMP NOT NULL DEFAULT now());
CREATE INDEX ix_event_log ON cmm.event_log (event_type_cd, event_cd, occurred_at);
COMMENT ON TABLE  cmm.event_log IS '이벤트 기록 — 화면 이용(U-01) · 기관 연계 실행 · 문서 활용을 한 표에 (v0.2 srch.usage_event + tb_if_exec + tb_kb_usage 통합). 개인정보 없음';
COMMENT ON COLUMN cmm.event_log.event_id IS '일련번호'; COMMENT ON COLUMN cmm.event_log.event_type_cd IS '구분: 이용 / 연계 / 문서활용';
COMMENT ON COLUMN cmm.event_log.event_cd IS '기능·연계 종류 (C-13 기능명, Agent 동기화 등)'; COMMENT ON COLUMN cmm.event_log.target_txt IS '대상 (데이터셋ID·PMID·기관코드)';
COMMENT ON COLUMN cmm.event_log.query_txt IS '검색어'; COMMENT ON COLUMN cmm.event_log.actor_cd IS '방문자 구분값(무작위) 또는 Agent 코드';
COMMENT ON COLUMN cmm.event_log.status_cd IS '결과 (연계: 성공·실패)'; COMMENT ON COLUMN cmm.event_log.record_cnt IS '건수 (연계)'; COMMENT ON COLUMN cmm.event_log.bytes IS '용량 (연계)';
COMMENT ON COLUMN cmm.event_log.message_txt IS '메시지'; COMMENT ON COLUMN cmm.event_log.occurred_at IS '발생 일시';

-- =====================================================================
-- meta · A. 표준 (HealthDCAT-KR)
-- =====================================================================
CREATE TABLE meta.profile (
  profile_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  profile_nm   VARCHAR(100) NOT NULL,
  version_txt  VARCHAR(40)  NOT NULL,
  released_dt  DATE,
  status_cd    VARCHAR(10)  NOT NULL CHECK (status_cd IN ('작성중','적용','종료')),
  change_txt   TEXT,
  owner_org_id BIGINT REFERENCES cmm.organization,
  source_url   VARCHAR(500),
  UNIQUE (profile_nm, version_txt));
COMMENT ON TABLE  meta.profile IS '메타데이터 표준 판 — HealthDCAT-KR 개정 1판 = 1행 (dct:conformsTo). v0.2 profile + profile_version 통합 (표준이 사실상 하나라 두 표로 나눌 이유가 없음)';
COMMENT ON COLUMN meta.profile.profile_id IS '표준 판 일련번호';
COMMENT ON COLUMN meta.profile.profile_nm IS '표준 이름 (HealthDCAT-KR)';
COMMENT ON COLUMN meta.profile.version_txt IS '판 (원문에 판 표기 없으면 발행일, 예: 2026-07-30)';
COMMENT ON COLUMN meta.profile.released_dt IS '발행일';
COMMENT ON COLUMN meta.profile.status_cd IS '상태: 작성중 / 적용 / 종료';
COMMENT ON COLUMN meta.profile.change_txt IS '변경 내용';
COMMENT ON COLUMN meta.profile.owner_org_id IS '관리 기관 (FK, 의정원)';
COMMENT ON COLUMN meta.profile.source_url IS '원문 위치';

CREATE TABLE meta.attribute (
  attribute_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  attr_cd          VARCHAR(60)  NOT NULL UNIQUE,
  namespace_cd     VARCHAR(20)  NOT NULL DEFAULT 'HDCAT_KR' CHECK (namespace_cd IN ('HDCAT_KR','HDP_EXT')),
  class_cd         VARCHAR(20)  NOT NULL,
  rdf_property     VARCHAR(160) NOT NULL,
  en_nm            VARCHAR(100),
  label_ko         VARCHAR(160) NOT NULL,
  definition_txt   TEXT,
  meta_level_cd    VARCHAR(3)   NOT NULL DEFAULT 'LV1' CHECK (meta_level_cd IN ('LV1','LV2')),
  value_type_cd    VARCHAR(10)  NOT NULL CHECK (value_type_cd IN ('TEXT','NUM','DATE','PERIOD','URI','CODE','ORG','LINK')),
  is_repeatable    BOOLEAN      NOT NULL DEFAULT FALSE,
  code_set_id      BIGINT REFERENCES cmm.code_set,
  store_target_cd  VARCHAR(10)  NOT NULL DEFAULT 'VALUE' CHECK (store_target_cd IN ('VALUE','OFFERING','DATASET','VERSION','CATALOG','SYSTEM')),
  store_column_txt VARCHAR(160),
  common_note_txt  TEXT);
COMMENT ON TABLE  meta.attribute IS '속성 개념 — HealthDCAT-KR 항목과 포털 확장 항목. 표준 판이 바뀌어도 같은 개념은 같은 행 (판별 요구 수준은 profile_attribute)';
COMMENT ON COLUMN meta.attribute.attribute_id IS '속성 일련번호';
COMMENT ON COLUMN meta.attribute.attr_cd IS '속성 코드 (DS_TITLE 등 — 319 판정표 · ERD v2와 같은 코드)';
COMMENT ON COLUMN meta.attribute.namespace_cd IS '출처: HDCAT_KR(원문 항목) / HDP_EXT(포털 확장 — 의정원 정의서 등 원문에 없는 항목)';
COMMENT ON COLUMN meta.attribute.class_cd IS '클래스 (카탈로그 / 데이터셋 / 데이터서비스 / 배포 / 카탈로그 레코드 / 데이터상품 / 포털확장)';
COMMENT ON COLUMN meta.attribute.rdf_property IS 'RDF 속성명 (dct:title 등, 확장은 hdp:)';
COMMENT ON COLUMN meta.attribute.en_nm IS '영문 속성명 (원문)';
COMMENT ON COLUMN meta.attribute.label_ko IS '한글 라벨 (원문)';
COMMENT ON COLUMN meta.attribute.definition_txt IS '정의 (원문 설명)';
COMMENT ON COLUMN meta.attribute.meta_level_cd IS '수준: LV1 데이터셋 / LV2 항목';
COMMENT ON COLUMN meta.attribute.value_type_cd IS '값 형태 → metadata_value의 어느 칸에 넣는지';
COMMENT ON COLUMN meta.attribute.is_repeatable IS '여러 값 허용';
COMMENT ON COLUMN meta.attribute.code_set_id IS '선택지 코드 묶음 (CODE형, FK)';
COMMENT ON COLUMN meta.attribute.store_target_cd IS '저장 위치: VALUE(metadata_value) / OFFERING · DATASET · VERSION · CATALOG(해당 테이블 컬럼) / SYSTEM(시스템 생성) — ERD v2 store_target 계승';
COMMENT ON COLUMN meta.attribute.store_column_txt IS '컬럼 저장일 때 위치 (예: meta.offering.access_url)';
COMMENT ON COLUMN meta.attribute.common_note_txt IS '속성 공통 비고 — 거의 모든 데이터셋에 같은 비고(예: "포털 발급", "NDI 가입 후 발급")는 여기 한 번. 값의 비고에는 데이터셋마다 다른 내용만 (11/17 #2)';

CREATE TABLE meta.profile_attribute (
  profile_id      BIGINT      NOT NULL REFERENCES meta.profile,
  attribute_id    BIGINT      NOT NULL REFERENCES meta.attribute,
  requirement_cd  VARCHAR(4)  NOT NULL CHECK (requirement_cd IN ('필수','권장','선택')),
  display_no      INTEGER,
  is_active       BOOLEAN     NOT NULL DEFAULT TRUE,
  PRIMARY KEY (profile_id, attribute_id));
COMMENT ON TABLE  meta.profile_attribute IS '표준 판별 속성 구성 — 그 판에 어떤 속성이 몇 번째로, 어떤 요구 수준으로 있는지 (개정 시 이 표만 바뀜)';
COMMENT ON COLUMN meta.profile_attribute.profile_id IS '표준 판 (FK)';
COMMENT ON COLUMN meta.profile_attribute.attribute_id IS '속성 (FK)';
COMMENT ON COLUMN meta.profile_attribute.requirement_cd IS '요구 수준 (중개포털 기준): 필수 / 권장 / 선택';
COMMENT ON COLUMN meta.profile_attribute.display_no IS '표시 순서 (원문 순서)';
COMMENT ON COLUMN meta.profile_attribute.is_active IS '이 판에서 사용';

-- =====================================================================
-- meta · B. 원천
-- =====================================================================
CREATE TABLE meta.load_batch (
  batch_id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  batch_nm        VARCHAR(200) NOT NULL,
  upload_type_cd  VARCHAR(10)  NOT NULL CHECK (upload_type_cd IN ('초기적재','갱신','수정요청','신규접수','Agent')),
  source_type_cd  VARCHAR(10)  CHECK (source_type_cd IN ('목록','보고서','항목정의서','수기','Agent')),
  source_row_cnt  INTEGER, loaded_cnt INTEGER, held_cnt INTEGER,
  status_cd       VARCHAR(10)  NOT NULL CHECK (status_cd IN ('업로드','검증','승인','적용','반려')),
  applied_at      TIMESTAMP,
  created_at      TIMESTAMP NOT NULL DEFAULT now(), created_by VARCHAR(50));
COMMENT ON TABLE  meta.load_batch IS '적재 묶음 — 한 번에 올린 자료 = 작업 1회. 건수 대조(원본 = 적재 + 보류) 기록';
COMMENT ON COLUMN meta.load_batch.batch_id IS '적재 일련번호';
COMMENT ON COLUMN meta.load_batch.batch_nm IS '적재 이름';
COMMENT ON COLUMN meta.load_batch.upload_type_cd IS '유형: 초기적재 / 갱신 / 수정요청 / 신규접수 / Agent';
COMMENT ON COLUMN meta.load_batch.source_type_cd IS '원천 형태: 목록 / 보고서 / 항목정의서 / 수기 / Agent';
COMMENT ON COLUMN meta.load_batch.source_row_cnt IS '원본 행 수'; COMMENT ON COLUMN meta.load_batch.loaded_cnt IS '적재 행 수'; COMMENT ON COLUMN meta.load_batch.held_cnt IS '보류 행 수';
COMMENT ON COLUMN meta.load_batch.status_cd IS '상태: 업로드 / 검증 / 승인 / 적용 / 반려';
COMMENT ON COLUMN meta.load_batch.applied_at IS '서비스 반영 일시';
COMMENT ON COLUMN meta.load_batch.created_at IS '등록 일시'; COMMENT ON COLUMN meta.load_batch.created_by IS '등록자';

CREATE TABLE meta.source_doc (
  source_doc_id  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  batch_id       BIGINT REFERENCES meta.load_batch,
  org_id         BIGINT REFERENCES cmm.organization,
  file_nm        VARCHAR(500) NOT NULL,
  file_path      VARCHAR(1000),
  file_checksum  VARCHAR(64),
  doc_format_cd  VARCHAR(10),
  doc_kind_cd    VARCHAR(20),
  doc_yr         INTEGER,
  use_cd         VARCHAR(10) CHECK (use_cd IN ('주원천','보조','중복본','미사용')),
  UNIQUE (file_nm, file_checksum));
COMMENT ON TABLE  meta.source_doc IS '원천 문서 — 값의 근거 파일 (의정원 리스트, K-CURE 사업종료보고서, 보빅 ONE윈도우 양식, 의데중 카탈로그 PDF …)';
COMMENT ON COLUMN meta.source_doc.source_doc_id IS '원천 문서 일련번호';
COMMENT ON COLUMN meta.source_doc.batch_id IS '적재 묶음 (FK)';
COMMENT ON COLUMN meta.source_doc.org_id IS '작성 기관 (FK)';
COMMENT ON COLUMN meta.source_doc.file_nm IS '파일명 (그대로)';
COMMENT ON COLUMN meta.source_doc.file_path IS '보관 경로';
COMMENT ON COLUMN meta.source_doc.file_checksum IS '파일 체크섬 (SHA-256)';
COMMENT ON COLUMN meta.source_doc.doc_format_cd IS '원천 포맷 ID (319 정리 KF-1 등)';
COMMENT ON COLUMN meta.source_doc.doc_kind_cd IS '문서 종류 (목록 / 사업종료보고서 / 카탈로그 / 연계양식 / 항목정의서)';
COMMENT ON COLUMN meta.source_doc.doc_yr IS '문서 연도';
COMMENT ON COLUMN meta.source_doc.use_cd IS '활용 구분: 주원천 / 보조 / 중복본 / 미사용';

CREATE TABLE meta.guide (
  guide_cd      VARCHAR(10)  PRIMARY KEY,
  seq_txt       VARCHAR(20),
  category_nm   VARCHAR(40),
  org_id        BIGINT REFERENCES cmm.organization,
  program_nm    VARCHAR(200),
  title         VARCHAR(300) NOT NULL,
  difficulty_cd VARCHAR(40),
  intro_txt TEXT, scope_txt TEXT, format_txt TEXT, access_txt TEXT, linkage_txt TEXT, structure_txt TEXT, studies_txt TEXT,
  memo_txt      TEXT,
  old_titles    TEXT[],
  updated_at    TIMESTAMP);
COMMENT ON TABLE  meta.guide IS '자료집 (상세 안내 문서, 의정원 D-03) — 사람이 쓴 설명 문서. 여러 제공(offering)이 한 자료집을 공유';
COMMENT ON COLUMN meta.guide.guide_cd IS '자료집ID (G01~, 재사용 금지)';
COMMENT ON COLUMN meta.guide.seq_txt IS '목차 번호'; COMMENT ON COLUMN meta.guide.category_nm IS '분류'; COMMENT ON COLUMN meta.guide.org_id IS '기관 (FK)';
COMMENT ON COLUMN meta.guide.program_nm IS '상위 사업'; COMMENT ON COLUMN meta.guide.title IS '제목'; COMMENT ON COLUMN meta.guide.difficulty_cd IS '구득 난이도';
COMMENT ON COLUMN meta.guide.intro_txt IS '개요'; COMMENT ON COLUMN meta.guide.scope_txt IS '데이터 범위 및 최신성'; COMMENT ON COLUMN meta.guide.format_txt IS '데이터 형태 및 분석 환경';
COMMENT ON COLUMN meta.guide.access_txt IS '데이터 획득'; COMMENT ON COLUMN meta.guide.linkage_txt IS '데이터 결합'; COMMENT ON COLUMN meta.guide.structure_txt IS '구성(변수)';
COMMENT ON COLUMN meta.guide.studies_txt IS '관련 연구'; COMMENT ON COLUMN meta.guide.memo_txt IS '메모 (내부용)'; COMMENT ON COLUMN meta.guide.old_titles IS '옛 제목'; COMMENT ON COLUMN meta.guide.updated_at IS '수정 일시';

-- =====================================================================
-- meta · C. 카탈로그 · 데이터셋 · 제공 · 버전 · 값
-- =====================================================================
CREATE TABLE meta.catalog (
  catalog_id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  catalog_cd        VARCHAR(40)  NOT NULL UNIQUE,
  parent_catalog_id BIGINT REFERENCES meta.catalog,
  title             VARCHAR(300) NOT NULL,
  description_txt   TEXT,
  publisher_org_id  BIGINT NOT NULL REFERENCES cmm.organization,
  channel_cd        VARCHAR(10),
  homepage_url      VARCHAR(500),
  license_txt       VARCHAR(300),
  language_cd       VARCHAR(10) NOT NULL DEFAULT 'ko',
  spatial_txt       VARCHAR(100) DEFAULT '대한민국',
  theme_code_set_id BIGINT REFERENCES cmm.code_set,
  created_at        TIMESTAMP NOT NULL DEFAULT now(), updated_at TIMESTAMP);
COMMENT ON TABLE  meta.catalog IS '카탈로그 (dcat:Catalog) — 최상위 = 중개포털(발행 의정원, 11/3 확정), 하위 = 창구별 목록(공공 직접 · 보빅 · K-CURE · 의데중 컨소시엄)';
COMMENT ON COLUMN meta.catalog.catalog_id IS '카탈로그 일련번호'; COMMENT ON COLUMN meta.catalog.catalog_cd IS '카탈로그 코드';
COMMENT ON COLUMN meta.catalog.parent_catalog_id IS '상위 카탈로그'; COMMENT ON COLUMN meta.catalog.title IS '제목 (dct:title, 필수)';
COMMENT ON COLUMN meta.catalog.description_txt IS '설명 (dct:description, 필수)'; COMMENT ON COLUMN meta.catalog.publisher_org_id IS '발행기관 (dct:publisher, 필수)';
COMMENT ON COLUMN meta.catalog.channel_cd IS '창구 (공공직접 / 보빅 / K-CURE / 의데중)'; COMMENT ON COLUMN meta.catalog.homepage_url IS '홈페이지 (foaf:homepage)';
COMMENT ON COLUMN meta.catalog.license_txt IS '라이선스 (dct:license)'; COMMENT ON COLUMN meta.catalog.language_cd IS '언어 (dct:language)';
COMMENT ON COLUMN meta.catalog.spatial_txt IS '지리적 범위 (dct:spatial)'; COMMENT ON COLUMN meta.catalog.theme_code_set_id IS '분류체계 (dcat:themeTaxonomy)';
COMMENT ON COLUMN meta.catalog.created_at IS '최초 발행일 (dct:issued)'; COMMENT ON COLUMN meta.catalog.updated_at IS '최근 수정일 (dct:modified)';

CREATE TABLE meta.dataset (
  dataset_id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  dataset_cd         VARCHAR(40)  NOT NULL UNIQUE,
  parent_dataset_id  BIGINT REFERENCES meta.dataset,
  dataset_kind_cd    VARCHAR(10)  NOT NULL DEFAULT '단일' CHECK (dataset_kind_cd IN ('단일','시리즈','컬렉션','연도판','구성')),
  category_cd        VARCHAR(10)  NOT NULL CHECK (category_cd IN ('공공','임상','R&D')),
  dataset_type_cd    VARCHAR(20),
  lifecycle_cd       VARCHAR(10)  NOT NULL DEFAULT '운영' CHECK (lifecycle_cd IN ('운영','비공개','폐기')),
  current_version_id BIGINT,
  lv3_source_ref     VARCHAR(100),
  created_at         TIMESTAMP NOT NULL DEFAULT now(), created_by VARCHAR(50));
COMMENT ON TABLE  meta.dataset IS '데이터셋 (dcat:Dataset, 데이터 실체) — 창구와 무관한 데이터 그 자체. 같은 데이터가 여러 창구에 있어도 1행. 묶음은 상위 데이터셋으로 계층화';
COMMENT ON COLUMN meta.dataset.dataset_id IS '데이터셋 일련번호';
COMMENT ON COLUMN meta.dataset.dataset_cd IS '데이터셋 코드 (dct:identifier, 포털 발급 — 대표 제공의 의정원 리스트 ID를 그대로 씀)';
COMMENT ON COLUMN meta.dataset.parent_dataset_id IS '상위 데이터셋 (시리즈·컬렉션)';
COMMENT ON COLUMN meta.dataset.dataset_kind_cd IS '종류: 단일 / 시리즈(연도판 묶음) / 컬렉션(구성 묶음) / 연도판 / 구성';
COMMENT ON COLUMN meta.dataset.category_cd IS '구분: 공공 / 임상 / R&D (정의서 C-03 · 11/3 R&D 추가 방향)';
COMMENT ON COLUMN meta.dataset.dataset_type_cd IS '세부 유형 (임상 라이브러리 / Baseline DB / 암등록 / 공공 표본 / 레지스트리 …)';
COMMENT ON COLUMN meta.dataset.lifecycle_cd IS '상태: 운영 / 비공개 / 폐기';
COMMENT ON COLUMN meta.dataset.current_version_id IS '현재 적용 버전';
COMMENT ON COLUMN meta.dataset.lv3_source_ref IS 'Lv3 원천 연결 (예: agent:PNU:omop_cdm)';
COMMENT ON COLUMN meta.dataset.created_at IS '최초 발행일 (카탈로그 레코드 dct:issued)'; COMMENT ON COLUMN meta.dataset.created_by IS '등록자';

CREATE TABLE meta.offering (
  offering_id       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  offering_cd       VARCHAR(40)  NOT NULL UNIQUE,
  dataset_id        BIGINT       NOT NULL REFERENCES meta.dataset,
  catalog_id        BIGINT       NOT NULL REFERENCES meta.catalog,
  provider_type_cd  VARCHAR(4)   NOT NULL CHECK (provider_type_cd IN ('결합','단독','공통')),
  access_type_cd    VARCHAR(10)  NOT NULL DEFAULT 'LINK' CHECK (access_type_cd IN ('PORTAL','LINK')),
  access_url        VARCHAR(1000),
  apply_channel_nm  VARCHAR(200),
  apply_txt         TEXT,
  difficulty_cd     VARCHAR(40),
  irb_txt           VARCHAR(200),
  cost_txt          VARCHAR(200),
  restriction_txt   TEXT,
  guide_cd          VARCHAR(10) REFERENCES meta.guide,
  status_cd         VARCHAR(4)   NOT NULL DEFAULT '게시' CHECK (status_cd IN ('게시','보류','종료')),
  hold_reason_txt   TEXT,
  created_at        TIMESTAMP NOT NULL DEFAULT now(), created_by VARCHAR(50),
  updated_at        TIMESTAMP, updated_by VARCHAR(50));
COMMENT ON TABLE  meta.offering IS '제공 (창구별 제공 = 의정원 리스트 1행, dcat:Distribution 역할) — 어느 창구에서 어떤 유형으로, 어떻게 신청하는지. 검색 결과 카드 1장의 단위';
COMMENT ON COLUMN meta.offering.offering_id IS '제공 일련번호';
COMMENT ON COLUMN meta.offering.offering_cd IS '제공 코드 = 의정원 데이터셋ID (CD003, DS-026, k-62, 4-18 …)';
COMMENT ON COLUMN meta.offering.dataset_id IS '데이터셋 (FK) — 같은 데이터면 여러 제공이 한 데이터셋을 가리킴';
COMMENT ON COLUMN meta.offering.catalog_id IS '창구 카탈로그 (FK) — 창구(공공직접 / 보빅 / K-CURE / 의데중)는 카탈로그의 channel_cd (11/17 #6, 제공에 따로 두지 않음)';
COMMENT ON COLUMN meta.offering.provider_type_cd IS '제공유형: 결합 / 단독 / 공통 (D-01-04)';
COMMENT ON COLUMN meta.offering.access_type_cd IS '신청 방식: PORTAL(포털 신청) / LINK(창구로 연결) — 10/23·11/4';
COMMENT ON COLUMN meta.offering.access_url IS '접근 URL (dcat:accessURL, 신청절차 ''경로:'')';
COMMENT ON COLUMN meta.offering.apply_channel_nm IS '신청 창구 이름';
COMMENT ON COLUMN meta.offering.apply_txt IS '신청절차 원문 (D-01-18)';
COMMENT ON COLUMN meta.offering.difficulty_cd IS '구득 난이도'; COMMENT ON COLUMN meta.offering.irb_txt IS 'IRB'; COMMENT ON COLUMN meta.offering.cost_txt IS '비용';
COMMENT ON COLUMN meta.offering.restriction_txt IS '제한 정보';
COMMENT ON COLUMN meta.offering.guide_cd IS '자료집ID (D-01-20, FK)';
COMMENT ON COLUMN meta.offering.status_cd IS '게시 상태: 게시 / 보류 / 종료 (11/12 우선 게시 후 보정)';
COMMENT ON COLUMN meta.offering.hold_reason_txt IS '보류 사유';
COMMENT ON COLUMN meta.offering.created_at IS '등록 일시'; COMMENT ON COLUMN meta.offering.created_by IS '등록자';
COMMENT ON COLUMN meta.offering.updated_at IS '수정 일시'; COMMENT ON COLUMN meta.offering.updated_by IS '수정자';

CREATE TABLE meta.dataset_version (
  dataset_version_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  dataset_id         BIGINT      NOT NULL REFERENCES meta.dataset,
  version_no         INTEGER     NOT NULL,
  profile_id         BIGINT      NOT NULL REFERENCES meta.profile,
  batch_id           BIGINT      REFERENCES meta.load_batch,
  provider_org_id    BIGINT      NOT NULL REFERENCES cmm.organization,
  status_cd          VARCHAR(4)  NOT NULL CHECK (status_cd IN ('작성','검증','승인','반려','적용','종료')),
  reject_reason_txt  VARCHAR(500),
  sensitive_check    JSONB,
  valid_from_at      TIMESTAMP, valid_to_at TIMESTAMP,
  change_txt         TEXT,
  created_at TIMESTAMP NOT NULL DEFAULT now(), created_by VARCHAR(50),
  updated_at TIMESTAMP, updated_by VARCHAR(50),
  UNIQUE (dataset_id, version_no));
ALTER TABLE meta.dataset ADD CONSTRAINT fk_dataset_current FOREIGN KEY (current_version_id) REFERENCES meta.dataset_version DEFERRABLE INITIALLY DEFERRED;
COMMENT ON TABLE  meta.dataset_version IS '데이터셋 버전 — 그 시점 메타데이터 한 벌의 관리 정보(상태·유효기간·검사). 내용은 전부 metadata_value. 신청은 버전 번호로 기록(신청 시점 기준)';
COMMENT ON COLUMN meta.dataset_version.dataset_version_id IS '버전 일련번호'; COMMENT ON COLUMN meta.dataset_version.dataset_id IS '데이터셋 (FK)';
COMMENT ON COLUMN meta.dataset_version.version_no IS '버전 번호 (1부터)'; COMMENT ON COLUMN meta.dataset_version.profile_id IS '준수 표준 판 (dct:conformsTo)';
COMMENT ON COLUMN meta.dataset_version.batch_id IS '적재 묶음'; COMMENT ON COLUMN meta.dataset_version.provider_org_id IS '그 버전 당시 데이터 관리기관 (ERD v2 교훈: 기관 개편 대비 버전에 둠)';
COMMENT ON COLUMN meta.dataset_version.status_cd IS '상태 (adms:status): 작성 → 검증 → 승인/반려 → 적용 → 종료';
COMMENT ON COLUMN meta.dataset_version.reject_reason_txt IS '반려 사유'; COMMENT ON COLUMN meta.dataset_version.sensitive_check IS '민감정보 검사 결과 (등록·수정 시점, 11/4 즉시 알림)';
COMMENT ON COLUMN meta.dataset_version.valid_from_at IS '적용 시작'; COMMENT ON COLUMN meta.dataset_version.valid_to_at IS '적용 끝 (다음 버전 적용 시)';
COMMENT ON COLUMN meta.dataset_version.change_txt IS '변경 내용';
COMMENT ON COLUMN meta.dataset_version.created_at IS '등록 일시'; COMMENT ON COLUMN meta.dataset_version.created_by IS '등록자';
COMMENT ON COLUMN meta.dataset_version.updated_at IS '최근 수정일 (카탈로그 레코드 dct:modified)'; COMMENT ON COLUMN meta.dataset_version.updated_by IS '수정자';

CREATE TABLE meta.metadata_value (
  value_id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  dataset_version_id BIGINT      NOT NULL REFERENCES meta.dataset_version ON DELETE CASCADE,
  attribute_id       BIGINT      NOT NULL REFERENCES meta.attribute,
  offering_id        BIGINT      REFERENCES meta.offering,
  value_no           INTEGER     NOT NULL DEFAULT 1,
  lang_cd            VARCHAR(5)  NOT NULL DEFAULT 'ko',
  value_txt          TEXT,
  value_num          NUMERIC,
  value_dt           DATE,
  value_end_dt       DATE,
  value_uri          VARCHAR(1000),
  code_value_id      BIGINT REFERENCES cmm.code_value,
  org_id             BIGINT REFERENCES cmm.organization,
  raw_value          TEXT,
  origin_cd          VARCHAR(4)  CHECK (origin_cd IN ('원문','가공','제안','시스템')),
  fill_status_cd     VARCHAR(6)  NOT NULL DEFAULT '확보' CHECK (fill_status_cd IN ('확보','유추 가능','룰 정의','원본 필요','시스템 부여','해당 없음')),
  is_preferred       BOOLEAN     NOT NULL DEFAULT TRUE,
  review_cd          VARCHAR(4)  NOT NULL DEFAULT '미검토' CHECK (review_cd IN ('미검토','확인','수정','반려')),
  note_txt           TEXT,
  evidence_doc_id    BIGINT REFERENCES meta.source_doc,
  evidence_loc_txt   VARCHAR(500),
  evidence_quote_txt TEXT,
  created_at TIMESTAMP NOT NULL DEFAULT now(), created_by VARCHAR(50));
CREATE INDEX ix_mv_ver_attr ON meta.metadata_value (dataset_version_id, attribute_id);
CREATE INDEX ix_mv_offering ON meta.metadata_value (offering_id) WHERE offering_id IS NOT NULL;
COMMENT ON TABLE  meta.metadata_value IS '메타데이터 값 — 값 1개 = 1행 (모든 메타데이터 값의 유일한 원천). 값이 없어도 충족 상태 행을 둘 수 있음';
COMMENT ON COLUMN meta.metadata_value.value_id IS '값 일련번호';
COMMENT ON COLUMN meta.metadata_value.dataset_version_id IS '데이터셋 버전 (FK)';
COMMENT ON COLUMN meta.metadata_value.attribute_id IS '속성 (FK)';
COMMENT ON COLUMN meta.metadata_value.offering_id IS '이 값을 기술한 제공(창구) — 창구 문서의 값이면 채움, 데이터 공통 값이면 NULL (배포 클래스 속성도 여기)';
COMMENT ON COLUMN meta.metadata_value.value_no IS '값 순서 (반복 속성)';
COMMENT ON COLUMN meta.metadata_value.lang_cd IS '언어 (ko / en)';
COMMENT ON COLUMN meta.metadata_value.value_txt IS '값 — 글'; COMMENT ON COLUMN meta.metadata_value.value_num IS '값 — 숫자';
COMMENT ON COLUMN meta.metadata_value.value_dt IS '값 — 날짜(기간 시작)'; COMMENT ON COLUMN meta.metadata_value.value_end_dt IS '값 — 기간 끝';
COMMENT ON COLUMN meta.metadata_value.value_uri IS '값 — URI'; COMMENT ON COLUMN meta.metadata_value.code_value_id IS '값 — 코드 (FK)'; COMMENT ON COLUMN meta.metadata_value.org_id IS '값 — 기관 (FK)';
COMMENT ON COLUMN meta.metadata_value.raw_value IS '원문 그대로 (정리 전, ''약 367,000명'' 등)';
COMMENT ON COLUMN meta.metadata_value.origin_cd IS '값 출처: 원문 / 가공(규칙 변환) / 제안(AI·유추, 검증 필요) / 시스템';
COMMENT ON COLUMN meta.metadata_value.fill_status_cd IS '충족 상태 (319 판정 체계 — 원천 자료로 채울 수 있는 정도): 확보 / 유추 가능 / 룰 정의 / 원본 필요 / 시스템 부여 / 해당 없음. 값 칸이 비어 있으면 ''판정만 있고 아직 입력 안 됨''';
COMMENT ON COLUMN meta.metadata_value.is_preferred IS '대표값 여부 (같은 속성에 창구별 값이 여러 개일 때 화면 기본값)';
COMMENT ON COLUMN meta.metadata_value.review_cd IS '검토 상태: 미검토 / 확인 / 수정 / 반려';
COMMENT ON COLUMN meta.metadata_value.note_txt IS '비고 — 이 데이터셋에만 해당하는 내용 (수집 양식 ''비고'' 칸). 모든 데이터셋에 같은 비고는 meta.attribute.common_note_txt';
COMMENT ON COLUMN meta.metadata_value.evidence_doc_id IS '근거 문서 (FK meta.source_doc) — v0.2 value_evidence 흡수 (11/17 #1)';
COMMENT ON COLUMN meta.metadata_value.evidence_loc_txt IS '근거 위치 — 문서 안 위치 (예: p.15 요약표 수집기간 열, 데이터셋 시트 128행)';
COMMENT ON COLUMN meta.metadata_value.evidence_quote_txt IS '근거 구절 — 원문 그대로';
COMMENT ON COLUMN meta.metadata_value.created_at IS '등록 일시'; COMMENT ON COLUMN meta.metadata_value.created_by IS '등록자';

CREATE TABLE meta.dataset_match (
  match_id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  offering_id     BIGINT      NOT NULL REFERENCES meta.offering,
  target_dataset_id BIGINT    NOT NULL REFERENCES meta.dataset,
  match_type_cd   VARCHAR(10) NOT NULL CHECK (match_type_cd IN ('같은데이터','구성')),
  status_cd       VARCHAR(4)  NOT NULL DEFAULT '후보' CHECK (status_cd IN ('후보','확정','기각')),
  basis_txt       TEXT,
  decided_by      VARCHAR(50), decided_at TIMESTAMP,
  UNIQUE (offering_id, target_dataset_id));
COMMENT ON TABLE  meta.dataset_match IS '데이터셋 판정 대기열 — ''이 제공이 저 데이터셋과 같은 데이터인가'' 후보와 판정 기록. 확정되면 offering.dataset_id를 옮겨 구조에 반영';
COMMENT ON COLUMN meta.dataset_match.match_id IS '판정 일련번호'; COMMENT ON COLUMN meta.dataset_match.offering_id IS '제공 (FK)';
COMMENT ON COLUMN meta.dataset_match.target_dataset_id IS '같다고 볼 후보 데이터셋 (FK)'; COMMENT ON COLUMN meta.dataset_match.match_type_cd IS '유형: 같은데이터 / 구성(하위 데이터)';
COMMENT ON COLUMN meta.dataset_match.status_cd IS '상태: 후보 / 확정 / 기각'; COMMENT ON COLUMN meta.dataset_match.basis_txt IS '판단 근거';
COMMENT ON COLUMN meta.dataset_match.decided_by IS '판정자'; COMMENT ON COLUMN meta.dataset_match.decided_at IS '판정 일시';

-- =====================================================================
-- meta · D. 테이블 · 항목 (D-02 목록 ~ Lv2 항목정의서)
-- =====================================================================
CREATE TABLE meta.data_table (
  table_id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  dataset_version_id BIGINT      NOT NULL REFERENCES meta.dataset_version ON DELETE CASCADE,
  offering_id        BIGINT      REFERENCES meta.offering,
  table_no           INTEGER     NOT NULL,
  table_nm           VARCHAR(200),
  table_ko_nm        VARCHAR(300) NOT NULL,
  detail_level_cd    VARCHAR(10) NOT NULL DEFAULT '목록' CHECK (detail_level_cd IN ('목록','항목정의서')),
  is_combined        BOOLEAN, is_solo BOOLEAN,
  start_yr INTEGER, end_yr INTEGER, min_dt DATE, max_dt DATE,
  patient_cnt BIGINT, row_cnt BIGINT, column_cnt INTEGER,
  base_date_col      VARCHAR(100),
  description_txt    TEXT,
  source_doc_id      BIGINT REFERENCES meta.source_doc,
  UNIQUE (dataset_version_id, offering_id, table_no));
COMMENT ON TABLE  meta.data_table IS '데이터 테이블 — 의정원 D-02 제공 테이블 목록(목록 수준)부터 Lv2 항목정의서(항목 수준)까지 한 표. 항목이 붙으면 detail_level=항목정의서';
COMMENT ON COLUMN meta.data_table.table_id IS '테이블 일련번호'; COMMENT ON COLUMN meta.data_table.dataset_version_id IS '데이터셋 버전 (FK)';
COMMENT ON COLUMN meta.data_table.offering_id IS '이 목록을 기술한 제공 (D-02는 의정원 리스트 ID 단위)'; COMMENT ON COLUMN meta.data_table.table_no IS '순번';
COMMENT ON COLUMN meta.data_table.table_nm IS '테이블명 (영문, 없으면 NULL)'; COMMENT ON COLUMN meta.data_table.table_ko_nm IS '테이블명 (국문)';
COMMENT ON COLUMN meta.data_table.detail_level_cd IS '수준: 목록(D-02) / 항목정의서(Lv2, data_element 있음)';
COMMENT ON COLUMN meta.data_table.is_combined IS '결합 제공'; COMMENT ON COLUMN meta.data_table.is_solo IS '단독 제공';
COMMENT ON COLUMN meta.data_table.start_yr IS '시작연도'; COMMENT ON COLUMN meta.data_table.end_yr IS '종료연도';
COMMENT ON COLUMN meta.data_table.min_dt IS '데이터 최소 일자'; COMMENT ON COLUMN meta.data_table.max_dt IS '데이터 최대 일자';
COMMENT ON COLUMN meta.data_table.patient_cnt IS '환자 수'; COMMENT ON COLUMN meta.data_table.row_cnt IS '행 수 (데이터셋 전체 행 = 합계)'; COMMENT ON COLUMN meta.data_table.column_cnt IS '컬럼 수';
COMMENT ON COLUMN meta.data_table.base_date_col IS '기준일자 컬럼'; COMMENT ON COLUMN meta.data_table.description_txt IS '설명 (D-02 비고)'; COMMENT ON COLUMN meta.data_table.source_doc_id IS '근거 문서';

CREATE TABLE meta.data_element (
  element_id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  table_id        BIGINT       NOT NULL REFERENCES meta.data_table ON DELETE CASCADE,
  element_no      INTEGER,
  column_nm       VARCHAR(100) NOT NULL,
  column_ko_nm    VARCHAR(200),
  description_txt TEXT,
  data_type_txt   VARCHAR(50),
  sample_value    TEXT,
  is_provided     BOOLEAN,
  code_set_id     BIGINT REFERENCES cmm.code_set,
  code_link_cd    VARCHAR(10) CHECK (code_link_cd IN ('원문','이름매칭','수작업')),
  std_code_value_id BIGINT REFERENCES cmm.code_value,
  unit_txt        VARCHAR(40),
  null_ratio      NUMERIC(6,4),
  distinct_cnt    BIGINT,
  min_value       VARCHAR(200),
  max_value       VARCHAR(200),
  top_values      JSONB,
  profiled_at     TIMESTAMP,
  UNIQUE (table_id, column_nm));
COMMENT ON TABLE  meta.data_element IS '데이터 항목 (Lv2) — 항목정의서 1행. 코드형 항목은 코드 묶음(내부) 또는 외부 표준 체계와 연결. Agent가 보낸 항목 통계도 여기 (v0.2 hdp.tb_data_element 흡수)';
COMMENT ON COLUMN meta.data_element.element_id IS '항목 일련번호'; COMMENT ON COLUMN meta.data_element.table_id IS '테이블 (FK)'; COMMENT ON COLUMN meta.data_element.element_no IS '순번';
COMMENT ON COLUMN meta.data_element.column_nm IS '컬럼명'; COMMENT ON COLUMN meta.data_element.column_ko_nm IS '한글명'; COMMENT ON COLUMN meta.data_element.description_txt IS '설명';
COMMENT ON COLUMN meta.data_element.data_type_txt IS '데이터 형식'; COMMENT ON COLUMN meta.data_element.sample_value IS '예시 값'; COMMENT ON COLUMN meta.data_element.is_provided IS '제공 여부';
COMMENT ON COLUMN meta.data_element.code_set_id IS '코드 그룹 (내부 코드표 또는 외부 표준 — KCD·LOINC …)';
COMMENT ON COLUMN meta.data_element.code_link_cd IS '코드 연결 방법: 원문 / 이름매칭 / 수작업';
COMMENT ON COLUMN meta.data_element.std_code_value_id IS '표준용어 (cmm.code_value, 컬럼명 패턴 자동 매칭)';
COMMENT ON COLUMN meta.data_element.unit_txt IS '단위';
COMMENT ON COLUMN meta.data_element.null_ratio IS '빈 값 비율 (Agent 프로파일링)'; COMMENT ON COLUMN meta.data_element.distinct_cnt IS '고유값 수';
COMMENT ON COLUMN meta.data_element.min_value IS '최솟값'; COMMENT ON COLUMN meta.data_element.max_value IS '최댓값';
COMMENT ON COLUMN meta.data_element.top_values IS '많이 나온 값 (상위 N, 개인정보 마스킹)'; COMMENT ON COLUMN meta.data_element.profiled_at IS '프로파일링 일시';

CREATE TABLE meta.quality_result (
  quality_id    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  dataset_version_id BIGINT NOT NULL REFERENCES meta.dataset_version ON DELETE CASCADE,
  table_id      BIGINT REFERENCES meta.data_table,
  element_id    BIGINT REFERENCES meta.data_element,
  rule_cd       VARCHAR(40) NOT NULL,
  checked_cnt   BIGINT, error_cnt BIGINT, error_ratio NUMERIC(7,4),
  run_at        TIMESTAMP NOT NULL DEFAULT now());
COMMENT ON TABLE  meta.quality_result IS '데이터 품질 진단 결과 — 데이터셋 버전(필요하면 테이블·항목) × 규칙 1행. Agent가 보낸 진단 결과 (v0.2 tb_dq_result)';
COMMENT ON COLUMN meta.quality_result.quality_id IS '일련번호'; COMMENT ON COLUMN meta.quality_result.dataset_version_id IS '데이터셋 버전 (FK)';
COMMENT ON COLUMN meta.quality_result.table_id IS '테이블 (FK)'; COMMENT ON COLUMN meta.quality_result.element_id IS '항목 (FK)';
COMMENT ON COLUMN meta.quality_result.rule_cd IS '진단 규칙 — 코드 그룹 QUALITY_RULE의 코드 (규칙 이름·유형은 코드 쪽에, 11/17 #7)';
COMMENT ON COLUMN meta.quality_result.checked_cnt IS '검사 건수'; COMMENT ON COLUMN meta.quality_result.error_cnt IS '오류 건수'; COMMENT ON COLUMN meta.quality_result.error_ratio IS '오류율';
COMMENT ON COLUMN meta.quality_result.run_at IS '진단 일시';

CREATE TABLE meta.feedback (
  feedback_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  offering_id   BIGINT REFERENCES meta.offering,
  scope_txt     VARCHAR(200) NOT NULL,
  content_txt   TEXT NOT NULL,
  status_cd     VARCHAR(4) NOT NULL DEFAULT '접수' CHECK (status_cd IN ('접수','검토','반영','반려')),
  handled_txt   TEXT,
  created_at    TIMESTAMP NOT NULL DEFAULT now(), handled_at TIMESTAMP, handled_by VARCHAR(50));
COMMENT ON TABLE  meta.feedback IS '수정 요청 (U-02) — 화면에서 남긴 ''틀렸어요'' 메모. 고치는 대상이 메타데이터라 meta로 옮김. 반영하면 cmm.audit_log.feedback_id로 연결';
COMMENT ON COLUMN meta.feedback.feedback_id IS '일련번호'; COMMENT ON COLUMN meta.feedback.offering_id IS '제공 (FK)'; COMMENT ON COLUMN meta.feedback.scope_txt IS '요청 위치';
COMMENT ON COLUMN meta.feedback.content_txt IS '내용'; COMMENT ON COLUMN meta.feedback.status_cd IS '상태: 접수 / 검토 / 반영 / 반려'; COMMENT ON COLUMN meta.feedback.handled_txt IS '처리 내용';
COMMENT ON COLUMN meta.feedback.created_at IS '요청 일시'; COMMENT ON COLUMN meta.feedback.handled_at IS '처리 일시'; COMMENT ON COLUMN meta.feedback.handled_by IS '처리자';

-- =====================================================================
-- srch · Lv1 검색
-- =====================================================================
CREATE TABLE srch.search_doc (
  offering_id        BIGINT PRIMARY KEY REFERENCES meta.offering,
  dataset_id         BIGINT NOT NULL REFERENCES meta.dataset,
  dataset_version_id BIGINT NOT NULL,
  offering_cd        VARCHAR(40)  NOT NULL UNIQUE,
  title              VARCHAR(500) NOT NULL,
  org_id             BIGINT, org_nm VARCHAR(200),
  provider_type_cd   VARCHAR(4), category_cd VARCHAR(10), channel_cd VARCHAR(10),
  themes             TEXT[], keywords TEXT[],
  description_txt    TEXT, item_info_txt TEXT, table_names_txt TEXT, note_txt TEXT,
  period_start_yr    INTEGER, period_end_yr INTEGER, period_txt VARCHAR(200), period_yrs INTEGER[],
  apply_channel_nm   VARCHAR(200), apply_txt TEXT, difficulty_cd VARCHAR(40), irb_txt VARCHAR(200), cost_txt VARCHAR(200),
  table_cnt          INTEGER, paper_cnt INTEGER NOT NULL DEFAULT 0, patient_txt VARCHAR(500),
  updated_raw        VARCHAR(50), updated_norm VARCHAR(20), update_cycle_txt VARCHAR(50),
  search_level_cd    VARCHAR(3) NOT NULL DEFAULT 'LV1',
  same_data_cnt      INTEGER NOT NULL DEFAULT 1,
  view_cnt           BIGINT  NOT NULL DEFAULT 0,
  apply_cnt          BIGINT  NOT NULL DEFAULT 0,
  persons_num        NUMERIC, records_num NUMERIC,
  lv2_txt            TEXT,
  embedding          REAL[], embed_model_nm VARCHAR(100),
  refreshed_at       TIMESTAMP NOT NULL DEFAULT now());
COMMENT ON TABLE  srch.search_doc IS '검색 문서 — 제공 1개 = 검색 결과 카드 1장 (의정원 355 기준선). 원본 아님: 버전 적용·승인 후 재생성. 검색 엔진 색인의 원천';
COMMENT ON COLUMN srch.search_doc.offering_id IS '제공 (PK, FK)'; COMMENT ON COLUMN srch.search_doc.dataset_id IS '데이터셋 — 같은 데이터 묶어 보기용'; COMMENT ON COLUMN srch.search_doc.dataset_version_id IS '적용 버전';
COMMENT ON COLUMN srch.search_doc.offering_cd IS '데이터셋ID(의정원) — 검색 대상 1점'; COMMENT ON COLUMN srch.search_doc.title IS '데이터명 — 5점';
COMMENT ON COLUMN srch.search_doc.org_id IS '기관'; COMMENT ON COLUMN srch.search_doc.org_nm IS '기관명 — 5점 · 공급기관 필터';
COMMENT ON COLUMN srch.search_doc.provider_type_cd IS '제공유형 — 1점 · 카드 배지'; COMMENT ON COLUMN srch.search_doc.category_cd IS '구분 공공/임상/R&D — 필터 ''구분'''; COMMENT ON COLUMN srch.search_doc.channel_cd IS '창구 (카탈로그에서 복사)';
COMMENT ON COLUMN srch.search_doc.themes IS '주제 — 필터 ''주제'''; COMMENT ON COLUMN srch.search_doc.keywords IS '주요 키워드 — 4점';
COMMENT ON COLUMN srch.search_doc.description_txt IS '데이터 소개 — 2점'; COMMENT ON COLUMN srch.search_doc.item_info_txt IS '항목정보 — 2점';
COMMENT ON COLUMN srch.search_doc.table_names_txt IS '테이블명 영·국문 — 1점'; COMMENT ON COLUMN srch.search_doc.note_txt IS '비고 — 1점';
COMMENT ON COLUMN srch.search_doc.period_start_yr IS '수집 시작연도'; COMMENT ON COLUMN srch.search_doc.period_end_yr IS '수집 종료연도';
COMMENT ON COLUMN srch.search_doc.period_txt IS '수집기간 표시 — 1점'; COMMENT ON COLUMN srch.search_doc.period_yrs IS '수집 연도 전체 (연도 검색 S-02)';
COMMENT ON COLUMN srch.search_doc.apply_channel_nm IS '신청 창구'; COMMENT ON COLUMN srch.search_doc.apply_txt IS '신청절차 원문'; COMMENT ON COLUMN srch.search_doc.difficulty_cd IS '난이도';
COMMENT ON COLUMN srch.search_doc.irb_txt IS 'IRB'; COMMENT ON COLUMN srch.search_doc.cost_txt IS '비용'; COMMENT ON COLUMN srch.search_doc.table_cnt IS '테이블 수';
COMMENT ON COLUMN srch.search_doc.paper_cnt IS '공개 논문 수 (데이터셋 기준)'; COMMENT ON COLUMN srch.search_doc.patient_txt IS '환자 수 원문';
COMMENT ON COLUMN srch.search_doc.updated_raw IS '최종 업데이트 원문'; COMMENT ON COLUMN srch.search_doc.updated_norm IS '최종 업데이트 정규화 (최신순)'; COMMENT ON COLUMN srch.search_doc.update_cycle_txt IS '업데이트 주기';
COMMENT ON COLUMN srch.search_doc.search_level_cd IS '검색 가능 수준 LV1 / LV2 / LV3'; COMMENT ON COLUMN srch.search_doc.same_data_cnt IS '같은 데이터의 제공 수 (2 이상이면 ''다른 창구에도 있음'' 표시)';
COMMENT ON COLUMN srch.search_doc.view_cnt IS '조회수 (ndi:viewCnt) — 재생성 시 이용 기록(cmm.event_log)에서 다시 셈';
COMMENT ON COLUMN srch.search_doc.apply_cnt IS '신청 버튼 수 — 이용 기록에서 셈'; COMMENT ON COLUMN srch.search_doc.persons_num IS '고유 대상자 수 (DS_NUMBEROFUNIQUEINDIVIDUALS) — 카드 표시';
COMMENT ON COLUMN srch.search_doc.records_num IS '전체 행 수 (DS_NUMBEROFRECORDS)'; COMMENT ON COLUMN srch.search_doc.lv2_txt IS 'Lv2 항목 이름 모음 (항목정의서 수준 테이블) — 2점'; COMMENT ON COLUMN srch.search_doc.embedding IS '의미검색 벡터 (하이브리드 검색, ERD v2 계승) — 버전이 같으면 재생성해도 유지';
COMMENT ON COLUMN srch.search_doc.embed_model_nm IS '임베딩 모델'; COMMENT ON COLUMN srch.search_doc.refreshed_at IS '재생성 일시';

CREATE TABLE srch.search_weight (
  field_cd      VARCHAR(20)  PRIMARY KEY,
  field_nm      VARCHAR(100) NOT NULL,
  weight_num    NUMERIC(4,1) NOT NULL);
COMMENT ON TABLE  srch.search_weight IS '검색 칸 점수 (S-04) — 칸마다 1행 (약 5행). 바꾸면 그 행만 고치고 이력은 cmm.audit_log, 바꾼 뒤 안전 갱신(시험) 실행 (11/17 #4)';
COMMENT ON COLUMN srch.search_weight.field_cd IS '검색 칸 (title / org / keywords / description / others)';
COMMENT ON COLUMN srch.search_weight.field_nm IS '칸 이름'; COMMENT ON COLUMN srch.search_weight.weight_num IS '점수';

CREATE TABLE srch.refresh_run (
  refresh_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  scope_txt      VARCHAR(200) NOT NULL,
  dataset_ids    BIGINT[],
  trigger_txt    VARCHAR(200),
  started_at     TIMESTAMP    NOT NULL DEFAULT clock_timestamp(),
  finished_at    TIMESTAMP,
  status_cd      VARCHAR(4)   NOT NULL CHECK (status_cd IN ('반영','보류','실패','시험')),
  doc_cnt        INTEGER,
  pass_cnt       INTEGER,
  fail_cnt       INTEGER,
  fail_cases     TEXT[],
  fail_txt       TEXT,
  is_forced      BOOLEAN      NOT NULL DEFAULT FALSE,
  requested_by   VARCHAR(50),
  error_txt      TEXT,
  resolved_txt   TEXT,
  resolved_by    VARCHAR(50),
  resolved_at    TIMESTAMP);
CREATE INDEX ix_refresh_status ON srch.refresh_run (status_cd, started_at);
COMMENT ON TABLE  srch.refresh_run IS '검색 문서 갱신·시험 기록 — 갱신(또는 시험만) 1회 1행. 시험(차단 케이스) 통과 시에만 반영, 실패 시 보류·알림. 케이스별 결과는 실패한 것만 fail_txt에 (v0.2 test_run 흡수, 11/17 #3)';
COMMENT ON COLUMN srch.refresh_run.refresh_id IS '갱신 일련번호'; COMMENT ON COLUMN srch.refresh_run.scope_txt IS '범위 (전체 / 데이터셋 n건 / 시험만)';
COMMENT ON COLUMN srch.refresh_run.dataset_ids IS '갱신 대상 데이터셋 (NULL = 전체)'; COMMENT ON COLUMN srch.refresh_run.trigger_txt IS '계기 (승인·야간 배치·적재·점수 변경)';
COMMENT ON COLUMN srch.refresh_run.started_at IS '시작 일시'; COMMENT ON COLUMN srch.refresh_run.finished_at IS '종료 일시';
COMMENT ON COLUMN srch.refresh_run.status_cd IS '결과: 반영(시험 통과·적용) / 보류(차단 케이스 실패 — 화면은 이전 그대로) / 실패(오류) / 시험(시험만 실행, 검색 문서 그대로)';
COMMENT ON COLUMN srch.refresh_run.doc_cnt IS '새로 만든 검색 문서 행 수'; COMMENT ON COLUMN srch.refresh_run.pass_cnt IS '통과 케이스 수';
COMMENT ON COLUMN srch.refresh_run.fail_cnt IS '실패 케이스 수 (참고 케이스 포함)'; COMMENT ON COLUMN srch.refresh_run.fail_cases IS '실패 케이스 코드';
COMMENT ON COLUMN srch.refresh_run.fail_txt IS '실패 내용 — 케이스마다 한 줄: TC-03 ''당뇨'' 기대 12 → 실제 11 · 빠짐 D0123 · 추가 D0301 (빠짐·추가 ID는 각 10개까지, 넘으면 "외 n건")';
COMMENT ON COLUMN srch.refresh_run.is_forced IS '강제 반영 여부 (실패를 알고도 담당자가 반영)'; COMMENT ON COLUMN srch.refresh_run.requested_by IS '요청자';
COMMENT ON COLUMN srch.refresh_run.error_txt IS '오류 메시지'; COMMENT ON COLUMN srch.refresh_run.resolved_txt IS '보류 처리 내용 (정답지 수정 / 원인 수정 후 재실행)';
COMMENT ON COLUMN srch.refresh_run.resolved_by IS '처리자'; COMMENT ON COLUMN srch.refresh_run.resolved_at IS '처리 일시';

CREATE TABLE srch.test_case (
  case_cd       VARCHAR(20)  PRIMARY KEY,
  case_type_cd  VARCHAR(4)   NOT NULL CHECK (case_type_cd IN ('인수','회귀','품질')),
  query_txt     VARCHAR(200) NOT NULL,
  filters       JSONB,
  expected_cnt  INTEGER,
  expected_cds  TEXT[],
  source_txt    VARCHAR(200),
  snapshot_cd   VARCHAR(40),
  agreed_dt     DATE,
  is_active     BOOLEAN NOT NULL DEFAULT TRUE,
  is_blocking   BOOLEAN NOT NULL DEFAULT TRUE,
  note_txt      TEXT);
COMMENT ON TABLE  srch.test_case IS '검색 시험 정답지 — 건수·데이터셋ID 목록 (순서는 판정 안 함). 실행 결과는 srch.refresh_run';
COMMENT ON COLUMN srch.test_case.case_cd IS '케이스 코드'; COMMENT ON COLUMN srch.test_case.case_type_cd IS '유형: 인수 / 회귀 / 품질';
COMMENT ON COLUMN srch.test_case.query_txt IS '검색어'; COMMENT ON COLUMN srch.test_case.filters IS '필터';
COMMENT ON COLUMN srch.test_case.expected_cnt IS '기대 건수'; COMMENT ON COLUMN srch.test_case.expected_cds IS '기대 데이터셋ID 목록';
COMMENT ON COLUMN srch.test_case.source_txt IS '근거 (E 시트 No.1 등)'; COMMENT ON COLUMN srch.test_case.snapshot_cd IS '기준 데이터 스냅샷';
COMMENT ON COLUMN srch.test_case.agreed_dt IS '의정원 합의일'; COMMENT ON COLUMN srch.test_case.is_active IS '사용 여부'; COMMENT ON COLUMN srch.test_case.is_blocking IS '차단 여부 — TRUE면 실패 시 반영 보류, FALSE면 결과만 기록(확인 중인 케이스)'; COMMENT ON COLUMN srch.test_case.note_txt IS '비고';

-- =====================================================================
-- rsch · 연구정보 (v0.3 재설계 — 논문 판정 시범 11/17 결과 반영)
-- =====================================================================
CREATE TABLE rsch.document (
  document_id    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  source_cd      VARCHAR(10)  NOT NULL,
  source_key     VARCHAR(100) NOT NULL,
  doc_type_cd    VARCHAR(10)  NOT NULL DEFAULT '논문',
  title          TEXT         NOT NULL,
  title_en       TEXT,
  abstract_txt   TEXT,
  venue_nm       VARCHAR(300),
  pub_yr         INTEGER,
  pub_dt         DATE,
  doi            VARCHAR(200),
  url            VARCHAR(1000),
  lang_cd        VARCHAR(5),
  keywords       TEXT[],
  pub_types      TEXT[],
  is_retracted   BOOLEAN NOT NULL DEFAULT FALSE,
  summary_ko     TEXT,
  author_cnt     INTEGER,
  embedding      REAL[],
  embed_model_nm VARCHAR(100),
  alt_keys       TEXT[],
  collected_at   TIMESTAMP NOT NULL DEFAULT now(),
  UNIQUE (source_cd, source_key));
CREATE UNIQUE INDEX ux_document_doi ON rsch.document (lower(doi)) WHERE doi IS NOT NULL;
CREATE INDEX ix_document_alt_keys ON rsch.document USING gin (alt_keys);
COMMENT ON TABLE  rsch.document IS '문서 — 논문(PubMed·KCI)과 지식베이스 문서를 한 표에 (v0.2 rsch.publication + hdp.tb_kb_document 통합). 대량 수집 원본(pmd)은 외부 DB로 두고 직접 참조하지 않음';
COMMENT ON COLUMN rsch.document.document_id IS '문서 일련번호';
COMMENT ON COLUMN rsch.document.source_cd IS '출처 — 코드 그룹 DOC_SOURCE (PUBMED / KCI / NTIS / DOI / URL / 파일 …). 새 출처는 코드 한 줄 추가 (11/17 #8). 기본값 없음 — 적재 때 반드시 지정 (11/18 #18)';
COMMENT ON COLUMN rsch.document.source_key IS '출처 키 (PMID · KCI 논문ID · 과제번호 …)';
COMMENT ON COLUMN rsch.document.doc_type_cd IS '문서 유형 — 코드 그룹 DOC_TYPE (논문 / 연구과제 / 보고서 / 지침 / 기타)';
COMMENT ON COLUMN rsch.document.title IS '제목 (원문 그대로 — PubMed 영문, KCI 대부분 국문)';
COMMENT ON COLUMN rsch.document.title_en IS '영문 제목 — 원문 제목이 영문이 아닐 때만 (KCI 등). 같은 논문 판정(DOI 없을 때 영문 제목+연도)과 화면 병기에 사용 (11/18 #18)';
COMMENT ON COLUMN rsch.document.abstract_txt IS '초록 (판정 근거 자료)';
COMMENT ON COLUMN rsch.document.venue_nm IS '발행처 — 논문은 학술지, 연구과제는 사업명, 보고서는 발행 기관 (11/17 #11)';
COMMENT ON COLUMN rsch.document.pub_yr IS '발행 연도'; COMMENT ON COLUMN rsch.document.pub_dt IS '발행일';
COMMENT ON COLUMN rsch.document.doi IS 'DOI — 같으면 같은 문서 (유일). DOI가 없으면 영문 제목(소문자·공백·기호 제거) + 발행 연도로 같은 문서 판단 — 적재 코드에서 (11/17 #10)'; COMMENT ON COLUMN rsch.document.url IS '원문 주소';
COMMENT ON COLUMN rsch.document.lang_cd IS '언어 (ISO 639-1: en · ko …, 출처 값은 적재 때 변환)'; COMMENT ON COLUMN rsch.document.keywords IS '키워드';
COMMENT ON COLUMN rsch.document.pub_types IS '출판 유형 (출처 원문 값 — PubMed PublicationType 등. 없는 출처(KCI)는 비움. 종설·사례보고 거르기 규칙에 사용)';
COMMENT ON COLUMN rsch.document.is_retracted IS '철회 여부';
COMMENT ON COLUMN rsch.document.summary_ko IS '한 줄 요약 (AI)';
COMMENT ON COLUMN rsch.document.author_cnt IS '저자 수';
COMMENT ON COLUMN rsch.document.embedding IS '의미 검색용 벡터 (지식베이스·연구계획서 인용 검색)';
COMMENT ON COLUMN rsch.document.embed_model_nm IS '벡터 모델';
COMMENT ON COLUMN rsch.document.alt_keys IS '다른 출처 키 — 여러 소스의 같은 논문을 한 행으로 합칠 때 나머지 출처 키 (예: {KCI:ART002812345}). 재수집 때 "이미 있는 논문" 판단 (11/17 #12)';
COMMENT ON COLUMN rsch.document.collected_at IS '수집 일시';

CREATE TABLE rsch.researcher (
  researcher_id  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  researcher_key VARCHAR(100) NOT NULL UNIQUE,
  display_nm     VARCHAR(300) NOT NULL,
  orcid          VARCHAR(19),
  main_org_nms   TEXT[],
  paper_cnt INTEGER NOT NULL DEFAULT 0, first_cnt INTEGER NOT NULL DEFAULT 0, last_cnt INTEGER NOT NULL DEFAULT 0,
  refreshed_at   TIMESTAMP NOT NULL DEFAULT now());
COMMENT ON TABLE  rsch.researcher IS '연구자 (R-01) — 게시 논문 저자를 사람 단위로 묶은 결과 (재생성)';
COMMENT ON COLUMN rsch.researcher.researcher_id IS '연구자 일련번호'; COMMENT ON COLUMN rsch.researcher.researcher_key IS '연구자키 (R-10 규칙)';
COMMENT ON COLUMN rsch.researcher.display_nm IS '대표 이름'; COMMENT ON COLUMN rsch.researcher.orcid IS '대표 ORCID'; COMMENT ON COLUMN rsch.researcher.main_org_nms IS '주요 기관 (최대 3)';
COMMENT ON COLUMN rsch.researcher.paper_cnt IS '게시 논문 수'; COMMENT ON COLUMN rsch.researcher.first_cnt IS '제1저자 편수'; COMMENT ON COLUMN rsch.researcher.last_cnt IS '교신저자 편수';
COMMENT ON COLUMN rsch.researcher.refreshed_at IS '재생성 일시';

CREATE TABLE rsch.document_author (
  document_id     BIGINT NOT NULL REFERENCES rsch.document ON DELETE CASCADE,
  author_no       INTEGER NOT NULL,
  full_nm         VARCHAR(300), short_nm VARCHAR(200),
  orcid           VARCHAR(19),
  affiliation_txt TEXT,
  org_id          BIGINT REFERENCES cmm.organization,
  org_nm          VARCHAR(200),
  researcher_id   BIGINT REFERENCES rsch.researcher,
  PRIMARY KEY (document_id, author_no));
COMMENT ON TABLE  rsch.document_author IS '문서 저자 (A-01) — 논문 × 저자 1행. 소속 원문은 그대로, 표준 기관은 org_id';
COMMENT ON COLUMN rsch.document_author.document_id IS '문서 (FK)'; COMMENT ON COLUMN rsch.document_author.author_no IS '저자 순번';
COMMENT ON COLUMN rsch.document_author.full_nm IS '이름 (원문)'; COMMENT ON COLUMN rsch.document_author.short_nm IS '약칭 (Kim J)';
COMMENT ON COLUMN rsch.document_author.orcid IS 'ORCID'; COMMENT ON COLUMN rsch.document_author.affiliation_txt IS '소속 원문';
COMMENT ON COLUMN rsch.document_author.org_id IS '표준 기관 (FK)'; COMMENT ON COLUMN rsch.document_author.org_nm IS '기관 표시명';
COMMENT ON COLUMN rsch.document_author.researcher_id IS '연구자 (FK, 재생성)';

CREATE TABLE rsch.search_query (
  query_id       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  query_cd       VARCHAR(40)  NOT NULL,
  query_set_cd   VARCHAR(20)  NOT NULL,
  source_cd      VARCHAR(10)  NOT NULL,
  author_cd      VARCHAR(10)  NOT NULL DEFAULT '포털' CHECK (author_cd IN ('포털','의정원','사람')),
  dataset_ids    BIGINT[]     NOT NULL,
  query_txt      TEXT         NOT NULL,
  spec_json      JSONB,
  build_log      JSONB,
  alloc_rule_cd  VARCHAR(20),
  criteria_txt   TEXT,
  period_from_yr INTEGER, period_to_yr INTEGER,
  hit_cnt        INTEGER,
  run_at         TIMESTAMP,
  is_active      BOOLEAN NOT NULL DEFAULT TRUE,
  UNIQUE (query_set_cd, source_cd, query_cd));
COMMENT ON TABLE  rsch.search_query IS '논문 검색식 — 검색식 한 벌(버전) 안에서 데이터(계열)마다 1행. 규칙으로 만든 근거(build_log)까지 남겨 재현 가능하게 (v0.2 pub_query 대체)';
COMMENT ON COLUMN rsch.search_query.query_id IS '검색식 일련번호';
COMMENT ON COLUMN rsch.search_query.query_cd IS '검색식 코드 (KNHANES · NHIS · H_4-18 …)';
COMMENT ON COLUMN rsch.search_query.query_set_cd IS '검색식 벌 (의정원_1007 · v1 · v2c …)';
COMMENT ON COLUMN rsch.search_query.source_cd IS '검색하는 출처 (코드 그룹 DOC_SOURCE) — 소스마다 검색 문법이 달라 같은 데이터라도 검색식이 따로 (11/17 #9). 기본값 없음 (11/18 #18)';
COMMENT ON COLUMN rsch.search_query.author_cd IS '작성: 포털(규칙 자동 생성) / 의정원(이관) / 사람';
COMMENT ON COLUMN rsch.search_query.dataset_ids IS '대상 데이터셋 (한 검색식이 여러 데이터셋에 대응)';
COMMENT ON COLUMN rsch.search_query.query_txt IS '검색식 (출처의 검색 문법)';
COMMENT ON COLUMN rsch.search_query.spec_json IS '규칙 입력 — 공식 이름·약어·주제 구절 (spec)';
COMMENT ON COLUMN rsch.search_query.build_log IS '규칙 판정 기록 — 이름·약어별 건수·외국 비율·판정 (규칙 ①~③)';
COMMENT ON COLUMN rsch.search_query.alloc_rule_cd IS '하위 데이터셋 배분 규칙 (knhanes · nhis · kcure)';
COMMENT ON COLUMN rsch.search_query.criteria_txt IS '판정 기준 (이 데이터를 썼다고 볼 근거 + 해당 없음)';
COMMENT ON COLUMN rsch.search_query.period_from_yr IS '수집 시작 연도 (기본 최근 5년, 11/17 결정)'; COMMENT ON COLUMN rsch.search_query.period_to_yr IS '수집 종료 연도';
COMMENT ON COLUMN rsch.search_query.hit_cnt IS '마지막 검색 건수'; COMMENT ON COLUMN rsch.search_query.run_at IS '마지막 검색 일시';
COMMENT ON COLUMN rsch.search_query.is_active IS '사용 여부 (현재 벌만 TRUE)';

CREATE TABLE rsch.dataset_document (
  dataset_id     BIGINT NOT NULL REFERENCES meta.dataset,
  document_id    BIGINT NOT NULL REFERENCES rsch.document,
  query_id       BIGINT REFERENCES rsch.search_query,
  link_level_cd  VARCHAR(10) NOT NULL DEFAULT '계열' CHECK (link_level_cd IN ('제공','계열')),
  offering_id    BIGINT REFERENCES meta.offering,
  verdict_cd     VARCHAR(4) NOT NULL DEFAULT '미검수' CHECK (verdict_cd IN ('미검수','확인','제외','보류')),
  judged_by_cd   VARCHAR(10) CHECK (judged_by_cd IN ('규칙','AI','사람','의정원')),
  judge_reason_txt VARCHAR(200),
  evidence_txt   TEXT,
  judge_model_nm VARCHAR(100),
  judged_at      TIMESTAMP,
  approval_cd    VARCHAR(4) CHECK (approval_cd IN ('승인','반려')),
  approved_by    VARCHAR(50), approved_at TIMESTAMP,
  memo_txt       TEXT,
  found_at       TIMESTAMP NOT NULL DEFAULT now(),
  PRIMARY KEY (dataset_id, document_id));
COMMENT ON TABLE  rsch.dataset_document IS '데이터셋 × 문서 연결·판정 — 공개 조건: 판정 확인(담당자가 반려한 것 제외). 담당자 승인은 화면에 ''검수 완료''로 표시, 나머지는 ''자동 분류''. 판정 주체(규칙→AI→사람)와 근거 문장, 연결 수준을 함께 남김 (v0.2 dataset_publication 대체). 데이터를 분석에 쓴 연구만 연결 — 데이터 소개·설계 논문(cohort profile 등)은 제외 (11/17 결정, 공개 기준 11/19)';
COMMENT ON COLUMN rsch.dataset_document.dataset_id IS '데이터셋 (FK)'; COMMENT ON COLUMN rsch.dataset_document.document_id IS '문서 (FK)';
COMMENT ON COLUMN rsch.dataset_document.query_id IS '찾은 검색식 (FK)';
COMMENT ON COLUMN rsch.dataset_document.link_level_cd IS '연결 수준: 제공(논문에 창구까지 확인 — HIRA-NPS·NHIS-NSC·2019 KNHANES) / 계열(그 데이터를 쓴 것만 확인 — 건보 세부 DB를 모르면 건보 상위 데이터셋에 계열로, 11/17 결정)';
COMMENT ON COLUMN rsch.dataset_document.offering_id IS '확인된 제공 (연결 수준이 제공일 때)';
COMMENT ON COLUMN rsch.dataset_document.verdict_cd IS '판정: 미검수 / 확인 / 제외 / 보류';
COMMENT ON COLUMN rsch.dataset_document.judged_by_cd IS '판정 주체: 규칙 / AI / 사람 / 의정원(이관)';
COMMENT ON COLUMN rsch.dataset_document.judge_reason_txt IS '판정 사유 (규칙 사유 · 예: 사용 문장에 데이터 이름)';
COMMENT ON COLUMN rsch.dataset_document.evidence_txt IS '근거 문장 (초록 원문 인용)';
COMMENT ON COLUMN rsch.dataset_document.judge_model_nm IS 'AI 판정 모델 (AI일 때)';
COMMENT ON COLUMN rsch.dataset_document.judged_at IS '판정 일시';
COMMENT ON COLUMN rsch.dataset_document.approval_cd IS '담당자 검수: 승인(화면 ''검수 완료'') / 반려(화면에서 숨김) / NULL(자동 분류 그대로 공개) — 사람만 (11/19)';
COMMENT ON COLUMN rsch.dataset_document.approved_by IS '승인자'; COMMENT ON COLUMN rsch.dataset_document.approved_at IS '승인 일시';
COMMENT ON COLUMN rsch.dataset_document.memo_txt IS '메모'; COMMENT ON COLUMN rsch.dataset_document.found_at IS '연결 생성 일시';
CREATE INDEX ix_dd_public ON rsch.dataset_document (dataset_id) WHERE verdict_cd = '확인';
CREATE INDEX ix_dd_queue ON rsch.dataset_document (verdict_cd, judged_by_cd);

CREATE TABLE rsch.researcher_rule (
  rule_id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  rule_kind_cd   VARCHAR(4) NOT NULL CHECK (rule_kind_cd IN ('보정','확인')),
  document_id    BIGINT REFERENCES rsch.document,
  full_nm        VARCHAR(300),
  researcher_tag VARCHAR(100),
  reason_cd      VARCHAR(20),
  target_keys    TEXT[],
  decision_cd    VARCHAR(10) CHECK (decision_cd IN ('같은 사람','다른 사람')),
  decided_by     VARCHAR(50), decided_dt DATE,
  memo_txt       TEXT);
COMMENT ON TABLE  rsch.researcher_rule IS '연구자 동일인 보정·확인 (R-02 · R-03) — 사람 판정이 자동 판정보다 우선';
COMMENT ON COLUMN rsch.researcher_rule.rule_id IS '일련번호'; COMMENT ON COLUMN rsch.researcher_rule.rule_kind_cd IS '구분: 보정 / 확인';
COMMENT ON COLUMN rsch.researcher_rule.document_id IS '문서 (비우면 그 이름 전체)'; COMMENT ON COLUMN rsch.researcher_rule.full_nm IS '저자 이름';
COMMENT ON COLUMN rsch.researcher_rule.researcher_tag IS '연구자 이름표'; COMMENT ON COLUMN rsch.researcher_rule.reason_cd IS '확인 사유 (C-08)';
COMMENT ON COLUMN rsch.researcher_rule.target_keys IS '대상 연구자키'; COMMENT ON COLUMN rsch.researcher_rule.decision_cd IS '판정 (C-09)';
COMMENT ON COLUMN rsch.researcher_rule.decided_by IS '판정자'; COMMENT ON COLUMN rsch.researcher_rule.decided_dt IS '판정일'; COMMENT ON COLUMN rsch.researcher_rule.memo_txt IS '근거';

-- =====================================================================
-- aply · 신청 (연구 설계 · 코호트 질의 · 신청서 · 문서)
-- =====================================================================
CREATE TABLE aply.research_design (
  design_id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  intent_txt       TEXT NOT NULL,
  design_json      JSONB,
  validation_json  JSONB,
  size_check_json  JSONB,
  ai_call_id       BIGINT,
  created_by       VARCHAR(50), created_at TIMESTAMP NOT NULL DEFAULT now(), updated_at TIMESTAMP);
COMMENT ON TABLE  aply.research_design IS '연구 설계 (SFR-013) — 연구 의도 → 대상군·비교군·대조군 조건. 코호트 질의로 모수 확인';
COMMENT ON COLUMN aply.research_design.design_id IS '설계 일련번호'; COMMENT ON COLUMN aply.research_design.intent_txt IS '연구 의도 (자연어)';
COMMENT ON COLUMN aply.research_design.design_json IS '설계안 (군별 조건)'; COMMENT ON COLUMN aply.research_design.validation_json IS '검증 결과 (가드레일)';
COMMENT ON COLUMN aply.research_design.size_check_json IS '군별 모수 확인'; COMMENT ON COLUMN aply.research_design.ai_call_id IS '생성 AI 호출 (ai.call_log)';
COMMENT ON COLUMN aply.research_design.created_by IS '작성자'; COMMENT ON COLUMN aply.research_design.created_at IS '작성 일시'; COMMENT ON COLUMN aply.research_design.updated_at IS '수정 일시';

CREATE TABLE aply.cohort_query (
  cohort_query_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  design_id           BIGINT REFERENCES aply.research_design,
  nl_txt              TEXT,
  criteria_json       JSONB NOT NULL,
  criteria_expanded   JSONB,
  requested_by        VARCHAR(50),
  created_at          TIMESTAMP NOT NULL DEFAULT now());
COMMENT ON TABLE  aply.cohort_query IS '코호트 질의 (Lv3) — 대상자 조건(표준 개념) → 병원별 Agent에 전달해 건수만 받음';
COMMENT ON COLUMN aply.cohort_query.cohort_query_id IS '질의 일련번호'; COMMENT ON COLUMN aply.cohort_query.design_id IS '연구 설계 (FK, 없으면 단독 질의)';
COMMENT ON COLUMN aply.cohort_query.nl_txt IS '자연어 조건'; COMMENT ON COLUMN aply.cohort_query.criteria_json IS '조건 (표준 개념)';
COMMENT ON COLUMN aply.cohort_query.criteria_expanded IS '하위 코드까지 펼친 조건 (cmm.code_value 상위 코드를 따라 재귀 조회)'; COMMENT ON COLUMN aply.cohort_query.requested_by IS '요청자';
COMMENT ON COLUMN aply.cohort_query.created_at IS '요청 일시';

CREATE TABLE aply.cohort_dispatch (
  dispatch_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  cohort_query_id BIGINT NOT NULL REFERENCES aply.cohort_query ON DELETE CASCADE,
  agent_id        BIGINT NOT NULL REFERENCES cmm.agent,
  status_cd       VARCHAR(10) NOT NULL DEFAULT '대기' CHECK (status_cd IN ('대기','전송','완료','실패')),
  sent_at TIMESTAMP, done_at TIMESTAMP, elapsed_ms INTEGER,
  result_json     JSONB,
  error_txt       TEXT);
COMMENT ON TABLE  aply.cohort_dispatch IS '코호트 질의 전달 — 질의 1건 × Agent 1곳 = 1행. 결과는 건수(집계)만';
COMMENT ON COLUMN aply.cohort_dispatch.dispatch_id IS '전달 일련번호'; COMMENT ON COLUMN aply.cohort_dispatch.cohort_query_id IS '질의 (FK)';
COMMENT ON COLUMN aply.cohort_dispatch.agent_id IS 'Agent (FK)'; COMMENT ON COLUMN aply.cohort_dispatch.status_cd IS '상태: 대기 / 전송 / 완료 / 실패';
COMMENT ON COLUMN aply.cohort_dispatch.sent_at IS '전송 일시'; COMMENT ON COLUMN aply.cohort_dispatch.done_at IS '완료 일시'; COMMENT ON COLUMN aply.cohort_dispatch.elapsed_ms IS '소요 시간(ms)';
COMMENT ON COLUMN aply.cohort_dispatch.result_json IS '결과 (건수)'; COMMENT ON COLUMN aply.cohort_dispatch.error_txt IS '오류';

CREATE TABLE aply.application (
  application_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  request_type_cd  VARCHAR(10) NOT NULL CHECK (request_type_cd IN ('중개포털','AI바우처','테스트베드')),
  applicant_nm     VARCHAR(100) NOT NULL,
  affiliation_txt  VARCHAR(200),
  title            VARCHAR(500) NOT NULL,
  purpose_txt      TEXT,
  design_id        BIGINT REFERENCES aply.research_design,
  cohort_query_id  BIGINT REFERENCES aply.cohort_query,
  provide_type_cd  VARCHAR(10),
  status_cd        VARCHAR(10) NOT NULL DEFAULT '작성중',
  submitted_at     TIMESTAMP,
  created_at       TIMESTAMP NOT NULL DEFAULT now(), updated_at TIMESTAMP);
COMMENT ON TABLE  aply.application IS '이용 신청 — 신청 1건. 신청 대상(제공 · 그 시점 버전)은 aply.application_item';
COMMENT ON COLUMN aply.application.application_id IS '신청 일련번호'; COMMENT ON COLUMN aply.application.request_type_cd IS '신청 유형(지원 사업): 중개포털 / AI바우처 / 테스트베드 — 신청 문서 서식(doc_template.apply_to_txt)을 고르는 기준';
COMMENT ON COLUMN aply.application.applicant_nm IS '신청자'; COMMENT ON COLUMN aply.application.affiliation_txt IS '소속';
COMMENT ON COLUMN aply.application.title IS '연구 제목'; COMMENT ON COLUMN aply.application.purpose_txt IS '연구 목적';
COMMENT ON COLUMN aply.application.design_id IS '연구 설계 (FK)'; COMMENT ON COLUMN aply.application.cohort_query_id IS '코호트 질의 (FK)';
COMMENT ON COLUMN aply.application.provide_type_cd IS '제공 방식 (반출 / 원격분석 / 결과 반출 …)'; COMMENT ON COLUMN aply.application.status_cd IS '진행 상태';
COMMENT ON COLUMN aply.application.submitted_at IS '제출 일시'; COMMENT ON COLUMN aply.application.created_at IS '작성 일시'; COMMENT ON COLUMN aply.application.updated_at IS '수정 일시';

CREATE TABLE aply.application_item (
  application_id     BIGINT NOT NULL REFERENCES aply.application ON DELETE CASCADE,
  offering_id        BIGINT NOT NULL REFERENCES meta.offering,
  dataset_version_id BIGINT REFERENCES meta.dataset_version,
  PRIMARY KEY (application_id, offering_id));
CREATE INDEX ix_app_item_offering ON aply.application_item (offering_id);
COMMENT ON TABLE  aply.application_item IS '신청 대상 — 신청 × 제공 1행. 신청은 창구 단위(신청 절차·기관이 창구마다 다름, 11/17 결정)라 제공으로 기록하고, 그 시점 데이터셋 버전을 함께 남김 (11/17 #5, v0.3 초안의 목록 칸 2개 대체)';
COMMENT ON COLUMN aply.application_item.application_id IS '신청 (FK)'; COMMENT ON COLUMN aply.application_item.offering_id IS '신청 제공 (FK)';
COMMENT ON COLUMN aply.application_item.dataset_version_id IS '신청 시점 데이터셋 버전 (FK)';

CREATE TABLE aply.application_hist (
  hist_id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  application_id BIGINT NOT NULL REFERENCES aply.application ON DELETE CASCADE,
  status_cd      VARCHAR(10) NOT NULL,
  memo_txt       TEXT,
  changed_by     VARCHAR(50),
  changed_at     TIMESTAMP NOT NULL DEFAULT now());
COMMENT ON TABLE  aply.application_hist IS '신청 진행 이력 — 상태가 바뀔 때마다 1행 (신청자·담당자 화면의 진행 내역). 공통 변경 이력과 따로 둠 (11/17 결정)';
COMMENT ON COLUMN aply.application_hist.hist_id IS '이력 일련번호'; COMMENT ON COLUMN aply.application_hist.application_id IS '신청 (FK)';
COMMENT ON COLUMN aply.application_hist.status_cd IS '바뀐 상태'; COMMENT ON COLUMN aply.application_hist.memo_txt IS '메모';
COMMENT ON COLUMN aply.application_hist.changed_by IS '처리자'; COMMENT ON COLUMN aply.application_hist.changed_at IS '변경 일시';

CREATE TABLE aply.doc_template (
  template_cd   VARCHAR(40)  PRIMARY KEY,
  template_nm   VARCHAR(200) NOT NULL,
  doc_type_cd   VARCHAR(20)  NOT NULL,
  apply_to_txt  VARCHAR(100),
  sections_json JSONB NOT NULL,
  version_no    INTEGER NOT NULL DEFAULT 1,
  updated_at    TIMESTAMP);
COMMENT ON TABLE  aply.doc_template IS '신청 문서 서식 — 연구계획서·심의신청서 등 섹션 구성';
COMMENT ON COLUMN aply.doc_template.template_cd IS '서식 코드'; COMMENT ON COLUMN aply.doc_template.template_nm IS '서식 이름';
COMMENT ON COLUMN aply.doc_template.doc_type_cd IS '문서 유형'; COMMENT ON COLUMN aply.doc_template.apply_to_txt IS '적용 창구';
COMMENT ON COLUMN aply.doc_template.sections_json IS '섹션 구성'; COMMENT ON COLUMN aply.doc_template.version_no IS '서식 버전'; COMMENT ON COLUMN aply.doc_template.updated_at IS '수정 일시';

CREATE TABLE aply.application_doc (
  app_doc_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  application_id BIGINT REFERENCES aply.application ON DELETE CASCADE,
  template_cd    VARCHAR(40) REFERENCES aply.doc_template,
  template_version_no INTEGER,
  doc_type_cd    VARCHAR(20) NOT NULL,
  version_no     INTEGER NOT NULL DEFAULT 1,
  is_current     BOOLEAN NOT NULL DEFAULT TRUE,
  sections_json  JSONB,
  ref_document_ids BIGINT[],
  ext_refs_json  JSONB,
  memo_txt       TEXT,
  created_at     TIMESTAMP NOT NULL DEFAULT now());
COMMENT ON TABLE  aply.application_doc IS '신청 문서 — 저장할 때마다 버전 1행, 현재본은 is_current (v0.2 tb_research_doc + tb_doc_version 통합)';
COMMENT ON COLUMN aply.application_doc.app_doc_id IS '문서 일련번호'; COMMENT ON COLUMN aply.application_doc.application_id IS '신청 (FK)';
COMMENT ON COLUMN aply.application_doc.template_cd IS '서식 (FK)'; COMMENT ON COLUMN aply.application_doc.template_version_no IS '서식 버전';
COMMENT ON COLUMN aply.application_doc.doc_type_cd IS '문서 유형'; COMMENT ON COLUMN aply.application_doc.version_no IS '문서 버전';
COMMENT ON COLUMN aply.application_doc.is_current IS '현재본 여부'; COMMENT ON COLUMN aply.application_doc.sections_json IS '섹션 내용';
COMMENT ON COLUMN aply.application_doc.ref_document_ids IS '인용 문서 (rsch.document)'; COMMENT ON COLUMN aply.application_doc.ext_refs_json IS '외부 인용';
COMMENT ON COLUMN aply.application_doc.memo_txt IS '메모'; COMMENT ON COLUMN aply.application_doc.created_at IS '저장 일시';

CREATE TABLE aply.doc_edit (
  edit_id       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  app_doc_id    BIGINT REFERENCES aply.application_doc ON DELETE CASCADE,
  section_key   VARCHAR(60) NOT NULL,
  ai_txt        TEXT,
  human_txt     TEXT,
  edit_ratio    NUMERIC(5,3),
  ai_call_id    BIGINT,
  created_at    TIMESTAMP NOT NULL DEFAULT now());
COMMENT ON TABLE  aply.doc_edit IS 'AI 문구 수정 기록 — AI 추천 문구를 연구자가 고친 결과 (다음 작성 예시·품질 지표·학습 데이터, SFR-008)';
COMMENT ON COLUMN aply.doc_edit.edit_id IS '일련번호'; COMMENT ON COLUMN aply.doc_edit.app_doc_id IS '문서 (FK)'; COMMENT ON COLUMN aply.doc_edit.section_key IS '섹션';
COMMENT ON COLUMN aply.doc_edit.ai_txt IS 'AI 추천 문구'; COMMENT ON COLUMN aply.doc_edit.human_txt IS '연구자 최종 문구'; COMMENT ON COLUMN aply.doc_edit.edit_ratio IS '수정 비율';
COMMENT ON COLUMN aply.doc_edit.ai_call_id IS 'AI 호출 (ai.call_log)'; COMMENT ON COLUMN aply.doc_edit.created_at IS '기록 일시';

-- =====================================================================
-- ai · AI 운영 (모델 · 연결 · 호출 · 학습 데이터)
-- =====================================================================
CREATE TABLE ai.endpoint (
  endpoint_cd    VARCHAR(60) PRIMARY KEY,
  provider_cd    VARCHAR(20) NOT NULL,
  model_nm       VARCHAR(200) NOT NULL,
  kind_cd        VARCHAR(10) NOT NULL CHECK (kind_cd IN ('chat','embed','rerank')),
  base_url       VARCHAR(500),
  key_env_nm     VARCHAR(60),
  status_cd      VARCHAR(10) NOT NULL DEFAULT '사용' CHECK (status_cd IN ('사용','중지')),
  dims           INTEGER,
  note_txt       TEXT,
  last_check_at  TIMESTAMP, last_check_ok BOOLEAN, last_check_ms INTEGER, last_check_txt TEXT,
  created_at     TIMESTAMP NOT NULL DEFAULT now());
COMMENT ON TABLE  ai.endpoint IS 'AI 연결 — 실제 호출 대상 모델 (NVIDIA·Gemini·사내 서버). 키는 .env 이름만';
COMMENT ON COLUMN ai.endpoint.endpoint_cd IS '연결 코드 (nv:nemotron-3.5-super-120b …)'; COMMENT ON COLUMN ai.endpoint.provider_cd IS '공급자';
COMMENT ON COLUMN ai.endpoint.model_nm IS '모델 이름'; COMMENT ON COLUMN ai.endpoint.kind_cd IS '종류: chat / embed / rerank';
COMMENT ON COLUMN ai.endpoint.base_url IS '주소'; COMMENT ON COLUMN ai.endpoint.key_env_nm IS 'API 키 환경변수 이름'; COMMENT ON COLUMN ai.endpoint.status_cd IS '상태: 사용 / 중지';
COMMENT ON COLUMN ai.endpoint.dims IS '벡터 차원 (embed)'; COMMENT ON COLUMN ai.endpoint.note_txt IS '설명';
COMMENT ON COLUMN ai.endpoint.last_check_at IS '마지막 점검 일시'; COMMENT ON COLUMN ai.endpoint.last_check_ok IS '점검 결과'; COMMENT ON COLUMN ai.endpoint.last_check_ms IS '점검 응답 시간(ms)';
COMMENT ON COLUMN ai.endpoint.last_check_txt IS '점검 메시지'; COMMENT ON COLUMN ai.endpoint.created_at IS '등록 일시';

CREATE TABLE ai.model (
  model_cd       VARCHAR(40) PRIMARY KEY,
  model_nm       VARCHAR(200) NOT NULL,
  purpose_txt    TEXT,
  area_txt       VARCHAR(200),
  model_type_cd  VARCHAR(20),
  version_txt    VARCHAR(20),
  status_cd      VARCHAR(10) NOT NULL DEFAULT '운영' CHECK (status_cd IN ('운영','개발','계획','중지')),
  chain          VARCHAR(60)[],
  params_json    JSONB,
  description_txt TEXT,
  updated_at     TIMESTAMP);
COMMENT ON TABLE  ai.model IS '업무 AI 모델 — 업무 단위 AI(논문 검수 · 연구설계 · 검색 임베딩 …)와 연결 순서(chain). 변경 이력은 cmm.audit_log (v0.2 tb_ai_model_hist 흡수)';
COMMENT ON COLUMN ai.model.model_cd IS '업무 모델 코드 (paper-review …)'; COMMENT ON COLUMN ai.model.model_nm IS '이름';
COMMENT ON COLUMN ai.model.purpose_txt IS '하는 일'; COMMENT ON COLUMN ai.model.area_txt IS '적용 영역 (요구사항 ID)'; COMMENT ON COLUMN ai.model.model_type_cd IS '유형';
COMMENT ON COLUMN ai.model.version_txt IS '버전'; COMMENT ON COLUMN ai.model.status_cd IS '상태: 운영 / 중지 / 계획';
COMMENT ON COLUMN ai.model.chain IS '연결 순서 (ai.endpoint, 앞이 주력)'; COMMENT ON COLUMN ai.model.params_json IS '호출 설정 (temperature · max_tokens — 추론형 모델은 생각에도 토큰을 써서 넉넉히: 논문 검수 4000, 11/17)';
COMMENT ON COLUMN ai.model.description_txt IS '설명'; COMMENT ON COLUMN ai.model.updated_at IS '수정 일시';

CREATE TABLE ai.call_log (
  call_id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  model_cd       VARCHAR(40),
  endpoint_cd    VARCHAR(60),
  input_chars INTEGER, output_chars INTEGER, tokens_in INTEGER, tokens_out INTEGER, item_cnt INTEGER,
  latency_ms     INTEGER,
  is_ok          BOOLEAN NOT NULL,
  error_txt      TEXT,
  fallback_rank  INTEGER,
  ref_type_nm    VARCHAR(40), ref_id BIGINT,
  called_at      TIMESTAMP NOT NULL DEFAULT now());
CREATE INDEX ix_ai_call ON ai.call_log (model_cd, called_at);
COMMENT ON TABLE  ai.call_log IS 'AI 호출 기록 — 지연시간·오류율·대체 비율 산출 (SFR-006). 연결 점검도 여기에';
COMMENT ON COLUMN ai.call_log.call_id IS '일련번호'; COMMENT ON COLUMN ai.call_log.model_cd IS '업무 모델'; COMMENT ON COLUMN ai.call_log.endpoint_cd IS '연결';
COMMENT ON COLUMN ai.call_log.input_chars IS '입력 글자 수'; COMMENT ON COLUMN ai.call_log.output_chars IS '출력 글자 수';
COMMENT ON COLUMN ai.call_log.tokens_in IS '입력 토큰'; COMMENT ON COLUMN ai.call_log.tokens_out IS '출력 토큰'; COMMENT ON COLUMN ai.call_log.item_cnt IS '처리 건수 (임베딩 묶음)';
COMMENT ON COLUMN ai.call_log.latency_ms IS '응답 시간(ms)'; COMMENT ON COLUMN ai.call_log.is_ok IS '성공 여부'; COMMENT ON COLUMN ai.call_log.error_txt IS '오류 메시지';
COMMENT ON COLUMN ai.call_log.fallback_rank IS '연결 순번 (0 = 주력)'; COMMENT ON COLUMN ai.call_log.ref_type_nm IS '호출 업무 구분'; COMMENT ON COLUMN ai.call_log.ref_id IS '업무 대상 ID';
COMMENT ON COLUMN ai.call_log.called_at IS '호출 일시';

CREATE TABLE ai.train_set (
  train_set_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  train_set_nm   VARCHAR(200) NOT NULL,
  purpose_txt    VARCHAR(200),
  model_cd       VARCHAR(40) REFERENCES ai.model,
  source_txt     VARCHAR(200),
  record_cnt     INTEGER,
  items_json     JSONB,
  quality_txt    TEXT,
  created_at     TIMESTAMP NOT NULL DEFAULT now());
COMMENT ON TABLE  ai.train_set IS 'AI 학습·평가 데이터 — 예: 논문 판정 검증 세트(의정원 판정), AI 문구 수정 기록 묶음 (SFR-006)';
COMMENT ON COLUMN ai.train_set.train_set_id IS '일련번호'; COMMENT ON COLUMN ai.train_set.train_set_nm IS '이름'; COMMENT ON COLUMN ai.train_set.purpose_txt IS '용도 (학습 / 평가)';
COMMENT ON COLUMN ai.train_set.model_cd IS '대상 업무 모델 (FK)'; COMMENT ON COLUMN ai.train_set.source_txt IS '출처'; COMMENT ON COLUMN ai.train_set.record_cnt IS '건수';
COMMENT ON COLUMN ai.train_set.items_json IS '항목 (작은 세트만, 큰 세트는 파일 위치)'; COMMENT ON COLUMN ai.train_set.quality_txt IS '품질 메모'; COMMENT ON COLUMN ai.train_set.created_at IS '등록 일시';

-- =====================================================================
-- 뷰
-- =====================================================================
CREATE VIEW meta.v_value AS
SELECT d.dataset_cd, o.offering_cd, v.dataset_version_id, v.version_no, v.status_cd AS version_status,
       a.attr_cd, a.class_cd, a.label_ko, m.value_no,
       COALESCE(cv.code_nm, og.org_nm, m.value_txt, trim(trailing '.' FROM trim(trailing '0' FROM m.value_num::text)),
                m.value_dt::text || COALESCE(' ~ ' || m.value_end_dt::text, ''), m.value_uri) AS value_disp,
       m.raw_value, m.origin_cd, m.fill_status_cd, m.is_preferred, m.review_cd, m.value_id
FROM meta.metadata_value m
JOIN meta.dataset_version v USING (dataset_version_id)
JOIN meta.dataset d ON d.dataset_id = v.dataset_id
JOIN meta.attribute a USING (attribute_id)
LEFT JOIN meta.offering o ON o.offering_id = m.offering_id
LEFT JOIN cmm.code_value cv ON cv.code_value_id = m.code_value_id
LEFT JOIN cmm.organization og ON og.org_id = m.org_id;
COMMENT ON VIEW meta.v_value IS '사람이 읽는 값 — 속성 1개 = 1행 (값 출처·충족 상태 포함)';

CREATE VIEW meta.v_fill_rate AS
SELECT pa.requirement_cd, a.attr_cd, a.label_ko,
       count(DISTINCT d.dataset_id) AS dataset_cnt,
       count(DISTINCT d.dataset_id) FILTER (WHERE coalesce(m.value_txt, m.value_num::text, m.value_dt::text, m.value_uri, m.code_value_id::text, m.org_id::text) IS NOT NULL) AS filled_cnt,
       count(DISTINCT d.dataset_id) FILTER (WHERE m.fill_status_cd IN ('확보','유추 가능','룰 정의')) AS fillable_cnt,
       count(DISTINCT d.dataset_id) FILTER (WHERE m.fill_status_cd = '원본 필요') AS need_source_cnt
FROM meta.profile_attribute pa
JOIN meta.profile pv ON pv.profile_id = pa.profile_id AND pv.status_cd = '적용'
JOIN meta.attribute a ON a.attribute_id = pa.attribute_id AND a.store_target_cd = 'VALUE'
CROSS JOIN meta.dataset d
LEFT JOIN meta.metadata_value m ON m.attribute_id = a.attribute_id AND m.dataset_version_id = d.current_version_id
WHERE d.dataset_kind_cd IN ('단일','연도판','구성') AND d.lifecycle_cd = '운영'
GROUP BY pa.requirement_cd, a.attr_cd, a.label_ko, pa.display_no ORDER BY pa.display_no;
COMMENT ON VIEW meta.v_fill_rate IS '속성별 충족 현황 — 값 입력 데이터셋 수 / 채울 수 있음(확보·유추·룰) / 원본 필요 (착수보고 관리 지표 ''필수 항목 충족률'')';

CREATE VIEW rsch.v_public_document AS
SELECT dd.dataset_id, dd.link_level_cd, dd.offering_id, d.*
FROM rsch.dataset_document dd JOIN rsch.document d USING (document_id)
WHERE dd.verdict_cd = '확인' AND coalesce(dd.approval_cd, '') <> '반려' AND NOT d.is_retracted;
COMMENT ON VIEW rsch.v_public_document IS '공개 문서 (확인 + 반려 아님 + 철회 아님) — 데이터셋 상세 "이 데이터로 나온 연구". 사람 승인은 화면에 ''검수 완료''로 표시, 나머지는 ''자동 분류'' (11/19)';

CREATE VIEW meta.v_count AS
SELECT (SELECT count(*) FROM meta.offering WHERE status_cd = '게시') AS offering_cnt,
       (SELECT count(*) FROM meta.dataset d WHERE d.lifecycle_cd = '운영' AND d.dataset_kind_cd IN ('단일','연도판','구성')) AS dataset_leaf_cnt,
       (SELECT count(*) FROM meta.dataset d WHERE d.dataset_kind_cd IN ('시리즈','컬렉션')) AS dataset_group_cnt;
COMMENT ON VIEW meta.v_count IS '건수 — 제공(의정원 방식) / 데이터 실체(묶음 제외) / 묶음';

-- =====================================================================
-- 기준 데이터 메모 (적재 스크립트에서 넣음 — 테이블 구조 변경 없음)
--  · 포털 확장 속성 HDP_ALT_NAME '다른 이름' (dct:alternative 대응, 반복 가능)
--    논문·현장에서 쓰는 데이터 이름 (예: 결핵통합관리시스템, Korean OHCA Registry) → 검색식·AI 판정에 사용 (11/17 결정)
-- =====================================================================

ALTER TABLE cmm.agent ADD FOREIGN KEY (catalog_id) REFERENCES meta.catalog;
ALTER TABLE aply.research_design ADD FOREIGN KEY (ai_call_id) REFERENCES ai.call_log;
ALTER TABLE aply.doc_edit ADD FOREIGN KEY (ai_call_id) REFERENCES ai.call_log;

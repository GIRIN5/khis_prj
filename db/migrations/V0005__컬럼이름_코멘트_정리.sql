-- 컬럼 이름 · 코멘트 정리 — 이름 규칙(_nm 이름 · _cd 코드 · _key 외부 식별값 · _cnt 개수 · _json JSON)에 맞춤
--   이름 바꾸기 9개: 기관 이름(org_nm) · 공식 기록 출처(official_src_cd · official_src_key · src_key · prev_src_key)
--                    변경 이력 값(before_json · after_json) · 검색 문서 건수(person_cnt · record_cnt)
--   컬럼을 쓰는 검색 함수 2개(srch.build_search_doc · srch.search_lv1)를 새 이름으로 다시 만듦
--   코멘트: 경위(날짜 · 옛 버전 · 결정 번호) 문구를 빼고 뜻만 남김, 실제와 다른 설명 고침

-- 1) 컬럼 이름
ALTER TABLE cmm.org_name      RENAME COLUMN name_nm     TO org_nm;
ALTER TABLE cmm.organization  RENAME COLUMN std_src_cd  TO official_src_cd;
ALTER TABLE cmm.organization  RENAME COLUMN src_code    TO official_src_key;
ALTER TABLE cmm.org_registry  RENAME COLUMN src_code    TO src_key;
ALTER TABLE cmm.org_registry  RENAME COLUMN prev_code   TO prev_src_key;
ALTER TABLE cmm.audit_log     RENAME COLUMN before_val  TO before_json;
ALTER TABLE cmm.audit_log     RENAME COLUMN after_val   TO after_json;
ALTER TABLE srch.search_doc   RENAME COLUMN persons_num TO person_cnt;
ALTER TABLE srch.search_doc   RENAME COLUMN records_num TO record_cnt;

-- 2) 제약 이름 (컬럼 이름과 맞춤)
ALTER TABLE cmm.org_name     RENAME CONSTRAINT org_name_name_nm_key          TO org_name_org_nm_key;
ALTER TABLE cmm.organization RENAME CONSTRAINT organization_std_src_cd_check TO organization_official_src_cd_check;
ALTER TABLE cmm.org_registry RENAME CONSTRAINT org_registry_src_key          TO org_registry_src_cd_src_key_key;

-- 3) 컬럼을 쓰는 함수 다시 만들기 — 지금 DB 에 있는 정의를 그대로 가져와 이름만 바꿈
DO $do$
DECLARE d text; f record;
BEGIN
    d := pg_get_functiondef('srch.build_search_doc(bigint[])'::regprocedure);
    d := regexp_replace(d, '\mpersons_num\M', 'person_cnt', 'g');
    d := regexp_replace(d, '\mrecords_num\M', 'record_cnt', 'g');
    EXECUTE d;

    d := pg_get_functiondef('srch.search_lv1(text, boolean)'::regprocedure);
    d := regexp_replace(d, '\mname_nm\M', 'org_nm', 'g');
    EXECUTE d;

    FOR f IN SELECT p.oid::regprocedure AS fn FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
             WHERE n.nspname IN ('cmm', 'meta', 'srch', 'rsch', 'aply', 'ai')
               AND p.prosrc ~ '\m(name_nm|std_src_cd|src_code|prev_code|before_val|after_val|persons_num|records_num)\M'
    LOOP
        RAISE EXCEPTION '옛 컬럼 이름을 쓰는 함수가 남아 있음: %', f.fn;
    END LOOP;
END
$do$;

-- 4) 바꾼 컬럼 코멘트
COMMENT ON COLUMN cmm.org_name.org_nm               IS '기관 이름 (전체에서 유일 — 같은 이름이 두 기관을 가리키지 않게)';
COMMENT ON COLUMN cmm.organization.official_src_cd  IS '공식 출처 — 공식 기록이 있는 목록 (행정 / 심평원 / 대학 / KCI). 사람 판단 = 공식 목록에 없음, 근거 URL 필수';
COMMENT ON COLUMN cmm.organization.official_src_key IS '공식 기록 식별값 — 공식 기관 목록(cmm.org_registry)의 출처별 식별값 (행정기관코드 · 암호화 요양기호 · 학교명 · 발행기관명)';
COMMENT ON COLUMN cmm.org_registry.src_key          IS '출처 식별값 — 행정기관코드 · 암호화 요양기호 · 학교명 · (소속 대학) 발행기관명';
COMMENT ON COLUMN cmm.org_registry.prev_src_key     IS '이전 기관 식별값 — 행정표준코드 이전기관코드 (이 기관이 이어받은 기관)';
COMMENT ON COLUMN cmm.audit_log.before_json         IS '변경 전 값 (JSON)';
COMMENT ON COLUMN cmm.audit_log.after_json          IS '변경 후 값 (JSON)';
COMMENT ON COLUMN srch.search_doc.person_cnt        IS '고유 대상자 수 (DS_NUMBEROFUNIQUEINDIVIDUALS) — 카드 표시';
COMMENT ON COLUMN srch.search_doc.record_cnt        IS '전체 행 수 (DS_NUMBEROFRECORDS)';

-- 5) 실제와 다른 설명 고침
COMMENT ON TABLE  cmm.org_name                 IS '기관 이름 — 표기(화면 이름) · 공식(공식 목록 이름) · 줄임말 · 표기변형 · 옛이름 · 영문을 한 표에. 자료의 기관명을 기관으로 연결하고 검색어를 맞출 때 씀';
COMMENT ON COLUMN cmm.organization.org_type_cd IS '기관 유형 (공공기관 / 의료기관 / 대학 / 학회 / 연구기관 / 하위 조직 / 사업단·연구단 / 중개포털)';
COMMENT ON COLUMN cmm.organization.confirmed_by IS '확인자 — 표기명 · 공식 기록 · 근거를 확정한 사람';
COMMENT ON COLUMN cmm.organization.basis_file_nm IS '기준 파일 — 공식 기록을 확인한 목록 파일 이름 (기준일 포함)';
COMMENT ON COLUMN cmm.agent.agent_cd           IS 'Agent 코드 (병원별로 정함)';

-- 6) 경위 문구 빼기
COMMENT ON TABLE  cmm.audit_log                IS '변경 이력 — 속성 정의 · 데이터셋 · 제공 · 값 · 상태 변경, AI 모델 배포 · 중지, 항목정의서 개정, 민감정보 검수를 한 곳에 (변경 전후 · 사유 · 수정자 · 일시)';
COMMENT ON TABLE  ai.model                     IS '업무 AI 모델 — 업무 단위 AI(논문 검수 · 연구설계 · 검색 임베딩 …)와 연결 순서(chain). 변경 이력은 cmm.audit_log';
COMMENT ON COLUMN ai.model.params_json         IS '호출 설정 (temperature · max_tokens — 추론형 모델은 생각에도 토큰을 써서 넉넉히: 논문 검수 4000)';
COMMENT ON TABLE  aply.application_doc         IS '신청 문서 — 저장할 때마다 버전 1행, 현재본은 is_current';
COMMENT ON TABLE  aply.application_hist        IS '신청 진행 이력 — 상태가 바뀔 때마다 1행 (신청자 · 담당자 화면의 진행 내역). 공통 변경 이력과 따로 둠';
COMMENT ON TABLE  aply.application_item        IS '신청 대상 — 신청 × 제공 1행. 신청은 창구 단위(신청 절차 · 기관이 창구마다 다름)라 제공으로 기록하고, 그 시점 데이터셋 버전을 함께 남김';
COMMENT ON TABLE  cmm.agent                    IS '의료기관 Agent — 병원에 설치한 배포 SW. 메타데이터(항목정의서 · 프로파일)를 보내고 코호트 질의에 건수로 답함';
COMMENT ON COLUMN cmm.agent.api_key_hash       IS '인증키 해시 — 원문은 저장하지 않음, 잃어버리면 재발급';
COMMENT ON TABLE  cmm.code_set                 IS '코드 그룹 — 선택지 목록 하나 (공통코드 그룹). 출처 · 버전 · 관리 기관도 여기에. 예: 제공유형, 주제 분류, KCD-8 진단, K-CURE 성별코드';
COMMENT ON COLUMN cmm.code_value.synonyms      IS '동의어 (검색 사전 · 개념 동의어)';
COMMENT ON COLUMN cmm.code_value.col_patterns  IS '컬럼명 패턴 (표준용어 → 항목 자동 매칭)';
COMMENT ON TABLE  cmm.event_log                IS '이벤트 기록 — 화면 이용(U-01) · 기관 연계 실행 · 문서 활용을 한 표에. 개인정보 없음';
COMMENT ON COLUMN cmm.organization.region_nm   IS '지역';
COMMENT ON COLUMN meta.attribute.common_note_txt IS '속성 공통 비고 — 거의 모든 데이터셋에 같은 비고(예: "포털 발급", "NDI 가입 후 발급")는 여기 한 번. 값의 비고에는 데이터셋마다 다른 내용만';
COMMENT ON TABLE  meta.data_element            IS '데이터 항목 (Lv2) — 항목정의서 1행. 코드형 항목은 코드 묶음(내부) 또는 외부 표준 체계와 연결. Agent가 보낸 항목 통계도 여기';
COMMENT ON COLUMN meta.metadata_value.evidence_doc_id IS '근거 문서 (FK meta.source_doc)';
COMMENT ON COLUMN meta.offering.catalog_id     IS '창구 카탈로그 (FK) — 창구(공공직접 / 보빅 / K-CURE / 의데중)는 카탈로그의 channel_cd';
COMMENT ON TABLE  meta.profile                 IS '메타데이터 표준 판 — HealthDCAT-KR 개정 1판 = 1행 (dct:conformsTo)';
COMMENT ON TABLE  meta.quality_result          IS '데이터 품질 진단 결과 — 데이터셋 버전(필요하면 테이블 · 항목) × 규칙 1행. Agent가 보낸 진단 결과';
COMMENT ON COLUMN meta.quality_result.rule_cd  IS '진단 규칙 — 코드 그룹 QUALITY_RULE의 코드 (규칙 이름 · 유형은 코드 쪽에)';
COMMENT ON TABLE  rsch.dataset_document        IS '데이터셋 × 문서 연결 · 판정 — 공개 조건: 판정 확인(담당자가 반려한 것 제외). 담당자 승인은 화면에 ''검수 완료''로 표시, 나머지는 ''자동 분류''. 판정 주체(규칙 → AI → 사람)와 근거 문장, 연결 수준을 함께 남김. 데이터를 분석에 쓴 연구만 연결 — 데이터 소개 · 설계 논문(cohort profile 등)은 제외';
COMMENT ON COLUMN rsch.dataset_document.link_level_cd IS '연결 수준: 제공(논문에 창구까지 확인 — HIRA-NPS · NHIS-NSC · 2019 KNHANES) / 계열(그 데이터를 쓴 것만 확인 — 건보 세부 DB를 모르면 건보 상위 데이터셋에 계열로)';
COMMENT ON TABLE  rsch.document                IS '문서 — 논문(PubMed · KCI)과 지식베이스 문서를 한 표에. 대량 수집 원본(pmd)은 외부 DB로 두고 직접 참조하지 않음';
COMMENT ON COLUMN rsch.document.source_cd      IS '출처 — 코드 그룹 DOC_SOURCE (PUBMED / KCI / NTIS / DOI / URL / 파일 …). 새 출처는 코드 한 줄 추가. 기본값 없음 — 적재 때 반드시 지정';
COMMENT ON COLUMN rsch.document.venue_nm       IS '발행처 — 논문은 학술지, 연구과제는 사업명, 보고서는 발행 기관';
COMMENT ON COLUMN rsch.document.doi            IS 'DOI — 같으면 같은 문서 (유일). DOI가 없으면 영문 제목(소문자 · 공백 · 기호 제거) + 발행 연도로 같은 문서 판단 — 적재 코드에서';
COMMENT ON COLUMN rsch.document.alt_keys       IS '다른 출처 키 — 여러 소스의 같은 논문을 한 행으로 합칠 때 나머지 출처 키 (예: {KCI:ART002812345}). 재수집 때 "이미 있는 논문" 판단';
COMMENT ON COLUMN rsch.document.title_en       IS '영문 제목 — 원문 제목이 영문이 아닐 때만 (KCI 등). 같은 논문 판정(DOI 없을 때 영문 제목 + 연도)과 화면 병기에 사용';
COMMENT ON TABLE  rsch.search_query            IS '논문 검색식 — 검색식 한 벌(버전) 안에서 데이터(계열)마다 1행. 규칙으로 만든 근거(build_log)까지 남겨 재현 가능하게';
COMMENT ON COLUMN rsch.search_query.source_cd  IS '검색하는 출처 (코드 그룹 DOC_SOURCE) — 소스마다 검색 문법이 달라 같은 데이터라도 검색식이 따로. 기본값 없음';
COMMENT ON COLUMN rsch.search_query.period_from_yr IS '수집 시작 연도 (기본 최근 5년)';
COMMENT ON TABLE  srch.refresh_run             IS '검색 문서 갱신 · 시험 기록 — 갱신(또는 시험만) 1회 1행. 시험(차단 케이스) 통과 시에만 반영, 실패 시 보류 · 알림. 케이스별 결과는 실패한 것만 fail_txt에';
COMMENT ON TABLE  srch.search_weight           IS '검색 칸 점수 (S-04) — 칸마다 1행 (약 5행). 바꾸면 그 행만 고치고 이력은 cmm.audit_log, 바꾼 뒤 안전 갱신(시험) 실행';
COMMENT ON TABLE  meta.catalog                 IS '카탈로그 (dcat:Catalog) — 최상위 = 중개포털(발행 의정원), 하위 = 창구별 목록(공공 직접 · 보빅 · K-CURE · 의데중 컨소시엄)';
COMMENT ON COLUMN meta.dataset.category_cd     IS '구분: 공공 / 임상 / R&D (정의서 C-03)';
COMMENT ON COLUMN meta.dataset_version.sensitive_check IS '민감정보 검사 결과 (등록 · 수정 시점)';
COMMENT ON COLUMN meta.offering.access_type_cd IS '신청 방식: PORTAL(포털 신청) / LINK(창구로 연결)';
COMMENT ON COLUMN meta.offering.status_cd      IS '게시 상태: 게시 / 보류 / 종료';
COMMENT ON COLUMN rsch.dataset_document.approval_cd IS '담당자 검수: 승인(화면 ''검수 완료'') / 반려(화면에서 숨김) / NULL(자동 분류 그대로 공개) — 사람만';
COMMENT ON VIEW   rsch.v_public_document       IS '공개 문서 (확인 + 반려 아님 + 철회 아님) — 데이터셋 상세 "이 데이터로 나온 연구". 사람 승인은 화면에 ''검수 완료''로 표시, 나머지는 ''자동 분류''';

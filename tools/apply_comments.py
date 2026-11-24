"""테이블·컬럼 코멘트 일괄 적용 (포털 DB의 hdp·pmd 스키마 + 가상 병원 DB 3곳의 cdm 스키마)
실행 (hdp-proto 폴더에서):
  .\\.venv\\Scripts\\python -m tools.apply_comments          코멘트 적용 + 결과 요약
  .\\.venv\\Scripts\\python -m tools.apply_comments --sql    적용하지 않고 setup\\comments.sql 로만 저장 (DBeaver 확인용)
 - DB에 없는 테이블·컬럼은 건너뛰고 알려 줌
 - 마지막에 '코멘트가 없는 컬럼' 목록을 보여 줌 (스키마 파일에 없던 컬럼 확인용)
 - 여러 번 실행해도 안전함 (같은 내용으로 덮어씀). DB를 새로 만든 뒤에는 한 번 다시 실행
"""
import argparse
import sys

from common import config

# {스키마: {테이블: (테이블 코멘트, {컬럼: 코멘트})}}   스키마 'hdp' 는 실행 시 config.PORTAL_SCHEMA 로 바뀜
C = {
"hdp": {
    # ---------------- 기관 / Agent
    "tb_org": ("데이터 공급기관", {
        "org_id": "기관ID", "org_nm": "기관명", "org_type": "기관 유형", "region": "지역",
        "link_method": "연계 방식"}),
    "tb_agent": ("의료기관 설치 Agent 등록·상태", {
        "org_id": "기관ID", "api_key": "인증키", "agent_version": "Agent 버전",
        "last_heartbeat": "마지막 접속 확인 일시", "status": "접속 상태"}),
    # ---------------- 메타데이터 (DCAT)
    "tb_dataset": ("데이터셋 메타데이터 (Lv1 검색 대상, dcat:Dataset)", {
        "dataset_id": "데이터셋ID", "org_id": "제공기관ID", "dataset_key": "기관 내 데이터셋 키",
        "catalog_type": "카탈로그 구분 (임상/공공)", "title": "데이터셋명", "description": "데이터셋 설명",
        "themes": "주제 분류", "keywords": "키워드", "temporal_start": "수집기간 시작일",
        "temporal_end": "수집기간 종료일", "person_cnt": "대상자 수", "record_cnt": "레코드 수",
        "access_rights": "접근 권한", "access_method": "이용 방식", "update_freq": "갱신 주기",
        "quality_score": "품질 점수", "meta_version": "메타데이터 버전", "status": "게시 상태",
        "dcat_json": "DCAT 원문", "embedding": "의미검색용 임베딩", "created_at": "등록 일시",
        "updated_at": "수정 일시"}),
    "tb_dataset_table": ("데이터셋 구성 테이블", {
        "table_id": "테이블ID", "dataset_id": "데이터셋ID", "table_nm": "테이블명 (영문)",
        "table_kor": "테이블명 (한글)", "table_desc": "테이블 설명", "row_cnt": "행 수"}),
    "tb_data_element": ("항목정의서 (Lv2 검색 대상)", {
        "element_id": "항목ID", "table_id": "테이블ID", "column_nm": "컬럼명 (영문)",
        "element_nm": "항목명 (한글)", "description": "항목 설명", "data_type": "데이터 타입", "unit": "단위",
        "code_system": "코드 체계", "std_term_id": "표준용어ID", "null_ratio": "결측 비율",
        "distinct_cnt": "고유값 수", "min_val": "최솟값", "max_val": "최댓값", "top_values": "범주형 상위값"}),
    "tb_element_def_ver": ("항목정의서 버전·변경 이력", {
        "ver_id": "버전ID", "dataset_id": "데이터셋ID", "version": "버전 번호", "diff": "변경 내역",
        "created_at": "생성 일시"}),
    "tb_meta_review": ("메타데이터 검수(민감정보) 이력", {
        "review_id": "검수ID", "dataset_id": "데이터셋ID", "pii_findings": "개인정보 탐지 결과",
        "result": "검수 결과", "reason": "사유", "reviewed_at": "검수 일시"}),
    # ---------------- 표준 / 코드
    "tb_std_term": ("표준용어", {
        "term_id": "표준용어ID", "term_nm": "표준용어명", "eng_abbr": "영문 약어", "domain": "도메인",
        "description": "설명", "col_patterns": "매핑 컬럼명 패턴"}),
    "tb_concept": ("표준 개념 (OMOP concept + 한글명·동의어)", {
        "concept_id": "개념ID", "concept_name": "개념명 (영문)", "concept_kor": "개념명 (한글)",
        "domain_id": "도메인", "vocabulary_id": "어휘 체계", "concept_code": "개념 코드", "synonyms": "동의어",
        "unit": "단위", "concept_class": "개념 구분 (개별/계열)", "source_codes": "원천 코드"}),
    "tb_concept_ancestor": ("표준 개념 상하위 관계", {
        "ancestor_concept_id": "상위 개념ID", "descendant_concept_id": "하위 개념ID", "levels": "단계 차이"}),
    # ---------------- 코호트 (Lv3)
    "tb_cohort_query": ("코호트 질의 요청", {
        "query_id": "질의ID", "nl_text": "자연어 질의 원문", "criteria": "검색 조건",
        "criteria_expanded": "전송용 확장 조건", "requested_by": "요청자", "created_at": "요청 일시"}),
    "tb_cohort_dispatch": ("기관별 코호트 질의 전달·결과", {
        "dispatch_id": "전달ID", "query_id": "질의ID", "org_id": "대상 기관ID", "status": "처리 상태",
        "sent_at": "전송 일시", "done_at": "완료 일시", "elapsed_ms": "소요 시간 (ms)", "result": "집계 결과",
        "error_msg": "오류 메시지"}),
    # ---------------- 품질 / 연계
    "tb_dq_result": ("데이터 품질 진단 결과", {
        "dq_id": "진단결과ID", "dataset_id": "데이터셋ID", "run_at": "진단 일시", "rule_id": "규칙ID",
        "rule_nm": "규칙명", "rule_type": "규칙 유형", "target": "진단 대상 (테이블.컬럼)",
        "checked_cnt": "점검 건수", "error_cnt": "오류 건수", "error_ratio": "오류율"}),
    "tb_if_exec": ("연계 실행 이력", {
        "exec_id": "실행ID", "org_id": "기관ID", "if_type": "연계 유형", "status": "실행 결과",
        "record_cnt": "건수", "bytes": "전송 크기 (byte)", "message": "메시지", "exec_at": "실행 일시"}),
    # ---------------- 활용 신청
    "tb_application": ("데이터 활용 신청", {
        "appl_id": "신청ID", "request_type": "신청 유형", "applicant_nm": "신청자명", "affiliation": "소속",
        "title": "연구 제목", "purpose": "연구 목적", "dataset_ids": "신청 데이터셋ID 목록",
        "cohort_query_id": "코호트 질의ID", "design_id": "연구설계ID", "provide_type": "제공 방식",
        "status": "진행 상태", "submitted_at": "제출 일시", "created_at": "등록 일시", "updated_at": "수정 일시"}),
    "tb_appl_status_hist": ("신청 상태 변경 이력", {
        "hist_id": "이력ID", "appl_id": "신청ID", "status": "변경된 상태", "memo": "메모",
        "changed_at": "변경 일시"}),
    # ---------------- AI 모델 관리 (SFR-006)
    "tb_ai_endpoint": ("AI 연결 (실제 호출 대상 모델)", {
        "endpoint_id": "연결ID", "provider": "공급자", "model_name": "모델명", "kind": "용도 (chat/embed)",
        "base_url": "서버 주소", "key_env": "API 키 환경변수명", "status": "사용 상태", "dims": "임베딩 차원",
        "note": "비고", "last_check_at": "마지막 점검 일시", "last_check_ok": "마지막 점검 성공 여부",
        "last_check_ms": "마지막 점검 응답시간 (ms)", "last_check_msg": "마지막 점검 메시지",
        "created_at": "등록 일시"}),
    "tb_ai_model": ("업무 AI 모델 레지스트리 (SFR-006)", {
        "model_id": "업무모델ID", "model_nm": "업무모델명", "purpose": "하는 일", "area": "적용 영역",
        "model_type": "모델 유형", "version": "버전", "status": "운영 상태", "chain": "연결 순서 (주력→예비)",
        "params": "호출 파라미터", "description": "설명", "updated_at": "수정 일시"}),
    "tb_ai_model_hist": ("AI 모델 등록·배포·중지 이력 (SFR-006)", {
        "hist_id": "이력ID", "model_id": "업무모델ID", "action": "변경 유형", "before_val": "변경 전 값",
        "after_val": "변경 후 값", "memo": "메모", "created_at": "변경 일시"}),
    "tb_ai_call_log": ("AI 호출 이력 (SFR-006)", {
        "call_id": "호출ID", "model_id": "업무모델ID", "endpoint_id": "연결ID", "provider": "공급자",
        "model_name": "모델명", "input_chars": "입력 글자 수", "output_chars": "출력 글자 수",
        "tokens_in": "입력 토큰 수", "tokens_out": "출력 토큰 수", "item_cnt": "처리 항목 수",
        "latency_ms": "응답시간 (ms)", "ok": "성공 여부", "error_msg": "오류 메시지",
        "fallback_rank": "예비 연결 순번 (0=주력)", "ref_type": "참조 대상 유형", "ref_id": "참조 대상ID",
        "created_at": "호출 일시"}),
    "tb_ai_dataset": ("AI 학습·평가 데이터셋 (SFR-006)", {
        "ds_id": "데이터셋ID", "name": "이름", "purpose": "용도 (학습/평가)", "model_id": "업무모델ID",
        "source": "출처", "record_cnt": "건수", "items": "데이터 항목", "quality_note": "품질 메모",
        "created_at": "등록 일시"}),
    # ---------------- 공개정보 수집 / 지식베이스 (SFR-011)
    "tb_crawl_target": ("공개정보 수집 대상 (SFR-011)", {
        "target_id": "수집대상ID", "source_type": "소스 유형", "name": "대상명", "query": "검색어·주소",
        "max_items": "1회 최대 수집 건수", "schedule_minutes": "자동 수집 주기 (분)", "approved": "승인 여부",
        "approved_at": "승인 일시", "enabled": "사용 여부", "policy_note": "정책 메모",
        "last_run_at": "마지막 실행 일시", "created_at": "등록 일시", "settings": "수집 설정",
        "auto_publish": "자동 공개 여부", "policy_checks": "승인 체크리스트", "description": "설명"}),
    "tb_crawl_job": ("공개정보 수집 실행 이력 (SFR-011)", {
        "job_id": "실행ID", "target_id": "수집대상ID", "source": "소스", "query": "검색어", "status": "상태",
        "fetched": "가져온 건수", "inserted": "신규 저장 건수", "duplicated": "중복 건수", "message": "메시지",
        "started_at": "시작 일시", "finished_at": "종료 일시", "log": "실행 로그", "blocked": "차단 건수"}),
    "tb_kb_document": ("지식베이스 문서 (RAG 검색 대상)", {
        "doc_id": "문서ID", "source": "출처", "source_key": "출처 내 고유키", "doc_type": "문서 유형",
        "title": "제목", "authors": "저자", "journal": "학술지", "pub_year": "발행연도", "abstract": "초록",
        "keywords": "키워드", "url": "원문 주소", "lang": "언어", "title_norm": "정규화 제목 (중복 확인용)",
        "quality_flags": "품질 표시", "embedding": "임베딩", "embed_model": "임베딩 모델",
        "collected_at": "수집 일시", "status": "공개 상태", "org": "기관 (발행·소속)",
        "summary_ko": "AI 한국어 요약", "keywords_ko": "AI 한국어 주제어", "concepts": "연결 표준개념ID",
        "data_source": "사용 데이터 출처", "pub_date": "발행일", "license": "이용 조건", "content": "본문",
        "dcat": "DCAT 정규화본", "relevance": "보건의료 관련도 (AI)", "ai_meta": "AI 처리 정보",
        "target_id": "수집대상ID", "job_id": "수집 실행ID", "review_note": "검수 메모",
        "reviewed_at": "검수 일시"}),
    "tb_kb_usage": ("지식베이스 문서 사용 이력", {
        "usage_id": "사용ID", "doc_id": "문서ID", "used_in": "사용처", "ref_id": "사용처ID",
        "created_at": "사용 일시"}),
    # ---------------- 신청 문서 (SFR-008·013)
    "tb_doc_template": ("신청 문서 서식", {
        "template_id": "서식ID", "template_nm": "서식명", "doc_type": "문서 유형", "apply_to": "적용 대상",
        "sections": "항목 구성", "version": "버전", "updated_at": "수정 일시"}),
    "tb_research_design": ("연구 설계 (SFR-013)", {
        "design_id": "설계ID", "intent_text": "연구 의도 (입력문)", "cohort_query_id": "코호트 질의ID",
        "design": "설계 내용", "validation": "검증 결과", "size_check": "대상자 수 확인 결과",
        "ai_meta": "AI 처리 정보", "created_at": "등록 일시", "updated_at": "수정 일시"}),
    "tb_research_doc": ("신청 문서 (현재본)", {
        "doc_id": "문서ID", "appl_id": "신청ID", "doc_type": "문서 유형", "template_id": "서식ID",
        "template_version": "서식 버전", "sections": "항목별 내용", "refs": "인용 문헌ID 목록",
        "created_at": "등록 일시", "updated_at": "수정 일시", "ext_refs": "외부 인용 서지 (미저장 출처)"}),
    "tb_doc_version": ("신청 문서 버전 (저장·제출 시점)", {
        "ver_id": "버전ID", "doc_id": "문서ID", "version": "버전 번호", "sections": "항목별 내용",
        "refs": "인용 문헌ID 목록", "memo": "메모", "created_at": "저장 일시",
        "ext_refs": "외부 인용 서지 (미저장 출처)"}),
    "tb_doc_edit": ("연구자 수정 기록 (SFR-008 피드백)", {
        "edit_id": "수정ID", "template_id": "서식ID", "section_key": "항목 키", "doc_id": "문서ID",
        "ai_text": "AI 작성문", "human_text": "연구자 수정문", "edit_ratio": "수정 비율 (0~1)",
        "model_id": "업무모델ID", "endpoint_id": "연결ID", "created_at": "수정 일시"}),
},
"pmd": {
    "pm_article": ("PubMed 논문 (1행 = 논문 1편)", {
        "pmid": "PubMed 논문번호 (PMID)", "title": "논문 제목", "abstract": "초록", "journal": "학술지명",
        "journal_iso": "학술지 약칭", "issn": "학술지 ISSN", "issn_type": "ISSN 구분 (인쇄/전자)",
        "issn_linking": "학술지 대표 ISSN", "nlm_id": "학술지 NLM ID", "medline_ta": "학술지 MEDLINE 약칭",
        "journal_country": "학술지 발행국", "volume": "권", "issue": "호", "pages": "페이지",
        "start_page": "시작 페이지", "end_page": "끝 페이지", "elocation": "전자 위치번호",
        "pub_date": "발행일 (인쇄 호 기준)", "pub_year": "발행연도 (인쇄 호 기준)", "article_date": "전자출판일",
        "languages": "언어", "pub_types": "논문 유형", "pub_status": "출판 상태", "doi": "DOI",
        "pmcid": "PMC 번호 (무료 본문)", "pii": "출판사 논문번호 (PII)",
        "entrez_date": "PubMed 등록일", "medline_date": "MEDLINE 색인일", "date_completed": "색인 완료일",
        "date_revised": "레코드 수정일", "citation_subsets": "PubMed 수록 구분", "copyright": "초록 저작권 문구",
        "coi": "이해상충 진술", "retracted": "철회 논문 여부",
        "has_kr_author": "한국 소속 저자 포함 여부", "raw_file": "원본 XML 파일 경로", "loaded_at": "적재 일시"}),
    "pm_author": ("PubMed 저자·연구단 (1행 = 1명)", {
        "pmid": "PubMed 논문번호", "seq": "순번 (저자 먼저)", "role": "역할 (저자/연구단)", "last_name": "성",
        "fore_name": "이름", "initials": "이니셜", "collective": "단체 저자명", "affiliations": "소속기관",
        "is_kr": "한국 소속 여부", "orcid": "ORCID (저자 고유번호)", "equal_contrib": "공동 기여 여부"}),
    "pm_mesh": ("PubMed MeSH 주제어·보충 주제어 (1행 = 1개)", {
        "pmid": "PubMed 논문번호", "seq": "순번", "mesh_type": "구분 (주제어/보충)", "descriptor": "MeSH 주제어",
        "descriptor_ui": "MeSH 고유코드", "major": "주요 주제 여부", "qualifiers": "세부 한정어"}),
    "pm_reference": ("PubMed 참고문헌 (1행 = 인용한 문헌 1개)", {
        "pmid": "PubMed 논문번호", "seq": "순번", "citation": "인용 문구", "ref_pmid": "인용 문헌 PMID",
        "ref_doi": "인용 문헌 DOI", "ref_pmcid": "인용 문헌 PMC 번호"}),
    "pm_chemical": ("PubMed 화학물질·약물 (1행 = 물질 1개)", {
        "pmid": "PubMed 논문번호", "seq": "순번", "substance": "물질명", "substance_ui": "물질 MeSH 고유코드",
        "registry_number": "등록번호 (CAS 등)"}),
    "pm_databank": ("PubMed 임상시험·데이터 등록번호 (1행 = 번호 1개)", {
        "pmid": "PubMed 논문번호", "seq": "순번", "bank_name": "등록처", "accession": "등록번호"}),
    "pm_correction": ("PubMed 정정·철회·관련 논문 연결 (1행 = 연결 1개)", {
        "pmid": "PubMed 논문번호", "seq": "순번", "ref_type": "연결 유형", "ref_source": "연결 문헌 서지",
        "ref_pmid": "연결 문헌 PMID"}),
    "pm_other_abstract": ("PubMed 추가 초록 (다른 언어·쉬운 요약 등)", {
        "pmid": "PubMed 논문번호", "seq": "순번", "abs_type": "초록 유형", "language": "언어",
        "abstract": "초록", "copyright": "저작권 문구"}),
    "pm_keyword": ("PubMed 저자 키워드 (1행 = 키워드 1개)", {
        "pmid": "PubMed 논문번호", "seq": "순번", "keyword": "저자 키워드", "major": "주요 키워드 여부"}),
    "pm_grant": ("PubMed 연구비 정보 (1행 = 연구비 1건)", {
        "pmid": "PubMed 논문번호", "seq": "순번", "grant_id": "과제번호", "agency": "지원기관",
        "country": "지원 국가"}),
},
"cdm": {
    "cdm_source": ("CDM 원천 정보 (OMOP CDM v5.4)", {
        "cdm_source_name": "원천명", "cdm_source_abbreviation": "원천 약칭", "cdm_holder": "보유기관",
        "source_description": "원천 설명", "source_release_date": "원천 데이터 기준일",
        "cdm_release_date": "CDM 변환일", "cdm_version": "CDM 버전", "vocabulary_version": "어휘 버전"}),
    "concept": ("표준 개념 (OMOP CDM v5.4)", {
        "concept_id": "개념ID", "concept_name": "개념명", "domain_id": "도메인", "vocabulary_id": "어휘 체계",
        "concept_class_id": "개념 분류", "standard_concept": "표준개념 여부 (S/C)", "concept_code": "원천 코드",
        "valid_start_date": "유효 시작일", "valid_end_date": "유효 종료일", "invalid_reason": "무효 사유"}),
    "person": ("환자 (OMOP CDM v5.4)", {
        "person_id": "환자ID", "gender_concept_id": "성별 개념ID", "year_of_birth": "출생연도",
        "month_of_birth": "출생월", "race_concept_id": "인종 개념ID", "ethnicity_concept_id": "민족 개념ID",
        "location_id": "거주지ID", "person_source_value": "원내 환자번호 (식별자, 반출 금지)",
        "gender_source_value": "원천 성별값"}),
    "observation_period": ("관찰 기간 (OMOP CDM v5.4)", {
        "observation_period_id": "관찰기간ID", "person_id": "환자ID",
        "observation_period_start_date": "관찰 시작일", "observation_period_end_date": "관찰 종료일",
        "period_type_concept_id": "기간 유형 개념ID"}),
    "visit_occurrence": ("방문 (OMOP CDM v5.4)", {
        "visit_occurrence_id": "방문ID", "person_id": "환자ID", "visit_concept_id": "방문 유형 개념ID",
        "visit_start_date": "방문 시작일", "visit_end_date": "방문 종료일",
        "visit_type_concept_id": "기록 출처 개념ID", "care_site_id": "진료부서ID",
        "visit_source_value": "원천 방문 구분값"}),
    "condition_occurrence": ("진단 (OMOP CDM v5.4)", {
        "condition_occurrence_id": "진단ID", "person_id": "환자ID", "condition_concept_id": "진단 개념ID",
        "condition_start_date": "진단 시작일", "condition_end_date": "진단 종료일",
        "condition_type_concept_id": "기록 출처 개념ID", "visit_occurrence_id": "방문ID",
        "condition_source_value": "원천 상병코드 (KCD)"}),
    "measurement": ("검사 (OMOP CDM v5.4)", {
        "measurement_id": "검사ID", "person_id": "환자ID", "measurement_concept_id": "검사 개념ID",
        "measurement_date": "검사일", "measurement_type_concept_id": "기록 출처 개념ID",
        "value_as_number": "검사 결과 (수치)", "unit_concept_id": "단위 개념ID", "range_low": "정상 하한",
        "range_high": "정상 상한", "visit_occurrence_id": "방문ID", "measurement_source_value": "원내 검사코드",
        "unit_source_value": "원천 단위"}),
    "drug_exposure": ("투약 (OMOP CDM v5.4)", {
        "drug_exposure_id": "투약ID", "person_id": "환자ID", "drug_concept_id": "약품 개념ID",
        "drug_exposure_start_date": "투약 시작일", "drug_exposure_end_date": "투약 종료일",
        "drug_type_concept_id": "기록 출처 개념ID", "quantity": "수량", "days_supply": "처방 일수",
        "visit_occurrence_id": "방문ID", "drug_source_value": "원내 약품코드"}),
    "procedure_occurrence": ("처치·수술 (OMOP CDM v5.4)", {
        "procedure_occurrence_id": "처치ID", "person_id": "환자ID", "procedure_concept_id": "처치 개념ID",
        "procedure_date": "처치일", "procedure_type_concept_id": "기록 출처 개념ID",
        "visit_occurrence_id": "방문ID", "procedure_source_value": "원내 처치·수술 코드"}),
},
}


def statements(schema_map):
    """[(스키마, 테이블, 컬럼 or None, 코멘트)]"""
    out = []
    for sch, tables in schema_map.items():
        for t, (tc, cols) in tables.items():
            out.append((sch, t, None, tc))
            out += [(sch, t, c, cc) for c, cc in cols.items()]
    return out


def to_sql(sch, t, c, text):
    q = text.replace("'", "''")
    return (f"COMMENT ON TABLE {sch}.{t} IS '{q}';" if c is None
            else f"COMMENT ON COLUMN {sch}.{t}.{c} IS '{q}';")


def apply(dsn, label, items):
    import psycopg
    from psycopg import sql
    with psycopg.connect(dsn, autocommit=True) as conn:
        schemas = sorted({s for s, *_ in items})
        cols = {(r[0], r[1], r[2]) for r in conn.execute(
            "SELECT table_schema, table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = ANY(%s)", (schemas,))}
        tables = {(s, t) for s, t, _ in cols}
        done, skipped = 0, []
        for s, t, c, text in items:
            if (s, t) not in tables or (c and (s, t, c) not in cols):
                skipped.append(f"{s}.{t}" + (f".{c}" if c else "") + (" (테이블 없음)" if (s, t) not in tables else ""))
                continue
            if c is None:
                q = sql.SQL("COMMENT ON TABLE {}.{} IS {}").format(sql.Identifier(s), sql.Identifier(t), sql.Literal(text))
            else:
                q = sql.SQL("COMMENT ON COLUMN {}.{}.{} IS {}").format(
                    sql.Identifier(s), sql.Identifier(t), sql.Identifier(c), sql.Literal(text))
            conn.execute(q)
            done += 1
        missing = conn.execute(
            """SELECT c.table_schema, c.table_name, c.column_name
               FROM information_schema.columns c
               JOIN pg_class k ON k.relname = c.table_name
               JOIN pg_namespace n ON n.oid = k.relnamespace AND n.nspname = c.table_schema
               WHERE c.table_schema = ANY(%s) AND k.relkind = 'r'
                 AND col_description(k.oid, c.ordinal_position) IS NULL
               ORDER BY 1, 2, c.ordinal_position""", (schemas,)).fetchall()
    print(f"■ {label}: 적용 {done}건" + (f" · 건너뜀 {len(skipped)}건" if skipped else ""))
    tbl_skip = sorted({x for x in skipped if x.endswith("(테이블 없음)")})
    col_skip = [x for x in skipped if not x.endswith("(테이블 없음)")]
    for x in tbl_skip:
        print(f"    - 없음: {x}")
    for x in col_skip:
        print(f"    - 컬럼 없음: {x}")
    if missing:
        print(f"    ※ 코멘트가 없는 컬럼 {len(missing)}개 (스키마 파일에 없던 컬럼):")
        for s, t, c in missing:
            print(f"      {s}.{t}.{c}")
    else:
        print("    모든 컬럼에 코멘트가 있습니다.")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--sql", action="store_true", help="적용하지 않고 setup/comments.sql 로 저장")
    a = ap.parse_args()
    ps = config.PORTAL_SCHEMA
    portal = statements({ps: C["hdp"], "pmd": C["pmd"]})
    hosp = statements({"cdm": C["cdm"]})
    if a.sql:
        out = config.ROOT / "setup" / "comments.sql"
        lines = [f"-- 포털 DB ({config.PORTAL_DB})"] + [to_sql(*x) for x in portal] + \
                ["", "-- 가상 병원 DB (" + ", ".join(v[1] for v in config.HOSPITALS.values()) + ") 각각에서 실행"] + \
                [to_sql(*x) for x in hosp]
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"저장: {out} ({len(portal) + len(hosp)}건)")
        return
    apply(config.portal_dsn(), f"포털 DB {config.PORTAL_DB} ({ps}, pmd)", portal)
    for code, (nm, db, _) in config.HOSPITALS.items():
        try:
            apply(config.dsn(db), f"병원 DB {db} ({nm}, cdm)", hosp)
        except Exception as e:  # noqa: BLE001
            print(f"■ 병원 DB {db}: 접속 실패 - {e}")


if __name__ == "__main__":
    main()

-- V0011 DB 표준화 (2026-12-07): 행정안전부 공공데이터 공통표준 8차(단어 · 용어 · 도메인) 적용
--   근거: 「공공기관의 데이터베이스 표준화 지침」(행정안전부 고시), 제안요청서 DAR-001 · DAR-003
--   대응표: data/db/DB표준화_매핑표_261204.xlsx (스키마 2 · 테이블 53 · 컬럼 662)
--   하는 일 (한 트랜잭션 — 하나라도 실패하면 전부 되돌아감)
--     0) 사전 점검: 길이가 줄어드는 컬럼에 넘치는 값이 없는지, 연도 값이 4자리인지
--     1) 뷰 5개를 잠시 지움 (마지막에 새 이름으로 다시 만듦)
--     2) 스키마 이름: cmm → com, meta → mtdt
--     3) 테이블 · 컬럼 이름
--     4) 타입: 참거짓 → Y/N(여부C1), 날짜 → YYYYMMDD(연월일C8), 연도 → 글자 4자리(연도C4), 길이 · 정밀도 조정
--     5) 컬럼 삭제: mtdt.dtbk.bfr_ttl_list (자료집 옛 제목 — 값 없음 · 쓰는 곳 없음)
--     6) 제약 · 인덱스 · 시퀀스 이름: pk_ · fk_ · uk_ · ck_ · ix_ · ux_ · sq_ + 테이블(+컬럼)
--     7) 함수 · 프로시저 본문을 새 이름으로 다시 만듦 (함수 이름 · 결과 칸 이름은 그대로)
--     8) 뷰 다시 만들기 (v_ + 표준 약어)
--     9) 코멘트: 테이블 · 컬럼 한글명
--    10) 데이터 안의 이름: 속성 저장 위치(mtdt.atrb.strg_col_nm). 변경이력의 대상 · 항목 글은 기록 당시 이름표라 그대로
--   제외: kci · pmd(원천 항목명 그대로) · v02_*(V0012에서 백업 후 삭제) · public.schema_migration(도구)

-- 0) 사전 점검 ------------------------------------------------------------
DO $chk$
DECLARE e text := '';
BEGIN
  IF to_regnamespace('cmm') IS NULL OR to_regclass('meta.dataset') IS NULL THEN RAISE EXCEPTION 'V0011: 예전 이름(cmm · meta)이 없음 — 이미 적용했거나 DB가 다름'; END IF;
  IF to_regnamespace('com') IS NOT NULL OR to_regnamespace('mtdt') IS NOT NULL THEN RAISE EXCEPTION 'V0011: 새 스키마(com · mtdt)가 이미 있음'; END IF;
  IF EXISTS (SELECT 1 FROM ai.call_log WHERE char_length(error_txt) > 4000) THEN e := e || 'ai.call_log.error_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM ai.endpoint WHERE char_length(model_nm) > 100) THEN e := e || 'ai.endpoint.model_nm > 100자; '; END IF;
  IF EXISTS (SELECT 1 FROM ai.endpoint WHERE char_length(note_txt) > 4000) THEN e := e || 'ai.endpoint.note_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM ai.endpoint WHERE char_length(last_check_txt) > 4000) THEN e := e || 'ai.endpoint.last_check_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM ai.model WHERE char_length(model_nm) > 100) THEN e := e || 'ai.model.model_nm > 100자; '; END IF;
  IF EXISTS (SELECT 1 FROM ai.model WHERE char_length(purpose_txt) > 4000) THEN e := e || 'ai.model.purpose_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM ai.model WHERE char_length(description_txt) > 4000) THEN e := e || 'ai.model.description_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM ai.train_set WHERE char_length(quality_txt) > 4000) THEN e := e || 'ai.train_set.quality_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM aply.application WHERE char_length(title) > 256) THEN e := e || 'aply.application.title > 256자; '; END IF;
  IF EXISTS (SELECT 1 FROM aply.application WHERE char_length(purpose_txt) > 4000) THEN e := e || 'aply.application.purpose_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM aply.application_doc WHERE char_length(memo_txt) > 4000) THEN e := e || 'aply.application_doc.memo_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM aply.application_hist WHERE char_length(memo_txt) > 4000) THEN e := e || 'aply.application_hist.memo_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM aply.application_hist WHERE char_length(changed_by) > 20) THEN e := e || 'aply.application_hist.changed_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM aply.cohort_dispatch WHERE char_length(error_txt) > 4000) THEN e := e || 'aply.cohort_dispatch.error_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM aply.cohort_query WHERE char_length(nl_txt) > 4000) THEN e := e || 'aply.cohort_query.nl_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM aply.cohort_query WHERE char_length(requested_by) > 20) THEN e := e || 'aply.cohort_query.requested_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM aply.doc_edit WHERE char_length(ai_txt) > 4000) THEN e := e || 'aply.doc_edit.ai_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM aply.doc_edit WHERE char_length(human_txt) > 4000) THEN e := e || 'aply.doc_edit.human_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM aply.doc_template WHERE char_length(template_nm) > 100) THEN e := e || 'aply.doc_template.template_nm > 100자; '; END IF;
  IF EXISTS (SELECT 1 FROM aply.research_design WHERE char_length(intent_txt) > 4000) THEN e := e || 'aply.research_design.intent_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM aply.research_design WHERE char_length(created_by) > 20) THEN e := e || 'aply.research_design.created_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.agent WHERE char_length(api_key_hash) > 100) THEN e := e || 'cmm.agent.api_key_hash > 100자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.audit_log WHERE char_length(reason_txt) > 4000) THEN e := e || 'cmm.audit_log.reason_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.audit_log WHERE char_length(changed_by) > 20) THEN e := e || 'cmm.audit_log.changed_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.code_set WHERE char_length(set_nm) > 100) THEN e := e || 'cmm.code_set.set_nm > 100자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.code_set WHERE char_length(system_nm) > 100) THEN e := e || 'cmm.code_set.system_nm > 100자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.code_set WHERE char_length(src_code_id) > 20) THEN e := e || 'cmm.code_set.src_code_id > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.code_value WHERE char_length(code_nm) > 100) THEN e := e || 'cmm.code_value.code_nm > 100자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.code_value WHERE char_length(eng_nm) > 100) THEN e := e || 'cmm.code_value.eng_nm > 100자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.event_log WHERE char_length(message_txt) > 4000) THEN e := e || 'cmm.event_log.message_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.org_registry WHERE char_length(src_key) > 100) THEN e := e || 'cmm.org_registry.src_key > 100자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.org_registry WHERE char_length(parent_nm) > 200) THEN e := e || 'cmm.org_registry.parent_nm > 200자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.org_registry WHERE char_length(prev_src_key) > 100) THEN e := e || 'cmm.org_registry.prev_src_key > 100자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.organization WHERE char_length(official_src_key) > 100) THEN e := e || 'cmm.organization.official_src_key > 100자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.organization WHERE char_length(confirmed_by) > 20) THEN e := e || 'cmm.organization.confirmed_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.organization WHERE char_length(biz_reg_no) > 10) THEN e := e || 'cmm.organization.biz_reg_no > 10자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.organization WHERE char_length(ndi_token) > 100) THEN e := e || 'cmm.organization.ndi_token > 100자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.organization WHERE char_length(created_by) > 20) THEN e := e || 'cmm.organization.created_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM cmm.organization WHERE char_length(updated_by) > 20) THEN e := e || 'cmm.organization.updated_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.attribute WHERE char_length(label_ko) > 100) THEN e := e || 'meta.attribute.label_ko > 100자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.attribute WHERE char_length(definition_txt) > 4000) THEN e := e || 'meta.attribute.definition_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.attribute WHERE char_length(common_note_txt) > 4000) THEN e := e || 'meta.attribute.common_note_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.catalog WHERE char_length(title) > 256) THEN e := e || 'meta.catalog.title > 256자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.catalog WHERE char_length(description_txt) > 4000) THEN e := e || 'meta.catalog.description_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.catalog WHERE char_length(license_txt) > 200) THEN e := e || 'meta.catalog.license_txt > 200자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.data_element WHERE char_length(description_txt) > 4000) THEN e := e || 'meta.data_element.description_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.data_element WHERE char_length(sample_value) > 4000) THEN e := e || 'meta.data_element.sample_value > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.data_table WHERE start_yr IS NOT NULL AND start_yr NOT BETWEEN 1000 AND 9999) THEN e := e || 'meta.data_table.start_yr 4자리 아님; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.data_table WHERE end_yr IS NOT NULL AND end_yr NOT BETWEEN 1000 AND 9999) THEN e := e || 'meta.data_table.end_yr 4자리 아님; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.data_table WHERE char_length(description_txt) > 4000) THEN e := e || 'meta.data_table.description_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.dataset WHERE char_length(created_by) > 20) THEN e := e || 'meta.dataset.created_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.dataset_match WHERE char_length(basis_txt) > 4000) THEN e := e || 'meta.dataset_match.basis_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.dataset_match WHERE char_length(decided_by) > 20) THEN e := e || 'meta.dataset_match.decided_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.dataset_version WHERE char_length(change_txt) > 4000) THEN e := e || 'meta.dataset_version.change_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.dataset_version WHERE char_length(created_by) > 20) THEN e := e || 'meta.dataset_version.created_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.dataset_version WHERE char_length(updated_by) > 20) THEN e := e || 'meta.dataset_version.updated_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.feedback WHERE char_length(content_txt) > 4000) THEN e := e || 'meta.feedback.content_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.feedback WHERE char_length(handled_txt) > 4000) THEN e := e || 'meta.feedback.handled_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.feedback WHERE char_length(handled_by) > 20) THEN e := e || 'meta.feedback.handled_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.guide WHERE char_length(title) > 256) THEN e := e || 'meta.guide.title > 256자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.guide WHERE char_length(intro_txt) > 4000) THEN e := e || 'meta.guide.intro_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.guide WHERE char_length(scope_txt) > 4000) THEN e := e || 'meta.guide.scope_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.guide WHERE char_length(format_txt) > 4000) THEN e := e || 'meta.guide.format_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.guide WHERE char_length(access_txt) > 4000) THEN e := e || 'meta.guide.access_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.guide WHERE char_length(linkage_txt) > 4000) THEN e := e || 'meta.guide.linkage_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.guide WHERE char_length(structure_txt) > 4000) THEN e := e || 'meta.guide.structure_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.guide WHERE char_length(studies_txt) > 4000) THEN e := e || 'meta.guide.studies_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.guide WHERE char_length(memo_txt) > 4000) THEN e := e || 'meta.guide.memo_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.load_batch WHERE char_length(created_by) > 20) THEN e := e || 'meta.load_batch.created_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.metadata_value WHERE char_length(value_txt) > 4000) THEN e := e || 'meta.metadata_value.value_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.metadata_value WHERE char_length(raw_value) > 4000) THEN e := e || 'meta.metadata_value.raw_value > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.metadata_value WHERE char_length(note_txt) > 4000) THEN e := e || 'meta.metadata_value.note_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.metadata_value WHERE char_length(evidence_quote_txt) > 4000) THEN e := e || 'meta.metadata_value.evidence_quote_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.metadata_value WHERE char_length(created_by) > 20) THEN e := e || 'meta.metadata_value.created_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.offering WHERE char_length(apply_txt) > 4000) THEN e := e || 'meta.offering.apply_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.offering WHERE char_length(restriction_txt) > 4000) THEN e := e || 'meta.offering.restriction_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.offering WHERE char_length(hold_reason_txt) > 4000) THEN e := e || 'meta.offering.hold_reason_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.offering WHERE char_length(created_by) > 20) THEN e := e || 'meta.offering.created_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.offering WHERE char_length(updated_by) > 20) THEN e := e || 'meta.offering.updated_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.profile WHERE char_length(change_txt) > 4000) THEN e := e || 'meta.profile.change_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.source_doc WHERE char_length(file_nm) > 300) THEN e := e || 'meta.source_doc.file_nm > 300자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.source_doc WHERE char_length(file_path) > 300) THEN e := e || 'meta.source_doc.file_path > 300자; '; END IF;
  IF EXISTS (SELECT 1 FROM meta.source_doc WHERE doc_yr IS NOT NULL AND doc_yr NOT BETWEEN 1000 AND 9999) THEN e := e || 'meta.source_doc.doc_yr 4자리 아님; '; END IF;
  IF EXISTS (SELECT 1 FROM rsch.dataset_document WHERE char_length(evidence_txt) > 4000) THEN e := e || 'rsch.dataset_document.evidence_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM rsch.dataset_document WHERE char_length(approved_by) > 20) THEN e := e || 'rsch.dataset_document.approved_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM rsch.dataset_document WHERE char_length(memo_txt) > 4000) THEN e := e || 'rsch.dataset_document.memo_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM rsch.document WHERE char_length(title) > 1000) THEN e := e || 'rsch.document.title > 1000자; '; END IF;
  IF EXISTS (SELECT 1 FROM rsch.document WHERE char_length(venue_nm) > 200) THEN e := e || 'rsch.document.venue_nm > 200자; '; END IF;
  IF EXISTS (SELECT 1 FROM rsch.document WHERE pub_yr IS NOT NULL AND pub_yr NOT BETWEEN 1000 AND 9999) THEN e := e || 'rsch.document.pub_yr 4자리 아님; '; END IF;
  IF EXISTS (SELECT 1 FROM rsch.document WHERE char_length(doi) > 100) THEN e := e || 'rsch.document.doi > 100자; '; END IF;
  IF EXISTS (SELECT 1 FROM rsch.document WHERE char_length(title_en) > 1000) THEN e := e || 'rsch.document.title_en > 1000자; '; END IF;
  IF EXISTS (SELECT 1 FROM rsch.document WHERE char_length(oneline_ko) > 4000) THEN e := e || 'rsch.document.oneline_ko > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM rsch.researcher_rule WHERE char_length(decided_by) > 20) THEN e := e || 'rsch.researcher_rule.decided_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM rsch.researcher_rule WHERE char_length(memo_txt) > 4000) THEN e := e || 'rsch.researcher_rule.memo_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM rsch.search_query WHERE char_length(query_txt) > 4000) THEN e := e || 'rsch.search_query.query_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM rsch.search_query WHERE char_length(criteria_txt) > 4000) THEN e := e || 'rsch.search_query.criteria_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM rsch.search_query WHERE period_from_yr IS NOT NULL AND period_from_yr NOT BETWEEN 1000 AND 9999) THEN e := e || 'rsch.search_query.period_from_yr 4자리 아님; '; END IF;
  IF EXISTS (SELECT 1 FROM rsch.search_query WHERE period_to_yr IS NOT NULL AND period_to_yr NOT BETWEEN 1000 AND 9999) THEN e := e || 'rsch.search_query.period_to_yr 4자리 아님; '; END IF;
  IF EXISTS (SELECT 1 FROM srch.refresh_run WHERE char_length(fail_txt) > 4000) THEN e := e || 'srch.refresh_run.fail_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM srch.refresh_run WHERE char_length(requested_by) > 20) THEN e := e || 'srch.refresh_run.requested_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM srch.refresh_run WHERE char_length(error_txt) > 4000) THEN e := e || 'srch.refresh_run.error_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM srch.refresh_run WHERE char_length(resolved_txt) > 4000) THEN e := e || 'srch.refresh_run.resolved_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM srch.refresh_run WHERE char_length(resolved_by) > 20) THEN e := e || 'srch.refresh_run.resolved_by > 20자; '; END IF;
  IF EXISTS (SELECT 1 FROM srch.search_doc WHERE char_length(title) > 256) THEN e := e || 'srch.search_doc.title > 256자; '; END IF;
  IF EXISTS (SELECT 1 FROM srch.search_doc WHERE char_length(description_txt) > 4000) THEN e := e || 'srch.search_doc.description_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM srch.search_doc WHERE char_length(item_info_txt) > 4000) THEN e := e || 'srch.search_doc.item_info_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM srch.search_doc WHERE char_length(table_names_txt) > 4000) THEN e := e || 'srch.search_doc.table_names_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM srch.search_doc WHERE char_length(note_txt) > 4000) THEN e := e || 'srch.search_doc.note_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM srch.search_doc WHERE period_start_yr IS NOT NULL AND period_start_yr NOT BETWEEN 1000 AND 9999) THEN e := e || 'srch.search_doc.period_start_yr 4자리 아님; '; END IF;
  IF EXISTS (SELECT 1 FROM srch.search_doc WHERE period_end_yr IS NOT NULL AND period_end_yr NOT BETWEEN 1000 AND 9999) THEN e := e || 'srch.search_doc.period_end_yr 4자리 아님; '; END IF;
  IF EXISTS (SELECT 1 FROM srch.search_doc WHERE char_length(apply_txt) > 4000) THEN e := e || 'srch.search_doc.apply_txt > 4000자; '; END IF;
  IF EXISTS (SELECT 1 FROM srch.search_doc WHERE person_cnt <> trunc(person_cnt)) THEN e := e || 'srch.search_doc.person_cnt 소수 있음; '; END IF;
  IF EXISTS (SELECT 1 FROM srch.test_case WHERE char_length(note_txt) > 4000) THEN e := e || 'srch.test_case.note_txt > 4000자; '; END IF;
  IF e <> '' THEN RAISE EXCEPTION 'V0011 사전 점검 실패 (아무것도 바뀌지 않음): %', e; END IF;
END $chk$;

-- 1) 뷰 잠시 지움 (권한은 기억했다가 다시 줌) ------------------------------------
CREATE TEMP TABLE _v0011_grant ON COMMIT DROP AS SELECT table_schema || '.' || table_name obj, grantee, privilege_type
  FROM information_schema.role_table_grants WHERE grantee <> current_user AND grantee <> 'PUBLIC' AND (table_schema || '.' || table_name) IN ('meta.v_count', 'meta.v_fill_rate', 'meta.v_value', 'rsch.v_public_document', 'srch.v_refresh_hold');
DROP VIEW meta.v_count;
DROP VIEW meta.v_fill_rate;
DROP VIEW meta.v_value;
DROP VIEW rsch.v_public_document;
DROP VIEW srch.v_refresh_hold;

-- 2) 스키마 ---------------------------------------------------------------
ALTER SCHEMA cmm RENAME TO com;
ALTER SCHEMA meta RENAME TO mtdt;

-- 3) 테이블 · 컬럼 이름 -------------------------------------------------------
ALTER TABLE ai.call_log RENAME TO clot_log;
ALTER TABLE ai.endpoint RENAME TO mdl_lnkg;
ALTER TABLE ai.model RENAME TO task_mdl;
ALTER TABLE ai.train_set RENAME TO lrn_data;
ALTER TABLE aply.application RENAME TO utztn_aply;
ALTER TABLE aply.application_doc RENAME TO aply_doc;
ALTER TABLE aply.application_hist RENAME TO aply_hstry;
ALTER TABLE aply.application_item RENAME TO aply_trgt;
ALTER TABLE aply.cohort_dispatch RENAME TO cohrt_inq_cnvy;
ALTER TABLE aply.cohort_query RENAME TO cohrt_inq;
ALTER TABLE aply.doc_edit RENAME TO doc_mdfcn_hstry;
ALTER TABLE aply.doc_template RENAME TO doc_tmplt;
ALTER TABLE aply.research_design RENAME TO rsch_design;
ALTER TABLE com.agent RENAME TO agt;
ALTER TABLE com.audit_log RENAME TO chg_hstry;
ALTER TABLE com.code_set RENAME TO cd_group;
ALTER TABLE com.code_value RENAME TO cd;
ALTER TABLE com.event_log RENAME TO evt_log;
ALTER TABLE com.org_name RENAME TO inst_nm_list;
ALTER TABLE com.org_registry RENAME TO ofcl_inst_list;
ALTER TABLE com.organization RENAME TO inst;
ALTER TABLE mtdt.attribute RENAME TO atrb;
ALTER TABLE mtdt.catalog RENAME TO ctlg;
ALTER TABLE mtdt.data_element RENAME TO datst_artcl;
ALTER TABLE mtdt.data_table RENAME TO datst_tbl;
ALTER TABLE mtdt.dataset RENAME TO datst;
ALTER TABLE mtdt.dataset_match RENAME TO datst_jgmt;
ALTER TABLE mtdt.dataset_version RENAME TO datst_ver;
ALTER TABLE mtdt.feedback RENAME TO mdfcn_dmnd;
ALTER TABLE mtdt.guide RENAME TO dtbk;
ALTER TABLE mtdt.load_batch RENAME TO load_bndl;
ALTER TABLE mtdt.metadata_value RENAME TO mtdt_vl;
ALTER TABLE mtdt.offering RENAME TO pvsn;
ALTER TABLE mtdt.profile RENAME TO std_ver;
ALTER TABLE mtdt.profile_attribute RENAME TO std_ver_atrb;
ALTER TABLE mtdt.quality_result RENAME TO qlty_dgns_rslt;
ALTER TABLE mtdt.source_doc RENAME TO sou_doc;
ALTER TABLE rsch.dataset_document RENAME TO datst_ltrt;
ALTER TABLE rsch.document RENAME TO ltrt;
ALTER TABLE rsch.document_author RENAME TO ltrt_aut;
ALTER TABLE rsch.researcher RENAME TO rscr;
ALTER TABLE rsch.researcher_rule RENAME TO rscr_rul;
ALTER TABLE rsch.search_query RENAME TO srch_cnd;
ALTER TABLE srch.refresh_run RENAME TO srch_updt_hstry;
ALTER TABLE srch.search_doc RENAME TO srch_doc;
ALTER TABLE srch.search_weight RENAME TO srch_wgvl;
ALTER TABLE srch.test_case RENAME TO srch_test_case;

ALTER TABLE ai.clot_log RENAME COLUMN call_id TO clot_sn;
ALTER TABLE ai.clot_log RENAME COLUMN model_cd TO task_mdl_cd;
ALTER TABLE ai.clot_log RENAME COLUMN endpoint_cd TO mdl_lnkg_cd;
ALTER TABLE ai.clot_log RENAME COLUMN input_chars TO inpt_ltr_cnt;
ALTER TABLE ai.clot_log RENAME COLUMN output_chars TO otpt_ltr_cnt;
ALTER TABLE ai.clot_log RENAME COLUMN tokens_in TO inpt_tkn_cnt;
ALTER TABLE ai.clot_log RENAME COLUMN tokens_out TO otpt_tkn_cnt;
ALTER TABLE ai.clot_log RENAME COLUMN item_cnt TO prcs_nocs;
ALTER TABLE ai.clot_log RENAME COLUMN latency_ms TO rspns_hr_ms;
ALTER TABLE ai.clot_log RENAME COLUMN is_ok TO scs_yn;
ALTER TABLE ai.clot_log RENAME COLUMN error_txt TO err_cn;
ALTER TABLE ai.clot_log RENAME COLUMN fallback_rank TO lnkg_rnk;
ALTER TABLE ai.clot_log RENAME COLUMN ref_type_nm TO task_se_nm;
ALTER TABLE ai.clot_log RENAME COLUMN ref_id TO task_trgt_sn;
ALTER TABLE ai.clot_log RENAME COLUMN called_at TO clot_dt;
ALTER TABLE ai.mdl_lnkg RENAME COLUMN endpoint_cd TO mdl_lnkg_cd;
ALTER TABLE ai.mdl_lnkg RENAME COLUMN provider_cd TO splr_cd;
ALTER TABLE ai.mdl_lnkg RENAME COLUMN model_nm TO mdl_nm;
ALTER TABLE ai.mdl_lnkg RENAME COLUMN kind_cd TO mdl_knd_cd;
ALTER TABLE ai.mdl_lnkg RENAME COLUMN base_url TO url_addr;
ALTER TABLE ai.mdl_lnkg RENAME COLUMN key_env_nm TO cert_vrbl_nm;
ALTER TABLE ai.mdl_lnkg RENAME COLUMN status_cd TO stts_cd;
ALTER TABLE ai.mdl_lnkg RENAME COLUMN dims TO vctr_dim_cnt;
ALTER TABLE ai.mdl_lnkg RENAME COLUMN note_txt TO rmrk_cn;
ALTER TABLE ai.mdl_lnkg RENAME COLUMN last_check_at TO last_chck_dt;
ALTER TABLE ai.mdl_lnkg RENAME COLUMN last_check_ok TO last_chck_scs_yn;
ALTER TABLE ai.mdl_lnkg RENAME COLUMN last_check_ms TO last_chck_rspns_ms;
ALTER TABLE ai.mdl_lnkg RENAME COLUMN last_check_txt TO last_chck_rslt_cn;
ALTER TABLE ai.mdl_lnkg RENAME COLUMN created_at TO reg_dt;
ALTER TABLE ai.task_mdl RENAME COLUMN model_cd TO task_mdl_cd;
ALTER TABLE ai.task_mdl RENAME COLUMN model_nm TO mdl_nm;
ALTER TABLE ai.task_mdl RENAME COLUMN purpose_txt TO prps_cn;
ALTER TABLE ai.task_mdl RENAME COLUMN area_txt TO aplcn_scp_cn;
ALTER TABLE ai.task_mdl RENAME COLUMN model_type_cd TO mdl_type_cd;
ALTER TABLE ai.task_mdl RENAME COLUMN version_txt TO ver_nm;
ALTER TABLE ai.task_mdl RENAME COLUMN status_cd TO stts_cd;
ALTER TABLE ai.task_mdl RENAME COLUMN chain TO lnkg_seq_list;
ALTER TABLE ai.task_mdl RENAME COLUMN params_json TO clot_stng_cn;
ALTER TABLE ai.task_mdl RENAME COLUMN description_txt TO expln_cn;
ALTER TABLE ai.task_mdl RENAME COLUMN updated_at TO mdfcn_dt;
ALTER TABLE ai.lrn_data RENAME COLUMN train_set_id TO lrn_data_sn;
ALTER TABLE ai.lrn_data RENAME COLUMN train_set_nm TO lrn_data_nm;
ALTER TABLE ai.lrn_data RENAME COLUMN purpose_txt TO prps_cn;
ALTER TABLE ai.lrn_data RENAME COLUMN model_cd TO task_mdl_cd;
ALTER TABLE ai.lrn_data RENAME COLUMN source_txt TO src_cn;
ALTER TABLE ai.lrn_data RENAME COLUMN record_cnt TO nocs;
ALTER TABLE ai.lrn_data RENAME COLUMN items_json TO artcl_cn;
ALTER TABLE ai.lrn_data RENAME COLUMN quality_txt TO qlty_cn;
ALTER TABLE ai.lrn_data RENAME COLUMN created_at TO reg_dt;
ALTER TABLE aply.utztn_aply RENAME COLUMN application_id TO aply_sn;
ALTER TABLE aply.utztn_aply RENAME COLUMN request_type_cd TO aply_type_cd;
ALTER TABLE aply.utztn_aply RENAME COLUMN applicant_nm TO aplcnt_nm;
ALTER TABLE aply.utztn_aply RENAME COLUMN affiliation_txt TO ogdp_cn;
ALTER TABLE aply.utztn_aply RENAME COLUMN title TO ttl;
ALTER TABLE aply.utztn_aply RENAME COLUMN purpose_txt TO prps_cn;
ALTER TABLE aply.utztn_aply RENAME COLUMN design_id TO rsch_design_sn;
ALTER TABLE aply.utztn_aply RENAME COLUMN cohort_query_id TO cohrt_inq_sn;
ALTER TABLE aply.utztn_aply RENAME COLUMN provide_type_cd TO pvsn_mth_cd;
ALTER TABLE aply.utztn_aply RENAME COLUMN status_cd TO stts_cd;
ALTER TABLE aply.utztn_aply RENAME COLUMN submitted_at TO sbmsn_dt;
ALTER TABLE aply.utztn_aply RENAME COLUMN created_at TO reg_dt;
ALTER TABLE aply.utztn_aply RENAME COLUMN updated_at TO mdfcn_dt;
ALTER TABLE aply.aply_doc RENAME COLUMN app_doc_id TO aply_doc_sn;
ALTER TABLE aply.aply_doc RENAME COLUMN application_id TO aply_sn;
ALTER TABLE aply.aply_doc RENAME COLUMN template_cd TO tmplt_cd;
ALTER TABLE aply.aply_doc RENAME COLUMN template_version_no TO tmplt_ver_seq;
ALTER TABLE aply.aply_doc RENAME COLUMN version_no TO ver_seq;
ALTER TABLE aply.aply_doc RENAME COLUMN is_current TO now_yn;
ALTER TABLE aply.aply_doc RENAME COLUMN sections_json TO sect_cn;
ALTER TABLE aply.aply_doc RENAME COLUMN ref_document_ids TO qtn_ltrt_sn_list;
ALTER TABLE aply.aply_doc RENAME COLUMN ext_refs_json TO otsd_qtn_cn;
ALTER TABLE aply.aply_doc RENAME COLUMN memo_txt TO memo_cn;
ALTER TABLE aply.aply_doc RENAME COLUMN created_at TO reg_dt;
ALTER TABLE aply.aply_hstry RENAME COLUMN hist_id TO aply_hstry_sn;
ALTER TABLE aply.aply_hstry RENAME COLUMN application_id TO aply_sn;
ALTER TABLE aply.aply_hstry RENAME COLUMN status_cd TO stts_cd;
ALTER TABLE aply.aply_hstry RENAME COLUMN memo_txt TO memo_cn;
ALTER TABLE aply.aply_hstry RENAME COLUMN changed_by TO chnrg_id;
ALTER TABLE aply.aply_hstry RENAME COLUMN changed_at TO chg_dt;
ALTER TABLE aply.aply_trgt RENAME COLUMN application_id TO aply_sn;
ALTER TABLE aply.aply_trgt RENAME COLUMN offering_id TO pvsn_sn;
ALTER TABLE aply.aply_trgt RENAME COLUMN dataset_version_id TO datst_ver_sn;
ALTER TABLE aply.cohrt_inq_cnvy RENAME COLUMN dispatch_id TO cnvy_sn;
ALTER TABLE aply.cohrt_inq_cnvy RENAME COLUMN cohort_query_id TO cohrt_inq_sn;
ALTER TABLE aply.cohrt_inq_cnvy RENAME COLUMN agent_id TO agt_sn;
ALTER TABLE aply.cohrt_inq_cnvy RENAME COLUMN status_cd TO stts_cd;
ALTER TABLE aply.cohrt_inq_cnvy RENAME COLUMN sent_at TO trsm_dt;
ALTER TABLE aply.cohrt_inq_cnvy RENAME COLUMN done_at TO cmptn_dt;
ALTER TABLE aply.cohrt_inq_cnvy RENAME COLUMN elapsed_ms TO req_ms;
ALTER TABLE aply.cohrt_inq_cnvy RENAME COLUMN result_json TO rslt_cn;
ALTER TABLE aply.cohrt_inq_cnvy RENAME COLUMN error_txt TO err_cn;
ALTER TABLE aply.cohrt_inq RENAME COLUMN cohort_query_id TO cohrt_inq_sn;
ALTER TABLE aply.cohrt_inq RENAME COLUMN design_id TO rsch_design_sn;
ALTER TABLE aply.cohrt_inq RENAME COLUMN nl_txt TO orgtxt_cnd_cn;
ALTER TABLE aply.cohrt_inq RENAME COLUMN criteria_json TO cnd_cn;
ALTER TABLE aply.cohrt_inq RENAME COLUMN criteria_expanded TO expn_cnd_cn;
ALTER TABLE aply.cohrt_inq RENAME COLUMN requested_by TO rqstr_id;
ALTER TABLE aply.cohrt_inq RENAME COLUMN created_at TO reg_dt;
ALTER TABLE aply.doc_mdfcn_hstry RENAME COLUMN edit_id TO mdfcn_sn;
ALTER TABLE aply.doc_mdfcn_hstry RENAME COLUMN app_doc_id TO aply_doc_sn;
ALTER TABLE aply.doc_mdfcn_hstry RENAME COLUMN section_key TO sect_nm;
ALTER TABLE aply.doc_mdfcn_hstry RENAME COLUMN ai_txt TO ai_rcmdtn_cn;
ALTER TABLE aply.doc_mdfcn_hstry RENAME COLUMN human_txt TO last_cn;
ALTER TABLE aply.doc_mdfcn_hstry RENAME COLUMN edit_ratio TO mdfcn_rt;
ALTER TABLE aply.doc_mdfcn_hstry RENAME COLUMN ai_call_id TO clot_sn;
ALTER TABLE aply.doc_mdfcn_hstry RENAME COLUMN created_at TO reg_dt;
ALTER TABLE aply.doc_tmplt RENAME COLUMN template_cd TO tmplt_cd;
ALTER TABLE aply.doc_tmplt RENAME COLUMN template_nm TO tmplt_nm;
ALTER TABLE aply.doc_tmplt RENAME COLUMN apply_to_txt TO aplcn_trgt_cn;
ALTER TABLE aply.doc_tmplt RENAME COLUMN sections_json TO sect_cn;
ALTER TABLE aply.doc_tmplt RENAME COLUMN version_no TO ver_seq;
ALTER TABLE aply.doc_tmplt RENAME COLUMN updated_at TO mdfcn_dt;
ALTER TABLE aply.rsch_design RENAME COLUMN design_id TO rsch_design_sn;
ALTER TABLE aply.rsch_design RENAME COLUMN intent_txt TO rsch_prps_cn;
ALTER TABLE aply.rsch_design RENAME COLUMN design_json TO design_cn;
ALTER TABLE aply.rsch_design RENAME COLUMN validation_json TO vrfc_rslt_cn;
ALTER TABLE aply.rsch_design RENAME COLUMN size_check_json TO trgt_scl_cn;
ALTER TABLE aply.rsch_design RENAME COLUMN ai_call_id TO clot_sn;
ALTER TABLE aply.rsch_design RENAME COLUMN created_by TO rgtr_id;
ALTER TABLE aply.rsch_design RENAME COLUMN created_at TO reg_dt;
ALTER TABLE aply.rsch_design RENAME COLUMN updated_at TO mdfcn_dt;
ALTER TABLE com.agt RENAME COLUMN agent_id TO agt_sn;
ALTER TABLE com.agt RENAME COLUMN org_id TO inst_sn;
ALTER TABLE com.agt RENAME COLUMN agent_cd TO agt_cd;
ALTER TABLE com.agt RENAME COLUMN api_key_hash TO cert_hash_no;
ALTER TABLE com.agt RENAME COLUMN agent_version_txt TO agt_ver_nm;
ALTER TABLE com.agt RENAME COLUMN catalog_id TO ctlg_sn;
ALTER TABLE com.agt RENAME COLUMN last_heartbeat_at TO last_lnkg_idnty_dt;
ALTER TABLE com.agt RENAME COLUMN status_cd TO stts_cd;
ALTER TABLE com.agt RENAME COLUMN created_at TO reg_dt;
ALTER TABLE com.chg_hstry RENAME COLUMN audit_id TO chg_hstry_sn;
ALTER TABLE com.chg_hstry RENAME COLUMN entity_nm TO trgt_tbl_nm;
ALTER TABLE com.chg_hstry RENAME COLUMN entity_id TO trgt_sn;
ALTER TABLE com.chg_hstry RENAME COLUMN field_nm TO artcl_nm;
ALTER TABLE com.chg_hstry RENAME COLUMN action_cd TO chg_se_cd;
ALTER TABLE com.chg_hstry RENAME COLUMN before_json TO chg_bfr_cn;
ALTER TABLE com.chg_hstry RENAME COLUMN after_json TO chg_aftr_cn;
ALTER TABLE com.chg_hstry RENAME COLUMN reason_txt TO chg_rsn_cn;
ALTER TABLE com.chg_hstry RENAME COLUMN feedback_id TO mdfcn_dmnd_sn;
ALTER TABLE com.chg_hstry RENAME COLUMN changed_by TO chnrg_id;
ALTER TABLE com.chg_hstry RENAME COLUMN changed_at TO chg_dt;
ALTER TABLE com.cd_group RENAME COLUMN code_set_id TO cd_group_sn;
ALTER TABLE com.cd_group RENAME COLUMN set_cd TO cd_group_cd;
ALTER TABLE com.cd_group RENAME COLUMN set_nm TO cd_group_nm;
ALTER TABLE com.cd_group RENAME COLUMN system_type_cd TO src_type_cd;
ALTER TABLE com.cd_group RENAME COLUMN system_nm TO src_nm;
ALTER TABLE com.cd_group RENAME COLUMN version_txt TO ver_nm;
ALTER TABLE com.cd_group RENAME COLUMN owner_org_id TO mng_inst_sn;
ALTER TABLE com.cd_group RENAME COLUMN source_txt TO src_cn;
ALTER TABLE com.cd_group RENAME COLUMN src_code_id TO orgtxt_cd_id;
ALTER TABLE com.cd RENAME COLUMN code_value_id TO cd_sn;
ALTER TABLE com.cd RENAME COLUMN code_set_id TO cd_group_sn;
ALTER TABLE com.cd RENAME COLUMN code TO cd;
ALTER TABLE com.cd RENAME COLUMN code_nm TO cd_nm;
ALTER TABLE com.cd RENAME COLUMN display_nm TO indct_nm;
ALTER TABLE com.cd RENAME COLUMN parent_code_value_id TO up_cd_sn;
ALTER TABLE com.cd RENAME COLUMN match_terms TO jgmt_word_list;
ALTER TABLE com.cd RENAME COLUMN synonyms TO synm_list;
ALTER TABLE com.cd RENAME COLUMN domain_cd TO dmn_cd;
ALTER TABLE com.cd RENAME COLUMN unit_txt TO unit_nm;
ALTER TABLE com.cd RENAME COLUMN col_patterns TO col_ptrn_list;
ALTER TABLE com.cd RENAME COLUMN is_group TO bndl_yn;
ALTER TABLE com.cd RENAME COLUMN sort_no TO sort_seq;
ALTER TABLE com.cd RENAME COLUMN is_active TO use_yn;
ALTER TABLE com.evt_log RENAME COLUMN event_id TO evt_sn;
ALTER TABLE com.evt_log RENAME COLUMN event_type_cd TO evt_se_cd;
ALTER TABLE com.evt_log RENAME COLUMN event_cd TO evt_cd;
ALTER TABLE com.evt_log RENAME COLUMN target_txt TO trgt_cn;
ALTER TABLE com.evt_log RENAME COLUMN query_txt TO srwrd_cn;
ALTER TABLE com.evt_log RENAME COLUMN actor_cd TO vstr_se_cd;
ALTER TABLE com.evt_log RENAME COLUMN status_cd TO stts_cd;
ALTER TABLE com.evt_log RENAME COLUMN record_cnt TO nocs;
ALTER TABLE com.evt_log RENAME COLUMN bytes TO trsm_cpct;
ALTER TABLE com.evt_log RENAME COLUMN message_txt TO msg_cn;
ALTER TABLE com.evt_log RENAME COLUMN occurred_at TO ocrn_dt;
ALTER TABLE com.inst_nm_list RENAME COLUMN org_name_id TO inst_nm_sn;
ALTER TABLE com.inst_nm_list RENAME COLUMN org_id TO inst_sn;
ALTER TABLE com.inst_nm_list RENAME COLUMN org_nm TO inst_nm;
ALTER TABLE com.inst_nm_list RENAME COLUMN name_type_cd TO nm_type_cd;
ALTER TABLE com.inst_nm_list RENAME COLUMN valid_from_dt TO use_bgng_ymd;
ALTER TABLE com.inst_nm_list RENAME COLUMN valid_to_dt TO use_end_ymd;
ALTER TABLE com.inst_nm_list RENAME COLUMN is_search TO srch_use_yn;
ALTER TABLE com.ofcl_inst_list RENAME COLUMN registry_id TO ofcl_inst_sn;
ALTER TABLE com.ofcl_inst_list RENAME COLUMN src_key TO src_idntf_no;
ALTER TABLE com.ofcl_inst_list RENAME COLUMN official_nm TO ofcl_nm;
ALTER TABLE com.ofcl_inst_list RENAME COLUMN full_nm TO whol_nm;
ALTER TABLE com.ofcl_inst_list RENAME COLUMN parent_nm TO up_inst_nm;
ALTER TABLE com.ofcl_inst_list RENAME COLUMN region_nm TO rgn_nm;
ALTER TABLE com.ofcl_inst_list RENAME COLUMN kind_nm TO knd_nm;
ALTER TABLE com.ofcl_inst_list RENAME COLUMN open_dt TO crt_ymd;
ALTER TABLE com.ofcl_inst_list RENAME COLUMN close_dt TO abl_ymd;
ALTER TABLE com.ofcl_inst_list RENAME COLUMN prev_src_key TO bfr_src_idntf_no;
ALTER TABLE com.ofcl_inst_list RENAME COLUMN basis_url TO bss_url_addr;
ALTER TABLE com.ofcl_inst_list RENAME COLUMN basis_file_nm TO crtr_file_nm;
ALTER TABLE com.ofcl_inst_list RENAME COLUMN is_current TO now_yn;
ALTER TABLE com.ofcl_inst_list RENAME COLUMN first_seen_dt TO frst_idnty_ymd;
ALTER TABLE com.ofcl_inst_list RENAME COLUMN last_seen_dt TO last_idnty_ymd;
ALTER TABLE com.ofcl_inst_list RENAME COLUMN updated_at TO mdfcn_dt;
ALTER TABLE com.inst RENAME COLUMN org_cd TO inst_cd;
ALTER TABLE com.inst RENAME COLUMN org_id TO inst_sn;
ALTER TABLE com.inst RENAME COLUMN org_nm TO inst_nm;
ALTER TABLE com.inst RENAME COLUMN org_type_cd TO inst_type_cd;
ALTER TABLE com.inst RENAME COLUMN parent_org_id TO up_inst_sn;
ALTER TABLE com.inst RENAME COLUMN found_type_cd TO fndn_se_cd;
ALTER TABLE com.inst RENAME COLUMN is_active TO use_yn;
ALTER TABLE com.inst RENAME COLUMN successor_org_id TO scsn_inst_sn;
ALTER TABLE com.inst RENAME COLUMN official_src_cd TO ofcl_src_cd;
ALTER TABLE com.inst RENAME COLUMN official_src_key TO ofcl_src_idntf_no;
ALTER TABLE com.inst RENAME COLUMN basis_url TO bss_url_addr;
ALTER TABLE com.inst RENAME COLUMN basis_file_nm TO crtr_file_nm;
ALTER TABLE com.inst RENAME COLUMN confirmed_by TO idfr_id;
ALTER TABLE com.inst RENAME COLUMN confirmed_dt TO idnty_ymd;
ALTER TABLE com.inst RENAME COLUMN biz_reg_no TO brno;
ALTER TABLE com.inst RENAME COLUMN ndi_token TO link_cert_no;
ALTER TABLE com.inst RENAME COLUMN region_nm TO rgn_nm;
ALTER TABLE com.inst RENAME COLUMN link_method_cd TO link_mth_cd;
ALTER TABLE com.inst RENAME COLUMN homepage_url TO hmpg_url_addr;
ALTER TABLE com.inst RENAME COLUMN created_at TO reg_dt;
ALTER TABLE com.inst RENAME COLUMN created_by TO rgtr_id;
ALTER TABLE com.inst RENAME COLUMN updated_at TO mdfcn_dt;
ALTER TABLE com.inst RENAME COLUMN updated_by TO mdfr_id;
ALTER TABLE mtdt.atrb RENAME COLUMN attribute_id TO atrb_sn;
ALTER TABLE mtdt.atrb RENAME COLUMN attr_cd TO atrb_cd;
ALTER TABLE mtdt.atrb RENAME COLUMN namespace_cd TO src_se_cd;
ALTER TABLE mtdt.atrb RENAME COLUMN class_cd TO cls_cd;
ALTER TABLE mtdt.atrb RENAME COLUMN rdf_property TO rdf_atrb_nm;
ALTER TABLE mtdt.atrb RENAME COLUMN en_nm TO eng_nm;
ALTER TABLE mtdt.atrb RENAME COLUMN label_ko TO korn_nm;
ALTER TABLE mtdt.atrb RENAME COLUMN definition_txt TO dfn_cn;
ALTER TABLE mtdt.atrb RENAME COLUMN meta_level_cd TO mtdt_level_cd;
ALTER TABLE mtdt.atrb RENAME COLUMN value_type_cd TO vl_type_cd;
ALTER TABLE mtdt.atrb RENAME COLUMN is_repeatable TO rept_prm_yn;
ALTER TABLE mtdt.atrb RENAME COLUMN code_set_id TO cd_group_sn;
ALTER TABLE mtdt.atrb RENAME COLUMN store_target_cd TO strg_pstn_cd;
ALTER TABLE mtdt.atrb RENAME COLUMN store_column_txt TO strg_col_nm;
ALTER TABLE mtdt.atrb RENAME COLUMN common_note_txt TO com_rmrk_cn;
ALTER TABLE mtdt.ctlg RENAME COLUMN catalog_id TO ctlg_sn;
ALTER TABLE mtdt.ctlg RENAME COLUMN catalog_cd TO ctlg_cd;
ALTER TABLE mtdt.ctlg RENAME COLUMN parent_catalog_id TO up_ctlg_sn;
ALTER TABLE mtdt.ctlg RENAME COLUMN title TO ttl;
ALTER TABLE mtdt.ctlg RENAME COLUMN description_txt TO expln_cn;
ALTER TABLE mtdt.ctlg RENAME COLUMN publisher_org_id TO pblcn_inst_sn;
ALTER TABLE mtdt.ctlg RENAME COLUMN channel_cd TO cnter_cd;
ALTER TABLE mtdt.ctlg RENAME COLUMN homepage_url TO hmpg_url_addr;
ALTER TABLE mtdt.ctlg RENAME COLUMN license_txt TO lcn_nm;
ALTER TABLE mtdt.ctlg RENAME COLUMN language_cd TO lang_cd;
ALTER TABLE mtdt.ctlg RENAME COLUMN spatial_txt TO rgn_scp_nm;
ALTER TABLE mtdt.ctlg RENAME COLUMN theme_code_set_id TO tpc_cd_group_sn;
ALTER TABLE mtdt.ctlg RENAME COLUMN created_at TO reg_dt;
ALTER TABLE mtdt.ctlg RENAME COLUMN updated_at TO mdfcn_dt;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN element_id TO artcl_sn;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN table_id TO datst_tbl_sn;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN element_no TO artcl_seq;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN column_nm TO col_nm;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN column_ko_nm TO col_korn_nm;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN description_txt TO expln_cn;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN data_type_txt TO data_frm_nm;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN sample_value TO exm_cn;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN is_provided TO pvsn_yn;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN code_set_id TO cd_group_sn;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN code_link_cd TO cd_lnkg_mthd_cd;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN std_code_value_id TO std_cd_sn;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN unit_txt TO unit_nm;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN null_ratio TO omsn_rt;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN distinct_cnt TO unq_vl_cnt;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN min_value TO min_cn;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN max_value TO max_cn;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN top_values TO freq_vl_cn;
ALTER TABLE mtdt.datst_artcl RENAME COLUMN profiled_at TO dgns_dt;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN table_id TO datst_tbl_sn;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN dataset_version_id TO datst_ver_sn;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN offering_id TO pvsn_sn;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN table_no TO tbl_seq;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN table_nm TO tbl_eng_nm;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN table_ko_nm TO tbl_korn_nm;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN detail_level_cd TO dtl_level_cd;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN is_combined TO cmbn_pvsn_yn;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN is_solo TO sngl_pvsn_yn;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN start_yr TO bgng_yr;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN min_dt TO min_ymd;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN max_dt TO max_ymd;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN patient_cnt TO ptn_cnt;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN column_cnt TO col_cnt;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN base_date_col TO crtr_ymd_col_nm;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN description_txt TO expln_cn;
ALTER TABLE mtdt.datst_tbl RENAME COLUMN source_doc_id TO sou_doc_sn;
ALTER TABLE mtdt.datst RENAME COLUMN dataset_id TO datst_sn;
ALTER TABLE mtdt.datst RENAME COLUMN dataset_cd TO datst_cd;
ALTER TABLE mtdt.datst RENAME COLUMN parent_dataset_id TO up_datst_sn;
ALTER TABLE mtdt.datst RENAME COLUMN dataset_kind_cd TO datst_knd_cd;
ALTER TABLE mtdt.datst RENAME COLUMN category_cd TO datst_se_cd;
ALTER TABLE mtdt.datst RENAME COLUMN dataset_type_cd TO datst_type_cd;
ALTER TABLE mtdt.datst RENAME COLUMN lifecycle_cd TO oper_stts_cd;
ALTER TABLE mtdt.datst RENAME COLUMN current_version_id TO now_ver_sn;
ALTER TABLE mtdt.datst RENAME COLUMN lv3_source_ref TO sou_lnkg_nm;
ALTER TABLE mtdt.datst RENAME COLUMN created_at TO reg_dt;
ALTER TABLE mtdt.datst RENAME COLUMN created_by TO rgtr_id;
ALTER TABLE mtdt.datst_jgmt RENAME COLUMN match_id TO jgmt_sn;
ALTER TABLE mtdt.datst_jgmt RENAME COLUMN offering_id TO pvsn_sn;
ALTER TABLE mtdt.datst_jgmt RENAME COLUMN target_dataset_id TO trgt_datst_sn;
ALTER TABLE mtdt.datst_jgmt RENAME COLUMN match_type_cd TO jgmt_type_cd;
ALTER TABLE mtdt.datst_jgmt RENAME COLUMN status_cd TO stts_cd;
ALTER TABLE mtdt.datst_jgmt RENAME COLUMN basis_txt TO bss_cn;
ALTER TABLE mtdt.datst_jgmt RENAME COLUMN decided_by TO jdg_id;
ALTER TABLE mtdt.datst_jgmt RENAME COLUMN decided_at TO jgmt_dt;
ALTER TABLE mtdt.datst_ver RENAME COLUMN dataset_version_id TO datst_ver_sn;
ALTER TABLE mtdt.datst_ver RENAME COLUMN dataset_id TO datst_sn;
ALTER TABLE mtdt.datst_ver RENAME COLUMN version_no TO ver_seq;
ALTER TABLE mtdt.datst_ver RENAME COLUMN profile_id TO std_ver_sn;
ALTER TABLE mtdt.datst_ver RENAME COLUMN batch_id TO load_sn;
ALTER TABLE mtdt.datst_ver RENAME COLUMN provider_org_id TO pvsn_inst_sn;
ALTER TABLE mtdt.datst_ver RENAME COLUMN status_cd TO stts_cd;
ALTER TABLE mtdt.datst_ver RENAME COLUMN reject_reason_txt TO rjct_rsn_cn;
ALTER TABLE mtdt.datst_ver RENAME COLUMN sensitive_check TO prvc_insp_cn;
ALTER TABLE mtdt.datst_ver RENAME COLUMN valid_from_at TO aplcn_bgng_dt;
ALTER TABLE mtdt.datst_ver RENAME COLUMN valid_to_at TO aplcn_end_dt;
ALTER TABLE mtdt.datst_ver RENAME COLUMN change_txt TO chg_cn;
ALTER TABLE mtdt.datst_ver RENAME COLUMN created_at TO reg_dt;
ALTER TABLE mtdt.datst_ver RENAME COLUMN created_by TO rgtr_id;
ALTER TABLE mtdt.datst_ver RENAME COLUMN updated_at TO mdfcn_dt;
ALTER TABLE mtdt.datst_ver RENAME COLUMN updated_by TO mdfr_id;
ALTER TABLE mtdt.mdfcn_dmnd RENAME COLUMN feedback_id TO mdfcn_dmnd_sn;
ALTER TABLE mtdt.mdfcn_dmnd RENAME COLUMN offering_id TO pvsn_sn;
ALTER TABLE mtdt.mdfcn_dmnd RENAME COLUMN scope_txt TO scp_cn;
ALTER TABLE mtdt.mdfcn_dmnd RENAME COLUMN content_txt TO dmnd_cn;
ALTER TABLE mtdt.mdfcn_dmnd RENAME COLUMN status_cd TO stts_cd;
ALTER TABLE mtdt.mdfcn_dmnd RENAME COLUMN handled_txt TO prcs_cn;
ALTER TABLE mtdt.mdfcn_dmnd RENAME COLUMN created_at TO reg_dt;
ALTER TABLE mtdt.mdfcn_dmnd RENAME COLUMN handled_at TO prcs_dt;
ALTER TABLE mtdt.mdfcn_dmnd RENAME COLUMN handled_by TO prcr_id;
ALTER TABLE mtdt.dtbk RENAME COLUMN guide_cd TO dtbk_cd;
ALTER TABLE mtdt.dtbk RENAME COLUMN seq_txt TO toc_no;
ALTER TABLE mtdt.dtbk RENAME COLUMN category_nm TO clsf_nm;
ALTER TABLE mtdt.dtbk RENAME COLUMN org_id TO inst_sn;
ALTER TABLE mtdt.dtbk RENAME COLUMN program_nm TO biz_nm;
ALTER TABLE mtdt.dtbk RENAME COLUMN title TO ttl;
ALTER TABLE mtdt.dtbk RENAME COLUMN difficulty_cd TO dfclt_cd;
ALTER TABLE mtdt.dtbk RENAME COLUMN intro_txt TO otln_cn;
ALTER TABLE mtdt.dtbk RENAME COLUMN scope_txt TO scp_cn;
ALTER TABLE mtdt.dtbk RENAME COLUMN format_txt TO data_shp_cn;
ALTER TABLE mtdt.dtbk RENAME COLUMN access_txt TO data_acqs_cn;
ALTER TABLE mtdt.dtbk RENAME COLUMN linkage_txt TO data_cmbn_cn;
ALTER TABLE mtdt.dtbk RENAME COLUMN structure_txt TO data_cpst_cn;
ALTER TABLE mtdt.dtbk RENAME COLUMN studies_txt TO rsch_case_cn;
ALTER TABLE mtdt.dtbk RENAME COLUMN memo_txt TO memo_cn;
ALTER TABLE mtdt.dtbk RENAME COLUMN updated_at TO mdfcn_dt;
ALTER TABLE mtdt.load_bndl RENAME COLUMN batch_id TO load_sn;
ALTER TABLE mtdt.load_bndl RENAME COLUMN batch_nm TO load_nm;
ALTER TABLE mtdt.load_bndl RENAME COLUMN upload_type_cd TO load_type_cd;
ALTER TABLE mtdt.load_bndl RENAME COLUMN source_type_cd TO sou_shp_cd;
ALTER TABLE mtdt.load_bndl RENAME COLUMN source_row_cnt TO sou_row_cnt;
ALTER TABLE mtdt.load_bndl RENAME COLUMN loaded_cnt TO load_row_cnt;
ALTER TABLE mtdt.load_bndl RENAME COLUMN held_cnt TO hldof_row_cnt;
ALTER TABLE mtdt.load_bndl RENAME COLUMN status_cd TO stts_cd;
ALTER TABLE mtdt.load_bndl RENAME COLUMN applied_at TO rflt_dt;
ALTER TABLE mtdt.load_bndl RENAME COLUMN created_at TO reg_dt;
ALTER TABLE mtdt.load_bndl RENAME COLUMN created_by TO rgtr_id;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN value_id TO vl_sn;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN dataset_version_id TO datst_ver_sn;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN attribute_id TO atrb_sn;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN offering_id TO pvsn_sn;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN value_no TO vl_seq;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN value_txt TO vl_cn;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN value_num TO vl_cnt;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN value_dt TO vl_ymd;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN value_end_dt TO vl_end_ymd;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN value_uri TO vl_url_addr;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN code_value_id TO cd_sn;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN org_id TO inst_sn;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN raw_value TO orgtxt_cn;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN origin_cd TO vl_src_cd;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN fill_status_cd TO stsf_stts_cd;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN is_preferred TO rprs_yn;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN review_cd TO rvw_stts_cd;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN note_txt TO rmrk_cn;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN evidence_doc_id TO bss_doc_sn;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN evidence_loc_txt TO bss_pstn_cn;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN evidence_quote_txt TO bss_orgtxt_cn;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN created_at TO reg_dt;
ALTER TABLE mtdt.mtdt_vl RENAME COLUMN created_by TO rgtr_id;
ALTER TABLE mtdt.pvsn RENAME COLUMN offering_id TO pvsn_sn;
ALTER TABLE mtdt.pvsn RENAME COLUMN offering_cd TO pvsn_cd;
ALTER TABLE mtdt.pvsn RENAME COLUMN dataset_id TO datst_sn;
ALTER TABLE mtdt.pvsn RENAME COLUMN catalog_id TO ctlg_sn;
ALTER TABLE mtdt.pvsn RENAME COLUMN provider_type_cd TO pvsn_type_cd;
ALTER TABLE mtdt.pvsn RENAME COLUMN access_type_cd TO aply_mth_cd;
ALTER TABLE mtdt.pvsn RENAME COLUMN access_url TO acs_url_addr;
ALTER TABLE mtdt.pvsn RENAME COLUMN apply_channel_nm TO aply_cnter_nm;
ALTER TABLE mtdt.pvsn RENAME COLUMN apply_txt TO aply_prcdr_cn;
ALTER TABLE mtdt.pvsn RENAME COLUMN difficulty_cd TO dfclt_cd;
ALTER TABLE mtdt.pvsn RENAME COLUMN irb_txt TO dlbr_cn;
ALTER TABLE mtdt.pvsn RENAME COLUMN cost_txt TO cst_cn;
ALTER TABLE mtdt.pvsn RENAME COLUMN restriction_txt TO lmt_cn;
ALTER TABLE mtdt.pvsn RENAME COLUMN guide_cd TO dtbk_cd;
ALTER TABLE mtdt.pvsn RENAME COLUMN status_cd TO stts_cd;
ALTER TABLE mtdt.pvsn RENAME COLUMN hold_reason_txt TO hldof_rsn_cn;
ALTER TABLE mtdt.pvsn RENAME COLUMN created_at TO reg_dt;
ALTER TABLE mtdt.pvsn RENAME COLUMN created_by TO rgtr_id;
ALTER TABLE mtdt.pvsn RENAME COLUMN updated_at TO mdfcn_dt;
ALTER TABLE mtdt.pvsn RENAME COLUMN updated_by TO mdfr_id;
ALTER TABLE mtdt.std_ver RENAME COLUMN profile_id TO std_ver_sn;
ALTER TABLE mtdt.std_ver RENAME COLUMN profile_nm TO std_nm;
ALTER TABLE mtdt.std_ver RENAME COLUMN version_txt TO ver_nm;
ALTER TABLE mtdt.std_ver RENAME COLUMN released_dt TO pblcn_ymd;
ALTER TABLE mtdt.std_ver RENAME COLUMN status_cd TO stts_cd;
ALTER TABLE mtdt.std_ver RENAME COLUMN change_txt TO chg_cn;
ALTER TABLE mtdt.std_ver RENAME COLUMN owner_org_id TO mng_inst_sn;
ALTER TABLE mtdt.std_ver RENAME COLUMN source_url TO orgtxt_url_addr;
ALTER TABLE mtdt.std_ver_atrb RENAME COLUMN profile_id TO std_ver_sn;
ALTER TABLE mtdt.std_ver_atrb RENAME COLUMN attribute_id TO atrb_sn;
ALTER TABLE mtdt.std_ver_atrb RENAME COLUMN requirement_cd TO rqt_level_cd;
ALTER TABLE mtdt.std_ver_atrb RENAME COLUMN display_no TO indct_seq;
ALTER TABLE mtdt.std_ver_atrb RENAME COLUMN is_active TO use_yn;
ALTER TABLE mtdt.qlty_dgns_rslt RENAME COLUMN quality_id TO qlty_dgns_sn;
ALTER TABLE mtdt.qlty_dgns_rslt RENAME COLUMN dataset_version_id TO datst_ver_sn;
ALTER TABLE mtdt.qlty_dgns_rslt RENAME COLUMN table_id TO datst_tbl_sn;
ALTER TABLE mtdt.qlty_dgns_rslt RENAME COLUMN element_id TO artcl_sn;
ALTER TABLE mtdt.qlty_dgns_rslt RENAME COLUMN rule_cd TO dgns_rul_cd;
ALTER TABLE mtdt.qlty_dgns_rslt RENAME COLUMN checked_cnt TO insp_nocs;
ALTER TABLE mtdt.qlty_dgns_rslt RENAME COLUMN error_cnt TO err_nocs;
ALTER TABLE mtdt.qlty_dgns_rslt RENAME COLUMN error_ratio TO err_rt;
ALTER TABLE mtdt.qlty_dgns_rslt RENAME COLUMN run_at TO excn_dt;
ALTER TABLE mtdt.sou_doc RENAME COLUMN source_doc_id TO sou_doc_sn;
ALTER TABLE mtdt.sou_doc RENAME COLUMN batch_id TO load_sn;
ALTER TABLE mtdt.sou_doc RENAME COLUMN org_id TO inst_sn;
ALTER TABLE mtdt.sou_doc RENAME COLUMN file_path TO file_path_nm;
ALTER TABLE mtdt.sou_doc RENAME COLUMN file_checksum TO file_hash_no;
ALTER TABLE mtdt.sou_doc RENAME COLUMN doc_format_cd TO doc_frm_cd;
ALTER TABLE mtdt.sou_doc RENAME COLUMN doc_kind_cd TO doc_knd_cd;
ALTER TABLE mtdt.sou_doc RENAME COLUMN use_cd TO utlz_se_cd;
ALTER TABLE rsch.datst_ltrt RENAME COLUMN dataset_id TO datst_sn;
ALTER TABLE rsch.datst_ltrt RENAME COLUMN document_id TO ltrt_sn;
ALTER TABLE rsch.datst_ltrt RENAME COLUMN query_id TO srch_cnd_sn;
ALTER TABLE rsch.datst_ltrt RENAME COLUMN link_level_cd TO lnkg_level_cd;
ALTER TABLE rsch.datst_ltrt RENAME COLUMN offering_id TO pvsn_sn;
ALTER TABLE rsch.datst_ltrt RENAME COLUMN verdict_cd TO jgmt_cd;
ALTER TABLE rsch.datst_ltrt RENAME COLUMN judged_by_cd TO jgmt_mnbd_cd;
ALTER TABLE rsch.datst_ltrt RENAME COLUMN judge_reason_txt TO jgmt_rsn_cn;
ALTER TABLE rsch.datst_ltrt RENAME COLUMN evidence_txt TO bss_cn;
ALTER TABLE rsch.datst_ltrt RENAME COLUMN judge_model_nm TO jgmt_mdl_nm;
ALTER TABLE rsch.datst_ltrt RENAME COLUMN judged_at TO jgmt_dt;
ALTER TABLE rsch.datst_ltrt RENAME COLUMN approval_cd TO aprv_cd;
ALTER TABLE rsch.datst_ltrt RENAME COLUMN approved_by TO autzr_id;
ALTER TABLE rsch.datst_ltrt RENAME COLUMN approved_at TO aprv_dt;
ALTER TABLE rsch.datst_ltrt RENAME COLUMN memo_txt TO memo_cn;
ALTER TABLE rsch.datst_ltrt RENAME COLUMN found_at TO lnkg_dt;
ALTER TABLE rsch.ltrt RENAME COLUMN document_id TO ltrt_sn;
ALTER TABLE rsch.ltrt RENAME COLUMN source_cd TO src_cd;
ALTER TABLE rsch.ltrt RENAME COLUMN source_key TO src_idntf_no;
ALTER TABLE rsch.ltrt RENAME COLUMN title TO ttl;
ALTER TABLE rsch.ltrt RENAME COLUMN abstract_txt TO abst_cn;
ALTER TABLE rsch.ltrt RENAME COLUMN venue_nm TO ispl_nm;
ALTER TABLE rsch.ltrt RENAME COLUMN pub_yr TO pblcn_yr;
ALTER TABLE rsch.ltrt RENAME COLUMN pub_dt TO pblcn_ymd;
ALTER TABLE rsch.ltrt RENAME COLUMN doi TO doi_no;
ALTER TABLE rsch.ltrt RENAME COLUMN url TO url_addr;
ALTER TABLE rsch.ltrt RENAME COLUMN keywords TO kywd_list;
ALTER TABLE rsch.ltrt RENAME COLUMN pub_types TO pblsg_type_list;
ALTER TABLE rsch.ltrt RENAME COLUMN is_retracted TO rcntt_yn;
ALTER TABLE rsch.ltrt RENAME COLUMN author_cnt TO aut_cnt;
ALTER TABLE rsch.ltrt RENAME COLUMN embedding TO embd_vctr;
ALTER TABLE rsch.ltrt RENAME COLUMN embed_model_nm TO embd_mdl_nm;
ALTER TABLE rsch.ltrt RENAME COLUMN alt_keys TO etc_src_idntf_no_list;
ALTER TABLE rsch.ltrt RENAME COLUMN collected_at TO clct_dt;
ALTER TABLE rsch.ltrt RENAME COLUMN title_en TO eng_ttl;
ALTER TABLE rsch.ltrt RENAME COLUMN oneline_ko TO smry_cn;
ALTER TABLE rsch.ltrt RENAME COLUMN oneline_model_nm TO smry_mdl_nm;
ALTER TABLE rsch.ltrt RENAME COLUMN oneline_at TO smry_dt;
ALTER TABLE rsch.ltrt_aut RENAME COLUMN document_id TO ltrt_sn;
ALTER TABLE rsch.ltrt_aut RENAME COLUMN author_no TO aut_seq;
ALTER TABLE rsch.ltrt_aut RENAME COLUMN full_nm TO whol_nm;
ALTER TABLE rsch.ltrt_aut RENAME COLUMN short_nm TO aut_abbr_nm;
ALTER TABLE rsch.ltrt_aut RENAME COLUMN orcid TO orcid_no;
ALTER TABLE rsch.ltrt_aut RENAME COLUMN affiliation_txt TO ogdp_cn;
ALTER TABLE rsch.ltrt_aut RENAME COLUMN org_id TO inst_sn;
ALTER TABLE rsch.ltrt_aut RENAME COLUMN org_nm TO inst_nm;
ALTER TABLE rsch.ltrt_aut RENAME COLUMN researcher_id TO rscr_sn;
ALTER TABLE rsch.rscr RENAME COLUMN researcher_id TO rscr_sn;
ALTER TABLE rsch.rscr RENAME COLUMN researcher_key TO rscr_idntf_no;
ALTER TABLE rsch.rscr RENAME COLUMN display_nm TO indct_nm;
ALTER TABLE rsch.rscr RENAME COLUMN orcid TO orcid_no;
ALTER TABLE rsch.rscr RENAME COLUMN main_org_nms TO main_inst_nm_list;
ALTER TABLE rsch.rscr RENAME COLUMN paper_cnt TO thss_cnt;
ALTER TABLE rsch.rscr RENAME COLUMN first_cnt TO praut_thss_cnt;
ALTER TABLE rsch.rscr RENAME COLUMN last_cnt TO craut_thss_cnt;
ALTER TABLE rsch.rscr RENAME COLUMN refreshed_at TO updt_dt;
ALTER TABLE rsch.rscr_rul RENAME COLUMN rule_id TO rul_sn;
ALTER TABLE rsch.rscr_rul RENAME COLUMN rule_kind_cd TO rul_se_cd;
ALTER TABLE rsch.rscr_rul RENAME COLUMN document_id TO ltrt_sn;
ALTER TABLE rsch.rscr_rul RENAME COLUMN full_nm TO whol_nm;
ALTER TABLE rsch.rscr_rul RENAME COLUMN researcher_tag TO rscr_tag_nm;
ALTER TABLE rsch.rscr_rul RENAME COLUMN reason_cd TO rsn_cd;
ALTER TABLE rsch.rscr_rul RENAME COLUMN target_keys TO trgt_rscr_idntf_no_list;
ALTER TABLE rsch.rscr_rul RENAME COLUMN decision_cd TO jgmt_cd;
ALTER TABLE rsch.rscr_rul RENAME COLUMN decided_by TO jdg_id;
ALTER TABLE rsch.rscr_rul RENAME COLUMN decided_dt TO jgmt_ymd;
ALTER TABLE rsch.rscr_rul RENAME COLUMN memo_txt TO memo_cn;
ALTER TABLE rsch.srch_cnd RENAME COLUMN query_id TO srch_cnd_sn;
ALTER TABLE rsch.srch_cnd RENAME COLUMN query_cd TO srch_cnd_cd;
ALTER TABLE rsch.srch_cnd RENAME COLUMN query_set_cd TO srch_cnd_bndl_cd;
ALTER TABLE rsch.srch_cnd RENAME COLUMN source_cd TO src_cd;
ALTER TABLE rsch.srch_cnd RENAME COLUMN author_cd TO wrt_mnbd_cd;
ALTER TABLE rsch.srch_cnd RENAME COLUMN dataset_ids TO datst_sn_list;
ALTER TABLE rsch.srch_cnd RENAME COLUMN query_txt TO srch_cnd_cn;
ALTER TABLE rsch.srch_cnd RENAME COLUMN spec_json TO rul_inpt_cn;
ALTER TABLE rsch.srch_cnd RENAME COLUMN build_log TO rul_jgmt_cn;
ALTER TABLE rsch.srch_cnd RENAME COLUMN alloc_rule_cd TO aprt_rul_cd;
ALTER TABLE rsch.srch_cnd RENAME COLUMN criteria_txt TO jgmt_crtr_cn;
ALTER TABLE rsch.srch_cnd RENAME COLUMN period_from_yr TO clct_bgng_yr;
ALTER TABLE rsch.srch_cnd RENAME COLUMN period_to_yr TO clct_end_yr;
ALTER TABLE rsch.srch_cnd RENAME COLUMN hit_cnt TO srch_nocs;
ALTER TABLE rsch.srch_cnd RENAME COLUMN run_at TO excn_dt;
ALTER TABLE rsch.srch_cnd RENAME COLUMN is_active TO use_yn;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN refresh_id TO updt_sn;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN scope_txt TO scp_cn;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN dataset_ids TO datst_sn_list;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN trigger_txt TO updt_rsn_cn;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN started_at TO bgng_dt;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN finished_at TO end_dt;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN status_cd TO stts_cd;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN doc_cnt TO srch_doc_cnt;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN pass_cnt TO pass_case_cnt;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN fail_cnt TO fail_case_cnt;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN fail_cases TO fail_case_cd_list;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN fail_txt TO fail_cn;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN is_forced TO frc_rflt_yn;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN requested_by TO rqstr_id;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN error_txt TO err_cn;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN resolved_txt TO prcs_cn;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN resolved_by TO prcr_id;
ALTER TABLE srch.srch_updt_hstry RENAME COLUMN resolved_at TO prcs_dt;
ALTER TABLE srch.srch_doc RENAME COLUMN offering_id TO pvsn_sn;
ALTER TABLE srch.srch_doc RENAME COLUMN dataset_id TO datst_sn;
ALTER TABLE srch.srch_doc RENAME COLUMN dataset_version_id TO datst_ver_sn;
ALTER TABLE srch.srch_doc RENAME COLUMN offering_cd TO pvsn_cd;
ALTER TABLE srch.srch_doc RENAME COLUMN title TO ttl;
ALTER TABLE srch.srch_doc RENAME COLUMN org_id TO inst_sn;
ALTER TABLE srch.srch_doc RENAME COLUMN org_nm TO inst_nm;
ALTER TABLE srch.srch_doc RENAME COLUMN provider_type_cd TO pvsn_type_cd;
ALTER TABLE srch.srch_doc RENAME COLUMN category_cd TO datst_se_cd;
ALTER TABLE srch.srch_doc RENAME COLUMN channel_cd TO cnter_cd;
ALTER TABLE srch.srch_doc RENAME COLUMN themes TO tpc_list;
ALTER TABLE srch.srch_doc RENAME COLUMN keywords TO kywd_list;
ALTER TABLE srch.srch_doc RENAME COLUMN description_txt TO expln_cn;
ALTER TABLE srch.srch_doc RENAME COLUMN item_info_txt TO artcl_info_cn;
ALTER TABLE srch.srch_doc RENAME COLUMN table_names_txt TO tbl_nm_cn;
ALTER TABLE srch.srch_doc RENAME COLUMN note_txt TO rmrk_cn;
ALTER TABLE srch.srch_doc RENAME COLUMN period_start_yr TO clct_bgng_yr;
ALTER TABLE srch.srch_doc RENAME COLUMN period_end_yr TO clct_end_yr;
ALTER TABLE srch.srch_doc RENAME COLUMN period_txt TO clct_prd_cn;
ALTER TABLE srch.srch_doc RENAME COLUMN period_yrs TO clct_yr_list;
ALTER TABLE srch.srch_doc RENAME COLUMN apply_channel_nm TO aply_cnter_nm;
ALTER TABLE srch.srch_doc RENAME COLUMN apply_txt TO aply_prcdr_cn;
ALTER TABLE srch.srch_doc RENAME COLUMN difficulty_cd TO dfclt_cd;
ALTER TABLE srch.srch_doc RENAME COLUMN irb_txt TO dlbr_cn;
ALTER TABLE srch.srch_doc RENAME COLUMN cost_txt TO cst_cn;
ALTER TABLE srch.srch_doc RENAME COLUMN table_cnt TO tbl_cnt;
ALTER TABLE srch.srch_doc RENAME COLUMN paper_cnt TO thss_cnt;
ALTER TABLE srch.srch_doc RENAME COLUMN patient_txt TO ptn_cnt_cn;
ALTER TABLE srch.srch_doc RENAME COLUMN updated_raw TO updt_orgtxt_cn;
ALTER TABLE srch.srch_doc RENAME COLUMN updated_norm TO updt_tmng_nm;
ALTER TABLE srch.srch_doc RENAME COLUMN update_cycle_txt TO updt_cycle_cn;
ALTER TABLE srch.srch_doc RENAME COLUMN search_level_cd TO srch_level_cd;
ALTER TABLE srch.srch_doc RENAME COLUMN same_data_cnt TO dpcn_pvsn_cnt;
ALTER TABLE srch.srch_doc RENAME COLUMN view_cnt TO inq_cnt;
ALTER TABLE srch.srch_doc RENAME COLUMN apply_cnt TO aply_cnt;
ALTER TABLE srch.srch_doc RENAME COLUMN person_cnt TO trpr_cnt;
ALTER TABLE srch.srch_doc RENAME COLUMN record_cnt TO nocs;
ALTER TABLE srch.srch_doc RENAME COLUMN lv2_txt TO artcl_nm_cn;
ALTER TABLE srch.srch_doc RENAME COLUMN embedding TO embd_vctr;
ALTER TABLE srch.srch_doc RENAME COLUMN embed_model_nm TO embd_mdl_nm;
ALTER TABLE srch.srch_doc RENAME COLUMN refreshed_at TO updt_dt;
ALTER TABLE srch.srch_wgvl RENAME COLUMN field_cd TO srch_artcl_cd;
ALTER TABLE srch.srch_wgvl RENAME COLUMN field_nm TO artcl_nm;
ALTER TABLE srch.srch_wgvl RENAME COLUMN weight_num TO wgvl_scr;
ALTER TABLE srch.srch_test_case RENAME COLUMN case_cd TO test_case_cd;
ALTER TABLE srch.srch_test_case RENAME COLUMN query_txt TO srwrd_cn;
ALTER TABLE srch.srch_test_case RENAME COLUMN filters TO fltr_cn;
ALTER TABLE srch.srch_test_case RENAME COLUMN expected_cnt TO expt_nocs;
ALTER TABLE srch.srch_test_case RENAME COLUMN expected_cds TO expt_pvsn_cd_list;
ALTER TABLE srch.srch_test_case RENAME COLUMN source_txt TO src_cn;
ALTER TABLE srch.srch_test_case RENAME COLUMN snapshot_cd TO crtr_data_cd;
ALTER TABLE srch.srch_test_case RENAME COLUMN agreed_dt TO acrd_ymd;
ALTER TABLE srch.srch_test_case RENAME COLUMN is_active TO use_yn;
ALTER TABLE srch.srch_test_case RENAME COLUMN is_blocking TO shtot_yn;
ALTER TABLE srch.srch_test_case RENAME COLUMN note_txt TO rmrk_cn;

-- 4) 타입 (도메인) ------------------------------------------------------------
ALTER TABLE ai.clot_log ALTER COLUMN prcs_nocs TYPE bigint;
ALTER TABLE ai.clot_log ALTER COLUMN scs_yn TYPE char(1) USING CASE WHEN scs_yn THEN 'Y' WHEN NOT scs_yn THEN 'N' END;
ALTER TABLE ai.clot_log ALTER COLUMN err_cn TYPE varchar(4000);
ALTER TABLE ai.clot_log ALTER COLUMN task_se_nm TYPE varchar(100);
ALTER TABLE ai.mdl_lnkg ALTER COLUMN mdl_nm TYPE varchar(100);
ALTER TABLE ai.mdl_lnkg ALTER COLUMN url_addr TYPE varchar(2000);
ALTER TABLE ai.mdl_lnkg ALTER COLUMN cert_vrbl_nm TYPE varchar(80);
ALTER TABLE ai.mdl_lnkg ALTER COLUMN rmrk_cn TYPE varchar(4000);
ALTER TABLE ai.mdl_lnkg ALTER COLUMN last_chck_scs_yn TYPE char(1) USING CASE WHEN last_chck_scs_yn THEN 'Y' WHEN NOT last_chck_scs_yn THEN 'N' END;
ALTER TABLE ai.mdl_lnkg ALTER COLUMN last_chck_rslt_cn TYPE varchar(4000);
ALTER TABLE ai.task_mdl ALTER COLUMN mdl_nm TYPE varchar(100);
ALTER TABLE ai.task_mdl ALTER COLUMN prps_cn TYPE varchar(4000);
ALTER TABLE ai.task_mdl ALTER COLUMN aplcn_scp_cn TYPE varchar(1000);
ALTER TABLE ai.task_mdl ALTER COLUMN expln_cn TYPE varchar(4000);
ALTER TABLE ai.lrn_data ALTER COLUMN prps_cn TYPE varchar(1000);
ALTER TABLE ai.lrn_data ALTER COLUMN src_cn TYPE varchar(4000);
ALTER TABLE ai.lrn_data ALTER COLUMN qlty_cn TYPE varchar(4000);
ALTER TABLE aply.utztn_aply ALTER COLUMN ogdp_cn TYPE varchar(1000);
ALTER TABLE aply.utztn_aply ALTER COLUMN ttl TYPE varchar(256);
ALTER TABLE aply.utztn_aply ALTER COLUMN prps_cn TYPE varchar(4000);
ALTER TABLE aply.aply_doc ALTER COLUMN now_yn DROP DEFAULT;
ALTER TABLE aply.aply_doc ALTER COLUMN now_yn TYPE char(1) USING CASE WHEN now_yn THEN 'Y' WHEN NOT now_yn THEN 'N' END;
ALTER TABLE aply.aply_doc ALTER COLUMN now_yn SET DEFAULT 'Y';
ALTER TABLE aply.aply_doc ALTER COLUMN memo_cn TYPE varchar(4000);
ALTER TABLE aply.aply_hstry ALTER COLUMN memo_cn TYPE varchar(4000);
ALTER TABLE aply.aply_hstry ALTER COLUMN chnrg_id TYPE varchar(20);
ALTER TABLE aply.cohrt_inq_cnvy ALTER COLUMN err_cn TYPE varchar(4000);
ALTER TABLE aply.cohrt_inq ALTER COLUMN orgtxt_cnd_cn TYPE varchar(4000);
ALTER TABLE aply.cohrt_inq ALTER COLUMN rqstr_id TYPE varchar(20);
ALTER TABLE aply.doc_mdfcn_hstry ALTER COLUMN sect_nm TYPE varchar(80);
ALTER TABLE aply.doc_mdfcn_hstry ALTER COLUMN ai_rcmdtn_cn TYPE varchar(4000);
ALTER TABLE aply.doc_mdfcn_hstry ALTER COLUMN last_cn TYPE varchar(4000);
ALTER TABLE aply.doc_mdfcn_hstry ALTER COLUMN mdfcn_rt TYPE numeric(12,9);
ALTER TABLE aply.doc_tmplt ALTER COLUMN tmplt_nm TYPE varchar(100);
ALTER TABLE aply.doc_tmplt ALTER COLUMN aplcn_trgt_cn TYPE varchar(1000);
ALTER TABLE aply.rsch_design ALTER COLUMN rsch_prps_cn TYPE varchar(4000);
ALTER TABLE aply.rsch_design ALTER COLUMN rgtr_id TYPE varchar(20);
ALTER TABLE com.agt ALTER COLUMN cert_hash_no TYPE varchar(100);
ALTER TABLE com.chg_hstry ALTER COLUMN trgt_tbl_nm TYPE varchar(300);
ALTER TABLE com.chg_hstry ALTER COLUMN artcl_nm TYPE varchar(100);
ALTER TABLE com.chg_hstry ALTER COLUMN chg_rsn_cn TYPE varchar(4000);
ALTER TABLE com.chg_hstry ALTER COLUMN chnrg_id TYPE varchar(20);
ALTER TABLE com.cd_group ALTER COLUMN cd_group_nm TYPE varchar(100);
ALTER TABLE com.cd_group ALTER COLUMN src_nm TYPE varchar(100);
ALTER TABLE com.cd_group ALTER COLUMN ver_nm TYPE varchar(80);
ALTER TABLE com.cd_group ALTER COLUMN src_cn TYPE varchar(4000);
ALTER TABLE com.cd_group ALTER COLUMN orgtxt_cd_id TYPE varchar(20);
ALTER TABLE com.cd ALTER COLUMN cd_nm TYPE varchar(100);
ALTER TABLE com.cd ALTER COLUMN indct_nm TYPE varchar(300);
ALTER TABLE com.cd ALTER COLUMN eng_nm TYPE varchar(100);
ALTER TABLE com.cd ALTER COLUMN unit_nm TYPE varchar(100);
ALTER TABLE com.cd ALTER COLUMN bndl_yn DROP DEFAULT;
ALTER TABLE com.cd ALTER COLUMN bndl_yn TYPE char(1) USING CASE WHEN bndl_yn THEN 'Y' WHEN NOT bndl_yn THEN 'N' END;
ALTER TABLE com.cd ALTER COLUMN bndl_yn SET DEFAULT 'N';
ALTER TABLE com.cd ALTER COLUMN sort_seq TYPE bigint;
ALTER TABLE com.cd ALTER COLUMN use_yn DROP DEFAULT;
ALTER TABLE com.cd ALTER COLUMN use_yn TYPE char(1) USING CASE WHEN use_yn THEN 'Y' WHEN NOT use_yn THEN 'N' END;
ALTER TABLE com.cd ALTER COLUMN use_yn SET DEFAULT 'Y';
ALTER TABLE com.evt_log ALTER COLUMN trgt_cn TYPE varchar(1000);
ALTER TABLE com.evt_log ALTER COLUMN srwrd_cn TYPE varchar(1000);
ALTER TABLE com.evt_log ALTER COLUMN msg_cn TYPE varchar(4000);
ALTER TABLE com.inst_nm_list ALTER COLUMN use_bgng_ymd TYPE char(8) USING to_char(use_bgng_ymd, 'YYYYMMDD');
ALTER TABLE com.inst_nm_list ALTER COLUMN use_end_ymd TYPE char(8) USING to_char(use_end_ymd, 'YYYYMMDD');
ALTER TABLE com.inst_nm_list ALTER COLUMN srch_use_yn DROP DEFAULT;
ALTER TABLE com.inst_nm_list ALTER COLUMN srch_use_yn TYPE char(1) USING CASE WHEN srch_use_yn THEN 'Y' WHEN NOT srch_use_yn THEN 'N' END;
ALTER TABLE com.inst_nm_list ALTER COLUMN srch_use_yn SET DEFAULT 'Y';
ALTER TABLE com.ofcl_inst_list ALTER COLUMN src_idntf_no TYPE varchar(100);
ALTER TABLE com.ofcl_inst_list ALTER COLUMN whol_nm TYPE varchar(1000);
ALTER TABLE com.ofcl_inst_list ALTER COLUMN up_inst_nm TYPE varchar(200);
ALTER TABLE com.ofcl_inst_list ALTER COLUMN rgn_nm TYPE varchar(200);
ALTER TABLE com.ofcl_inst_list ALTER COLUMN knd_nm TYPE varchar(80);
ALTER TABLE com.ofcl_inst_list ALTER COLUMN crt_ymd TYPE char(8) USING to_char(crt_ymd, 'YYYYMMDD');
ALTER TABLE com.ofcl_inst_list ALTER COLUMN abl_ymd TYPE char(8) USING to_char(abl_ymd, 'YYYYMMDD');
ALTER TABLE com.ofcl_inst_list ALTER COLUMN bfr_src_idntf_no TYPE varchar(100);
ALTER TABLE com.ofcl_inst_list ALTER COLUMN bss_url_addr TYPE varchar(2000);
ALTER TABLE com.ofcl_inst_list ALTER COLUMN now_yn DROP DEFAULT;
ALTER TABLE com.ofcl_inst_list ALTER COLUMN now_yn TYPE char(1) USING CASE WHEN now_yn THEN 'Y' WHEN NOT now_yn THEN 'N' END;
ALTER TABLE com.ofcl_inst_list ALTER COLUMN now_yn SET DEFAULT 'Y';
ALTER TABLE com.ofcl_inst_list ALTER COLUMN frst_idnty_ymd DROP DEFAULT;
ALTER TABLE com.ofcl_inst_list ALTER COLUMN frst_idnty_ymd TYPE char(8) USING to_char(frst_idnty_ymd, 'YYYYMMDD');
ALTER TABLE com.ofcl_inst_list ALTER COLUMN frst_idnty_ymd SET DEFAULT to_char(CURRENT_DATE, 'YYYYMMDD');
ALTER TABLE com.ofcl_inst_list ALTER COLUMN last_idnty_ymd DROP DEFAULT;
ALTER TABLE com.ofcl_inst_list ALTER COLUMN last_idnty_ymd TYPE char(8) USING to_char(last_idnty_ymd, 'YYYYMMDD');
ALTER TABLE com.ofcl_inst_list ALTER COLUMN last_idnty_ymd SET DEFAULT to_char(CURRENT_DATE, 'YYYYMMDD');
ALTER TABLE com.inst ALTER COLUMN inst_cd TYPE char(7);
ALTER TABLE com.inst ALTER COLUMN use_yn DROP DEFAULT;
ALTER TABLE com.inst ALTER COLUMN use_yn TYPE char(1) USING CASE WHEN use_yn THEN 'Y' WHEN NOT use_yn THEN 'N' END;
ALTER TABLE com.inst ALTER COLUMN use_yn SET DEFAULT 'Y';
ALTER TABLE com.inst ALTER COLUMN ofcl_src_idntf_no TYPE varchar(100);
ALTER TABLE com.inst ALTER COLUMN bss_url_addr TYPE varchar(2000);
ALTER TABLE com.inst ALTER COLUMN idfr_id TYPE varchar(20);
ALTER TABLE com.inst ALTER COLUMN idnty_ymd TYPE char(8) USING to_char(idnty_ymd, 'YYYYMMDD');
ALTER TABLE com.inst ALTER COLUMN brno TYPE char(10);
ALTER TABLE com.inst ALTER COLUMN link_cert_no TYPE varchar(100);
ALTER TABLE com.inst ALTER COLUMN rgn_nm TYPE varchar(200);
ALTER TABLE com.inst ALTER COLUMN hmpg_url_addr TYPE varchar(2000);
ALTER TABLE com.inst ALTER COLUMN rgtr_id TYPE varchar(20);
ALTER TABLE com.inst ALTER COLUMN mdfr_id TYPE varchar(20);
ALTER TABLE mtdt.atrb ALTER COLUMN rdf_atrb_nm TYPE varchar(200);
ALTER TABLE mtdt.atrb ALTER COLUMN korn_nm TYPE varchar(100);
ALTER TABLE mtdt.atrb ALTER COLUMN dfn_cn TYPE varchar(4000);
ALTER TABLE mtdt.atrb ALTER COLUMN rept_prm_yn DROP DEFAULT;
ALTER TABLE mtdt.atrb ALTER COLUMN rept_prm_yn TYPE char(1) USING CASE WHEN rept_prm_yn THEN 'Y' WHEN NOT rept_prm_yn THEN 'N' END;
ALTER TABLE mtdt.atrb ALTER COLUMN rept_prm_yn SET DEFAULT 'N';
ALTER TABLE mtdt.atrb ALTER COLUMN strg_col_nm TYPE varchar(200);
ALTER TABLE mtdt.atrb ALTER COLUMN com_rmrk_cn TYPE varchar(4000);
ALTER TABLE mtdt.ctlg ALTER COLUMN ttl TYPE varchar(256);
ALTER TABLE mtdt.ctlg ALTER COLUMN expln_cn TYPE varchar(4000);
ALTER TABLE mtdt.ctlg ALTER COLUMN hmpg_url_addr TYPE varchar(2000);
ALTER TABLE mtdt.ctlg ALTER COLUMN lcn_nm TYPE varchar(200);
ALTER TABLE mtdt.datst_artcl ALTER COLUMN artcl_seq TYPE bigint;
ALTER TABLE mtdt.datst_artcl ALTER COLUMN col_nm TYPE varchar(300);
ALTER TABLE mtdt.datst_artcl ALTER COLUMN expln_cn TYPE varchar(4000);
ALTER TABLE mtdt.datst_artcl ALTER COLUMN data_frm_nm TYPE varchar(80);
ALTER TABLE mtdt.datst_artcl ALTER COLUMN exm_cn TYPE varchar(4000);
ALTER TABLE mtdt.datst_artcl ALTER COLUMN pvsn_yn TYPE char(1) USING CASE WHEN pvsn_yn THEN 'Y' WHEN NOT pvsn_yn THEN 'N' END;
ALTER TABLE mtdt.datst_artcl ALTER COLUMN unit_nm TYPE varchar(100);
ALTER TABLE mtdt.datst_artcl ALTER COLUMN omsn_rt TYPE numeric(12,9);
ALTER TABLE mtdt.datst_artcl ALTER COLUMN min_cn TYPE varchar(1000);
ALTER TABLE mtdt.datst_artcl ALTER COLUMN max_cn TYPE varchar(1000);
ALTER TABLE mtdt.datst_tbl ALTER COLUMN cmbn_pvsn_yn TYPE char(1) USING CASE WHEN cmbn_pvsn_yn THEN 'Y' WHEN NOT cmbn_pvsn_yn THEN 'N' END;
ALTER TABLE mtdt.datst_tbl ALTER COLUMN sngl_pvsn_yn TYPE char(1) USING CASE WHEN sngl_pvsn_yn THEN 'Y' WHEN NOT sngl_pvsn_yn THEN 'N' END;
ALTER TABLE mtdt.datst_tbl ALTER COLUMN bgng_yr TYPE char(4) USING bgng_yr::text;
ALTER TABLE mtdt.datst_tbl ALTER COLUMN end_yr TYPE char(4) USING end_yr::text;
ALTER TABLE mtdt.datst_tbl ALTER COLUMN min_ymd TYPE char(8) USING to_char(min_ymd, 'YYYYMMDD');
ALTER TABLE mtdt.datst_tbl ALTER COLUMN max_ymd TYPE char(8) USING to_char(max_ymd, 'YYYYMMDD');
ALTER TABLE mtdt.datst_tbl ALTER COLUMN col_cnt TYPE bigint;
ALTER TABLE mtdt.datst_tbl ALTER COLUMN expln_cn TYPE varchar(4000);
ALTER TABLE mtdt.datst ALTER COLUMN rgtr_id TYPE varchar(20);
ALTER TABLE mtdt.datst_jgmt ALTER COLUMN bss_cn TYPE varchar(4000);
ALTER TABLE mtdt.datst_jgmt ALTER COLUMN jdg_id TYPE varchar(20);
ALTER TABLE mtdt.datst_ver ALTER COLUMN rjct_rsn_cn TYPE varchar(1000);
ALTER TABLE mtdt.datst_ver ALTER COLUMN chg_cn TYPE varchar(4000);
ALTER TABLE mtdt.datst_ver ALTER COLUMN rgtr_id TYPE varchar(20);
ALTER TABLE mtdt.datst_ver ALTER COLUMN mdfr_id TYPE varchar(20);
ALTER TABLE mtdt.mdfcn_dmnd ALTER COLUMN scp_cn TYPE varchar(1000);
ALTER TABLE mtdt.mdfcn_dmnd ALTER COLUMN dmnd_cn TYPE varchar(4000);
ALTER TABLE mtdt.mdfcn_dmnd ALTER COLUMN prcs_cn TYPE varchar(4000);
ALTER TABLE mtdt.mdfcn_dmnd ALTER COLUMN prcr_id TYPE varchar(20);
ALTER TABLE mtdt.dtbk ALTER COLUMN toc_no TYPE varchar(50);
ALTER TABLE mtdt.dtbk ALTER COLUMN clsf_nm TYPE varchar(100);
ALTER TABLE mtdt.dtbk ALTER COLUMN ttl TYPE varchar(256);
ALTER TABLE mtdt.dtbk ALTER COLUMN otln_cn TYPE varchar(4000);
ALTER TABLE mtdt.dtbk ALTER COLUMN scp_cn TYPE varchar(4000);
ALTER TABLE mtdt.dtbk ALTER COLUMN data_shp_cn TYPE varchar(4000);
ALTER TABLE mtdt.dtbk ALTER COLUMN data_acqs_cn TYPE varchar(4000);
ALTER TABLE mtdt.dtbk ALTER COLUMN data_cmbn_cn TYPE varchar(4000);
ALTER TABLE mtdt.dtbk ALTER COLUMN data_cpst_cn TYPE varchar(4000);
ALTER TABLE mtdt.dtbk ALTER COLUMN rsch_case_cn TYPE varchar(4000);
ALTER TABLE mtdt.dtbk ALTER COLUMN memo_cn TYPE varchar(4000);
ALTER TABLE mtdt.load_bndl ALTER COLUMN rgtr_id TYPE varchar(20);
ALTER TABLE mtdt.mtdt_vl ALTER COLUMN vl_cn TYPE varchar(4000);
ALTER TABLE mtdt.mtdt_vl ALTER COLUMN vl_ymd TYPE char(8) USING to_char(vl_ymd, 'YYYYMMDD');
ALTER TABLE mtdt.mtdt_vl ALTER COLUMN vl_end_ymd TYPE char(8) USING to_char(vl_end_ymd, 'YYYYMMDD');
ALTER TABLE mtdt.mtdt_vl ALTER COLUMN vl_url_addr TYPE varchar(2000);
ALTER TABLE mtdt.mtdt_vl ALTER COLUMN orgtxt_cn TYPE varchar(4000);
ALTER TABLE mtdt.mtdt_vl ALTER COLUMN rprs_yn DROP DEFAULT;
ALTER TABLE mtdt.mtdt_vl ALTER COLUMN rprs_yn TYPE char(1) USING CASE WHEN rprs_yn THEN 'Y' WHEN NOT rprs_yn THEN 'N' END;
ALTER TABLE mtdt.mtdt_vl ALTER COLUMN rprs_yn SET DEFAULT 'Y';
ALTER TABLE mtdt.mtdt_vl ALTER COLUMN rmrk_cn TYPE varchar(4000);
ALTER TABLE mtdt.mtdt_vl ALTER COLUMN bss_pstn_cn TYPE varchar(1000);
ALTER TABLE mtdt.mtdt_vl ALTER COLUMN bss_orgtxt_cn TYPE varchar(4000);
ALTER TABLE mtdt.mtdt_vl ALTER COLUMN rgtr_id TYPE varchar(20);
ALTER TABLE mtdt.pvsn ALTER COLUMN acs_url_addr TYPE varchar(2000);
ALTER TABLE mtdt.pvsn ALTER COLUMN aply_prcdr_cn TYPE varchar(4000);
ALTER TABLE mtdt.pvsn ALTER COLUMN dlbr_cn TYPE varchar(4000);
ALTER TABLE mtdt.pvsn ALTER COLUMN cst_cn TYPE varchar(1000);
ALTER TABLE mtdt.pvsn ALTER COLUMN lmt_cn TYPE varchar(4000);
ALTER TABLE mtdt.pvsn ALTER COLUMN hldof_rsn_cn TYPE varchar(4000);
ALTER TABLE mtdt.pvsn ALTER COLUMN rgtr_id TYPE varchar(20);
ALTER TABLE mtdt.pvsn ALTER COLUMN mdfr_id TYPE varchar(20);
ALTER TABLE mtdt.std_ver ALTER COLUMN pblcn_ymd TYPE char(8) USING to_char(pblcn_ymd, 'YYYYMMDD');
ALTER TABLE mtdt.std_ver ALTER COLUMN chg_cn TYPE varchar(4000);
ALTER TABLE mtdt.std_ver ALTER COLUMN orgtxt_url_addr TYPE varchar(2000);
ALTER TABLE mtdt.std_ver_atrb ALTER COLUMN indct_seq TYPE bigint;
ALTER TABLE mtdt.std_ver_atrb ALTER COLUMN use_yn DROP DEFAULT;
ALTER TABLE mtdt.std_ver_atrb ALTER COLUMN use_yn TYPE char(1) USING CASE WHEN use_yn THEN 'Y' WHEN NOT use_yn THEN 'N' END;
ALTER TABLE mtdt.std_ver_atrb ALTER COLUMN use_yn SET DEFAULT 'Y';
ALTER TABLE mtdt.qlty_dgns_rslt ALTER COLUMN err_rt TYPE numeric(12,9);
ALTER TABLE mtdt.sou_doc ALTER COLUMN file_nm TYPE varchar(300);
ALTER TABLE mtdt.sou_doc ALTER COLUMN file_path_nm TYPE varchar(300);
ALTER TABLE mtdt.sou_doc ALTER COLUMN doc_yr TYPE char(4) USING doc_yr::text;
ALTER TABLE rsch.datst_ltrt ALTER COLUMN jgmt_rsn_cn TYPE varchar(1000);
ALTER TABLE rsch.datst_ltrt ALTER COLUMN bss_cn TYPE varchar(4000);
ALTER TABLE rsch.datst_ltrt ALTER COLUMN autzr_id TYPE varchar(20);
ALTER TABLE rsch.datst_ltrt ALTER COLUMN memo_cn TYPE varchar(4000);
ALTER TABLE rsch.ltrt ALTER COLUMN ttl TYPE varchar(1000);
ALTER TABLE rsch.ltrt ALTER COLUMN ispl_nm TYPE varchar(200);
ALTER TABLE rsch.ltrt ALTER COLUMN pblcn_yr TYPE char(4) USING pblcn_yr::text;
ALTER TABLE rsch.ltrt ALTER COLUMN pblcn_ymd TYPE char(8) USING to_char(pblcn_ymd, 'YYYYMMDD');
ALTER TABLE rsch.ltrt ALTER COLUMN doi_no TYPE varchar(100);
ALTER TABLE rsch.ltrt ALTER COLUMN url_addr TYPE varchar(2000);
ALTER TABLE rsch.ltrt ALTER COLUMN rcntt_yn DROP DEFAULT;
ALTER TABLE rsch.ltrt ALTER COLUMN rcntt_yn TYPE char(1) USING CASE WHEN rcntt_yn THEN 'Y' WHEN NOT rcntt_yn THEN 'N' END;
ALTER TABLE rsch.ltrt ALTER COLUMN rcntt_yn SET DEFAULT 'N';
ALTER TABLE rsch.ltrt ALTER COLUMN eng_ttl TYPE varchar(1000);
ALTER TABLE rsch.ltrt ALTER COLUMN smry_cn TYPE varchar(4000);
ALTER TABLE rsch.ltrt_aut ALTER COLUMN orcid_no TYPE varchar(20);
ALTER TABLE rsch.rscr ALTER COLUMN orcid_no TYPE varchar(20);
ALTER TABLE rsch.rscr_rul ALTER COLUMN jdg_id TYPE varchar(20);
ALTER TABLE rsch.rscr_rul ALTER COLUMN jgmt_ymd TYPE char(8) USING to_char(jgmt_ymd, 'YYYYMMDD');
ALTER TABLE rsch.rscr_rul ALTER COLUMN memo_cn TYPE varchar(4000);
ALTER TABLE rsch.srch_cnd ALTER COLUMN srch_cnd_cn TYPE varchar(4000);
ALTER TABLE rsch.srch_cnd ALTER COLUMN jgmt_crtr_cn TYPE varchar(4000);
ALTER TABLE rsch.srch_cnd ALTER COLUMN clct_bgng_yr TYPE char(4) USING clct_bgng_yr::text;
ALTER TABLE rsch.srch_cnd ALTER COLUMN clct_end_yr TYPE char(4) USING clct_end_yr::text;
ALTER TABLE rsch.srch_cnd ALTER COLUMN srch_nocs TYPE bigint;
ALTER TABLE rsch.srch_cnd ALTER COLUMN use_yn DROP DEFAULT;
ALTER TABLE rsch.srch_cnd ALTER COLUMN use_yn TYPE char(1) USING CASE WHEN use_yn THEN 'Y' WHEN NOT use_yn THEN 'N' END;
ALTER TABLE rsch.srch_cnd ALTER COLUMN use_yn SET DEFAULT 'Y';
ALTER TABLE srch.srch_updt_hstry ALTER COLUMN scp_cn TYPE varchar(1000);
ALTER TABLE srch.srch_updt_hstry ALTER COLUMN updt_rsn_cn TYPE varchar(1000);
ALTER TABLE srch.srch_updt_hstry ALTER COLUMN fail_cn TYPE varchar(4000);
ALTER TABLE srch.srch_updt_hstry ALTER COLUMN frc_rflt_yn DROP DEFAULT;
ALTER TABLE srch.srch_updt_hstry ALTER COLUMN frc_rflt_yn TYPE char(1) USING CASE WHEN frc_rflt_yn THEN 'Y' WHEN NOT frc_rflt_yn THEN 'N' END;
ALTER TABLE srch.srch_updt_hstry ALTER COLUMN frc_rflt_yn SET DEFAULT 'N';
ALTER TABLE srch.srch_updt_hstry ALTER COLUMN rqstr_id TYPE varchar(20);
ALTER TABLE srch.srch_updt_hstry ALTER COLUMN err_cn TYPE varchar(4000);
ALTER TABLE srch.srch_updt_hstry ALTER COLUMN prcs_cn TYPE varchar(4000);
ALTER TABLE srch.srch_updt_hstry ALTER COLUMN prcr_id TYPE varchar(20);
ALTER TABLE srch.srch_doc ALTER COLUMN ttl TYPE varchar(256);
ALTER TABLE srch.srch_doc ALTER COLUMN expln_cn TYPE varchar(4000);
ALTER TABLE srch.srch_doc ALTER COLUMN artcl_info_cn TYPE varchar(4000);
ALTER TABLE srch.srch_doc ALTER COLUMN tbl_nm_cn TYPE varchar(4000);
ALTER TABLE srch.srch_doc ALTER COLUMN rmrk_cn TYPE varchar(4000);
ALTER TABLE srch.srch_doc ALTER COLUMN clct_bgng_yr TYPE char(4) USING clct_bgng_yr::text;
ALTER TABLE srch.srch_doc ALTER COLUMN clct_end_yr TYPE char(4) USING clct_end_yr::text;
ALTER TABLE srch.srch_doc ALTER COLUMN clct_prd_cn TYPE varchar(1000);
ALTER TABLE srch.srch_doc ALTER COLUMN aply_prcdr_cn TYPE varchar(4000);
ALTER TABLE srch.srch_doc ALTER COLUMN dlbr_cn TYPE varchar(4000);
ALTER TABLE srch.srch_doc ALTER COLUMN cst_cn TYPE varchar(1000);
ALTER TABLE srch.srch_doc ALTER COLUMN ptn_cnt_cn TYPE varchar(1000);
ALTER TABLE srch.srch_doc ALTER COLUMN updt_orgtxt_cn TYPE varchar(1000);
ALTER TABLE srch.srch_doc ALTER COLUMN updt_cycle_cn TYPE varchar(4000);
ALTER TABLE srch.srch_doc ALTER COLUMN trpr_cnt TYPE bigint;
ALTER TABLE srch.srch_wgvl ALTER COLUMN wgvl_scr TYPE numeric(10,3);
ALTER TABLE srch.srch_test_case ALTER COLUMN srwrd_cn TYPE varchar(1000);
ALTER TABLE srch.srch_test_case ALTER COLUMN src_cn TYPE varchar(4000);
ALTER TABLE srch.srch_test_case ALTER COLUMN acrd_ymd TYPE char(8) USING to_char(acrd_ymd, 'YYYYMMDD');
ALTER TABLE srch.srch_test_case ALTER COLUMN use_yn DROP DEFAULT;
ALTER TABLE srch.srch_test_case ALTER COLUMN use_yn TYPE char(1) USING CASE WHEN use_yn THEN 'Y' WHEN NOT use_yn THEN 'N' END;
ALTER TABLE srch.srch_test_case ALTER COLUMN use_yn SET DEFAULT 'Y';
ALTER TABLE srch.srch_test_case ALTER COLUMN shtot_yn DROP DEFAULT;
ALTER TABLE srch.srch_test_case ALTER COLUMN shtot_yn TYPE char(1) USING CASE WHEN shtot_yn THEN 'Y' WHEN NOT shtot_yn THEN 'N' END;
ALTER TABLE srch.srch_test_case ALTER COLUMN shtot_yn SET DEFAULT 'Y';
ALTER TABLE srch.srch_test_case ALTER COLUMN rmrk_cn TYPE varchar(4000);
ALTER TABLE ai.clot_log ADD CONSTRAINT ck_clot_log_scs_yn CHECK (scs_yn IN ('Y', 'N'));
ALTER TABLE ai.mdl_lnkg ADD CONSTRAINT ck_mdl_lnkg_last_chck_scs_yn CHECK (last_chck_scs_yn IN ('Y', 'N'));
ALTER TABLE aply.aply_doc ADD CONSTRAINT ck_aply_doc_now_yn CHECK (now_yn IN ('Y', 'N'));
ALTER TABLE com.cd ADD CONSTRAINT ck_cd_bndl_yn CHECK (bndl_yn IN ('Y', 'N'));
ALTER TABLE com.cd ADD CONSTRAINT ck_cd_use_yn CHECK (use_yn IN ('Y', 'N'));
ALTER TABLE com.inst_nm_list ADD CONSTRAINT ck_inst_nm_list_srch_use_yn CHECK (srch_use_yn IN ('Y', 'N'));
ALTER TABLE com.ofcl_inst_list ADD CONSTRAINT ck_ofcl_inst_list_now_yn CHECK (now_yn IN ('Y', 'N'));
ALTER TABLE com.inst ADD CONSTRAINT ck_inst_use_yn CHECK (use_yn IN ('Y', 'N'));
ALTER TABLE mtdt.atrb ADD CONSTRAINT ck_atrb_rept_prm_yn CHECK (rept_prm_yn IN ('Y', 'N'));
ALTER TABLE mtdt.datst_artcl ADD CONSTRAINT ck_datst_artcl_pvsn_yn CHECK (pvsn_yn IN ('Y', 'N'));
ALTER TABLE mtdt.datst_tbl ADD CONSTRAINT ck_datst_tbl_cmbn_pvsn_yn CHECK (cmbn_pvsn_yn IN ('Y', 'N'));
ALTER TABLE mtdt.datst_tbl ADD CONSTRAINT ck_datst_tbl_sngl_pvsn_yn CHECK (sngl_pvsn_yn IN ('Y', 'N'));
ALTER TABLE mtdt.mtdt_vl ADD CONSTRAINT ck_mtdt_vl_rprs_yn CHECK (rprs_yn IN ('Y', 'N'));
ALTER TABLE mtdt.std_ver_atrb ADD CONSTRAINT ck_std_ver_atrb_use_yn CHECK (use_yn IN ('Y', 'N'));
ALTER TABLE rsch.ltrt ADD CONSTRAINT ck_ltrt_rcntt_yn CHECK (rcntt_yn IN ('Y', 'N'));
ALTER TABLE rsch.srch_cnd ADD CONSTRAINT ck_srch_cnd_use_yn CHECK (use_yn IN ('Y', 'N'));
ALTER TABLE srch.srch_updt_hstry ADD CONSTRAINT ck_srch_updt_hstry_frc_rflt_yn CHECK (frc_rflt_yn IN ('Y', 'N'));
ALTER TABLE srch.srch_test_case ADD CONSTRAINT ck_srch_test_case_use_yn CHECK (use_yn IN ('Y', 'N'));
ALTER TABLE srch.srch_test_case ADD CONSTRAINT ck_srch_test_case_shtot_yn CHECK (shtot_yn IN ('Y', 'N'));

-- 5) 컬럼 삭제 -----------------------------------------------------------------
ALTER TABLE mtdt.dtbk DROP COLUMN old_titles;

-- 6) 제약 · 인덱스 · 시퀀스 이름 ------------------------------------------------
ALTER TABLE ai.clot_log RENAME CONSTRAINT call_log_pkey TO pk_clot_log;
ALTER TABLE ai.mdl_lnkg RENAME CONSTRAINT endpoint_kind_cd_check TO ck_mdl_lnkg_mdl_knd_cd;
ALTER TABLE ai.mdl_lnkg RENAME CONSTRAINT endpoint_status_cd_check TO ck_mdl_lnkg_stts_cd;
ALTER TABLE ai.mdl_lnkg RENAME CONSTRAINT endpoint_pkey TO pk_mdl_lnkg;
ALTER TABLE ai.task_mdl RENAME CONSTRAINT model_status_cd_check TO ck_task_mdl_stts_cd;
ALTER TABLE ai.task_mdl RENAME CONSTRAINT model_pkey TO pk_task_mdl;
ALTER TABLE ai.lrn_data RENAME CONSTRAINT train_set_model_cd_fkey TO fk_lrn_data_task_mdl_cd;
ALTER TABLE ai.lrn_data RENAME CONSTRAINT train_set_pkey TO pk_lrn_data;
ALTER TABLE aply.utztn_aply RENAME CONSTRAINT application_request_type_cd_check TO ck_utztn_aply_aply_type_cd;
ALTER TABLE aply.utztn_aply RENAME CONSTRAINT application_cohort_query_id_fkey TO fk_utztn_aply_cohrt_inq_sn;
ALTER TABLE aply.utztn_aply RENAME CONSTRAINT application_design_id_fkey TO fk_utztn_aply_rsch_design_sn;
ALTER TABLE aply.utztn_aply RENAME CONSTRAINT application_pkey TO pk_utztn_aply;
ALTER TABLE aply.aply_doc RENAME CONSTRAINT application_doc_application_id_fkey TO fk_aply_doc_aply_sn;
ALTER TABLE aply.aply_doc RENAME CONSTRAINT application_doc_template_cd_fkey TO fk_aply_doc_tmplt_cd;
ALTER TABLE aply.aply_doc RENAME CONSTRAINT application_doc_pkey TO pk_aply_doc;
ALTER TABLE aply.aply_hstry RENAME CONSTRAINT application_hist_application_id_fkey TO fk_aply_hstry_aply_sn;
ALTER TABLE aply.aply_hstry RENAME CONSTRAINT application_hist_pkey TO pk_aply_hstry;
ALTER TABLE aply.aply_trgt RENAME CONSTRAINT application_item_application_id_fkey TO fk_aply_trgt_aply_sn;
ALTER TABLE aply.aply_trgt RENAME CONSTRAINT application_item_dataset_version_id_fkey TO fk_aply_trgt_datst_ver_sn;
ALTER TABLE aply.aply_trgt RENAME CONSTRAINT application_item_offering_id_fkey TO fk_aply_trgt_pvsn_sn;
ALTER TABLE aply.aply_trgt RENAME CONSTRAINT application_item_pkey TO pk_aply_trgt;
ALTER TABLE aply.cohrt_inq_cnvy RENAME CONSTRAINT cohort_dispatch_status_cd_check TO ck_cohrt_inq_cnvy_stts_cd;
ALTER TABLE aply.cohrt_inq_cnvy RENAME CONSTRAINT cohort_dispatch_agent_id_fkey TO fk_cohrt_inq_cnvy_agt_sn;
ALTER TABLE aply.cohrt_inq_cnvy RENAME CONSTRAINT cohort_dispatch_cohort_query_id_fkey TO fk_cohrt_inq_cnvy_cohrt_inq_sn;
ALTER TABLE aply.cohrt_inq_cnvy RENAME CONSTRAINT cohort_dispatch_pkey TO pk_cohrt_inq_cnvy;
ALTER TABLE aply.cohrt_inq RENAME CONSTRAINT cohort_query_design_id_fkey TO fk_cohrt_inq_rsch_design_sn;
ALTER TABLE aply.cohrt_inq RENAME CONSTRAINT cohort_query_pkey TO pk_cohrt_inq;
ALTER TABLE aply.doc_mdfcn_hstry RENAME CONSTRAINT doc_edit_ai_call_id_fkey TO fk_doc_mdfcn_hstry_clot_sn;
ALTER TABLE aply.doc_mdfcn_hstry RENAME CONSTRAINT doc_edit_app_doc_id_fkey TO fk_doc_mdfcn_hstry_aply_doc_sn;
ALTER TABLE aply.doc_mdfcn_hstry RENAME CONSTRAINT doc_edit_pkey TO pk_doc_mdfcn_hstry;
ALTER TABLE aply.doc_tmplt RENAME CONSTRAINT doc_template_pkey TO pk_doc_tmplt;
ALTER TABLE aply.rsch_design RENAME CONSTRAINT research_design_ai_call_id_fkey TO fk_rsch_design_clot_sn;
ALTER TABLE aply.rsch_design RENAME CONSTRAINT research_design_pkey TO pk_rsch_design;
ALTER TABLE com.agt RENAME CONSTRAINT agent_status_cd_check TO ck_agt_stts_cd;
ALTER TABLE com.agt RENAME CONSTRAINT agent_catalog_id_fkey TO fk_agt_ctlg_sn;
ALTER TABLE com.agt RENAME CONSTRAINT agent_org_id_fkey TO fk_agt_inst_sn;
ALTER TABLE com.agt RENAME CONSTRAINT agent_pkey TO pk_agt;
ALTER TABLE com.agt RENAME CONSTRAINT agent_agent_cd_key TO uk_agt_agt_cd;
ALTER TABLE com.chg_hstry RENAME CONSTRAINT audit_log_action_cd_check TO ck_chg_hstry_chg_se_cd;
ALTER TABLE com.chg_hstry RENAME CONSTRAINT audit_log_pkey TO pk_chg_hstry;
ALTER TABLE com.cd_group RENAME CONSTRAINT code_set_system_type_cd_check TO ck_cd_group_src_type_cd;
ALTER TABLE com.cd_group RENAME CONSTRAINT code_set_owner_org_id_fkey TO fk_cd_group_mng_inst_sn;
ALTER TABLE com.cd_group RENAME CONSTRAINT code_set_pkey TO pk_cd_group;
ALTER TABLE com.cd_group RENAME CONSTRAINT code_set_set_cd_version_txt_key TO uk_cd_group_cd_group_cd_ver_nm;
ALTER TABLE com.cd RENAME CONSTRAINT code_value_code_set_id_fkey TO fk_cd_cd_group_sn;
ALTER TABLE com.cd RENAME CONSTRAINT code_value_parent_code_value_id_fkey TO fk_cd_up_cd_sn;
ALTER TABLE com.cd RENAME CONSTRAINT code_value_pkey TO pk_cd;
ALTER TABLE com.cd RENAME CONSTRAINT code_value_code_set_id_code_key TO uk_cd_cd_group_sn_cd;
ALTER TABLE com.evt_log RENAME CONSTRAINT event_log_event_type_cd_check TO ck_evt_log_evt_se_cd;
ALTER TABLE com.evt_log RENAME CONSTRAINT event_log_pkey TO pk_evt_log;
ALTER TABLE com.inst_nm_list RENAME CONSTRAINT org_name_name_type_cd_check TO ck_inst_nm_list_nm_type_cd;
ALTER TABLE com.inst_nm_list RENAME CONSTRAINT org_name_org_id_fkey TO fk_inst_nm_list_inst_sn;
ALTER TABLE com.inst_nm_list RENAME CONSTRAINT org_name_pkey TO pk_inst_nm_list;
ALTER TABLE com.inst_nm_list RENAME CONSTRAINT org_name_org_nm_key TO uk_inst_nm_list_inst_nm;
ALTER TABLE com.ofcl_inst_list RENAME CONSTRAINT org_registry_src_cd_check TO ck_ofcl_inst_list_src_cd;
ALTER TABLE com.ofcl_inst_list RENAME CONSTRAINT org_registry_pkey TO pk_ofcl_inst_list;
ALTER TABLE com.ofcl_inst_list RENAME CONSTRAINT org_registry_src_cd_src_key_key TO uk_ofcl_inst_list_src_cd_src_idntf_no;
ALTER TABLE com.inst RENAME CONSTRAINT organization_official_src_cd_check TO ck_inst_ofcl_src_cd;
ALTER TABLE com.inst RENAME CONSTRAINT organization_parent_org_id_fkey TO fk_inst_up_inst_sn;
ALTER TABLE com.inst RENAME CONSTRAINT organization_registry_fkey TO fk_inst_ofcl_src_cd_ofcl_src_idntf_no;
ALTER TABLE com.inst RENAME CONSTRAINT organization_successor_org_id_fkey TO fk_inst_scsn_inst_sn;
ALTER TABLE com.inst RENAME CONSTRAINT organization_pkey TO pk_inst;
ALTER TABLE com.inst RENAME CONSTRAINT organization_org_cd_key TO uk_inst_inst_cd;
ALTER TABLE com.inst RENAME CONSTRAINT organization_org_nm_key TO uk_inst_inst_nm;
ALTER TABLE mtdt.atrb RENAME CONSTRAINT attribute_meta_level_cd_check TO ck_atrb_mtdt_level_cd;
ALTER TABLE mtdt.atrb RENAME CONSTRAINT attribute_namespace_cd_check TO ck_atrb_src_se_cd;
ALTER TABLE mtdt.atrb RENAME CONSTRAINT attribute_store_target_cd_check TO ck_atrb_strg_pstn_cd;
ALTER TABLE mtdt.atrb RENAME CONSTRAINT attribute_value_type_cd_check TO ck_atrb_vl_type_cd;
ALTER TABLE mtdt.atrb RENAME CONSTRAINT attribute_code_set_id_fkey TO fk_atrb_cd_group_sn;
ALTER TABLE mtdt.atrb RENAME CONSTRAINT attribute_pkey TO pk_atrb;
ALTER TABLE mtdt.atrb RENAME CONSTRAINT attribute_attr_cd_key TO uk_atrb_atrb_cd;
ALTER TABLE mtdt.ctlg RENAME CONSTRAINT catalog_parent_catalog_id_fkey TO fk_ctlg_up_ctlg_sn;
ALTER TABLE mtdt.ctlg RENAME CONSTRAINT catalog_publisher_org_id_fkey TO fk_ctlg_pblcn_inst_sn;
ALTER TABLE mtdt.ctlg RENAME CONSTRAINT catalog_theme_code_set_id_fkey TO fk_ctlg_tpc_cd_group_sn;
ALTER TABLE mtdt.ctlg RENAME CONSTRAINT catalog_pkey TO pk_ctlg;
ALTER TABLE mtdt.ctlg RENAME CONSTRAINT catalog_catalog_cd_key TO uk_ctlg_ctlg_cd;
ALTER TABLE mtdt.datst_artcl RENAME CONSTRAINT data_element_code_link_cd_check TO ck_datst_artcl_cd_lnkg_mthd_cd;
ALTER TABLE mtdt.datst_artcl RENAME CONSTRAINT data_element_code_set_id_fkey TO fk_datst_artcl_cd_group_sn;
ALTER TABLE mtdt.datst_artcl RENAME CONSTRAINT data_element_std_code_value_id_fkey TO fk_datst_artcl_std_cd_sn;
ALTER TABLE mtdt.datst_artcl RENAME CONSTRAINT data_element_table_id_fkey TO fk_datst_artcl_datst_tbl_sn;
ALTER TABLE mtdt.datst_artcl RENAME CONSTRAINT data_element_pkey TO pk_datst_artcl;
ALTER TABLE mtdt.datst_artcl RENAME CONSTRAINT data_element_table_id_column_nm_key TO uk_datst_artcl_datst_tbl_sn_col_nm;
ALTER TABLE mtdt.datst_tbl RENAME CONSTRAINT data_table_detail_level_cd_check TO ck_datst_tbl_dtl_level_cd;
ALTER TABLE mtdt.datst_tbl RENAME CONSTRAINT data_table_dataset_version_id_fkey TO fk_datst_tbl_datst_ver_sn;
ALTER TABLE mtdt.datst_tbl RENAME CONSTRAINT data_table_offering_id_fkey TO fk_datst_tbl_pvsn_sn;
ALTER TABLE mtdt.datst_tbl RENAME CONSTRAINT data_table_source_doc_id_fkey TO fk_datst_tbl_sou_doc_sn;
ALTER TABLE mtdt.datst_tbl RENAME CONSTRAINT data_table_pkey TO pk_datst_tbl;
ALTER TABLE mtdt.datst_tbl RENAME CONSTRAINT data_table_dataset_version_id_offering_id_table_no_key TO uk_datst_tbl_datst_ver_sn_pvsn_sn_tbl_seq;
ALTER TABLE mtdt.datst RENAME CONSTRAINT dataset_category_cd_check TO ck_datst_datst_se_cd;
ALTER TABLE mtdt.datst RENAME CONSTRAINT dataset_dataset_kind_cd_check TO ck_datst_datst_knd_cd;
ALTER TABLE mtdt.datst RENAME CONSTRAINT dataset_lifecycle_cd_check TO ck_datst_oper_stts_cd;
ALTER TABLE mtdt.datst RENAME CONSTRAINT dataset_parent_dataset_id_fkey TO fk_datst_up_datst_sn;
ALTER TABLE mtdt.datst RENAME CONSTRAINT fk_dataset_current TO fk_datst_now_ver_sn;
ALTER TABLE mtdt.datst RENAME CONSTRAINT dataset_pkey TO pk_datst;
ALTER TABLE mtdt.datst RENAME CONSTRAINT dataset_dataset_cd_key TO uk_datst_datst_cd;
ALTER TABLE mtdt.datst_jgmt RENAME CONSTRAINT dataset_match_match_type_cd_check TO ck_datst_jgmt_jgmt_type_cd;
ALTER TABLE mtdt.datst_jgmt RENAME CONSTRAINT dataset_match_status_cd_check TO ck_datst_jgmt_stts_cd;
ALTER TABLE mtdt.datst_jgmt RENAME CONSTRAINT dataset_match_offering_id_fkey TO fk_datst_jgmt_pvsn_sn;
ALTER TABLE mtdt.datst_jgmt RENAME CONSTRAINT dataset_match_target_dataset_id_fkey TO fk_datst_jgmt_trgt_datst_sn;
ALTER TABLE mtdt.datst_jgmt RENAME CONSTRAINT dataset_match_pkey TO pk_datst_jgmt;
ALTER TABLE mtdt.datst_jgmt RENAME CONSTRAINT dataset_match_offering_id_target_dataset_id_key TO uk_datst_jgmt_pvsn_sn_trgt_datst_sn;
ALTER TABLE mtdt.datst_ver RENAME CONSTRAINT dataset_version_status_cd_check TO ck_datst_ver_stts_cd;
ALTER TABLE mtdt.datst_ver RENAME CONSTRAINT dataset_version_batch_id_fkey TO fk_datst_ver_load_sn;
ALTER TABLE mtdt.datst_ver RENAME CONSTRAINT dataset_version_dataset_id_fkey TO fk_datst_ver_datst_sn;
ALTER TABLE mtdt.datst_ver RENAME CONSTRAINT dataset_version_profile_id_fkey TO fk_datst_ver_std_ver_sn;
ALTER TABLE mtdt.datst_ver RENAME CONSTRAINT dataset_version_provider_org_id_fkey TO fk_datst_ver_pvsn_inst_sn;
ALTER TABLE mtdt.datst_ver RENAME CONSTRAINT dataset_version_pkey TO pk_datst_ver;
ALTER TABLE mtdt.datst_ver RENAME CONSTRAINT dataset_version_dataset_id_version_no_key TO uk_datst_ver_datst_sn_ver_seq;
ALTER TABLE mtdt.mdfcn_dmnd RENAME CONSTRAINT feedback_status_cd_check TO ck_mdfcn_dmnd_stts_cd;
ALTER TABLE mtdt.mdfcn_dmnd RENAME CONSTRAINT feedback_offering_id_fkey TO fk_mdfcn_dmnd_pvsn_sn;
ALTER TABLE mtdt.mdfcn_dmnd RENAME CONSTRAINT feedback_pkey TO pk_mdfcn_dmnd;
ALTER TABLE mtdt.dtbk RENAME CONSTRAINT guide_org_id_fkey TO fk_dtbk_inst_sn;
ALTER TABLE mtdt.dtbk RENAME CONSTRAINT guide_pkey TO pk_dtbk;
ALTER TABLE mtdt.load_bndl RENAME CONSTRAINT load_batch_source_type_cd_check TO ck_load_bndl_sou_shp_cd;
ALTER TABLE mtdt.load_bndl RENAME CONSTRAINT load_batch_status_cd_check TO ck_load_bndl_stts_cd;
ALTER TABLE mtdt.load_bndl RENAME CONSTRAINT load_batch_upload_type_cd_check TO ck_load_bndl_load_type_cd;
ALTER TABLE mtdt.load_bndl RENAME CONSTRAINT load_batch_pkey TO pk_load_bndl;
ALTER TABLE mtdt.mtdt_vl RENAME CONSTRAINT metadata_value_fill_status_cd_check TO ck_mtdt_vl_stsf_stts_cd;
ALTER TABLE mtdt.mtdt_vl RENAME CONSTRAINT metadata_value_origin_cd_check TO ck_mtdt_vl_vl_src_cd;
ALTER TABLE mtdt.mtdt_vl RENAME CONSTRAINT metadata_value_review_cd_check TO ck_mtdt_vl_rvw_stts_cd;
ALTER TABLE mtdt.mtdt_vl RENAME CONSTRAINT metadata_value_attribute_id_fkey TO fk_mtdt_vl_atrb_sn;
ALTER TABLE mtdt.mtdt_vl RENAME CONSTRAINT metadata_value_code_value_id_fkey TO fk_mtdt_vl_cd_sn;
ALTER TABLE mtdt.mtdt_vl RENAME CONSTRAINT metadata_value_dataset_version_id_fkey TO fk_mtdt_vl_datst_ver_sn;
ALTER TABLE mtdt.mtdt_vl RENAME CONSTRAINT metadata_value_evidence_doc_id_fkey TO fk_mtdt_vl_bss_doc_sn;
ALTER TABLE mtdt.mtdt_vl RENAME CONSTRAINT metadata_value_offering_id_fkey TO fk_mtdt_vl_pvsn_sn;
ALTER TABLE mtdt.mtdt_vl RENAME CONSTRAINT metadata_value_org_id_fkey TO fk_mtdt_vl_inst_sn;
ALTER TABLE mtdt.mtdt_vl RENAME CONSTRAINT metadata_value_pkey TO pk_mtdt_vl;
ALTER TABLE mtdt.pvsn RENAME CONSTRAINT offering_access_type_cd_check TO ck_pvsn_aply_mth_cd;
ALTER TABLE mtdt.pvsn RENAME CONSTRAINT offering_provider_type_cd_check TO ck_pvsn_pvsn_type_cd;
ALTER TABLE mtdt.pvsn RENAME CONSTRAINT offering_status_cd_check TO ck_pvsn_stts_cd;
ALTER TABLE mtdt.pvsn RENAME CONSTRAINT offering_catalog_id_fkey TO fk_pvsn_ctlg_sn;
ALTER TABLE mtdt.pvsn RENAME CONSTRAINT offering_dataset_id_fkey TO fk_pvsn_datst_sn;
ALTER TABLE mtdt.pvsn RENAME CONSTRAINT offering_guide_cd_fkey TO fk_pvsn_dtbk_cd;
ALTER TABLE mtdt.pvsn RENAME CONSTRAINT offering_pkey TO pk_pvsn;
ALTER TABLE mtdt.pvsn RENAME CONSTRAINT offering_offering_cd_key TO uk_pvsn_pvsn_cd;
ALTER TABLE mtdt.std_ver RENAME CONSTRAINT profile_status_cd_check TO ck_std_ver_stts_cd;
ALTER TABLE mtdt.std_ver RENAME CONSTRAINT profile_owner_org_id_fkey TO fk_std_ver_mng_inst_sn;
ALTER TABLE mtdt.std_ver RENAME CONSTRAINT profile_pkey TO pk_std_ver;
ALTER TABLE mtdt.std_ver RENAME CONSTRAINT profile_profile_nm_version_txt_key TO uk_std_ver_std_nm_ver_nm;
ALTER TABLE mtdt.std_ver_atrb RENAME CONSTRAINT profile_attribute_requirement_cd_check TO ck_std_ver_atrb_rqt_level_cd;
ALTER TABLE mtdt.std_ver_atrb RENAME CONSTRAINT profile_attribute_attribute_id_fkey TO fk_std_ver_atrb_atrb_sn;
ALTER TABLE mtdt.std_ver_atrb RENAME CONSTRAINT profile_attribute_profile_id_fkey TO fk_std_ver_atrb_std_ver_sn;
ALTER TABLE mtdt.std_ver_atrb RENAME CONSTRAINT profile_attribute_pkey TO pk_std_ver_atrb;
ALTER TABLE mtdt.qlty_dgns_rslt RENAME CONSTRAINT quality_result_dataset_version_id_fkey TO fk_qlty_dgns_rslt_datst_ver_sn;
ALTER TABLE mtdt.qlty_dgns_rslt RENAME CONSTRAINT quality_result_element_id_fkey TO fk_qlty_dgns_rslt_artcl_sn;
ALTER TABLE mtdt.qlty_dgns_rslt RENAME CONSTRAINT quality_result_table_id_fkey TO fk_qlty_dgns_rslt_datst_tbl_sn;
ALTER TABLE mtdt.qlty_dgns_rslt RENAME CONSTRAINT quality_result_pkey TO pk_qlty_dgns_rslt;
ALTER TABLE mtdt.sou_doc RENAME CONSTRAINT source_doc_use_cd_check TO ck_sou_doc_utlz_se_cd;
ALTER TABLE mtdt.sou_doc RENAME CONSTRAINT source_doc_batch_id_fkey TO fk_sou_doc_load_sn;
ALTER TABLE mtdt.sou_doc RENAME CONSTRAINT source_doc_org_id_fkey TO fk_sou_doc_inst_sn;
ALTER TABLE mtdt.sou_doc RENAME CONSTRAINT source_doc_pkey TO pk_sou_doc;
ALTER TABLE mtdt.sou_doc RENAME CONSTRAINT source_doc_file_nm_file_checksum_key TO uk_sou_doc_file_nm_file_hash_no;
ALTER TABLE rsch.datst_ltrt RENAME CONSTRAINT dataset_document_approval_cd_check TO ck_datst_ltrt_aprv_cd;
ALTER TABLE rsch.datst_ltrt RENAME CONSTRAINT dataset_document_judged_by_cd_check TO ck_datst_ltrt_jgmt_mnbd_cd;
ALTER TABLE rsch.datst_ltrt RENAME CONSTRAINT dataset_document_link_level_cd_check TO ck_datst_ltrt_lnkg_level_cd;
ALTER TABLE rsch.datst_ltrt RENAME CONSTRAINT dataset_document_verdict_cd_check TO ck_datst_ltrt_jgmt_cd;
ALTER TABLE rsch.datst_ltrt RENAME CONSTRAINT dataset_document_dataset_id_fkey TO fk_datst_ltrt_datst_sn;
ALTER TABLE rsch.datst_ltrt RENAME CONSTRAINT dataset_document_document_id_fkey TO fk_datst_ltrt_ltrt_sn;
ALTER TABLE rsch.datst_ltrt RENAME CONSTRAINT dataset_document_offering_id_fkey TO fk_datst_ltrt_pvsn_sn;
ALTER TABLE rsch.datst_ltrt RENAME CONSTRAINT dataset_document_query_id_fkey TO fk_datst_ltrt_srch_cnd_sn;
ALTER TABLE rsch.datst_ltrt RENAME CONSTRAINT dataset_document_pkey TO pk_datst_ltrt;
ALTER TABLE rsch.ltrt RENAME CONSTRAINT document_pkey TO pk_ltrt;
ALTER TABLE rsch.ltrt RENAME CONSTRAINT document_source_cd_source_key_key TO uk_ltrt_src_cd_src_idntf_no;
ALTER TABLE rsch.ltrt_aut RENAME CONSTRAINT document_author_document_id_fkey TO fk_ltrt_aut_ltrt_sn;
ALTER TABLE rsch.ltrt_aut RENAME CONSTRAINT document_author_org_id_fkey TO fk_ltrt_aut_inst_sn;
ALTER TABLE rsch.ltrt_aut RENAME CONSTRAINT document_author_researcher_id_fkey TO fk_ltrt_aut_rscr_sn;
ALTER TABLE rsch.ltrt_aut RENAME CONSTRAINT document_author_pkey TO pk_ltrt_aut;
ALTER TABLE rsch.rscr RENAME CONSTRAINT researcher_pkey TO pk_rscr;
ALTER TABLE rsch.rscr RENAME CONSTRAINT researcher_researcher_key_key TO uk_rscr_rscr_idntf_no;
ALTER TABLE rsch.rscr_rul RENAME CONSTRAINT researcher_rule_decision_cd_check TO ck_rscr_rul_jgmt_cd;
ALTER TABLE rsch.rscr_rul RENAME CONSTRAINT researcher_rule_rule_kind_cd_check TO ck_rscr_rul_rul_se_cd;
ALTER TABLE rsch.rscr_rul RENAME CONSTRAINT researcher_rule_document_id_fkey TO fk_rscr_rul_ltrt_sn;
ALTER TABLE rsch.rscr_rul RENAME CONSTRAINT researcher_rule_pkey TO pk_rscr_rul;
ALTER TABLE rsch.srch_cnd RENAME CONSTRAINT search_query_author_cd_check TO ck_srch_cnd_wrt_mnbd_cd;
ALTER TABLE rsch.srch_cnd RENAME CONSTRAINT search_query_pkey TO pk_srch_cnd;
ALTER TABLE rsch.srch_cnd RENAME CONSTRAINT search_query_query_set_cd_source_cd_query_cd_key TO uk_srch_cnd_srch_cnd_bndl_cd_src_cd_srch_cnd_cd;
ALTER TABLE srch.srch_updt_hstry RENAME CONSTRAINT refresh_run_status_cd_check TO ck_srch_updt_hstry_stts_cd;
ALTER TABLE srch.srch_updt_hstry RENAME CONSTRAINT refresh_run_pkey TO pk_srch_updt_hstry;
ALTER TABLE srch.srch_doc RENAME CONSTRAINT search_doc_dataset_id_fkey TO fk_srch_doc_datst_sn;
ALTER TABLE srch.srch_doc RENAME CONSTRAINT search_doc_offering_id_fkey TO fk_srch_doc_pvsn_sn;
ALTER TABLE srch.srch_doc RENAME CONSTRAINT search_doc_pkey TO pk_srch_doc;
ALTER TABLE srch.srch_doc RENAME CONSTRAINT search_doc_offering_cd_key TO uk_srch_doc_pvsn_cd;
ALTER TABLE srch.srch_wgvl RENAME CONSTRAINT search_weight_pkey TO pk_srch_wgvl;
ALTER TABLE srch.srch_test_case RENAME CONSTRAINT test_case_case_type_cd_check TO ck_srch_test_case_case_type_cd;
ALTER TABLE srch.srch_test_case RENAME CONSTRAINT test_case_pkey TO pk_srch_test_case;
ALTER INDEX ai.ix_ai_call RENAME TO ix_clot_log_task_mdl_cd_clot_dt;
ALTER INDEX aply.ix_app_item_offering RENAME TO ix_aply_trgt_pvsn_sn;
ALTER INDEX com.ix_audit_entity RENAME TO ix_chg_hstry_trgt_tbl_nm_trgt_sn;
ALTER INDEX com.ix_event_log RENAME TO ix_evt_log_evt_se_cd_evt_cd_ocrn_dt;
ALTER INDEX com.org_registry_official_nm_idx RENAME TO ix_ofcl_inst_list_ofcl_nm;
ALTER INDEX mtdt.ix_mv_offering RENAME TO ix_mtdt_vl_pvsn_sn;
ALTER INDEX mtdt.ix_mv_ver_attr RENAME TO ix_mtdt_vl_datst_ver_sn_atrb_sn;
ALTER INDEX rsch.ix_dd_public RENAME TO ix_datst_ltrt_datst_sn;
ALTER INDEX rsch.ix_dd_queue RENAME TO ix_datst_ltrt_jgmt_cd_jgmt_mnbd_cd;
ALTER INDEX rsch.ix_document_alt_keys RENAME TO ix_ltrt_etc_src_idntf_no_list;
ALTER INDEX rsch.ux_document_doi RENAME TO ux_ltrt_expr;
ALTER INDEX srch.ix_refresh_status RENAME TO ix_srch_updt_hstry_stts_cd_bgng_dt;
ALTER SEQUENCE aply.cohort_query_cohort_query_id_seq RENAME TO sq_cohrt_inq_cohrt_inq_sn;
ALTER SEQUENCE aply.application_application_id_seq RENAME TO sq_utztn_aply_aply_sn;
ALTER SEQUENCE ai.call_log_call_id_seq RENAME TO sq_clot_log_clot_sn;
ALTER SEQUENCE aply.application_doc_app_doc_id_seq RENAME TO sq_aply_doc_aply_doc_sn;
ALTER SEQUENCE aply.application_hist_hist_id_seq RENAME TO sq_aply_hstry_aply_hstry_sn;
ALTER SEQUENCE aply.cohort_dispatch_dispatch_id_seq RENAME TO sq_cohrt_inq_cnvy_cnvy_sn;
ALTER SEQUENCE aply.doc_edit_edit_id_seq RENAME TO sq_doc_mdfcn_hstry_mdfcn_sn;
ALTER SEQUENCE com.code_set_code_set_id_seq RENAME TO sq_cd_group_cd_group_sn;
ALTER SEQUENCE com.audit_log_audit_id_seq RENAME TO sq_chg_hstry_chg_hstry_sn;
ALTER SEQUENCE aply.research_design_design_id_seq RENAME TO sq_rsch_design_rsch_design_sn;
ALTER SEQUENCE com.agent_agent_id_seq RENAME TO sq_agt_agt_sn;
ALTER SEQUENCE com.code_value_code_value_id_seq RENAME TO sq_cd_cd_sn;
ALTER SEQUENCE com.event_log_event_id_seq RENAME TO sq_evt_log_evt_sn;
ALTER SEQUENCE com.org_registry_registry_id_seq RENAME TO sq_ofcl_inst_list_ofcl_inst_sn;
ALTER SEQUENCE mtdt.attribute_attribute_id_seq RENAME TO sq_atrb_atrb_sn;
ALTER SEQUENCE mtdt.catalog_catalog_id_seq RENAME TO sq_ctlg_ctlg_sn;
ALTER SEQUENCE com.org_name_org_name_id_seq RENAME TO sq_inst_nm_list_inst_nm_sn;
ALTER SEQUENCE mtdt.data_element_element_id_seq RENAME TO sq_datst_artcl_artcl_sn;
ALTER SEQUENCE com.organization_org_id_seq RENAME TO sq_inst_inst_sn;
ALTER SEQUENCE mtdt.dataset_match_match_id_seq RENAME TO sq_datst_jgmt_jgmt_sn;
ALTER SEQUENCE mtdt.load_batch_batch_id_seq RENAME TO sq_load_bndl_load_sn;
ALTER SEQUENCE mtdt.dataset_dataset_id_seq RENAME TO sq_datst_datst_sn;
ALTER SEQUENCE mtdt.data_table_table_id_seq RENAME TO sq_datst_tbl_datst_tbl_sn;
ALTER SEQUENCE mtdt.feedback_feedback_id_seq RENAME TO sq_mdfcn_dmnd_mdfcn_dmnd_sn;
ALTER SEQUENCE mtdt.metadata_value_value_id_seq RENAME TO sq_mtdt_vl_vl_sn;
ALTER SEQUENCE mtdt.dataset_version_dataset_version_id_seq RENAME TO sq_datst_ver_datst_ver_sn;
ALTER SEQUENCE mtdt.quality_result_quality_id_seq RENAME TO sq_qlty_dgns_rslt_qlty_dgns_sn;
ALTER SEQUENCE mtdt.profile_profile_id_seq RENAME TO sq_std_ver_std_ver_sn;
ALTER SEQUENCE mtdt.source_doc_source_doc_id_seq RENAME TO sq_sou_doc_sou_doc_sn;
ALTER SEQUENCE rsch.document_document_id_seq RENAME TO sq_ltrt_ltrt_sn;
ALTER SEQUENCE rsch.researcher_researcher_id_seq RENAME TO sq_rscr_rscr_sn;
ALTER SEQUENCE rsch.researcher_rule_rule_id_seq RENAME TO sq_rscr_rul_rul_sn;
ALTER SEQUENCE srch.refresh_run_refresh_id_seq RENAME TO sq_srch_updt_hstry_updt_sn;
ALTER SEQUENCE ai.train_set_train_set_id_seq RENAME TO sq_lrn_data_lrn_data_sn;
ALTER SEQUENCE mtdt.offering_offering_id_seq RENAME TO sq_pvsn_pvsn_sn;
ALTER SEQUENCE rsch.search_query_query_id_seq RENAME TO sq_srch_cnd_srch_cnd_sn;

-- 7) 함수 · 프로시저 본문 --------------------------------------------------------
CREATE OR REPLACE FUNCTION com.org_code_ok(p_set text, p_nm text)
 RETURNS boolean
 LANGUAGE sql
 STABLE
AS $function$
    SELECT p_nm IS NULL OR EXISTS (SELECT 1 FROM com.cd v JOIN com.cd_group s USING (cd_group_sn)
                                    WHERE s.cd_group_cd = p_set AND v.cd_nm = p_nm AND (v.use_yn = 'Y'))
$function$;
CREATE OR REPLACE FUNCTION com.organization_before()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
DECLARE d int;
BEGIN
    IF NOT com.org_code_ok('ORG_TYPE', NEW.inst_type_cd) THEN RAISE EXCEPTION '기관 유형 값이 공통코드에 없음: %', NEW.inst_type_cd; END IF;
    IF NOT com.org_code_ok('ORG_FOUND', NEW.fndn_se_cd) THEN RAISE EXCEPTION '설립 구분 값이 공통코드에 없음: %', NEW.fndn_se_cd; END IF;
    IF TG_OP = 'INSERT' AND NEW.inst_cd IS NULL THEN
        SELECT coalesce(max(v.cd::int), 9) INTO d FROM com.cd v JOIN com.cd_group s USING (cd_group_sn)
         WHERE s.cd_group_cd = 'ORG_TYPE' AND v.cd_nm = NEW.inst_type_cd;
        PERFORM pg_advisory_xact_lock(hashtext('cmm.organization.org_cd'));
        SELECT (coalesce(max(inst_cd::int), d * 1000000) + 1)::text INTO NEW.inst_cd FROM com.inst
         WHERE inst_cd::int BETWEEN d * 1000000 + 1 AND d * 1000000 + 999999;
    END IF;
    RETURN NEW;
END $function$;
CREATE OR REPLACE PROCEDURE srch.build_search_doc(IN p_dataset_ids bigint[] DEFAULT NULL::bigint[])
 LANGUAGE plpgsql
AS $procedure$
BEGIN
-- 같은 버전이면 임베딩(의미검색 벡터)을 다시 계산하지 않도록 잠시 보관
CREATE TEMP TABLE IF NOT EXISTS _sd_old (pvsn_sn BIGINT, datst_ver_sn BIGINT, embd_vctr REAL[], embd_mdl_nm VARCHAR(100)) ON COMMIT DROP;
DELETE FROM _sd_old;
INSERT INTO _sd_old SELECT pvsn_sn, datst_ver_sn, embd_vctr, embd_mdl_nm FROM srch.srch_doc
 WHERE embd_vctr IS NOT NULL AND (p_dataset_ids IS NULL OR datst_sn = ANY (p_dataset_ids));
-- TRUNCATE 대신 DELETE: 갱신 중에도 다른 사용자의 조회를 막지 않음 (커밋 전까지 이전 내용이 보임)
DELETE FROM srch.srch_doc WHERE p_dataset_ids IS NULL OR datst_sn = ANY (p_dataset_ids);
INSERT INTO srch.srch_doc (pvsn_sn, datst_sn, datst_ver_sn, pvsn_cd, ttl, inst_sn, inst_nm, pvsn_type_cd, datst_se_cd, cnter_cd,
  tpc_list, kywd_list, expln_cn, artcl_info_cn, tbl_nm_cn, rmrk_cn, clct_bgng_yr, clct_end_yr, clct_prd_cn, clct_yr_list,
  aply_cnter_nm, aply_prcdr_cn, dfclt_cd, dlbr_cn, cst_cn, tbl_cnt, thss_cnt, ptn_cnt_cn, updt_orgtxt_cn, updt_tmng_nm, updt_cycle_cn, dpcn_pvsn_cnt,
  trpr_cnt, nocs, artcl_nm_cn, inq_cnt, aply_cnt, embd_vctr, embd_mdl_nm)
SELECT o.pvsn_sn, d.datst_sn, v.datst_ver_sn, o.pvsn_cd,
       srch.pick_txt(o.pvsn_sn, v.datst_ver_sn, 'DS_TITLE'),
       og.inst_sn, og.inst_nm, o.pvsn_type_cd,
       CASE WHEN o.pvsn_cd ~ '^(CD|DS)' OR o.pvsn_cd ~ '^k-([1-9]|1[0-2])$' THEN '공공' ELSE '임상' END,
       ct.cnter_cd,
       srch.pick_arr(o.pvsn_sn, v.datst_ver_sn, 'DS_THEME'),
       srch.pick_arr(o.pvsn_sn, v.datst_ver_sn, 'DS_KEYWORD'),
       srch.pick_txt(o.pvsn_sn, v.datst_ver_sn, 'DS_DESCRIPTION'),
       srch.pick_txt(o.pvsn_sn, v.datst_ver_sn, 'HDP_ITEM_INFO'),
       (SELECT string_agg(concat_ws(' ', t.tbl_eng_nm, t.tbl_korn_nm), ' ' ORDER BY t.tbl_seq) FROM mtdt.datst_tbl t WHERE t.pvsn_sn = o.pvsn_sn),
       srch.pick_txt(o.pvsn_sn, v.datst_ver_sn, 'HDP_NOTE'),
       (extract(year FROM to_date(tm.vl_ymd, 'YYYYMMDD'))::int)::text, (extract(year FROM to_date(tm.vl_end_ymd, 'YYYYMMDD'))::int)::text, tm.orgtxt_cn,
       CASE WHEN to_date(tm.vl_ymd, 'YYYYMMDD') IS NOT NULL AND to_date(tm.vl_end_ymd, 'YYYYMMDD') IS NOT NULL
            THEN ARRAY(SELECT generate_series(extract(year FROM to_date(tm.vl_ymd, 'YYYYMMDD'))::int, extract(year FROM to_date(tm.vl_end_ymd, 'YYYYMMDD'))::int)) END,
       o.aply_cnter_nm, o.aply_prcdr_cn, o.dfclt_cd, o.dlbr_cn, o.cst_cn,
       srch.pick_txt(o.pvsn_sn, v.datst_ver_sn, 'HDP_TABLE_CNT')::numeric::int,
       (SELECT count(*) FROM rsch.v_rls_ltrt p WHERE p.datst_sn = d.datst_sn),
       srch.pick_txt(o.pvsn_sn, v.datst_ver_sn, 'HDP_PATIENT_TXT'),
       lu.orgtxt_cn, lu.vl_cn,
       srch.pick_txt(o.pvsn_sn, v.datst_ver_sn, 'HDP_UPDATE_CYCLE'),
       (SELECT count(*) FROM mtdt.pvsn o2 WHERE o2.datst_sn = d.datst_sn AND o2.stts_cd = '게시'),
       coalesce(srch.pick_num(o.pvsn_sn, v.datst_ver_sn, 'DS_NUMBEROFUNIQUEINDIVIDUALS'),
                (SELECT NULLIF(regexp_replace(x, '[,\s명]', '', 'g'), '')::numeric FROM srch.pick_txt(o.pvsn_sn, v.datst_ver_sn, 'HDP_PATIENT_TXT') x
                  WHERE regexp_replace(x, '[,\s명]', '', 'g') ~ '^\d{1,12}$')),
       srch.pick_num(o.pvsn_sn, v.datst_ver_sn, 'DS_NUMBEROFRECORDS'),
       (SELECT string_agg(DISTINCT coalesce(e.col_korn_nm, e.col_nm), ' ') FROM mtdt.datst_tbl t JOIN mtdt.datst_artcl e USING (datst_tbl_sn)
         WHERE t.datst_ver_sn = v.datst_ver_sn),
       (SELECT count(*) FROM com.evt_log u WHERE u.evt_se_cd = '이용' AND u.evt_cd = 'VIEW' AND u.trgt_cn = o.pvsn_cd),
       (SELECT count(*) FROM com.evt_log u WHERE u.evt_se_cd = '이용' AND u.evt_cd = 'APPLY' AND u.trgt_cn = o.pvsn_cd),
       CASE WHEN ob.datst_ver_sn = v.datst_ver_sn THEN ob.embd_vctr END,
       CASE WHEN ob.datst_ver_sn = v.datst_ver_sn THEN ob.embd_mdl_nm END
FROM mtdt.pvsn o
LEFT JOIN _sd_old ob ON ob.pvsn_sn = o.pvsn_sn
JOIN mtdt.datst d ON d.datst_sn = o.datst_sn
JOIN mtdt.ctlg ct ON ct.ctlg_sn = o.ctlg_sn
JOIN mtdt.datst_ver v ON v.datst_ver_sn = d.now_ver_sn
JOIN com.inst og ON og.inst_sn = v.pvsn_inst_sn
LEFT JOIN LATERAL (SELECT m.* FROM mtdt.mtdt_vl m JOIN mtdt.atrb a USING (atrb_sn)
                   WHERE m.datst_ver_sn = v.datst_ver_sn AND a.atrb_cd = 'DS_TEMPORAL' AND m.orgtxt_cn IS NOT NULL
                     AND (m.pvsn_sn = o.pvsn_sn OR (m.pvsn_sn IS NULL AND (m.rprs_yn = 'Y')))
                   ORDER BY (m.pvsn_sn = o.pvsn_sn) DESC NULLS LAST LIMIT 1) tm ON TRUE
LEFT JOIN LATERAL (SELECT m.* FROM mtdt.mtdt_vl m JOIN mtdt.atrb a USING (atrb_sn)
                   WHERE m.datst_ver_sn = v.datst_ver_sn AND a.atrb_cd = 'HDP_LAST_UPDATE' AND m.orgtxt_cn IS NOT NULL
                     AND (m.pvsn_sn = o.pvsn_sn OR (m.pvsn_sn IS NULL AND (m.rprs_yn = 'Y')))
                   ORDER BY (m.pvsn_sn = o.pvsn_sn) DESC NULLS LAST LIMIT 1) lu ON TRUE
WHERE o.stts_cd = '게시' AND (p_dataset_ids IS NULL OR o.datst_sn = ANY (p_dataset_ids));
DELETE FROM _sd_old;
END $procedure$;
CREATE OR REPLACE FUNCTION srch.eval_tests()
 RETURNS TABLE(case_cd character varying, is_blocking boolean, actual_cnt integer, actual_cds text[], is_pass boolean)
 LANGUAGE sql
 STABLE
AS $function$
SELECT c.test_case_cd, (c.shtot_yn = 'Y'), r.cnt, r.cds,
       r.cnt = c.expt_nocs AND (c.expt_pvsn_cd_list IS NULL OR (r.cds @> c.expt_pvsn_cd_list AND c.expt_pvsn_cd_list @> r.cds))
FROM srch.srch_test_case c
CROSS JOIN LATERAL (SELECT count(*)::int cnt, coalesce(array_agg(s.offering_cd::text ORDER BY s.offering_cd), '{}') cds FROM srch.search_full(c.srwrd_cn) s) r
WHERE (c.use_yn = 'Y')
ORDER BY c.test_case_cd;
$function$;
CREATE OR REPLACE FUNCTION srch.fail_line(p_case text, p_cnt integer, p_cds text[])
 RETURNS text
 LANGUAGE sql
 STABLE
AS $function$
SELECT concat(c.test_case_cd, ' ''', c.srwrd_cn, ''' 기대 ', coalesce(c.expt_nocs::text, '-'), ' → 실제 ', p_cnt,
              CASE WHEN cardinality(m.a) > 0 THEN ' · 빠짐 ' || srch.short_list(m.a) END,
              CASE WHEN cardinality(x.a) > 0 THEN ' · 추가 ' || srch.short_list(x.a) END)
FROM srch.srch_test_case c
CROSS JOIN LATERAL (SELECT ARRAY(SELECT e FROM unnest(c.expt_pvsn_cd_list) e WHERE e <> ALL (coalesce(p_cds, '{}')) ORDER BY e) a) m
CROSS JOIN LATERAL (SELECT ARRAY(SELECT e FROM unnest(p_cds) e WHERE c.expt_pvsn_cd_list IS NOT NULL AND e <> ALL (c.expt_pvsn_cd_list) ORDER BY e) a) x
WHERE c.test_case_cd = p_case $function$;
CREATE OR REPLACE FUNCTION srch.fail_text(p_res jsonb)
 RETURNS text
 LANGUAGE sql
 STABLE
AS $function$
SELECT string_agg(srch.fail_line(r->>'case_cd', (r->>'actual_cnt')::int, ARRAY(SELECT jsonb_array_elements_text(r->'actual_cds'))),
                  E'\n' ORDER BY r->>'case_cd')
FROM jsonb_array_elements(p_res) r WHERE NOT (r->>'is_pass')::boolean $function$;
CREATE OR REPLACE FUNCTION srch.pick_arr(p_off bigint, p_ver bigint, p_attr text)
 RETURNS text[]
 LANGUAGE sql
 STABLE
AS $function$
  WITH c AS (SELECT m.*, coalesce(cv.cd_nm, m.vl_cn) AS v FROM mtdt.mtdt_vl m JOIN mtdt.atrb a USING (atrb_sn)
             LEFT JOIN com.cd cv ON cv.cd_sn = m.cd_sn
             WHERE m.datst_ver_sn = p_ver AND a.atrb_cd = p_attr AND coalesce(cv.cd_nm, m.vl_cn) IS NOT NULL)
  SELECT CASE WHEN EXISTS (SELECT 1 FROM c WHERE pvsn_sn = p_off)
              THEN (SELECT array_agg(v ORDER BY vl_seq) FROM c WHERE pvsn_sn = p_off)
              ELSE (SELECT array_agg(v ORDER BY vl_seq) FROM c WHERE pvsn_sn IS NULL AND (rprs_yn = 'Y')) END $function$;
CREATE OR REPLACE FUNCTION srch.pick_num(p_off bigint, p_ver bigint, p_attr text)
 RETURNS numeric
 LANGUAGE sql
 STABLE
AS $function$
  SELECT m.vl_cnt FROM mtdt.mtdt_vl m JOIN mtdt.atrb a USING (atrb_sn)
  WHERE m.datst_ver_sn = p_ver AND a.atrb_cd = p_attr AND m.vl_cnt IS NOT NULL
    AND (m.pvsn_sn = p_off OR m.pvsn_sn IS NULL)
  ORDER BY (m.pvsn_sn = p_off) DESC NULLS LAST, (m.rprs_yn = 'Y') DESC, m.vl_seq LIMIT 1 $function$;
CREATE OR REPLACE FUNCTION srch.pick_txt(p_off bigint, p_ver bigint, p_attr text)
 RETURNS text
 LANGUAGE sql
 STABLE
AS $function$
  SELECT coalesce(cv.cd_nm, og.inst_nm, m.vl_cn, m.vl_cnt::text)
  FROM mtdt.mtdt_vl m JOIN mtdt.atrb a USING (atrb_sn)
  LEFT JOIN com.cd cv ON cv.cd_sn = m.cd_sn LEFT JOIN com.inst og ON og.inst_sn = m.inst_sn
  WHERE m.datst_ver_sn = p_ver AND a.atrb_cd = p_attr AND coalesce(m.vl_cn, m.vl_cnt::text, m.cd_sn::text, m.inst_sn::text) IS NOT NULL
    AND (m.pvsn_sn = p_off OR (m.pvsn_sn IS NULL AND (m.rprs_yn = 'Y')))
  ORDER BY (m.pvsn_sn = p_off) DESC NULLS LAST, m.vl_seq LIMIT 1 $function$;
CREATE OR REPLACE PROCEDURE srch.refresh_by_offering(IN p_offering_cds text[], IN p_trigger text DEFAULT '수동'::text, IN p_by text DEFAULT CURRENT_USER)
 LANGUAGE plpgsql
AS $procedure$
DECLARE v_ids BIGINT[];
BEGIN
  SELECT array_agg(DISTINCT datst_sn) INTO v_ids FROM mtdt.pvsn WHERE pvsn_cd = ANY (p_offering_cds);
  CALL srch.refresh_search_safe(v_ids, p_trigger, p_by);
END $procedure$;
CREATE OR REPLACE PROCEDURE srch.refresh_search_doc()
 LANGUAGE sql
AS $procedure$ CALL srch.build_search_doc(NULL); $procedure$;
CREATE OR REPLACE PROCEDURE srch.refresh_search_safe(IN p_dataset_ids bigint[] DEFAULT NULL::bigint[], IN p_trigger text DEFAULT '수동'::text, IN p_by text DEFAULT CURRENT_USER, IN p_force boolean DEFAULT false)
 LANGUAGE plpgsql
AS $procedure$
DECLARE
  v_id BIGINT; v_res JSONB := '[]'; v_block INT := 0; v_fail TEXT[] := '{}'; v_pass INT := 0; v_doc INT;
  v_status TEXT := '반영'; v_err TEXT;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('srch.refresh_search'));
  INSERT INTO srch.srch_updt_hstry (scp_cn, datst_sn_list, updt_rsn_cn, stts_cd, frc_rflt_yn, rqstr_id)
  VALUES (CASE WHEN p_dataset_ids IS NULL THEN '전체' ELSE '데이터셋 ' || cardinality(p_dataset_ids) || '건' END,
          p_dataset_ids, p_trigger, '반영', CASE (p_force)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END, p_by)
  RETURNING updt_sn INTO v_id;
  BEGIN
    CALL srch.build_search_doc(p_dataset_ids);
    SELECT count(*) INTO v_doc FROM srch.srch_doc;
    SELECT coalesce(jsonb_agg(to_jsonb(e)), '[]'),
           count(*) FILTER (WHERE e.is_pass),
           count(*) FILTER (WHERE NOT e.is_pass AND e.is_blocking),
           coalesce(array_agg(e.case_cd::text) FILTER (WHERE NOT e.is_pass), '{}')
      INTO v_res, v_pass, v_block, v_fail
      FROM srch.eval_tests() e;
    IF v_block > 0 AND NOT p_force THEN
      RAISE EXCEPTION USING ERRCODE = 'HD001', MESSAGE = '차단 케이스 실패';
    END IF;
  EXCEPTION
    WHEN SQLSTATE 'HD001' THEN v_status := '보류';                      -- 만든 것만 되돌아감, 변수는 남음
    WHEN OTHERS THEN v_status := '실패'; v_err := SQLERRM;
  END;
  UPDATE srch.srch_updt_hstry SET stts_cd = v_status, end_dt = clock_timestamp(),
         srch_doc_cnt = CASE WHEN v_status = '반영' THEN v_doc END, pass_case_cnt = v_pass,
         fail_case_cnt = cardinality(v_fail), fail_case_cd_list = v_fail, fail_cn = srch.fail_text(v_res), err_cn = v_err
  WHERE updt_sn = v_id;
  IF v_status <> '반영' THEN
    PERFORM pg_notify('search_refresh', json_build_object('refresh_id', v_id, 'status', v_status, 'fail_cases', v_fail, 'error', v_err)::text);
  END IF;
END $procedure$;
CREATE OR REPLACE PROCEDURE srch.run_tests(IN p_trigger text, IN p_by text DEFAULT CURRENT_USER)
 LANGUAGE plpgsql
AS $procedure$
DECLARE v_res JSONB; v_pass INT; v_fail TEXT[];
BEGIN
  SELECT coalesce(jsonb_agg(to_jsonb(e)), '[]'), count(*) FILTER (WHERE e.is_pass),
         coalesce(array_agg(e.case_cd::text) FILTER (WHERE NOT e.is_pass), '{}')
    INTO v_res, v_pass, v_fail FROM srch.eval_tests() e;
  INSERT INTO srch.srch_updt_hstry (scp_cn, updt_rsn_cn, end_dt, stts_cd, pass_case_cnt, fail_case_cnt, fail_case_cd_list, fail_cn, rqstr_id)
  VALUES ('시험만', p_trigger, clock_timestamp(), '시험', v_pass, cardinality(v_fail), v_fail, srch.fail_text(v_res), p_by);
END $procedure$;
CREATE OR REPLACE FUNCTION srch.search_full(p_q text)
 RETURNS TABLE(offering_cd character varying, title character varying, org_nm character varying, score numeric, matched text[], same_data_cnt integer, relax_cd character varying, used_q text)
 LANGUAGE plpgsql
 STABLE
AS $function$
DECLARE v_q TEXT := lower(trim(regexp_replace(coalesce(p_q, ''), '\s+', ' ', 'g'))); v_q2 TEXT;
BEGIN
  IF v_q = '' THEN RETURN; END IF;
  RETURN QUERY SELECT s.offering_cd, s.title, s.org_nm, s.score, s.matched, s.same_data_cnt, NULL::VARCHAR, v_q
               FROM srch.search_lv1(v_q) s;
  IF FOUND THEN RETURN; END IF;
  RETURN QUERY SELECT s.offering_cd, s.title, s.org_nm, s.score, s.matched, s.same_data_cnt, '일부일치'::VARCHAR, v_q
               FROM srch.search_lv1(v_q, TRUE) s;
  IF FOUND THEN RETURN; END IF;
  v_q2 := srch.strip_suffix(v_q);
  IF v_q2 <> v_q THEN
    RETURN QUERY SELECT s.offering_cd, s.title, s.org_nm, s.score, s.matched, s.same_data_cnt, '끝말제거'::VARCHAR, v_q2
                 FROM srch.search_lv1(v_q2, TRUE) s;
  END IF;
END $function$;
CREATE OR REPLACE FUNCTION srch.search_lv1(p_q text, p_any boolean DEFAULT false)
 RETURNS TABLE(offering_cd character varying, title character varying, org_nm character varying, score numeric, matched text[], same_data_cnt integer)
 LANGUAGE sql
 STABLE
AS $function$
WITH w AS (SELECT srch_artcl_cd, wgvl_scr FROM srch.srch_wgvl),
toks AS (SELECT DISTINCT t FROM unnest(regexp_split_to_array(lower(trim(p_q)), '\s+')) t WHERE t <> ''),
d AS (SELECT s.*,
        lower(s.ttl) f_title,
        lower(coalesce(s.inst_nm,'') || ' ' || coalesce((SELECT string_agg(n.inst_nm, ' ') FROM com.inst_nm_list n WHERE n.inst_sn = s.inst_sn AND (n.srch_use_yn = 'Y')), '')) f_org,
        lower(coalesce(array_to_string(s.kywd_list, ', '), '')) f_kw,
        lower(coalesce(s.expln_cn, '') || ' ' || coalesce(s.artcl_info_cn, '')) f_desc,
        lower(concat_ws(' ', s.pvsn_cd, s.inst_nm, s.ttl, s.pvsn_type_cd, array_to_string(s.kywd_list, ', '), s.clct_prd_cn, s.rmrk_cn,
                        s.expln_cn, s.artcl_info_cn, s.tbl_nm_cn, array_to_string(s.clct_yr_list, ' '))) base
      FROM srch.srch_doc s),
h AS (SELECT d.*, base || ' ' || regexp_replace(base, '\s+', '', 'g') f_all FROM d),
x AS (SELECT h.pvsn_cd, h.ttl, h.inst_nm, h.dpcn_pvsn_cnt, h.updt_tmng_nm, t.t,
        CASE WHEN strpos(f_title, t.t) > 0 THEN 'title' WHEN strpos(f_org, t.t) > 0 THEN 'org' WHEN strpos(f_kw, t.t) > 0 THEN 'keywords'
             WHEN strpos(f_desc, t.t) > 0 THEN 'description' WHEN strpos(f_all, t.t) > 0 THEN 'others' END AS fld
      FROM h CROSS JOIN toks t)
SELECT x.pvsn_cd, x.ttl, x.inst_nm, sum(w.wgvl_scr), array_agg(DISTINCT x.fld), x.dpcn_pvsn_cnt
FROM x LEFT JOIN w ON w.srch_artcl_cd = x.fld
GROUP BY x.pvsn_cd, x.ttl, x.inst_nm, x.dpcn_pvsn_cnt, x.updt_tmng_nm
HAVING (NOT p_any AND count(*) FILTER (WHERE x.fld IS NULL) = 0) OR (p_any AND count(x.fld) > 0)
ORDER BY 4 DESC, regexp_replace(coalesce(x.updt_tmng_nm, ''), '[^0-9]', '', 'g') DESC, 2, 1;
$function$;
CREATE OR REPLACE FUNCTION srch.short_list(p text[])
 RETURNS text
 LANGUAGE sql
 IMMUTABLE
AS $function$
SELECT array_to_string(p[1:10], ', ') || CASE WHEN cardinality(p) > 10 THEN ' 외 ' || (cardinality(p) - 10) || '건' ELSE '' END $function$;
CREATE OR REPLACE FUNCTION srch.strip_suffix(p_q text)
 RETURNS text
 LANGUAGE plpgsql
 IMMUTABLE
AS $function$
DECLARE t TEXT; x TEXT; w TEXT; v_out TEXT[] := '{}';
BEGIN
  FOREACH t IN ARRAY regexp_split_to_array(lower(trim(coalesce(p_q, ''))), '\s+') LOOP
    CONTINUE WHEN t = '';
    x := CASE WHEN char_length(t) > 2
              THEN regexp_replace(t, '(에서|으로|에게|이며|이고|은|는|이|가|을|를|의|에|로|와|과|도|만)$', '') ELSE t END;
    FOREACH w IN ARRAY ARRAY['데이터', '자료', 'db', '정보', '현황'] LOOP
      IF right(x, char_length(w)) = w AND char_length(x) > char_length(w) + 1 THEN
        x := left(x, char_length(x) - char_length(w));
      END IF;
    END LOOP;
    v_out := v_out || coalesce(nullif(x, ''), t);
  END LOOP;
  RETURN array_to_string(v_out, ' ');
END $function$;

-- 8) 뷰 다시 만들기 ------------------------------------------------------------
CREATE VIEW mtdt.v_nocs (pvsn_cnt, datst_cnt, bndl_datst_cnt) AS
 SELECT ( SELECT count(*) AS count
           FROM mtdt.pvsn
          WHERE pvsn.stts_cd::text = '게시'::text) AS offering_cnt,
    ( SELECT count(*) AS count
           FROM mtdt.datst d
          WHERE d.oper_stts_cd::text = '운영'::text AND (d.datst_knd_cd::text = ANY (ARRAY['단일'::character varying::text, '연도판'::character varying::text, '구성'::character varying::text]))) AS dataset_leaf_cnt,
    ( SELECT count(*) AS count
           FROM mtdt.datst d
          WHERE d.datst_knd_cd::text = ANY (ARRAY['시리즈'::character varying::text, '컬렉션'::character varying::text])) AS dataset_group_cnt;
CREATE VIEW mtdt.v_stsf_prst (rqt_level_cd, atrb_cd, korn_nm, datst_cnt, inpt_datst_cnt, inpt_psblty_datst_cnt, orgnl_need_datst_cnt) AS
 SELECT pa.rqt_level_cd,
    a.atrb_cd,
    a.korn_nm,
    count(DISTINCT d.datst_sn) AS dataset_cnt,
    count(DISTINCT d.datst_sn) FILTER (WHERE COALESCE(m.vl_cn, m.vl_cnt::text, to_date(m.vl_ymd, 'YYYYMMDD')::text, m.vl_url_addr::text, m.cd_sn::text, m.inst_sn::text) IS NOT NULL) AS filled_cnt,
    count(DISTINCT d.datst_sn) FILTER (WHERE m.stsf_stts_cd::text = ANY (ARRAY['확보'::character varying::text, '유추 가능'::character varying::text, '룰 정의'::character varying::text])) AS fillable_cnt,
    count(DISTINCT d.datst_sn) FILTER (WHERE m.stsf_stts_cd::text = '원본 필요'::text) AS need_source_cnt
   FROM mtdt.std_ver_atrb pa
     JOIN mtdt.std_ver pv ON pv.std_ver_sn = pa.std_ver_sn AND pv.stts_cd::text = '적용'::text
     JOIN mtdt.atrb a ON a.atrb_sn = pa.atrb_sn AND a.strg_pstn_cd::text = 'VALUE'::text
     CROSS JOIN mtdt.datst d
     LEFT JOIN mtdt.mtdt_vl m ON m.atrb_sn = a.atrb_sn AND m.datst_ver_sn = d.now_ver_sn
  WHERE (d.datst_knd_cd::text = ANY (ARRAY['단일'::character varying::text, '연도판'::character varying::text, '구성'::character varying::text])) AND d.oper_stts_cd::text = '운영'::text
  GROUP BY pa.rqt_level_cd, a.atrb_cd, a.korn_nm, pa.indct_seq
  ORDER BY pa.indct_seq;
CREATE VIEW mtdt.v_vl_inq (datst_cd, pvsn_cd, datst_ver_sn, ver_seq, ver_stts_cd, atrb_cd, cls_cd, korn_nm, vl_seq, indct_vl_cn, orgtxt_cn, vl_src_cd, stsf_stts_cd, rprs_yn, rvw_stts_cd, vl_sn) AS
 SELECT d.datst_cd,
    o.pvsn_cd,
    v.datst_ver_sn,
    v.ver_seq,
    v.stts_cd AS version_status,
    a.atrb_cd,
    a.cls_cd,
    a.korn_nm,
    m.vl_seq,
    COALESCE(cv.cd_nm, og.inst_nm, m.vl_cn::character varying, TRIM(TRAILING '.'::text FROM TRIM(TRAILING '0'::text FROM m.vl_cnt::text))::character varying, (to_date(m.vl_ymd, 'YYYYMMDD')::text || COALESCE(' ~ '::text || to_date(m.vl_end_ymd, 'YYYYMMDD')::text, ''::text))::character varying, m.vl_url_addr) AS value_disp,
    m.orgtxt_cn,
    m.vl_src_cd,
    m.stsf_stts_cd,
    m.rprs_yn,
    m.rvw_stts_cd,
    m.vl_sn
   FROM mtdt.mtdt_vl m
     JOIN mtdt.datst_ver v USING (datst_ver_sn)
     JOIN mtdt.datst d ON d.datst_sn = v.datst_sn
     JOIN mtdt.atrb a USING (atrb_sn)
     LEFT JOIN mtdt.pvsn o ON o.pvsn_sn = m.pvsn_sn
     LEFT JOIN com.cd cv ON cv.cd_sn = m.cd_sn
     LEFT JOIN com.inst og ON og.inst_sn = m.inst_sn;
CREATE VIEW rsch.v_rls_ltrt (datst_sn, lnkg_level_cd, pvsn_sn, ltrt_sn, src_cd, src_idntf_no, doc_type_cd, ttl, abst_cn, ispl_nm, pblcn_yr, pblcn_ymd, doi_no, url_addr, lang_cd, kywd_list, pblsg_type_list, rcntt_yn, aut_cnt, embd_vctr, embd_mdl_nm, etc_src_idntf_no_list, clct_dt, eng_ttl) AS
 SELECT dd.datst_sn,
    dd.lnkg_level_cd,
    dd.pvsn_sn,
    d.ltrt_sn,
    d.src_cd,
    d.src_idntf_no,
    d.doc_type_cd,
    d.ttl,
    d.abst_cn,
    d.ispl_nm,
    d.pblcn_yr,
    d.pblcn_ymd,
    d.doi_no,
    d.url_addr,
    d.lang_cd,
    d.kywd_list,
    d.pblsg_type_list,
    d.rcntt_yn,
    d.aut_cnt,
    d.embd_vctr,
    d.embd_mdl_nm,
    d.etc_src_idntf_no_list,
    d.clct_dt,
    d.eng_ttl
   FROM rsch.datst_ltrt dd
     JOIN rsch.ltrt d USING (ltrt_sn)
  WHERE dd.jgmt_cd::text = '확인'::text AND COALESCE(dd.aprv_cd, ''::character varying)::text <> '반려'::text AND NOT (d.rcntt_yn = 'Y');
CREATE VIEW srch.v_updt_hldof (updt_sn, bgng_dt, scp_cn, updt_rsn_cn, stts_cd, fail_case_cd_list, fail_cn, err_cn) AS
 SELECT updt_sn,
    bgng_dt,
    scp_cn,
    updt_rsn_cn,
    stts_cd,
    fail_case_cd_list,
    fail_cn,
    err_cn
   FROM srch.srch_updt_hstry r
  WHERE (stts_cd::text = ANY (ARRAY['보류'::character varying::text, '실패'::character varying::text])) AND prcs_dt IS NULL;
DO $g$ DECLARE r record; BEGIN
  FOR r IN SELECT g.*, x.n FROM _v0011_grant g JOIN (VALUES ('meta.v_count', 'mtdt.v_nocs'), ('meta.v_fill_rate', 'mtdt.v_stsf_prst'), ('meta.v_value', 'mtdt.v_vl_inq'), ('rsch.v_public_document', 'rsch.v_rls_ltrt'), ('srch.v_refresh_hold', 'srch.v_updt_hldof')) x(o, n) ON x.o = g.obj LOOP
    EXECUTE format('GRANT %s ON %s TO %I', r.privilege_type, r.n, r.grantee);
  END LOOP;
END $g$;

-- 9) 코멘트 (한글명 — 기존 설명) -----------------------------------------------
COMMENT ON SCHEMA ai IS '인공지능';
COMMENT ON SCHEMA aply IS '신청';
COMMENT ON SCHEMA com IS '공통';
COMMENT ON SCHEMA mtdt IS '메타데이터';
COMMENT ON SCHEMA rsch IS '연구';
COMMENT ON SCHEMA srch IS '검색';
COMMENT ON TABLE ai.clot_log IS '호출 로그 — 지연시간·오류율·대체 비율 산출 (SFR-006). 연결 점검도 여기에';
COMMENT ON COLUMN ai.clot_log.clot_sn IS '호출 일련번호';
COMMENT ON COLUMN ai.clot_log.task_mdl_cd IS '업무 모델 코드';
COMMENT ON COLUMN ai.clot_log.mdl_lnkg_cd IS '모델 연결 코드';
COMMENT ON COLUMN ai.clot_log.inpt_ltr_cnt IS '입력 문자 수';
COMMENT ON COLUMN ai.clot_log.otpt_ltr_cnt IS '출력 문자 수';
COMMENT ON COLUMN ai.clot_log.inpt_tkn_cnt IS '입력 토큰 수';
COMMENT ON COLUMN ai.clot_log.otpt_tkn_cnt IS '출력 토큰 수';
COMMENT ON COLUMN ai.clot_log.prcs_nocs IS '처리 건수 (임베딩 묶음)';
COMMENT ON COLUMN ai.clot_log.rspns_hr_ms IS '응답 시간 밀리초';
COMMENT ON COLUMN ai.clot_log.scs_yn IS '성공 여부';
COMMENT ON COLUMN ai.clot_log.err_cn IS '오류 내용';
COMMENT ON COLUMN ai.clot_log.lnkg_rnk IS '연결 순위 (0 = 주력)';
COMMENT ON COLUMN ai.clot_log.task_se_nm IS '업무 구분 명';
COMMENT ON COLUMN ai.clot_log.task_trgt_sn IS '업무 대상 일련번호';
COMMENT ON COLUMN ai.clot_log.clot_dt IS '호출 일시';
COMMENT ON TABLE ai.mdl_lnkg IS '모델 연결 — 실제 호출 대상 모델 (NVIDIA·Gemini·사내 서버). 키는 .env 이름만';
COMMENT ON COLUMN ai.mdl_lnkg.mdl_lnkg_cd IS '모델 연결 코드 (nv:nemotron-3.5-super-120b …)';
COMMENT ON COLUMN ai.mdl_lnkg.splr_cd IS '공급자 코드';
COMMENT ON COLUMN ai.mdl_lnkg.mdl_nm IS '모델 명';
COMMENT ON COLUMN ai.mdl_lnkg.mdl_knd_cd IS '모델 종류 코드 — 종류: chat / embed / rerank';
COMMENT ON COLUMN ai.mdl_lnkg.url_addr IS 'URL 주소';
COMMENT ON COLUMN ai.mdl_lnkg.cert_vrbl_nm IS '인증 변수 명';
COMMENT ON COLUMN ai.mdl_lnkg.stts_cd IS '상태 코드';
COMMENT ON COLUMN ai.mdl_lnkg.vctr_dim_cnt IS '벡터 차원 수 (embed)';
COMMENT ON COLUMN ai.mdl_lnkg.rmrk_cn IS '비고 내용';
COMMENT ON COLUMN ai.mdl_lnkg.last_chck_dt IS '최종 점검 일시';
COMMENT ON COLUMN ai.mdl_lnkg.last_chck_scs_yn IS '최종 점검 성공 여부';
COMMENT ON COLUMN ai.mdl_lnkg.last_chck_rspns_ms IS '최종 점검 응답 밀리초';
COMMENT ON COLUMN ai.mdl_lnkg.last_chck_rslt_cn IS '최종 점검 결과 내용';
COMMENT ON COLUMN ai.mdl_lnkg.reg_dt IS '등록 일시';
COMMENT ON TABLE ai.task_mdl IS '업무 모델 — 업무 단위 AI(논문 검수 · 연구설계 · 검색 임베딩 …)와 연결 순서(chain). 변경 이력은 com.chg_hstry';
COMMENT ON COLUMN ai.task_mdl.task_mdl_cd IS '업무 모델 코드 (paper-review …)';
COMMENT ON COLUMN ai.task_mdl.mdl_nm IS '모델 명';
COMMENT ON COLUMN ai.task_mdl.prps_cn IS '목적 내용';
COMMENT ON COLUMN ai.task_mdl.aplcn_scp_cn IS '적용 범위 내용 (요구사항 ID)';
COMMENT ON COLUMN ai.task_mdl.mdl_type_cd IS '모델 유형 코드';
COMMENT ON COLUMN ai.task_mdl.ver_nm IS '버전 명';
COMMENT ON COLUMN ai.task_mdl.stts_cd IS '상태 코드';
COMMENT ON COLUMN ai.task_mdl.lnkg_seq_list IS '연결 순서 목록 (ai.mdl_lnkg, 앞이 주력)';
COMMENT ON COLUMN ai.task_mdl.clot_stng_cn IS '호출 설정 내용 (temperature · max_tokens — 추론형 모델은 생각에도 토큰을 써서 넉넉히: 논문 검수 4000)';
COMMENT ON COLUMN ai.task_mdl.expln_cn IS '설명 내용';
COMMENT ON COLUMN ai.task_mdl.mdfcn_dt IS '수정 일시';
COMMENT ON TABLE ai.lrn_data IS '학습 자료 — 예: 논문 판정 검증 세트(의정원 판정), AI 문구 수정 기록 묶음 (SFR-006)';
COMMENT ON COLUMN ai.lrn_data.lrn_data_sn IS '학습 자료 일련번호';
COMMENT ON COLUMN ai.lrn_data.lrn_data_nm IS '학습 자료 명';
COMMENT ON COLUMN ai.lrn_data.prps_cn IS '목적 내용 (학습 / 평가)';
COMMENT ON COLUMN ai.lrn_data.task_mdl_cd IS '업무 모델 코드 (FK)';
COMMENT ON COLUMN ai.lrn_data.src_cn IS '출처 내용';
COMMENT ON COLUMN ai.lrn_data.nocs IS '건수';
COMMENT ON COLUMN ai.lrn_data.artcl_cn IS '항목 내용 (작은 세트만, 큰 세트는 파일 위치)';
COMMENT ON COLUMN ai.lrn_data.qlty_cn IS '품질 내용';
COMMENT ON COLUMN ai.lrn_data.reg_dt IS '등록 일시';
COMMENT ON TABLE aply.utztn_aply IS '이용 신청 — 신청 1건. 신청 대상(제공 · 그 시점 버전)은 aply.aply_trgt';
COMMENT ON COLUMN aply.utztn_aply.aply_sn IS '신청 일련번호';
COMMENT ON COLUMN aply.utztn_aply.aply_type_cd IS '신청 유형 코드 — 신청 유형(지원 사업): 중개포털 / AI바우처 / 테스트베드 — 신청 문서 서식(doc_template.aplcn_trgt_cn)을 고르는 기준';
COMMENT ON COLUMN aply.utztn_aply.aplcnt_nm IS '신청자 명';
COMMENT ON COLUMN aply.utztn_aply.ogdp_cn IS '소속 내용';
COMMENT ON COLUMN aply.utztn_aply.ttl IS '제목';
COMMENT ON COLUMN aply.utztn_aply.prps_cn IS '목적 내용';
COMMENT ON COLUMN aply.utztn_aply.rsch_design_sn IS '연구 설계 일련번호 (FK)';
COMMENT ON COLUMN aply.utztn_aply.cohrt_inq_sn IS '코호트 조회 일련번호 (FK)';
COMMENT ON COLUMN aply.utztn_aply.pvsn_mth_cd IS '제공 방식 코드 (반출 / 원격분석 / 결과 반출 …)';
COMMENT ON COLUMN aply.utztn_aply.stts_cd IS '상태 코드';
COMMENT ON COLUMN aply.utztn_aply.sbmsn_dt IS '제출 일시';
COMMENT ON COLUMN aply.utztn_aply.reg_dt IS '등록 일시';
COMMENT ON COLUMN aply.utztn_aply.mdfcn_dt IS '수정 일시';
COMMENT ON TABLE aply.aply_doc IS '신청 문서 — 저장할 때마다 버전 1행, 현재본은 now_yn';
COMMENT ON COLUMN aply.aply_doc.aply_doc_sn IS '신청 문서 일련번호';
COMMENT ON COLUMN aply.aply_doc.aply_sn IS '신청 일련번호 (FK)';
COMMENT ON COLUMN aply.aply_doc.tmplt_cd IS '서식 코드 (FK)';
COMMENT ON COLUMN aply.aply_doc.tmplt_ver_seq IS '서식 버전 순서';
COMMENT ON COLUMN aply.aply_doc.doc_type_cd IS '문서 유형 코드';
COMMENT ON COLUMN aply.aply_doc.ver_seq IS '버전 순서';
COMMENT ON COLUMN aply.aply_doc.now_yn IS '현재 여부';
COMMENT ON COLUMN aply.aply_doc.sect_cn IS '섹션 내용';
COMMENT ON COLUMN aply.aply_doc.qtn_ltrt_sn_list IS '인용 문헌 일련번호 목록 (rsch.ltrt)';
COMMENT ON COLUMN aply.aply_doc.otsd_qtn_cn IS '외부 인용 내용';
COMMENT ON COLUMN aply.aply_doc.memo_cn IS '메모 내용';
COMMENT ON COLUMN aply.aply_doc.reg_dt IS '등록 일시';
COMMENT ON TABLE aply.aply_hstry IS '신청 이력 — 상태가 바뀔 때마다 1행 (신청자 · 담당자 화면의 진행 내역). 공통 변경 이력과 따로 둠';
COMMENT ON COLUMN aply.aply_hstry.aply_hstry_sn IS '신청 이력 일련번호';
COMMENT ON COLUMN aply.aply_hstry.aply_sn IS '신청 일련번호 (FK)';
COMMENT ON COLUMN aply.aply_hstry.stts_cd IS '상태 코드';
COMMENT ON COLUMN aply.aply_hstry.memo_cn IS '메모 내용';
COMMENT ON COLUMN aply.aply_hstry.chnrg_id IS '변경자 아이디';
COMMENT ON COLUMN aply.aply_hstry.chg_dt IS '변경 일시';
COMMENT ON TABLE aply.aply_trgt IS '신청 대상 — 신청 × 제공 1행. 신청은 창구 단위(신청 절차 · 기관이 창구마다 다름)라 제공으로 기록하고, 그 시점 데이터셋 버전을 함께 남김';
COMMENT ON COLUMN aply.aply_trgt.aply_sn IS '신청 일련번호 (FK)';
COMMENT ON COLUMN aply.aply_trgt.pvsn_sn IS '제공 일련번호 (FK)';
COMMENT ON COLUMN aply.aply_trgt.datst_ver_sn IS '데이터셋 버전 일련번호 (FK)';
COMMENT ON TABLE aply.cohrt_inq_cnvy IS '코호트 조회 전달 — 질의 1건 × Agent 1곳 = 1행. 결과는 건수(집계)만';
COMMENT ON COLUMN aply.cohrt_inq_cnvy.cnvy_sn IS '전달 일련번호';
COMMENT ON COLUMN aply.cohrt_inq_cnvy.cohrt_inq_sn IS '코호트 조회 일련번호 (FK)';
COMMENT ON COLUMN aply.cohrt_inq_cnvy.agt_sn IS '에이전트 일련번호 (FK)';
COMMENT ON COLUMN aply.cohrt_inq_cnvy.stts_cd IS '상태 코드 — 상태: 대기 / 전송 / 완료 / 실패';
COMMENT ON COLUMN aply.cohrt_inq_cnvy.trsm_dt IS '전송 일시';
COMMENT ON COLUMN aply.cohrt_inq_cnvy.cmptn_dt IS '완료 일시';
COMMENT ON COLUMN aply.cohrt_inq_cnvy.req_ms IS '소요 밀리초';
COMMENT ON COLUMN aply.cohrt_inq_cnvy.rslt_cn IS '결과 내용 (건수)';
COMMENT ON COLUMN aply.cohrt_inq_cnvy.err_cn IS '오류 내용';
COMMENT ON TABLE aply.cohrt_inq IS '코호트 조회 (Lv3) — 대상자 조건(표준 개념) → 병원별 Agent에 전달해 건수만 받음';
COMMENT ON COLUMN aply.cohrt_inq.cohrt_inq_sn IS '코호트 조회 일련번호';
COMMENT ON COLUMN aply.cohrt_inq.rsch_design_sn IS '연구 설계 일련번호 (FK, 없으면 단독 질의)';
COMMENT ON COLUMN aply.cohrt_inq.orgtxt_cnd_cn IS '원문 조건 내용';
COMMENT ON COLUMN aply.cohrt_inq.cnd_cn IS '조건 내용 (표준 개념)';
COMMENT ON COLUMN aply.cohrt_inq.expn_cnd_cn IS '확장 조건 내용 (com.cd 상위 코드를 따라 재귀 조회)';
COMMENT ON COLUMN aply.cohrt_inq.rqstr_id IS '요청자 아이디';
COMMENT ON COLUMN aply.cohrt_inq.reg_dt IS '등록 일시';
COMMENT ON TABLE aply.doc_mdfcn_hstry IS '문서 수정 이력 — AI 추천 문구를 연구자가 고친 결과 (다음 작성 예시·품질 지표·학습 데이터, SFR-008)';
COMMENT ON COLUMN aply.doc_mdfcn_hstry.mdfcn_sn IS '수정 일련번호';
COMMENT ON COLUMN aply.doc_mdfcn_hstry.aply_doc_sn IS '신청 문서 일련번호 (FK)';
COMMENT ON COLUMN aply.doc_mdfcn_hstry.sect_nm IS '섹션 명';
COMMENT ON COLUMN aply.doc_mdfcn_hstry.ai_rcmdtn_cn IS 'AI 추천 내용';
COMMENT ON COLUMN aply.doc_mdfcn_hstry.last_cn IS '최종 내용';
COMMENT ON COLUMN aply.doc_mdfcn_hstry.mdfcn_rt IS '수정 비율';
COMMENT ON COLUMN aply.doc_mdfcn_hstry.clot_sn IS '호출 일련번호 (ai.clot_log)';
COMMENT ON COLUMN aply.doc_mdfcn_hstry.reg_dt IS '등록 일시';
COMMENT ON TABLE aply.doc_tmplt IS '문서 서식 — 연구계획서·심의신청서 등 섹션 구성';
COMMENT ON COLUMN aply.doc_tmplt.tmplt_cd IS '서식 코드';
COMMENT ON COLUMN aply.doc_tmplt.tmplt_nm IS '서식 명';
COMMENT ON COLUMN aply.doc_tmplt.doc_type_cd IS '문서 유형 코드';
COMMENT ON COLUMN aply.doc_tmplt.aplcn_trgt_cn IS '적용 대상 내용';
COMMENT ON COLUMN aply.doc_tmplt.sect_cn IS '섹션 내용';
COMMENT ON COLUMN aply.doc_tmplt.ver_seq IS '버전 순서';
COMMENT ON COLUMN aply.doc_tmplt.mdfcn_dt IS '수정 일시';
COMMENT ON TABLE aply.rsch_design IS '연구 설계 (SFR-013) — 연구 의도 → 대상군·비교군·대조군 조건. 코호트 질의로 모수 확인';
COMMENT ON COLUMN aply.rsch_design.rsch_design_sn IS '연구 설계 일련번호';
COMMENT ON COLUMN aply.rsch_design.rsch_prps_cn IS '연구 목적 내용 (자연어)';
COMMENT ON COLUMN aply.rsch_design.design_cn IS '설계 내용 (군별 조건)';
COMMENT ON COLUMN aply.rsch_design.vrfc_rslt_cn IS '검증 결과 내용 (가드레일)';
COMMENT ON COLUMN aply.rsch_design.trgt_scl_cn IS '대상 규모 내용';
COMMENT ON COLUMN aply.rsch_design.clot_sn IS '호출 일련번호 (ai.clot_log)';
COMMENT ON COLUMN aply.rsch_design.rgtr_id IS '등록자 아이디';
COMMENT ON COLUMN aply.rsch_design.reg_dt IS '등록 일시';
COMMENT ON COLUMN aply.rsch_design.mdfcn_dt IS '수정 일시';
COMMENT ON TABLE com.agt IS '에이전트 — 병원에 설치한 배포 SW. 메타데이터(항목정의서 · 프로파일)를 보내고 코호트 질의에 건수로 답함';
COMMENT ON COLUMN com.agt.agt_sn IS '에이전트 일련번호';
COMMENT ON COLUMN com.agt.inst_sn IS '기관 일련번호 (FK)';
COMMENT ON COLUMN com.agt.agt_cd IS '에이전트 코드 (병원별로 정함)';
COMMENT ON COLUMN com.agt.cert_hash_no IS '인증 해시 번호 — 원문은 저장하지 않음, 잃어버리면 재발급';
COMMENT ON COLUMN com.agt.agt_ver_nm IS '에이전트 버전 명';
COMMENT ON COLUMN com.agt.ctlg_sn IS '카탈로그 일련번호 (mtdt.ctlg)';
COMMENT ON COLUMN com.agt.last_lnkg_idnty_dt IS '최종 연결 확인 일시';
COMMENT ON COLUMN com.agt.stts_cd IS '상태 코드 — 상태: 대기 / 정상 / 끊김 / 중지';
COMMENT ON COLUMN com.agt.reg_dt IS '등록 일시';
COMMENT ON TABLE com.chg_hstry IS '변경 이력 — 속성 정의 · 데이터셋 · 제공 · 값 · 상태 변경, AI 모델 배포 · 중지, 항목정의서 개정, 민감정보 검수를 한 곳에 (변경 전후 · 사유 · 수정자 · 일시)';
COMMENT ON COLUMN com.chg_hstry.chg_hstry_sn IS '변경 이력 일련번호';
COMMENT ON COLUMN com.chg_hstry.trgt_tbl_nm IS '대상 테이블 명 (예: mtdt.mtdt_vl)';
COMMENT ON COLUMN com.chg_hstry.trgt_sn IS '대상 일련번호';
COMMENT ON COLUMN com.chg_hstry.artcl_nm IS '항목 명 (행 전체면 NULL)';
COMMENT ON COLUMN com.chg_hstry.chg_se_cd IS '변경 구분 코드 — 변경 구분: 등록 / 수정 / 삭제 / 상태변경';
COMMENT ON COLUMN com.chg_hstry.chg_bfr_cn IS '변경 이전 내용 (JSON)';
COMMENT ON COLUMN com.chg_hstry.chg_aftr_cn IS '변경 이후 내용 (JSON)';
COMMENT ON COLUMN com.chg_hstry.chg_rsn_cn IS '변경 사유 내용';
COMMENT ON COLUMN com.chg_hstry.mdfcn_dmnd_sn IS '수정 요청 일련번호 (mtdt.mdfcn_dmnd)';
COMMENT ON COLUMN com.chg_hstry.chnrg_id IS '변경자 아이디';
COMMENT ON COLUMN com.chg_hstry.chg_dt IS '변경 일시';
COMMENT ON TABLE com.cd_group IS '코드 그룹 — 선택지 목록 하나 (공통코드 그룹). 출처 · 버전 · 관리 기관도 여기에. 예: 제공유형, 주제 분류, KCD-8 진단, K-CURE 성별코드';
COMMENT ON COLUMN com.cd_group.cd_group_sn IS '코드 그룹 일련번호';
COMMENT ON COLUMN com.cd_group.cd_group_cd IS '코드 그룹 코드 (예: PROVIDER_TYPE, THEME, KCD, SEARCH_TERM, STD_TERM)';
COMMENT ON COLUMN com.cd_group.cd_group_nm IS '코드 그룹 명';
COMMENT ON COLUMN com.cd_group.src_type_cd IS '출처 유형 코드 — 출처 유형: PORTAL(운영 코드) / LV1_VOCAB(메타데이터 어휘) / LV2_CODE(항목정의서 코드) / EXTERNAL(외부 표준)';
COMMENT ON COLUMN com.cd_group.src_nm IS '출처 명 (포털 코드 · HealthDCAT-KR · KCD · K-CURE 공통코드 · OMOP)';
COMMENT ON COLUMN com.cd_group.ver_nm IS '버전 명 (예: KCD-8, 260715)';
COMMENT ON COLUMN com.cd_group.mng_inst_sn IS '관리 기관 일련번호 (FK)';
COMMENT ON COLUMN com.cd_group.src_cn IS '출처 내용 (정의서 C-01, 원문 URL, 코드정의서 파일명)';
COMMENT ON COLUMN com.cd_group.orgtxt_cd_id IS '원문 코드 아이디 (Lv2)';
COMMENT ON TABLE com.cd IS '코드 — 그룹 안의 선택지 (공통코드). 상위 코드 칸으로 계층 — 하위 전체는 재귀 조회(WITH RECURSIVE)로 찾음. 판정 단어(jgmt_word_list)로 자동 분류';
COMMENT ON COLUMN com.cd.cd_sn IS '코드 일련번호';
COMMENT ON COLUMN com.cd.cd_group_sn IS '코드 그룹 일련번호 (FK)';
COMMENT ON COLUMN com.cd.cd IS '코드';
COMMENT ON COLUMN com.cd.cd_nm IS '코드 명';
COMMENT ON COLUMN com.cd.indct_nm IS '표시 명 (제공유형 공통 → ''단독'', 정의서 C-01)';
COMMENT ON COLUMN com.cd.up_cd_sn IS '상위 코드 일련번호 (주제 분류·KCD 계층 — 코호트 "당뇨 전체"는 이 칸을 따라 재귀 조회)';
COMMENT ON COLUMN com.cd.jgmt_word_list IS '판정 단어 목록 (주제 분류 C-06)';
COMMENT ON COLUMN com.cd.eng_nm IS '영문 명 (외부 표준 개념명)';
COMMENT ON COLUMN com.cd.synm_list IS '동의어 목록 (검색 사전 · 개념 동의어)';
COMMENT ON COLUMN com.cd.dmn_cd IS '도메인 코드 (진단·약물·검사 …, 외부 표준)';
COMMENT ON COLUMN com.cd.unit_nm IS '단위 명 (검사 항목)';
COMMENT ON COLUMN com.cd.col_ptrn_list IS '컬럼 패턴 목록 (표준용어 → 항목 자동 매칭)';
COMMENT ON COLUMN com.cd.bndl_yn IS '묶음 여부 — 그 자체로는 기록되지 않고 하위 코드 전체를 뜻함 (예: 스타틴 계열, ATC C10AA). 조건에 쓰면 하위를 항상 포함';
COMMENT ON COLUMN com.cd.sort_seq IS '정렬 순서';
COMMENT ON COLUMN com.cd.use_yn IS '사용 여부';
COMMENT ON TABLE com.evt_log IS '이벤트 로그 — 화면 이용(U-01) · 기관 연계 실행 · 문서 활용을 한 표에. 개인정보 없음';
COMMENT ON COLUMN com.evt_log.evt_sn IS '이벤트 일련번호';
COMMENT ON COLUMN com.evt_log.evt_se_cd IS '이벤트 구분 코드';
COMMENT ON COLUMN com.evt_log.evt_cd IS '이벤트 코드 (C-13 기능명, Agent 동기화 등)';
COMMENT ON COLUMN com.evt_log.trgt_cn IS '대상 내용 (데이터셋ID·PMID·기관코드)';
COMMENT ON COLUMN com.evt_log.srwrd_cn IS '검색어 내용';
COMMENT ON COLUMN com.evt_log.vstr_se_cd IS '방문자 구분 코드 — 방문자 구분값(무작위) 또는 Agent 코드';
COMMENT ON COLUMN com.evt_log.stts_cd IS '상태 코드 (연계: 성공·실패)';
COMMENT ON COLUMN com.evt_log.nocs IS '건수 (연계)';
COMMENT ON COLUMN com.evt_log.trsm_cpct IS '전송 용량 (연계)';
COMMENT ON COLUMN com.evt_log.msg_cn IS '메시지 내용';
COMMENT ON COLUMN com.evt_log.ocrn_dt IS '발생 일시';
COMMENT ON TABLE com.inst_nm_list IS '기관 명 목록 — 표기(화면 이름) · 공식(공식 목록 이름) · 줄임말 · 표기변형 · 옛이름 · 영문을 한 표에. 자료의 기관명을 기관으로 연결하고 검색어를 맞출 때 씀';
COMMENT ON COLUMN com.inst_nm_list.inst_nm_sn IS '기관 명 일련번호';
COMMENT ON COLUMN com.inst_nm_list.inst_sn IS '기관 일련번호 (FK)';
COMMENT ON COLUMN com.inst_nm_list.inst_nm IS '기관 명 (전체에서 유일 — 같은 이름이 두 기관을 가리키지 않게)';
COMMENT ON COLUMN com.inst_nm_list.nm_type_cd IS '명 유형 코드 — 표기(화면 이름) · 공식(공식 목록 이름) · 줄임말 · 표기변형 · 옛이름 · 영문';
COMMENT ON COLUMN com.inst_nm_list.use_bgng_ymd IS '사용 시작 일자 (옛 이름일 때)';
COMMENT ON COLUMN com.inst_nm_list.use_end_ymd IS '사용 종료 일자';
COMMENT ON COLUMN com.inst_nm_list.srch_use_yn IS '검색 사용 여부';
COMMENT ON TABLE com.ofcl_inst_list IS '공식 기관 목록 — 공식 자료에 기재된 기관 기록 원문 (행정표준코드 기관 단위 · 심평원 요양기관 개설 현황 병원급 · 대학알리미 학교 · KCI 발행기관)';
COMMENT ON COLUMN com.ofcl_inst_list.ofcl_inst_sn IS '공식 기관 일련번호';
COMMENT ON COLUMN com.ofcl_inst_list.src_cd IS '출처 코드 — 행정 / 심평원 / 대학 / KCI';
COMMENT ON COLUMN com.ofcl_inst_list.src_idntf_no IS '출처 식별 번호 — 행정기관코드 · 암호화 요양기호 · 학교명 · (소속 대학) 발행기관명';
COMMENT ON COLUMN com.ofcl_inst_list.ofcl_nm IS '공식 명 — 공식 자료에 기재된 그대로 (바꾸지 않음)';
COMMENT ON COLUMN com.ofcl_inst_list.whol_nm IS '전체 명 — 행정표준코드 전체기관명 (상위 기관이 붙은 이름)';
COMMENT ON COLUMN com.ofcl_inst_list.up_inst_nm IS '상위 기관 명 — 행정 상위기관 / KCI 부설연구소 소속 대학';
COMMENT ON COLUMN com.ofcl_inst_list.rgn_nm IS '지역 명 — 시도 시군구 (심평원) / 지역 (대학)';
COMMENT ON COLUMN com.ofcl_inst_list.knd_nm IS '종류 명 — 요양종별 · 학교구분 · 기관 구분 · 행정 유형';
COMMENT ON COLUMN com.ofcl_inst_list.crt_ymd IS '생성 일자';
COMMENT ON COLUMN com.ofcl_inst_list.abl_ymd IS '폐지 일자 — 행정표준코드 폐지 기관';
COMMENT ON COLUMN com.ofcl_inst_list.bfr_src_idntf_no IS '이전 출처 식별 번호 — 행정표준코드 이전기관코드 (이 기관이 이어받은 기관)';
COMMENT ON COLUMN com.ofcl_inst_list.bss_url_addr IS '근거 URL 주소 — 자료를 내려받은 곳';
COMMENT ON COLUMN com.ofcl_inst_list.crtr_file_nm IS '기준 파일 명 — 마지막으로 이 기록을 확인한 자료 파일 (기준일 포함)';
COMMENT ON COLUMN com.ofcl_inst_list.now_yn IS '현재 여부 — 최신 자료에 있으면 TRUE, 폐지 · 최신 자료에서 빠짐이면 FALSE';
COMMENT ON COLUMN com.ofcl_inst_list.frst_idnty_ymd IS '최초 확인 일자';
COMMENT ON COLUMN com.ofcl_inst_list.last_idnty_ymd IS '최종 확인 일자';
COMMENT ON COLUMN com.ofcl_inst_list.mdfcn_dt IS '수정 일시';
COMMENT ON TABLE com.inst IS '기관 — 데이터 제공·관리 기관, 발행기관(의정원), 논문 소속 기관, 연구비 지원기관의 표준 기관';
COMMENT ON COLUMN com.inst.inst_cd IS '기관 코드 — 유형 앞자리 1 + 순번 6 (화면 · API · 회원 소속용)';
COMMENT ON COLUMN com.inst.inst_sn IS '기관 일련번호 — 다른 표 연결용 내부 번호 (등록 순서, 밖으로 내보내지 않음)';
COMMENT ON COLUMN com.inst.inst_nm IS '기관 명 — 화면에 보이는 기관 이름 (기관당 1개, 관리자가 확정)';
COMMENT ON COLUMN com.inst.inst_type_cd IS '기관 유형 코드 — 주된 기능 하나, 여러 기관의 묶음은 컨소시엄 (공통코드 ORG_TYPE)';
COMMENT ON COLUMN com.inst.up_inst_sn IS '상위 기관 일련번호 — 별도 법인이 아닌 내부 조직 · 소속기관일 때, 상위 기관이 기관 표에 있으면 연결 (있으면 하위 조직)';
COMMENT ON COLUMN com.inst.fndn_se_cd IS '설립 구분 코드 — 공공 / 민간 비영리 / 민간 영리 (공통코드 ORG_FOUND, 컨소시엄은 비울 수 있음)';
COMMENT ON COLUMN com.inst.use_yn IS '사용 여부 — false = 다른 기관으로 합쳐졌거나 없어진 기관 (화면 · 검색에 안 보임, 이력 때문에 지우지 않음)';
COMMENT ON COLUMN com.inst.scsn_inst_sn IS '승계 기관 일련번호 — 합쳐지거나 개편된 기관이 이어진 곳 (예: 통계청 → 국가데이터처)';
COMMENT ON COLUMN com.inst.ofcl_src_cd IS '공식 출처 코드 — 공식 기록이 있는 목록 (행정 / 심평원 / 대학 / KCI). 사람 판단 = 공식 목록에 없음, 근거 URL 필수';
COMMENT ON COLUMN com.inst.ofcl_src_idntf_no IS '공식 출처 식별 번호 — 공식 기관 목록(com.ofcl_inst_list)의 출처별 식별값 (행정기관코드 · 암호화 요양기호 · 학교명 · 발행기관명)';
COMMENT ON COLUMN com.inst.bss_url_addr IS '근거 URL 주소 — 목록을 내려받은 곳 또는 사람 판단 근거 페이지';
COMMENT ON COLUMN com.inst.crtr_file_nm IS '기준 파일 명 — 공식 기록을 확인한 목록 파일 이름 (기준일 포함)';
COMMENT ON COLUMN com.inst.idfr_id IS '확인자 아이디 — 표기명 · 공식 기록 · 근거를 확정한 사람';
COMMENT ON COLUMN com.inst.idnty_ymd IS '확인 일자 — 표기명·공식명·근거를 확정한 날. 비어 있으면 미확정 기관 (관리자 › 기관 관리에서 확인)';
COMMENT ON COLUMN com.inst.brno IS '사업자등록번호 (카탈로그 dct:publisher)';
COMMENT ON COLUMN com.inst.link_cert_no IS '연계 인증 번호 (ndi:pltfrmAccessToken)';
COMMENT ON COLUMN com.inst.rgn_nm IS '지역 명';
COMMENT ON COLUMN com.inst.link_mth_cd IS '연계 방식 코드 (Agent / 파일 / API / 링크) — Agent 상세는 com.agt';
COMMENT ON COLUMN com.inst.hmpg_url_addr IS '누리집 URL 주소';
COMMENT ON COLUMN com.inst.reg_dt IS '등록 일시';
COMMENT ON COLUMN com.inst.rgtr_id IS '등록자 아이디';
COMMENT ON COLUMN com.inst.mdfcn_dt IS '수정 일시';
COMMENT ON COLUMN com.inst.mdfr_id IS '수정자 아이디';
COMMENT ON TABLE mtdt.atrb IS '속성 — HealthDCAT-KR 항목과 포털 확장 항목. 표준 판이 바뀌어도 같은 개념은 같은 행 (판별 요구 수준은 profile_attribute)';
COMMENT ON COLUMN mtdt.atrb.atrb_sn IS '속성 일련번호';
COMMENT ON COLUMN mtdt.atrb.atrb_cd IS '속성 코드 (DS_TITLE 등 — 319 판정표 · ERD v2와 같은 코드)';
COMMENT ON COLUMN mtdt.atrb.src_se_cd IS '출처 구분 코드 — 출처: HDCAT_KR(원문 항목) / HDP_EXT(포털 확장 — 의정원 정의서 등 원문에 없는 항목)';
COMMENT ON COLUMN mtdt.atrb.cls_cd IS '클래스 코드 (카탈로그 / 데이터셋 / 데이터서비스 / 배포 / 카탈로그 레코드 / 데이터상품 / 포털확장)';
COMMENT ON COLUMN mtdt.atrb.rdf_atrb_nm IS 'RDF 속성 명 (dct:title 등, 확장은 hdp:)';
COMMENT ON COLUMN mtdt.atrb.eng_nm IS '영문 명 (원문)';
COMMENT ON COLUMN mtdt.atrb.korn_nm IS '한글 명 (원문)';
COMMENT ON COLUMN mtdt.atrb.dfn_cn IS '정의 내용 (원문 설명)';
COMMENT ON COLUMN mtdt.atrb.mtdt_level_cd IS '메타데이터 수준 코드 — 수준: LV1 데이터셋 / LV2 항목';
COMMENT ON COLUMN mtdt.atrb.vl_type_cd IS '값 유형 코드 — 값 형태 → metadata_value의 어느 칸에 넣는지';
COMMENT ON COLUMN mtdt.atrb.rept_prm_yn IS '반복 허용 여부';
COMMENT ON COLUMN mtdt.atrb.cd_group_sn IS '코드 그룹 일련번호 (CODE형, FK)';
COMMENT ON COLUMN mtdt.atrb.strg_pstn_cd IS '저장 위치 코드 — 저장 위치: VALUE(metadata_value) / OFFERING · DATASET · VERSION · CATALOG(해당 테이블 컬럼) / SYSTEM(시스템 생성) — ERD v2 store_target 계승';
COMMENT ON COLUMN mtdt.atrb.strg_col_nm IS '저장 컬럼 명 (예: mtdt.pvsn.acs_url_addr)';
COMMENT ON COLUMN mtdt.atrb.com_rmrk_cn IS '공통 비고 내용 — 거의 모든 데이터셋에 같은 비고(예: "포털 발급", "NDI 가입 후 발급")는 여기 한 번. 값의 비고에는 데이터셋마다 다른 내용만';
COMMENT ON TABLE mtdt.ctlg IS '카탈로그 (dcat:Catalog) — 최상위 = 중개포털(발행 의정원), 하위 = 창구별 목록(공공 직접 · 보빅 · K-CURE · 의데중 컨소시엄)';
COMMENT ON COLUMN mtdt.ctlg.ctlg_sn IS '카탈로그 일련번호';
COMMENT ON COLUMN mtdt.ctlg.ctlg_cd IS '카탈로그 코드';
COMMENT ON COLUMN mtdt.ctlg.up_ctlg_sn IS '상위 카탈로그 일련번호';
COMMENT ON COLUMN mtdt.ctlg.ttl IS '제목 (dct:title, 필수)';
COMMENT ON COLUMN mtdt.ctlg.expln_cn IS '설명 내용 (dct:description, 필수)';
COMMENT ON COLUMN mtdt.ctlg.pblcn_inst_sn IS '발행 기관 일련번호 (dct:publisher, 필수)';
COMMENT ON COLUMN mtdt.ctlg.cnter_cd IS '창구 코드 (공공직접 / 보빅 / K-CURE / 의데중)';
COMMENT ON COLUMN mtdt.ctlg.hmpg_url_addr IS '누리집 URL 주소 (foaf:homepage)';
COMMENT ON COLUMN mtdt.ctlg.lcn_nm IS '라이선스 명 (dct:license)';
COMMENT ON COLUMN mtdt.ctlg.lang_cd IS '언어 코드 (dct:language)';
COMMENT ON COLUMN mtdt.ctlg.rgn_scp_nm IS '지역 범위 명 (dct:spatial)';
COMMENT ON COLUMN mtdt.ctlg.tpc_cd_group_sn IS '주제 코드 그룹 일련번호 (dcat:themeTaxonomy)';
COMMENT ON COLUMN mtdt.ctlg.reg_dt IS '등록 일시 (dct:issued)';
COMMENT ON COLUMN mtdt.ctlg.mdfcn_dt IS '수정 일시 (dct:modified)';
COMMENT ON TABLE mtdt.datst_artcl IS '데이터셋 항목 (Lv2) — 항목정의서 1행. 코드형 항목은 코드 묶음(내부) 또는 외부 표준 체계와 연결. Agent가 보낸 항목 통계도 여기';
COMMENT ON COLUMN mtdt.datst_artcl.artcl_sn IS '항목 일련번호';
COMMENT ON COLUMN mtdt.datst_artcl.datst_tbl_sn IS '데이터셋 테이블 일련번호 (FK)';
COMMENT ON COLUMN mtdt.datst_artcl.artcl_seq IS '항목 순서';
COMMENT ON COLUMN mtdt.datst_artcl.col_nm IS '컬럼 명';
COMMENT ON COLUMN mtdt.datst_artcl.col_korn_nm IS '컬럼 한글 명';
COMMENT ON COLUMN mtdt.datst_artcl.expln_cn IS '설명 내용';
COMMENT ON COLUMN mtdt.datst_artcl.data_frm_nm IS '자료 형식 명';
COMMENT ON COLUMN mtdt.datst_artcl.exm_cn IS '예시 내용';
COMMENT ON COLUMN mtdt.datst_artcl.pvsn_yn IS '제공 여부';
COMMENT ON COLUMN mtdt.datst_artcl.cd_group_sn IS '코드 그룹 일련번호 (내부 코드표 또는 외부 표준 — KCD·LOINC …)';
COMMENT ON COLUMN mtdt.datst_artcl.cd_lnkg_mthd_cd IS '코드 연결 방법 코드 — 코드 연결 방법: 원문 / 이름매칭 / 수작업';
COMMENT ON COLUMN mtdt.datst_artcl.std_cd_sn IS '표준 코드 일련번호 (com.cd, 컬럼명 패턴 자동 매칭)';
COMMENT ON COLUMN mtdt.datst_artcl.unit_nm IS '단위 명';
COMMENT ON COLUMN mtdt.datst_artcl.omsn_rt IS '누락 비율 (Agent 프로파일링)';
COMMENT ON COLUMN mtdt.datst_artcl.unq_vl_cnt IS '고유 값 수';
COMMENT ON COLUMN mtdt.datst_artcl.min_cn IS '최소 내용';
COMMENT ON COLUMN mtdt.datst_artcl.max_cn IS '최대 내용';
COMMENT ON COLUMN mtdt.datst_artcl.freq_vl_cn IS '빈도 값 내용 (상위 N, 개인정보 마스킹)';
COMMENT ON COLUMN mtdt.datst_artcl.dgns_dt IS '진단 일시';
COMMENT ON TABLE mtdt.datst_tbl IS '데이터셋 테이블 — 의정원 D-02 제공 테이블 목록(목록 수준)부터 Lv2 항목정의서(항목 수준)까지 한 표. 항목이 붙으면 detail_level=항목정의서';
COMMENT ON COLUMN mtdt.datst_tbl.datst_tbl_sn IS '데이터셋 테이블 일련번호';
COMMENT ON COLUMN mtdt.datst_tbl.datst_ver_sn IS '데이터셋 버전 일련번호 (FK)';
COMMENT ON COLUMN mtdt.datst_tbl.pvsn_sn IS '제공 일련번호 (D-02는 의정원 리스트 ID 단위)';
COMMENT ON COLUMN mtdt.datst_tbl.tbl_seq IS '테이블 순서';
COMMENT ON COLUMN mtdt.datst_tbl.tbl_eng_nm IS '테이블 영문 명 (영문, 없으면 NULL)';
COMMENT ON COLUMN mtdt.datst_tbl.tbl_korn_nm IS '테이블 한글 명 (국문)';
COMMENT ON COLUMN mtdt.datst_tbl.dtl_level_cd IS '상세 수준 코드 — 수준: 목록(D-02) / 항목정의서(Lv2, data_element 있음)';
COMMENT ON COLUMN mtdt.datst_tbl.cmbn_pvsn_yn IS '결합 제공 여부';
COMMENT ON COLUMN mtdt.datst_tbl.sngl_pvsn_yn IS '단독 제공 여부';
COMMENT ON COLUMN mtdt.datst_tbl.bgng_yr IS '시작 연도';
COMMENT ON COLUMN mtdt.datst_tbl.end_yr IS '종료 연도';
COMMENT ON COLUMN mtdt.datst_tbl.min_ymd IS '최소 일자';
COMMENT ON COLUMN mtdt.datst_tbl.max_ymd IS '최대 일자';
COMMENT ON COLUMN mtdt.datst_tbl.ptn_cnt IS '환자 수';
COMMENT ON COLUMN mtdt.datst_tbl.row_cnt IS '행 수 (데이터셋 전체 행 = 합계)';
COMMENT ON COLUMN mtdt.datst_tbl.col_cnt IS '컬럼 수';
COMMENT ON COLUMN mtdt.datst_tbl.crtr_ymd_col_nm IS '기준 일자 컬럼 명';
COMMENT ON COLUMN mtdt.datst_tbl.expln_cn IS '설명 내용 (D-02 비고)';
COMMENT ON COLUMN mtdt.datst_tbl.sou_doc_sn IS '원천 문서 일련번호';
COMMENT ON TABLE mtdt.datst IS '데이터셋 (dcat:Dataset, 데이터 실체) — 창구와 무관한 데이터 그 자체. 같은 데이터가 여러 창구에 있어도 1행. 묶음은 상위 데이터셋으로 계층화';
COMMENT ON COLUMN mtdt.datst.datst_sn IS '데이터셋 일련번호';
COMMENT ON COLUMN mtdt.datst.datst_cd IS '데이터셋 코드 (dct:identifier, 포털 발급 — 대표 제공의 의정원 리스트 ID를 그대로 씀)';
COMMENT ON COLUMN mtdt.datst.up_datst_sn IS '상위 데이터셋 일련번호 (시리즈·컬렉션)';
COMMENT ON COLUMN mtdt.datst.datst_knd_cd IS '데이터셋 종류 코드 — 종류: 단일 / 시리즈(연도판 묶음) / 컬렉션(구성 묶음) / 연도판 / 구성';
COMMENT ON COLUMN mtdt.datst.datst_se_cd IS '데이터셋 구분 코드 (정의서 C-03)';
COMMENT ON COLUMN mtdt.datst.datst_type_cd IS '데이터셋 유형 코드 (임상 라이브러리 / Baseline DB / 암등록 / 공공 표본 / 레지스트리 …)';
COMMENT ON COLUMN mtdt.datst.oper_stts_cd IS '운영 상태 코드';
COMMENT ON COLUMN mtdt.datst.now_ver_sn IS '현재 버전 일련번호';
COMMENT ON COLUMN mtdt.datst.sou_lnkg_nm IS '원천 연결 명 (예: agent:PNU:omop_cdm)';
COMMENT ON COLUMN mtdt.datst.reg_dt IS '등록 일시 (카탈로그 레코드 dct:issued)';
COMMENT ON COLUMN mtdt.datst.rgtr_id IS '등록자 아이디';
COMMENT ON TABLE mtdt.datst_jgmt IS '데이터셋 판정 — ''이 제공이 저 데이터셋과 같은 데이터인가'' 후보와 판정 기록. 확정되면 offering.dataset_id를 옮겨 구조에 반영';
COMMENT ON COLUMN mtdt.datst_jgmt.jgmt_sn IS '판정 일련번호';
COMMENT ON COLUMN mtdt.datst_jgmt.pvsn_sn IS '제공 일련번호 (FK)';
COMMENT ON COLUMN mtdt.datst_jgmt.trgt_datst_sn IS '대상 데이터셋 일련번호 (FK)';
COMMENT ON COLUMN mtdt.datst_jgmt.jgmt_type_cd IS '판정 유형 코드 — 유형: 같은데이터 / 구성(하위 데이터)';
COMMENT ON COLUMN mtdt.datst_jgmt.stts_cd IS '상태 코드';
COMMENT ON COLUMN mtdt.datst_jgmt.bss_cn IS '근거 내용';
COMMENT ON COLUMN mtdt.datst_jgmt.jdg_id IS '심사자 아이디';
COMMENT ON COLUMN mtdt.datst_jgmt.jgmt_dt IS '판정 일시';
COMMENT ON TABLE mtdt.datst_ver IS '데이터셋 버전 — 그 시점 메타데이터 한 벌의 관리 정보(상태·유효기간·검사). 내용은 전부 metadata_value. 신청은 버전 번호로 기록(신청 시점 기준)';
COMMENT ON COLUMN mtdt.datst_ver.datst_ver_sn IS '데이터셋 버전 일련번호';
COMMENT ON COLUMN mtdt.datst_ver.datst_sn IS '데이터셋 일련번호 (FK)';
COMMENT ON COLUMN mtdt.datst_ver.ver_seq IS '버전 순서 (1부터)';
COMMENT ON COLUMN mtdt.datst_ver.std_ver_sn IS '표준 버전 일련번호 (dct:conformsTo)';
COMMENT ON COLUMN mtdt.datst_ver.load_sn IS '적재 일련번호';
COMMENT ON COLUMN mtdt.datst_ver.pvsn_inst_sn IS '제공 기관 일련번호 (ERD v2 교훈: 기관 개편 대비 버전에 둠)';
COMMENT ON COLUMN mtdt.datst_ver.stts_cd IS '상태 코드 (adms:status): 작성 → 검증 → 승인/반려 → 적용 → 종료';
COMMENT ON COLUMN mtdt.datst_ver.rjct_rsn_cn IS '반려 사유 내용';
COMMENT ON COLUMN mtdt.datst_ver.prvc_insp_cn IS '개인정보 검사 내용 (등록 · 수정 시점)';
COMMENT ON COLUMN mtdt.datst_ver.aplcn_bgng_dt IS '적용 시작 일시';
COMMENT ON COLUMN mtdt.datst_ver.aplcn_end_dt IS '적용 종료 일시 (다음 버전 적용 시)';
COMMENT ON COLUMN mtdt.datst_ver.chg_cn IS '변경 내용';
COMMENT ON COLUMN mtdt.datst_ver.reg_dt IS '등록 일시';
COMMENT ON COLUMN mtdt.datst_ver.rgtr_id IS '등록자 아이디';
COMMENT ON COLUMN mtdt.datst_ver.mdfcn_dt IS '수정 일시 (카탈로그 레코드 dct:modified)';
COMMENT ON COLUMN mtdt.datst_ver.mdfr_id IS '수정자 아이디';
COMMENT ON TABLE mtdt.mdfcn_dmnd IS '수정 요청 (U-02) — 화면에서 남긴 ''틀렸어요'' 메모. 고치는 대상이 메타데이터라 meta로 옮김. 반영하면 com.chg_hstry.feedback_id로 연결';
COMMENT ON COLUMN mtdt.mdfcn_dmnd.mdfcn_dmnd_sn IS '수정 요청 일련번호';
COMMENT ON COLUMN mtdt.mdfcn_dmnd.pvsn_sn IS '제공 일련번호 (FK)';
COMMENT ON COLUMN mtdt.mdfcn_dmnd.scp_cn IS '범위 내용';
COMMENT ON COLUMN mtdt.mdfcn_dmnd.dmnd_cn IS '요청 내용';
COMMENT ON COLUMN mtdt.mdfcn_dmnd.stts_cd IS '상태 코드 — 상태: 접수 / 검토 / 반영 / 반려';
COMMENT ON COLUMN mtdt.mdfcn_dmnd.prcs_cn IS '처리 내용';
COMMENT ON COLUMN mtdt.mdfcn_dmnd.reg_dt IS '등록 일시';
COMMENT ON COLUMN mtdt.mdfcn_dmnd.prcs_dt IS '처리 일시';
COMMENT ON COLUMN mtdt.mdfcn_dmnd.prcr_id IS '처리자 아이디';
COMMENT ON TABLE mtdt.dtbk IS '자료집 (상세 안내 문서, 의정원 D-03) — 사람이 쓴 설명 문서. 여러 제공(offering)이 한 자료집을 공유';
COMMENT ON COLUMN mtdt.dtbk.dtbk_cd IS '자료집 코드 (G01~, 재사용 금지)';
COMMENT ON COLUMN mtdt.dtbk.toc_no IS '목차 번호';
COMMENT ON COLUMN mtdt.dtbk.clsf_nm IS '분류 명';
COMMENT ON COLUMN mtdt.dtbk.inst_sn IS '기관 일련번호 (FK)';
COMMENT ON COLUMN mtdt.dtbk.biz_nm IS '사업 명';
COMMENT ON COLUMN mtdt.dtbk.ttl IS '제목';
COMMENT ON COLUMN mtdt.dtbk.dfclt_cd IS '난이도 코드';
COMMENT ON COLUMN mtdt.dtbk.otln_cn IS '개요 내용';
COMMENT ON COLUMN mtdt.dtbk.scp_cn IS '범위 내용';
COMMENT ON COLUMN mtdt.dtbk.data_shp_cn IS '자료 형태 내용';
COMMENT ON COLUMN mtdt.dtbk.data_acqs_cn IS '자료 취득 내용';
COMMENT ON COLUMN mtdt.dtbk.data_cmbn_cn IS '자료 결합 내용';
COMMENT ON COLUMN mtdt.dtbk.data_cpst_cn IS '자료 구성 내용';
COMMENT ON COLUMN mtdt.dtbk.rsch_case_cn IS '연구 사례 내용';
COMMENT ON COLUMN mtdt.dtbk.memo_cn IS '메모 내용 (내부용)';
COMMENT ON COLUMN mtdt.dtbk.mdfcn_dt IS '수정 일시';
COMMENT ON TABLE mtdt.load_bndl IS '적재 묶음 — 한 번에 올린 자료 = 작업 1회. 건수 대조(원본 = 적재 + 보류) 기록';
COMMENT ON COLUMN mtdt.load_bndl.load_sn IS '적재 일련번호';
COMMENT ON COLUMN mtdt.load_bndl.load_nm IS '적재 명';
COMMENT ON COLUMN mtdt.load_bndl.load_type_cd IS '적재 유형 코드 — 유형: 초기적재 / 갱신 / 수정요청 / 신규접수 / Agent';
COMMENT ON COLUMN mtdt.load_bndl.sou_shp_cd IS '원천 형태 코드 — 원천 형태: 목록 / 보고서 / 항목정의서 / 수기 / Agent';
COMMENT ON COLUMN mtdt.load_bndl.sou_row_cnt IS '원천 행 수';
COMMENT ON COLUMN mtdt.load_bndl.load_row_cnt IS '적재 행 수';
COMMENT ON COLUMN mtdt.load_bndl.hldof_row_cnt IS '보류 행 수';
COMMENT ON COLUMN mtdt.load_bndl.stts_cd IS '상태 코드 — 상태: 업로드 / 검증 / 승인 / 적용 / 반려';
COMMENT ON COLUMN mtdt.load_bndl.rflt_dt IS '반영 일시';
COMMENT ON COLUMN mtdt.load_bndl.reg_dt IS '등록 일시';
COMMENT ON COLUMN mtdt.load_bndl.rgtr_id IS '등록자 아이디';
COMMENT ON TABLE mtdt.mtdt_vl IS '메타데이터 값 — 값 1개 = 1행 (모든 메타데이터 값의 유일한 원천). 값이 없어도 충족 상태 행을 둘 수 있음';
COMMENT ON COLUMN mtdt.mtdt_vl.vl_sn IS '값 일련번호';
COMMENT ON COLUMN mtdt.mtdt_vl.datst_ver_sn IS '데이터셋 버전 일련번호 (FK)';
COMMENT ON COLUMN mtdt.mtdt_vl.atrb_sn IS '속성 일련번호 (FK)';
COMMENT ON COLUMN mtdt.mtdt_vl.pvsn_sn IS '제공 일련번호 — 창구 문서의 값이면 채움, 데이터 공통 값이면 NULL (배포 클래스 속성도 여기)';
COMMENT ON COLUMN mtdt.mtdt_vl.vl_seq IS '값 순서 (반복 속성)';
COMMENT ON COLUMN mtdt.mtdt_vl.lang_cd IS '언어 코드 (ko / en)';
COMMENT ON COLUMN mtdt.mtdt_vl.vl_cn IS '값 내용 — 글';
COMMENT ON COLUMN mtdt.mtdt_vl.vl_cnt IS '값 수 — 숫자';
COMMENT ON COLUMN mtdt.mtdt_vl.vl_ymd IS '값 일자 — 날짜(기간 시작)';
COMMENT ON COLUMN mtdt.mtdt_vl.vl_end_ymd IS '값 종료 일자 — 기간 끝';
COMMENT ON COLUMN mtdt.mtdt_vl.vl_url_addr IS '값 URL 주소 — URI';
COMMENT ON COLUMN mtdt.mtdt_vl.cd_sn IS '코드 일련번호 — 코드 (FK)';
COMMENT ON COLUMN mtdt.mtdt_vl.inst_sn IS '기관 일련번호 — 기관 (FK)';
COMMENT ON COLUMN mtdt.mtdt_vl.orgtxt_cn IS '원문 내용 (정리 전, ''약 367,000명'' 등)';
COMMENT ON COLUMN mtdt.mtdt_vl.vl_src_cd IS '값 출처 코드 — 값 출처: 원문 / 가공(규칙 변환) / 제안(AI·유추, 검증 필요) / 시스템';
COMMENT ON COLUMN mtdt.mtdt_vl.stsf_stts_cd IS '충족 상태 코드 (319 판정 체계 — 원천 자료로 채울 수 있는 정도): 확보 / 유추 가능 / 룰 정의 / 원본 필요 / 시스템 부여 / 해당 없음. 값 칸이 비어 있으면 ''판정만 있고 아직 입력 안 됨''';
COMMENT ON COLUMN mtdt.mtdt_vl.rprs_yn IS '대표 여부 (같은 속성에 창구별 값이 여러 개일 때 화면 기본값)';
COMMENT ON COLUMN mtdt.mtdt_vl.rvw_stts_cd IS '검토 상태 코드 — 검토 상태: 미검토 / 확인 / 수정 / 반려';
COMMENT ON COLUMN mtdt.mtdt_vl.rmrk_cn IS '비고 내용 — 이 데이터셋에만 해당하는 내용 (수집 양식 ''비고'' 칸). 모든 데이터셋에 같은 비고는 mtdt.atrb.com_rmrk_cn';
COMMENT ON COLUMN mtdt.mtdt_vl.bss_doc_sn IS '근거 문서 일련번호 (FK mtdt.sou_doc)';
COMMENT ON COLUMN mtdt.mtdt_vl.bss_pstn_cn IS '근거 위치 내용 — 문서 안 위치 (예: p.15 요약표 수집기간 열, 데이터셋 시트 128행)';
COMMENT ON COLUMN mtdt.mtdt_vl.bss_orgtxt_cn IS '근거 원문 내용 — 원문 그대로';
COMMENT ON COLUMN mtdt.mtdt_vl.reg_dt IS '등록 일시';
COMMENT ON COLUMN mtdt.mtdt_vl.rgtr_id IS '등록자 아이디';
COMMENT ON TABLE mtdt.pvsn IS '제공 (창구별 제공 = 의정원 리스트 1행, dcat:Distribution 역할) — 어느 창구에서 어떤 유형으로, 어떻게 신청하는지. 검색 결과 카드 1장의 단위';
COMMENT ON COLUMN mtdt.pvsn.pvsn_sn IS '제공 일련번호';
COMMENT ON COLUMN mtdt.pvsn.pvsn_cd IS '제공 코드 (CD003, DS-026, k-62, 4-18 …)';
COMMENT ON COLUMN mtdt.pvsn.datst_sn IS '데이터셋 일련번호 (FK) — 같은 데이터면 여러 제공이 한 데이터셋을 가리킴';
COMMENT ON COLUMN mtdt.pvsn.ctlg_sn IS '카탈로그 일련번호 (FK) — 창구(공공직접 / 보빅 / K-CURE / 의데중)는 카탈로그의 cnter_cd';
COMMENT ON COLUMN mtdt.pvsn.pvsn_type_cd IS '제공 유형 코드 (D-01-04)';
COMMENT ON COLUMN mtdt.pvsn.aply_mth_cd IS '신청 방식 코드 — 신청 방식: PORTAL(포털 신청) / LINK(창구로 연결)';
COMMENT ON COLUMN mtdt.pvsn.acs_url_addr IS '접근 URL 주소 (dcat:accessURL, 신청절차 ''경로:'')';
COMMENT ON COLUMN mtdt.pvsn.aply_cnter_nm IS '신청 창구 명';
COMMENT ON COLUMN mtdt.pvsn.aply_prcdr_cn IS '신청 절차 내용 (D-01-18)';
COMMENT ON COLUMN mtdt.pvsn.dfclt_cd IS '난이도 코드';
COMMENT ON COLUMN mtdt.pvsn.dlbr_cn IS '심의 내용';
COMMENT ON COLUMN mtdt.pvsn.cst_cn IS '비용 내용';
COMMENT ON COLUMN mtdt.pvsn.lmt_cn IS '제한 내용';
COMMENT ON COLUMN mtdt.pvsn.dtbk_cd IS '자료집 코드 (D-01-20, FK)';
COMMENT ON COLUMN mtdt.pvsn.stts_cd IS '상태 코드';
COMMENT ON COLUMN mtdt.pvsn.hldof_rsn_cn IS '보류 사유 내용';
COMMENT ON COLUMN mtdt.pvsn.reg_dt IS '등록 일시';
COMMENT ON COLUMN mtdt.pvsn.rgtr_id IS '등록자 아이디';
COMMENT ON COLUMN mtdt.pvsn.mdfcn_dt IS '수정 일시';
COMMENT ON COLUMN mtdt.pvsn.mdfr_id IS '수정자 아이디';
COMMENT ON TABLE mtdt.std_ver IS '표준 버전 — HealthDCAT-KR 개정 1판 = 1행 (dct:conformsTo)';
COMMENT ON COLUMN mtdt.std_ver.std_ver_sn IS '표준 버전 일련번호';
COMMENT ON COLUMN mtdt.std_ver.std_nm IS '표준 명 (HealthDCAT-KR)';
COMMENT ON COLUMN mtdt.std_ver.ver_nm IS '버전 명 (원문에 판 표기 없으면 발행일, 예: 2026-07-30)';
COMMENT ON COLUMN mtdt.std_ver.pblcn_ymd IS '발행 일자';
COMMENT ON COLUMN mtdt.std_ver.stts_cd IS '상태 코드';
COMMENT ON COLUMN mtdt.std_ver.chg_cn IS '변경 내용';
COMMENT ON COLUMN mtdt.std_ver.mng_inst_sn IS '관리 기관 일련번호 (FK, 의정원)';
COMMENT ON COLUMN mtdt.std_ver.orgtxt_url_addr IS '원문 URL 주소';
COMMENT ON TABLE mtdt.std_ver_atrb IS '표준 버전 속성 — 그 판에 어떤 속성이 몇 번째로, 어떤 요구 수준으로 있는지 (개정 시 이 표만 바뀜)';
COMMENT ON COLUMN mtdt.std_ver_atrb.std_ver_sn IS '표준 버전 일련번호 (FK)';
COMMENT ON COLUMN mtdt.std_ver_atrb.atrb_sn IS '속성 일련번호 (FK)';
COMMENT ON COLUMN mtdt.std_ver_atrb.rqt_level_cd IS '요구 수준 코드 (중개포털 기준): 필수 / 권장 / 선택';
COMMENT ON COLUMN mtdt.std_ver_atrb.indct_seq IS '표시 순서 (원문 순서)';
COMMENT ON COLUMN mtdt.std_ver_atrb.use_yn IS '사용 여부';
COMMENT ON TABLE mtdt.qlty_dgns_rslt IS '품질 진단 결과 — 데이터셋 버전(필요하면 테이블 · 항목) × 규칙 1행. Agent가 보낸 진단 결과';
COMMENT ON COLUMN mtdt.qlty_dgns_rslt.qlty_dgns_sn IS '품질 진단 일련번호';
COMMENT ON COLUMN mtdt.qlty_dgns_rslt.datst_ver_sn IS '데이터셋 버전 일련번호 (FK)';
COMMENT ON COLUMN mtdt.qlty_dgns_rslt.datst_tbl_sn IS '데이터셋 테이블 일련번호 (FK)';
COMMENT ON COLUMN mtdt.qlty_dgns_rslt.artcl_sn IS '항목 일련번호 (FK)';
COMMENT ON COLUMN mtdt.qlty_dgns_rslt.dgns_rul_cd IS '진단 규칙 코드 — 코드 그룹 QUALITY_RULE의 코드 (규칙 이름 · 유형은 코드 쪽에)';
COMMENT ON COLUMN mtdt.qlty_dgns_rslt.insp_nocs IS '검사 건수';
COMMENT ON COLUMN mtdt.qlty_dgns_rslt.err_nocs IS '오류 건수';
COMMENT ON COLUMN mtdt.qlty_dgns_rslt.err_rt IS '오류 비율';
COMMENT ON COLUMN mtdt.qlty_dgns_rslt.excn_dt IS '실행 일시';
COMMENT ON TABLE mtdt.sou_doc IS '원천 문서 — 값의 근거 파일 (의정원 리스트, K-CURE 사업종료보고서, 보빅 ONE윈도우 양식, 의데중 카탈로그 PDF …)';
COMMENT ON COLUMN mtdt.sou_doc.sou_doc_sn IS '원천 문서 일련번호';
COMMENT ON COLUMN mtdt.sou_doc.load_sn IS '적재 일련번호 (FK)';
COMMENT ON COLUMN mtdt.sou_doc.inst_sn IS '기관 일련번호 (FK)';
COMMENT ON COLUMN mtdt.sou_doc.file_nm IS '파일 명 (그대로)';
COMMENT ON COLUMN mtdt.sou_doc.file_path_nm IS '파일 경로 명';
COMMENT ON COLUMN mtdt.sou_doc.file_hash_no IS '파일 해시 번호 (SHA-256)';
COMMENT ON COLUMN mtdt.sou_doc.doc_frm_cd IS '문서 형식 코드 (319 정리 KF-1 등)';
COMMENT ON COLUMN mtdt.sou_doc.doc_knd_cd IS '문서 종류 코드 (목록 / 사업종료보고서 / 카탈로그 / 연계양식 / 항목정의서)';
COMMENT ON COLUMN mtdt.sou_doc.doc_yr IS '문서 연도';
COMMENT ON COLUMN mtdt.sou_doc.utlz_se_cd IS '활용 구분 코드 — 활용 구분: 주원천 / 보조 / 중복본 / 미사용';
COMMENT ON TABLE rsch.datst_ltrt IS '데이터셋 문헌 — 공개 조건: 판정 확인(담당자가 반려한 것 제외). 담당자 승인은 화면에 ''검수 완료''로 표시, 나머지는 ''자동 분류''. 판정 주체(규칙 → AI → 사람)와 근거 문장, 연결 수준을 함께 남김. 데이터를 분석에 쓴 연구만 연결 — 데이터 소개 · 설계 논문(cohort profile 등)은 제외';
COMMENT ON COLUMN rsch.datst_ltrt.datst_sn IS '데이터셋 일련번호 (FK)';
COMMENT ON COLUMN rsch.datst_ltrt.ltrt_sn IS '문헌 일련번호 (FK)';
COMMENT ON COLUMN rsch.datst_ltrt.srch_cnd_sn IS '검색 조건 일련번호 (FK)';
COMMENT ON COLUMN rsch.datst_ltrt.lnkg_level_cd IS '연결 수준 코드 — 연결 수준: 제공(논문에 창구까지 확인 — HIRA-NPS · NHIS-NSC · 2019 KNHANES) / 계열(그 데이터를 쓴 것만 확인 — 건보 세부 DB를 모르면 건보 상위 데이터셋에 계열로)';
COMMENT ON COLUMN rsch.datst_ltrt.pvsn_sn IS '제공 일련번호 (연결 수준이 제공일 때)';
COMMENT ON COLUMN rsch.datst_ltrt.jgmt_cd IS '판정 코드 — 판정: 미검수 / 확인 / 제외 / 보류';
COMMENT ON COLUMN rsch.datst_ltrt.jgmt_mnbd_cd IS '판정 주체 코드 — 판정 주체: 규칙 / AI / 사람 / 의정원(이관)';
COMMENT ON COLUMN rsch.datst_ltrt.jgmt_rsn_cn IS '판정 사유 내용 (규칙 사유 · 예: 사용 문장에 데이터 이름)';
COMMENT ON COLUMN rsch.datst_ltrt.bss_cn IS '근거 내용 (초록 원문 인용)';
COMMENT ON COLUMN rsch.datst_ltrt.jgmt_mdl_nm IS '판정 모델 명 (AI일 때)';
COMMENT ON COLUMN rsch.datst_ltrt.jgmt_dt IS '판정 일시';
COMMENT ON COLUMN rsch.datst_ltrt.aprv_cd IS '승인 코드 — 담당자 검수: 승인(화면 ''검수 완료'') / 반려(화면에서 숨김) / NULL(자동 분류 그대로 공개) — 사람만';
COMMENT ON COLUMN rsch.datst_ltrt.autzr_id IS '승인자 아이디';
COMMENT ON COLUMN rsch.datst_ltrt.aprv_dt IS '승인 일시';
COMMENT ON COLUMN rsch.datst_ltrt.memo_cn IS '메모 내용';
COMMENT ON COLUMN rsch.datst_ltrt.lnkg_dt IS '연결 일시';
COMMENT ON TABLE rsch.ltrt IS '문헌 — 논문(PubMed · KCI)과 지식베이스 문서를 한 표에. 대량 수집 원본(pmd)은 외부 DB로 두고 직접 참조하지 않음';
COMMENT ON COLUMN rsch.ltrt.ltrt_sn IS '문헌 일련번호';
COMMENT ON COLUMN rsch.ltrt.src_cd IS '출처 코드 — 코드 그룹 DOC_SOURCE (PUBMED / KCI / NTIS / DOI / URL / 파일 …). 새 출처는 코드 한 줄 추가. 기본값 없음 — 적재 때 반드시 지정';
COMMENT ON COLUMN rsch.ltrt.src_idntf_no IS '출처 식별 번호 (PMID · KCI 논문ID · 과제번호 …)';
COMMENT ON COLUMN rsch.ltrt.doc_type_cd IS '문서 유형 코드 — 코드 그룹 DOC_TYPE (논문 / 연구과제 / 보고서 / 지침 / 기타)';
COMMENT ON COLUMN rsch.ltrt.ttl IS '제목 (원문 그대로 — PubMed 영문, KCI 대부분 국문)';
COMMENT ON COLUMN rsch.ltrt.abst_cn IS '초록 내용 (판정 근거 자료)';
COMMENT ON COLUMN rsch.ltrt.ispl_nm IS '발행처 명 — 논문은 학술지, 연구과제는 사업명, 보고서는 발행 기관';
COMMENT ON COLUMN rsch.ltrt.pblcn_yr IS '발행 연도';
COMMENT ON COLUMN rsch.ltrt.pblcn_ymd IS '발행 일자';
COMMENT ON COLUMN rsch.ltrt.doi_no IS 'DOI 번호 — 같으면 같은 문서 (유일). DOI가 없으면 영문 제목(소문자 · 공백 · 기호 제거) + 발행 연도로 같은 문서 판단 — 적재 코드에서';
COMMENT ON COLUMN rsch.ltrt.url_addr IS 'URL 주소';
COMMENT ON COLUMN rsch.ltrt.lang_cd IS '언어 코드 (ISO 639-1: en · ko …, 출처 값은 적재 때 변환)';
COMMENT ON COLUMN rsch.ltrt.kywd_list IS '키워드 목록';
COMMENT ON COLUMN rsch.ltrt.pblsg_type_list IS '출판 유형 목록 (출처 원문 값 — PubMed PublicationType 등. 없는 출처(KCI)는 비움. 종설·사례보고 거르기 규칙에 사용)';
COMMENT ON COLUMN rsch.ltrt.rcntt_yn IS '철회 여부';
COMMENT ON COLUMN rsch.ltrt.aut_cnt IS '저자 수';
COMMENT ON COLUMN rsch.ltrt.embd_vctr IS '임베딩 벡터 (지식베이스·연구계획서 인용 검색)';
COMMENT ON COLUMN rsch.ltrt.embd_mdl_nm IS '임베딩 모델 명';
COMMENT ON COLUMN rsch.ltrt.etc_src_idntf_no_list IS '기타 출처 식별 번호 목록 — 여러 소스의 같은 논문을 한 행으로 합칠 때 나머지 출처 키 (예: {KCI:ART002812345}). 재수집 때 "이미 있는 논문" 판단';
COMMENT ON COLUMN rsch.ltrt.clct_dt IS '수집 일시';
COMMENT ON COLUMN rsch.ltrt.eng_ttl IS '영문 제목 — 원문 제목이 영문이 아닐 때만 (KCI 등). 같은 논문 판정(DOI 없을 때 영문 제목 + 연도)과 화면 병기에 사용';
COMMENT ON COLUMN rsch.ltrt.smry_cn IS '요약 내용 (AI, 한국어 1문장 40~90자) — 초록 번역 아님, 화면에 ''AI 요약''으로 표시';
COMMENT ON COLUMN rsch.ltrt.smry_mdl_nm IS '요약 모델 명';
COMMENT ON COLUMN rsch.ltrt.smry_dt IS '요약 일시';
COMMENT ON TABLE rsch.ltrt_aut IS '문헌 저자 (A-01) — 논문 × 저자 1행. 소속 원문은 그대로, 표준 기관은 inst_sn';
COMMENT ON COLUMN rsch.ltrt_aut.ltrt_sn IS '문헌 일련번호 (FK)';
COMMENT ON COLUMN rsch.ltrt_aut.aut_seq IS '저자 순서';
COMMENT ON COLUMN rsch.ltrt_aut.whol_nm IS '전체 명 (원문)';
COMMENT ON COLUMN rsch.ltrt_aut.aut_abbr_nm IS '저자 약어 명 (Kim J)';
COMMENT ON COLUMN rsch.ltrt_aut.orcid_no IS 'ORCID 번호';
COMMENT ON COLUMN rsch.ltrt_aut.ogdp_cn IS '소속 내용';
COMMENT ON COLUMN rsch.ltrt_aut.inst_sn IS '기관 일련번호 (FK)';
COMMENT ON COLUMN rsch.ltrt_aut.inst_nm IS '기관 명';
COMMENT ON COLUMN rsch.ltrt_aut.rscr_sn IS '연구원 일련번호 (FK, 재생성)';
COMMENT ON TABLE rsch.rscr IS '연구원 (R-01) — 게시 논문 저자를 사람 단위로 묶은 결과 (재생성)';
COMMENT ON COLUMN rsch.rscr.rscr_sn IS '연구원 일련번호';
COMMENT ON COLUMN rsch.rscr.rscr_idntf_no IS '연구원 식별 번호 (R-10 규칙)';
COMMENT ON COLUMN rsch.rscr.indct_nm IS '표시 명';
COMMENT ON COLUMN rsch.rscr.orcid_no IS 'ORCID 번호';
COMMENT ON COLUMN rsch.rscr.main_inst_nm_list IS '주요 기관 명 목록 (최대 3)';
COMMENT ON COLUMN rsch.rscr.thss_cnt IS '논문 수';
COMMENT ON COLUMN rsch.rscr.praut_thss_cnt IS '주저자 논문 수';
COMMENT ON COLUMN rsch.rscr.craut_thss_cnt IS '교신저자 논문 수';
COMMENT ON COLUMN rsch.rscr.updt_dt IS '갱신 일시';
COMMENT ON TABLE rsch.rscr_rul IS '연구원 규칙 (R-02 · R-03) — 사람 판정이 자동 판정보다 우선';
COMMENT ON COLUMN rsch.rscr_rul.rul_sn IS '규칙 일련번호';
COMMENT ON COLUMN rsch.rscr_rul.rul_se_cd IS '규칙 구분 코드';
COMMENT ON COLUMN rsch.rscr_rul.ltrt_sn IS '문헌 일련번호 (비우면 그 이름 전체)';
COMMENT ON COLUMN rsch.rscr_rul.whol_nm IS '전체 명';
COMMENT ON COLUMN rsch.rscr_rul.rscr_tag_nm IS '연구원 태그 명';
COMMENT ON COLUMN rsch.rscr_rul.rsn_cd IS '사유 코드 (C-08)';
COMMENT ON COLUMN rsch.rscr_rul.trgt_rscr_idntf_no_list IS '대상 연구원 식별 번호 목록';
COMMENT ON COLUMN rsch.rscr_rul.jgmt_cd IS '판정 코드 (C-09)';
COMMENT ON COLUMN rsch.rscr_rul.jdg_id IS '심사자 아이디';
COMMENT ON COLUMN rsch.rscr_rul.jgmt_ymd IS '판정 일자';
COMMENT ON COLUMN rsch.rscr_rul.memo_cn IS '메모 내용';
COMMENT ON TABLE rsch.srch_cnd IS '검색 조건 — 검색식 한 벌(버전) 안에서 데이터(계열)마다 1행. 규칙으로 만든 근거(rul_jgmt_cn)까지 남겨 재현 가능하게';
COMMENT ON COLUMN rsch.srch_cnd.srch_cnd_sn IS '검색 조건 일련번호';
COMMENT ON COLUMN rsch.srch_cnd.srch_cnd_cd IS '검색 조건 코드 (KNHANES · NHIS · H_4-18 …)';
COMMENT ON COLUMN rsch.srch_cnd.srch_cnd_bndl_cd IS '검색 조건 묶음 코드 (의정원_1007 · v1 · v2c …)';
COMMENT ON COLUMN rsch.srch_cnd.src_cd IS '출처 코드 (코드 그룹 DOC_SOURCE) — 소스마다 검색 문법이 달라 같은 데이터라도 검색식이 따로. 기본값 없음';
COMMENT ON COLUMN rsch.srch_cnd.wrt_mnbd_cd IS '작성 주체 코드 — 작성: 포털(규칙 자동 생성) / 의정원(이관) / 사람';
COMMENT ON COLUMN rsch.srch_cnd.datst_sn_list IS '데이터셋 일련번호 목록 (한 검색식이 여러 데이터셋에 대응)';
COMMENT ON COLUMN rsch.srch_cnd.srch_cnd_cn IS '검색 조건 내용 (출처의 검색 문법)';
COMMENT ON COLUMN rsch.srch_cnd.rul_inpt_cn IS '규칙 입력 내용 — 공식 이름·약어·주제 구절 (spec)';
COMMENT ON COLUMN rsch.srch_cnd.rul_jgmt_cn IS '규칙 판정 내용 — 이름·약어별 건수·외국 비율·판정 (규칙 ①~③)';
COMMENT ON COLUMN rsch.srch_cnd.aprt_rul_cd IS '배분 규칙 코드 (knhanes · nhis · kcure)';
COMMENT ON COLUMN rsch.srch_cnd.jgmt_crtr_cn IS '판정 기준 내용 (이 데이터를 썼다고 볼 근거 + 해당 없음)';
COMMENT ON COLUMN rsch.srch_cnd.clct_bgng_yr IS '수집 시작 연도 (기본 최근 5년)';
COMMENT ON COLUMN rsch.srch_cnd.clct_end_yr IS '수집 종료 연도';
COMMENT ON COLUMN rsch.srch_cnd.srch_nocs IS '검색 건수';
COMMENT ON COLUMN rsch.srch_cnd.excn_dt IS '실행 일시';
COMMENT ON COLUMN rsch.srch_cnd.use_yn IS '사용 여부 (현재 벌만 TRUE)';
COMMENT ON TABLE srch.srch_updt_hstry IS '검색 갱신 이력 — 갱신(또는 시험만) 1회 1행. 시험(차단 케이스) 통과 시에만 반영, 실패 시 보류 · 알림. 케이스별 결과는 실패한 것만 fail_txt에';
COMMENT ON COLUMN srch.srch_updt_hstry.updt_sn IS '갱신 일련번호';
COMMENT ON COLUMN srch.srch_updt_hstry.scp_cn IS '범위 내용 (전체 / 데이터셋 n건 / 시험만)';
COMMENT ON COLUMN srch.srch_updt_hstry.datst_sn_list IS '데이터셋 일련번호 목록 (NULL = 전체)';
COMMENT ON COLUMN srch.srch_updt_hstry.updt_rsn_cn IS '갱신 사유 내용 (승인·야간 배치·적재·점수 변경)';
COMMENT ON COLUMN srch.srch_updt_hstry.bgng_dt IS '시작 일시';
COMMENT ON COLUMN srch.srch_updt_hstry.end_dt IS '종료 일시';
COMMENT ON COLUMN srch.srch_updt_hstry.stts_cd IS '상태 코드 — 결과: 반영(시험 통과·적용) / 보류(차단 케이스 실패 — 화면은 이전 그대로) / 실패(오류) / 시험(시험만 실행, 검색 문서 그대로)';
COMMENT ON COLUMN srch.srch_updt_hstry.srch_doc_cnt IS '검색 문서 수';
COMMENT ON COLUMN srch.srch_updt_hstry.pass_case_cnt IS '합격 사례 수';
COMMENT ON COLUMN srch.srch_updt_hstry.fail_case_cnt IS '실패 사례 수 (참고 케이스 포함)';
COMMENT ON COLUMN srch.srch_updt_hstry.fail_case_cd_list IS '실패 사례 코드 목록';
COMMENT ON COLUMN srch.srch_updt_hstry.fail_cn IS '실패 내용 — 케이스마다 한 줄: TC-03 ''당뇨'' 기대 12 → 실제 11 · 빠짐 D0123 · 추가 D0301 (빠짐·추가 ID는 각 10개까지, 넘으면 "외 n건")';
COMMENT ON COLUMN srch.srch_updt_hstry.frc_rflt_yn IS '강제 반영 여부 (실패를 알고도 담당자가 반영)';
COMMENT ON COLUMN srch.srch_updt_hstry.rqstr_id IS '요청자 아이디';
COMMENT ON COLUMN srch.srch_updt_hstry.err_cn IS '오류 내용';
COMMENT ON COLUMN srch.srch_updt_hstry.prcs_cn IS '처리 내용 (정답지 수정 / 원인 수정 후 재실행)';
COMMENT ON COLUMN srch.srch_updt_hstry.prcr_id IS '처리자 아이디';
COMMENT ON COLUMN srch.srch_updt_hstry.prcs_dt IS '처리 일시';
COMMENT ON TABLE srch.srch_doc IS '검색 문서 — 제공 1개 = 검색 결과 카드 1장 (의정원 355 기준선). 원본 아님: 버전 적용·승인 후 재생성. 검색 엔진 색인의 원천';
COMMENT ON COLUMN srch.srch_doc.pvsn_sn IS '제공 일련번호 (PK, FK)';
COMMENT ON COLUMN srch.srch_doc.datst_sn IS '데이터셋 일련번호 — 같은 데이터 묶어 보기용';
COMMENT ON COLUMN srch.srch_doc.datst_ver_sn IS '데이터셋 버전 일련번호';
COMMENT ON COLUMN srch.srch_doc.pvsn_cd IS '제공 코드 — 검색 대상 1점';
COMMENT ON COLUMN srch.srch_doc.ttl IS '제목 — 5점';
COMMENT ON COLUMN srch.srch_doc.inst_sn IS '기관 일련번호';
COMMENT ON COLUMN srch.srch_doc.inst_nm IS '기관 명 — 5점 · 공급기관 필터';
COMMENT ON COLUMN srch.srch_doc.pvsn_type_cd IS '제공 유형 코드 — 1점 · 카드 배지';
COMMENT ON COLUMN srch.srch_doc.datst_se_cd IS '데이터셋 구분 코드 — 필터 ''구분''';
COMMENT ON COLUMN srch.srch_doc.cnter_cd IS '창구 코드 (카탈로그에서 복사)';
COMMENT ON COLUMN srch.srch_doc.tpc_list IS '주제 목록 — 필터 ''주제''';
COMMENT ON COLUMN srch.srch_doc.kywd_list IS '키워드 목록 — 4점';
COMMENT ON COLUMN srch.srch_doc.expln_cn IS '설명 내용 — 2점';
COMMENT ON COLUMN srch.srch_doc.artcl_info_cn IS '항목 정보 내용 — 2점';
COMMENT ON COLUMN srch.srch_doc.tbl_nm_cn IS '테이블 명 내용 — 1점';
COMMENT ON COLUMN srch.srch_doc.rmrk_cn IS '비고 내용 — 1점';
COMMENT ON COLUMN srch.srch_doc.clct_bgng_yr IS '수집 시작 연도';
COMMENT ON COLUMN srch.srch_doc.clct_end_yr IS '수집 종료 연도';
COMMENT ON COLUMN srch.srch_doc.clct_prd_cn IS '수집 기간 내용 — 1점';
COMMENT ON COLUMN srch.srch_doc.clct_yr_list IS '수집 연도 목록 (연도 검색 S-02)';
COMMENT ON COLUMN srch.srch_doc.aply_cnter_nm IS '신청 창구 명';
COMMENT ON COLUMN srch.srch_doc.aply_prcdr_cn IS '신청 절차 내용';
COMMENT ON COLUMN srch.srch_doc.dfclt_cd IS '난이도 코드';
COMMENT ON COLUMN srch.srch_doc.dlbr_cn IS '심의 내용';
COMMENT ON COLUMN srch.srch_doc.cst_cn IS '비용 내용';
COMMENT ON COLUMN srch.srch_doc.tbl_cnt IS '테이블 수';
COMMENT ON COLUMN srch.srch_doc.thss_cnt IS '논문 수 (데이터셋 기준)';
COMMENT ON COLUMN srch.srch_doc.ptn_cnt_cn IS '환자 수 내용';
COMMENT ON COLUMN srch.srch_doc.updt_orgtxt_cn IS '갱신 원문 내용';
COMMENT ON COLUMN srch.srch_doc.updt_tmng_nm IS '갱신 시기 명 (최신순)';
COMMENT ON COLUMN srch.srch_doc.updt_cycle_cn IS '갱신 주기 내용';
COMMENT ON COLUMN srch.srch_doc.srch_level_cd IS '검색 수준 코드 — 검색 가능 수준 LV1 / LV2 / LV3';
COMMENT ON COLUMN srch.srch_doc.dpcn_pvsn_cnt IS '중복 제공 수 (2 이상이면 ''다른 창구에도 있음'' 표시)';
COMMENT ON COLUMN srch.srch_doc.inq_cnt IS '조회수 (ndi:viewCnt) — 재생성 시 이용 기록(com.evt_log)에서 다시 셈';
COMMENT ON COLUMN srch.srch_doc.aply_cnt IS '신청 수 — 이용 기록에서 셈';
COMMENT ON COLUMN srch.srch_doc.trpr_cnt IS '대상자 수 (DS_NUMBEROFUNIQUEINDIVIDUALS) — 카드 표시';
COMMENT ON COLUMN srch.srch_doc.nocs IS '건수 (DS_NUMBEROFRECORDS)';
COMMENT ON COLUMN srch.srch_doc.artcl_nm_cn IS '항목 명 내용 (항목정의서 수준 테이블) — 2점';
COMMENT ON COLUMN srch.srch_doc.embd_vctr IS '임베딩 벡터 (하이브리드 검색, ERD v2 계승) — 버전이 같으면 재생성해도 유지';
COMMENT ON COLUMN srch.srch_doc.embd_mdl_nm IS '임베딩 모델 명';
COMMENT ON COLUMN srch.srch_doc.updt_dt IS '갱신 일시';
COMMENT ON TABLE srch.srch_wgvl IS '검색 가중치 (S-04) — 칸마다 1행 (약 5행). 바꾸면 그 행만 고치고 이력은 com.chg_hstry, 바꾼 뒤 안전 갱신(시험) 실행';
COMMENT ON COLUMN srch.srch_wgvl.srch_artcl_cd IS '검색 항목 코드 (title / org / keywords / description / others)';
COMMENT ON COLUMN srch.srch_wgvl.artcl_nm IS '항목 명';
COMMENT ON COLUMN srch.srch_wgvl.wgvl_scr IS '가중치 점수';
COMMENT ON TABLE srch.srch_test_case IS '검색 시험 사례 — 건수·데이터셋ID 목록 (순서는 판정 안 함). 실행 결과는 srch.srch_updt_hstry';
COMMENT ON COLUMN srch.srch_test_case.test_case_cd IS '시험 사례 코드';
COMMENT ON COLUMN srch.srch_test_case.case_type_cd IS '사례 유형 코드';
COMMENT ON COLUMN srch.srch_test_case.srwrd_cn IS '검색어 내용';
COMMENT ON COLUMN srch.srch_test_case.fltr_cn IS '필터 내용';
COMMENT ON COLUMN srch.srch_test_case.expt_nocs IS '기대 건수';
COMMENT ON COLUMN srch.srch_test_case.expt_pvsn_cd_list IS '기대 제공 코드 목록';
COMMENT ON COLUMN srch.srch_test_case.src_cn IS '출처 내용 (E 시트 No.1 등)';
COMMENT ON COLUMN srch.srch_test_case.crtr_data_cd IS '기준 자료 코드';
COMMENT ON COLUMN srch.srch_test_case.acrd_ymd IS '합의 일자';
COMMENT ON COLUMN srch.srch_test_case.use_yn IS '사용 여부';
COMMENT ON COLUMN srch.srch_test_case.shtot_yn IS '차단 여부 — TRUE면 실패 시 반영 보류, FALSE면 결과만 기록(확인 중인 케이스)';
COMMENT ON COLUMN srch.srch_test_case.rmrk_cn IS '비고 내용';
COMMENT ON VIEW mtdt.v_nocs IS '건수 뷰 — 제공(의정원 방식) / 데이터 실체(묶음 제외) / 묶음';
COMMENT ON COLUMN mtdt.v_nocs.pvsn_cnt IS '제공 수';
COMMENT ON COLUMN mtdt.v_nocs.datst_cnt IS '데이터셋 수';
COMMENT ON COLUMN mtdt.v_nocs.bndl_datst_cnt IS '묶음 데이터셋 수';
COMMENT ON VIEW mtdt.v_stsf_prst IS '충족 현황 뷰 — 값 입력 데이터셋 수 / 채울 수 있음(확보·유추·룰) / 원본 필요 (착수보고 관리 지표 ''필수 항목 충족률'')';
COMMENT ON COLUMN mtdt.v_stsf_prst.rqt_level_cd IS '요구 수준 코드';
COMMENT ON COLUMN mtdt.v_stsf_prst.atrb_cd IS '속성 코드';
COMMENT ON COLUMN mtdt.v_stsf_prst.korn_nm IS '한글 명';
COMMENT ON COLUMN mtdt.v_stsf_prst.datst_cnt IS '데이터셋 수';
COMMENT ON COLUMN mtdt.v_stsf_prst.inpt_datst_cnt IS '입력 데이터셋 수';
COMMENT ON COLUMN mtdt.v_stsf_prst.inpt_psblty_datst_cnt IS '입력 가능 데이터셋 수';
COMMENT ON COLUMN mtdt.v_stsf_prst.orgnl_need_datst_cnt IS '원본 필요 데이터셋 수';
COMMENT ON VIEW mtdt.v_vl_inq IS '값 조회 뷰 — 속성 1개 = 1행 (값 출처·충족 상태 포함)';
COMMENT ON COLUMN mtdt.v_vl_inq.datst_cd IS '데이터셋 코드';
COMMENT ON COLUMN mtdt.v_vl_inq.pvsn_cd IS '제공 코드';
COMMENT ON COLUMN mtdt.v_vl_inq.datst_ver_sn IS '데이터셋 버전 일련번호';
COMMENT ON COLUMN mtdt.v_vl_inq.ver_seq IS '버전 순서';
COMMENT ON COLUMN mtdt.v_vl_inq.ver_stts_cd IS '버전 상태 코드';
COMMENT ON COLUMN mtdt.v_vl_inq.atrb_cd IS '속성 코드';
COMMENT ON COLUMN mtdt.v_vl_inq.cls_cd IS '클래스 코드';
COMMENT ON COLUMN mtdt.v_vl_inq.korn_nm IS '한글 명';
COMMENT ON COLUMN mtdt.v_vl_inq.vl_seq IS '값 순서';
COMMENT ON COLUMN mtdt.v_vl_inq.indct_vl_cn IS '표시 값 내용';
COMMENT ON COLUMN mtdt.v_vl_inq.orgtxt_cn IS '원문 내용';
COMMENT ON COLUMN mtdt.v_vl_inq.vl_src_cd IS '값 출처 코드';
COMMENT ON COLUMN mtdt.v_vl_inq.stsf_stts_cd IS '충족 상태 코드';
COMMENT ON COLUMN mtdt.v_vl_inq.rprs_yn IS '대표 여부';
COMMENT ON COLUMN mtdt.v_vl_inq.rvw_stts_cd IS '검토 상태 코드';
COMMENT ON COLUMN mtdt.v_vl_inq.vl_sn IS '값 일련번호';
COMMENT ON VIEW rsch.v_rls_ltrt IS '공개 문헌 뷰 (확인 + 반려 아님 + 철회 아님) — 데이터셋 상세 "이 데이터로 나온 연구". 사람 승인은 화면에 ''검수 완료''로 표시, 나머지는 ''자동 분류''';
COMMENT ON COLUMN rsch.v_rls_ltrt.datst_sn IS '데이터셋 일련번호';
COMMENT ON COLUMN rsch.v_rls_ltrt.lnkg_level_cd IS '연결 수준 코드';
COMMENT ON COLUMN rsch.v_rls_ltrt.pvsn_sn IS '제공 일련번호';
COMMENT ON COLUMN rsch.v_rls_ltrt.ltrt_sn IS '문헌 일련번호';
COMMENT ON COLUMN rsch.v_rls_ltrt.src_cd IS '출처 코드';
COMMENT ON COLUMN rsch.v_rls_ltrt.src_idntf_no IS '출처 식별 번호';
COMMENT ON COLUMN rsch.v_rls_ltrt.doc_type_cd IS '문서 유형 코드';
COMMENT ON COLUMN rsch.v_rls_ltrt.ttl IS '제목';
COMMENT ON COLUMN rsch.v_rls_ltrt.abst_cn IS '초록 내용';
COMMENT ON COLUMN rsch.v_rls_ltrt.ispl_nm IS '발행처 명';
COMMENT ON COLUMN rsch.v_rls_ltrt.pblcn_yr IS '발행 연도';
COMMENT ON COLUMN rsch.v_rls_ltrt.pblcn_ymd IS '발행 일자';
COMMENT ON COLUMN rsch.v_rls_ltrt.doi_no IS 'DOI 번호';
COMMENT ON COLUMN rsch.v_rls_ltrt.url_addr IS 'URL 주소';
COMMENT ON COLUMN rsch.v_rls_ltrt.lang_cd IS '언어 코드';
COMMENT ON COLUMN rsch.v_rls_ltrt.kywd_list IS '키워드 목록';
COMMENT ON COLUMN rsch.v_rls_ltrt.pblsg_type_list IS '출판 유형 목록';
COMMENT ON COLUMN rsch.v_rls_ltrt.rcntt_yn IS '철회 여부';
COMMENT ON COLUMN rsch.v_rls_ltrt.aut_cnt IS '저자 수';
COMMENT ON COLUMN rsch.v_rls_ltrt.embd_vctr IS '임베딩 벡터';
COMMENT ON COLUMN rsch.v_rls_ltrt.embd_mdl_nm IS '임베딩 모델 명';
COMMENT ON COLUMN rsch.v_rls_ltrt.etc_src_idntf_no_list IS '기타 출처 식별 번호 목록';
COMMENT ON COLUMN rsch.v_rls_ltrt.clct_dt IS '수집 일시';
COMMENT ON COLUMN rsch.v_rls_ltrt.eng_ttl IS '영문 제목';
COMMENT ON VIEW srch.v_updt_hldof IS '갱신 보류 뷰 — 관리자 알림 목록';
COMMENT ON COLUMN srch.v_updt_hldof.updt_sn IS '갱신 일련번호';
COMMENT ON COLUMN srch.v_updt_hldof.bgng_dt IS '시작 일시';
COMMENT ON COLUMN srch.v_updt_hldof.scp_cn IS '범위 내용';
COMMENT ON COLUMN srch.v_updt_hldof.updt_rsn_cn IS '갱신 사유 내용';
COMMENT ON COLUMN srch.v_updt_hldof.stts_cd IS '상태 코드';
COMMENT ON COLUMN srch.v_updt_hldof.fail_case_cd_list IS '실패 사례 코드 목록';
COMMENT ON COLUMN srch.v_updt_hldof.fail_cn IS '실패 내용';
COMMENT ON COLUMN srch.v_updt_hldof.err_cn IS '오류 내용';

-- 10) 데이터 안에 적힌 테이블 · 컬럼 이름 ----------------------------------------
-- 글 안의 'schema.table.column' · 'schema.table' 을 긴 것부터 바꿈 (설명 글이 붙어 있어도 됨)
DO $s$ DECLARE r record; k int; BEGIN
  FOR r IN SELECT * FROM (VALUES ('ai.call_log.call_id', 'ai.clot_log.clot_sn'), ('ai.call_log.model_cd', 'ai.clot_log.task_mdl_cd'), ('ai.call_log.endpoint_cd', 'ai.clot_log.mdl_lnkg_cd'), ('ai.call_log.input_chars', 'ai.clot_log.inpt_ltr_cnt'), ('ai.call_log.output_chars', 'ai.clot_log.otpt_ltr_cnt'), ('ai.call_log.tokens_in', 'ai.clot_log.inpt_tkn_cnt'), ('ai.call_log.tokens_out', 'ai.clot_log.otpt_tkn_cnt'), ('ai.call_log.item_cnt', 'ai.clot_log.prcs_nocs'), ('ai.call_log.latency_ms', 'ai.clot_log.rspns_hr_ms'), ('ai.call_log.is_ok', 'ai.clot_log.scs_yn'), ('ai.call_log.error_txt', 'ai.clot_log.err_cn'), ('ai.call_log.fallback_rank', 'ai.clot_log.lnkg_rnk'), ('ai.call_log.ref_type_nm', 'ai.clot_log.task_se_nm'), ('ai.call_log.ref_id', 'ai.clot_log.task_trgt_sn'), ('ai.call_log.called_at', 'ai.clot_log.clot_dt'), ('ai.endpoint.endpoint_cd', 'ai.mdl_lnkg.mdl_lnkg_cd'), ('ai.endpoint.provider_cd', 'ai.mdl_lnkg.splr_cd'), ('ai.endpoint.model_nm', 'ai.mdl_lnkg.mdl_nm'), ('ai.endpoint.kind_cd', 'ai.mdl_lnkg.mdl_knd_cd'), ('ai.endpoint.base_url', 'ai.mdl_lnkg.url_addr'), ('ai.endpoint.key_env_nm', 'ai.mdl_lnkg.cert_vrbl_nm'), ('ai.endpoint.status_cd', 'ai.mdl_lnkg.stts_cd'), ('ai.endpoint.dims', 'ai.mdl_lnkg.vctr_dim_cnt'), ('ai.endpoint.note_txt', 'ai.mdl_lnkg.rmrk_cn'), ('ai.endpoint.last_check_at', 'ai.mdl_lnkg.last_chck_dt'), ('ai.endpoint.last_check_ok', 'ai.mdl_lnkg.last_chck_scs_yn'), ('ai.endpoint.last_check_ms', 'ai.mdl_lnkg.last_chck_rspns_ms'), ('ai.endpoint.last_check_txt', 'ai.mdl_lnkg.last_chck_rslt_cn'), ('ai.endpoint.created_at', 'ai.mdl_lnkg.reg_dt'), ('ai.model.model_cd', 'ai.task_mdl.task_mdl_cd'), ('ai.model.model_nm', 'ai.task_mdl.mdl_nm'), ('ai.model.purpose_txt', 'ai.task_mdl.prps_cn'), ('ai.model.area_txt', 'ai.task_mdl.aplcn_scp_cn'), ('ai.model.model_type_cd', 'ai.task_mdl.mdl_type_cd'), ('ai.model.version_txt', 'ai.task_mdl.ver_nm'), ('ai.model.status_cd', 'ai.task_mdl.stts_cd'), ('ai.model.chain', 'ai.task_mdl.lnkg_seq_list'), ('ai.model.params_json', 'ai.task_mdl.clot_stng_cn'), ('ai.model.description_txt', 'ai.task_mdl.expln_cn'), ('ai.model.updated_at', 'ai.task_mdl.mdfcn_dt'), ('ai.train_set.train_set_id', 'ai.lrn_data.lrn_data_sn'), ('ai.train_set.train_set_nm', 'ai.lrn_data.lrn_data_nm'), ('ai.train_set.purpose_txt', 'ai.lrn_data.prps_cn'), ('ai.train_set.model_cd', 'ai.lrn_data.task_mdl_cd'), ('ai.train_set.source_txt', 'ai.lrn_data.src_cn'), ('ai.train_set.record_cnt', 'ai.lrn_data.nocs'), ('ai.train_set.items_json', 'ai.lrn_data.artcl_cn'), ('ai.train_set.quality_txt', 'ai.lrn_data.qlty_cn'), ('ai.train_set.created_at', 'ai.lrn_data.reg_dt'), ('aply.application.application_id', 'aply.utztn_aply.aply_sn'), ('aply.application.request_type_cd', 'aply.utztn_aply.aply_type_cd'), ('aply.application.applicant_nm', 'aply.utztn_aply.aplcnt_nm'), ('aply.application.affiliation_txt', 'aply.utztn_aply.ogdp_cn'), ('aply.application.title', 'aply.utztn_aply.ttl'), ('aply.application.purpose_txt', 'aply.utztn_aply.prps_cn'), ('aply.application.design_id', 'aply.utztn_aply.rsch_design_sn'), ('aply.application.cohort_query_id', 'aply.utztn_aply.cohrt_inq_sn'), ('aply.application.provide_type_cd', 'aply.utztn_aply.pvsn_mth_cd'), ('aply.application.status_cd', 'aply.utztn_aply.stts_cd'), ('aply.application.submitted_at', 'aply.utztn_aply.sbmsn_dt'), ('aply.application.created_at', 'aply.utztn_aply.reg_dt'), ('aply.application.updated_at', 'aply.utztn_aply.mdfcn_dt'), ('aply.application_doc.app_doc_id', 'aply.aply_doc.aply_doc_sn'), ('aply.application_doc.application_id', 'aply.aply_doc.aply_sn'), ('aply.application_doc.template_cd', 'aply.aply_doc.tmplt_cd'), ('aply.application_doc.template_version_no', 'aply.aply_doc.tmplt_ver_seq'), ('aply.application_doc.doc_type_cd', 'aply.aply_doc.doc_type_cd'), ('aply.application_doc.version_no', 'aply.aply_doc.ver_seq'), ('aply.application_doc.is_current', 'aply.aply_doc.now_yn'), ('aply.application_doc.sections_json', 'aply.aply_doc.sect_cn'), ('aply.application_doc.ref_document_ids', 'aply.aply_doc.qtn_ltrt_sn_list'), ('aply.application_doc.ext_refs_json', 'aply.aply_doc.otsd_qtn_cn'), ('aply.application_doc.memo_txt', 'aply.aply_doc.memo_cn'), ('aply.application_doc.created_at', 'aply.aply_doc.reg_dt'), ('aply.application_hist.hist_id', 'aply.aply_hstry.aply_hstry_sn'), ('aply.application_hist.application_id', 'aply.aply_hstry.aply_sn'), ('aply.application_hist.status_cd', 'aply.aply_hstry.stts_cd'), ('aply.application_hist.memo_txt', 'aply.aply_hstry.memo_cn'), ('aply.application_hist.changed_by', 'aply.aply_hstry.chnrg_id'), ('aply.application_hist.changed_at', 'aply.aply_hstry.chg_dt'), ('aply.application_item.application_id', 'aply.aply_trgt.aply_sn'), ('aply.application_item.offering_id', 'aply.aply_trgt.pvsn_sn'), ('aply.application_item.dataset_version_id', 'aply.aply_trgt.datst_ver_sn'), ('aply.cohort_dispatch.dispatch_id', 'aply.cohrt_inq_cnvy.cnvy_sn'), ('aply.cohort_dispatch.cohort_query_id', 'aply.cohrt_inq_cnvy.cohrt_inq_sn'), ('aply.cohort_dispatch.agent_id', 'aply.cohrt_inq_cnvy.agt_sn'), ('aply.cohort_dispatch.status_cd', 'aply.cohrt_inq_cnvy.stts_cd'), ('aply.cohort_dispatch.sent_at', 'aply.cohrt_inq_cnvy.trsm_dt'), ('aply.cohort_dispatch.done_at', 'aply.cohrt_inq_cnvy.cmptn_dt'), ('aply.cohort_dispatch.elapsed_ms', 'aply.cohrt_inq_cnvy.req_ms'), ('aply.cohort_dispatch.result_json', 'aply.cohrt_inq_cnvy.rslt_cn'), ('aply.cohort_dispatch.error_txt', 'aply.cohrt_inq_cnvy.err_cn'), ('aply.cohort_query.cohort_query_id', 'aply.cohrt_inq.cohrt_inq_sn'), ('aply.cohort_query.design_id', 'aply.cohrt_inq.rsch_design_sn'), ('aply.cohort_query.nl_txt', 'aply.cohrt_inq.orgtxt_cnd_cn'), ('aply.cohort_query.criteria_json', 'aply.cohrt_inq.cnd_cn'), ('aply.cohort_query.criteria_expanded', 'aply.cohrt_inq.expn_cnd_cn'), ('aply.cohort_query.requested_by', 'aply.cohrt_inq.rqstr_id'), ('aply.cohort_query.created_at', 'aply.cohrt_inq.reg_dt'), ('aply.doc_edit.edit_id', 'aply.doc_mdfcn_hstry.mdfcn_sn'), ('aply.doc_edit.app_doc_id', 'aply.doc_mdfcn_hstry.aply_doc_sn'), ('aply.doc_edit.section_key', 'aply.doc_mdfcn_hstry.sect_nm'), ('aply.doc_edit.ai_txt', 'aply.doc_mdfcn_hstry.ai_rcmdtn_cn'), ('aply.doc_edit.human_txt', 'aply.doc_mdfcn_hstry.last_cn'), ('aply.doc_edit.edit_ratio', 'aply.doc_mdfcn_hstry.mdfcn_rt'), ('aply.doc_edit.ai_call_id', 'aply.doc_mdfcn_hstry.clot_sn'), ('aply.doc_edit.created_at', 'aply.doc_mdfcn_hstry.reg_dt'), ('aply.doc_template.template_cd', 'aply.doc_tmplt.tmplt_cd'), ('aply.doc_template.template_nm', 'aply.doc_tmplt.tmplt_nm'), ('aply.doc_template.doc_type_cd', 'aply.doc_tmplt.doc_type_cd'), ('aply.doc_template.apply_to_txt', 'aply.doc_tmplt.aplcn_trgt_cn'), ('aply.doc_template.sections_json', 'aply.doc_tmplt.sect_cn'), ('aply.doc_template.version_no', 'aply.doc_tmplt.ver_seq'), ('aply.doc_template.updated_at', 'aply.doc_tmplt.mdfcn_dt'), ('aply.research_design.design_id', 'aply.rsch_design.rsch_design_sn'), ('aply.research_design.intent_txt', 'aply.rsch_design.rsch_prps_cn'), ('aply.research_design.design_json', 'aply.rsch_design.design_cn'), ('aply.research_design.validation_json', 'aply.rsch_design.vrfc_rslt_cn'), ('aply.research_design.size_check_json', 'aply.rsch_design.trgt_scl_cn'), ('aply.research_design.ai_call_id', 'aply.rsch_design.clot_sn'), ('aply.research_design.created_by', 'aply.rsch_design.rgtr_id'), ('aply.research_design.created_at', 'aply.rsch_design.reg_dt'), ('aply.research_design.updated_at', 'aply.rsch_design.mdfcn_dt'), ('cmm.agent.agent_id', 'com.agt.agt_sn'), ('cmm.agent.org_id', 'com.agt.inst_sn'), ('cmm.agent.agent_cd', 'com.agt.agt_cd'), ('cmm.agent.api_key_hash', 'com.agt.cert_hash_no'), ('cmm.agent.agent_version_txt', 'com.agt.agt_ver_nm'), ('cmm.agent.catalog_id', 'com.agt.ctlg_sn'), ('cmm.agent.last_heartbeat_at', 'com.agt.last_lnkg_idnty_dt'), ('cmm.agent.status_cd', 'com.agt.stts_cd'), ('cmm.agent.created_at', 'com.agt.reg_dt'), ('cmm.audit_log.audit_id', 'com.chg_hstry.chg_hstry_sn'), ('cmm.audit_log.entity_nm', 'com.chg_hstry.trgt_tbl_nm'), ('cmm.audit_log.entity_id', 'com.chg_hstry.trgt_sn'), ('cmm.audit_log.field_nm', 'com.chg_hstry.artcl_nm'), ('cmm.audit_log.action_cd', 'com.chg_hstry.chg_se_cd'), ('cmm.audit_log.before_json', 'com.chg_hstry.chg_bfr_cn'), ('cmm.audit_log.after_json', 'com.chg_hstry.chg_aftr_cn'), ('cmm.audit_log.reason_txt', 'com.chg_hstry.chg_rsn_cn'), ('cmm.audit_log.feedback_id', 'com.chg_hstry.mdfcn_dmnd_sn'), ('cmm.audit_log.changed_by', 'com.chg_hstry.chnrg_id'), ('cmm.audit_log.changed_at', 'com.chg_hstry.chg_dt'), ('cmm.code_set.code_set_id', 'com.cd_group.cd_group_sn'), ('cmm.code_set.set_cd', 'com.cd_group.cd_group_cd'), ('cmm.code_set.set_nm', 'com.cd_group.cd_group_nm'), ('cmm.code_set.system_type_cd', 'com.cd_group.src_type_cd'), ('cmm.code_set.system_nm', 'com.cd_group.src_nm'), ('cmm.code_set.version_txt', 'com.cd_group.ver_nm'), ('cmm.code_set.owner_org_id', 'com.cd_group.mng_inst_sn'), ('cmm.code_set.source_txt', 'com.cd_group.src_cn'), ('cmm.code_set.src_code_id', 'com.cd_group.orgtxt_cd_id'), ('cmm.code_value.code_value_id', 'com.cd.cd_sn'), ('cmm.code_value.code_set_id', 'com.cd.cd_group_sn'), ('cmm.code_value.code', 'com.cd.cd'), ('cmm.code_value.code_nm', 'com.cd.cd_nm'), ('cmm.code_value.display_nm', 'com.cd.indct_nm'), ('cmm.code_value.parent_code_value_id', 'com.cd.up_cd_sn'), ('cmm.code_value.match_terms', 'com.cd.jgmt_word_list'), ('cmm.code_value.eng_nm', 'com.cd.eng_nm'), ('cmm.code_value.synonyms', 'com.cd.synm_list'), ('cmm.code_value.domain_cd', 'com.cd.dmn_cd'), ('cmm.code_value.unit_txt', 'com.cd.unit_nm'), ('cmm.code_value.col_patterns', 'com.cd.col_ptrn_list'), ('cmm.code_value.is_group', 'com.cd.bndl_yn'), ('cmm.code_value.sort_no', 'com.cd.sort_seq'), ('cmm.code_value.is_active', 'com.cd.use_yn'), ('cmm.event_log.event_id', 'com.evt_log.evt_sn'), ('cmm.event_log.event_type_cd', 'com.evt_log.evt_se_cd'), ('cmm.event_log.event_cd', 'com.evt_log.evt_cd'), ('cmm.event_log.target_txt', 'com.evt_log.trgt_cn'), ('cmm.event_log.query_txt', 'com.evt_log.srwrd_cn'), ('cmm.event_log.actor_cd', 'com.evt_log.vstr_se_cd'), ('cmm.event_log.status_cd', 'com.evt_log.stts_cd'), ('cmm.event_log.record_cnt', 'com.evt_log.nocs'), ('cmm.event_log.bytes', 'com.evt_log.trsm_cpct'), ('cmm.event_log.message_txt', 'com.evt_log.msg_cn'), ('cmm.event_log.occurred_at', 'com.evt_log.ocrn_dt'), ('cmm.org_name.org_name_id', 'com.inst_nm_list.inst_nm_sn'), ('cmm.org_name.org_id', 'com.inst_nm_list.inst_sn'), ('cmm.org_name.org_nm', 'com.inst_nm_list.inst_nm'), ('cmm.org_name.name_type_cd', 'com.inst_nm_list.nm_type_cd'), ('cmm.org_name.valid_from_dt', 'com.inst_nm_list.use_bgng_ymd'), ('cmm.org_name.valid_to_dt', 'com.inst_nm_list.use_end_ymd'), ('cmm.org_name.is_search', 'com.inst_nm_list.srch_use_yn'), ('cmm.org_registry.registry_id', 'com.ofcl_inst_list.ofcl_inst_sn'), ('cmm.org_registry.src_cd', 'com.ofcl_inst_list.src_cd'), ('cmm.org_registry.src_key', 'com.ofcl_inst_list.src_idntf_no'), ('cmm.org_registry.official_nm', 'com.ofcl_inst_list.ofcl_nm'), ('cmm.org_registry.full_nm', 'com.ofcl_inst_list.whol_nm'), ('cmm.org_registry.parent_nm', 'com.ofcl_inst_list.up_inst_nm'), ('cmm.org_registry.region_nm', 'com.ofcl_inst_list.rgn_nm'), ('cmm.org_registry.kind_nm', 'com.ofcl_inst_list.knd_nm'), ('cmm.org_registry.open_dt', 'com.ofcl_inst_list.crt_ymd'), ('cmm.org_registry.close_dt', 'com.ofcl_inst_list.abl_ymd'), ('cmm.org_registry.prev_src_key', 'com.ofcl_inst_list.bfr_src_idntf_no'), ('cmm.org_registry.basis_url', 'com.ofcl_inst_list.bss_url_addr'), ('cmm.org_registry.basis_file_nm', 'com.ofcl_inst_list.crtr_file_nm'), ('cmm.org_registry.is_current', 'com.ofcl_inst_list.now_yn'), ('cmm.org_registry.first_seen_dt', 'com.ofcl_inst_list.frst_idnty_ymd'), ('cmm.org_registry.last_seen_dt', 'com.ofcl_inst_list.last_idnty_ymd'), ('cmm.org_registry.updated_at', 'com.ofcl_inst_list.mdfcn_dt'), ('cmm.organization.org_cd', 'com.inst.inst_cd'), ('cmm.organization.org_id', 'com.inst.inst_sn'), ('cmm.organization.org_nm', 'com.inst.inst_nm'), ('cmm.organization.org_type_cd', 'com.inst.inst_type_cd'), ('cmm.organization.parent_org_id', 'com.inst.up_inst_sn'), ('cmm.organization.found_type_cd', 'com.inst.fndn_se_cd'), ('cmm.organization.is_active', 'com.inst.use_yn'), ('cmm.organization.successor_org_id', 'com.inst.scsn_inst_sn'), ('cmm.organization.official_src_cd', 'com.inst.ofcl_src_cd'), ('cmm.organization.official_src_key', 'com.inst.ofcl_src_idntf_no'), ('cmm.organization.basis_url', 'com.inst.bss_url_addr'), ('cmm.organization.basis_file_nm', 'com.inst.crtr_file_nm'), ('cmm.organization.confirmed_by', 'com.inst.idfr_id'), ('cmm.organization.confirmed_dt', 'com.inst.idnty_ymd'), ('cmm.organization.biz_reg_no', 'com.inst.brno'), ('cmm.organization.ndi_token', 'com.inst.link_cert_no'), ('cmm.organization.region_nm', 'com.inst.rgn_nm'), ('cmm.organization.link_method_cd', 'com.inst.link_mth_cd'), ('cmm.organization.homepage_url', 'com.inst.hmpg_url_addr'), ('cmm.organization.created_at', 'com.inst.reg_dt'), ('cmm.organization.created_by', 'com.inst.rgtr_id'), ('cmm.organization.updated_at', 'com.inst.mdfcn_dt'), ('cmm.organization.updated_by', 'com.inst.mdfr_id'), ('meta.attribute.attribute_id', 'mtdt.atrb.atrb_sn'), ('meta.attribute.attr_cd', 'mtdt.atrb.atrb_cd'), ('meta.attribute.namespace_cd', 'mtdt.atrb.src_se_cd'), ('meta.attribute.class_cd', 'mtdt.atrb.cls_cd'), ('meta.attribute.rdf_property', 'mtdt.atrb.rdf_atrb_nm'), ('meta.attribute.en_nm', 'mtdt.atrb.eng_nm'), ('meta.attribute.label_ko', 'mtdt.atrb.korn_nm'), ('meta.attribute.definition_txt', 'mtdt.atrb.dfn_cn'), ('meta.attribute.meta_level_cd', 'mtdt.atrb.mtdt_level_cd'), ('meta.attribute.value_type_cd', 'mtdt.atrb.vl_type_cd'), ('meta.attribute.is_repeatable', 'mtdt.atrb.rept_prm_yn'), ('meta.attribute.code_set_id', 'mtdt.atrb.cd_group_sn'), ('meta.attribute.store_target_cd', 'mtdt.atrb.strg_pstn_cd'), ('meta.attribute.store_column_txt', 'mtdt.atrb.strg_col_nm'), ('meta.attribute.common_note_txt', 'mtdt.atrb.com_rmrk_cn'), ('meta.catalog.catalog_id', 'mtdt.ctlg.ctlg_sn'), ('meta.catalog.catalog_cd', 'mtdt.ctlg.ctlg_cd'), ('meta.catalog.parent_catalog_id', 'mtdt.ctlg.up_ctlg_sn'), ('meta.catalog.title', 'mtdt.ctlg.ttl'), ('meta.catalog.description_txt', 'mtdt.ctlg.expln_cn'), ('meta.catalog.publisher_org_id', 'mtdt.ctlg.pblcn_inst_sn'), ('meta.catalog.channel_cd', 'mtdt.ctlg.cnter_cd'), ('meta.catalog.homepage_url', 'mtdt.ctlg.hmpg_url_addr'), ('meta.catalog.license_txt', 'mtdt.ctlg.lcn_nm'), ('meta.catalog.language_cd', 'mtdt.ctlg.lang_cd'), ('meta.catalog.spatial_txt', 'mtdt.ctlg.rgn_scp_nm'), ('meta.catalog.theme_code_set_id', 'mtdt.ctlg.tpc_cd_group_sn'), ('meta.catalog.created_at', 'mtdt.ctlg.reg_dt'), ('meta.catalog.updated_at', 'mtdt.ctlg.mdfcn_dt'), ('meta.data_element.element_id', 'mtdt.datst_artcl.artcl_sn'), ('meta.data_element.table_id', 'mtdt.datst_artcl.datst_tbl_sn'), ('meta.data_element.element_no', 'mtdt.datst_artcl.artcl_seq'), ('meta.data_element.column_nm', 'mtdt.datst_artcl.col_nm'), ('meta.data_element.column_ko_nm', 'mtdt.datst_artcl.col_korn_nm'), ('meta.data_element.description_txt', 'mtdt.datst_artcl.expln_cn'), ('meta.data_element.data_type_txt', 'mtdt.datst_artcl.data_frm_nm'), ('meta.data_element.sample_value', 'mtdt.datst_artcl.exm_cn'), ('meta.data_element.is_provided', 'mtdt.datst_artcl.pvsn_yn'), ('meta.data_element.code_set_id', 'mtdt.datst_artcl.cd_group_sn'), ('meta.data_element.code_link_cd', 'mtdt.datst_artcl.cd_lnkg_mthd_cd'), ('meta.data_element.std_code_value_id', 'mtdt.datst_artcl.std_cd_sn'), ('meta.data_element.unit_txt', 'mtdt.datst_artcl.unit_nm'), ('meta.data_element.null_ratio', 'mtdt.datst_artcl.omsn_rt'), ('meta.data_element.distinct_cnt', 'mtdt.datst_artcl.unq_vl_cnt'), ('meta.data_element.min_value', 'mtdt.datst_artcl.min_cn'), ('meta.data_element.max_value', 'mtdt.datst_artcl.max_cn'), ('meta.data_element.top_values', 'mtdt.datst_artcl.freq_vl_cn'), ('meta.data_element.profiled_at', 'mtdt.datst_artcl.dgns_dt'), ('meta.data_table.table_id', 'mtdt.datst_tbl.datst_tbl_sn'), ('meta.data_table.dataset_version_id', 'mtdt.datst_tbl.datst_ver_sn'), ('meta.data_table.offering_id', 'mtdt.datst_tbl.pvsn_sn'), ('meta.data_table.table_no', 'mtdt.datst_tbl.tbl_seq'), ('meta.data_table.table_nm', 'mtdt.datst_tbl.tbl_eng_nm'), ('meta.data_table.table_ko_nm', 'mtdt.datst_tbl.tbl_korn_nm'), ('meta.data_table.detail_level_cd', 'mtdt.datst_tbl.dtl_level_cd'), ('meta.data_table.is_combined', 'mtdt.datst_tbl.cmbn_pvsn_yn'), ('meta.data_table.is_solo', 'mtdt.datst_tbl.sngl_pvsn_yn'), ('meta.data_table.start_yr', 'mtdt.datst_tbl.bgng_yr'), ('meta.data_table.end_yr', 'mtdt.datst_tbl.end_yr'), ('meta.data_table.min_dt', 'mtdt.datst_tbl.min_ymd'), ('meta.data_table.max_dt', 'mtdt.datst_tbl.max_ymd'), ('meta.data_table.patient_cnt', 'mtdt.datst_tbl.ptn_cnt'), ('meta.data_table.row_cnt', 'mtdt.datst_tbl.row_cnt'), ('meta.data_table.column_cnt', 'mtdt.datst_tbl.col_cnt'), ('meta.data_table.base_date_col', 'mtdt.datst_tbl.crtr_ymd_col_nm'), ('meta.data_table.description_txt', 'mtdt.datst_tbl.expln_cn'), ('meta.data_table.source_doc_id', 'mtdt.datst_tbl.sou_doc_sn'), ('meta.dataset.dataset_id', 'mtdt.datst.datst_sn'), ('meta.dataset.dataset_cd', 'mtdt.datst.datst_cd'), ('meta.dataset.parent_dataset_id', 'mtdt.datst.up_datst_sn'), ('meta.dataset.dataset_kind_cd', 'mtdt.datst.datst_knd_cd'), ('meta.dataset.category_cd', 'mtdt.datst.datst_se_cd'), ('meta.dataset.dataset_type_cd', 'mtdt.datst.datst_type_cd'), ('meta.dataset.lifecycle_cd', 'mtdt.datst.oper_stts_cd'), ('meta.dataset.current_version_id', 'mtdt.datst.now_ver_sn'), ('meta.dataset.lv3_source_ref', 'mtdt.datst.sou_lnkg_nm'), ('meta.dataset.created_at', 'mtdt.datst.reg_dt'), ('meta.dataset.created_by', 'mtdt.datst.rgtr_id'), ('meta.dataset_match.match_id', 'mtdt.datst_jgmt.jgmt_sn'), ('meta.dataset_match.offering_id', 'mtdt.datst_jgmt.pvsn_sn'), ('meta.dataset_match.target_dataset_id', 'mtdt.datst_jgmt.trgt_datst_sn'), ('meta.dataset_match.match_type_cd', 'mtdt.datst_jgmt.jgmt_type_cd'), ('meta.dataset_match.status_cd', 'mtdt.datst_jgmt.stts_cd'), ('meta.dataset_match.basis_txt', 'mtdt.datst_jgmt.bss_cn'), ('meta.dataset_match.decided_by', 'mtdt.datst_jgmt.jdg_id'), ('meta.dataset_match.decided_at', 'mtdt.datst_jgmt.jgmt_dt'), ('meta.dataset_version.dataset_version_id', 'mtdt.datst_ver.datst_ver_sn'), ('meta.dataset_version.dataset_id', 'mtdt.datst_ver.datst_sn'), ('meta.dataset_version.version_no', 'mtdt.datst_ver.ver_seq'), ('meta.dataset_version.profile_id', 'mtdt.datst_ver.std_ver_sn'), ('meta.dataset_version.batch_id', 'mtdt.datst_ver.load_sn'), ('meta.dataset_version.provider_org_id', 'mtdt.datst_ver.pvsn_inst_sn'), ('meta.dataset_version.status_cd', 'mtdt.datst_ver.stts_cd'), ('meta.dataset_version.reject_reason_txt', 'mtdt.datst_ver.rjct_rsn_cn'), ('meta.dataset_version.sensitive_check', 'mtdt.datst_ver.prvc_insp_cn'), ('meta.dataset_version.valid_from_at', 'mtdt.datst_ver.aplcn_bgng_dt'), ('meta.dataset_version.valid_to_at', 'mtdt.datst_ver.aplcn_end_dt'), ('meta.dataset_version.change_txt', 'mtdt.datst_ver.chg_cn'), ('meta.dataset_version.created_at', 'mtdt.datst_ver.reg_dt'), ('meta.dataset_version.created_by', 'mtdt.datst_ver.rgtr_id'), ('meta.dataset_version.updated_at', 'mtdt.datst_ver.mdfcn_dt'), ('meta.dataset_version.updated_by', 'mtdt.datst_ver.mdfr_id'), ('meta.feedback.feedback_id', 'mtdt.mdfcn_dmnd.mdfcn_dmnd_sn'), ('meta.feedback.offering_id', 'mtdt.mdfcn_dmnd.pvsn_sn'), ('meta.feedback.scope_txt', 'mtdt.mdfcn_dmnd.scp_cn'), ('meta.feedback.content_txt', 'mtdt.mdfcn_dmnd.dmnd_cn'), ('meta.feedback.status_cd', 'mtdt.mdfcn_dmnd.stts_cd'), ('meta.feedback.handled_txt', 'mtdt.mdfcn_dmnd.prcs_cn'), ('meta.feedback.created_at', 'mtdt.mdfcn_dmnd.reg_dt'), ('meta.feedback.handled_at', 'mtdt.mdfcn_dmnd.prcs_dt'), ('meta.feedback.handled_by', 'mtdt.mdfcn_dmnd.prcr_id'), ('meta.guide.guide_cd', 'mtdt.dtbk.dtbk_cd'), ('meta.guide.seq_txt', 'mtdt.dtbk.toc_no'), ('meta.guide.category_nm', 'mtdt.dtbk.clsf_nm'), ('meta.guide.org_id', 'mtdt.dtbk.inst_sn'), ('meta.guide.program_nm', 'mtdt.dtbk.biz_nm'), ('meta.guide.title', 'mtdt.dtbk.ttl'), ('meta.guide.difficulty_cd', 'mtdt.dtbk.dfclt_cd'), ('meta.guide.intro_txt', 'mtdt.dtbk.otln_cn'), ('meta.guide.scope_txt', 'mtdt.dtbk.scp_cn'), ('meta.guide.format_txt', 'mtdt.dtbk.data_shp_cn'), ('meta.guide.access_txt', 'mtdt.dtbk.data_acqs_cn'), ('meta.guide.linkage_txt', 'mtdt.dtbk.data_cmbn_cn'), ('meta.guide.structure_txt', 'mtdt.dtbk.data_cpst_cn'), ('meta.guide.studies_txt', 'mtdt.dtbk.rsch_case_cn'), ('meta.guide.memo_txt', 'mtdt.dtbk.memo_cn'), ('meta.guide.updated_at', 'mtdt.dtbk.mdfcn_dt'), ('meta.load_batch.batch_id', 'mtdt.load_bndl.load_sn'), ('meta.load_batch.batch_nm', 'mtdt.load_bndl.load_nm'), ('meta.load_batch.upload_type_cd', 'mtdt.load_bndl.load_type_cd'), ('meta.load_batch.source_type_cd', 'mtdt.load_bndl.sou_shp_cd'), ('meta.load_batch.source_row_cnt', 'mtdt.load_bndl.sou_row_cnt'), ('meta.load_batch.loaded_cnt', 'mtdt.load_bndl.load_row_cnt'), ('meta.load_batch.held_cnt', 'mtdt.load_bndl.hldof_row_cnt'), ('meta.load_batch.status_cd', 'mtdt.load_bndl.stts_cd'), ('meta.load_batch.applied_at', 'mtdt.load_bndl.rflt_dt'), ('meta.load_batch.created_at', 'mtdt.load_bndl.reg_dt'), ('meta.load_batch.created_by', 'mtdt.load_bndl.rgtr_id'), ('meta.metadata_value.value_id', 'mtdt.mtdt_vl.vl_sn'), ('meta.metadata_value.dataset_version_id', 'mtdt.mtdt_vl.datst_ver_sn'), ('meta.metadata_value.attribute_id', 'mtdt.mtdt_vl.atrb_sn'), ('meta.metadata_value.offering_id', 'mtdt.mtdt_vl.pvsn_sn'), ('meta.metadata_value.value_no', 'mtdt.mtdt_vl.vl_seq'), ('meta.metadata_value.lang_cd', 'mtdt.mtdt_vl.lang_cd'), ('meta.metadata_value.value_txt', 'mtdt.mtdt_vl.vl_cn'), ('meta.metadata_value.value_num', 'mtdt.mtdt_vl.vl_cnt'), ('meta.metadata_value.value_dt', 'mtdt.mtdt_vl.vl_ymd'), ('meta.metadata_value.value_end_dt', 'mtdt.mtdt_vl.vl_end_ymd'), ('meta.metadata_value.value_uri', 'mtdt.mtdt_vl.vl_url_addr'), ('meta.metadata_value.code_value_id', 'mtdt.mtdt_vl.cd_sn'), ('meta.metadata_value.org_id', 'mtdt.mtdt_vl.inst_sn'), ('meta.metadata_value.raw_value', 'mtdt.mtdt_vl.orgtxt_cn'), ('meta.metadata_value.origin_cd', 'mtdt.mtdt_vl.vl_src_cd'), ('meta.metadata_value.fill_status_cd', 'mtdt.mtdt_vl.stsf_stts_cd'), ('meta.metadata_value.is_preferred', 'mtdt.mtdt_vl.rprs_yn'), ('meta.metadata_value.review_cd', 'mtdt.mtdt_vl.rvw_stts_cd'), ('meta.metadata_value.note_txt', 'mtdt.mtdt_vl.rmrk_cn'), ('meta.metadata_value.evidence_doc_id', 'mtdt.mtdt_vl.bss_doc_sn'), ('meta.metadata_value.evidence_loc_txt', 'mtdt.mtdt_vl.bss_pstn_cn'), ('meta.metadata_value.evidence_quote_txt', 'mtdt.mtdt_vl.bss_orgtxt_cn'), ('meta.metadata_value.created_at', 'mtdt.mtdt_vl.reg_dt'), ('meta.metadata_value.created_by', 'mtdt.mtdt_vl.rgtr_id'), ('meta.offering.offering_id', 'mtdt.pvsn.pvsn_sn'), ('meta.offering.offering_cd', 'mtdt.pvsn.pvsn_cd'), ('meta.offering.dataset_id', 'mtdt.pvsn.datst_sn'), ('meta.offering.catalog_id', 'mtdt.pvsn.ctlg_sn'), ('meta.offering.provider_type_cd', 'mtdt.pvsn.pvsn_type_cd'), ('meta.offering.access_type_cd', 'mtdt.pvsn.aply_mth_cd'), ('meta.offering.access_url', 'mtdt.pvsn.acs_url_addr'), ('meta.offering.apply_channel_nm', 'mtdt.pvsn.aply_cnter_nm'), ('meta.offering.apply_txt', 'mtdt.pvsn.aply_prcdr_cn'), ('meta.offering.difficulty_cd', 'mtdt.pvsn.dfclt_cd'), ('meta.offering.irb_txt', 'mtdt.pvsn.dlbr_cn'), ('meta.offering.cost_txt', 'mtdt.pvsn.cst_cn'), ('meta.offering.restriction_txt', 'mtdt.pvsn.lmt_cn'), ('meta.offering.guide_cd', 'mtdt.pvsn.dtbk_cd'), ('meta.offering.status_cd', 'mtdt.pvsn.stts_cd'), ('meta.offering.hold_reason_txt', 'mtdt.pvsn.hldof_rsn_cn'), ('meta.offering.created_at', 'mtdt.pvsn.reg_dt'), ('meta.offering.created_by', 'mtdt.pvsn.rgtr_id'), ('meta.offering.updated_at', 'mtdt.pvsn.mdfcn_dt'), ('meta.offering.updated_by', 'mtdt.pvsn.mdfr_id'), ('meta.profile.profile_id', 'mtdt.std_ver.std_ver_sn'), ('meta.profile.profile_nm', 'mtdt.std_ver.std_nm'), ('meta.profile.version_txt', 'mtdt.std_ver.ver_nm'), ('meta.profile.released_dt', 'mtdt.std_ver.pblcn_ymd'), ('meta.profile.status_cd', 'mtdt.std_ver.stts_cd'), ('meta.profile.change_txt', 'mtdt.std_ver.chg_cn'), ('meta.profile.owner_org_id', 'mtdt.std_ver.mng_inst_sn'), ('meta.profile.source_url', 'mtdt.std_ver.orgtxt_url_addr'), ('meta.profile_attribute.profile_id', 'mtdt.std_ver_atrb.std_ver_sn'), ('meta.profile_attribute.attribute_id', 'mtdt.std_ver_atrb.atrb_sn'), ('meta.profile_attribute.requirement_cd', 'mtdt.std_ver_atrb.rqt_level_cd'), ('meta.profile_attribute.display_no', 'mtdt.std_ver_atrb.indct_seq'), ('meta.profile_attribute.is_active', 'mtdt.std_ver_atrb.use_yn'), ('meta.quality_result.quality_id', 'mtdt.qlty_dgns_rslt.qlty_dgns_sn'), ('meta.quality_result.dataset_version_id', 'mtdt.qlty_dgns_rslt.datst_ver_sn'), ('meta.quality_result.table_id', 'mtdt.qlty_dgns_rslt.datst_tbl_sn'), ('meta.quality_result.element_id', 'mtdt.qlty_dgns_rslt.artcl_sn'), ('meta.quality_result.rule_cd', 'mtdt.qlty_dgns_rslt.dgns_rul_cd'), ('meta.quality_result.checked_cnt', 'mtdt.qlty_dgns_rslt.insp_nocs'), ('meta.quality_result.error_cnt', 'mtdt.qlty_dgns_rslt.err_nocs'), ('meta.quality_result.error_ratio', 'mtdt.qlty_dgns_rslt.err_rt'), ('meta.quality_result.run_at', 'mtdt.qlty_dgns_rslt.excn_dt'), ('meta.source_doc.source_doc_id', 'mtdt.sou_doc.sou_doc_sn'), ('meta.source_doc.batch_id', 'mtdt.sou_doc.load_sn'), ('meta.source_doc.org_id', 'mtdt.sou_doc.inst_sn'), ('meta.source_doc.file_nm', 'mtdt.sou_doc.file_nm'), ('meta.source_doc.file_path', 'mtdt.sou_doc.file_path_nm'), ('meta.source_doc.file_checksum', 'mtdt.sou_doc.file_hash_no'), ('meta.source_doc.doc_format_cd', 'mtdt.sou_doc.doc_frm_cd'), ('meta.source_doc.doc_kind_cd', 'mtdt.sou_doc.doc_knd_cd'), ('meta.source_doc.doc_yr', 'mtdt.sou_doc.doc_yr'), ('meta.source_doc.use_cd', 'mtdt.sou_doc.utlz_se_cd'), ('rsch.dataset_document.dataset_id', 'rsch.datst_ltrt.datst_sn'), ('rsch.dataset_document.document_id', 'rsch.datst_ltrt.ltrt_sn'), ('rsch.dataset_document.query_id', 'rsch.datst_ltrt.srch_cnd_sn'), ('rsch.dataset_document.link_level_cd', 'rsch.datst_ltrt.lnkg_level_cd'), ('rsch.dataset_document.offering_id', 'rsch.datst_ltrt.pvsn_sn'), ('rsch.dataset_document.verdict_cd', 'rsch.datst_ltrt.jgmt_cd'), ('rsch.dataset_document.judged_by_cd', 'rsch.datst_ltrt.jgmt_mnbd_cd'), ('rsch.dataset_document.judge_reason_txt', 'rsch.datst_ltrt.jgmt_rsn_cn'), ('rsch.dataset_document.evidence_txt', 'rsch.datst_ltrt.bss_cn'), ('rsch.dataset_document.judge_model_nm', 'rsch.datst_ltrt.jgmt_mdl_nm'), ('rsch.dataset_document.judged_at', 'rsch.datst_ltrt.jgmt_dt'), ('rsch.dataset_document.approval_cd', 'rsch.datst_ltrt.aprv_cd'), ('rsch.dataset_document.approved_by', 'rsch.datst_ltrt.autzr_id'), ('rsch.dataset_document.approved_at', 'rsch.datst_ltrt.aprv_dt'), ('rsch.dataset_document.memo_txt', 'rsch.datst_ltrt.memo_cn'), ('rsch.dataset_document.found_at', 'rsch.datst_ltrt.lnkg_dt'), ('rsch.document.document_id', 'rsch.ltrt.ltrt_sn'), ('rsch.document.source_cd', 'rsch.ltrt.src_cd'), ('rsch.document.source_key', 'rsch.ltrt.src_idntf_no'), ('rsch.document.doc_type_cd', 'rsch.ltrt.doc_type_cd'), ('rsch.document.title', 'rsch.ltrt.ttl'), ('rsch.document.abstract_txt', 'rsch.ltrt.abst_cn'), ('rsch.document.venue_nm', 'rsch.ltrt.ispl_nm'), ('rsch.document.pub_yr', 'rsch.ltrt.pblcn_yr'), ('rsch.document.pub_dt', 'rsch.ltrt.pblcn_ymd'), ('rsch.document.doi', 'rsch.ltrt.doi_no'), ('rsch.document.url', 'rsch.ltrt.url_addr'), ('rsch.document.lang_cd', 'rsch.ltrt.lang_cd'), ('rsch.document.keywords', 'rsch.ltrt.kywd_list'), ('rsch.document.pub_types', 'rsch.ltrt.pblsg_type_list'), ('rsch.document.is_retracted', 'rsch.ltrt.rcntt_yn'), ('rsch.document.author_cnt', 'rsch.ltrt.aut_cnt'), ('rsch.document.embedding', 'rsch.ltrt.embd_vctr'), ('rsch.document.embed_model_nm', 'rsch.ltrt.embd_mdl_nm'), ('rsch.document.alt_keys', 'rsch.ltrt.etc_src_idntf_no_list'), ('rsch.document.collected_at', 'rsch.ltrt.clct_dt'), ('rsch.document.title_en', 'rsch.ltrt.eng_ttl'), ('rsch.document.oneline_ko', 'rsch.ltrt.smry_cn'), ('rsch.document.oneline_model_nm', 'rsch.ltrt.smry_mdl_nm'), ('rsch.document.oneline_at', 'rsch.ltrt.smry_dt'), ('rsch.document_author.document_id', 'rsch.ltrt_aut.ltrt_sn'), ('rsch.document_author.author_no', 'rsch.ltrt_aut.aut_seq'), ('rsch.document_author.full_nm', 'rsch.ltrt_aut.whol_nm'), ('rsch.document_author.short_nm', 'rsch.ltrt_aut.aut_abbr_nm'), ('rsch.document_author.orcid', 'rsch.ltrt_aut.orcid_no'), ('rsch.document_author.affiliation_txt', 'rsch.ltrt_aut.ogdp_cn'), ('rsch.document_author.org_id', 'rsch.ltrt_aut.inst_sn'), ('rsch.document_author.org_nm', 'rsch.ltrt_aut.inst_nm'), ('rsch.document_author.researcher_id', 'rsch.ltrt_aut.rscr_sn'), ('rsch.researcher.researcher_id', 'rsch.rscr.rscr_sn'), ('rsch.researcher.researcher_key', 'rsch.rscr.rscr_idntf_no'), ('rsch.researcher.display_nm', 'rsch.rscr.indct_nm'), ('rsch.researcher.orcid', 'rsch.rscr.orcid_no'), ('rsch.researcher.main_org_nms', 'rsch.rscr.main_inst_nm_list'), ('rsch.researcher.paper_cnt', 'rsch.rscr.thss_cnt'), ('rsch.researcher.first_cnt', 'rsch.rscr.praut_thss_cnt'), ('rsch.researcher.last_cnt', 'rsch.rscr.craut_thss_cnt'), ('rsch.researcher.refreshed_at', 'rsch.rscr.updt_dt'), ('rsch.researcher_rule.rule_id', 'rsch.rscr_rul.rul_sn'), ('rsch.researcher_rule.rule_kind_cd', 'rsch.rscr_rul.rul_se_cd'), ('rsch.researcher_rule.document_id', 'rsch.rscr_rul.ltrt_sn'), ('rsch.researcher_rule.full_nm', 'rsch.rscr_rul.whol_nm'), ('rsch.researcher_rule.researcher_tag', 'rsch.rscr_rul.rscr_tag_nm'), ('rsch.researcher_rule.reason_cd', 'rsch.rscr_rul.rsn_cd'), ('rsch.researcher_rule.target_keys', 'rsch.rscr_rul.trgt_rscr_idntf_no_list'), ('rsch.researcher_rule.decision_cd', 'rsch.rscr_rul.jgmt_cd'), ('rsch.researcher_rule.decided_by', 'rsch.rscr_rul.jdg_id'), ('rsch.researcher_rule.decided_dt', 'rsch.rscr_rul.jgmt_ymd'), ('rsch.researcher_rule.memo_txt', 'rsch.rscr_rul.memo_cn'), ('rsch.search_query.query_id', 'rsch.srch_cnd.srch_cnd_sn'), ('rsch.search_query.query_cd', 'rsch.srch_cnd.srch_cnd_cd'), ('rsch.search_query.query_set_cd', 'rsch.srch_cnd.srch_cnd_bndl_cd'), ('rsch.search_query.source_cd', 'rsch.srch_cnd.src_cd'), ('rsch.search_query.author_cd', 'rsch.srch_cnd.wrt_mnbd_cd'), ('rsch.search_query.dataset_ids', 'rsch.srch_cnd.datst_sn_list'), ('rsch.search_query.query_txt', 'rsch.srch_cnd.srch_cnd_cn'), ('rsch.search_query.spec_json', 'rsch.srch_cnd.rul_inpt_cn'), ('rsch.search_query.build_log', 'rsch.srch_cnd.rul_jgmt_cn'), ('rsch.search_query.alloc_rule_cd', 'rsch.srch_cnd.aprt_rul_cd'), ('rsch.search_query.criteria_txt', 'rsch.srch_cnd.jgmt_crtr_cn'), ('rsch.search_query.period_from_yr', 'rsch.srch_cnd.clct_bgng_yr'), ('rsch.search_query.period_to_yr', 'rsch.srch_cnd.clct_end_yr'), ('rsch.search_query.hit_cnt', 'rsch.srch_cnd.srch_nocs'), ('rsch.search_query.run_at', 'rsch.srch_cnd.excn_dt'), ('rsch.search_query.is_active', 'rsch.srch_cnd.use_yn'), ('srch.refresh_run.refresh_id', 'srch.srch_updt_hstry.updt_sn'), ('srch.refresh_run.scope_txt', 'srch.srch_updt_hstry.scp_cn'), ('srch.refresh_run.dataset_ids', 'srch.srch_updt_hstry.datst_sn_list'), ('srch.refresh_run.trigger_txt', 'srch.srch_updt_hstry.updt_rsn_cn'), ('srch.refresh_run.started_at', 'srch.srch_updt_hstry.bgng_dt'), ('srch.refresh_run.finished_at', 'srch.srch_updt_hstry.end_dt'), ('srch.refresh_run.status_cd', 'srch.srch_updt_hstry.stts_cd'), ('srch.refresh_run.doc_cnt', 'srch.srch_updt_hstry.srch_doc_cnt'), ('srch.refresh_run.pass_cnt', 'srch.srch_updt_hstry.pass_case_cnt'), ('srch.refresh_run.fail_cnt', 'srch.srch_updt_hstry.fail_case_cnt'), ('srch.refresh_run.fail_cases', 'srch.srch_updt_hstry.fail_case_cd_list'), ('srch.refresh_run.fail_txt', 'srch.srch_updt_hstry.fail_cn'), ('srch.refresh_run.is_forced', 'srch.srch_updt_hstry.frc_rflt_yn'), ('srch.refresh_run.requested_by', 'srch.srch_updt_hstry.rqstr_id'), ('srch.refresh_run.error_txt', 'srch.srch_updt_hstry.err_cn'), ('srch.refresh_run.resolved_txt', 'srch.srch_updt_hstry.prcs_cn'), ('srch.refresh_run.resolved_by', 'srch.srch_updt_hstry.prcr_id'), ('srch.refresh_run.resolved_at', 'srch.srch_updt_hstry.prcs_dt'), ('srch.search_doc.offering_id', 'srch.srch_doc.pvsn_sn'), ('srch.search_doc.dataset_id', 'srch.srch_doc.datst_sn'), ('srch.search_doc.dataset_version_id', 'srch.srch_doc.datst_ver_sn'), ('srch.search_doc.offering_cd', 'srch.srch_doc.pvsn_cd'), ('srch.search_doc.title', 'srch.srch_doc.ttl'), ('srch.search_doc.org_id', 'srch.srch_doc.inst_sn'), ('srch.search_doc.org_nm', 'srch.srch_doc.inst_nm'), ('srch.search_doc.provider_type_cd', 'srch.srch_doc.pvsn_type_cd'), ('srch.search_doc.category_cd', 'srch.srch_doc.datst_se_cd'), ('srch.search_doc.channel_cd', 'srch.srch_doc.cnter_cd'), ('srch.search_doc.themes', 'srch.srch_doc.tpc_list'), ('srch.search_doc.keywords', 'srch.srch_doc.kywd_list'), ('srch.search_doc.description_txt', 'srch.srch_doc.expln_cn'), ('srch.search_doc.item_info_txt', 'srch.srch_doc.artcl_info_cn'), ('srch.search_doc.table_names_txt', 'srch.srch_doc.tbl_nm_cn'), ('srch.search_doc.note_txt', 'srch.srch_doc.rmrk_cn'), ('srch.search_doc.period_start_yr', 'srch.srch_doc.clct_bgng_yr'), ('srch.search_doc.period_end_yr', 'srch.srch_doc.clct_end_yr'), ('srch.search_doc.period_txt', 'srch.srch_doc.clct_prd_cn'), ('srch.search_doc.period_yrs', 'srch.srch_doc.clct_yr_list'), ('srch.search_doc.apply_channel_nm', 'srch.srch_doc.aply_cnter_nm'), ('srch.search_doc.apply_txt', 'srch.srch_doc.aply_prcdr_cn'), ('srch.search_doc.difficulty_cd', 'srch.srch_doc.dfclt_cd'), ('srch.search_doc.irb_txt', 'srch.srch_doc.dlbr_cn'), ('srch.search_doc.cost_txt', 'srch.srch_doc.cst_cn'), ('srch.search_doc.table_cnt', 'srch.srch_doc.tbl_cnt'), ('srch.search_doc.paper_cnt', 'srch.srch_doc.thss_cnt'), ('srch.search_doc.patient_txt', 'srch.srch_doc.ptn_cnt_cn'), ('srch.search_doc.updated_raw', 'srch.srch_doc.updt_orgtxt_cn'), ('srch.search_doc.updated_norm', 'srch.srch_doc.updt_tmng_nm'), ('srch.search_doc.update_cycle_txt', 'srch.srch_doc.updt_cycle_cn'), ('srch.search_doc.search_level_cd', 'srch.srch_doc.srch_level_cd'), ('srch.search_doc.same_data_cnt', 'srch.srch_doc.dpcn_pvsn_cnt'), ('srch.search_doc.view_cnt', 'srch.srch_doc.inq_cnt'), ('srch.search_doc.apply_cnt', 'srch.srch_doc.aply_cnt'), ('srch.search_doc.person_cnt', 'srch.srch_doc.trpr_cnt'), ('srch.search_doc.record_cnt', 'srch.srch_doc.nocs'), ('srch.search_doc.lv2_txt', 'srch.srch_doc.artcl_nm_cn'), ('srch.search_doc.embedding', 'srch.srch_doc.embd_vctr'), ('srch.search_doc.embed_model_nm', 'srch.srch_doc.embd_mdl_nm'), ('srch.search_doc.refreshed_at', 'srch.srch_doc.updt_dt'), ('srch.search_weight.field_cd', 'srch.srch_wgvl.srch_artcl_cd'), ('srch.search_weight.field_nm', 'srch.srch_wgvl.artcl_nm'), ('srch.search_weight.weight_num', 'srch.srch_wgvl.wgvl_scr'), ('srch.test_case.case_cd', 'srch.srch_test_case.test_case_cd'), ('srch.test_case.case_type_cd', 'srch.srch_test_case.case_type_cd'), ('srch.test_case.query_txt', 'srch.srch_test_case.srwrd_cn'), ('srch.test_case.filters', 'srch.srch_test_case.fltr_cn'), ('srch.test_case.expected_cnt', 'srch.srch_test_case.expt_nocs'), ('srch.test_case.expected_cds', 'srch.srch_test_case.expt_pvsn_cd_list'), ('srch.test_case.source_txt', 'srch.srch_test_case.src_cn'), ('srch.test_case.snapshot_cd', 'srch.srch_test_case.crtr_data_cd'), ('srch.test_case.agreed_dt', 'srch.srch_test_case.acrd_ymd'), ('srch.test_case.is_active', 'srch.srch_test_case.use_yn'), ('srch.test_case.is_blocking', 'srch.srch_test_case.shtot_yn'), ('srch.test_case.note_txt', 'srch.srch_test_case.rmrk_cn'), ('ai.call_log', 'ai.clot_log'), ('ai.endpoint', 'ai.mdl_lnkg'), ('ai.model', 'ai.task_mdl'), ('ai.train_set', 'ai.lrn_data'), ('aply.application', 'aply.utztn_aply'), ('aply.application_doc', 'aply.aply_doc'), ('aply.application_hist', 'aply.aply_hstry'), ('aply.application_item', 'aply.aply_trgt'), ('aply.cohort_dispatch', 'aply.cohrt_inq_cnvy'), ('aply.cohort_query', 'aply.cohrt_inq'), ('aply.doc_edit', 'aply.doc_mdfcn_hstry'), ('aply.doc_template', 'aply.doc_tmplt'), ('aply.research_design', 'aply.rsch_design'), ('cmm.agent', 'com.agt'), ('cmm.audit_log', 'com.chg_hstry'), ('cmm.code_set', 'com.cd_group'), ('cmm.code_value', 'com.cd'), ('cmm.event_log', 'com.evt_log'), ('cmm.org_name', 'com.inst_nm_list'), ('cmm.org_registry', 'com.ofcl_inst_list'), ('cmm.organization', 'com.inst'), ('meta.attribute', 'mtdt.atrb'), ('meta.catalog', 'mtdt.ctlg'), ('meta.data_element', 'mtdt.datst_artcl'), ('meta.data_table', 'mtdt.datst_tbl'), ('meta.dataset', 'mtdt.datst'), ('meta.dataset_match', 'mtdt.datst_jgmt'), ('meta.dataset_version', 'mtdt.datst_ver'), ('meta.feedback', 'mtdt.mdfcn_dmnd'), ('meta.guide', 'mtdt.dtbk'), ('meta.load_batch', 'mtdt.load_bndl'), ('meta.metadata_value', 'mtdt.mtdt_vl'), ('meta.offering', 'mtdt.pvsn'), ('meta.profile', 'mtdt.std_ver'), ('meta.profile_attribute', 'mtdt.std_ver_atrb'), ('meta.quality_result', 'mtdt.qlty_dgns_rslt'), ('meta.source_doc', 'mtdt.sou_doc'), ('rsch.dataset_document', 'rsch.datst_ltrt'), ('rsch.document', 'rsch.ltrt'), ('rsch.document_author', 'rsch.ltrt_aut'), ('rsch.researcher', 'rsch.rscr'), ('rsch.researcher_rule', 'rsch.rscr_rul'), ('rsch.search_query', 'rsch.srch_cnd'), ('srch.refresh_run', 'srch.srch_updt_hstry'), ('srch.search_doc', 'srch.srch_doc'), ('srch.search_weight', 'srch.srch_wgvl'), ('srch.test_case', 'srch.srch_test_case'), ('meta.v_count', 'mtdt.v_nocs'), ('meta.v_fill_rate', 'mtdt.v_stsf_prst'), ('meta.v_value', 'mtdt.v_vl_inq'), ('rsch.v_public_document', 'rsch.v_rls_ltrt'), ('srch.v_refresh_hold', 'srch.v_updt_hldof')) x(o, n) ORDER BY length(o) DESC LOOP
    UPDATE mtdt.atrb SET strg_col_nm = regexp_replace(strg_col_nm, '\m' || replace(r.o, '.', '\.') || '\M', r.n, 'g')
     WHERE strg_col_nm ~ ('\m' || replace(r.o, '.', '\.') || '\M');
  END LOOP;
  SELECT count(*) INTO k FROM mtdt.atrb WHERE strg_col_nm ~ '\m(cmm|meta)\.';
  IF k > 0 THEN RAISE NOTICE 'V0011: 속성 저장 위치 글에 예전 스키마 이름이 % 건 남음 (설명 글 — 동작에는 영향 없음)', k; END IF;
END $s$;

-- 끝 점검
DO $end$ BEGIN
  IF to_regnamespace('cmm') IS NOT NULL OR to_regnamespace('meta') IS NOT NULL THEN RAISE EXCEPTION 'V0011: 예전 스키마가 남음'; END IF;
  IF (SELECT count(*) FROM information_schema.tables WHERE table_schema IN ('ai','aply','com','mtdt','rsch','srch')) <> 52 THEN
    RAISE EXCEPTION 'V0011: 테이블 · 뷰 수가 52가 아님'; END IF;
END $end$;

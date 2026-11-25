-- =====================================================================
-- v0.2(+옛 hdp) → v0.3 데이터 이관  (2026-11-18)
--  전제: 옛 스키마는 이름만 바뀐 상태 — v02_cmm · v02_meta · v02_srch · v02_rsch · v02_hdp
--        새 스키마(cmm · meta · srch · rsch · aply · ai)는 hdp_v03_ddl.sql 로 막 만든 빈 상태
--  pmd · kci 스키마는 건드리지 않음
--  일련번호는 옛 값을 그대로 유지(OVERRIDING SYSTEM VALUE) → 끝에서 시퀀스를 최댓값 뒤로 맞춤
--  버리는 것(11/17 결정): 시험용 신청서 · 연구설계 · 코호트 질의 · 신청 문서 기록
-- =====================================================================

CREATE OR REPLACE FUNCTION pg_temp.sync_seq() RETURNS void LANGUAGE plpgsql AS $f$
DECLARE r record; m bigint;
BEGIN
  FOR r IN SELECT c.table_schema s, c.table_name t, c.column_name col FROM information_schema.columns c
           WHERE c.is_identity = 'YES' AND c.table_schema IN ('cmm','meta','srch','rsch','aply','ai') LOOP
    EXECUTE format('SELECT max(%I) FROM %I.%I', r.col, r.s, r.t) INTO m;
    EXECUTE format('SELECT setval(pg_get_serial_sequence(%L, %L), %s, %s)', r.s || '.' || r.t, r.col, coalesce(m, 1), (m IS NOT NULL)::text);
  END LOOP;
END $f$;

-- ---------------------------------------------------------------- cmm
INSERT INTO cmm.organization (org_id, org_nm, org_type_cd, parent_org_id, successor_org_id, biz_reg_no, ndi_token,
       region_nm, link_method_cd, homepage_url, is_active, created_at, created_by, updated_at, updated_by)
OVERRIDING SYSTEM VALUE
SELECT o.org_id, o.org_nm, o.org_type_cd, NULL, NULL, o.biz_reg_no, o.ndi_token,
       t.region, t.link_method, o.homepage_url, o.is_active, o.created_at, o.created_by, o.updated_at, o.updated_by
FROM v02_cmm.organization o LEFT JOIN v02_hdp.tb_org t ON t.org_nm = o.org_nm;
UPDATE cmm.organization n SET parent_org_id = o.parent_org_id, successor_org_id = o.successor_org_id
FROM v02_cmm.organization o WHERE o.org_id = n.org_id AND (o.parent_org_id IS NOT NULL OR o.successor_org_id IS NOT NULL);

INSERT INTO cmm.org_name (org_name_id, org_id, name_nm, name_type_cd, valid_from_dt, valid_to_dt, is_search)
OVERRIDING SYSTEM VALUE SELECT * FROM v02_cmm.org_name;

-- 코드 그룹: 옛 코드 체계 정보를 그룹의 컬럼으로 (Q3')
INSERT INTO cmm.code_set (code_set_id, set_cd, set_nm, system_type_cd, system_nm, version_txt, owner_org_id, source_txt, src_code_id)
OVERRIDING SYSTEM VALUE
SELECT s.code_set_id, s.set_cd, s.set_nm, coalesce(c.system_type_cd, 'PORTAL'), c.system_nm, c.version_txt, c.owner_org_id, c.source_txt, s.src_code_id
FROM v02_cmm.code_set s LEFT JOIN v02_cmm.code_system c USING (code_system_id);
SELECT pg_temp.sync_seq();
-- 코드 그룹이 하나도 없던 외부 체계(KCD · LOINC · SNOMED …)는 그룹 1개로
INSERT INTO cmm.code_set (set_cd, set_nm, system_type_cd, system_nm, version_txt, owner_org_id, source_txt)
SELECT c.system_cd, c.system_nm, c.system_type_cd, c.system_nm, c.version_txt, c.owner_org_id, c.source_txt
FROM v02_cmm.code_system c WHERE NOT EXISTS (SELECT 1 FROM v02_cmm.code_set s WHERE s.code_system_id = c.code_system_id);

INSERT INTO cmm.code_value (code_value_id, code_set_id, code, code_nm, display_nm, parent_code_value_id, match_terms, sort_no, is_active)
OVERRIDING SYSTEM VALUE
SELECT code_value_id, code_set_id, code, code_nm, display_nm, NULL, match_terms, sort_no, is_active FROM v02_cmm.code_value;
UPDATE cmm.code_value n SET parent_code_value_id = o.parent_code_value_id
FROM v02_cmm.code_value o WHERE o.code_value_id = n.code_value_id AND o.parent_code_value_id IS NOT NULL;

SELECT pg_temp.sync_seq();
-- 새 코드 그룹 (11/17 #7 · #8, 11/18 인기검색어 초기값)
INSERT INTO cmm.code_set (set_cd, set_nm, system_type_cd, system_nm, source_txt) VALUES
 ('QUALITY_RULE', '데이터 품질 진단 규칙', 'PORTAL', '포털 코드', 'Agent 품질 진단 규칙 (11/17 #7)'),
 ('DOC_SOURCE',   '문서 출처',             'PORTAL', '포털 코드', '11/17 #8'),
 ('DOC_TYPE',     '문서 유형',             'PORTAL', '포털 코드', '11/17 #8'),
 ('POPULAR_TERM', '인기검색어 (관리자 지정 초기값)', 'PORTAL', '포털 코드', '오픈 초기 이용 기록이 없을 때 보여 줄 검색어 (11/18)'),
 ('STD_TERM',     '표준용어 (컬럼명 패턴)', 'PORTAL', '포털 코드', 'v0.2 hdp.tb_std_term 흡수'),
 ('OMOP_CONCEPT', 'OMOP 표준 개념 (시범분)', 'EXTERNAL', 'OMOP CDM 표준 어휘', 'v0.2 hdp.tb_concept 흡수 — 상하위는 상위 코드 칸');
INSERT INTO cmm.code_value (code_set_id, code, code_nm, sort_no)
SELECT (SELECT code_set_id FROM cmm.code_set WHERE set_cd='DOC_SOURCE'), c, n, o FROM (VALUES
 ('PUBMED','PubMed',1),('KCI','KCI 한국학술지인용색인',2),('NTIS','NTIS 국가R&D',3),('DOI','DOI',4),('URL','웹 주소',5),('파일','파일',6)) v(c,n,o);
INSERT INTO cmm.code_value (code_set_id, code, code_nm, sort_no)
SELECT (SELECT code_set_id FROM cmm.code_set WHERE set_cd='DOC_TYPE'), c, c, o FROM (VALUES
 ('논문',1),('연구과제',2),('보고서',3),('지침',4),('기타',5)) v(c,o);
INSERT INTO cmm.code_value (code_set_id, code, code_nm, domain_cd, sort_no)
SELECT (SELECT code_set_id FROM cmm.code_set WHERE set_cd='QUALITY_RULE'), rule_id, max(rule_nm), max(rule_type), row_number() OVER (ORDER BY rule_id)
FROM v02_hdp.tb_dq_result GROUP BY rule_id;
INSERT INTO cmm.code_value (code_set_id, code, code_nm, eng_nm, domain_cd, col_patterns, match_terms)
SELECT (SELECT code_set_id FROM cmm.code_set WHERE set_cd='STD_TERM'), term_id, term_nm, eng_abbr, domain, col_patterns,
       CASE WHEN description IS NOT NULL THEN ARRAY[description] END
FROM v02_hdp.tb_std_term;
INSERT INTO cmm.code_value (code_set_id, code, code_nm, display_nm, eng_nm, synonyms, domain_cd, unit_txt, match_terms, is_group)
SELECT (SELECT code_set_id FROM cmm.code_set WHERE set_cd='OMOP_CONCEPT'), concept_id::text, concept_name, concept_kor, concept_name,
       synonyms, domain_id, unit,
       CASE WHEN concept_code = ANY(source_codes) THEN source_codes ELSE array_prepend(concept_code, source_codes) END, concept_class = '계열'
FROM v02_hdp.tb_concept;
UPDATE cmm.code_value c SET parent_code_value_id = p.code_value_id
FROM v02_hdp.tb_concept_ancestor a, cmm.code_value p
WHERE a.levels = 1 AND c.code = a.descendant_concept_id::text AND p.code = a.ancestor_concept_id::text
  AND c.code_set_id = (SELECT code_set_id FROM cmm.code_set WHERE set_cd='OMOP_CONCEPT') AND p.code_set_id = c.code_set_id;

-- ---------------------------------------------------------------- meta
INSERT INTO meta.profile (profile_id, profile_nm, version_txt, released_dt, status_cd, change_txt, owner_org_id, source_url)
OVERRIDING SYSTEM VALUE
SELECT v.profile_ver_id, p.profile_nm, v.version_txt, v.released_dt, v.status_cd, v.change_txt, p.owner_org_id, p.source_url
FROM v02_meta.profile_version v JOIN v02_meta.profile p USING (profile_id);

INSERT INTO meta.attribute (attribute_id, attr_cd, namespace_cd, class_cd, rdf_property, en_nm, label_ko, definition_txt, meta_level_cd,
       value_type_cd, is_repeatable, code_set_id, store_target_cd, store_column_txt)
OVERRIDING SYSTEM VALUE SELECT * FROM v02_meta.attribute;
INSERT INTO meta.profile_attribute (profile_id, attribute_id, requirement_cd, display_no, is_active)
SELECT profile_ver_id, attribute_id, requirement_cd, display_no, is_active FROM v02_meta.profile_attribute;

INSERT INTO meta.load_batch OVERRIDING SYSTEM VALUE SELECT * FROM v02_meta.load_batch;
INSERT INTO meta.source_doc OVERRIDING SYSTEM VALUE SELECT * FROM v02_meta.source_doc;
INSERT INTO meta.guide SELECT * FROM v02_meta.guide;
INSERT INTO meta.catalog (catalog_id, catalog_cd, parent_catalog_id, title, description_txt, publisher_org_id, channel_cd, homepage_url,
       license_txt, language_cd, spatial_txt, theme_code_set_id, created_at, updated_at)
OVERRIDING SYSTEM VALUE SELECT catalog_id, catalog_cd, NULL, title, description_txt, publisher_org_id, channel_cd, homepage_url,
       license_txt, language_cd, spatial_txt, theme_code_set_id, created_at, updated_at FROM v02_meta.catalog;
UPDATE meta.catalog n SET parent_catalog_id = o.parent_catalog_id FROM v02_meta.catalog o
WHERE o.catalog_id = n.catalog_id AND o.parent_catalog_id IS NOT NULL;

INSERT INTO meta.dataset (dataset_id, dataset_cd, parent_dataset_id, dataset_kind_cd, category_cd, dataset_type_cd, lifecycle_cd,
       current_version_id, lv3_source_ref, created_at, created_by)
OVERRIDING SYSTEM VALUE SELECT dataset_id, dataset_cd, NULL, dataset_kind_cd, category_cd, dataset_type_cd, lifecycle_cd,
       NULL, lv3_source_ref, created_at, created_by FROM v02_meta.dataset;
UPDATE meta.dataset n SET parent_dataset_id = o.parent_dataset_id FROM v02_meta.dataset o
WHERE o.dataset_id = n.dataset_id AND o.parent_dataset_id IS NOT NULL;

-- #6 창구는 카탈로그에서 (제공의 channel_cd 는 옮기지 않음 — 이관 전 점검에서 카탈로그와 모두 일치)
INSERT INTO meta.offering (offering_id, offering_cd, dataset_id, catalog_id, provider_type_cd, access_type_cd, access_url, apply_channel_nm,
       apply_txt, difficulty_cd, irb_txt, cost_txt, restriction_txt, guide_cd, status_cd, hold_reason_txt, created_at, created_by, updated_at, updated_by)
OVERRIDING SYSTEM VALUE SELECT offering_id, offering_cd, dataset_id, catalog_id, provider_type_cd, access_type_cd, access_url, apply_channel_nm,
       apply_txt, difficulty_cd, irb_txt, cost_txt, restriction_txt, guide_cd, status_cd, hold_reason_txt, created_at, created_by, updated_at, updated_by
FROM v02_meta.offering;

INSERT INTO meta.dataset_version (dataset_version_id, dataset_id, version_no, profile_id, batch_id, provider_org_id, status_cd, reject_reason_txt,
       sensitive_check, valid_from_at, valid_to_at, change_txt, created_at, created_by, updated_at, updated_by)
OVERRIDING SYSTEM VALUE SELECT dataset_version_id, dataset_id, version_no, profile_ver_id, batch_id, provider_org_id, status_cd, reject_reason_txt,
       sensitive_check, valid_from_at, valid_to_at, change_txt, created_at, created_by, updated_at, updated_by FROM v02_meta.dataset_version;
UPDATE meta.dataset n SET current_version_id = o.current_version_id FROM v02_meta.dataset o
WHERE o.dataset_id = n.dataset_id AND o.current_version_id IS NOT NULL;

-- #1 근거는 값 행에 (값마다 근거 1건 — 이관 전 점검: 근거 2건 이상인 값 0)
INSERT INTO meta.metadata_value (value_id, dataset_version_id, attribute_id, offering_id, value_no, lang_cd, value_txt, value_num, value_dt,
       value_end_dt, value_uri, code_value_id, org_id, raw_value, origin_cd, fill_status_cd, is_preferred, review_cd, note_txt,
       evidence_doc_id, evidence_loc_txt, evidence_quote_txt, created_at, created_by)
OVERRIDING SYSTEM VALUE
SELECT m.value_id, m.dataset_version_id, m.attribute_id, m.offering_id, m.value_no, m.lang_cd, m.value_txt, m.value_num, m.value_dt,
       m.value_end_dt, m.value_uri, m.code_value_id, m.org_id, m.raw_value, m.origin_cd, m.fill_status_cd, m.is_preferred, m.review_cd, m.note_txt,
       e.source_doc_id, e.location_txt, e.quote_txt, m.created_at, m.created_by
FROM v02_meta.metadata_value m
LEFT JOIN LATERAL (SELECT * FROM v02_meta.value_evidence e WHERE e.value_id = m.value_id ORDER BY evidence_id LIMIT 1) e ON TRUE;

-- #2 속성 공통 비고: 그 속성 값 행의 90% 이상이 같은 비고면 속성으로 옮기고 값 쪽은 비움
WITH t AS (SELECT attribute_id, count(*) tot FROM meta.metadata_value GROUP BY 1),
     x AS (SELECT attribute_id, note_txt, count(*) cnt, row_number() OVER (PARTITION BY attribute_id ORDER BY count(*) DESC) rn
           FROM meta.metadata_value WHERE note_txt IS NOT NULL GROUP BY 1, 2),
     c AS (SELECT x.attribute_id, x.note_txt FROM x JOIN t USING (attribute_id) WHERE rn = 1 AND x.cnt >= 0.9 * t.tot)
UPDATE meta.attribute a SET common_note_txt = c.note_txt FROM c WHERE c.attribute_id = a.attribute_id;
UPDATE meta.metadata_value m SET note_txt = NULL FROM meta.attribute a
WHERE a.attribute_id = m.attribute_id AND a.common_note_txt IS NOT NULL AND m.note_txt = a.common_note_txt;

INSERT INTO meta.dataset_match OVERRIDING SYSTEM VALUE SELECT * FROM v02_meta.dataset_match;
INSERT INTO meta.data_table OVERRIDING SYSTEM VALUE SELECT * FROM v02_meta.data_table;
INSERT INTO meta.data_element (element_id, table_id, element_no, column_nm, column_ko_nm, description_txt, data_type_txt, sample_value,
       is_provided, code_set_id, code_link_cd)
OVERRIDING SYSTEM VALUE
SELECT e.element_id, e.table_id, e.element_no, e.column_nm, e.column_ko_nm, e.description_txt, e.data_type_txt, e.sample_value, e.is_provided,
       coalesce(e.code_set_id, (SELECT n.code_set_id FROM v02_cmm.code_system c JOIN cmm.code_set n ON n.set_cd = c.system_cd
                                WHERE c.code_system_id = e.code_system_id LIMIT 1)),
       e.code_link_cd
FROM v02_meta.data_element e;

-- Agent 항목 통계 (옛 hdp.tb_data_element → 같은 데이터셋 버전의 meta.data_element 에 칸으로)
WITH a AS (
  SELECT d.dataset_id meta_ds, h.dataset_id hdp_ds FROM v02_hdp.tb_dataset h
  JOIN meta.dataset d ON d.dataset_cd = left('AGENT-' || h.org_id || '-' || h.dataset_key, 40))
UPDATE meta.data_element n SET unit_txt = he.unit, null_ratio = he.null_ratio, distinct_cnt = he.distinct_cnt,
       min_value = he.min_val, max_value = he.max_val, top_values = he.top_values,
       std_code_value_id = (SELECT v.code_value_id FROM cmm.code_value v JOIN cmm.code_set s USING (code_set_id)
                            WHERE s.set_cd = 'STD_TERM' AND v.code = he.std_term_id),
       profiled_at = h.updated_at
FROM a JOIN v02_hdp.tb_dataset h ON h.dataset_id = a.hdp_ds
JOIN meta.dataset md ON md.dataset_id = a.meta_ds
JOIN v02_hdp.tb_dataset_table ht ON ht.dataset_id = h.dataset_id
JOIN v02_hdp.tb_data_element he ON he.table_id = ht.table_id,
     meta.data_table mt
WHERE mt.table_id = n.table_id AND mt.dataset_version_id = md.current_version_id
  AND lower(mt.table_nm) = lower(ht.table_nm) AND lower(n.column_nm) = lower(he.column_nm);

-- 품질 진단 결과 (옛 hdp.tb_dq_result → 데이터셋 현재 버전 기준, 대상 '테이블.컬럼'은 테이블·항목 FK로)
INSERT INTO meta.quality_result (dataset_version_id, table_id, element_id, rule_cd, checked_cnt, error_cnt, error_ratio, run_at)
SELECT md.current_version_id, mt.table_id, me.element_id, q.rule_id, q.checked_cnt, q.error_cnt, q.error_ratio, q.run_at
FROM v02_hdp.tb_dq_result q
JOIN v02_hdp.tb_dataset h ON h.dataset_id = q.dataset_id
JOIN meta.dataset md ON md.dataset_cd = left('AGENT-' || h.org_id || '-' || h.dataset_key, 40)
LEFT JOIN meta.data_table mt ON mt.dataset_version_id = md.current_version_id AND lower(mt.table_nm) = lower(split_part(q.target, '.', 1))
LEFT JOIN meta.data_element me ON me.table_id = mt.table_id AND lower(me.column_nm) = lower(split_part(q.target, '.', 2))
WHERE md.current_version_id IS NOT NULL;

INSERT INTO meta.feedback OVERRIDING SYSTEM VALUE SELECT * FROM v02_srch.feedback;

-- ---------------------------------------------------------------- cmm 기록 (Agent · 이력 · 이벤트)
INSERT INTO cmm.agent (org_id, agent_cd, api_key_hash, agent_version_txt, catalog_id, last_heartbeat_at, status_cd)
SELECT o.org_id, a.org_id, 'sha256:' || encode(sha256(convert_to(a.api_key, 'UTF8')), 'hex'), a.agent_version,
       (SELECT catalog_id FROM meta.catalog WHERE catalog_cd = 'AGENT-BASELINE'), a.last_heartbeat,
       CASE WHEN a.status IN ('대기','정상','끊김','중지') THEN a.status ELSE '대기' END
FROM v02_hdp.tb_agent a JOIN v02_hdp.tb_org t ON t.org_id = a.org_id JOIN cmm.organization o ON o.org_nm = t.org_nm;

INSERT INTO cmm.audit_log (audit_id, entity_nm, entity_id, field_nm, action_cd, before_val, after_val, reason_txt, feedback_id, changed_by, changed_at)
OVERRIDING SYSTEM VALUE SELECT * FROM v02_cmm.audit_log;
SELECT pg_temp.sync_seq();
INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_val, after_val, reason_txt, changed_by, changed_at)
SELECT 'ai.model', 0, model_id,
       CASE action WHEN '버전변경' THEN '배포' WHEN '연결변경' THEN '수정' ELSE action END,
       to_jsonb(before_val), to_jsonb(after_val), memo, '관리자', created_at
FROM v02_hdp.tb_ai_model_hist;
INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, after_val, reason_txt, changed_by, changed_at)
SELECT 'meta.dataset', md.dataset_id, NULL, '수정', v.diff, '항목정의서 개정 v' || v.version, 'Agent', v.created_at
FROM v02_hdp.tb_element_def_ver v JOIN v02_hdp.tb_dataset h USING (dataset_id)
JOIN meta.dataset md ON md.dataset_cd = left('AGENT-' || h.org_id || '-' || h.dataset_key, 40);
INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, after_val, reason_txt, changed_by, changed_at)
SELECT 'meta.dataset', md.dataset_id, NULL, '검수', r.pii_findings, r.result || ': ' || coalesce(r.reason, ''), '포털 자동 검수', r.reviewed_at
FROM v02_hdp.tb_meta_review r JOIN v02_hdp.tb_dataset h USING (dataset_id)
JOIN meta.dataset md ON md.dataset_cd = left('AGENT-' || h.org_id || '-' || h.dataset_key, 40);

INSERT INTO cmm.event_log (event_type_cd, event_cd, target_txt, query_txt, actor_cd, occurred_at)
SELECT '이용', event_cd, target_txt, query_txt, visitor_cd, occurred_at FROM v02_srch.usage_event;
INSERT INTO cmm.event_log (event_type_cd, event_cd, target_txt, status_cd, record_cnt, bytes, message_txt, occurred_at)
SELECT '연계', if_type, org_id, status, record_cnt, bytes, message, exec_at FROM v02_hdp.tb_if_exec;

-- ---------------------------------------------------------------- rsch
-- 같은 DOI가 PMID 2개로 들어온 경우(PubMed 중복 등록) → 일련번호 작은 쪽 1행으로, 나머지 PMID는 다른 출처 키에 (#10 · #12)
CREATE TEMP TABLE _dup ON COMMIT DROP AS
SELECT p.pub_id dup_id, k.keep_id FROM v02_rsch.publication p
JOIN (SELECT lower(doi) d, min(pub_id) keep_id FROM v02_rsch.publication WHERE coalesce(doi, '') <> '' GROUP BY 1 HAVING count(*) > 1) k
  ON lower(p.doi) = k.d AND p.pub_id <> k.keep_id;
-- 문서: 의정원 논문 1,923편(옛 publication) — 일련번호 그대로
INSERT INTO rsch.document (document_id, source_cd, source_key, doc_type_cd, title, abstract_txt, venue_nm, pub_yr, pub_dt, doi,
       is_retracted, summary_ko, author_cnt, collected_at)
OVERRIDING SYSTEM VALUE
SELECT pub_id, source_cd, source_key, '논문', title, abstract_txt, journal_nm, pub_yr, pub_dt, NULLIF(doi, ''), is_retracted, summary_ko, author_cnt, collected_at
FROM v02_rsch.publication WHERE pub_id NOT IN (SELECT dup_id FROM _dup);
UPDATE rsch.document d SET alt_keys = x.keys
FROM (SELECT u.keep_id, array_agg(p.source_cd || ':' || p.source_key) keys FROM _dup u JOIN v02_rsch.publication p ON p.pub_id = u.dup_id GROUP BY 1) x
WHERE d.document_id = x.keep_id;
SELECT pg_temp.sync_seq();
-- 지식베이스 문서(옛 hdp.tb_kb_document): 같은 PMID가 이미 있으면 빈 칸만 채우고, 없으면 새 행
UPDATE rsch.document d SET url = coalesce(d.url, k.url), lang_cd = coalesce(d.lang_cd, k.lang), keywords = coalesce(d.keywords, k.keywords),
       embedding = string_to_array(trim(both '[]' FROM k.embedding::text), ',')::real[], embed_model_nm = k.embed_model,
       summary_ko = coalesce(d.summary_ko, k.summary_ko)
FROM v02_hdp.tb_kb_document k WHERE upper(k.source) = d.source_cd AND k.source_key = d.source_key;
INSERT INTO rsch.document (source_cd, source_key, doc_type_cd, title, abstract_txt, venue_nm, pub_yr, pub_dt, doi, url, lang_cd, keywords,
       summary_ko, embedding, embed_model_nm, collected_at)
SELECT upper(k.source), k.source_key, coalesce(k.doc_type, '논문'), k.title, k.abstract, k.journal, k.pub_year, k.pub_date, NULL, k.url, k.lang, k.keywords,
       k.summary_ko, string_to_array(trim(both '[]' FROM k.embedding::text), ',')::real[], k.embed_model, k.collected_at
FROM v02_hdp.tb_kb_document k
WHERE NOT EXISTS (SELECT 1 FROM rsch.document d WHERE d.source_cd = upper(k.source) AND d.source_key = k.source_key);
INSERT INTO cmm.event_log (event_type_cd, event_cd, target_txt, message_txt, occurred_at)
SELECT '문서활용', u.used_in, upper(k.source) || ':' || k.source_key, CASE WHEN u.ref_id IS NOT NULL THEN 'ref ' || u.ref_id END, u.created_at
FROM v02_hdp.tb_kb_usage u JOIN v02_hdp.tb_kb_document k USING (doc_id);

INSERT INTO rsch.document_author (document_id, author_no, full_nm, short_nm, orcid, affiliation_txt, org_id, org_nm, researcher_id)
SELECT pub_id, author_no, full_nm, short_nm, orcid, affiliation_txt, org_id, org_nm, NULL FROM v02_rsch.publication_author
WHERE pub_id NOT IN (SELECT dup_id FROM _dup);
INSERT INTO rsch.researcher OVERRIDING SYSTEM VALUE SELECT * FROM v02_rsch.researcher;
UPDATE rsch.document_author n SET researcher_id = o.researcher_id FROM v02_rsch.publication_author o
WHERE o.pub_id = n.document_id AND o.author_no = n.author_no AND o.researcher_id IS NOT NULL;

-- 의정원 검색식 → 검색식 벌 '의정원_1007'
INSERT INTO rsch.search_query (query_id, query_cd, query_set_cd, source_cd, author_cd, dataset_ids, query_txt, spec_json, criteria_txt,
       hit_cnt, run_at, is_active)
OVERRIDING SYSTEM VALUE
SELECT q.query_id, coalesce(d.dataset_cd, 'Q' || q.query_id), '의정원_1007', 'PUBMED', '의정원', ARRAY[q.dataset_id], q.query_txt,
       jsonb_build_object('recent_yrs', q.recent_yrs), q.criteria_txt, q.hit_cnt, q.fetched_at, q.is_active
FROM v02_rsch.pub_query q LEFT JOIN v02_meta.dataset d USING (dataset_id);

-- 의정원 판정 → 판정 주체 '의정원', 연결 수준 '계열'(창구까지는 확인 안 됨)
INSERT INTO rsch.dataset_document (dataset_id, document_id, query_id, link_level_cd, verdict_cd, judged_by_cd, judge_reason_txt, judged_at,
       approval_cd, approved_by, approved_at, memo_txt, found_at)
SELECT DISTINCT ON (dataset_id, coalesce(u.keep_id, dp.pub_id)) dataset_id, coalesce(u.keep_id, dp.pub_id), query_id, '계열', verdict_cd, '의정원',
       left(reason_txt, 200), reviewed_at, approval_cd, approved_by, approved_at, memo_txt, found_at
FROM v02_rsch.dataset_publication dp LEFT JOIN _dup u ON u.dup_id = dp.pub_id
ORDER BY dataset_id, coalesce(u.keep_id, dp.pub_id), (u.dup_id IS NOT NULL), (approval_cd = '승인') DESC NULLS LAST;

INSERT INTO rsch.researcher_rule (rule_id, rule_kind_cd, document_id, full_nm, researcher_tag, reason_cd, target_keys, decision_cd, decided_by, decided_dt, memo_txt)
OVERRIDING SYSTEM VALUE SELECT r.rule_id, r.rule_kind_cd, coalesce(u.keep_id, r.pub_id), r.full_nm, r.researcher_tag, r.reason_cd, r.target_keys,
       r.decision_cd, r.decided_by, r.decided_dt, r.memo_txt FROM v02_rsch.researcher_rule r LEFT JOIN _dup u ON u.dup_id = r.pub_id;

-- ---------------------------------------------------------------- srch
INSERT INTO srch.search_doc (offering_id, dataset_id, dataset_version_id, offering_cd, title, org_id, org_nm, provider_type_cd, category_cd, channel_cd,
       themes, keywords, description_txt, item_info_txt, table_names_txt, note_txt, period_start_yr, period_end_yr, period_txt, period_yrs,
       apply_channel_nm, apply_txt, difficulty_cd, irb_txt, cost_txt, table_cnt, paper_cnt, patient_txt, updated_raw, updated_norm, update_cycle_txt,
       search_level_cd, same_data_cnt, view_cnt, apply_cnt, persons_num, records_num, lv2_txt, embedding, embed_model_nm, refreshed_at)
SELECT offering_id, dataset_id, dataset_version_id, offering_cd, title, org_id, org_nm, provider_type_cd, category_cd, channel_cd,
       themes, keywords, description_txt, item_info_txt, table_names_txt, note_txt, period_start_yr, period_end_yr, period_txt, period_yrs,
       apply_channel_nm, apply_txt, difficulty_cd, irb_txt, cost_txt, table_cnt, paper_cnt, patient_txt, updated_raw, updated_norm, update_cycle_txt,
       search_level_cd, same_data_cnt, view_cnt, apply_cnt, persons_num, records_num, lv2_txt, embedding, embed_model_nm, refreshed_at
FROM v02_srch.search_doc;
-- #4 점수: 지금 적용 중인 값만 칸당 1행
INSERT INTO srch.search_weight (field_cd, field_nm, weight_num)
SELECT DISTINCT ON (field_cd) field_cd, field_nm, weight_num FROM v02_srch.search_weight
WHERE valid_to_at IS NULL ORDER BY field_cd, valid_from_at DESC;
INSERT INTO srch.test_case SELECT * FROM v02_srch.test_case;
-- #3 시험 결과: 실패 케이스만 글로
INSERT INTO srch.refresh_run (refresh_id, scope_txt, dataset_ids, trigger_txt, started_at, finished_at, status_cd, doc_cnt, pass_cnt, fail_cnt,
       fail_cases, fail_txt, is_forced, requested_by, error_txt, resolved_txt, resolved_by, resolved_at)
OVERRIDING SYSTEM VALUE
SELECT r.refresh_id, r.scope_txt, r.dataset_ids, r.trigger_txt, r.started_at, r.finished_at, r.status_cd, r.doc_cnt, r.pass_cnt, r.fail_cnt,
       r.fail_cases,
       (SELECT string_agg(t.case_cd || ' ''' || c.query_txt || ''' 기대 ' || coalesce(c.expected_cnt::text, '-') || ' → 실제 ' || t.actual_cnt, E'\n' ORDER BY t.case_cd)
          FROM v02_srch.test_run t JOIN v02_srch.test_case c USING (case_cd) WHERE t.refresh_id = r.refresh_id AND NOT t.is_pass),
       r.is_forced, r.requested_by, r.error_txt, r.resolved_txt, r.resolved_by, r.resolved_at
FROM v02_srch.refresh_run r;

-- ---------------------------------------------------------------- aply (서식만 — 시험용 신청 기록은 버림, 11/17 결정)
INSERT INTO aply.doc_template (template_cd, template_nm, doc_type_cd, apply_to_txt, sections_json, version_no, updated_at)
SELECT template_id, template_nm, doc_type, apply_to, sections, version, updated_at FROM v02_hdp.tb_doc_template;

-- ---------------------------------------------------------------- ai
INSERT INTO ai.endpoint (endpoint_cd, provider_cd, model_nm, kind_cd, base_url, key_env_nm, status_cd, dims, note_txt,
       last_check_at, last_check_ok, last_check_ms, last_check_txt, created_at)
SELECT endpoint_id, provider, model_name, kind, base_url, key_env, CASE WHEN status IN ('사용','중지') THEN status ELSE '사용' END, dims, note,
       last_check_at, last_check_ok, last_check_ms, last_check_msg, created_at
FROM v02_hdp.tb_ai_endpoint;
INSERT INTO ai.model (model_cd, model_nm, purpose_txt, area_txt, model_type_cd, version_txt, status_cd, chain, params_json, description_txt, updated_at)
SELECT model_id, model_nm, purpose, area, model_type, version, CASE WHEN status IN ('운영','중지','계획') THEN status ELSE '운영' END,
       chain::varchar(60)[], params, description, updated_at
FROM v02_hdp.tb_ai_model;
INSERT INTO ai.call_log (call_id, model_cd, endpoint_cd, input_chars, output_chars, tokens_in, tokens_out, item_cnt, latency_ms, is_ok, error_txt,
       fallback_rank, ref_type_nm, ref_id, called_at)
OVERRIDING SYSTEM VALUE
SELECT call_id, model_id, endpoint_id, input_chars, output_chars, tokens_in, tokens_out, item_cnt, latency_ms, ok, error_msg,
       fallback_rank, ref_type, ref_id, created_at
FROM v02_hdp.tb_ai_call_log;
INSERT INTO ai.train_set (train_set_nm, purpose_txt, model_cd, source_txt, record_cnt, items_json, quality_txt, created_at)
SELECT name, purpose, model_id, source, record_cnt, items, quality_note, created_at FROM v02_hdp.tb_ai_dataset;

-- ---------------------------------------------------------------- 일련번호(시퀀스)를 최댓값 뒤로
SELECT pg_temp.sync_seq();

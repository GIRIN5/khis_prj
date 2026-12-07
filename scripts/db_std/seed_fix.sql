-- 의미 있는 연결로 손보기
WITH v AS (SELECT dataset_version_id vid, row_number() over (order by dataset_version_id) rn FROM meta.dataset_version),
     d AS (SELECT dataset_id did, row_number() over (order by dataset_id) rn FROM meta.dataset)
UPDATE meta.dataset_version x SET dataset_id = d.did FROM v JOIN d USING (rn) WHERE x.dataset_version_id = v.vid;
UPDATE meta.dataset d SET current_version_id = (SELECT max(dataset_version_id) FROM meta.dataset_version v WHERE v.dataset_id = d.dataset_id), lifecycle_cd='운영', dataset_kind_cd='단일';
WITH o AS (SELECT offering_id oid, row_number() over (order by offering_id) rn FROM meta.offering),
     d AS (SELECT dataset_id did, row_number() over (order by dataset_id) rn FROM meta.dataset)
UPDATE meta.offering x SET dataset_id = d.did, status_cd = '게시', offering_cd = 'CD00' || o.rn FROM o JOIN d USING (rn) WHERE x.offering_id = o.oid;
UPDATE meta.attribute SET attr_cd = (ARRAY['DS_TITLE','DS_KEYWORD','DS_TEMPORAL'])[attribute_id - (SELECT min(attribute_id) FROM meta.attribute) + 1];
DELETE FROM meta.metadata_value;
INSERT INTO meta.metadata_value (dataset_version_id, attribute_id, value_no, value_txt, value_dt, value_end_dt, raw_value, is_preferred, origin_cd, fill_status_cd, review_cd)
SELECT v.dataset_version_id, a.attribute_id, 1,
       CASE a.attr_cd WHEN 'DS_TITLE' THEN '당뇨 코호트 ' || v.dataset_version_id WHEN 'DS_KEYWORD' THEN '당뇨' ELSE NULL END,
       CASE WHEN a.attr_cd='DS_TEMPORAL' THEN date '2012-01-01' END, CASE WHEN a.attr_cd='DS_TEMPORAL' THEN date '2020-12-31' END,
       CASE WHEN a.attr_cd='DS_TEMPORAL' THEN '2012~2020' END, true, '원문', '확보', '미검토'
FROM meta.dataset_version v CROSS JOIN meta.attribute a;
UPDATE srch.test_case SET query_txt = '당뇨', is_active = true, is_blocking = false, expected_cnt = 3, expected_cds = NULL;
UPDATE srch.search_weight SET field_cd = (ARRAY['title','keywords','others'])[weight_num::int];
UPDATE rsch.dataset_document SET verdict_cd = '확인', approval_cd = NULL;
UPDATE rsch.document SET is_retracted = false, pub_dt = date '2024-03-05', pub_yr = 2024;
UPDATE cmm.code_set SET set_cd = (ARRAY['ORG_TYPE','ORG_FOUND','X'])[code_set_id - (SELECT min(code_set_id) FROM cmm.code_set) + 1];
UPDATE cmm.code_value SET code_nm = 'T' || code_value_id, code = (code_value_id % 9 + 1)::text, is_active = true;

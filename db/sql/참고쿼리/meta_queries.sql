-- meta 스키마 확인용 쿼리 (ERD v2 / DBeaver·pgAdmin에서 하나씩 실행)
SET search_path = meta, public;

-- 1) 데이터셋 목록 (현재 적용 버전 기준 = 연구자 화면에 보이는 것)
SELECT d.dataset_id, d.dataset_code, d.category, d.access_type, s.title, o.org_name, v.version_seq, v.status
FROM dataset d JOIN dataset_version v ON v.dataset_version_id = d.current_version_id
LEFT JOIN dataset_search s ON s.dataset_id = d.dataset_id LEFT JOIN organization o ON o.org_id = v.provider_org_id
ORDER BY d.dataset_code;

-- 2) 데이터셋 하나의 메타데이터 전체 (= 수집 양식 시트 1장), 근거 문서·위치 포함
SELECT class_name, label_ko, rdf_property, value_seq, value, raw_value, value_origin, missing_reason, file_name, evidence_loc, note
FROM v_value WHERE dataset_code = 'KCURE-국립암센터_간암' AND version_seq = 2
ORDER BY class_name, display_order, value_seq;

-- 3) 버전 비교: v1 → v2 달라진 값
WITH a AS (SELECT attr_code, label_ko, string_agg(value, ' | ' ORDER BY value_seq) val FROM v_value
           WHERE dataset_code = 'KCURE-국립암센터_간암' AND version_seq = 1 GROUP BY 1, 2),
     b AS (SELECT attr_code, label_ko, string_agg(value, ' | ' ORDER BY value_seq) val FROM v_value
           WHERE dataset_code = 'KCURE-국립암센터_간암' AND version_seq = 2 GROUP BY 1, 2)
SELECT coalesce(a.label_ko, b.label_ko) 항목, a.val v1, b.val v2
FROM a FULL JOIN b USING (attr_code) WHERE a.val IS DISTINCT FROM b.val;

-- 4) 처리 중인 버전 (검증·승인 대기, 민감정보 알림 건수)
SELECT d.dataset_code, v.version_seq, v.status, v.created_by, v.updated_at,
       jsonb_array_length(coalesce(v.sensitive_check->'items', '[]')) 민감
FROM dataset_version v JOIN dataset d USING (dataset_id)
WHERE v.status IN ('작성', '검증', '승인') ORDER BY v.updated_at DESC;

-- 5) 코드 값은 어디에? METADATA_VALUE.code_value_id → CODE_VALUE → CODE_SET → CODE_SYSTEM
SELECT d.dataset_code, a.label_ko, cs.system_name, st.code_set_name, cv.code, cv.code_name, m.raw_value
FROM metadata_value m JOIN attribute_def a USING (attribute_id)
JOIN dataset_version v USING (dataset_version_id) JOIN dataset d ON d.dataset_id = v.dataset_id
JOIN code_value cv ON cv.code_value_id = m.code_value_id JOIN code_set st ON st.code_set_id = cv.code_set_id JOIN code_system cs ON cs.code_system_id = st.code_system_id
ORDER BY 1, 2 LIMIT 100;

-- 6) Lv2: 테이블·항목과 연결된 코드표 (내부 코드표 / 외부 표준코드)
SELECT d.dataset_code, t.table_name_ko, e.column_name_ko, e.column_name, e.data_type,
       st.code_set_name 내부코드표, cs.system_name 외부표준, e.code_link_method
FROM data_element e JOIN data_table t USING (table_id)
JOIN dataset_version v USING (dataset_version_id) JOIN dataset d ON d.dataset_id = v.dataset_id
LEFT JOIN code_set st ON st.code_set_id = e.code_set_id LEFT JOIN code_system cs ON cs.code_system_id = e.code_system_id
WHERE d.dataset_code = 'KCURE-국립암센터_간암' ORDER BY t.table_seq, e.element_seq;

-- 7) 논문 연결 현황 (데이터셋별 판정·승인 건수)
SELECT d.dataset_code, p.verdict, p.approval, count(*)
FROM dataset_paper p JOIN dataset d USING (dataset_id) GROUP BY 1, 2, 3 ORDER BY 1, 2, 3;

-- 8) 공개 중인 논문 (확인 + 승인 = 데이터셋 상세에 보이는 것)
SELECT d.dataset_code, p.pmid, a.title, a.pub_year, p.reason
FROM dataset_paper p JOIN dataset d USING (dataset_id) JOIN pmd.pmd_article a USING (pmid)
WHERE p.verdict = '확인' AND p.approval = '승인' ORDER BY d.dataset_code, a.pub_year DESC;

-- 9) 표준 항목(속성) 정의 + 사용 버전 수
SELECT a.class_name, a.attr_code, a.label_ko, a.requirement, a.value_type, a.store_target, a.search_weight, a.is_active,
       (SELECT count(DISTINCT dataset_version_id) FROM metadata_value m WHERE m.attribute_id = a.attribute_id) used
FROM attribute_def a ORDER BY a.class_name, a.display_order;

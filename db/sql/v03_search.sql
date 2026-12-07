-- ※ 2026-12-07 V0011(DB 표준화) 이후 이 파일은 예전 이름(cmm · meta · 예전 컬럼명) 기준이라 다시 실행하지 말 것.
--   지금 함수 · 프로시저 정의는 db/migrations/V0011__DB표준화_공통표준.sql (7번) 과 DB 자체가 기준.
-- =====================================================================
-- v0.2 Lv1 검색 — 검색 문서 재생성 + 기준선 검색 함수
--  값 고르는 규칙: 그 제공(창구)이 기술한 값 → 없으면 데이터셋 대표값(is_preferred)
--  검색 규칙(의정원 프로토타입과 동일): 모든 단어 포함·부분 일치·띄어쓰기 제거본, 단어마다 가장 높은 칸 점수 1개 합산, 0건 넓혀 찾기 없음
-- =====================================================================
CREATE OR REPLACE FUNCTION hdp.pick_txt(p_off BIGINT, p_ver BIGINT, p_attr TEXT) RETURNS TEXT
LANGUAGE sql STABLE AS $$
  SELECT coalesce(cv.code_nm, og.org_nm, m.value_txt, m.value_num::text)
  FROM meta.metadata_value m JOIN meta.attribute a USING (attribute_id)
  LEFT JOIN cmm.code_value cv ON cv.code_value_id = m.code_value_id LEFT JOIN cmm.organization og ON og.org_id = m.org_id
  WHERE m.dataset_version_id = p_ver AND a.attr_cd = p_attr AND coalesce(m.value_txt, m.value_num::text, m.code_value_id::text, m.org_id::text) IS NOT NULL
    AND (m.offering_id = p_off OR (m.offering_id IS NULL AND m.is_preferred))
  ORDER BY (m.offering_id = p_off) DESC NULLS LAST, m.value_no LIMIT 1 $$;
COMMENT ON FUNCTION hdp.pick_txt(BIGINT, BIGINT, TEXT) IS '검색 문서용 단일 값 고르기 — 제공 값 우선, 없으면 데이터셋 대표값';

CREATE OR REPLACE FUNCTION hdp.pick_num(p_off BIGINT, p_ver BIGINT, p_attr TEXT) RETURNS NUMERIC
LANGUAGE sql STABLE AS $$
  SELECT m.value_num FROM meta.metadata_value m JOIN meta.attribute a USING (attribute_id)
  WHERE m.dataset_version_id = p_ver AND a.attr_cd = p_attr AND m.value_num IS NOT NULL
    AND (m.offering_id = p_off OR m.offering_id IS NULL)
  ORDER BY (m.offering_id = p_off) DESC NULLS LAST, m.is_preferred DESC, m.value_no LIMIT 1 $$;
COMMENT ON FUNCTION hdp.pick_num(BIGINT, BIGINT, TEXT) IS '검색 문서용 숫자 값 고르기 (대상자 수·행 수)';

CREATE OR REPLACE FUNCTION hdp.pick_arr(p_off BIGINT, p_ver BIGINT, p_attr TEXT) RETURNS TEXT[]
LANGUAGE sql STABLE AS $$
  WITH c AS (SELECT m.*, coalesce(cv.code_nm, m.value_txt) AS v FROM meta.metadata_value m JOIN meta.attribute a USING (attribute_id)
             LEFT JOIN cmm.code_value cv ON cv.code_value_id = m.code_value_id
             WHERE m.dataset_version_id = p_ver AND a.attr_cd = p_attr AND coalesce(cv.code_nm, m.value_txt) IS NOT NULL)
  SELECT CASE WHEN EXISTS (SELECT 1 FROM c WHERE offering_id = p_off)
              THEN (SELECT array_agg(v ORDER BY value_no) FROM c WHERE offering_id = p_off)
              ELSE (SELECT array_agg(v ORDER BY value_no) FROM c WHERE offering_id IS NULL AND is_preferred) END $$;
COMMENT ON FUNCTION hdp.pick_arr(BIGINT, BIGINT, TEXT) IS '검색 문서용 반복 값 고르기 (키워드·주제)';

CREATE OR REPLACE PROCEDURE hdp.build_search_doc(p_dataset_ids BIGINT[] DEFAULT NULL)
LANGUAGE plpgsql AS $$
BEGIN
-- 같은 버전이면 임베딩(의미검색 벡터)을 다시 계산하지 않도록 잠시 보관
CREATE TEMP TABLE IF NOT EXISTS _sd_old (offering_id BIGINT, dataset_version_id BIGINT, embedding REAL[], embed_model_nm VARCHAR(100)) ON COMMIT DROP;
DELETE FROM _sd_old;
INSERT INTO _sd_old SELECT offering_id, dataset_version_id, embedding, embed_model_nm FROM srch.search_doc
 WHERE embedding IS NOT NULL AND (p_dataset_ids IS NULL OR dataset_id = ANY (p_dataset_ids));
-- TRUNCATE 대신 DELETE: 갱신 중에도 다른 사용자의 조회를 막지 않음 (커밋 전까지 이전 내용이 보임)
DELETE FROM srch.search_doc WHERE p_dataset_ids IS NULL OR dataset_id = ANY (p_dataset_ids);
INSERT INTO srch.search_doc (offering_id, dataset_id, dataset_version_id, offering_cd, title, org_id, org_nm, provider_type_cd, category_cd, channel_cd,
  themes, keywords, description_txt, item_info_txt, table_names_txt, note_txt, period_start_yr, period_end_yr, period_txt, period_yrs,
  apply_channel_nm, apply_txt, difficulty_cd, irb_txt, cost_txt, table_cnt, paper_cnt, patient_txt, updated_raw, updated_norm, update_cycle_txt, same_data_cnt,
  person_cnt, record_cnt, lv2_txt, view_cnt, apply_cnt, embedding, embed_model_nm)
SELECT o.offering_id, d.dataset_id, v.dataset_version_id, o.offering_cd,
       hdp.pick_txt(o.offering_id, v.dataset_version_id, 'DS_TITLE'),
       og.org_id, og.org_nm, o.provider_type_cd,
       CASE WHEN o.offering_cd ~ '^(CD|DS)' OR o.offering_cd ~ '^k-([1-9]|1[0-2])$' THEN '공공' ELSE '임상' END,
       ct.channel_cd,
       hdp.pick_arr(o.offering_id, v.dataset_version_id, 'DS_THEME'),
       hdp.pick_arr(o.offering_id, v.dataset_version_id, 'DS_KEYWORD'),
       hdp.pick_txt(o.offering_id, v.dataset_version_id, 'DS_DESCRIPTION'),
       hdp.pick_txt(o.offering_id, v.dataset_version_id, 'HDP_ITEM_INFO'),
       (SELECT string_agg(concat_ws(' ', t.table_nm, t.table_ko_nm), ' ' ORDER BY t.table_no) FROM meta.data_table t WHERE t.offering_id = o.offering_id),
       hdp.pick_txt(o.offering_id, v.dataset_version_id, 'HDP_NOTE'),
       extract(year FROM tm.value_dt)::int, extract(year FROM tm.value_end_dt)::int, tm.raw_value,
       CASE WHEN tm.value_dt IS NOT NULL AND tm.value_end_dt IS NOT NULL
            THEN ARRAY(SELECT generate_series(extract(year FROM tm.value_dt)::int, extract(year FROM tm.value_end_dt)::int)) END,
       o.apply_channel_nm, o.apply_txt, o.difficulty_cd, o.irb_txt, o.cost_txt,
       hdp.pick_txt(o.offering_id, v.dataset_version_id, 'HDP_TABLE_CNT')::numeric::int,
       (SELECT count(*) FROM rsch.v_public_document p WHERE p.dataset_id = d.dataset_id),
       hdp.pick_txt(o.offering_id, v.dataset_version_id, 'HDP_PATIENT_TXT'),
       lu.raw_value, lu.value_txt,
       hdp.pick_txt(o.offering_id, v.dataset_version_id, 'HDP_UPDATE_CYCLE'),
       (SELECT count(*) FROM meta.offering o2 WHERE o2.dataset_id = d.dataset_id AND o2.status_cd = '게시'),
       coalesce(hdp.pick_num(o.offering_id, v.dataset_version_id, 'DS_NUMBEROFUNIQUEINDIVIDUALS'),
                (SELECT NULLIF(regexp_replace(x, '[,\s명]', '', 'g'), '')::numeric FROM hdp.pick_txt(o.offering_id, v.dataset_version_id, 'HDP_PATIENT_TXT') x
                  WHERE regexp_replace(x, '[,\s명]', '', 'g') ~ '^\d{1,12}$')),
       hdp.pick_num(o.offering_id, v.dataset_version_id, 'DS_NUMBEROFRECORDS'),
       (SELECT string_agg(DISTINCT coalesce(e.column_ko_nm, e.column_nm), ' ') FROM meta.data_table t JOIN meta.data_element e USING (table_id)
         WHERE t.dataset_version_id = v.dataset_version_id),
       (SELECT count(*) FROM cmm.event_log u WHERE u.event_type_cd = '이용' AND u.event_cd = 'VIEW' AND u.target_txt = o.offering_cd),
       (SELECT count(*) FROM cmm.event_log u WHERE u.event_type_cd = '이용' AND u.event_cd = 'APPLY' AND u.target_txt = o.offering_cd),
       CASE WHEN ob.dataset_version_id = v.dataset_version_id THEN ob.embedding END,
       CASE WHEN ob.dataset_version_id = v.dataset_version_id THEN ob.embed_model_nm END
FROM meta.offering o
LEFT JOIN _sd_old ob ON ob.offering_id = o.offering_id
JOIN meta.dataset d ON d.dataset_id = o.dataset_id
JOIN meta.catalog ct ON ct.catalog_id = o.catalog_id
JOIN meta.dataset_version v ON v.dataset_version_id = d.current_version_id
JOIN cmm.organization og ON og.org_id = v.provider_org_id
LEFT JOIN LATERAL (SELECT m.* FROM meta.metadata_value m JOIN meta.attribute a USING (attribute_id)
                   WHERE m.dataset_version_id = v.dataset_version_id AND a.attr_cd = 'DS_TEMPORAL' AND m.raw_value IS NOT NULL
                     AND (m.offering_id = o.offering_id OR (m.offering_id IS NULL AND m.is_preferred))
                   ORDER BY (m.offering_id = o.offering_id) DESC NULLS LAST LIMIT 1) tm ON TRUE
LEFT JOIN LATERAL (SELECT m.* FROM meta.metadata_value m JOIN meta.attribute a USING (attribute_id)
                   WHERE m.dataset_version_id = v.dataset_version_id AND a.attr_cd = 'HDP_LAST_UPDATE' AND m.raw_value IS NOT NULL
                     AND (m.offering_id = o.offering_id OR (m.offering_id IS NULL AND m.is_preferred))
                   ORDER BY (m.offering_id = o.offering_id) DESC NULLS LAST LIMIT 1) lu ON TRUE
WHERE o.status_cd = '게시' AND (p_dataset_ids IS NULL OR o.dataset_id = ANY (p_dataset_ids));
DELETE FROM _sd_old;
END $$;
COMMENT ON PROCEDURE hdp.build_search_doc(BIGINT[]) IS '검색 문서 만들기 (시험 없음) — 대상 데이터셋의 제공 전체를 지우고 다시 넣음. NULL = 전체. 직접 부르지 말고 refresh_search_safe 사용';

CREATE OR REPLACE PROCEDURE hdp.refresh_search_doc()
LANGUAGE sql AS $$ CALL hdp.build_search_doc(NULL); $$;
COMMENT ON PROCEDURE hdp.refresh_search_doc() IS '검색 문서 전체 재생성 (시험 없음 — 최초 적재용). 운영 중에는 refresh_search_safe 사용';

DROP FUNCTION IF EXISTS hdp.search_lv1(TEXT);
CREATE OR REPLACE FUNCTION hdp.search_lv1(p_q TEXT, p_any BOOLEAN DEFAULT FALSE)
RETURNS TABLE (offering_cd VARCHAR, title VARCHAR, org_nm VARCHAR, score NUMERIC, matched TEXT[], same_data_cnt INT)
LANGUAGE sql STABLE AS $$
WITH w AS (SELECT field_cd, weight_num FROM srch.search_weight),
toks AS (SELECT DISTINCT t FROM unnest(regexp_split_to_array(lower(trim(p_q)), '\s+')) t WHERE t <> ''),
d AS (SELECT s.*,
        lower(s.title) f_title,
        lower(coalesce(s.org_nm,'') || ' ' || coalesce((SELECT string_agg(n.org_nm, ' ') FROM cmm.org_name n WHERE n.org_id = s.org_id AND n.is_search), '')) f_org,
        lower(coalesce(array_to_string(s.keywords, ', '), '')) f_kw,
        lower(coalesce(s.description_txt, '') || ' ' || coalesce(s.item_info_txt, '')) f_desc,
        lower(concat_ws(' ', s.offering_cd, s.org_nm, s.title, s.provider_type_cd, array_to_string(s.keywords, ', '), s.period_txt, s.note_txt,
                        s.description_txt, s.item_info_txt, s.table_names_txt, array_to_string(s.period_yrs, ' '))) base
      FROM srch.search_doc s),
h AS (SELECT d.*, base || ' ' || regexp_replace(base, '\s+', '', 'g') f_all FROM d),
x AS (SELECT h.offering_cd, h.title, h.org_nm, h.same_data_cnt, h.updated_norm, t.t,
        CASE WHEN strpos(f_title, t.t) > 0 THEN 'title' WHEN strpos(f_org, t.t) > 0 THEN 'org' WHEN strpos(f_kw, t.t) > 0 THEN 'keywords'
             WHEN strpos(f_desc, t.t) > 0 THEN 'description' WHEN strpos(f_all, t.t) > 0 THEN 'others' END AS fld
      FROM h CROSS JOIN toks t)
SELECT x.offering_cd, x.title, x.org_nm, sum(w.weight_num), array_agg(DISTINCT x.fld), x.same_data_cnt
FROM x LEFT JOIN w ON w.field_cd = x.fld
GROUP BY x.offering_cd, x.title, x.org_nm, x.same_data_cnt, x.updated_norm
HAVING (NOT p_any AND count(*) FILTER (WHERE x.fld IS NULL) = 0) OR (p_any AND count(x.fld) > 0)
ORDER BY 4 DESC, regexp_replace(coalesce(x.updated_norm, ''), '[^0-9]', '', 'g') DESC, 2, 1;
$$;
COMMENT ON FUNCTION hdp.search_lv1(TEXT, BOOLEAN) IS 'Lv1 키워드·연도 검색 기준 구현 (포털 검색과 시험이 같은 함수를 씀). p_any=TRUE: 단어 중 하나라도 걸리면 (0건일 때 넓혀 찾기 — 기준 협의 중)';

CREATE OR REPLACE FUNCTION hdp.eval_tests()
RETURNS TABLE (case_cd VARCHAR, is_blocking BOOLEAN, actual_cnt INT, actual_cds TEXT[], is_pass BOOLEAN)
LANGUAGE sql STABLE AS $$
SELECT c.case_cd, c.is_blocking, r.cnt, r.cds,
       r.cnt = c.expected_cnt AND (c.expected_cds IS NULL OR (r.cds @> c.expected_cds AND c.expected_cds @> r.cds))
FROM srch.test_case c
CROSS JOIN LATERAL (SELECT count(*)::int cnt, coalesce(array_agg(s.offering_cd::text ORDER BY s.offering_cd), '{}') cds FROM hdp.search_lv1(c.query_txt) s) r
WHERE c.is_active
ORDER BY c.case_cd;
$$;
COMMENT ON FUNCTION hdp.eval_tests() IS '시험 채점만 (기록 없음) — 지금 검색 문서 기준 케이스별 실제 결과와 통과 여부';

CREATE OR REPLACE FUNCTION hdp.short_list(p TEXT[]) RETURNS TEXT
LANGUAGE sql IMMUTABLE AS $$
SELECT array_to_string(p[1:10], ', ') || CASE WHEN cardinality(p) > 10 THEN ' 외 ' || (cardinality(p) - 10) || '건' ELSE '' END $$;
COMMENT ON FUNCTION hdp.short_list(TEXT[]) IS 'ID 목록을 10개까지 쓰고 나머지는 "외 n건"';

CREATE OR REPLACE FUNCTION hdp.fail_line(p_case TEXT, p_cnt INT, p_cds TEXT[]) RETURNS TEXT
LANGUAGE sql STABLE AS $$
SELECT concat(c.case_cd, ' ''', c.query_txt, ''' 기대 ', coalesce(c.expected_cnt::text, '-'), ' → 실제 ', p_cnt,
              CASE WHEN cardinality(m.a) > 0 THEN ' · 빠짐 ' || hdp.short_list(m.a) END,
              CASE WHEN cardinality(x.a) > 0 THEN ' · 추가 ' || hdp.short_list(x.a) END)
FROM srch.test_case c
CROSS JOIN LATERAL (SELECT ARRAY(SELECT e FROM unnest(c.expected_cds) e WHERE e <> ALL (coalesce(p_cds, '{}')) ORDER BY e) a) m
CROSS JOIN LATERAL (SELECT ARRAY(SELECT e FROM unnest(p_cds) e WHERE c.expected_cds IS NOT NULL AND e <> ALL (c.expected_cds) ORDER BY e) a) x
WHERE c.case_cd = p_case $$;
COMMENT ON FUNCTION hdp.fail_line(TEXT, INT, TEXT[]) IS '실패 케이스 한 줄: TC-03 ''당뇨'' 기대 12 → 실제 11 · 빠짐 D0123 · 추가 D0301';

CREATE OR REPLACE FUNCTION hdp.fail_text(p_res JSONB) RETURNS TEXT
LANGUAGE sql STABLE AS $$
SELECT string_agg(hdp.fail_line(r->>'case_cd', (r->>'actual_cnt')::int, ARRAY(SELECT jsonb_array_elements_text(r->'actual_cds'))),
                  E'\n' ORDER BY r->>'case_cd')
FROM jsonb_array_elements(p_res) r WHERE NOT (r->>'is_pass')::boolean $$;
COMMENT ON FUNCTION hdp.fail_text(JSONB) IS 'eval_tests 결과(JSON) → 실패 내용 글 (refresh_run.fail_txt)';

CREATE OR REPLACE PROCEDURE hdp.run_tests(p_trigger TEXT, p_by TEXT DEFAULT current_user)
LANGUAGE plpgsql AS $$
DECLARE v_res JSONB; v_pass INT; v_fail TEXT[];
BEGIN
  SELECT coalesce(jsonb_agg(to_jsonb(e)), '[]'), count(*) FILTER (WHERE e.is_pass),
         coalesce(array_agg(e.case_cd::text) FILTER (WHERE NOT e.is_pass), '{}')
    INTO v_res, v_pass, v_fail FROM hdp.eval_tests() e;
  INSERT INTO srch.refresh_run (scope_txt, trigger_txt, finished_at, status_cd, pass_cnt, fail_cnt, fail_cases, fail_txt, requested_by)
  VALUES ('시험만', p_trigger, clock_timestamp(), '시험', v_pass, cardinality(v_fail), v_fail, hdp.fail_text(v_res), p_by);
END $$;
COMMENT ON PROCEDURE hdp.run_tests(TEXT, TEXT) IS '시험만 수동 실행 → srch.refresh_run 에 상태 ''시험''으로 기록 (검색 문서는 건드리지 않음)';

-- ---------------------------------------------------------------------
-- 안전 갱신: 만들기 → 시험 → (통과) 반영 / (차단 케이스 실패) 되돌리고 보류·알림
--   ① 같은 시각에 갱신이 두 번 돌지 않게 잠금
--   ② 하위 블록(BEGIN … EXCEPTION) 안에서 만들고 시험 → 실패하면 그 블록만 되돌림 (사용자는 계속 이전 결과)
--   ③ 시험 결과·갱신 기록은 블록 밖에서 남기므로 실패해도 기록은 남음
--   ④ 보류·실패면 pg_notify('search_refresh') — 앱이 LISTEN 해서 담당자 알림 (커밋 시 전달)
-- ---------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE hdp.refresh_search_safe(p_dataset_ids BIGINT[] DEFAULT NULL, p_trigger TEXT DEFAULT '수동',
                                                    p_by TEXT DEFAULT current_user, p_force BOOLEAN DEFAULT FALSE)
LANGUAGE plpgsql AS $$
DECLARE
  v_id BIGINT; v_res JSONB := '[]'; v_block INT := 0; v_fail TEXT[] := '{}'; v_pass INT := 0; v_doc INT;
  v_status TEXT := '반영'; v_err TEXT;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('srch.refresh_search'));
  INSERT INTO srch.refresh_run (scope_txt, dataset_ids, trigger_txt, status_cd, is_forced, requested_by)
  VALUES (CASE WHEN p_dataset_ids IS NULL THEN '전체' ELSE '데이터셋 ' || cardinality(p_dataset_ids) || '건' END,
          p_dataset_ids, p_trigger, '반영', p_force, p_by)
  RETURNING refresh_id INTO v_id;
  BEGIN
    CALL hdp.build_search_doc(p_dataset_ids);
    SELECT count(*) INTO v_doc FROM srch.search_doc;
    SELECT coalesce(jsonb_agg(to_jsonb(e)), '[]'),
           count(*) FILTER (WHERE e.is_pass),
           count(*) FILTER (WHERE NOT e.is_pass AND e.is_blocking),
           coalesce(array_agg(e.case_cd::text) FILTER (WHERE NOT e.is_pass), '{}')
      INTO v_res, v_pass, v_block, v_fail
      FROM hdp.eval_tests() e;
    IF v_block > 0 AND NOT p_force THEN
      RAISE EXCEPTION USING ERRCODE = 'HD001', MESSAGE = '차단 케이스 실패';
    END IF;
  EXCEPTION
    WHEN SQLSTATE 'HD001' THEN v_status := '보류';                      -- 만든 것만 되돌아감, 변수는 남음
    WHEN OTHERS THEN v_status := '실패'; v_err := SQLERRM;
  END;
  UPDATE srch.refresh_run SET status_cd = v_status, finished_at = clock_timestamp(),
         doc_cnt = CASE WHEN v_status = '반영' THEN v_doc END, pass_cnt = v_pass,
         fail_cnt = cardinality(v_fail), fail_cases = v_fail, fail_txt = hdp.fail_text(v_res), error_txt = v_err
  WHERE refresh_id = v_id;
  IF v_status <> '반영' THEN
    PERFORM pg_notify('search_refresh', json_build_object('refresh_id', v_id, 'status', v_status, 'fail_cases', v_fail, 'error', v_err)::text);
  END IF;
END $$;
COMMENT ON PROCEDURE hdp.refresh_search_safe(BIGINT[], TEXT, TEXT, BOOLEAN) IS '안전 갱신 — 승인 시(해당 데이터셋)·야간 배치(전체)에 호출. 차단 케이스 실패 시 반영하지 않고 보류·알림';

CREATE OR REPLACE VIEW srch.v_refresh_hold AS
SELECT r.refresh_id, r.started_at, r.scope_txt, r.trigger_txt, r.status_cd, r.fail_cases, r.fail_txt, r.error_txt
FROM srch.refresh_run r
WHERE r.status_cd IN ('보류','실패') AND r.resolved_at IS NULL;
COMMENT ON VIEW srch.v_refresh_hold IS '처리 안 된 보류·실패 갱신 — 관리자 알림 목록';

CREATE OR REPLACE PROCEDURE hdp.refresh_by_offering(p_offering_cds TEXT[], p_trigger TEXT DEFAULT '수동', p_by TEXT DEFAULT current_user)
LANGUAGE plpgsql AS $$
DECLARE v_ids BIGINT[];
BEGIN
  SELECT array_agg(DISTINCT dataset_id) INTO v_ids FROM meta.offering WHERE offering_cd = ANY (p_offering_cds);
  CALL hdp.refresh_search_safe(v_ids, p_trigger, p_by);
END $$;
COMMENT ON PROCEDURE hdp.refresh_by_offering(TEXT[], TEXT, TEXT) IS '제공 코드(의정원 리스트 ID)로 안전 갱신 — 그 제공이 속한 데이터셋 전체를 다시 만듦';

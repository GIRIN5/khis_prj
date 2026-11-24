-- V0001 기준선: 2026-11-24 개발 DB 구조 (pg_dump --schema-only, 스키마 cmm · meta · srch · rsch · aply · ai)
-- 이후 구조 변경은 V0002__ 부터 새 파일로. 이 파일은 고치지 않음
CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public;

--
-- PostgreSQL database dump
--



-- Dumped from database version 18.4
-- Dumped by pg_dump version 18.4

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;

SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: ai; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA ai;


--
-- Name: SCHEMA ai; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA ai IS 'AI 운영 (업무 모델 · 연결 · 호출 기록 · 학습 데이터)';


--
-- Name: aply; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA aply;


--
-- Name: SCHEMA aply; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA aply IS '신청 (연구 설계 · 코호트 질의 · 이용 신청 · 신청 문서)';


--
-- Name: cmm; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA cmm;


--
-- Name: SCHEMA cmm; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA cmm IS '공통 기준정보 (기관 · 코드 · 감사 이력)';


--
-- Name: meta; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA meta;


--
-- Name: SCHEMA meta; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA meta IS '메타데이터 (표준 · 데이터셋 · 제공 · 버전 · 값(근거 포함) · Lv2 항목 · 품질)';


--
-- Name: rsch; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA rsch;


--
-- Name: SCHEMA rsch; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA rsch IS '연구정보 (문서·논문 · 검색식 · 데이터셋-문서 판정 · 연구자)';


--
-- Name: srch; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA srch;


--
-- Name: SCHEMA srch; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA srch IS 'Lv1 검색 (검색 문서 · 점수 · 시험 · 갱신 기록)';


--
-- Name: build_search_doc(bigint[]); Type: PROCEDURE; Schema: srch; Owner: -
--

CREATE PROCEDURE srch.build_search_doc(IN p_dataset_ids bigint[] DEFAULT NULL::bigint[])
    LANGUAGE plpgsql
    AS $_$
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
  persons_num, records_num, lv2_txt, view_cnt, apply_cnt, embedding, embed_model_nm)
SELECT o.offering_id, d.dataset_id, v.dataset_version_id, o.offering_cd,
       srch.pick_txt(o.offering_id, v.dataset_version_id, 'DS_TITLE'),
       og.org_id, og.org_nm, o.provider_type_cd,
       CASE WHEN o.offering_cd ~ '^(CD|DS)' OR o.offering_cd ~ '^k-([1-9]|1[0-2])$' THEN '공공' ELSE '임상' END,
       ct.channel_cd,
       srch.pick_arr(o.offering_id, v.dataset_version_id, 'DS_THEME'),
       srch.pick_arr(o.offering_id, v.dataset_version_id, 'DS_KEYWORD'),
       srch.pick_txt(o.offering_id, v.dataset_version_id, 'DS_DESCRIPTION'),
       srch.pick_txt(o.offering_id, v.dataset_version_id, 'HDP_ITEM_INFO'),
       (SELECT string_agg(concat_ws(' ', t.table_nm, t.table_ko_nm), ' ' ORDER BY t.table_no) FROM meta.data_table t WHERE t.offering_id = o.offering_id),
       srch.pick_txt(o.offering_id, v.dataset_version_id, 'HDP_NOTE'),
       extract(year FROM tm.value_dt)::int, extract(year FROM tm.value_end_dt)::int, tm.raw_value,
       CASE WHEN tm.value_dt IS NOT NULL AND tm.value_end_dt IS NOT NULL
            THEN ARRAY(SELECT generate_series(extract(year FROM tm.value_dt)::int, extract(year FROM tm.value_end_dt)::int)) END,
       o.apply_channel_nm, o.apply_txt, o.difficulty_cd, o.irb_txt, o.cost_txt,
       srch.pick_txt(o.offering_id, v.dataset_version_id, 'HDP_TABLE_CNT')::numeric::int,
       (SELECT count(*) FROM rsch.v_public_document p WHERE p.dataset_id = d.dataset_id),
       srch.pick_txt(o.offering_id, v.dataset_version_id, 'HDP_PATIENT_TXT'),
       lu.raw_value, lu.value_txt,
       srch.pick_txt(o.offering_id, v.dataset_version_id, 'HDP_UPDATE_CYCLE'),
       (SELECT count(*) FROM meta.offering o2 WHERE o2.dataset_id = d.dataset_id AND o2.status_cd = '게시'),
       coalesce(srch.pick_num(o.offering_id, v.dataset_version_id, 'DS_NUMBEROFUNIQUEINDIVIDUALS'),
                (SELECT NULLIF(regexp_replace(x, '[,\s명]', '', 'g'), '')::numeric FROM srch.pick_txt(o.offering_id, v.dataset_version_id, 'HDP_PATIENT_TXT') x
                  WHERE regexp_replace(x, '[,\s명]', '', 'g') ~ '^\d{1,12}$')),
       srch.pick_num(o.offering_id, v.dataset_version_id, 'DS_NUMBEROFRECORDS'),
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
END $_$;


--
-- Name: PROCEDURE build_search_doc(IN p_dataset_ids bigint[]); Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON PROCEDURE srch.build_search_doc(IN p_dataset_ids bigint[]) IS '검색 문서 만들기 (시험 없음) — 대상 데이터셋의 제공 전체를 지우고 다시 넣음. NULL = 전체. 직접 부르지 말고 refresh_search_safe 사용';


--
-- Name: eval_tests(); Type: FUNCTION; Schema: srch; Owner: -
--

CREATE FUNCTION srch.eval_tests() RETURNS TABLE(case_cd character varying, is_blocking boolean, actual_cnt integer, actual_cds text[], is_pass boolean)
    LANGUAGE sql STABLE
    AS $$
SELECT c.case_cd, c.is_blocking, r.cnt, r.cds,
       r.cnt = c.expected_cnt AND (c.expected_cds IS NULL OR (r.cds @> c.expected_cds AND c.expected_cds @> r.cds))
FROM srch.test_case c
CROSS JOIN LATERAL (SELECT count(*)::int cnt, coalesce(array_agg(s.offering_cd::text ORDER BY s.offering_cd), '{}') cds FROM srch.search_full(c.query_txt) s) r
WHERE c.is_active
ORDER BY c.case_cd;
$$;


--
-- Name: FUNCTION eval_tests(); Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON FUNCTION srch.eval_tests() IS '시험 채점만 (기록 없음) — 포털과 같은 srch.search_full 로 케이스별 실제 결과와 통과 여부 (0건 넓혀 찾기 포함, 11/24)';


--
-- Name: fail_line(text, integer, text[]); Type: FUNCTION; Schema: srch; Owner: -
--

CREATE FUNCTION srch.fail_line(p_case text, p_cnt integer, p_cds text[]) RETURNS text
    LANGUAGE sql STABLE
    AS $$
SELECT concat(c.case_cd, ' ''', c.query_txt, ''' 기대 ', coalesce(c.expected_cnt::text, '-'), ' → 실제 ', p_cnt,
              CASE WHEN cardinality(m.a) > 0 THEN ' · 빠짐 ' || srch.short_list(m.a) END,
              CASE WHEN cardinality(x.a) > 0 THEN ' · 추가 ' || srch.short_list(x.a) END)
FROM srch.test_case c
CROSS JOIN LATERAL (SELECT ARRAY(SELECT e FROM unnest(c.expected_cds) e WHERE e <> ALL (coalesce(p_cds, '{}')) ORDER BY e) a) m
CROSS JOIN LATERAL (SELECT ARRAY(SELECT e FROM unnest(p_cds) e WHERE c.expected_cds IS NOT NULL AND e <> ALL (c.expected_cds) ORDER BY e) a) x
WHERE c.case_cd = p_case $$;


--
-- Name: FUNCTION fail_line(p_case text, p_cnt integer, p_cds text[]); Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON FUNCTION srch.fail_line(p_case text, p_cnt integer, p_cds text[]) IS '실패 케이스 한 줄: TC-03 ''당뇨'' 기대 12 → 실제 11 · 빠짐 D0123 · 추가 D0301';


--
-- Name: fail_text(jsonb); Type: FUNCTION; Schema: srch; Owner: -
--

CREATE FUNCTION srch.fail_text(p_res jsonb) RETURNS text
    LANGUAGE sql STABLE
    AS $$
SELECT string_agg(srch.fail_line(r->>'case_cd', (r->>'actual_cnt')::int, ARRAY(SELECT jsonb_array_elements_text(r->'actual_cds'))),
                  E'\n' ORDER BY r->>'case_cd')
FROM jsonb_array_elements(p_res) r WHERE NOT (r->>'is_pass')::boolean $$;


--
-- Name: FUNCTION fail_text(p_res jsonb); Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON FUNCTION srch.fail_text(p_res jsonb) IS 'eval_tests 결과(JSON) → 실패 내용 글 (refresh_run.fail_txt)';


--
-- Name: pick_arr(bigint, bigint, text); Type: FUNCTION; Schema: srch; Owner: -
--

CREATE FUNCTION srch.pick_arr(p_off bigint, p_ver bigint, p_attr text) RETURNS text[]
    LANGUAGE sql STABLE
    AS $$
  WITH c AS (SELECT m.*, coalesce(cv.code_nm, m.value_txt) AS v FROM meta.metadata_value m JOIN meta.attribute a USING (attribute_id)
             LEFT JOIN cmm.code_value cv ON cv.code_value_id = m.code_value_id
             WHERE m.dataset_version_id = p_ver AND a.attr_cd = p_attr AND coalesce(cv.code_nm, m.value_txt) IS NOT NULL)
  SELECT CASE WHEN EXISTS (SELECT 1 FROM c WHERE offering_id = p_off)
              THEN (SELECT array_agg(v ORDER BY value_no) FROM c WHERE offering_id = p_off)
              ELSE (SELECT array_agg(v ORDER BY value_no) FROM c WHERE offering_id IS NULL AND is_preferred) END $$;


--
-- Name: FUNCTION pick_arr(p_off bigint, p_ver bigint, p_attr text); Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON FUNCTION srch.pick_arr(p_off bigint, p_ver bigint, p_attr text) IS '검색 문서용 반복 값 고르기 (키워드·주제)';


--
-- Name: pick_num(bigint, bigint, text); Type: FUNCTION; Schema: srch; Owner: -
--

CREATE FUNCTION srch.pick_num(p_off bigint, p_ver bigint, p_attr text) RETURNS numeric
    LANGUAGE sql STABLE
    AS $$
  SELECT m.value_num FROM meta.metadata_value m JOIN meta.attribute a USING (attribute_id)
  WHERE m.dataset_version_id = p_ver AND a.attr_cd = p_attr AND m.value_num IS NOT NULL
    AND (m.offering_id = p_off OR m.offering_id IS NULL)
  ORDER BY (m.offering_id = p_off) DESC NULLS LAST, m.is_preferred DESC, m.value_no LIMIT 1 $$;


--
-- Name: FUNCTION pick_num(p_off bigint, p_ver bigint, p_attr text); Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON FUNCTION srch.pick_num(p_off bigint, p_ver bigint, p_attr text) IS '검색 문서용 숫자 값 고르기 (대상자 수·행 수)';


--
-- Name: pick_txt(bigint, bigint, text); Type: FUNCTION; Schema: srch; Owner: -
--

CREATE FUNCTION srch.pick_txt(p_off bigint, p_ver bigint, p_attr text) RETURNS text
    LANGUAGE sql STABLE
    AS $$
  SELECT coalesce(cv.code_nm, og.org_nm, m.value_txt, m.value_num::text)
  FROM meta.metadata_value m JOIN meta.attribute a USING (attribute_id)
  LEFT JOIN cmm.code_value cv ON cv.code_value_id = m.code_value_id LEFT JOIN cmm.organization og ON og.org_id = m.org_id
  WHERE m.dataset_version_id = p_ver AND a.attr_cd = p_attr AND coalesce(m.value_txt, m.value_num::text, m.code_value_id::text, m.org_id::text) IS NOT NULL
    AND (m.offering_id = p_off OR (m.offering_id IS NULL AND m.is_preferred))
  ORDER BY (m.offering_id = p_off) DESC NULLS LAST, m.value_no LIMIT 1 $$;


--
-- Name: FUNCTION pick_txt(p_off bigint, p_ver bigint, p_attr text); Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON FUNCTION srch.pick_txt(p_off bigint, p_ver bigint, p_attr text) IS '검색 문서용 단일 값 고르기 — 제공 값 우선, 없으면 데이터셋 대표값';


--
-- Name: refresh_by_offering(text[], text, text); Type: PROCEDURE; Schema: srch; Owner: -
--

CREATE PROCEDURE srch.refresh_by_offering(IN p_offering_cds text[], IN p_trigger text DEFAULT '수동'::text, IN p_by text DEFAULT CURRENT_USER)
    LANGUAGE plpgsql
    AS $$
DECLARE v_ids BIGINT[];
BEGIN
  SELECT array_agg(DISTINCT dataset_id) INTO v_ids FROM meta.offering WHERE offering_cd = ANY (p_offering_cds);
  CALL srch.refresh_search_safe(v_ids, p_trigger, p_by);
END $$;


--
-- Name: PROCEDURE refresh_by_offering(IN p_offering_cds text[], IN p_trigger text, IN p_by text); Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON PROCEDURE srch.refresh_by_offering(IN p_offering_cds text[], IN p_trigger text, IN p_by text) IS '제공 코드(의정원 리스트 ID)로 안전 갱신 — 그 제공이 속한 데이터셋 전체를 다시 만듦';


--
-- Name: refresh_search_doc(); Type: PROCEDURE; Schema: srch; Owner: -
--

CREATE PROCEDURE srch.refresh_search_doc()
    LANGUAGE sql
    AS $$ CALL srch.build_search_doc(NULL); $$;


--
-- Name: PROCEDURE refresh_search_doc(); Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON PROCEDURE srch.refresh_search_doc() IS '검색 문서 전체 재생성 (시험 없음 — 최초 적재용). 운영 중에는 refresh_search_safe 사용';


--
-- Name: refresh_search_safe(bigint[], text, text, boolean); Type: PROCEDURE; Schema: srch; Owner: -
--

CREATE PROCEDURE srch.refresh_search_safe(IN p_dataset_ids bigint[] DEFAULT NULL::bigint[], IN p_trigger text DEFAULT '수동'::text, IN p_by text DEFAULT CURRENT_USER, IN p_force boolean DEFAULT false)
    LANGUAGE plpgsql
    AS $$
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
    CALL srch.build_search_doc(p_dataset_ids);
    SELECT count(*) INTO v_doc FROM srch.search_doc;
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
  UPDATE srch.refresh_run SET status_cd = v_status, finished_at = clock_timestamp(),
         doc_cnt = CASE WHEN v_status = '반영' THEN v_doc END, pass_cnt = v_pass,
         fail_cnt = cardinality(v_fail), fail_cases = v_fail, fail_txt = srch.fail_text(v_res), error_txt = v_err
  WHERE refresh_id = v_id;
  IF v_status <> '반영' THEN
    PERFORM pg_notify('search_refresh', json_build_object('refresh_id', v_id, 'status', v_status, 'fail_cases', v_fail, 'error', v_err)::text);
  END IF;
END $$;


--
-- Name: PROCEDURE refresh_search_safe(IN p_dataset_ids bigint[], IN p_trigger text, IN p_by text, IN p_force boolean); Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON PROCEDURE srch.refresh_search_safe(IN p_dataset_ids bigint[], IN p_trigger text, IN p_by text, IN p_force boolean) IS '안전 갱신 — 승인 시(해당 데이터셋)·야간 배치(전체)에 호출. 차단 케이스 실패 시 반영하지 않고 보류·알림';


--
-- Name: run_tests(text, text); Type: PROCEDURE; Schema: srch; Owner: -
--

CREATE PROCEDURE srch.run_tests(IN p_trigger text, IN p_by text DEFAULT CURRENT_USER)
    LANGUAGE plpgsql
    AS $$
DECLARE v_res JSONB; v_pass INT; v_fail TEXT[];
BEGIN
  SELECT coalesce(jsonb_agg(to_jsonb(e)), '[]'), count(*) FILTER (WHERE e.is_pass),
         coalesce(array_agg(e.case_cd::text) FILTER (WHERE NOT e.is_pass), '{}')
    INTO v_res, v_pass, v_fail FROM srch.eval_tests() e;
  INSERT INTO srch.refresh_run (scope_txt, trigger_txt, finished_at, status_cd, pass_cnt, fail_cnt, fail_cases, fail_txt, requested_by)
  VALUES ('시험만', p_trigger, clock_timestamp(), '시험', v_pass, cardinality(v_fail), v_fail, srch.fail_text(v_res), p_by);
END $$;


--
-- Name: PROCEDURE run_tests(IN p_trigger text, IN p_by text); Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON PROCEDURE srch.run_tests(IN p_trigger text, IN p_by text) IS '시험만 수동 실행 → srch.refresh_run 에 상태 ''시험''으로 기록 (검색 문서는 건드리지 않음)';


--
-- Name: search_full(text); Type: FUNCTION; Schema: srch; Owner: -
--

CREATE FUNCTION srch.search_full(p_q text) RETURNS TABLE(offering_cd character varying, title character varying, org_nm character varying, score numeric, matched text[], same_data_cnt integer, relax_cd character varying, used_q text)
    LANGUAGE plpgsql STABLE
    AS $$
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
END $$;


--
-- Name: FUNCTION search_full(p_q text); Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON FUNCTION srch.search_full(p_q text) IS '포털 데이터셋 검색 전체 흐름 (모든 단어 → 0건이면 하나라도 → 끝말 떼고 하나라도, 설명서 4쪽 ⑥ 순서). relax_cd: NULL=넓히지 않음 / 일부일치 / 끝말제거, used_q: 실제로 찾은 검색어. 검색 시험(eval_tests)도 이 함수로 채점 (11/24)';


--
-- Name: search_lv1(text, boolean); Type: FUNCTION; Schema: srch; Owner: -
--

CREATE FUNCTION srch.search_lv1(p_q text, p_any boolean DEFAULT false) RETURNS TABLE(offering_cd character varying, title character varying, org_nm character varying, score numeric, matched text[], same_data_cnt integer)
    LANGUAGE sql STABLE
    AS $$
WITH w AS (SELECT field_cd, weight_num FROM srch.search_weight),
toks AS (SELECT DISTINCT t FROM unnest(regexp_split_to_array(lower(trim(p_q)), '\s+')) t WHERE t <> ''),
d AS (SELECT s.*,
        lower(s.title) f_title,
        lower(coalesce(s.org_nm,'') || ' ' || coalesce((SELECT string_agg(n.name_nm, ' ') FROM cmm.org_name n WHERE n.org_id = s.org_id AND n.is_search), '')) f_org,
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


--
-- Name: FUNCTION search_lv1(p_q text, p_any boolean); Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON FUNCTION srch.search_lv1(p_q text, p_any boolean) IS 'Lv1 키워드·연도 검색 기준 구현 (포털 검색과 시험이 같은 함수를 씀). p_any=TRUE: 단어 중 하나라도 걸리면 (0건일 때 넓혀 찾기 — 기준 협의 중)';


--
-- Name: short_list(text[]); Type: FUNCTION; Schema: srch; Owner: -
--

CREATE FUNCTION srch.short_list(p text[]) RETURNS text
    LANGUAGE sql IMMUTABLE
    AS $$
SELECT array_to_string(p[1:10], ', ') || CASE WHEN cardinality(p) > 10 THEN ' 외 ' || (cardinality(p) - 10) || '건' ELSE '' END $$;


--
-- Name: FUNCTION short_list(p text[]); Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON FUNCTION srch.short_list(p text[]) IS 'ID 목록을 10개까지 쓰고 나머지는 "외 n건"';


--
-- Name: strip_suffix(text); Type: FUNCTION; Schema: srch; Owner: -
--

CREATE FUNCTION srch.strip_suffix(p_q text) RETURNS text
    LANGUAGE plpgsql IMMUTABLE
    AS $_$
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
END $_$;


--
-- Name: FUNCTION strip_suffix(p_q text); Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON FUNCTION srch.strip_suffix(p_q text) IS '0건일 때 넓혀 찾기 ②: 단어 끝 조사(3글자 이상 단어만)와 일반 끝말(데이터·자료·DB·정보·현황) 떼기';


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: call_log; Type: TABLE; Schema: ai; Owner: -
--

CREATE TABLE ai.call_log (
    call_id bigint NOT NULL,
    model_cd character varying(40),
    endpoint_cd character varying(60),
    input_chars integer,
    output_chars integer,
    tokens_in integer,
    tokens_out integer,
    item_cnt integer,
    latency_ms integer,
    is_ok boolean NOT NULL,
    error_txt text,
    fallback_rank integer,
    ref_type_nm character varying(40),
    ref_id bigint,
    called_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: TABLE call_log; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON TABLE ai.call_log IS 'AI 호출 기록 — 지연시간·오류율·대체 비율 산출 (SFR-006). 연결 점검도 여기에';


--
-- Name: COLUMN call_log.call_id; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.call_log.call_id IS '일련번호';


--
-- Name: COLUMN call_log.model_cd; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.call_log.model_cd IS '업무 모델';


--
-- Name: COLUMN call_log.endpoint_cd; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.call_log.endpoint_cd IS '연결';


--
-- Name: COLUMN call_log.input_chars; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.call_log.input_chars IS '입력 글자 수';


--
-- Name: COLUMN call_log.output_chars; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.call_log.output_chars IS '출력 글자 수';


--
-- Name: COLUMN call_log.tokens_in; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.call_log.tokens_in IS '입력 토큰';


--
-- Name: COLUMN call_log.tokens_out; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.call_log.tokens_out IS '출력 토큰';


--
-- Name: COLUMN call_log.item_cnt; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.call_log.item_cnt IS '처리 건수 (임베딩 묶음)';


--
-- Name: COLUMN call_log.latency_ms; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.call_log.latency_ms IS '응답 시간(ms)';


--
-- Name: COLUMN call_log.is_ok; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.call_log.is_ok IS '성공 여부';


--
-- Name: COLUMN call_log.error_txt; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.call_log.error_txt IS '오류 메시지';


--
-- Name: COLUMN call_log.fallback_rank; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.call_log.fallback_rank IS '연결 순번 (0 = 주력)';


--
-- Name: COLUMN call_log.ref_type_nm; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.call_log.ref_type_nm IS '호출 업무 구분';


--
-- Name: COLUMN call_log.ref_id; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.call_log.ref_id IS '업무 대상 ID';


--
-- Name: COLUMN call_log.called_at; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.call_log.called_at IS '호출 일시';


--
-- Name: call_log_call_id_seq; Type: SEQUENCE; Schema: ai; Owner: -
--

ALTER TABLE ai.call_log ALTER COLUMN call_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME ai.call_log_call_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: endpoint; Type: TABLE; Schema: ai; Owner: -
--

CREATE TABLE ai.endpoint (
    endpoint_cd character varying(60) NOT NULL,
    provider_cd character varying(20) NOT NULL,
    model_nm character varying(200) NOT NULL,
    kind_cd character varying(10) NOT NULL,
    base_url character varying(500),
    key_env_nm character varying(60),
    status_cd character varying(10) DEFAULT '사용'::character varying NOT NULL,
    dims integer,
    note_txt text,
    last_check_at timestamp without time zone,
    last_check_ok boolean,
    last_check_ms integer,
    last_check_txt text,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    CONSTRAINT endpoint_kind_cd_check CHECK (((kind_cd)::text = ANY ((ARRAY['chat'::character varying, 'embed'::character varying, 'rerank'::character varying])::text[]))),
    CONSTRAINT endpoint_status_cd_check CHECK (((status_cd)::text = ANY ((ARRAY['사용'::character varying, '중지'::character varying])::text[])))
);


--
-- Name: TABLE endpoint; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON TABLE ai.endpoint IS 'AI 연결 — 실제 호출 대상 모델 (NVIDIA·Gemini·사내 서버). 키는 .env 이름만';


--
-- Name: COLUMN endpoint.endpoint_cd; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.endpoint.endpoint_cd IS '연결 코드 (nv:nemotron-3.5-super-120b …)';


--
-- Name: COLUMN endpoint.provider_cd; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.endpoint.provider_cd IS '공급자';


--
-- Name: COLUMN endpoint.model_nm; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.endpoint.model_nm IS '모델 이름';


--
-- Name: COLUMN endpoint.kind_cd; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.endpoint.kind_cd IS '종류: chat / embed / rerank';


--
-- Name: COLUMN endpoint.base_url; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.endpoint.base_url IS '주소';


--
-- Name: COLUMN endpoint.key_env_nm; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.endpoint.key_env_nm IS 'API 키 환경변수 이름';


--
-- Name: COLUMN endpoint.status_cd; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.endpoint.status_cd IS '상태: 사용 / 중지';


--
-- Name: COLUMN endpoint.dims; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.endpoint.dims IS '벡터 차원 (embed)';


--
-- Name: COLUMN endpoint.note_txt; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.endpoint.note_txt IS '설명';


--
-- Name: COLUMN endpoint.last_check_at; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.endpoint.last_check_at IS '마지막 점검 일시';


--
-- Name: COLUMN endpoint.last_check_ok; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.endpoint.last_check_ok IS '점검 결과';


--
-- Name: COLUMN endpoint.last_check_ms; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.endpoint.last_check_ms IS '점검 응답 시간(ms)';


--
-- Name: COLUMN endpoint.last_check_txt; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.endpoint.last_check_txt IS '점검 메시지';


--
-- Name: COLUMN endpoint.created_at; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.endpoint.created_at IS '등록 일시';


--
-- Name: model; Type: TABLE; Schema: ai; Owner: -
--

CREATE TABLE ai.model (
    model_cd character varying(40) NOT NULL,
    model_nm character varying(200) NOT NULL,
    purpose_txt text,
    area_txt character varying(200),
    model_type_cd character varying(20),
    version_txt character varying(20),
    status_cd character varying(10) DEFAULT '운영'::character varying NOT NULL,
    chain character varying(60)[],
    params_json jsonb,
    description_txt text,
    updated_at timestamp without time zone,
    CONSTRAINT model_status_cd_check CHECK (((status_cd)::text = ANY ((ARRAY['운영'::character varying, '개발'::character varying, '계획'::character varying, '중지'::character varying])::text[])))
);


--
-- Name: TABLE model; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON TABLE ai.model IS '업무 AI 모델 — 업무 단위 AI(논문 검수 · 연구설계 · 검색 임베딩 …)와 연결 순서(chain). 변경 이력은 cmm.audit_log (v0.2 tb_ai_model_hist 흡수)';


--
-- Name: COLUMN model.model_cd; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.model.model_cd IS '업무 모델 코드 (paper-review …)';


--
-- Name: COLUMN model.model_nm; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.model.model_nm IS '이름';


--
-- Name: COLUMN model.purpose_txt; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.model.purpose_txt IS '하는 일';


--
-- Name: COLUMN model.area_txt; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.model.area_txt IS '적용 영역 (요구사항 ID)';


--
-- Name: COLUMN model.model_type_cd; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.model.model_type_cd IS '유형';


--
-- Name: COLUMN model.version_txt; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.model.version_txt IS '버전';


--
-- Name: COLUMN model.status_cd; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.model.status_cd IS '상태: 운영 / 중지 / 계획';


--
-- Name: COLUMN model.chain; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.model.chain IS '연결 순서 (ai.endpoint, 앞이 주력)';


--
-- Name: COLUMN model.params_json; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.model.params_json IS '호출 설정 (temperature · max_tokens — 추론형 모델은 생각에도 토큰을 써서 넉넉히: 논문 검수 4000, 11/17)';


--
-- Name: COLUMN model.description_txt; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.model.description_txt IS '설명';


--
-- Name: COLUMN model.updated_at; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.model.updated_at IS '수정 일시';


--
-- Name: train_set; Type: TABLE; Schema: ai; Owner: -
--

CREATE TABLE ai.train_set (
    train_set_id bigint NOT NULL,
    train_set_nm character varying(200) NOT NULL,
    purpose_txt character varying(200),
    model_cd character varying(40),
    source_txt character varying(200),
    record_cnt integer,
    items_json jsonb,
    quality_txt text,
    created_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: TABLE train_set; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON TABLE ai.train_set IS 'AI 학습·평가 데이터 — 예: 논문 판정 검증 세트(의정원 판정), AI 문구 수정 기록 묶음 (SFR-006)';


--
-- Name: COLUMN train_set.train_set_id; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.train_set.train_set_id IS '일련번호';


--
-- Name: COLUMN train_set.train_set_nm; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.train_set.train_set_nm IS '이름';


--
-- Name: COLUMN train_set.purpose_txt; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.train_set.purpose_txt IS '용도 (학습 / 평가)';


--
-- Name: COLUMN train_set.model_cd; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.train_set.model_cd IS '대상 업무 모델 (FK)';


--
-- Name: COLUMN train_set.source_txt; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.train_set.source_txt IS '출처';


--
-- Name: COLUMN train_set.record_cnt; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.train_set.record_cnt IS '건수';


--
-- Name: COLUMN train_set.items_json; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.train_set.items_json IS '항목 (작은 세트만, 큰 세트는 파일 위치)';


--
-- Name: COLUMN train_set.quality_txt; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.train_set.quality_txt IS '품질 메모';


--
-- Name: COLUMN train_set.created_at; Type: COMMENT; Schema: ai; Owner: -
--

COMMENT ON COLUMN ai.train_set.created_at IS '등록 일시';


--
-- Name: train_set_train_set_id_seq; Type: SEQUENCE; Schema: ai; Owner: -
--

ALTER TABLE ai.train_set ALTER COLUMN train_set_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME ai.train_set_train_set_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: application; Type: TABLE; Schema: aply; Owner: -
--

CREATE TABLE aply.application (
    application_id bigint NOT NULL,
    request_type_cd character varying(10) NOT NULL,
    applicant_nm character varying(100) NOT NULL,
    affiliation_txt character varying(200),
    title character varying(500) NOT NULL,
    purpose_txt text,
    design_id bigint,
    cohort_query_id bigint,
    provide_type_cd character varying(10),
    status_cd character varying(10) DEFAULT '작성중'::character varying NOT NULL,
    submitted_at timestamp without time zone,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone,
    CONSTRAINT application_request_type_cd_check CHECK (((request_type_cd)::text = ANY ((ARRAY['중개포털'::character varying, 'AI바우처'::character varying, '테스트베드'::character varying])::text[])))
);


--
-- Name: TABLE application; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON TABLE aply.application IS '이용 신청 — 신청 1건. 신청 대상(제공 · 그 시점 버전)은 aply.application_item';


--
-- Name: COLUMN application.application_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application.application_id IS '신청 일련번호';


--
-- Name: COLUMN application.request_type_cd; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application.request_type_cd IS '신청 유형(지원 사업): 중개포털 / AI바우처 / 테스트베드 — 신청 문서 서식(doc_template.apply_to_txt)을 고르는 기준';


--
-- Name: COLUMN application.applicant_nm; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application.applicant_nm IS '신청자';


--
-- Name: COLUMN application.affiliation_txt; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application.affiliation_txt IS '소속';


--
-- Name: COLUMN application.title; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application.title IS '연구 제목';


--
-- Name: COLUMN application.purpose_txt; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application.purpose_txt IS '연구 목적';


--
-- Name: COLUMN application.design_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application.design_id IS '연구 설계 (FK)';


--
-- Name: COLUMN application.cohort_query_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application.cohort_query_id IS '코호트 질의 (FK)';


--
-- Name: COLUMN application.provide_type_cd; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application.provide_type_cd IS '제공 방식 (반출 / 원격분석 / 결과 반출 …)';


--
-- Name: COLUMN application.status_cd; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application.status_cd IS '진행 상태';


--
-- Name: COLUMN application.submitted_at; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application.submitted_at IS '제출 일시';


--
-- Name: COLUMN application.created_at; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application.created_at IS '작성 일시';


--
-- Name: COLUMN application.updated_at; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application.updated_at IS '수정 일시';


--
-- Name: application_application_id_seq; Type: SEQUENCE; Schema: aply; Owner: -
--

ALTER TABLE aply.application ALTER COLUMN application_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME aply.application_application_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: application_doc; Type: TABLE; Schema: aply; Owner: -
--

CREATE TABLE aply.application_doc (
    app_doc_id bigint NOT NULL,
    application_id bigint,
    template_cd character varying(40),
    template_version_no integer,
    doc_type_cd character varying(20) NOT NULL,
    version_no integer DEFAULT 1 NOT NULL,
    is_current boolean DEFAULT true NOT NULL,
    sections_json jsonb,
    ref_document_ids bigint[],
    ext_refs_json jsonb,
    memo_txt text,
    created_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: TABLE application_doc; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON TABLE aply.application_doc IS '신청 문서 — 저장할 때마다 버전 1행, 현재본은 is_current (v0.2 tb_research_doc + tb_doc_version 통합)';


--
-- Name: COLUMN application_doc.app_doc_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_doc.app_doc_id IS '문서 일련번호';


--
-- Name: COLUMN application_doc.application_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_doc.application_id IS '신청 (FK)';


--
-- Name: COLUMN application_doc.template_cd; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_doc.template_cd IS '서식 (FK)';


--
-- Name: COLUMN application_doc.template_version_no; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_doc.template_version_no IS '서식 버전';


--
-- Name: COLUMN application_doc.doc_type_cd; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_doc.doc_type_cd IS '문서 유형';


--
-- Name: COLUMN application_doc.version_no; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_doc.version_no IS '문서 버전';


--
-- Name: COLUMN application_doc.is_current; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_doc.is_current IS '현재본 여부';


--
-- Name: COLUMN application_doc.sections_json; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_doc.sections_json IS '섹션 내용';


--
-- Name: COLUMN application_doc.ref_document_ids; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_doc.ref_document_ids IS '인용 문서 (rsch.document)';


--
-- Name: COLUMN application_doc.ext_refs_json; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_doc.ext_refs_json IS '외부 인용';


--
-- Name: COLUMN application_doc.memo_txt; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_doc.memo_txt IS '메모';


--
-- Name: COLUMN application_doc.created_at; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_doc.created_at IS '저장 일시';


--
-- Name: application_doc_app_doc_id_seq; Type: SEQUENCE; Schema: aply; Owner: -
--

ALTER TABLE aply.application_doc ALTER COLUMN app_doc_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME aply.application_doc_app_doc_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: application_hist; Type: TABLE; Schema: aply; Owner: -
--

CREATE TABLE aply.application_hist (
    hist_id bigint NOT NULL,
    application_id bigint NOT NULL,
    status_cd character varying(10) NOT NULL,
    memo_txt text,
    changed_by character varying(50),
    changed_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: TABLE application_hist; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON TABLE aply.application_hist IS '신청 진행 이력 — 상태가 바뀔 때마다 1행 (신청자·담당자 화면의 진행 내역). 공통 변경 이력과 따로 둠 (11/17 결정)';


--
-- Name: COLUMN application_hist.hist_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_hist.hist_id IS '이력 일련번호';


--
-- Name: COLUMN application_hist.application_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_hist.application_id IS '신청 (FK)';


--
-- Name: COLUMN application_hist.status_cd; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_hist.status_cd IS '바뀐 상태';


--
-- Name: COLUMN application_hist.memo_txt; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_hist.memo_txt IS '메모';


--
-- Name: COLUMN application_hist.changed_by; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_hist.changed_by IS '처리자';


--
-- Name: COLUMN application_hist.changed_at; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_hist.changed_at IS '변경 일시';


--
-- Name: application_hist_hist_id_seq; Type: SEQUENCE; Schema: aply; Owner: -
--

ALTER TABLE aply.application_hist ALTER COLUMN hist_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME aply.application_hist_hist_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: application_item; Type: TABLE; Schema: aply; Owner: -
--

CREATE TABLE aply.application_item (
    application_id bigint NOT NULL,
    offering_id bigint NOT NULL,
    dataset_version_id bigint
);


--
-- Name: TABLE application_item; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON TABLE aply.application_item IS '신청 대상 — 신청 × 제공 1행. 신청은 창구 단위(신청 절차·기관이 창구마다 다름, 11/17 결정)라 제공으로 기록하고, 그 시점 데이터셋 버전을 함께 남김 (11/17 #5, v0.3 초안의 목록 칸 2개 대체)';


--
-- Name: COLUMN application_item.application_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_item.application_id IS '신청 (FK)';


--
-- Name: COLUMN application_item.offering_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_item.offering_id IS '신청 제공 (FK)';


--
-- Name: COLUMN application_item.dataset_version_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.application_item.dataset_version_id IS '신청 시점 데이터셋 버전 (FK)';


--
-- Name: cohort_dispatch; Type: TABLE; Schema: aply; Owner: -
--

CREATE TABLE aply.cohort_dispatch (
    dispatch_id bigint NOT NULL,
    cohort_query_id bigint NOT NULL,
    agent_id bigint NOT NULL,
    status_cd character varying(10) DEFAULT '대기'::character varying NOT NULL,
    sent_at timestamp without time zone,
    done_at timestamp without time zone,
    elapsed_ms integer,
    result_json jsonb,
    error_txt text,
    CONSTRAINT cohort_dispatch_status_cd_check CHECK (((status_cd)::text = ANY ((ARRAY['대기'::character varying, '전송'::character varying, '완료'::character varying, '실패'::character varying])::text[])))
);


--
-- Name: TABLE cohort_dispatch; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON TABLE aply.cohort_dispatch IS '코호트 질의 전달 — 질의 1건 × Agent 1곳 = 1행. 결과는 건수(집계)만';


--
-- Name: COLUMN cohort_dispatch.dispatch_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.cohort_dispatch.dispatch_id IS '전달 일련번호';


--
-- Name: COLUMN cohort_dispatch.cohort_query_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.cohort_dispatch.cohort_query_id IS '질의 (FK)';


--
-- Name: COLUMN cohort_dispatch.agent_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.cohort_dispatch.agent_id IS 'Agent (FK)';


--
-- Name: COLUMN cohort_dispatch.status_cd; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.cohort_dispatch.status_cd IS '상태: 대기 / 전송 / 완료 / 실패';


--
-- Name: COLUMN cohort_dispatch.sent_at; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.cohort_dispatch.sent_at IS '전송 일시';


--
-- Name: COLUMN cohort_dispatch.done_at; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.cohort_dispatch.done_at IS '완료 일시';


--
-- Name: COLUMN cohort_dispatch.elapsed_ms; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.cohort_dispatch.elapsed_ms IS '소요 시간(ms)';


--
-- Name: COLUMN cohort_dispatch.result_json; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.cohort_dispatch.result_json IS '결과 (건수)';


--
-- Name: COLUMN cohort_dispatch.error_txt; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.cohort_dispatch.error_txt IS '오류';


--
-- Name: cohort_dispatch_dispatch_id_seq; Type: SEQUENCE; Schema: aply; Owner: -
--

ALTER TABLE aply.cohort_dispatch ALTER COLUMN dispatch_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME aply.cohort_dispatch_dispatch_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: cohort_query; Type: TABLE; Schema: aply; Owner: -
--

CREATE TABLE aply.cohort_query (
    cohort_query_id bigint NOT NULL,
    design_id bigint,
    nl_txt text,
    criteria_json jsonb NOT NULL,
    criteria_expanded jsonb,
    requested_by character varying(50),
    created_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: TABLE cohort_query; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON TABLE aply.cohort_query IS '코호트 질의 (Lv3) — 대상자 조건(표준 개념) → 병원별 Agent에 전달해 건수만 받음';


--
-- Name: COLUMN cohort_query.cohort_query_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.cohort_query.cohort_query_id IS '질의 일련번호';


--
-- Name: COLUMN cohort_query.design_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.cohort_query.design_id IS '연구 설계 (FK, 없으면 단독 질의)';


--
-- Name: COLUMN cohort_query.nl_txt; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.cohort_query.nl_txt IS '자연어 조건';


--
-- Name: COLUMN cohort_query.criteria_json; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.cohort_query.criteria_json IS '조건 (표준 개념)';


--
-- Name: COLUMN cohort_query.criteria_expanded; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.cohort_query.criteria_expanded IS '하위 코드까지 펼친 조건 (cmm.code_value 상위 코드를 따라 재귀 조회)';


--
-- Name: COLUMN cohort_query.requested_by; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.cohort_query.requested_by IS '요청자';


--
-- Name: COLUMN cohort_query.created_at; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.cohort_query.created_at IS '요청 일시';


--
-- Name: cohort_query_cohort_query_id_seq; Type: SEQUENCE; Schema: aply; Owner: -
--

ALTER TABLE aply.cohort_query ALTER COLUMN cohort_query_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME aply.cohort_query_cohort_query_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: doc_edit; Type: TABLE; Schema: aply; Owner: -
--

CREATE TABLE aply.doc_edit (
    edit_id bigint NOT NULL,
    app_doc_id bigint,
    section_key character varying(60) NOT NULL,
    ai_txt text,
    human_txt text,
    edit_ratio numeric(5,3),
    ai_call_id bigint,
    created_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: TABLE doc_edit; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON TABLE aply.doc_edit IS 'AI 문구 수정 기록 — AI 추천 문구를 연구자가 고친 결과 (다음 작성 예시·품질 지표·학습 데이터, SFR-008)';


--
-- Name: COLUMN doc_edit.edit_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.doc_edit.edit_id IS '일련번호';


--
-- Name: COLUMN doc_edit.app_doc_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.doc_edit.app_doc_id IS '문서 (FK)';


--
-- Name: COLUMN doc_edit.section_key; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.doc_edit.section_key IS '섹션';


--
-- Name: COLUMN doc_edit.ai_txt; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.doc_edit.ai_txt IS 'AI 추천 문구';


--
-- Name: COLUMN doc_edit.human_txt; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.doc_edit.human_txt IS '연구자 최종 문구';


--
-- Name: COLUMN doc_edit.edit_ratio; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.doc_edit.edit_ratio IS '수정 비율';


--
-- Name: COLUMN doc_edit.ai_call_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.doc_edit.ai_call_id IS 'AI 호출 (ai.call_log)';


--
-- Name: COLUMN doc_edit.created_at; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.doc_edit.created_at IS '기록 일시';


--
-- Name: doc_edit_edit_id_seq; Type: SEQUENCE; Schema: aply; Owner: -
--

ALTER TABLE aply.doc_edit ALTER COLUMN edit_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME aply.doc_edit_edit_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: doc_template; Type: TABLE; Schema: aply; Owner: -
--

CREATE TABLE aply.doc_template (
    template_cd character varying(40) NOT NULL,
    template_nm character varying(200) NOT NULL,
    doc_type_cd character varying(20) NOT NULL,
    apply_to_txt character varying(100),
    sections_json jsonb NOT NULL,
    version_no integer DEFAULT 1 NOT NULL,
    updated_at timestamp without time zone
);


--
-- Name: TABLE doc_template; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON TABLE aply.doc_template IS '신청 문서 서식 — 연구계획서·심의신청서 등 섹션 구성';


--
-- Name: COLUMN doc_template.template_cd; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.doc_template.template_cd IS '서식 코드';


--
-- Name: COLUMN doc_template.template_nm; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.doc_template.template_nm IS '서식 이름';


--
-- Name: COLUMN doc_template.doc_type_cd; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.doc_template.doc_type_cd IS '문서 유형';


--
-- Name: COLUMN doc_template.apply_to_txt; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.doc_template.apply_to_txt IS '적용 창구';


--
-- Name: COLUMN doc_template.sections_json; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.doc_template.sections_json IS '섹션 구성';


--
-- Name: COLUMN doc_template.version_no; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.doc_template.version_no IS '서식 버전';


--
-- Name: COLUMN doc_template.updated_at; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.doc_template.updated_at IS '수정 일시';


--
-- Name: research_design; Type: TABLE; Schema: aply; Owner: -
--

CREATE TABLE aply.research_design (
    design_id bigint NOT NULL,
    intent_txt text NOT NULL,
    design_json jsonb,
    validation_json jsonb,
    size_check_json jsonb,
    ai_call_id bigint,
    created_by character varying(50),
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone
);


--
-- Name: TABLE research_design; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON TABLE aply.research_design IS '연구 설계 (SFR-013) — 연구 의도 → 대상군·비교군·대조군 조건. 코호트 질의로 모수 확인';


--
-- Name: COLUMN research_design.design_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.research_design.design_id IS '설계 일련번호';


--
-- Name: COLUMN research_design.intent_txt; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.research_design.intent_txt IS '연구 의도 (자연어)';


--
-- Name: COLUMN research_design.design_json; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.research_design.design_json IS '설계안 (군별 조건)';


--
-- Name: COLUMN research_design.validation_json; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.research_design.validation_json IS '검증 결과 (가드레일)';


--
-- Name: COLUMN research_design.size_check_json; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.research_design.size_check_json IS '군별 모수 확인';


--
-- Name: COLUMN research_design.ai_call_id; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.research_design.ai_call_id IS '생성 AI 호출 (ai.call_log)';


--
-- Name: COLUMN research_design.created_by; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.research_design.created_by IS '작성자';


--
-- Name: COLUMN research_design.created_at; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.research_design.created_at IS '작성 일시';


--
-- Name: COLUMN research_design.updated_at; Type: COMMENT; Schema: aply; Owner: -
--

COMMENT ON COLUMN aply.research_design.updated_at IS '수정 일시';


--
-- Name: research_design_design_id_seq; Type: SEQUENCE; Schema: aply; Owner: -
--

ALTER TABLE aply.research_design ALTER COLUMN design_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME aply.research_design_design_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: agent; Type: TABLE; Schema: cmm; Owner: -
--

CREATE TABLE cmm.agent (
    agent_id bigint NOT NULL,
    org_id bigint NOT NULL,
    agent_cd character varying(20) NOT NULL,
    api_key_hash character varying(200),
    agent_version_txt character varying(40),
    catalog_id bigint,
    last_heartbeat_at timestamp without time zone,
    status_cd character varying(10) DEFAULT '대기'::character varying NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    CONSTRAINT agent_status_cd_check CHECK (((status_cd)::text = ANY ((ARRAY['대기'::character varying, '정상'::character varying, '끊김'::character varying, '중지'::character varying])::text[])))
);


--
-- Name: TABLE agent; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON TABLE cmm.agent IS '의료기관 Agent — 병원에 설치한 배포 SW. 메타데이터(항목정의서·프로파일)를 보내고 코호트 질의에 건수로 답함 (v0.2 tb_agent)';


--
-- Name: COLUMN agent.agent_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.agent.agent_id IS 'Agent 일련번호';


--
-- Name: COLUMN agent.org_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.agent.org_id IS '설치 기관 (FK)';


--
-- Name: COLUMN agent.agent_cd; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.agent.agent_cd IS 'Agent 코드 (PNU · KNU · CNU)';


--
-- Name: COLUMN agent.api_key_hash; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.agent.api_key_hash IS '인증키 해시 — 원문은 저장하지 않음, 잃어버리면 재발급 (11/17 결정)';


--
-- Name: COLUMN agent.agent_version_txt; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.agent.agent_version_txt IS 'Agent 버전';


--
-- Name: COLUMN agent.catalog_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.agent.catalog_id IS '이 Agent가 올리는 카탈로그 (meta.catalog)';


--
-- Name: COLUMN agent.last_heartbeat_at; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.agent.last_heartbeat_at IS '마지막 연결 확인';


--
-- Name: COLUMN agent.status_cd; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.agent.status_cd IS '상태: 대기 / 정상 / 끊김 / 중지';


--
-- Name: COLUMN agent.created_at; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.agent.created_at IS '등록 일시';


--
-- Name: agent_agent_id_seq; Type: SEQUENCE; Schema: cmm; Owner: -
--

ALTER TABLE cmm.agent ALTER COLUMN agent_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cmm.agent_agent_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: audit_log; Type: TABLE; Schema: cmm; Owner: -
--

CREATE TABLE cmm.audit_log (
    audit_id bigint NOT NULL,
    entity_nm character varying(60) NOT NULL,
    entity_id bigint NOT NULL,
    field_nm character varying(60),
    action_cd character varying(10) NOT NULL,
    before_val jsonb,
    after_val jsonb,
    reason_txt text,
    feedback_id bigint,
    changed_by character varying(50) NOT NULL,
    changed_at timestamp without time zone DEFAULT now() NOT NULL,
    CONSTRAINT audit_log_action_cd_check CHECK (((action_cd)::text = ANY ((ARRAY['등록'::character varying, '수정'::character varying, '삭제'::character varying, '상태변경'::character varying, '검수'::character varying, '배포'::character varying])::text[])))
);


--
-- Name: TABLE audit_log; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON TABLE cmm.audit_log IS '변경 이력 — 속성 정의·데이터셋·제공·값·상태 변경, AI 모델 배포·중지, 항목정의서 개정, 민감정보 검수를 한 곳에 (변경 전후·사유·수정자·일시, 10/23 Q32)';


--
-- Name: COLUMN audit_log.audit_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.audit_log.audit_id IS '이력 일련번호';


--
-- Name: COLUMN audit_log.entity_nm; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.audit_log.entity_nm IS '대상 테이블 (예: meta.metadata_value)';


--
-- Name: COLUMN audit_log.entity_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.audit_log.entity_id IS '대상 행 일련번호';


--
-- Name: COLUMN audit_log.field_nm; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.audit_log.field_nm IS '변경 칸 (행 전체면 NULL)';


--
-- Name: COLUMN audit_log.action_cd; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.audit_log.action_cd IS '변경 구분: 등록 / 수정 / 삭제 / 상태변경';


--
-- Name: COLUMN audit_log.before_val; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.audit_log.before_val IS '변경 전 값';


--
-- Name: COLUMN audit_log.after_val; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.audit_log.after_val IS '변경 후 값';


--
-- Name: COLUMN audit_log.reason_txt; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.audit_log.reason_txt IS '변경 사유';


--
-- Name: COLUMN audit_log.feedback_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.audit_log.feedback_id IS '반영한 수정 요청 (meta.feedback)';


--
-- Name: COLUMN audit_log.changed_by; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.audit_log.changed_by IS '변경자';


--
-- Name: COLUMN audit_log.changed_at; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.audit_log.changed_at IS '변경 일시';


--
-- Name: audit_log_audit_id_seq; Type: SEQUENCE; Schema: cmm; Owner: -
--

ALTER TABLE cmm.audit_log ALTER COLUMN audit_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cmm.audit_log_audit_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: code_set; Type: TABLE; Schema: cmm; Owner: -
--

CREATE TABLE cmm.code_set (
    code_set_id bigint NOT NULL,
    set_cd character varying(60) NOT NULL,
    set_nm character varying(200) NOT NULL,
    system_type_cd character varying(10) DEFAULT 'PORTAL'::character varying NOT NULL,
    system_nm character varying(200),
    version_txt character varying(50),
    owner_org_id bigint,
    source_txt character varying(500),
    src_code_id character varying(50),
    CONSTRAINT code_set_system_type_cd_check CHECK (((system_type_cd)::text = ANY ((ARRAY['PORTAL'::character varying, 'LV1_VOCAB'::character varying, 'LV2_CODE'::character varying, 'EXTERNAL'::character varying])::text[])))
);


--
-- Name: TABLE code_set; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON TABLE cmm.code_set IS '코드 그룹 — 선택지 목록 하나 (공통코드 그룹). 출처·버전·관리 기관도 여기에 (v0.2 코드 체계 code_system 통합, 11/17 결정). 예: 제공유형, 주제 분류, KCD-8 진단, K-CURE 성별코드';


--
-- Name: COLUMN code_set.code_set_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_set.code_set_id IS '코드 그룹 일련번호';


--
-- Name: COLUMN code_set.set_cd; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_set.set_cd IS '그룹 코드 (예: PROVIDER_TYPE, THEME, KCD, SEARCH_TERM, STD_TERM)';


--
-- Name: COLUMN code_set.set_nm; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_set.set_nm IS '그룹 이름';


--
-- Name: COLUMN code_set.system_type_cd; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_set.system_type_cd IS '출처 유형: PORTAL(운영 코드) / LV1_VOCAB(메타데이터 어휘) / LV2_CODE(항목정의서 코드) / EXTERNAL(외부 표준)';


--
-- Name: COLUMN code_set.system_nm; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_set.system_nm IS '출처 이름 (포털 코드 · HealthDCAT-KR · KCD · K-CURE 공통코드 · OMOP)';


--
-- Name: COLUMN code_set.version_txt; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_set.version_txt IS '버전 (예: KCD-8, 260715)';


--
-- Name: COLUMN code_set.owner_org_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_set.owner_org_id IS '관리 기관 (FK)';


--
-- Name: COLUMN code_set.source_txt; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_set.source_txt IS '근거 (정의서 C-01, 원문 URL, 코드정의서 파일명)';


--
-- Name: COLUMN code_set.src_code_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_set.src_code_id IS '항목정의서 원문 코드ID (Lv2)';


--
-- Name: code_set_code_set_id_seq; Type: SEQUENCE; Schema: cmm; Owner: -
--

ALTER TABLE cmm.code_set ALTER COLUMN code_set_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cmm.code_set_code_set_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: code_value; Type: TABLE; Schema: cmm; Owner: -
--

CREATE TABLE cmm.code_value (
    code_value_id bigint NOT NULL,
    code_set_id bigint NOT NULL,
    code character varying(100) NOT NULL,
    code_nm character varying(500) NOT NULL,
    display_nm character varying(200),
    parent_code_value_id bigint,
    match_terms text[],
    eng_nm character varying(500),
    synonyms text[],
    domain_cd character varying(40),
    unit_txt character varying(40),
    col_patterns text[],
    is_group boolean DEFAULT false NOT NULL,
    sort_no integer,
    is_active boolean DEFAULT true NOT NULL
);


--
-- Name: TABLE code_value; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON TABLE cmm.code_value IS '코드 — 그룹 안의 선택지 (공통코드). 상위 코드 칸으로 계층 — 하위 전체는 재귀 조회(WITH RECURSIVE)로 찾음. 판정 단어(match_terms)로 자동 분류';


--
-- Name: COLUMN code_value.code_value_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_value.code_value_id IS '코드 값 일련번호';


--
-- Name: COLUMN code_value.code_set_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_value.code_set_id IS '코드 그룹 (FK)';


--
-- Name: COLUMN code_value.code; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_value.code IS '코드';


--
-- Name: COLUMN code_value.code_nm; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_value.code_nm IS '코드 이름';


--
-- Name: COLUMN code_value.display_nm; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_value.display_nm IS '화면 표시 이름 (제공유형 공통 → ''단독'', 정의서 C-01)';


--
-- Name: COLUMN code_value.parent_code_value_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_value.parent_code_value_id IS '상위 코드 (주제 분류·KCD 계층 — 코호트 "당뇨 전체"는 이 칸을 따라 재귀 조회)';


--
-- Name: COLUMN code_value.match_terms; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_value.match_terms IS '판정 단어 (주제 분류 C-06)';


--
-- Name: COLUMN code_value.eng_nm; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_value.eng_nm IS '영문 이름 (외부 표준 개념명)';


--
-- Name: COLUMN code_value.synonyms; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_value.synonyms IS '동의어 (검색 사전 · 개념 동의어, v0.2 srch.search_term·tb_concept 흡수)';


--
-- Name: COLUMN code_value.domain_cd; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_value.domain_cd IS '도메인 (진단·약물·검사 …, 외부 표준)';


--
-- Name: COLUMN code_value.unit_txt; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_value.unit_txt IS '단위 (검사 항목)';


--
-- Name: COLUMN code_value.col_patterns; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_value.col_patterns IS '컬럼명 패턴 (표준용어 → 항목 자동 매칭, v0.2 tb_std_term 흡수)';


--
-- Name: COLUMN code_value.is_group; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_value.is_group IS '묶음 코드 여부 — 그 자체로는 기록되지 않고 하위 코드 전체를 뜻함 (예: 스타틴 계열, ATC C10AA). 조건에 쓰면 하위를 항상 포함';


--
-- Name: COLUMN code_value.sort_no; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_value.sort_no IS '정렬 순서';


--
-- Name: COLUMN code_value.is_active; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.code_value.is_active IS '사용 여부';


--
-- Name: code_value_code_value_id_seq; Type: SEQUENCE; Schema: cmm; Owner: -
--

ALTER TABLE cmm.code_value ALTER COLUMN code_value_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cmm.code_value_code_value_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: event_log; Type: TABLE; Schema: cmm; Owner: -
--

CREATE TABLE cmm.event_log (
    event_id bigint NOT NULL,
    event_type_cd character varying(10) NOT NULL,
    event_cd character varying(40) NOT NULL,
    target_txt character varying(200),
    query_txt character varying(500),
    actor_cd character varying(64),
    status_cd character varying(10),
    record_cnt integer,
    bytes bigint,
    message_txt text,
    occurred_at timestamp without time zone DEFAULT now() NOT NULL,
    CONSTRAINT event_log_event_type_cd_check CHECK (((event_type_cd)::text = ANY ((ARRAY['이용'::character varying, '연계'::character varying, '문서활용'::character varying])::text[])))
);


--
-- Name: TABLE event_log; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON TABLE cmm.event_log IS '이벤트 기록 — 화면 이용(U-01) · 기관 연계 실행 · 문서 활용을 한 표에 (v0.2 srch.usage_event + tb_if_exec + tb_kb_usage 통합). 개인정보 없음';


--
-- Name: COLUMN event_log.event_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.event_log.event_id IS '일련번호';


--
-- Name: COLUMN event_log.event_type_cd; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.event_log.event_type_cd IS '구분: 이용 / 연계 / 문서활용';


--
-- Name: COLUMN event_log.event_cd; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.event_log.event_cd IS '기능·연계 종류 (C-13 기능명, Agent 동기화 등)';


--
-- Name: COLUMN event_log.target_txt; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.event_log.target_txt IS '대상 (데이터셋ID·PMID·기관코드)';


--
-- Name: COLUMN event_log.query_txt; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.event_log.query_txt IS '검색어';


--
-- Name: COLUMN event_log.actor_cd; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.event_log.actor_cd IS '방문자 구분값(무작위) 또는 Agent 코드';


--
-- Name: COLUMN event_log.status_cd; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.event_log.status_cd IS '결과 (연계: 성공·실패)';


--
-- Name: COLUMN event_log.record_cnt; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.event_log.record_cnt IS '건수 (연계)';


--
-- Name: COLUMN event_log.bytes; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.event_log.bytes IS '용량 (연계)';


--
-- Name: COLUMN event_log.message_txt; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.event_log.message_txt IS '메시지';


--
-- Name: COLUMN event_log.occurred_at; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.event_log.occurred_at IS '발생 일시';


--
-- Name: event_log_event_id_seq; Type: SEQUENCE; Schema: cmm; Owner: -
--

ALTER TABLE cmm.event_log ALTER COLUMN event_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cmm.event_log_event_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: org_name; Type: TABLE; Schema: cmm; Owner: -
--

CREATE TABLE cmm.org_name (
    org_name_id bigint NOT NULL,
    org_id bigint NOT NULL,
    name_nm character varying(200) NOT NULL,
    name_type_cd character varying(10) NOT NULL,
    valid_from_dt date,
    valid_to_dt date,
    is_search boolean DEFAULT true NOT NULL,
    CONSTRAINT org_name_name_type_cd_check CHECK (((name_type_cd)::text = ANY ((ARRAY['공식'::character varying, '줄임말'::character varying, '표기변형'::character varying, '옛이름'::character varying, '영문'::character varying])::text[])))
);


--
-- Name: TABLE org_name; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON TABLE cmm.org_name IS '기관 이름 — 공식명·줄임말·표기 변형·옛 이름·영문을 한 표에. 원천 적재 시 기관명 통일과 검색 정규화(질병청 → 질병관리청)에 사용';


--
-- Name: COLUMN org_name.org_name_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.org_name.org_name_id IS '기관 이름 일련번호';


--
-- Name: COLUMN org_name.org_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.org_name.org_id IS '기관 (FK)';


--
-- Name: COLUMN org_name.name_nm; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.org_name.name_nm IS '이름 (전체에서 유일 — 같은 이름이 두 기관을 가리키지 않게)';


--
-- Name: COLUMN org_name.name_type_cd; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.org_name.name_type_cd IS '이름 유형: 공식 / 줄임말 / 표기변형 / 옛이름 / 영문';


--
-- Name: COLUMN org_name.valid_from_dt; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.org_name.valid_from_dt IS '사용 시작일 (옛 이름일 때)';


--
-- Name: COLUMN org_name.valid_to_dt; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.org_name.valid_to_dt IS '사용 종료일';


--
-- Name: COLUMN org_name.is_search; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.org_name.is_search IS '검색어 정규화에 사용 여부';


--
-- Name: org_name_org_name_id_seq; Type: SEQUENCE; Schema: cmm; Owner: -
--

ALTER TABLE cmm.org_name ALTER COLUMN org_name_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cmm.org_name_org_name_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: organization; Type: TABLE; Schema: cmm; Owner: -
--

CREATE TABLE cmm.organization (
    org_id bigint NOT NULL,
    org_nm character varying(200) NOT NULL,
    org_type_cd character varying(20),
    parent_org_id bigint,
    successor_org_id bigint,
    biz_reg_no character varying(20),
    ndi_token character varying(200),
    region_nm character varying(50),
    link_method_cd character varying(20),
    homepage_url character varying(500),
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    created_by character varying(50),
    updated_at timestamp without time zone,
    updated_by character varying(50)
);


--
-- Name: TABLE organization; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON TABLE cmm.organization IS '기관 — 데이터 제공·관리 기관, 발행기관(의정원), 논문 소속 기관, 연구비 지원기관의 표준 기관';


--
-- Name: COLUMN organization.org_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.organization.org_id IS '기관 일련번호';


--
-- Name: COLUMN organization.org_nm; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.organization.org_nm IS '기관 표준명 (의정원 D-01-02 표준명)';


--
-- Name: COLUMN organization.org_type_cd; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.organization.org_type_cd IS '기관 유형 (공공기관 / 의료기관 / 학회·연구단 / 플랫폼 / 중개포털)';


--
-- Name: COLUMN organization.parent_org_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.organization.parent_org_id IS '상위 기관 (칠곡경북대병원 → 경북대병원, 동일인 판정의 기관 계열 C-10)';


--
-- Name: COLUMN organization.successor_org_id; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.organization.successor_org_id IS '승계 기관 (기관 개편: 통계청 → 국가데이터처)';


--
-- Name: COLUMN organization.biz_reg_no; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.organization.biz_reg_no IS '사업자등록번호 (카탈로그 dct:publisher)';


--
-- Name: COLUMN organization.ndi_token; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.organization.ndi_token IS '연계 인증키 (ndi:pltfrmAccessToken)';


--
-- Name: COLUMN organization.region_nm; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.organization.region_nm IS '지역 (v0.2 hdp.tb_org 흡수)';


--
-- Name: COLUMN organization.link_method_cd; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.organization.link_method_cd IS '연계 방식 (Agent / 파일 / API / 링크) — Agent 상세는 cmm.agent';


--
-- Name: COLUMN organization.homepage_url; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.organization.homepage_url IS '홈페이지';


--
-- Name: COLUMN organization.is_active; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.organization.is_active IS '사용 여부';


--
-- Name: COLUMN organization.created_at; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.organization.created_at IS '등록 일시';


--
-- Name: COLUMN organization.created_by; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.organization.created_by IS '등록자';


--
-- Name: COLUMN organization.updated_at; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.organization.updated_at IS '수정 일시';


--
-- Name: COLUMN organization.updated_by; Type: COMMENT; Schema: cmm; Owner: -
--

COMMENT ON COLUMN cmm.organization.updated_by IS '수정자';


--
-- Name: organization_org_id_seq; Type: SEQUENCE; Schema: cmm; Owner: -
--

ALTER TABLE cmm.organization ALTER COLUMN org_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME cmm.organization_org_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: attribute; Type: TABLE; Schema: meta; Owner: -
--

CREATE TABLE meta.attribute (
    attribute_id bigint NOT NULL,
    attr_cd character varying(60) NOT NULL,
    namespace_cd character varying(20) DEFAULT 'HDCAT_KR'::character varying NOT NULL,
    class_cd character varying(20) NOT NULL,
    rdf_property character varying(160) NOT NULL,
    en_nm character varying(100),
    label_ko character varying(160) NOT NULL,
    definition_txt text,
    meta_level_cd character varying(3) DEFAULT 'LV1'::character varying NOT NULL,
    value_type_cd character varying(10) NOT NULL,
    is_repeatable boolean DEFAULT false NOT NULL,
    code_set_id bigint,
    store_target_cd character varying(10) DEFAULT 'VALUE'::character varying NOT NULL,
    store_column_txt character varying(160),
    common_note_txt text,
    CONSTRAINT attribute_meta_level_cd_check CHECK (((meta_level_cd)::text = ANY ((ARRAY['LV1'::character varying, 'LV2'::character varying])::text[]))),
    CONSTRAINT attribute_namespace_cd_check CHECK (((namespace_cd)::text = ANY ((ARRAY['HDCAT_KR'::character varying, 'HDP_EXT'::character varying])::text[]))),
    CONSTRAINT attribute_store_target_cd_check CHECK (((store_target_cd)::text = ANY ((ARRAY['VALUE'::character varying, 'OFFERING'::character varying, 'DATASET'::character varying, 'VERSION'::character varying, 'CATALOG'::character varying, 'SYSTEM'::character varying])::text[]))),
    CONSTRAINT attribute_value_type_cd_check CHECK (((value_type_cd)::text = ANY ((ARRAY['TEXT'::character varying, 'NUM'::character varying, 'DATE'::character varying, 'PERIOD'::character varying, 'URI'::character varying, 'CODE'::character varying, 'ORG'::character varying, 'LINK'::character varying])::text[])))
);


--
-- Name: TABLE attribute; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON TABLE meta.attribute IS '속성 개념 — HealthDCAT-KR 항목과 포털 확장 항목. 표준 판이 바뀌어도 같은 개념은 같은 행 (판별 요구 수준은 profile_attribute)';


--
-- Name: COLUMN attribute.attribute_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.attribute.attribute_id IS '속성 일련번호';


--
-- Name: COLUMN attribute.attr_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.attribute.attr_cd IS '속성 코드 (DS_TITLE 등 — 319 판정표 · ERD v2와 같은 코드)';


--
-- Name: COLUMN attribute.namespace_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.attribute.namespace_cd IS '출처: HDCAT_KR(원문 항목) / HDP_EXT(포털 확장 — 의정원 정의서 등 원문에 없는 항목)';


--
-- Name: COLUMN attribute.class_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.attribute.class_cd IS '클래스 (카탈로그 / 데이터셋 / 데이터서비스 / 배포 / 카탈로그 레코드 / 데이터상품 / 포털확장)';


--
-- Name: COLUMN attribute.rdf_property; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.attribute.rdf_property IS 'RDF 속성명 (dct:title 등, 확장은 hdp:)';


--
-- Name: COLUMN attribute.en_nm; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.attribute.en_nm IS '영문 속성명 (원문)';


--
-- Name: COLUMN attribute.label_ko; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.attribute.label_ko IS '한글 라벨 (원문)';


--
-- Name: COLUMN attribute.definition_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.attribute.definition_txt IS '정의 (원문 설명)';


--
-- Name: COLUMN attribute.meta_level_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.attribute.meta_level_cd IS '수준: LV1 데이터셋 / LV2 항목';


--
-- Name: COLUMN attribute.value_type_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.attribute.value_type_cd IS '값 형태 → metadata_value의 어느 칸에 넣는지';


--
-- Name: COLUMN attribute.is_repeatable; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.attribute.is_repeatable IS '여러 값 허용';


--
-- Name: COLUMN attribute.code_set_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.attribute.code_set_id IS '선택지 코드 묶음 (CODE형, FK)';


--
-- Name: COLUMN attribute.store_target_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.attribute.store_target_cd IS '저장 위치: VALUE(metadata_value) / OFFERING · DATASET · VERSION · CATALOG(해당 테이블 컬럼) / SYSTEM(시스템 생성) — ERD v2 store_target 계승';


--
-- Name: COLUMN attribute.store_column_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.attribute.store_column_txt IS '컬럼 저장일 때 위치 (예: meta.offering.access_url)';


--
-- Name: COLUMN attribute.common_note_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.attribute.common_note_txt IS '속성 공통 비고 — 거의 모든 데이터셋에 같은 비고(예: "포털 발급", "NDI 가입 후 발급")는 여기 한 번. 값의 비고에는 데이터셋마다 다른 내용만 (11/17 #2)';


--
-- Name: attribute_attribute_id_seq; Type: SEQUENCE; Schema: meta; Owner: -
--

ALTER TABLE meta.attribute ALTER COLUMN attribute_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME meta.attribute_attribute_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: catalog; Type: TABLE; Schema: meta; Owner: -
--

CREATE TABLE meta.catalog (
    catalog_id bigint NOT NULL,
    catalog_cd character varying(40) NOT NULL,
    parent_catalog_id bigint,
    title character varying(300) NOT NULL,
    description_txt text,
    publisher_org_id bigint NOT NULL,
    channel_cd character varying(10),
    homepage_url character varying(500),
    license_txt character varying(300),
    language_cd character varying(10) DEFAULT 'ko'::character varying NOT NULL,
    spatial_txt character varying(100) DEFAULT '대한민국'::character varying,
    theme_code_set_id bigint,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone
);


--
-- Name: TABLE catalog; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON TABLE meta.catalog IS '카탈로그 (dcat:Catalog) — 최상위 = 중개포털(발행 의정원, 11/3 확정), 하위 = 창구별 목록(공공 직접 · 보빅 · K-CURE · 의데중 컨소시엄)';


--
-- Name: COLUMN catalog.catalog_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.catalog.catalog_id IS '카탈로그 일련번호';


--
-- Name: COLUMN catalog.catalog_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.catalog.catalog_cd IS '카탈로그 코드';


--
-- Name: COLUMN catalog.parent_catalog_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.catalog.parent_catalog_id IS '상위 카탈로그';


--
-- Name: COLUMN catalog.title; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.catalog.title IS '제목 (dct:title, 필수)';


--
-- Name: COLUMN catalog.description_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.catalog.description_txt IS '설명 (dct:description, 필수)';


--
-- Name: COLUMN catalog.publisher_org_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.catalog.publisher_org_id IS '발행기관 (dct:publisher, 필수)';


--
-- Name: COLUMN catalog.channel_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.catalog.channel_cd IS '창구 (공공직접 / 보빅 / K-CURE / 의데중)';


--
-- Name: COLUMN catalog.homepage_url; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.catalog.homepage_url IS '홈페이지 (foaf:homepage)';


--
-- Name: COLUMN catalog.license_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.catalog.license_txt IS '라이선스 (dct:license)';


--
-- Name: COLUMN catalog.language_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.catalog.language_cd IS '언어 (dct:language)';


--
-- Name: COLUMN catalog.spatial_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.catalog.spatial_txt IS '지리적 범위 (dct:spatial)';


--
-- Name: COLUMN catalog.theme_code_set_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.catalog.theme_code_set_id IS '분류체계 (dcat:themeTaxonomy)';


--
-- Name: COLUMN catalog.created_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.catalog.created_at IS '최초 발행일 (dct:issued)';


--
-- Name: COLUMN catalog.updated_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.catalog.updated_at IS '최근 수정일 (dct:modified)';


--
-- Name: catalog_catalog_id_seq; Type: SEQUENCE; Schema: meta; Owner: -
--

ALTER TABLE meta.catalog ALTER COLUMN catalog_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME meta.catalog_catalog_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: data_element; Type: TABLE; Schema: meta; Owner: -
--

CREATE TABLE meta.data_element (
    element_id bigint NOT NULL,
    table_id bigint NOT NULL,
    element_no integer,
    column_nm character varying(100) NOT NULL,
    column_ko_nm character varying(200),
    description_txt text,
    data_type_txt character varying(50),
    sample_value text,
    is_provided boolean,
    code_set_id bigint,
    code_link_cd character varying(10),
    std_code_value_id bigint,
    unit_txt character varying(40),
    null_ratio numeric(6,4),
    distinct_cnt bigint,
    min_value character varying(200),
    max_value character varying(200),
    top_values jsonb,
    profiled_at timestamp without time zone,
    CONSTRAINT data_element_code_link_cd_check CHECK (((code_link_cd)::text = ANY ((ARRAY['원문'::character varying, '이름매칭'::character varying, '수작업'::character varying])::text[])))
);


--
-- Name: TABLE data_element; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON TABLE meta.data_element IS '데이터 항목 (Lv2) — 항목정의서 1행. 코드형 항목은 코드 묶음(내부) 또는 외부 표준 체계와 연결. Agent가 보낸 항목 통계도 여기 (v0.2 hdp.tb_data_element 흡수)';


--
-- Name: COLUMN data_element.element_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.element_id IS '항목 일련번호';


--
-- Name: COLUMN data_element.table_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.table_id IS '테이블 (FK)';


--
-- Name: COLUMN data_element.element_no; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.element_no IS '순번';


--
-- Name: COLUMN data_element.column_nm; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.column_nm IS '컬럼명';


--
-- Name: COLUMN data_element.column_ko_nm; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.column_ko_nm IS '한글명';


--
-- Name: COLUMN data_element.description_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.description_txt IS '설명';


--
-- Name: COLUMN data_element.data_type_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.data_type_txt IS '데이터 형식';


--
-- Name: COLUMN data_element.sample_value; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.sample_value IS '예시 값';


--
-- Name: COLUMN data_element.is_provided; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.is_provided IS '제공 여부';


--
-- Name: COLUMN data_element.code_set_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.code_set_id IS '코드 그룹 (내부 코드표 또는 외부 표준 — KCD·LOINC …)';


--
-- Name: COLUMN data_element.code_link_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.code_link_cd IS '코드 연결 방법: 원문 / 이름매칭 / 수작업';


--
-- Name: COLUMN data_element.std_code_value_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.std_code_value_id IS '표준용어 (cmm.code_value, 컬럼명 패턴 자동 매칭)';


--
-- Name: COLUMN data_element.unit_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.unit_txt IS '단위';


--
-- Name: COLUMN data_element.null_ratio; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.null_ratio IS '빈 값 비율 (Agent 프로파일링)';


--
-- Name: COLUMN data_element.distinct_cnt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.distinct_cnt IS '고유값 수';


--
-- Name: COLUMN data_element.min_value; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.min_value IS '최솟값';


--
-- Name: COLUMN data_element.max_value; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.max_value IS '최댓값';


--
-- Name: COLUMN data_element.top_values; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.top_values IS '많이 나온 값 (상위 N, 개인정보 마스킹)';


--
-- Name: COLUMN data_element.profiled_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_element.profiled_at IS '프로파일링 일시';


--
-- Name: data_element_element_id_seq; Type: SEQUENCE; Schema: meta; Owner: -
--

ALTER TABLE meta.data_element ALTER COLUMN element_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME meta.data_element_element_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: data_table; Type: TABLE; Schema: meta; Owner: -
--

CREATE TABLE meta.data_table (
    table_id bigint NOT NULL,
    dataset_version_id bigint NOT NULL,
    offering_id bigint,
    table_no integer NOT NULL,
    table_nm character varying(200),
    table_ko_nm character varying(300) NOT NULL,
    detail_level_cd character varying(10) DEFAULT '목록'::character varying NOT NULL,
    is_combined boolean,
    is_solo boolean,
    start_yr integer,
    end_yr integer,
    min_dt date,
    max_dt date,
    patient_cnt bigint,
    row_cnt bigint,
    column_cnt integer,
    base_date_col character varying(100),
    description_txt text,
    source_doc_id bigint,
    CONSTRAINT data_table_detail_level_cd_check CHECK (((detail_level_cd)::text = ANY ((ARRAY['목록'::character varying, '항목정의서'::character varying])::text[])))
);


--
-- Name: TABLE data_table; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON TABLE meta.data_table IS '데이터 테이블 — 의정원 D-02 제공 테이블 목록(목록 수준)부터 Lv2 항목정의서(항목 수준)까지 한 표. 항목이 붙으면 detail_level=항목정의서';


--
-- Name: COLUMN data_table.table_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.table_id IS '테이블 일련번호';


--
-- Name: COLUMN data_table.dataset_version_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.dataset_version_id IS '데이터셋 버전 (FK)';


--
-- Name: COLUMN data_table.offering_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.offering_id IS '이 목록을 기술한 제공 (D-02는 의정원 리스트 ID 단위)';


--
-- Name: COLUMN data_table.table_no; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.table_no IS '순번';


--
-- Name: COLUMN data_table.table_nm; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.table_nm IS '테이블명 (영문, 없으면 NULL)';


--
-- Name: COLUMN data_table.table_ko_nm; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.table_ko_nm IS '테이블명 (국문)';


--
-- Name: COLUMN data_table.detail_level_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.detail_level_cd IS '수준: 목록(D-02) / 항목정의서(Lv2, data_element 있음)';


--
-- Name: COLUMN data_table.is_combined; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.is_combined IS '결합 제공';


--
-- Name: COLUMN data_table.is_solo; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.is_solo IS '단독 제공';


--
-- Name: COLUMN data_table.start_yr; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.start_yr IS '시작연도';


--
-- Name: COLUMN data_table.end_yr; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.end_yr IS '종료연도';


--
-- Name: COLUMN data_table.min_dt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.min_dt IS '데이터 최소 일자';


--
-- Name: COLUMN data_table.max_dt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.max_dt IS '데이터 최대 일자';


--
-- Name: COLUMN data_table.patient_cnt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.patient_cnt IS '환자 수';


--
-- Name: COLUMN data_table.row_cnt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.row_cnt IS '행 수 (데이터셋 전체 행 = 합계)';


--
-- Name: COLUMN data_table.column_cnt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.column_cnt IS '컬럼 수';


--
-- Name: COLUMN data_table.base_date_col; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.base_date_col IS '기준일자 컬럼';


--
-- Name: COLUMN data_table.description_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.description_txt IS '설명 (D-02 비고)';


--
-- Name: COLUMN data_table.source_doc_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.data_table.source_doc_id IS '근거 문서';


--
-- Name: data_table_table_id_seq; Type: SEQUENCE; Schema: meta; Owner: -
--

ALTER TABLE meta.data_table ALTER COLUMN table_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME meta.data_table_table_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: dataset; Type: TABLE; Schema: meta; Owner: -
--

CREATE TABLE meta.dataset (
    dataset_id bigint NOT NULL,
    dataset_cd character varying(40) NOT NULL,
    parent_dataset_id bigint,
    dataset_kind_cd character varying(10) DEFAULT '단일'::character varying NOT NULL,
    category_cd character varying(10) NOT NULL,
    dataset_type_cd character varying(20),
    lifecycle_cd character varying(10) DEFAULT '운영'::character varying NOT NULL,
    current_version_id bigint,
    lv3_source_ref character varying(100),
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    created_by character varying(50),
    CONSTRAINT dataset_category_cd_check CHECK (((category_cd)::text = ANY ((ARRAY['공공'::character varying, '임상'::character varying, 'R&D'::character varying])::text[]))),
    CONSTRAINT dataset_dataset_kind_cd_check CHECK (((dataset_kind_cd)::text = ANY ((ARRAY['단일'::character varying, '시리즈'::character varying, '컬렉션'::character varying, '연도판'::character varying, '구성'::character varying])::text[]))),
    CONSTRAINT dataset_lifecycle_cd_check CHECK (((lifecycle_cd)::text = ANY ((ARRAY['운영'::character varying, '비공개'::character varying, '폐기'::character varying])::text[])))
);


--
-- Name: TABLE dataset; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON TABLE meta.dataset IS '데이터셋 (dcat:Dataset, 데이터 실체) — 창구와 무관한 데이터 그 자체. 같은 데이터가 여러 창구에 있어도 1행. 묶음은 상위 데이터셋으로 계층화';


--
-- Name: COLUMN dataset.dataset_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset.dataset_id IS '데이터셋 일련번호';


--
-- Name: COLUMN dataset.dataset_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset.dataset_cd IS '데이터셋 코드 (dct:identifier, 포털 발급 — 대표 제공의 의정원 리스트 ID를 그대로 씀)';


--
-- Name: COLUMN dataset.parent_dataset_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset.parent_dataset_id IS '상위 데이터셋 (시리즈·컬렉션)';


--
-- Name: COLUMN dataset.dataset_kind_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset.dataset_kind_cd IS '종류: 단일 / 시리즈(연도판 묶음) / 컬렉션(구성 묶음) / 연도판 / 구성';


--
-- Name: COLUMN dataset.category_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset.category_cd IS '구분: 공공 / 임상 / R&D (정의서 C-03 · 11/3 R&D 추가 방향)';


--
-- Name: COLUMN dataset.dataset_type_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset.dataset_type_cd IS '세부 유형 (임상 라이브러리 / Baseline DB / 암등록 / 공공 표본 / 레지스트리 …)';


--
-- Name: COLUMN dataset.lifecycle_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset.lifecycle_cd IS '상태: 운영 / 비공개 / 폐기';


--
-- Name: COLUMN dataset.current_version_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset.current_version_id IS '현재 적용 버전';


--
-- Name: COLUMN dataset.lv3_source_ref; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset.lv3_source_ref IS 'Lv3 원천 연결 (예: agent:PNU:omop_cdm)';


--
-- Name: COLUMN dataset.created_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset.created_at IS '최초 발행일 (카탈로그 레코드 dct:issued)';


--
-- Name: COLUMN dataset.created_by; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset.created_by IS '등록자';


--
-- Name: dataset_dataset_id_seq; Type: SEQUENCE; Schema: meta; Owner: -
--

ALTER TABLE meta.dataset ALTER COLUMN dataset_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME meta.dataset_dataset_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: dataset_match; Type: TABLE; Schema: meta; Owner: -
--

CREATE TABLE meta.dataset_match (
    match_id bigint NOT NULL,
    offering_id bigint NOT NULL,
    target_dataset_id bigint NOT NULL,
    match_type_cd character varying(10) NOT NULL,
    status_cd character varying(4) DEFAULT '후보'::character varying NOT NULL,
    basis_txt text,
    decided_by character varying(50),
    decided_at timestamp without time zone,
    CONSTRAINT dataset_match_match_type_cd_check CHECK (((match_type_cd)::text = ANY ((ARRAY['같은데이터'::character varying, '구성'::character varying])::text[]))),
    CONSTRAINT dataset_match_status_cd_check CHECK (((status_cd)::text = ANY ((ARRAY['후보'::character varying, '확정'::character varying, '기각'::character varying])::text[])))
);


--
-- Name: TABLE dataset_match; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON TABLE meta.dataset_match IS '데이터셋 판정 대기열 — ''이 제공이 저 데이터셋과 같은 데이터인가'' 후보와 판정 기록. 확정되면 offering.dataset_id를 옮겨 구조에 반영';


--
-- Name: COLUMN dataset_match.match_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_match.match_id IS '판정 일련번호';


--
-- Name: COLUMN dataset_match.offering_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_match.offering_id IS '제공 (FK)';


--
-- Name: COLUMN dataset_match.target_dataset_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_match.target_dataset_id IS '같다고 볼 후보 데이터셋 (FK)';


--
-- Name: COLUMN dataset_match.match_type_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_match.match_type_cd IS '유형: 같은데이터 / 구성(하위 데이터)';


--
-- Name: COLUMN dataset_match.status_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_match.status_cd IS '상태: 후보 / 확정 / 기각';


--
-- Name: COLUMN dataset_match.basis_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_match.basis_txt IS '판단 근거';


--
-- Name: COLUMN dataset_match.decided_by; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_match.decided_by IS '판정자';


--
-- Name: COLUMN dataset_match.decided_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_match.decided_at IS '판정 일시';


--
-- Name: dataset_match_match_id_seq; Type: SEQUENCE; Schema: meta; Owner: -
--

ALTER TABLE meta.dataset_match ALTER COLUMN match_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME meta.dataset_match_match_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: dataset_version; Type: TABLE; Schema: meta; Owner: -
--

CREATE TABLE meta.dataset_version (
    dataset_version_id bigint NOT NULL,
    dataset_id bigint NOT NULL,
    version_no integer NOT NULL,
    profile_id bigint NOT NULL,
    batch_id bigint,
    provider_org_id bigint NOT NULL,
    status_cd character varying(4) NOT NULL,
    reject_reason_txt character varying(500),
    sensitive_check jsonb,
    valid_from_at timestamp without time zone,
    valid_to_at timestamp without time zone,
    change_txt text,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    created_by character varying(50),
    updated_at timestamp without time zone,
    updated_by character varying(50),
    CONSTRAINT dataset_version_status_cd_check CHECK (((status_cd)::text = ANY ((ARRAY['작성'::character varying, '검증'::character varying, '승인'::character varying, '반려'::character varying, '적용'::character varying, '종료'::character varying])::text[])))
);


--
-- Name: TABLE dataset_version; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON TABLE meta.dataset_version IS '데이터셋 버전 — 그 시점 메타데이터 한 벌의 관리 정보(상태·유효기간·검사). 내용은 전부 metadata_value. 신청은 버전 번호로 기록(신청 시점 기준)';


--
-- Name: COLUMN dataset_version.dataset_version_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_version.dataset_version_id IS '버전 일련번호';


--
-- Name: COLUMN dataset_version.dataset_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_version.dataset_id IS '데이터셋 (FK)';


--
-- Name: COLUMN dataset_version.version_no; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_version.version_no IS '버전 번호 (1부터)';


--
-- Name: COLUMN dataset_version.profile_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_version.profile_id IS '준수 표준 판 (dct:conformsTo)';


--
-- Name: COLUMN dataset_version.batch_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_version.batch_id IS '적재 묶음';


--
-- Name: COLUMN dataset_version.provider_org_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_version.provider_org_id IS '그 버전 당시 데이터 관리기관 (ERD v2 교훈: 기관 개편 대비 버전에 둠)';


--
-- Name: COLUMN dataset_version.status_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_version.status_cd IS '상태 (adms:status): 작성 → 검증 → 승인/반려 → 적용 → 종료';


--
-- Name: COLUMN dataset_version.reject_reason_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_version.reject_reason_txt IS '반려 사유';


--
-- Name: COLUMN dataset_version.sensitive_check; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_version.sensitive_check IS '민감정보 검사 결과 (등록·수정 시점, 11/4 즉시 알림)';


--
-- Name: COLUMN dataset_version.valid_from_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_version.valid_from_at IS '적용 시작';


--
-- Name: COLUMN dataset_version.valid_to_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_version.valid_to_at IS '적용 끝 (다음 버전 적용 시)';


--
-- Name: COLUMN dataset_version.change_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_version.change_txt IS '변경 내용';


--
-- Name: COLUMN dataset_version.created_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_version.created_at IS '등록 일시';


--
-- Name: COLUMN dataset_version.created_by; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_version.created_by IS '등록자';


--
-- Name: COLUMN dataset_version.updated_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_version.updated_at IS '최근 수정일 (카탈로그 레코드 dct:modified)';


--
-- Name: COLUMN dataset_version.updated_by; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.dataset_version.updated_by IS '수정자';


--
-- Name: dataset_version_dataset_version_id_seq; Type: SEQUENCE; Schema: meta; Owner: -
--

ALTER TABLE meta.dataset_version ALTER COLUMN dataset_version_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME meta.dataset_version_dataset_version_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: feedback; Type: TABLE; Schema: meta; Owner: -
--

CREATE TABLE meta.feedback (
    feedback_id bigint NOT NULL,
    offering_id bigint,
    scope_txt character varying(200) NOT NULL,
    content_txt text NOT NULL,
    status_cd character varying(4) DEFAULT '접수'::character varying NOT NULL,
    handled_txt text,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    handled_at timestamp without time zone,
    handled_by character varying(50),
    CONSTRAINT feedback_status_cd_check CHECK (((status_cd)::text = ANY ((ARRAY['접수'::character varying, '검토'::character varying, '반영'::character varying, '반려'::character varying])::text[])))
);


--
-- Name: TABLE feedback; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON TABLE meta.feedback IS '수정 요청 (U-02) — 화면에서 남긴 ''틀렸어요'' 메모. 고치는 대상이 메타데이터라 meta로 옮김. 반영하면 cmm.audit_log.feedback_id로 연결';


--
-- Name: COLUMN feedback.feedback_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.feedback.feedback_id IS '일련번호';


--
-- Name: COLUMN feedback.offering_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.feedback.offering_id IS '제공 (FK)';


--
-- Name: COLUMN feedback.scope_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.feedback.scope_txt IS '요청 위치';


--
-- Name: COLUMN feedback.content_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.feedback.content_txt IS '내용';


--
-- Name: COLUMN feedback.status_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.feedback.status_cd IS '상태: 접수 / 검토 / 반영 / 반려';


--
-- Name: COLUMN feedback.handled_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.feedback.handled_txt IS '처리 내용';


--
-- Name: COLUMN feedback.created_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.feedback.created_at IS '요청 일시';


--
-- Name: COLUMN feedback.handled_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.feedback.handled_at IS '처리 일시';


--
-- Name: COLUMN feedback.handled_by; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.feedback.handled_by IS '처리자';


--
-- Name: feedback_feedback_id_seq; Type: SEQUENCE; Schema: meta; Owner: -
--

ALTER TABLE meta.feedback ALTER COLUMN feedback_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME meta.feedback_feedback_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: guide; Type: TABLE; Schema: meta; Owner: -
--

CREATE TABLE meta.guide (
    guide_cd character varying(10) NOT NULL,
    seq_txt character varying(20),
    category_nm character varying(40),
    org_id bigint,
    program_nm character varying(200),
    title character varying(300) NOT NULL,
    difficulty_cd character varying(40),
    intro_txt text,
    scope_txt text,
    format_txt text,
    access_txt text,
    linkage_txt text,
    structure_txt text,
    studies_txt text,
    memo_txt text,
    old_titles text[],
    updated_at timestamp without time zone
);


--
-- Name: TABLE guide; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON TABLE meta.guide IS '자료집 (상세 안내 문서, 의정원 D-03) — 사람이 쓴 설명 문서. 여러 제공(offering)이 한 자료집을 공유';


--
-- Name: COLUMN guide.guide_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.guide_cd IS '자료집ID (G01~, 재사용 금지)';


--
-- Name: COLUMN guide.seq_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.seq_txt IS '목차 번호';


--
-- Name: COLUMN guide.category_nm; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.category_nm IS '분류';


--
-- Name: COLUMN guide.org_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.org_id IS '기관 (FK)';


--
-- Name: COLUMN guide.program_nm; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.program_nm IS '상위 사업';


--
-- Name: COLUMN guide.title; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.title IS '제목';


--
-- Name: COLUMN guide.difficulty_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.difficulty_cd IS '구득 난이도';


--
-- Name: COLUMN guide.intro_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.intro_txt IS '개요';


--
-- Name: COLUMN guide.scope_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.scope_txt IS '데이터 범위 및 최신성';


--
-- Name: COLUMN guide.format_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.format_txt IS '데이터 형태 및 분석 환경';


--
-- Name: COLUMN guide.access_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.access_txt IS '데이터 획득';


--
-- Name: COLUMN guide.linkage_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.linkage_txt IS '데이터 결합';


--
-- Name: COLUMN guide.structure_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.structure_txt IS '구성(변수)';


--
-- Name: COLUMN guide.studies_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.studies_txt IS '관련 연구';


--
-- Name: COLUMN guide.memo_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.memo_txt IS '메모 (내부용)';


--
-- Name: COLUMN guide.old_titles; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.old_titles IS '옛 제목';


--
-- Name: COLUMN guide.updated_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.guide.updated_at IS '수정 일시';


--
-- Name: load_batch; Type: TABLE; Schema: meta; Owner: -
--

CREATE TABLE meta.load_batch (
    batch_id bigint NOT NULL,
    batch_nm character varying(200) NOT NULL,
    upload_type_cd character varying(10) NOT NULL,
    source_type_cd character varying(10),
    source_row_cnt integer,
    loaded_cnt integer,
    held_cnt integer,
    status_cd character varying(10) NOT NULL,
    applied_at timestamp without time zone,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    created_by character varying(50),
    CONSTRAINT load_batch_source_type_cd_check CHECK (((source_type_cd)::text = ANY ((ARRAY['목록'::character varying, '보고서'::character varying, '항목정의서'::character varying, '수기'::character varying, 'Agent'::character varying])::text[]))),
    CONSTRAINT load_batch_status_cd_check CHECK (((status_cd)::text = ANY ((ARRAY['업로드'::character varying, '검증'::character varying, '승인'::character varying, '적용'::character varying, '반려'::character varying])::text[]))),
    CONSTRAINT load_batch_upload_type_cd_check CHECK (((upload_type_cd)::text = ANY ((ARRAY['초기적재'::character varying, '갱신'::character varying, '수정요청'::character varying, '신규접수'::character varying, 'Agent'::character varying])::text[])))
);


--
-- Name: TABLE load_batch; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON TABLE meta.load_batch IS '적재 묶음 — 한 번에 올린 자료 = 작업 1회. 건수 대조(원본 = 적재 + 보류) 기록';


--
-- Name: COLUMN load_batch.batch_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.load_batch.batch_id IS '적재 일련번호';


--
-- Name: COLUMN load_batch.batch_nm; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.load_batch.batch_nm IS '적재 이름';


--
-- Name: COLUMN load_batch.upload_type_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.load_batch.upload_type_cd IS '유형: 초기적재 / 갱신 / 수정요청 / 신규접수 / Agent';


--
-- Name: COLUMN load_batch.source_type_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.load_batch.source_type_cd IS '원천 형태: 목록 / 보고서 / 항목정의서 / 수기 / Agent';


--
-- Name: COLUMN load_batch.source_row_cnt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.load_batch.source_row_cnt IS '원본 행 수';


--
-- Name: COLUMN load_batch.loaded_cnt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.load_batch.loaded_cnt IS '적재 행 수';


--
-- Name: COLUMN load_batch.held_cnt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.load_batch.held_cnt IS '보류 행 수';


--
-- Name: COLUMN load_batch.status_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.load_batch.status_cd IS '상태: 업로드 / 검증 / 승인 / 적용 / 반려';


--
-- Name: COLUMN load_batch.applied_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.load_batch.applied_at IS '서비스 반영 일시';


--
-- Name: COLUMN load_batch.created_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.load_batch.created_at IS '등록 일시';


--
-- Name: COLUMN load_batch.created_by; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.load_batch.created_by IS '등록자';


--
-- Name: load_batch_batch_id_seq; Type: SEQUENCE; Schema: meta; Owner: -
--

ALTER TABLE meta.load_batch ALTER COLUMN batch_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME meta.load_batch_batch_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: metadata_value; Type: TABLE; Schema: meta; Owner: -
--

CREATE TABLE meta.metadata_value (
    value_id bigint NOT NULL,
    dataset_version_id bigint NOT NULL,
    attribute_id bigint NOT NULL,
    offering_id bigint,
    value_no integer DEFAULT 1 NOT NULL,
    lang_cd character varying(5) DEFAULT 'ko'::character varying NOT NULL,
    value_txt text,
    value_num numeric,
    value_dt date,
    value_end_dt date,
    value_uri character varying(1000),
    code_value_id bigint,
    org_id bigint,
    raw_value text,
    origin_cd character varying(4),
    fill_status_cd character varying(6) DEFAULT '확보'::character varying NOT NULL,
    is_preferred boolean DEFAULT true NOT NULL,
    review_cd character varying(4) DEFAULT '미검토'::character varying NOT NULL,
    note_txt text,
    evidence_doc_id bigint,
    evidence_loc_txt character varying(500),
    evidence_quote_txt text,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    created_by character varying(50),
    CONSTRAINT metadata_value_fill_status_cd_check CHECK (((fill_status_cd)::text = ANY ((ARRAY['확보'::character varying, '유추 가능'::character varying, '룰 정의'::character varying, '원본 필요'::character varying, '시스템 부여'::character varying, '해당 없음'::character varying])::text[]))),
    CONSTRAINT metadata_value_origin_cd_check CHECK (((origin_cd)::text = ANY ((ARRAY['원문'::character varying, '가공'::character varying, '제안'::character varying, '시스템'::character varying])::text[]))),
    CONSTRAINT metadata_value_review_cd_check CHECK (((review_cd)::text = ANY ((ARRAY['미검토'::character varying, '확인'::character varying, '수정'::character varying, '반려'::character varying])::text[])))
);


--
-- Name: TABLE metadata_value; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON TABLE meta.metadata_value IS '메타데이터 값 — 값 1개 = 1행 (모든 메타데이터 값의 유일한 원천). 값이 없어도 충족 상태 행을 둘 수 있음';


--
-- Name: COLUMN metadata_value.value_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.value_id IS '값 일련번호';


--
-- Name: COLUMN metadata_value.dataset_version_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.dataset_version_id IS '데이터셋 버전 (FK)';


--
-- Name: COLUMN metadata_value.attribute_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.attribute_id IS '속성 (FK)';


--
-- Name: COLUMN metadata_value.offering_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.offering_id IS '이 값을 기술한 제공(창구) — 창구 문서의 값이면 채움, 데이터 공통 값이면 NULL (배포 클래스 속성도 여기)';


--
-- Name: COLUMN metadata_value.value_no; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.value_no IS '값 순서 (반복 속성)';


--
-- Name: COLUMN metadata_value.lang_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.lang_cd IS '언어 (ko / en)';


--
-- Name: COLUMN metadata_value.value_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.value_txt IS '값 — 글';


--
-- Name: COLUMN metadata_value.value_num; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.value_num IS '값 — 숫자';


--
-- Name: COLUMN metadata_value.value_dt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.value_dt IS '값 — 날짜(기간 시작)';


--
-- Name: COLUMN metadata_value.value_end_dt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.value_end_dt IS '값 — 기간 끝';


--
-- Name: COLUMN metadata_value.value_uri; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.value_uri IS '값 — URI';


--
-- Name: COLUMN metadata_value.code_value_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.code_value_id IS '값 — 코드 (FK)';


--
-- Name: COLUMN metadata_value.org_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.org_id IS '값 — 기관 (FK)';


--
-- Name: COLUMN metadata_value.raw_value; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.raw_value IS '원문 그대로 (정리 전, ''약 367,000명'' 등)';


--
-- Name: COLUMN metadata_value.origin_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.origin_cd IS '값 출처: 원문 / 가공(규칙 변환) / 제안(AI·유추, 검증 필요) / 시스템';


--
-- Name: COLUMN metadata_value.fill_status_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.fill_status_cd IS '충족 상태 (319 판정 체계 — 원천 자료로 채울 수 있는 정도): 확보 / 유추 가능 / 룰 정의 / 원본 필요 / 시스템 부여 / 해당 없음. 값 칸이 비어 있으면 ''판정만 있고 아직 입력 안 됨''';


--
-- Name: COLUMN metadata_value.is_preferred; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.is_preferred IS '대표값 여부 (같은 속성에 창구별 값이 여러 개일 때 화면 기본값)';


--
-- Name: COLUMN metadata_value.review_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.review_cd IS '검토 상태: 미검토 / 확인 / 수정 / 반려';


--
-- Name: COLUMN metadata_value.note_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.note_txt IS '비고 — 이 데이터셋에만 해당하는 내용 (수집 양식 ''비고'' 칸). 모든 데이터셋에 같은 비고는 meta.attribute.common_note_txt';


--
-- Name: COLUMN metadata_value.evidence_doc_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.evidence_doc_id IS '근거 문서 (FK meta.source_doc) — v0.2 value_evidence 흡수 (11/17 #1)';


--
-- Name: COLUMN metadata_value.evidence_loc_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.evidence_loc_txt IS '근거 위치 — 문서 안 위치 (예: p.15 요약표 수집기간 열, 데이터셋 시트 128행)';


--
-- Name: COLUMN metadata_value.evidence_quote_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.evidence_quote_txt IS '근거 구절 — 원문 그대로';


--
-- Name: COLUMN metadata_value.created_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.created_at IS '등록 일시';


--
-- Name: COLUMN metadata_value.created_by; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.metadata_value.created_by IS '등록자';


--
-- Name: metadata_value_value_id_seq; Type: SEQUENCE; Schema: meta; Owner: -
--

ALTER TABLE meta.metadata_value ALTER COLUMN value_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME meta.metadata_value_value_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: offering; Type: TABLE; Schema: meta; Owner: -
--

CREATE TABLE meta.offering (
    offering_id bigint NOT NULL,
    offering_cd character varying(40) NOT NULL,
    dataset_id bigint NOT NULL,
    catalog_id bigint NOT NULL,
    provider_type_cd character varying(4) NOT NULL,
    access_type_cd character varying(10) DEFAULT 'LINK'::character varying NOT NULL,
    access_url character varying(1000),
    apply_channel_nm character varying(200),
    apply_txt text,
    difficulty_cd character varying(40),
    irb_txt character varying(200),
    cost_txt character varying(200),
    restriction_txt text,
    guide_cd character varying(10),
    status_cd character varying(4) DEFAULT '게시'::character varying NOT NULL,
    hold_reason_txt text,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    created_by character varying(50),
    updated_at timestamp without time zone,
    updated_by character varying(50),
    CONSTRAINT offering_access_type_cd_check CHECK (((access_type_cd)::text = ANY ((ARRAY['PORTAL'::character varying, 'LINK'::character varying])::text[]))),
    CONSTRAINT offering_provider_type_cd_check CHECK (((provider_type_cd)::text = ANY ((ARRAY['결합'::character varying, '단독'::character varying, '공통'::character varying])::text[]))),
    CONSTRAINT offering_status_cd_check CHECK (((status_cd)::text = ANY ((ARRAY['게시'::character varying, '보류'::character varying, '종료'::character varying])::text[])))
);


--
-- Name: TABLE offering; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON TABLE meta.offering IS '제공 (창구별 제공 = 의정원 리스트 1행, dcat:Distribution 역할) — 어느 창구에서 어떤 유형으로, 어떻게 신청하는지. 검색 결과 카드 1장의 단위';


--
-- Name: COLUMN offering.offering_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.offering_id IS '제공 일련번호';


--
-- Name: COLUMN offering.offering_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.offering_cd IS '제공 코드 = 의정원 데이터셋ID (CD003, DS-026, k-62, 4-18 …)';


--
-- Name: COLUMN offering.dataset_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.dataset_id IS '데이터셋 (FK) — 같은 데이터면 여러 제공이 한 데이터셋을 가리킴';


--
-- Name: COLUMN offering.catalog_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.catalog_id IS '창구 카탈로그 (FK) — 창구(공공직접 / 보빅 / K-CURE / 의데중)는 카탈로그의 channel_cd (11/17 #6, 제공에 따로 두지 않음)';


--
-- Name: COLUMN offering.provider_type_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.provider_type_cd IS '제공유형: 결합 / 단독 / 공통 (D-01-04)';


--
-- Name: COLUMN offering.access_type_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.access_type_cd IS '신청 방식: PORTAL(포털 신청) / LINK(창구로 연결) — 10/23·11/4';


--
-- Name: COLUMN offering.access_url; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.access_url IS '접근 URL (dcat:accessURL, 신청절차 ''경로:'')';


--
-- Name: COLUMN offering.apply_channel_nm; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.apply_channel_nm IS '신청 창구 이름';


--
-- Name: COLUMN offering.apply_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.apply_txt IS '신청절차 원문 (D-01-18)';


--
-- Name: COLUMN offering.difficulty_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.difficulty_cd IS '구득 난이도';


--
-- Name: COLUMN offering.irb_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.irb_txt IS 'IRB';


--
-- Name: COLUMN offering.cost_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.cost_txt IS '비용';


--
-- Name: COLUMN offering.restriction_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.restriction_txt IS '제한 정보';


--
-- Name: COLUMN offering.guide_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.guide_cd IS '자료집ID (D-01-20, FK)';


--
-- Name: COLUMN offering.status_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.status_cd IS '게시 상태: 게시 / 보류 / 종료 (11/12 우선 게시 후 보정)';


--
-- Name: COLUMN offering.hold_reason_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.hold_reason_txt IS '보류 사유';


--
-- Name: COLUMN offering.created_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.created_at IS '등록 일시';


--
-- Name: COLUMN offering.created_by; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.created_by IS '등록자';


--
-- Name: COLUMN offering.updated_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.updated_at IS '수정 일시';


--
-- Name: COLUMN offering.updated_by; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.offering.updated_by IS '수정자';


--
-- Name: offering_offering_id_seq; Type: SEQUENCE; Schema: meta; Owner: -
--

ALTER TABLE meta.offering ALTER COLUMN offering_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME meta.offering_offering_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: profile; Type: TABLE; Schema: meta; Owner: -
--

CREATE TABLE meta.profile (
    profile_id bigint NOT NULL,
    profile_nm character varying(100) NOT NULL,
    version_txt character varying(40) NOT NULL,
    released_dt date,
    status_cd character varying(10) NOT NULL,
    change_txt text,
    owner_org_id bigint,
    source_url character varying(500),
    CONSTRAINT profile_status_cd_check CHECK (((status_cd)::text = ANY ((ARRAY['작성중'::character varying, '적용'::character varying, '종료'::character varying])::text[])))
);


--
-- Name: TABLE profile; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON TABLE meta.profile IS '메타데이터 표준 판 — HealthDCAT-KR 개정 1판 = 1행 (dct:conformsTo). v0.2 profile + profile_version 통합 (표준이 사실상 하나라 두 표로 나눌 이유가 없음)';


--
-- Name: COLUMN profile.profile_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.profile.profile_id IS '표준 판 일련번호';


--
-- Name: COLUMN profile.profile_nm; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.profile.profile_nm IS '표준 이름 (HealthDCAT-KR)';


--
-- Name: COLUMN profile.version_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.profile.version_txt IS '판 (원문에 판 표기 없으면 발행일, 예: 2026-07-30)';


--
-- Name: COLUMN profile.released_dt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.profile.released_dt IS '발행일';


--
-- Name: COLUMN profile.status_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.profile.status_cd IS '상태: 작성중 / 적용 / 종료';


--
-- Name: COLUMN profile.change_txt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.profile.change_txt IS '변경 내용';


--
-- Name: COLUMN profile.owner_org_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.profile.owner_org_id IS '관리 기관 (FK, 의정원)';


--
-- Name: COLUMN profile.source_url; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.profile.source_url IS '원문 위치';


--
-- Name: profile_attribute; Type: TABLE; Schema: meta; Owner: -
--

CREATE TABLE meta.profile_attribute (
    profile_id bigint NOT NULL,
    attribute_id bigint NOT NULL,
    requirement_cd character varying(4) NOT NULL,
    display_no integer,
    is_active boolean DEFAULT true NOT NULL,
    CONSTRAINT profile_attribute_requirement_cd_check CHECK (((requirement_cd)::text = ANY ((ARRAY['필수'::character varying, '권장'::character varying, '선택'::character varying])::text[])))
);


--
-- Name: TABLE profile_attribute; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON TABLE meta.profile_attribute IS '표준 판별 속성 구성 — 그 판에 어떤 속성이 몇 번째로, 어떤 요구 수준으로 있는지 (개정 시 이 표만 바뀜)';


--
-- Name: COLUMN profile_attribute.profile_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.profile_attribute.profile_id IS '표준 판 (FK)';


--
-- Name: COLUMN profile_attribute.attribute_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.profile_attribute.attribute_id IS '속성 (FK)';


--
-- Name: COLUMN profile_attribute.requirement_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.profile_attribute.requirement_cd IS '요구 수준 (중개포털 기준): 필수 / 권장 / 선택';


--
-- Name: COLUMN profile_attribute.display_no; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.profile_attribute.display_no IS '표시 순서 (원문 순서)';


--
-- Name: COLUMN profile_attribute.is_active; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.profile_attribute.is_active IS '이 판에서 사용';


--
-- Name: profile_profile_id_seq; Type: SEQUENCE; Schema: meta; Owner: -
--

ALTER TABLE meta.profile ALTER COLUMN profile_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME meta.profile_profile_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: quality_result; Type: TABLE; Schema: meta; Owner: -
--

CREATE TABLE meta.quality_result (
    quality_id bigint NOT NULL,
    dataset_version_id bigint NOT NULL,
    table_id bigint,
    element_id bigint,
    rule_cd character varying(40) NOT NULL,
    checked_cnt bigint,
    error_cnt bigint,
    error_ratio numeric(7,4),
    run_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: TABLE quality_result; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON TABLE meta.quality_result IS '데이터 품질 진단 결과 — 데이터셋 버전(필요하면 테이블·항목) × 규칙 1행. Agent가 보낸 진단 결과 (v0.2 tb_dq_result)';


--
-- Name: COLUMN quality_result.quality_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.quality_result.quality_id IS '일련번호';


--
-- Name: COLUMN quality_result.dataset_version_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.quality_result.dataset_version_id IS '데이터셋 버전 (FK)';


--
-- Name: COLUMN quality_result.table_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.quality_result.table_id IS '테이블 (FK)';


--
-- Name: COLUMN quality_result.element_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.quality_result.element_id IS '항목 (FK)';


--
-- Name: COLUMN quality_result.rule_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.quality_result.rule_cd IS '진단 규칙 — 코드 그룹 QUALITY_RULE의 코드 (규칙 이름·유형은 코드 쪽에, 11/17 #7)';


--
-- Name: COLUMN quality_result.checked_cnt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.quality_result.checked_cnt IS '검사 건수';


--
-- Name: COLUMN quality_result.error_cnt; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.quality_result.error_cnt IS '오류 건수';


--
-- Name: COLUMN quality_result.error_ratio; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.quality_result.error_ratio IS '오류율';


--
-- Name: COLUMN quality_result.run_at; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.quality_result.run_at IS '진단 일시';


--
-- Name: quality_result_quality_id_seq; Type: SEQUENCE; Schema: meta; Owner: -
--

ALTER TABLE meta.quality_result ALTER COLUMN quality_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME meta.quality_result_quality_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: source_doc; Type: TABLE; Schema: meta; Owner: -
--

CREATE TABLE meta.source_doc (
    source_doc_id bigint NOT NULL,
    batch_id bigint,
    org_id bigint,
    file_nm character varying(500) NOT NULL,
    file_path character varying(1000),
    file_checksum character varying(64),
    doc_format_cd character varying(10),
    doc_kind_cd character varying(20),
    doc_yr integer,
    use_cd character varying(10),
    CONSTRAINT source_doc_use_cd_check CHECK (((use_cd)::text = ANY ((ARRAY['주원천'::character varying, '보조'::character varying, '중복본'::character varying, '미사용'::character varying])::text[])))
);


--
-- Name: TABLE source_doc; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON TABLE meta.source_doc IS '원천 문서 — 값의 근거 파일 (의정원 리스트, K-CURE 사업종료보고서, 보빅 ONE윈도우 양식, 의데중 카탈로그 PDF …)';


--
-- Name: COLUMN source_doc.source_doc_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.source_doc.source_doc_id IS '원천 문서 일련번호';


--
-- Name: COLUMN source_doc.batch_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.source_doc.batch_id IS '적재 묶음 (FK)';


--
-- Name: COLUMN source_doc.org_id; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.source_doc.org_id IS '작성 기관 (FK)';


--
-- Name: COLUMN source_doc.file_nm; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.source_doc.file_nm IS '파일명 (그대로)';


--
-- Name: COLUMN source_doc.file_path; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.source_doc.file_path IS '보관 경로';


--
-- Name: COLUMN source_doc.file_checksum; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.source_doc.file_checksum IS '파일 체크섬 (SHA-256)';


--
-- Name: COLUMN source_doc.doc_format_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.source_doc.doc_format_cd IS '원천 포맷 ID (319 정리 KF-1 등)';


--
-- Name: COLUMN source_doc.doc_kind_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.source_doc.doc_kind_cd IS '문서 종류 (목록 / 사업종료보고서 / 카탈로그 / 연계양식 / 항목정의서)';


--
-- Name: COLUMN source_doc.doc_yr; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.source_doc.doc_yr IS '문서 연도';


--
-- Name: COLUMN source_doc.use_cd; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON COLUMN meta.source_doc.use_cd IS '활용 구분: 주원천 / 보조 / 중복본 / 미사용';


--
-- Name: source_doc_source_doc_id_seq; Type: SEQUENCE; Schema: meta; Owner: -
--

ALTER TABLE meta.source_doc ALTER COLUMN source_doc_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME meta.source_doc_source_doc_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: v_count; Type: VIEW; Schema: meta; Owner: -
--

CREATE VIEW meta.v_count AS
 SELECT ( SELECT count(*) AS count
           FROM meta.offering
          WHERE ((offering.status_cd)::text = '게시'::text)) AS offering_cnt,
    ( SELECT count(*) AS count
           FROM meta.dataset d
          WHERE (((d.lifecycle_cd)::text = '운영'::text) AND ((d.dataset_kind_cd)::text = ANY ((ARRAY['단일'::character varying, '연도판'::character varying, '구성'::character varying])::text[])))) AS dataset_leaf_cnt,
    ( SELECT count(*) AS count
           FROM meta.dataset d
          WHERE ((d.dataset_kind_cd)::text = ANY ((ARRAY['시리즈'::character varying, '컬렉션'::character varying])::text[]))) AS dataset_group_cnt;


--
-- Name: VIEW v_count; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON VIEW meta.v_count IS '건수 — 제공(의정원 방식) / 데이터 실체(묶음 제외) / 묶음';


--
-- Name: v_fill_rate; Type: VIEW; Schema: meta; Owner: -
--

CREATE VIEW meta.v_fill_rate AS
 SELECT pa.requirement_cd,
    a.attr_cd,
    a.label_ko,
    count(DISTINCT d.dataset_id) AS dataset_cnt,
    count(DISTINCT d.dataset_id) FILTER (WHERE (COALESCE(m.value_txt, (m.value_num)::text, (m.value_dt)::text, (m.value_uri)::text, (m.code_value_id)::text, (m.org_id)::text) IS NOT NULL)) AS filled_cnt,
    count(DISTINCT d.dataset_id) FILTER (WHERE ((m.fill_status_cd)::text = ANY ((ARRAY['확보'::character varying, '유추 가능'::character varying, '룰 정의'::character varying])::text[]))) AS fillable_cnt,
    count(DISTINCT d.dataset_id) FILTER (WHERE ((m.fill_status_cd)::text = '원본 필요'::text)) AS need_source_cnt
   FROM ((((meta.profile_attribute pa
     JOIN meta.profile pv ON (((pv.profile_id = pa.profile_id) AND ((pv.status_cd)::text = '적용'::text))))
     JOIN meta.attribute a ON (((a.attribute_id = pa.attribute_id) AND ((a.store_target_cd)::text = 'VALUE'::text))))
     CROSS JOIN meta.dataset d)
     LEFT JOIN meta.metadata_value m ON (((m.attribute_id = a.attribute_id) AND (m.dataset_version_id = d.current_version_id))))
  WHERE (((d.dataset_kind_cd)::text = ANY ((ARRAY['단일'::character varying, '연도판'::character varying, '구성'::character varying])::text[])) AND ((d.lifecycle_cd)::text = '운영'::text))
  GROUP BY pa.requirement_cd, a.attr_cd, a.label_ko, pa.display_no
  ORDER BY pa.display_no;


--
-- Name: VIEW v_fill_rate; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON VIEW meta.v_fill_rate IS '속성별 충족 현황 — 값 입력 데이터셋 수 / 채울 수 있음(확보·유추·룰) / 원본 필요 (착수보고 관리 지표 ''필수 항목 충족률'')';


--
-- Name: v_value; Type: VIEW; Schema: meta; Owner: -
--

CREATE VIEW meta.v_value AS
 SELECT d.dataset_cd,
    o.offering_cd,
    v.dataset_version_id,
    v.version_no,
    v.status_cd AS version_status,
    a.attr_cd,
    a.class_cd,
    a.label_ko,
    m.value_no,
    COALESCE(cv.code_nm, og.org_nm, (m.value_txt)::character varying, (TRIM(TRAILING '.'::text FROM TRIM(TRAILING '0'::text FROM (m.value_num)::text)))::character varying, (((m.value_dt)::text || COALESCE((' ~ '::text || (m.value_end_dt)::text), ''::text)))::character varying, m.value_uri) AS value_disp,
    m.raw_value,
    m.origin_cd,
    m.fill_status_cd,
    m.is_preferred,
    m.review_cd,
    m.value_id
   FROM ((((((meta.metadata_value m
     JOIN meta.dataset_version v USING (dataset_version_id))
     JOIN meta.dataset d ON ((d.dataset_id = v.dataset_id)))
     JOIN meta.attribute a USING (attribute_id))
     LEFT JOIN meta.offering o ON ((o.offering_id = m.offering_id)))
     LEFT JOIN cmm.code_value cv ON ((cv.code_value_id = m.code_value_id)))
     LEFT JOIN cmm.organization og ON ((og.org_id = m.org_id)));


--
-- Name: VIEW v_value; Type: COMMENT; Schema: meta; Owner: -
--

COMMENT ON VIEW meta.v_value IS '사람이 읽는 값 — 속성 1개 = 1행 (값 출처·충족 상태 포함)';


--
-- Name: dataset_document; Type: TABLE; Schema: rsch; Owner: -
--

CREATE TABLE rsch.dataset_document (
    dataset_id bigint NOT NULL,
    document_id bigint NOT NULL,
    query_id bigint,
    link_level_cd character varying(10) DEFAULT '계열'::character varying NOT NULL,
    offering_id bigint,
    verdict_cd character varying(4) DEFAULT '미검수'::character varying NOT NULL,
    judged_by_cd character varying(10),
    judge_reason_txt character varying(200),
    evidence_txt text,
    judge_model_nm character varying(100),
    judged_at timestamp without time zone,
    approval_cd character varying(4),
    approved_by character varying(50),
    approved_at timestamp without time zone,
    memo_txt text,
    found_at timestamp without time zone DEFAULT now() NOT NULL,
    CONSTRAINT dataset_document_approval_cd_check CHECK (((approval_cd)::text = ANY ((ARRAY['승인'::character varying, '반려'::character varying])::text[]))),
    CONSTRAINT dataset_document_judged_by_cd_check CHECK (((judged_by_cd)::text = ANY ((ARRAY['규칙'::character varying, 'AI'::character varying, '사람'::character varying, '의정원'::character varying])::text[]))),
    CONSTRAINT dataset_document_link_level_cd_check CHECK (((link_level_cd)::text = ANY ((ARRAY['제공'::character varying, '계열'::character varying])::text[]))),
    CONSTRAINT dataset_document_verdict_cd_check CHECK (((verdict_cd)::text = ANY ((ARRAY['미검수'::character varying, '확인'::character varying, '제외'::character varying, '보류'::character varying])::text[])))
);


--
-- Name: TABLE dataset_document; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON TABLE rsch.dataset_document IS '데이터셋 × 문서 연결·판정 — 공개 조건: 판정 확인(담당자가 반려한 것 제외). 담당자 승인은 화면에 ''검수 완료''로 표시, 나머지는 ''자동 분류''. 판정 주체(규칙→AI→사람)와 근거 문장, 연결 수준을 함께 남김 (v0.2 dataset_publication 대체). 데이터를 분석에 쓴 연구만 연결 — 데이터 소개·설계 논문(cohort profile 등)은 제외 (11/17 결정, 공개 기준 11/19)';


--
-- Name: COLUMN dataset_document.dataset_id; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.dataset_document.dataset_id IS '데이터셋 (FK)';


--
-- Name: COLUMN dataset_document.document_id; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.dataset_document.document_id IS '문서 (FK)';


--
-- Name: COLUMN dataset_document.query_id; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.dataset_document.query_id IS '찾은 검색식 (FK)';


--
-- Name: COLUMN dataset_document.link_level_cd; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.dataset_document.link_level_cd IS '연결 수준: 제공(논문에 창구까지 확인 — HIRA-NPS·NHIS-NSC·2019 KNHANES) / 계열(그 데이터를 쓴 것만 확인 — 건보 세부 DB를 모르면 건보 상위 데이터셋에 계열로, 11/17 결정)';


--
-- Name: COLUMN dataset_document.offering_id; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.dataset_document.offering_id IS '확인된 제공 (연결 수준이 제공일 때)';


--
-- Name: COLUMN dataset_document.verdict_cd; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.dataset_document.verdict_cd IS '판정: 미검수 / 확인 / 제외 / 보류';


--
-- Name: COLUMN dataset_document.judged_by_cd; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.dataset_document.judged_by_cd IS '판정 주체: 규칙 / AI / 사람 / 의정원(이관)';


--
-- Name: COLUMN dataset_document.judge_reason_txt; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.dataset_document.judge_reason_txt IS '판정 사유 (규칙 사유 · 예: 사용 문장에 데이터 이름)';


--
-- Name: COLUMN dataset_document.evidence_txt; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.dataset_document.evidence_txt IS '근거 문장 (초록 원문 인용)';


--
-- Name: COLUMN dataset_document.judge_model_nm; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.dataset_document.judge_model_nm IS 'AI 판정 모델 (AI일 때)';


--
-- Name: COLUMN dataset_document.judged_at; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.dataset_document.judged_at IS '판정 일시';


--
-- Name: COLUMN dataset_document.approval_cd; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.dataset_document.approval_cd IS '담당자 검수: 승인(화면 ''검수 완료'') / 반려(화면에서 숨김) / NULL(자동 분류 그대로 공개) — 사람만 (11/19)';


--
-- Name: COLUMN dataset_document.approved_by; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.dataset_document.approved_by IS '승인자';


--
-- Name: COLUMN dataset_document.approved_at; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.dataset_document.approved_at IS '승인 일시';


--
-- Name: COLUMN dataset_document.memo_txt; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.dataset_document.memo_txt IS '메모';


--
-- Name: COLUMN dataset_document.found_at; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.dataset_document.found_at IS '연결 생성 일시';


--
-- Name: document; Type: TABLE; Schema: rsch; Owner: -
--

CREATE TABLE rsch.document (
    document_id bigint NOT NULL,
    source_cd character varying(10) NOT NULL,
    source_key character varying(100) NOT NULL,
    doc_type_cd character varying(10) DEFAULT '논문'::character varying NOT NULL,
    title text NOT NULL,
    abstract_txt text,
    venue_nm character varying(300),
    pub_yr integer,
    pub_dt date,
    doi character varying(200),
    url character varying(1000),
    lang_cd character varying(5),
    keywords text[],
    pub_types text[],
    is_retracted boolean DEFAULT false NOT NULL,
    summary_ko text,
    author_cnt integer,
    embedding real[],
    embed_model_nm character varying(100),
    alt_keys text[],
    collected_at timestamp without time zone DEFAULT now() NOT NULL,
    title_en text
);


--
-- Name: TABLE document; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON TABLE rsch.document IS '문서 — 논문(PubMed·KCI)과 지식베이스 문서를 한 표에 (v0.2 rsch.publication + hdp.tb_kb_document 통합). 대량 수집 원본(pmd)은 외부 DB로 두고 직접 참조하지 않음';


--
-- Name: COLUMN document.document_id; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.document_id IS '문서 일련번호';


--
-- Name: COLUMN document.source_cd; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.source_cd IS '출처 — 코드 그룹 DOC_SOURCE (PUBMED / KCI / NTIS / DOI / URL / 파일 …). 새 출처는 코드 한 줄 추가 (11/17 #8). 기본값 없음 — 적재 때 반드시 지정 (11/18 #18)';


--
-- Name: COLUMN document.source_key; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.source_key IS '출처 키 (PMID · KCI 논문ID · 과제번호 …)';


--
-- Name: COLUMN document.doc_type_cd; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.doc_type_cd IS '문서 유형 — 코드 그룹 DOC_TYPE (논문 / 연구과제 / 보고서 / 지침 / 기타)';


--
-- Name: COLUMN document.title; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.title IS '제목 (원문 그대로 — PubMed 영문, KCI 대부분 국문)';


--
-- Name: COLUMN document.abstract_txt; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.abstract_txt IS '초록 (판정 근거 자료)';


--
-- Name: COLUMN document.venue_nm; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.venue_nm IS '발행처 — 논문은 학술지, 연구과제는 사업명, 보고서는 발행 기관 (11/17 #11)';


--
-- Name: COLUMN document.pub_yr; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.pub_yr IS '발행 연도';


--
-- Name: COLUMN document.pub_dt; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.pub_dt IS '발행일';


--
-- Name: COLUMN document.doi; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.doi IS 'DOI — 같으면 같은 문서 (유일). DOI가 없으면 영문 제목(소문자·공백·기호 제거) + 발행 연도로 같은 문서 판단 — 적재 코드에서 (11/17 #10)';


--
-- Name: COLUMN document.url; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.url IS '원문 주소';


--
-- Name: COLUMN document.lang_cd; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.lang_cd IS '언어 (ISO 639-1: en · ko …, 출처 값은 적재 때 변환)';


--
-- Name: COLUMN document.keywords; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.keywords IS '키워드';


--
-- Name: COLUMN document.pub_types; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.pub_types IS '출판 유형 (출처 원문 값 — PubMed PublicationType 등. 없는 출처(KCI)는 비움. 종설·사례보고 거르기 규칙에 사용)';


--
-- Name: COLUMN document.is_retracted; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.is_retracted IS '철회 여부';


--
-- Name: COLUMN document.summary_ko; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.summary_ko IS '한 줄 요약 (AI)';


--
-- Name: COLUMN document.author_cnt; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.author_cnt IS '저자 수';


--
-- Name: COLUMN document.embedding; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.embedding IS '의미 검색용 벡터 (지식베이스·연구계획서 인용 검색)';


--
-- Name: COLUMN document.embed_model_nm; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.embed_model_nm IS '벡터 모델';


--
-- Name: COLUMN document.alt_keys; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.alt_keys IS '다른 출처 키 — 여러 소스의 같은 논문을 한 행으로 합칠 때 나머지 출처 키 (예: {KCI:ART002812345}). 재수집 때 "이미 있는 논문" 판단 (11/17 #12)';


--
-- Name: COLUMN document.collected_at; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.collected_at IS '수집 일시';


--
-- Name: COLUMN document.title_en; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document.title_en IS '영문 제목 — 원문 제목이 영문이 아닐 때만 (KCI 등). 같은 논문 판정(DOI 없을 때 영문 제목+연도)과 화면 병기에 사용 (11/18 #18)';


--
-- Name: document_author; Type: TABLE; Schema: rsch; Owner: -
--

CREATE TABLE rsch.document_author (
    document_id bigint NOT NULL,
    author_no integer NOT NULL,
    full_nm character varying(300),
    short_nm character varying(200),
    orcid character varying(19),
    affiliation_txt text,
    org_id bigint,
    org_nm character varying(200),
    researcher_id bigint
);


--
-- Name: TABLE document_author; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON TABLE rsch.document_author IS '문서 저자 (A-01) — 논문 × 저자 1행. 소속 원문은 그대로, 표준 기관은 org_id';


--
-- Name: COLUMN document_author.document_id; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document_author.document_id IS '문서 (FK)';


--
-- Name: COLUMN document_author.author_no; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document_author.author_no IS '저자 순번';


--
-- Name: COLUMN document_author.full_nm; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document_author.full_nm IS '이름 (원문)';


--
-- Name: COLUMN document_author.short_nm; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document_author.short_nm IS '약칭 (Kim J)';


--
-- Name: COLUMN document_author.orcid; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document_author.orcid IS 'ORCID';


--
-- Name: COLUMN document_author.affiliation_txt; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document_author.affiliation_txt IS '소속 원문';


--
-- Name: COLUMN document_author.org_id; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document_author.org_id IS '표준 기관 (FK)';


--
-- Name: COLUMN document_author.org_nm; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document_author.org_nm IS '기관 표시명';


--
-- Name: COLUMN document_author.researcher_id; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.document_author.researcher_id IS '연구자 (FK, 재생성)';


--
-- Name: document_document_id_seq; Type: SEQUENCE; Schema: rsch; Owner: -
--

ALTER TABLE rsch.document ALTER COLUMN document_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME rsch.document_document_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: researcher; Type: TABLE; Schema: rsch; Owner: -
--

CREATE TABLE rsch.researcher (
    researcher_id bigint NOT NULL,
    researcher_key character varying(100) NOT NULL,
    display_nm character varying(300) NOT NULL,
    orcid character varying(19),
    main_org_nms text[],
    paper_cnt integer DEFAULT 0 NOT NULL,
    first_cnt integer DEFAULT 0 NOT NULL,
    last_cnt integer DEFAULT 0 NOT NULL,
    refreshed_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: TABLE researcher; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON TABLE rsch.researcher IS '연구자 (R-01) — 게시 논문 저자를 사람 단위로 묶은 결과 (재생성)';


--
-- Name: COLUMN researcher.researcher_id; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher.researcher_id IS '연구자 일련번호';


--
-- Name: COLUMN researcher.researcher_key; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher.researcher_key IS '연구자키 (R-10 규칙)';


--
-- Name: COLUMN researcher.display_nm; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher.display_nm IS '대표 이름';


--
-- Name: COLUMN researcher.orcid; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher.orcid IS '대표 ORCID';


--
-- Name: COLUMN researcher.main_org_nms; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher.main_org_nms IS '주요 기관 (최대 3)';


--
-- Name: COLUMN researcher.paper_cnt; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher.paper_cnt IS '게시 논문 수';


--
-- Name: COLUMN researcher.first_cnt; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher.first_cnt IS '제1저자 편수';


--
-- Name: COLUMN researcher.last_cnt; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher.last_cnt IS '교신저자 편수';


--
-- Name: COLUMN researcher.refreshed_at; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher.refreshed_at IS '재생성 일시';


--
-- Name: researcher_researcher_id_seq; Type: SEQUENCE; Schema: rsch; Owner: -
--

ALTER TABLE rsch.researcher ALTER COLUMN researcher_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME rsch.researcher_researcher_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: researcher_rule; Type: TABLE; Schema: rsch; Owner: -
--

CREATE TABLE rsch.researcher_rule (
    rule_id bigint NOT NULL,
    rule_kind_cd character varying(4) NOT NULL,
    document_id bigint,
    full_nm character varying(300),
    researcher_tag character varying(100),
    reason_cd character varying(20),
    target_keys text[],
    decision_cd character varying(10),
    decided_by character varying(50),
    decided_dt date,
    memo_txt text,
    CONSTRAINT researcher_rule_decision_cd_check CHECK (((decision_cd)::text = ANY ((ARRAY['같은 사람'::character varying, '다른 사람'::character varying])::text[]))),
    CONSTRAINT researcher_rule_rule_kind_cd_check CHECK (((rule_kind_cd)::text = ANY ((ARRAY['보정'::character varying, '확인'::character varying])::text[])))
);


--
-- Name: TABLE researcher_rule; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON TABLE rsch.researcher_rule IS '연구자 동일인 보정·확인 (R-02 · R-03) — 사람 판정이 자동 판정보다 우선';


--
-- Name: COLUMN researcher_rule.rule_id; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher_rule.rule_id IS '일련번호';


--
-- Name: COLUMN researcher_rule.rule_kind_cd; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher_rule.rule_kind_cd IS '구분: 보정 / 확인';


--
-- Name: COLUMN researcher_rule.document_id; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher_rule.document_id IS '문서 (비우면 그 이름 전체)';


--
-- Name: COLUMN researcher_rule.full_nm; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher_rule.full_nm IS '저자 이름';


--
-- Name: COLUMN researcher_rule.researcher_tag; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher_rule.researcher_tag IS '연구자 이름표';


--
-- Name: COLUMN researcher_rule.reason_cd; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher_rule.reason_cd IS '확인 사유 (C-08)';


--
-- Name: COLUMN researcher_rule.target_keys; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher_rule.target_keys IS '대상 연구자키';


--
-- Name: COLUMN researcher_rule.decision_cd; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher_rule.decision_cd IS '판정 (C-09)';


--
-- Name: COLUMN researcher_rule.decided_by; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher_rule.decided_by IS '판정자';


--
-- Name: COLUMN researcher_rule.decided_dt; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher_rule.decided_dt IS '판정일';


--
-- Name: COLUMN researcher_rule.memo_txt; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.researcher_rule.memo_txt IS '근거';


--
-- Name: researcher_rule_rule_id_seq; Type: SEQUENCE; Schema: rsch; Owner: -
--

ALTER TABLE rsch.researcher_rule ALTER COLUMN rule_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME rsch.researcher_rule_rule_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: search_query; Type: TABLE; Schema: rsch; Owner: -
--

CREATE TABLE rsch.search_query (
    query_id bigint NOT NULL,
    query_cd character varying(40) NOT NULL,
    query_set_cd character varying(20) NOT NULL,
    source_cd character varying(10) NOT NULL,
    author_cd character varying(10) DEFAULT '포털'::character varying NOT NULL,
    dataset_ids bigint[] NOT NULL,
    query_txt text NOT NULL,
    spec_json jsonb,
    build_log jsonb,
    alloc_rule_cd character varying(20),
    criteria_txt text,
    period_from_yr integer,
    period_to_yr integer,
    hit_cnt integer,
    run_at timestamp without time zone,
    is_active boolean DEFAULT true NOT NULL,
    CONSTRAINT search_query_author_cd_check CHECK (((author_cd)::text = ANY ((ARRAY['포털'::character varying, '의정원'::character varying, '사람'::character varying])::text[])))
);


--
-- Name: TABLE search_query; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON TABLE rsch.search_query IS '논문 검색식 — 검색식 한 벌(버전) 안에서 데이터(계열)마다 1행. 규칙으로 만든 근거(build_log)까지 남겨 재현 가능하게 (v0.2 pub_query 대체)';


--
-- Name: COLUMN search_query.query_id; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.search_query.query_id IS '검색식 일련번호';


--
-- Name: COLUMN search_query.query_cd; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.search_query.query_cd IS '검색식 코드 (KNHANES · NHIS · H_4-18 …)';


--
-- Name: COLUMN search_query.query_set_cd; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.search_query.query_set_cd IS '검색식 벌 (의정원_1007 · v1 · v2c …)';


--
-- Name: COLUMN search_query.source_cd; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.search_query.source_cd IS '검색하는 출처 (코드 그룹 DOC_SOURCE) — 소스마다 검색 문법이 달라 같은 데이터라도 검색식이 따로 (11/17 #9). 기본값 없음 (11/18 #18)';


--
-- Name: COLUMN search_query.author_cd; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.search_query.author_cd IS '작성: 포털(규칙 자동 생성) / 의정원(이관) / 사람';


--
-- Name: COLUMN search_query.dataset_ids; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.search_query.dataset_ids IS '대상 데이터셋 (한 검색식이 여러 데이터셋에 대응)';


--
-- Name: COLUMN search_query.query_txt; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.search_query.query_txt IS '검색식 (출처의 검색 문법)';


--
-- Name: COLUMN search_query.spec_json; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.search_query.spec_json IS '규칙 입력 — 공식 이름·약어·주제 구절 (spec)';


--
-- Name: COLUMN search_query.build_log; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.search_query.build_log IS '규칙 판정 기록 — 이름·약어별 건수·외국 비율·판정 (규칙 ①~③)';


--
-- Name: COLUMN search_query.alloc_rule_cd; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.search_query.alloc_rule_cd IS '하위 데이터셋 배분 규칙 (knhanes · nhis · kcure)';


--
-- Name: COLUMN search_query.criteria_txt; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.search_query.criteria_txt IS '판정 기준 (이 데이터를 썼다고 볼 근거 + 해당 없음)';


--
-- Name: COLUMN search_query.period_from_yr; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.search_query.period_from_yr IS '수집 시작 연도 (기본 최근 5년, 11/17 결정)';


--
-- Name: COLUMN search_query.period_to_yr; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.search_query.period_to_yr IS '수집 종료 연도';


--
-- Name: COLUMN search_query.hit_cnt; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.search_query.hit_cnt IS '마지막 검색 건수';


--
-- Name: COLUMN search_query.run_at; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.search_query.run_at IS '마지막 검색 일시';


--
-- Name: COLUMN search_query.is_active; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON COLUMN rsch.search_query.is_active IS '사용 여부 (현재 벌만 TRUE)';


--
-- Name: search_query_query_id_seq; Type: SEQUENCE; Schema: rsch; Owner: -
--

ALTER TABLE rsch.search_query ALTER COLUMN query_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME rsch.search_query_query_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: v_public_document; Type: VIEW; Schema: rsch; Owner: -
--

CREATE VIEW rsch.v_public_document AS
 SELECT dd.dataset_id,
    dd.link_level_cd,
    dd.offering_id,
    d.document_id,
    d.source_cd,
    d.source_key,
    d.doc_type_cd,
    d.title,
    d.abstract_txt,
    d.venue_nm,
    d.pub_yr,
    d.pub_dt,
    d.doi,
    d.url,
    d.lang_cd,
    d.keywords,
    d.pub_types,
    d.is_retracted,
    d.summary_ko,
    d.author_cnt,
    d.embedding,
    d.embed_model_nm,
    d.alt_keys,
    d.collected_at,
    d.title_en
   FROM (rsch.dataset_document dd
     JOIN rsch.document d USING (document_id))
  WHERE (((dd.verdict_cd)::text = '확인'::text) AND ((COALESCE(dd.approval_cd, ''::character varying))::text <> '반려'::text) AND (NOT d.is_retracted));


--
-- Name: VIEW v_public_document; Type: COMMENT; Schema: rsch; Owner: -
--

COMMENT ON VIEW rsch.v_public_document IS '공개 문서 (확인 + 반려 아님 + 철회 아님) — 데이터셋 상세 "이 데이터로 나온 연구". 사람 승인은 화면에 ''검수 완료''로 표시, 나머지는 ''자동 분류'' (11/19)';


--
-- Name: refresh_run; Type: TABLE; Schema: srch; Owner: -
--

CREATE TABLE srch.refresh_run (
    refresh_id bigint NOT NULL,
    scope_txt character varying(200) NOT NULL,
    dataset_ids bigint[],
    trigger_txt character varying(200),
    started_at timestamp without time zone DEFAULT clock_timestamp() NOT NULL,
    finished_at timestamp without time zone,
    status_cd character varying(4) NOT NULL,
    doc_cnt integer,
    pass_cnt integer,
    fail_cnt integer,
    fail_cases text[],
    fail_txt text,
    is_forced boolean DEFAULT false NOT NULL,
    requested_by character varying(50),
    error_txt text,
    resolved_txt text,
    resolved_by character varying(50),
    resolved_at timestamp without time zone,
    CONSTRAINT refresh_run_status_cd_check CHECK (((status_cd)::text = ANY ((ARRAY['반영'::character varying, '보류'::character varying, '실패'::character varying, '시험'::character varying])::text[])))
);


--
-- Name: TABLE refresh_run; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON TABLE srch.refresh_run IS '검색 문서 갱신·시험 기록 — 갱신(또는 시험만) 1회 1행. 시험(차단 케이스) 통과 시에만 반영, 실패 시 보류·알림. 케이스별 결과는 실패한 것만 fail_txt에 (v0.2 test_run 흡수, 11/17 #3)';


--
-- Name: COLUMN refresh_run.refresh_id; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.refresh_id IS '갱신 일련번호';


--
-- Name: COLUMN refresh_run.scope_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.scope_txt IS '범위 (전체 / 데이터셋 n건 / 시험만)';


--
-- Name: COLUMN refresh_run.dataset_ids; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.dataset_ids IS '갱신 대상 데이터셋 (NULL = 전체)';


--
-- Name: COLUMN refresh_run.trigger_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.trigger_txt IS '계기 (승인·야간 배치·적재·점수 변경)';


--
-- Name: COLUMN refresh_run.started_at; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.started_at IS '시작 일시';


--
-- Name: COLUMN refresh_run.finished_at; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.finished_at IS '종료 일시';


--
-- Name: COLUMN refresh_run.status_cd; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.status_cd IS '결과: 반영(시험 통과·적용) / 보류(차단 케이스 실패 — 화면은 이전 그대로) / 실패(오류) / 시험(시험만 실행, 검색 문서 그대로)';


--
-- Name: COLUMN refresh_run.doc_cnt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.doc_cnt IS '새로 만든 검색 문서 행 수';


--
-- Name: COLUMN refresh_run.pass_cnt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.pass_cnt IS '통과 케이스 수';


--
-- Name: COLUMN refresh_run.fail_cnt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.fail_cnt IS '실패 케이스 수 (참고 케이스 포함)';


--
-- Name: COLUMN refresh_run.fail_cases; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.fail_cases IS '실패 케이스 코드';


--
-- Name: COLUMN refresh_run.fail_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.fail_txt IS '실패 내용 — 케이스마다 한 줄: TC-03 ''당뇨'' 기대 12 → 실제 11 · 빠짐 D0123 · 추가 D0301 (빠짐·추가 ID는 각 10개까지, 넘으면 "외 n건")';


--
-- Name: COLUMN refresh_run.is_forced; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.is_forced IS '강제 반영 여부 (실패를 알고도 담당자가 반영)';


--
-- Name: COLUMN refresh_run.requested_by; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.requested_by IS '요청자';


--
-- Name: COLUMN refresh_run.error_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.error_txt IS '오류 메시지';


--
-- Name: COLUMN refresh_run.resolved_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.resolved_txt IS '보류 처리 내용 (정답지 수정 / 원인 수정 후 재실행)';


--
-- Name: COLUMN refresh_run.resolved_by; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.resolved_by IS '처리자';


--
-- Name: COLUMN refresh_run.resolved_at; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.refresh_run.resolved_at IS '처리 일시';


--
-- Name: refresh_run_refresh_id_seq; Type: SEQUENCE; Schema: srch; Owner: -
--

ALTER TABLE srch.refresh_run ALTER COLUMN refresh_id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME srch.refresh_run_refresh_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: search_doc; Type: TABLE; Schema: srch; Owner: -
--

CREATE TABLE srch.search_doc (
    offering_id bigint NOT NULL,
    dataset_id bigint NOT NULL,
    dataset_version_id bigint NOT NULL,
    offering_cd character varying(40) NOT NULL,
    title character varying(500) NOT NULL,
    org_id bigint,
    org_nm character varying(200),
    provider_type_cd character varying(4),
    category_cd character varying(10),
    channel_cd character varying(10),
    themes text[],
    keywords text[],
    description_txt text,
    item_info_txt text,
    table_names_txt text,
    note_txt text,
    period_start_yr integer,
    period_end_yr integer,
    period_txt character varying(200),
    period_yrs integer[],
    apply_channel_nm character varying(200),
    apply_txt text,
    difficulty_cd character varying(40),
    irb_txt character varying(200),
    cost_txt character varying(200),
    table_cnt integer,
    paper_cnt integer DEFAULT 0 NOT NULL,
    patient_txt character varying(500),
    updated_raw character varying(50),
    updated_norm character varying(20),
    update_cycle_txt character varying(50),
    search_level_cd character varying(3) DEFAULT 'LV1'::character varying NOT NULL,
    same_data_cnt integer DEFAULT 1 NOT NULL,
    view_cnt bigint DEFAULT 0 NOT NULL,
    apply_cnt bigint DEFAULT 0 NOT NULL,
    persons_num numeric,
    records_num numeric,
    lv2_txt text,
    embedding real[],
    embed_model_nm character varying(100),
    refreshed_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: TABLE search_doc; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON TABLE srch.search_doc IS '검색 문서 — 제공 1개 = 검색 결과 카드 1장 (의정원 355 기준선). 원본 아님: 버전 적용·승인 후 재생성. 검색 엔진 색인의 원천';


--
-- Name: COLUMN search_doc.offering_id; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.offering_id IS '제공 (PK, FK)';


--
-- Name: COLUMN search_doc.dataset_id; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.dataset_id IS '데이터셋 — 같은 데이터 묶어 보기용';


--
-- Name: COLUMN search_doc.dataset_version_id; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.dataset_version_id IS '적용 버전';


--
-- Name: COLUMN search_doc.offering_cd; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.offering_cd IS '데이터셋ID(의정원) — 검색 대상 1점';


--
-- Name: COLUMN search_doc.title; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.title IS '데이터명 — 5점';


--
-- Name: COLUMN search_doc.org_id; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.org_id IS '기관';


--
-- Name: COLUMN search_doc.org_nm; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.org_nm IS '기관명 — 5점 · 공급기관 필터';


--
-- Name: COLUMN search_doc.provider_type_cd; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.provider_type_cd IS '제공유형 — 1점 · 카드 배지';


--
-- Name: COLUMN search_doc.category_cd; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.category_cd IS '구분 공공/임상/R&D — 필터 ''구분''';


--
-- Name: COLUMN search_doc.channel_cd; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.channel_cd IS '창구 (카탈로그에서 복사)';


--
-- Name: COLUMN search_doc.themes; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.themes IS '주제 — 필터 ''주제''';


--
-- Name: COLUMN search_doc.keywords; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.keywords IS '주요 키워드 — 4점';


--
-- Name: COLUMN search_doc.description_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.description_txt IS '데이터 소개 — 2점';


--
-- Name: COLUMN search_doc.item_info_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.item_info_txt IS '항목정보 — 2점';


--
-- Name: COLUMN search_doc.table_names_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.table_names_txt IS '테이블명 영·국문 — 1점';


--
-- Name: COLUMN search_doc.note_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.note_txt IS '비고 — 1점';


--
-- Name: COLUMN search_doc.period_start_yr; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.period_start_yr IS '수집 시작연도';


--
-- Name: COLUMN search_doc.period_end_yr; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.period_end_yr IS '수집 종료연도';


--
-- Name: COLUMN search_doc.period_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.period_txt IS '수집기간 표시 — 1점';


--
-- Name: COLUMN search_doc.period_yrs; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.period_yrs IS '수집 연도 전체 (연도 검색 S-02)';


--
-- Name: COLUMN search_doc.apply_channel_nm; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.apply_channel_nm IS '신청 창구';


--
-- Name: COLUMN search_doc.apply_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.apply_txt IS '신청절차 원문';


--
-- Name: COLUMN search_doc.difficulty_cd; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.difficulty_cd IS '난이도';


--
-- Name: COLUMN search_doc.irb_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.irb_txt IS 'IRB';


--
-- Name: COLUMN search_doc.cost_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.cost_txt IS '비용';


--
-- Name: COLUMN search_doc.table_cnt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.table_cnt IS '테이블 수';


--
-- Name: COLUMN search_doc.paper_cnt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.paper_cnt IS '공개 논문 수 (데이터셋 기준)';


--
-- Name: COLUMN search_doc.patient_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.patient_txt IS '환자 수 원문';


--
-- Name: COLUMN search_doc.updated_raw; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.updated_raw IS '최종 업데이트 원문';


--
-- Name: COLUMN search_doc.updated_norm; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.updated_norm IS '최종 업데이트 정규화 (최신순)';


--
-- Name: COLUMN search_doc.update_cycle_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.update_cycle_txt IS '업데이트 주기';


--
-- Name: COLUMN search_doc.search_level_cd; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.search_level_cd IS '검색 가능 수준 LV1 / LV2 / LV3';


--
-- Name: COLUMN search_doc.same_data_cnt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.same_data_cnt IS '같은 데이터의 제공 수 (2 이상이면 ''다른 창구에도 있음'' 표시)';


--
-- Name: COLUMN search_doc.view_cnt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.view_cnt IS '조회수 (ndi:viewCnt) — 재생성 시 이용 기록(cmm.event_log)에서 다시 셈';


--
-- Name: COLUMN search_doc.apply_cnt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.apply_cnt IS '신청 버튼 수 — 이용 기록에서 셈';


--
-- Name: COLUMN search_doc.persons_num; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.persons_num IS '고유 대상자 수 (DS_NUMBEROFUNIQUEINDIVIDUALS) — 카드 표시';


--
-- Name: COLUMN search_doc.records_num; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.records_num IS '전체 행 수 (DS_NUMBEROFRECORDS)';


--
-- Name: COLUMN search_doc.lv2_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.lv2_txt IS 'Lv2 항목 이름 모음 (항목정의서 수준 테이블) — 2점';


--
-- Name: COLUMN search_doc.embedding; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.embedding IS '의미검색 벡터 (하이브리드 검색, ERD v2 계승) — 버전이 같으면 재생성해도 유지';


--
-- Name: COLUMN search_doc.embed_model_nm; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.embed_model_nm IS '임베딩 모델';


--
-- Name: COLUMN search_doc.refreshed_at; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_doc.refreshed_at IS '재생성 일시';


--
-- Name: search_weight; Type: TABLE; Schema: srch; Owner: -
--

CREATE TABLE srch.search_weight (
    field_cd character varying(20) NOT NULL,
    field_nm character varying(100) NOT NULL,
    weight_num numeric(4,1) NOT NULL
);


--
-- Name: TABLE search_weight; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON TABLE srch.search_weight IS '검색 칸 점수 (S-04) — 칸마다 1행 (약 5행). 바꾸면 그 행만 고치고 이력은 cmm.audit_log, 바꾼 뒤 안전 갱신(시험) 실행 (11/17 #4)';


--
-- Name: COLUMN search_weight.field_cd; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_weight.field_cd IS '검색 칸 (title / org / keywords / description / others)';


--
-- Name: COLUMN search_weight.field_nm; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_weight.field_nm IS '칸 이름';


--
-- Name: COLUMN search_weight.weight_num; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.search_weight.weight_num IS '점수';


--
-- Name: test_case; Type: TABLE; Schema: srch; Owner: -
--

CREATE TABLE srch.test_case (
    case_cd character varying(20) NOT NULL,
    case_type_cd character varying(4) NOT NULL,
    query_txt character varying(200) NOT NULL,
    filters jsonb,
    expected_cnt integer,
    expected_cds text[],
    source_txt character varying(200),
    snapshot_cd character varying(40),
    agreed_dt date,
    is_active boolean DEFAULT true NOT NULL,
    is_blocking boolean DEFAULT true NOT NULL,
    note_txt text,
    CONSTRAINT test_case_case_type_cd_check CHECK (((case_type_cd)::text = ANY ((ARRAY['인수'::character varying, '회귀'::character varying, '품질'::character varying])::text[])))
);


--
-- Name: TABLE test_case; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON TABLE srch.test_case IS '검색 시험 정답지 — 건수·데이터셋ID 목록 (순서는 판정 안 함). 실행 결과는 srch.refresh_run';


--
-- Name: COLUMN test_case.case_cd; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.test_case.case_cd IS '케이스 코드';


--
-- Name: COLUMN test_case.case_type_cd; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.test_case.case_type_cd IS '유형: 인수 / 회귀 / 품질';


--
-- Name: COLUMN test_case.query_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.test_case.query_txt IS '검색어';


--
-- Name: COLUMN test_case.filters; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.test_case.filters IS '필터';


--
-- Name: COLUMN test_case.expected_cnt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.test_case.expected_cnt IS '기대 건수';


--
-- Name: COLUMN test_case.expected_cds; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.test_case.expected_cds IS '기대 데이터셋ID 목록';


--
-- Name: COLUMN test_case.source_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.test_case.source_txt IS '근거 (E 시트 No.1 등)';


--
-- Name: COLUMN test_case.snapshot_cd; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.test_case.snapshot_cd IS '기준 데이터 스냅샷';


--
-- Name: COLUMN test_case.agreed_dt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.test_case.agreed_dt IS '의정원 합의일';


--
-- Name: COLUMN test_case.is_active; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.test_case.is_active IS '사용 여부';


--
-- Name: COLUMN test_case.is_blocking; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.test_case.is_blocking IS '차단 여부 — TRUE면 실패 시 반영 보류, FALSE면 결과만 기록(확인 중인 케이스)';


--
-- Name: COLUMN test_case.note_txt; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON COLUMN srch.test_case.note_txt IS '비고';


--
-- Name: v_refresh_hold; Type: VIEW; Schema: srch; Owner: -
--

CREATE VIEW srch.v_refresh_hold AS
 SELECT refresh_id,
    started_at,
    scope_txt,
    trigger_txt,
    status_cd,
    fail_cases,
    fail_txt,
    error_txt
   FROM srch.refresh_run r
  WHERE (((status_cd)::text = ANY ((ARRAY['보류'::character varying, '실패'::character varying])::text[])) AND (resolved_at IS NULL));


--
-- Name: VIEW v_refresh_hold; Type: COMMENT; Schema: srch; Owner: -
--

COMMENT ON VIEW srch.v_refresh_hold IS '처리 안 된 보류·실패 갱신 — 관리자 알림 목록';


--
-- Name: call_log call_log_pkey; Type: CONSTRAINT; Schema: ai; Owner: -
--

ALTER TABLE ONLY ai.call_log
    ADD CONSTRAINT call_log_pkey PRIMARY KEY (call_id);


--
-- Name: endpoint endpoint_pkey; Type: CONSTRAINT; Schema: ai; Owner: -
--

ALTER TABLE ONLY ai.endpoint
    ADD CONSTRAINT endpoint_pkey PRIMARY KEY (endpoint_cd);


--
-- Name: model model_pkey; Type: CONSTRAINT; Schema: ai; Owner: -
--

ALTER TABLE ONLY ai.model
    ADD CONSTRAINT model_pkey PRIMARY KEY (model_cd);


--
-- Name: train_set train_set_pkey; Type: CONSTRAINT; Schema: ai; Owner: -
--

ALTER TABLE ONLY ai.train_set
    ADD CONSTRAINT train_set_pkey PRIMARY KEY (train_set_id);


--
-- Name: application_doc application_doc_pkey; Type: CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.application_doc
    ADD CONSTRAINT application_doc_pkey PRIMARY KEY (app_doc_id);


--
-- Name: application_hist application_hist_pkey; Type: CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.application_hist
    ADD CONSTRAINT application_hist_pkey PRIMARY KEY (hist_id);


--
-- Name: application_item application_item_pkey; Type: CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.application_item
    ADD CONSTRAINT application_item_pkey PRIMARY KEY (application_id, offering_id);


--
-- Name: application application_pkey; Type: CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.application
    ADD CONSTRAINT application_pkey PRIMARY KEY (application_id);


--
-- Name: cohort_dispatch cohort_dispatch_pkey; Type: CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.cohort_dispatch
    ADD CONSTRAINT cohort_dispatch_pkey PRIMARY KEY (dispatch_id);


--
-- Name: cohort_query cohort_query_pkey; Type: CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.cohort_query
    ADD CONSTRAINT cohort_query_pkey PRIMARY KEY (cohort_query_id);


--
-- Name: doc_edit doc_edit_pkey; Type: CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.doc_edit
    ADD CONSTRAINT doc_edit_pkey PRIMARY KEY (edit_id);


--
-- Name: doc_template doc_template_pkey; Type: CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.doc_template
    ADD CONSTRAINT doc_template_pkey PRIMARY KEY (template_cd);


--
-- Name: research_design research_design_pkey; Type: CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.research_design
    ADD CONSTRAINT research_design_pkey PRIMARY KEY (design_id);


--
-- Name: agent agent_agent_cd_key; Type: CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.agent
    ADD CONSTRAINT agent_agent_cd_key UNIQUE (agent_cd);


--
-- Name: agent agent_pkey; Type: CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.agent
    ADD CONSTRAINT agent_pkey PRIMARY KEY (agent_id);


--
-- Name: audit_log audit_log_pkey; Type: CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.audit_log
    ADD CONSTRAINT audit_log_pkey PRIMARY KEY (audit_id);


--
-- Name: code_set code_set_pkey; Type: CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.code_set
    ADD CONSTRAINT code_set_pkey PRIMARY KEY (code_set_id);


--
-- Name: code_set code_set_set_cd_version_txt_key; Type: CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.code_set
    ADD CONSTRAINT code_set_set_cd_version_txt_key UNIQUE NULLS NOT DISTINCT (set_cd, version_txt);


--
-- Name: code_value code_value_code_set_id_code_key; Type: CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.code_value
    ADD CONSTRAINT code_value_code_set_id_code_key UNIQUE (code_set_id, code);


--
-- Name: code_value code_value_pkey; Type: CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.code_value
    ADD CONSTRAINT code_value_pkey PRIMARY KEY (code_value_id);


--
-- Name: event_log event_log_pkey; Type: CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.event_log
    ADD CONSTRAINT event_log_pkey PRIMARY KEY (event_id);


--
-- Name: org_name org_name_name_nm_key; Type: CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.org_name
    ADD CONSTRAINT org_name_name_nm_key UNIQUE (name_nm);


--
-- Name: org_name org_name_pkey; Type: CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.org_name
    ADD CONSTRAINT org_name_pkey PRIMARY KEY (org_name_id);


--
-- Name: organization organization_org_nm_key; Type: CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.organization
    ADD CONSTRAINT organization_org_nm_key UNIQUE (org_nm);


--
-- Name: organization organization_pkey; Type: CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.organization
    ADD CONSTRAINT organization_pkey PRIMARY KEY (org_id);


--
-- Name: attribute attribute_attr_cd_key; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.attribute
    ADD CONSTRAINT attribute_attr_cd_key UNIQUE (attr_cd);


--
-- Name: attribute attribute_pkey; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.attribute
    ADD CONSTRAINT attribute_pkey PRIMARY KEY (attribute_id);


--
-- Name: catalog catalog_catalog_cd_key; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.catalog
    ADD CONSTRAINT catalog_catalog_cd_key UNIQUE (catalog_cd);


--
-- Name: catalog catalog_pkey; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.catalog
    ADD CONSTRAINT catalog_pkey PRIMARY KEY (catalog_id);


--
-- Name: data_element data_element_pkey; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.data_element
    ADD CONSTRAINT data_element_pkey PRIMARY KEY (element_id);


--
-- Name: data_element data_element_table_id_column_nm_key; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.data_element
    ADD CONSTRAINT data_element_table_id_column_nm_key UNIQUE (table_id, column_nm);


--
-- Name: data_table data_table_dataset_version_id_offering_id_table_no_key; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.data_table
    ADD CONSTRAINT data_table_dataset_version_id_offering_id_table_no_key UNIQUE (dataset_version_id, offering_id, table_no);


--
-- Name: data_table data_table_pkey; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.data_table
    ADD CONSTRAINT data_table_pkey PRIMARY KEY (table_id);


--
-- Name: dataset dataset_dataset_cd_key; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.dataset
    ADD CONSTRAINT dataset_dataset_cd_key UNIQUE (dataset_cd);


--
-- Name: dataset_match dataset_match_offering_id_target_dataset_id_key; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.dataset_match
    ADD CONSTRAINT dataset_match_offering_id_target_dataset_id_key UNIQUE (offering_id, target_dataset_id);


--
-- Name: dataset_match dataset_match_pkey; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.dataset_match
    ADD CONSTRAINT dataset_match_pkey PRIMARY KEY (match_id);


--
-- Name: dataset dataset_pkey; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.dataset
    ADD CONSTRAINT dataset_pkey PRIMARY KEY (dataset_id);


--
-- Name: dataset_version dataset_version_dataset_id_version_no_key; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.dataset_version
    ADD CONSTRAINT dataset_version_dataset_id_version_no_key UNIQUE (dataset_id, version_no);


--
-- Name: dataset_version dataset_version_pkey; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.dataset_version
    ADD CONSTRAINT dataset_version_pkey PRIMARY KEY (dataset_version_id);


--
-- Name: feedback feedback_pkey; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.feedback
    ADD CONSTRAINT feedback_pkey PRIMARY KEY (feedback_id);


--
-- Name: guide guide_pkey; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.guide
    ADD CONSTRAINT guide_pkey PRIMARY KEY (guide_cd);


--
-- Name: load_batch load_batch_pkey; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.load_batch
    ADD CONSTRAINT load_batch_pkey PRIMARY KEY (batch_id);


--
-- Name: metadata_value metadata_value_pkey; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.metadata_value
    ADD CONSTRAINT metadata_value_pkey PRIMARY KEY (value_id);


--
-- Name: offering offering_offering_cd_key; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.offering
    ADD CONSTRAINT offering_offering_cd_key UNIQUE (offering_cd);


--
-- Name: offering offering_pkey; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.offering
    ADD CONSTRAINT offering_pkey PRIMARY KEY (offering_id);


--
-- Name: profile_attribute profile_attribute_pkey; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.profile_attribute
    ADD CONSTRAINT profile_attribute_pkey PRIMARY KEY (profile_id, attribute_id);


--
-- Name: profile profile_pkey; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.profile
    ADD CONSTRAINT profile_pkey PRIMARY KEY (profile_id);


--
-- Name: profile profile_profile_nm_version_txt_key; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.profile
    ADD CONSTRAINT profile_profile_nm_version_txt_key UNIQUE (profile_nm, version_txt);


--
-- Name: quality_result quality_result_pkey; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.quality_result
    ADD CONSTRAINT quality_result_pkey PRIMARY KEY (quality_id);


--
-- Name: source_doc source_doc_file_nm_file_checksum_key; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.source_doc
    ADD CONSTRAINT source_doc_file_nm_file_checksum_key UNIQUE (file_nm, file_checksum);


--
-- Name: source_doc source_doc_pkey; Type: CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.source_doc
    ADD CONSTRAINT source_doc_pkey PRIMARY KEY (source_doc_id);


--
-- Name: dataset_document dataset_document_pkey; Type: CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.dataset_document
    ADD CONSTRAINT dataset_document_pkey PRIMARY KEY (dataset_id, document_id);


--
-- Name: document_author document_author_pkey; Type: CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.document_author
    ADD CONSTRAINT document_author_pkey PRIMARY KEY (document_id, author_no);


--
-- Name: document document_pkey; Type: CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.document
    ADD CONSTRAINT document_pkey PRIMARY KEY (document_id);


--
-- Name: document document_source_cd_source_key_key; Type: CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.document
    ADD CONSTRAINT document_source_cd_source_key_key UNIQUE (source_cd, source_key);


--
-- Name: researcher researcher_pkey; Type: CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.researcher
    ADD CONSTRAINT researcher_pkey PRIMARY KEY (researcher_id);


--
-- Name: researcher researcher_researcher_key_key; Type: CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.researcher
    ADD CONSTRAINT researcher_researcher_key_key UNIQUE (researcher_key);


--
-- Name: researcher_rule researcher_rule_pkey; Type: CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.researcher_rule
    ADD CONSTRAINT researcher_rule_pkey PRIMARY KEY (rule_id);


--
-- Name: search_query search_query_pkey; Type: CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.search_query
    ADD CONSTRAINT search_query_pkey PRIMARY KEY (query_id);


--
-- Name: search_query search_query_query_set_cd_source_cd_query_cd_key; Type: CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.search_query
    ADD CONSTRAINT search_query_query_set_cd_source_cd_query_cd_key UNIQUE (query_set_cd, source_cd, query_cd);


--
-- Name: refresh_run refresh_run_pkey; Type: CONSTRAINT; Schema: srch; Owner: -
--

ALTER TABLE ONLY srch.refresh_run
    ADD CONSTRAINT refresh_run_pkey PRIMARY KEY (refresh_id);


--
-- Name: search_doc search_doc_offering_cd_key; Type: CONSTRAINT; Schema: srch; Owner: -
--

ALTER TABLE ONLY srch.search_doc
    ADD CONSTRAINT search_doc_offering_cd_key UNIQUE (offering_cd);


--
-- Name: search_doc search_doc_pkey; Type: CONSTRAINT; Schema: srch; Owner: -
--

ALTER TABLE ONLY srch.search_doc
    ADD CONSTRAINT search_doc_pkey PRIMARY KEY (offering_id);


--
-- Name: search_weight search_weight_pkey; Type: CONSTRAINT; Schema: srch; Owner: -
--

ALTER TABLE ONLY srch.search_weight
    ADD CONSTRAINT search_weight_pkey PRIMARY KEY (field_cd);


--
-- Name: test_case test_case_pkey; Type: CONSTRAINT; Schema: srch; Owner: -
--

ALTER TABLE ONLY srch.test_case
    ADD CONSTRAINT test_case_pkey PRIMARY KEY (case_cd);


--
-- Name: ix_ai_call; Type: INDEX; Schema: ai; Owner: -
--

CREATE INDEX ix_ai_call ON ai.call_log USING btree (model_cd, called_at);


--
-- Name: ix_app_item_offering; Type: INDEX; Schema: aply; Owner: -
--

CREATE INDEX ix_app_item_offering ON aply.application_item USING btree (offering_id);


--
-- Name: ix_audit_entity; Type: INDEX; Schema: cmm; Owner: -
--

CREATE INDEX ix_audit_entity ON cmm.audit_log USING btree (entity_nm, entity_id);


--
-- Name: ix_event_log; Type: INDEX; Schema: cmm; Owner: -
--

CREATE INDEX ix_event_log ON cmm.event_log USING btree (event_type_cd, event_cd, occurred_at);


--
-- Name: ix_mv_offering; Type: INDEX; Schema: meta; Owner: -
--

CREATE INDEX ix_mv_offering ON meta.metadata_value USING btree (offering_id) WHERE (offering_id IS NOT NULL);


--
-- Name: ix_mv_ver_attr; Type: INDEX; Schema: meta; Owner: -
--

CREATE INDEX ix_mv_ver_attr ON meta.metadata_value USING btree (dataset_version_id, attribute_id);


--
-- Name: ix_dd_public; Type: INDEX; Schema: rsch; Owner: -
--

CREATE INDEX ix_dd_public ON rsch.dataset_document USING btree (dataset_id) WHERE ((verdict_cd)::text = '확인'::text);


--
-- Name: ix_dd_queue; Type: INDEX; Schema: rsch; Owner: -
--

CREATE INDEX ix_dd_queue ON rsch.dataset_document USING btree (verdict_cd, judged_by_cd);


--
-- Name: ix_document_alt_keys; Type: INDEX; Schema: rsch; Owner: -
--

CREATE INDEX ix_document_alt_keys ON rsch.document USING gin (alt_keys);


--
-- Name: ux_document_doi; Type: INDEX; Schema: rsch; Owner: -
--

CREATE UNIQUE INDEX ux_document_doi ON rsch.document USING btree (lower((doi)::text)) WHERE (doi IS NOT NULL);


--
-- Name: ix_refresh_status; Type: INDEX; Schema: srch; Owner: -
--

CREATE INDEX ix_refresh_status ON srch.refresh_run USING btree (status_cd, started_at);


--
-- Name: train_set train_set_model_cd_fkey; Type: FK CONSTRAINT; Schema: ai; Owner: -
--

ALTER TABLE ONLY ai.train_set
    ADD CONSTRAINT train_set_model_cd_fkey FOREIGN KEY (model_cd) REFERENCES ai.model(model_cd);


--
-- Name: application application_cohort_query_id_fkey; Type: FK CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.application
    ADD CONSTRAINT application_cohort_query_id_fkey FOREIGN KEY (cohort_query_id) REFERENCES aply.cohort_query(cohort_query_id);


--
-- Name: application application_design_id_fkey; Type: FK CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.application
    ADD CONSTRAINT application_design_id_fkey FOREIGN KEY (design_id) REFERENCES aply.research_design(design_id);


--
-- Name: application_doc application_doc_application_id_fkey; Type: FK CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.application_doc
    ADD CONSTRAINT application_doc_application_id_fkey FOREIGN KEY (application_id) REFERENCES aply.application(application_id) ON DELETE CASCADE;


--
-- Name: application_doc application_doc_template_cd_fkey; Type: FK CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.application_doc
    ADD CONSTRAINT application_doc_template_cd_fkey FOREIGN KEY (template_cd) REFERENCES aply.doc_template(template_cd);


--
-- Name: application_hist application_hist_application_id_fkey; Type: FK CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.application_hist
    ADD CONSTRAINT application_hist_application_id_fkey FOREIGN KEY (application_id) REFERENCES aply.application(application_id) ON DELETE CASCADE;


--
-- Name: application_item application_item_application_id_fkey; Type: FK CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.application_item
    ADD CONSTRAINT application_item_application_id_fkey FOREIGN KEY (application_id) REFERENCES aply.application(application_id) ON DELETE CASCADE;


--
-- Name: application_item application_item_dataset_version_id_fkey; Type: FK CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.application_item
    ADD CONSTRAINT application_item_dataset_version_id_fkey FOREIGN KEY (dataset_version_id) REFERENCES meta.dataset_version(dataset_version_id);


--
-- Name: application_item application_item_offering_id_fkey; Type: FK CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.application_item
    ADD CONSTRAINT application_item_offering_id_fkey FOREIGN KEY (offering_id) REFERENCES meta.offering(offering_id);


--
-- Name: cohort_dispatch cohort_dispatch_agent_id_fkey; Type: FK CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.cohort_dispatch
    ADD CONSTRAINT cohort_dispatch_agent_id_fkey FOREIGN KEY (agent_id) REFERENCES cmm.agent(agent_id);


--
-- Name: cohort_dispatch cohort_dispatch_cohort_query_id_fkey; Type: FK CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.cohort_dispatch
    ADD CONSTRAINT cohort_dispatch_cohort_query_id_fkey FOREIGN KEY (cohort_query_id) REFERENCES aply.cohort_query(cohort_query_id) ON DELETE CASCADE;


--
-- Name: cohort_query cohort_query_design_id_fkey; Type: FK CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.cohort_query
    ADD CONSTRAINT cohort_query_design_id_fkey FOREIGN KEY (design_id) REFERENCES aply.research_design(design_id);


--
-- Name: doc_edit doc_edit_ai_call_id_fkey; Type: FK CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.doc_edit
    ADD CONSTRAINT doc_edit_ai_call_id_fkey FOREIGN KEY (ai_call_id) REFERENCES ai.call_log(call_id);


--
-- Name: doc_edit doc_edit_app_doc_id_fkey; Type: FK CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.doc_edit
    ADD CONSTRAINT doc_edit_app_doc_id_fkey FOREIGN KEY (app_doc_id) REFERENCES aply.application_doc(app_doc_id) ON DELETE CASCADE;


--
-- Name: research_design research_design_ai_call_id_fkey; Type: FK CONSTRAINT; Schema: aply; Owner: -
--

ALTER TABLE ONLY aply.research_design
    ADD CONSTRAINT research_design_ai_call_id_fkey FOREIGN KEY (ai_call_id) REFERENCES ai.call_log(call_id);


--
-- Name: agent agent_catalog_id_fkey; Type: FK CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.agent
    ADD CONSTRAINT agent_catalog_id_fkey FOREIGN KEY (catalog_id) REFERENCES meta.catalog(catalog_id);


--
-- Name: agent agent_org_id_fkey; Type: FK CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.agent
    ADD CONSTRAINT agent_org_id_fkey FOREIGN KEY (org_id) REFERENCES cmm.organization(org_id);


--
-- Name: code_set code_set_owner_org_id_fkey; Type: FK CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.code_set
    ADD CONSTRAINT code_set_owner_org_id_fkey FOREIGN KEY (owner_org_id) REFERENCES cmm.organization(org_id);


--
-- Name: code_value code_value_code_set_id_fkey; Type: FK CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.code_value
    ADD CONSTRAINT code_value_code_set_id_fkey FOREIGN KEY (code_set_id) REFERENCES cmm.code_set(code_set_id);


--
-- Name: code_value code_value_parent_code_value_id_fkey; Type: FK CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.code_value
    ADD CONSTRAINT code_value_parent_code_value_id_fkey FOREIGN KEY (parent_code_value_id) REFERENCES cmm.code_value(code_value_id);


--
-- Name: org_name org_name_org_id_fkey; Type: FK CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.org_name
    ADD CONSTRAINT org_name_org_id_fkey FOREIGN KEY (org_id) REFERENCES cmm.organization(org_id);


--
-- Name: organization organization_parent_org_id_fkey; Type: FK CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.organization
    ADD CONSTRAINT organization_parent_org_id_fkey FOREIGN KEY (parent_org_id) REFERENCES cmm.organization(org_id);


--
-- Name: organization organization_successor_org_id_fkey; Type: FK CONSTRAINT; Schema: cmm; Owner: -
--

ALTER TABLE ONLY cmm.organization
    ADD CONSTRAINT organization_successor_org_id_fkey FOREIGN KEY (successor_org_id) REFERENCES cmm.organization(org_id);


--
-- Name: attribute attribute_code_set_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.attribute
    ADD CONSTRAINT attribute_code_set_id_fkey FOREIGN KEY (code_set_id) REFERENCES cmm.code_set(code_set_id);


--
-- Name: catalog catalog_parent_catalog_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.catalog
    ADD CONSTRAINT catalog_parent_catalog_id_fkey FOREIGN KEY (parent_catalog_id) REFERENCES meta.catalog(catalog_id);


--
-- Name: catalog catalog_publisher_org_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.catalog
    ADD CONSTRAINT catalog_publisher_org_id_fkey FOREIGN KEY (publisher_org_id) REFERENCES cmm.organization(org_id);


--
-- Name: catalog catalog_theme_code_set_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.catalog
    ADD CONSTRAINT catalog_theme_code_set_id_fkey FOREIGN KEY (theme_code_set_id) REFERENCES cmm.code_set(code_set_id);


--
-- Name: data_element data_element_code_set_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.data_element
    ADD CONSTRAINT data_element_code_set_id_fkey FOREIGN KEY (code_set_id) REFERENCES cmm.code_set(code_set_id);


--
-- Name: data_element data_element_std_code_value_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.data_element
    ADD CONSTRAINT data_element_std_code_value_id_fkey FOREIGN KEY (std_code_value_id) REFERENCES cmm.code_value(code_value_id);


--
-- Name: data_element data_element_table_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.data_element
    ADD CONSTRAINT data_element_table_id_fkey FOREIGN KEY (table_id) REFERENCES meta.data_table(table_id) ON DELETE CASCADE;


--
-- Name: data_table data_table_dataset_version_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.data_table
    ADD CONSTRAINT data_table_dataset_version_id_fkey FOREIGN KEY (dataset_version_id) REFERENCES meta.dataset_version(dataset_version_id) ON DELETE CASCADE;


--
-- Name: data_table data_table_offering_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.data_table
    ADD CONSTRAINT data_table_offering_id_fkey FOREIGN KEY (offering_id) REFERENCES meta.offering(offering_id);


--
-- Name: data_table data_table_source_doc_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.data_table
    ADD CONSTRAINT data_table_source_doc_id_fkey FOREIGN KEY (source_doc_id) REFERENCES meta.source_doc(source_doc_id);


--
-- Name: dataset_match dataset_match_offering_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.dataset_match
    ADD CONSTRAINT dataset_match_offering_id_fkey FOREIGN KEY (offering_id) REFERENCES meta.offering(offering_id);


--
-- Name: dataset_match dataset_match_target_dataset_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.dataset_match
    ADD CONSTRAINT dataset_match_target_dataset_id_fkey FOREIGN KEY (target_dataset_id) REFERENCES meta.dataset(dataset_id);


--
-- Name: dataset dataset_parent_dataset_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.dataset
    ADD CONSTRAINT dataset_parent_dataset_id_fkey FOREIGN KEY (parent_dataset_id) REFERENCES meta.dataset(dataset_id);


--
-- Name: dataset_version dataset_version_batch_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.dataset_version
    ADD CONSTRAINT dataset_version_batch_id_fkey FOREIGN KEY (batch_id) REFERENCES meta.load_batch(batch_id);


--
-- Name: dataset_version dataset_version_dataset_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.dataset_version
    ADD CONSTRAINT dataset_version_dataset_id_fkey FOREIGN KEY (dataset_id) REFERENCES meta.dataset(dataset_id);


--
-- Name: dataset_version dataset_version_profile_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.dataset_version
    ADD CONSTRAINT dataset_version_profile_id_fkey FOREIGN KEY (profile_id) REFERENCES meta.profile(profile_id);


--
-- Name: dataset_version dataset_version_provider_org_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.dataset_version
    ADD CONSTRAINT dataset_version_provider_org_id_fkey FOREIGN KEY (provider_org_id) REFERENCES cmm.organization(org_id);


--
-- Name: feedback feedback_offering_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.feedback
    ADD CONSTRAINT feedback_offering_id_fkey FOREIGN KEY (offering_id) REFERENCES meta.offering(offering_id);


--
-- Name: dataset fk_dataset_current; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.dataset
    ADD CONSTRAINT fk_dataset_current FOREIGN KEY (current_version_id) REFERENCES meta.dataset_version(dataset_version_id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: guide guide_org_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.guide
    ADD CONSTRAINT guide_org_id_fkey FOREIGN KEY (org_id) REFERENCES cmm.organization(org_id);


--
-- Name: metadata_value metadata_value_attribute_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.metadata_value
    ADD CONSTRAINT metadata_value_attribute_id_fkey FOREIGN KEY (attribute_id) REFERENCES meta.attribute(attribute_id);


--
-- Name: metadata_value metadata_value_code_value_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.metadata_value
    ADD CONSTRAINT metadata_value_code_value_id_fkey FOREIGN KEY (code_value_id) REFERENCES cmm.code_value(code_value_id);


--
-- Name: metadata_value metadata_value_dataset_version_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.metadata_value
    ADD CONSTRAINT metadata_value_dataset_version_id_fkey FOREIGN KEY (dataset_version_id) REFERENCES meta.dataset_version(dataset_version_id) ON DELETE CASCADE;


--
-- Name: metadata_value metadata_value_evidence_doc_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.metadata_value
    ADD CONSTRAINT metadata_value_evidence_doc_id_fkey FOREIGN KEY (evidence_doc_id) REFERENCES meta.source_doc(source_doc_id);


--
-- Name: metadata_value metadata_value_offering_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.metadata_value
    ADD CONSTRAINT metadata_value_offering_id_fkey FOREIGN KEY (offering_id) REFERENCES meta.offering(offering_id);


--
-- Name: metadata_value metadata_value_org_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.metadata_value
    ADD CONSTRAINT metadata_value_org_id_fkey FOREIGN KEY (org_id) REFERENCES cmm.organization(org_id);


--
-- Name: offering offering_catalog_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.offering
    ADD CONSTRAINT offering_catalog_id_fkey FOREIGN KEY (catalog_id) REFERENCES meta.catalog(catalog_id);


--
-- Name: offering offering_dataset_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.offering
    ADD CONSTRAINT offering_dataset_id_fkey FOREIGN KEY (dataset_id) REFERENCES meta.dataset(dataset_id);


--
-- Name: offering offering_guide_cd_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.offering
    ADD CONSTRAINT offering_guide_cd_fkey FOREIGN KEY (guide_cd) REFERENCES meta.guide(guide_cd);


--
-- Name: profile_attribute profile_attribute_attribute_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.profile_attribute
    ADD CONSTRAINT profile_attribute_attribute_id_fkey FOREIGN KEY (attribute_id) REFERENCES meta.attribute(attribute_id);


--
-- Name: profile_attribute profile_attribute_profile_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.profile_attribute
    ADD CONSTRAINT profile_attribute_profile_id_fkey FOREIGN KEY (profile_id) REFERENCES meta.profile(profile_id);


--
-- Name: profile profile_owner_org_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.profile
    ADD CONSTRAINT profile_owner_org_id_fkey FOREIGN KEY (owner_org_id) REFERENCES cmm.organization(org_id);


--
-- Name: quality_result quality_result_dataset_version_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.quality_result
    ADD CONSTRAINT quality_result_dataset_version_id_fkey FOREIGN KEY (dataset_version_id) REFERENCES meta.dataset_version(dataset_version_id) ON DELETE CASCADE;


--
-- Name: quality_result quality_result_element_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.quality_result
    ADD CONSTRAINT quality_result_element_id_fkey FOREIGN KEY (element_id) REFERENCES meta.data_element(element_id);


--
-- Name: quality_result quality_result_table_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.quality_result
    ADD CONSTRAINT quality_result_table_id_fkey FOREIGN KEY (table_id) REFERENCES meta.data_table(table_id);


--
-- Name: source_doc source_doc_batch_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.source_doc
    ADD CONSTRAINT source_doc_batch_id_fkey FOREIGN KEY (batch_id) REFERENCES meta.load_batch(batch_id);


--
-- Name: source_doc source_doc_org_id_fkey; Type: FK CONSTRAINT; Schema: meta; Owner: -
--

ALTER TABLE ONLY meta.source_doc
    ADD CONSTRAINT source_doc_org_id_fkey FOREIGN KEY (org_id) REFERENCES cmm.organization(org_id);


--
-- Name: dataset_document dataset_document_dataset_id_fkey; Type: FK CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.dataset_document
    ADD CONSTRAINT dataset_document_dataset_id_fkey FOREIGN KEY (dataset_id) REFERENCES meta.dataset(dataset_id);


--
-- Name: dataset_document dataset_document_document_id_fkey; Type: FK CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.dataset_document
    ADD CONSTRAINT dataset_document_document_id_fkey FOREIGN KEY (document_id) REFERENCES rsch.document(document_id);


--
-- Name: dataset_document dataset_document_offering_id_fkey; Type: FK CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.dataset_document
    ADD CONSTRAINT dataset_document_offering_id_fkey FOREIGN KEY (offering_id) REFERENCES meta.offering(offering_id);


--
-- Name: dataset_document dataset_document_query_id_fkey; Type: FK CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.dataset_document
    ADD CONSTRAINT dataset_document_query_id_fkey FOREIGN KEY (query_id) REFERENCES rsch.search_query(query_id);


--
-- Name: document_author document_author_document_id_fkey; Type: FK CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.document_author
    ADD CONSTRAINT document_author_document_id_fkey FOREIGN KEY (document_id) REFERENCES rsch.document(document_id) ON DELETE CASCADE;


--
-- Name: document_author document_author_org_id_fkey; Type: FK CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.document_author
    ADD CONSTRAINT document_author_org_id_fkey FOREIGN KEY (org_id) REFERENCES cmm.organization(org_id);


--
-- Name: document_author document_author_researcher_id_fkey; Type: FK CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.document_author
    ADD CONSTRAINT document_author_researcher_id_fkey FOREIGN KEY (researcher_id) REFERENCES rsch.researcher(researcher_id);


--
-- Name: researcher_rule researcher_rule_document_id_fkey; Type: FK CONSTRAINT; Schema: rsch; Owner: -
--

ALTER TABLE ONLY rsch.researcher_rule
    ADD CONSTRAINT researcher_rule_document_id_fkey FOREIGN KEY (document_id) REFERENCES rsch.document(document_id);


--
-- Name: search_doc search_doc_dataset_id_fkey; Type: FK CONSTRAINT; Schema: srch; Owner: -
--

ALTER TABLE ONLY srch.search_doc
    ADD CONSTRAINT search_doc_dataset_id_fkey FOREIGN KEY (dataset_id) REFERENCES meta.dataset(dataset_id);


--
-- Name: search_doc search_doc_offering_id_fkey; Type: FK CONSTRAINT; Schema: srch; Owner: -
--

ALTER TABLE ONLY srch.search_doc
    ADD CONSTRAINT search_doc_offering_id_fkey FOREIGN KEY (offering_id) REFERENCES meta.offering(offering_id);


--
-- PostgreSQL database dump complete
--




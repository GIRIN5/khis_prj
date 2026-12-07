-- ※ 2026-12-07 V0011(DB 표준화) 이후 이 파일은 예전 이름(cmm · meta · 예전 컬럼명) 기준이라 다시 실행하지 말 것.
--   지금 함수 · 프로시저 정의는 db/migrations/V0011__DB표준화_공통표준.sql (7번) 과 DB 자체가 기준.
-- =====================================================================
-- 검색 전체 흐름을 DB 함수 하나로 (11/24) — 포털 검색과 검색 시험이 같은 함수를 씀
--   ① 모든 단어 포함 (hdp.search_lv1)
--   0건이면 「1차오픈 시스템구성 설명서」 4쪽 ⑥ 순서대로 넓힘 (11/24 결정: 자료대로)
--   ② 하나라도 포함 (일부 일치)
--   ③ 그래도 0건이면 조사·끝말 떼고 하나라도 포함 (hdp.strip_suffix)
--   ④ 기관 줄임말 — 평소 검색에서 이미 표준명·별칭(cmm.org_name)으로 찾으므로 별도 단계 없음 (차이 기록 D-03)
--   ※ 넓혀 찾기 방식 개선(드문 단어 필수 등)은 연구 보류 — 바꿀 때는 이 파일만 고치고 시험으로 확인
-- =====================================================================
CREATE OR REPLACE FUNCTION hdp.strip_suffix(p_q TEXT) RETURNS TEXT
LANGUAGE plpgsql IMMUTABLE AS $$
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
END $$;
COMMENT ON FUNCTION hdp.strip_suffix(TEXT) IS '0건일 때 넓혀 찾기 ②: 단어 끝 조사(3글자 이상 단어만)와 일반 끝말(데이터·자료·DB·정보·현황) 떼기';

DROP FUNCTION IF EXISTS hdp.search_full(TEXT);
CREATE OR REPLACE FUNCTION hdp.search_full(p_q TEXT)
RETURNS TABLE (offering_cd VARCHAR, title VARCHAR, org_nm VARCHAR, score NUMERIC, matched TEXT[], same_data_cnt INT,
               relax_cd VARCHAR, used_q TEXT)
LANGUAGE plpgsql STABLE AS $$
DECLARE v_q TEXT := lower(trim(regexp_replace(coalesce(p_q, ''), '\s+', ' ', 'g'))); v_q2 TEXT;
BEGIN
  IF v_q = '' THEN RETURN; END IF;
  RETURN QUERY SELECT s.offering_cd, s.title, s.org_nm, s.score, s.matched, s.same_data_cnt, NULL::VARCHAR, v_q
               FROM hdp.search_lv1(v_q) s;
  IF FOUND THEN RETURN; END IF;
  RETURN QUERY SELECT s.offering_cd, s.title, s.org_nm, s.score, s.matched, s.same_data_cnt, '일부일치'::VARCHAR, v_q
               FROM hdp.search_lv1(v_q, TRUE) s;
  IF FOUND THEN RETURN; END IF;
  v_q2 := hdp.strip_suffix(v_q);
  IF v_q2 <> v_q THEN
    RETURN QUERY SELECT s.offering_cd, s.title, s.org_nm, s.score, s.matched, s.same_data_cnt, '끝말제거'::VARCHAR, v_q2
                 FROM hdp.search_lv1(v_q2, TRUE) s;
  END IF;
END $$;
COMMENT ON FUNCTION hdp.search_full(TEXT) IS '포털 데이터셋 검색 전체 흐름 (모든 단어 → 0건이면 하나라도 → 끝말 떼고 하나라도, 설명서 4쪽 ⑥ 순서). relax_cd: NULL=넓히지 않음 / 일부일치 / 끝말제거, used_q: 실제로 찾은 검색어. 검색 시험(eval_tests)도 이 함수로 채점 (11/24)';

CREATE OR REPLACE FUNCTION hdp.eval_tests()
RETURNS TABLE (case_cd VARCHAR, is_blocking BOOLEAN, actual_cnt INT, actual_cds TEXT[], is_pass BOOLEAN)
LANGUAGE sql STABLE AS $$
SELECT c.case_cd, c.is_blocking, r.cnt, r.cds,
       r.cnt = c.expected_cnt AND (c.expected_cds IS NULL OR (r.cds @> c.expected_cds AND c.expected_cds @> r.cds))
FROM srch.test_case c
CROSS JOIN LATERAL (SELECT count(*)::int cnt, coalesce(array_agg(s.offering_cd::text ORDER BY s.offering_cd), '{}') cds FROM hdp.search_full(c.query_txt) s) r
WHERE c.is_active
ORDER BY c.case_cd;
$$;
COMMENT ON FUNCTION hdp.eval_tests() IS '시험 채점만 (기록 없음) — 포털과 같은 hdp.search_full 로 케이스별 실제 결과와 통과 여부 (0건 넓혀 찾기 포함, 11/24)';

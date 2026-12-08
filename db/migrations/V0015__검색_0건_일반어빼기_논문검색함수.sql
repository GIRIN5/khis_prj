-- V0015 검색 0건 처리 변경 · 논문 검색 DB 함수 (2026-12-08)
--   1) 데이터셋 검색(hdp.search_full): 0건일 때 넓히기 '하나라도 → 끝말 떼고 하나라도'를 없애고, '일반어 빼고 다시 모두 포함' 한 단계만
--      근거: 11/24 비교에서 '하나라도'는 흔한 단어(환자 214 · 영상 102 · 관리 87건)로 결과가 폭주 (docs/보완목록.md 1-2)
--      조사 떼기는 '상기도 → 상기(임상기록에 걸림)'처럼 단어를 깎아서 하지 않음 (형태소 분석기는 오픈 후 개선)
--      결과가 적을 때(5건 미만)는 백엔드가 의미검색으로 '비슷한 데이터셋'을 따로 보여 줌 — 본 결과에는 섞지 않음
--   2) 일반어 빼기(hdp.drop_generic): 띄어 쓴 낱말이 통째로 데이터 · 자료 · 정보 · 현황 · 관련 이면 뺌.
--      붙어 있는 말(당뇨데이터)은 손대지 않음. 빼고 나서 남는 낱말이 없으면 빼지 않음
--   3) 논문 검색(hdp.search_ltrt · hdp.search_ltrt_full): 연구정보 탭 · 대화형 AI 검색이 같이 씀. 데이터셋 검색과 같은 틀
--      대상: 공개 논문 (판정 '확인' + 반려 아님 + 철회 아님)
--      칸 · 점수: 제목(국 · 영) 5 / 사용 데이터 4 / 키워드 4 / 초록 · 한 줄 요약 2
--        사용 데이터 = 그 논문이 쓴 데이터셋의 검색 글(데이터셋 검색과 같은 글: 제목 · 기관과 별칭 · 키워드 · 설명 · 그 밖)에 낱말이 있음
--      낱말이 모두 어딘가에 있으면 결과. 영어 검색어(p_en, AI 번역)가 있으면 제목 · 초록 영어 전문검색에 맞는 것도 결과 (제목 3 · 초록 1점)
--      0건이면 데이터셋과 같이 일반어 빼고 한 번 더
--   4) 검색 시험 TC-R03('당뇨 코호트' 19건)은 예전 '하나라도' 단계 기준이라 기대값을 0건으로 바꿈

CREATE OR REPLACE FUNCTION hdp.drop_generic(p_q TEXT) RETURNS TEXT
LANGUAGE sql IMMUTABLE AS $$
  WITH t AS (SELECT w, ord FROM unnest(regexp_split_to_array(lower(trim(coalesce(p_q, ''))), '\s+')) WITH ORDINALITY AS u(w, ord) WHERE w <> ''),
       k AS (SELECT w, ord FROM t WHERE w NOT IN ('데이터', '자료', '정보', '현황', '관련'))
  SELECT CASE WHEN EXISTS (SELECT 1 FROM k) THEN (SELECT string_agg(w, ' ' ORDER BY ord) FROM k)
              ELSE (SELECT string_agg(w, ' ' ORDER BY ord) FROM t) END
$$;
COMMENT ON FUNCTION hdp.drop_generic(TEXT) IS '0건일 때 일반어 빼기: 띄어 쓴 낱말이 통째로 데이터·자료·정보·현황·관련이면 뺌 (남는 낱말이 없으면 그대로)';

CREATE OR REPLACE FUNCTION hdp.search_full(p_q TEXT)
RETURNS TABLE(offering_cd VARCHAR, title VARCHAR, org_nm VARCHAR, score NUMERIC, matched TEXT[], same_data_cnt INTEGER, relax_cd VARCHAR, used_q TEXT)
LANGUAGE plpgsql STABLE AS $$
DECLARE v_q TEXT := lower(trim(regexp_replace(coalesce(p_q, ''), '\s+', ' ', 'g'))); v_q2 TEXT;
BEGIN
  IF v_q = '' THEN RETURN; END IF;
  RETURN QUERY SELECT s.offering_cd, s.title, s.org_nm, s.score, s.matched, s.same_data_cnt, NULL::VARCHAR, v_q
               FROM hdp.search_lv1(v_q) s;
  IF FOUND THEN RETURN; END IF;
  v_q2 := hdp.drop_generic(v_q);
  IF v_q2 <> v_q THEN
    RETURN QUERY SELECT s.offering_cd, s.title, s.org_nm, s.score, s.matched, s.same_data_cnt, '일반어제외'::VARCHAR, v_q2
                 FROM hdp.search_lv1(v_q2) s;
  END IF;
END $$;
COMMENT ON FUNCTION hdp.search_full(TEXT) IS '데이터셋 검색 전체 흐름 (12/8 V0015): ① 모든 낱말 포함 → 0건이면 ② 일반어 빼고 모든 낱말 포함. 포털 검색과 검색 시험이 같이 씀';

CREATE OR REPLACE FUNCTION hdp.search_ltrt(p_q TEXT, p_en TEXT DEFAULT NULL)
RETURNS TABLE(ltrt_sn BIGINT, score NUMERIC, matched TEXT[])
LANGUAGE sql STABLE AS $$
  WITH toks AS (SELECT DISTINCT t FROM unnest(regexp_split_to_array(lower(trim(coalesce(p_q, ''))), '\s+')) t WHERE t <> ''),
  pub AS (SELECT DISTINCT dp.ltrt_sn, dp.datst_sn FROM hdp.datst_ltrt dp JOIN hdp.ltrt p ON p.ltrt_sn = dp.ltrt_sn
           WHERE dp.jgmt_cd = '확인' AND coalesce(dp.aprv_cd, '') <> '반려' AND NOT (p.rcntt_yn = 'Y')),
  -- 데이터셋 검색 글 (hdp.search_lv1 의 '그 밖' 칸과 같은 글 + 기관 별칭)
  dtxt AS (SELECT s.datst_sn,
             lower(concat_ws(' ', s.pvsn_cd, s.inst_nm, s.ttl, s.pvsn_type_cd, array_to_string(s.kywd_list, ', '), s.clct_prd_cn, s.rmrk_cn,
                             s.expln_cn, s.artcl_info_cn, s.tbl_nm_cn, array_to_string(s.clct_yr_list, ' '),
                             (SELECT string_agg(n.inst_nm, ' ') FROM hdp.inst_nm_list n WHERE n.inst_sn = s.inst_sn AND n.srch_use_yn = 'Y'))) f
           FROM hdp.srch_doc s),
  dtxt2 AS (SELECT datst_sn, f || ' ' || regexp_replace(f, '\s+', '', 'g') f FROM dtxt),
  pds AS (SELECT DISTINCT k.t, pb.ltrt_sn FROM toks k JOIN dtxt2 d ON strpos(d.f, k.t) > 0 JOIN pub pb ON pb.datst_sn = d.datst_sn),
  pp AS (SELECT DISTINCT p.ltrt_sn,
                lower(coalesce(p.ttl, '') || ' ' || coalesce(p.eng_ttl, '')) f_title,
                lower(coalesce(array_to_string(p.kywd_list, ' '), '')) f_kw,
                lower(coalesce(p.abst_cn, '') || ' ' || coalesce(p.smry_cn, '')) f_abs,
                coalesce(p.ttl, '') || ' ' || coalesce(p.eng_ttl, '') en_title,
                coalesce(p.abst_cn, '') en_abs
           FROM hdp.ltrt p WHERE p.ltrt_sn IN (SELECT ltrt_sn FROM pub)),
  x AS (SELECT pp.ltrt_sn, k.t,
               CASE WHEN strpos(pp.f_title, k.t) > 0 THEN 'title'
                    WHEN pd.ltrt_sn IS NOT NULL THEN 'dataset'
                    WHEN strpos(pp.f_kw, k.t) > 0 THEN 'keywords'
                    WHEN strpos(pp.f_abs, k.t) > 0 THEN 'abstract' END fld
          FROM pp CROSS JOIN toks k
          LEFT JOIN pds pd ON pd.t = k.t AND pd.ltrt_sn = pp.ltrt_sn),      -- 논문 × 낱말마다 찾지 않고 한 번에 묶음 (12/8 속도)
  ko AS (SELECT x.ltrt_sn,
                sum(CASE x.fld WHEN 'title' THEN 5 WHEN 'dataset' THEN 4 WHEN 'keywords' THEN 4 WHEN 'abstract' THEN 2 ELSE 0 END)::numeric sc,
                array_agg(DISTINCT x.fld) FILTER (WHERE x.fld IS NOT NULL) fl
           FROM x GROUP BY x.ltrt_sn
          HAVING count(*) FILTER (WHERE x.fld IS NULL) = 0),
  en AS (SELECT pp.ltrt_sn,
                (CASE WHEN to_tsvector('simple', pp.en_title) @@ q.tq THEN 3 ELSE 1 END)::numeric sc
           FROM pp, (SELECT websearch_to_tsquery('simple', p_en) tq) q
          WHERE nullif(trim(coalesce(p_en, '')), '') IS NOT NULL AND lower(trim(p_en)) <> lower(trim(coalesce(p_q, '')))
            AND to_tsvector('simple', pp.en_title || ' ' || pp.en_abs) @@ q.tq)
  SELECT u.ltrt_sn, sum(u.sc), array_remove(array_agg(DISTINCT f), NULL)
    FROM (SELECT ko.ltrt_sn, ko.sc, unnest(ko.fl) f FROM ko
          UNION ALL SELECT en.ltrt_sn, en.sc, 'english' FROM en) u
   GROUP BY u.ltrt_sn
$$;
COMMENT ON FUNCTION hdp.search_ltrt(TEXT, TEXT) IS '논문 검색 (12/8 V0015): 공개 논문 중 낱말이 모두 제목·사용 데이터·키워드·초록/요약 어딘가에 있는 것 + 영어 검색어(p_en) 전문검색에 맞는 것. 점수 제목5·사용데이터4·키워드4·초록2, 영어 제목3·초록1';

CREATE OR REPLACE FUNCTION hdp.search_ltrt_full(p_q TEXT, p_en TEXT DEFAULT NULL)
RETURNS TABLE(ltrt_sn BIGINT, score NUMERIC, matched TEXT[], relax_cd VARCHAR, used_q TEXT)
LANGUAGE plpgsql STABLE AS $$
DECLARE v_q TEXT := lower(trim(regexp_replace(coalesce(p_q, ''), '\s+', ' ', 'g'))); v_q2 TEXT;
BEGIN
  IF v_q = '' THEN RETURN; END IF;
  RETURN QUERY SELECT s.ltrt_sn, s.score, s.matched, NULL::VARCHAR, v_q FROM hdp.search_ltrt(v_q, p_en) s;
  IF FOUND THEN RETURN; END IF;
  v_q2 := hdp.drop_generic(v_q);
  IF v_q2 <> v_q THEN
    RETURN QUERY SELECT s.ltrt_sn, s.score, s.matched, '일반어제외'::VARCHAR, v_q2 FROM hdp.search_ltrt(v_q2, p_en) s;
  END IF;
END $$;
COMMENT ON FUNCTION hdp.search_ltrt_full(TEXT, TEXT) IS '논문 검색 전체 흐름 (12/8 V0015): ① 모든 낱말 → 0건이면 ② 일반어 빼고 모든 낱말. 연구정보 탭 · 대화형 AI 검색이 같이 씀';

UPDATE hdp.srch_test_case
   SET expt_nocs = 0,
       rmrk_cn = concat_ws(' / ', nullif(rmrk_cn, ''), '12/8 V0015: 0건 넓히기(하나라도) 폐지로 기대값 19 → 0 (결과가 적으면 화면이 비슷한 데이터셋을 따로 보여 줌)')
 WHERE test_case_cd = 'TC-R03' AND srwrd_cn = '당뇨 코호트' AND expt_nocs = 19;

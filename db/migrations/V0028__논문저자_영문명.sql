-- V0028 논문 저자의 영문 이름 칸 추가 + 논문 검색에서 영문 이름도 찾기 (2026-12-29)
--   KCI 논문은 저자가 국문 이름만 있어 영문 이름으로 찾을 수 없었음 → KCI Open API 의 영문 이름을 새 칸에 담음
ALTER TABLE hdp.rsch_ltrt_aut ADD COLUMN IF NOT EXISTS aut_eng_nm varchar(300);
COMMENT ON COLUMN hdp.rsch_ltrt_aut.aut_eng_nm IS '저자 영문명 — 국문 이름 저자만 (KCI Open API)';

CREATE OR REPLACE FUNCTION hdp.search_ltrt(p_q text, p_en text DEFAULT NULL::text)
 RETURNS TABLE(ltrt_sn bigint, score numeric, matched text[])
 LANGUAGE sql
 STABLE
AS $function$
  WITH toks AS (SELECT DISTINCT t FROM unnest(regexp_split_to_array(lower(trim(coalesce(p_q, ''))), '\s+')) t WHERE t <> ''),
  pub AS (SELECT DISTINCT dp.ltrt_sn, dp.datst_sn FROM hdp.rsch_datst_ltrt dp JOIN hdp.rsch_ltrt p ON p.ltrt_sn = dp.ltrt_sn
           WHERE dp.jgmt_cd = '확인' AND coalesce(dp.aprv_cd, '') <> '반려' AND NOT (p.rcntt_yn = 'Y')),
  -- 데이터셋 검색 글 (hdp.search_lv1 의 '그 밖' 칸과 같은 글 + 기관 별칭)
  dtxt AS (SELECT s.datst_sn,
             lower(concat_ws(' ', s.pvsn_cd, s.inst_nm, s.ttl, s.pvsn_type_cd, array_to_string(s.kywd_list, ', '), s.clct_prd_cn, s.rmrk_cn,
                             s.expln_cn, s.artcl_info_cn, s.tbl_nm_cn, array_to_string(s.clct_yr_list, ' '),
                             (SELECT string_agg(n.inst_nm, ' ') FROM hdp.com_inst_nm_list n WHERE n.inst_sn = s.inst_sn AND n.srch_use_yn = 'Y'))) f
           FROM hdp.srch_doc s),
  dtxt2 AS (SELECT datst_sn, f || ' ' || regexp_replace(f, '\s+', '', 'g') f FROM dtxt),
  pds AS (SELECT DISTINCT k.t, pb.ltrt_sn FROM toks k JOIN dtxt2 d ON strpos(d.f, k.t) > 0 JOIN pub pb ON pb.datst_sn = d.datst_sn),
  pp AS (SELECT DISTINCT p.ltrt_sn,
                lower(coalesce(p.ttl, '') || ' ' || coalesce(p.eng_ttl, '')) f_title,
                lower(coalesce(array_to_string(p.kywd_list, ' '), '')) f_kw,
                lower(coalesce(p.abst_cn, '') || ' ' || coalesce(p.smry_cn, '')) f_abs,
                coalesce(p.ttl, '') || ' ' || coalesce(p.eng_ttl, '') en_title,
                coalesce(p.abst_cn, '') en_abs
           FROM hdp.rsch_ltrt p WHERE p.ltrt_sn IN (SELECT ltrt_sn FROM pub)),
  -- 저자 (V0027): 한글은 이름 전체가 같을 때, 영문은 이름 속 낱말이 같을 때 (V0028: 국문 저자의 영문 이름도 같이 봄)
  pau AS (SELECT DISTINCT k.t, a.ltrt_sn, a.aut_seq FROM toks k
            JOIN hdp.rsch_ltrt_aut a ON lower(a.whol_nm) = k.t OR (k.t !~ '[가-힣]' AND k.t = ANY (regexp_split_to_array(lower(concat_ws(' ', a.whol_nm, a.aut_eng_nm)), '[\s,]+')))
           WHERE length(k.t) >= 2),
  pat AS (SELECT DISTINCT t, ltrt_sn FROM pau),
  -- 저자에서 찾은 낱말이 여럿이면 한 사람 이름 안에 다 있어야 함
  pa1 AS (SELECT DISTINCT c.ltrt_sn FROM (SELECT ltrt_sn, aut_seq, count(*) n FROM pau GROUP BY 1, 2) c
            JOIN (SELECT ltrt_sn, count(*) n FROM pat GROUP BY 1) m ON m.ltrt_sn = c.ltrt_sn AND m.n = c.n),
  x AS (SELECT pp.ltrt_sn, k.t,
               CASE WHEN strpos(pp.f_title, k.t) > 0 THEN 'title'
                    WHEN pd.ltrt_sn IS NOT NULL THEN 'dataset'
                    WHEN strpos(pp.f_kw, k.t) > 0 THEN 'keywords'
                    WHEN pa.ltrt_sn IS NOT NULL THEN 'author'
                    WHEN strpos(pp.f_abs, k.t) > 0 THEN 'abstract'  END fld
          FROM pp CROSS JOIN toks k
          LEFT JOIN pds pd ON pd.t = k.t AND pd.ltrt_sn = pp.ltrt_sn
          LEFT JOIN (SELECT p2.t, p2.ltrt_sn FROM pat p2 JOIN pa1 USING (ltrt_sn)) pa ON pa.t = k.t AND pa.ltrt_sn = pp.ltrt_sn),      -- 논문 × 낱말마다 찾지 않고 한 번에 묶음 (12/8 속도)
  ko AS (SELECT x.ltrt_sn,
                sum(CASE x.fld WHEN 'title' THEN 5 WHEN 'dataset' THEN 4 WHEN 'keywords' THEN 4 WHEN 'author' THEN 4 WHEN 'abstract' THEN 2 ELSE 0 END)::numeric sc,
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
$function$;

COMMENT ON FUNCTION hdp.search_ltrt(TEXT, TEXT) IS '논문 검색: 공개 논문 중 낱말이 모두 제목·사용 데이터·키워드·저자·초록/요약 어딘가에 있는 것 + 영어 검색어(p_en) 전문검색에 걸린 것. 저자는 V0027(12/23), 저자 영문 이름은 V0028(12/29)에서 추가';

-- 검색 0건 규칙 바꾸기 전 · 후 건수 비교 (12/8) — V0015 를 적용하기 "전"에 이 PC DB 에서 실행
--   검색어: 실제 검색 기록(evt_log 'SEARCH') + 검색 시험 문항 + 일반어 · 조사 예시
--   지금   = 지금 함수(모든 낱말 → 하나라도 → 끝말 떼고 하나라도)
--   바꾼뒤 = V0015 규칙(모든 낱말 → 0건이면 일반어 빼고 모든 낱말)
--   위쪽에 '지금 ≠ 바꾼뒤' 인 것부터 나옴. 바꾼뒤가 0 이고 지금이 크면 → 예전엔 '하나라도'로 넓혀 보이던 것 (새 화면에선 0건 + 비슷한 데이터셋)
SELECT * FROM (
  SELECT q AS 검색어,
         (SELECT count(*) FROM hdp.search_full(q)) AS 지금,
         (SELECT min(relax_cd) FROM hdp.search_full(q)) AS 지금_넓히기,
         (SELECT count(*) FROM hdp.search_lv1(q)) AS 모든낱말,
         CASE WHEN (SELECT count(*) FROM hdp.search_lv1(q)) > 0 THEN (SELECT count(*) FROM hdp.search_lv1(q))
              WHEN g IS NOT NULL AND g <> q THEN (SELECT count(*) FROM hdp.search_lv1(g)) ELSE 0 END AS 바꾼뒤,
         CASE WHEN (SELECT count(*) FROM hdp.search_lv1(q)) = 0 AND g IS NOT NULL AND g <> q THEN g END AS 일반어뺀_검색어
    FROM (SELECT q, (SELECT string_agg(w, ' ' ORDER BY o) FROM unnest(regexp_split_to_array(q, '\s+')) WITH ORDINALITY u(w, o)
                      WHERE w NOT IN ('데이터', '자료', '정보', '현황', '관련')) g
            FROM (SELECT DISTINCT lower(trim(regexp_replace(srwrd_cn, '\s+', ' ', 'g'))) q FROM hdp.com_evt_log
                   WHERE evt_cd = 'SEARCH' AND trim(coalesce(srwrd_cn, '')) <> ''
                  UNION SELECT lower(trim(srwrd_cn)) FROM hdp.srch_test_case WHERE use_yn = 'Y'
                  UNION SELECT unnest(ARRAY['당뇨 데이터', '당뇨 코호트', '건강검진 자료', '암 관련', '심뇌혈관 db', '국민건강영양조사 현황', '흡연자의 골밀도'])) a) b
) z
ORDER BY (지금 <> 바꾼뒤) DESC, 지금 - 바꾼뒤 DESC, 검색어;

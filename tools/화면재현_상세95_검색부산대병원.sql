/*==============================================================================
-- 화면 그대로 재현하는 쿼리
--   (1) 데이터셋 상세   http://127.0.0.1:5173/#/dataset/95?o=95       (위암 데이터 · 국민건강보험공단 · 보빅 DS-059)
--   (2) 데이터셋 검색   http://127.0.0.1:5173/#/search?tab=dataset&q=부산대병원
--------------------------------------------------------------------------------
-- 사용 방법     : 각 쿼리 맨 위 WITH P 의 값만 바꾸면 다른 데이터셋 · 검색어도 같은 방식으로 나옴
--                 DATASET_ID = 주소의 /dataset/뒤 숫자,  OFFERING_ID = 주소의 ?o= 뒤 숫자
--------------------------------------------------------------------------------
-- 최초작성일     : 20261119
-- 최초작성자     : 이강산
-- 변경이력       : 20261119.최초작성
==============================================================================*/


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_DTL95_001
-- 화면           : 데이터셋 상세 > 상단 (배지 · 제목 · 기관 · 숫자 4개)
-- API            : GET /api/v2/datasets/95?offering_id=95
-- Source-Table   : META.DATASET, META.DATASET_VERSION, META.OFFERING, META.METADATA_VALUE,
--                  META.ATTRIBUTE, CMM.ORGANIZATION, RSCH.DATASET_DOCUMENT, RSCH.DOCUMENT
--------------------------------------------------------------------------------
-- Local 파라미터 : P.DATASET_ID = 95, P.OFFERING_ID = 95
--------------------------------------------------------------------------------
-- 개요           : 값은 속성마다 '이 창구가 쓴 값' 우선, 없으면 '공통 대표값'
--                  예상 결과: 공공 · 보빅 · 위암 데이터 · 국민건강보험공단 · 2015 ~ 2024 · - · 연 1회 · 11편
------------------------------------------------------------------------------*/
WITH P AS (SELECT 95 AS DATASET_ID, 95 AS OFFERING_ID)
   , V AS (                                                       -- 화면에 쓰는 값 (창구 값 우선 → 공통 대표값)
SELECT A.ATTR_CD
     , COALESCE(CV.CODE_NM, OG.ORG_NM, M.VALUE_TXT, TRIM(TRAILING '.' FROM TRIM(TRAILING '0' FROM M.VALUE_NUM::TEXT)),
                M.VALUE_DT::TEXT || COALESCE(' ~ ' || M.VALUE_END_DT::TEXT, ''), M.VALUE_URI)
                                      AS VALUE
     , M.VALUE_NO
     , DENSE_RANK() OVER (PARTITION BY M.ATTRIBUTE_ID
                          ORDER BY CASE WHEN M.OFFERING_ID = P.OFFERING_ID THEN 1 ELSE 2 END)
                                      AS PICK
FROM P
INNER JOIN
      META.DATASET                    D                           -- 데이터셋
                                      ON D.DATASET_ID = P.DATASET_ID
INNER JOIN
      META.METADATA_VALUE             M                           -- 메타데이터 값 (현재 버전)
                                      ON M.DATASET_VERSION_ID = D.CURRENT_VERSION_ID
INNER JOIN
      META.ATTRIBUTE                  A                           -- 속성 정의
                                      ON A.ATTRIBUTE_ID = M.ATTRIBUTE_ID
LEFT JOIN
      CMM.CODE_VALUE                  CV                          -- 코드값이면 코드 이름
                                      ON CV.CODE_VALUE_ID = M.CODE_VALUE_ID
LEFT JOIN
      CMM.ORGANIZATION                OG                          -- 기관값이면 기관 이름
                                      ON OG.ORG_ID = M.ORG_ID
WHERE 1=1
AND (M.OFFERING_ID = P.OFFERING_ID OR (M.OFFERING_ID IS NULL AND M.IS_PREFERRED))
AND COALESCE(M.VALUE_TXT, M.VALUE_NUM::TEXT, M.VALUE_DT::TEXT, M.VALUE_URI, M.CODE_VALUE_ID::TEXT, M.ORG_ID::TEXT) IS NOT NULL
)
SELECT D.CATEGORY_CD                  AS CATEGORY                 ---배지: 구분
     , CASE C.CHANNEL_CD WHEN '의데중' THEN '의료데이터 중심병원' WHEN '보빅' THEN '보건의료 빅데이터 플랫폼'
                 WHEN '공공직접' THEN '공공기관 직접 제공' WHEN 'Agent' THEN '협력 병원(CDM)' ELSE C.CHANNEL_CD END
                                      AS CHANNEL                  ---배지: 제공 창구
     , (SELECT VALUE FROM V WHERE ATTR_CD = 'DS_TITLE' AND PICK = 1 ORDER BY VALUE_NO LIMIT 1)
                                      AS TITLE                    ---제목
     , OG.ORG_NM                      AS PROVIDER                 ---제공 기관
     , REGEXP_REPLACE((SELECT VALUE FROM V WHERE ATTR_CD = 'DS_TEMPORAL' AND PICK = 1 ORDER BY VALUE_NO LIMIT 1), '-\d\d-\d\d', '', 'g')
                                      AS PERIOD                   ---수집 기간
     , COALESCE((SELECT VALUE FROM V WHERE ATTR_CD = 'HDP_PATIENT_TXT' AND PICK = 1 ORDER BY VALUE_NO LIMIT 1),
                (SELECT VALUE || '명' FROM V WHERE ATTR_CD = 'DS_NUMBEROFUNIQUEINDIVIDUALS' AND PICK = 1 ORDER BY VALUE_NO LIMIT 1), '-')
                                      AS PERSONS                  ---대상자 수
     , COALESCE((SELECT VALUE FROM V WHERE ATTR_CD = 'HDP_UPDATE_CYCLE' AND PICK = 1 ORDER BY VALUE_NO LIMIT 1), '-')
                                      AS UPDATE_CYCLE             ---갱신 주기
     , (SELECT COUNT(*)
        FROM RSCH.DATASET_DOCUMENT X
        INNER JOIN RSCH.DOCUMENT Y ON Y.DOCUMENT_ID = X.DOCUMENT_ID
        WHERE X.DATASET_ID = P.DATASET_ID AND X.VERDICT_CD = '확인'
          AND COALESCE(X.APPROVAL_CD, '') <> '반려' AND Y.IS_RETRACTED = FALSE)
                                      AS PAPER_CNT                ---이 데이터로 연구된 논문 (편)
FROM P
INNER JOIN
      META.DATASET                    D                           -- 데이터셋
                                      ON D.DATASET_ID = P.DATASET_ID
INNER JOIN
      META.DATASET_VERSION            DV                          -- 현재 적용 버전
                                      ON DV.DATASET_VERSION_ID = D.CURRENT_VERSION_ID
INNER JOIN
      META.OFFERING                   O                           -- 보고 있는 창구
                                      ON O.OFFERING_ID = P.OFFERING_ID
LEFT JOIN
      META.CATALOG                    C                           -- 제공 창구
                                      ON C.CATALOG_ID = O.CATALOG_ID
LEFT JOIN
      CMM.ORGANIZATION                OG                          -- 제공 기관
                                      ON OG.ORG_ID = DV.PROVIDER_ORG_ID
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_DTL95_002
-- 화면           : 데이터셋 상세 > 데이터셋 상세 정보 표 (간단히 보기)
-- API            : GET /api/v2/datasets/95?offering_id=95 (groups · offering)
-- Source-Table   : META.METADATA_VALUE, META.ATTRIBUTE, META.DATASET, META.OFFERING, CMM.ORGANIZATION
--------------------------------------------------------------------------------
-- Local 파라미터 : P.DATASET_ID = 95, P.OFFERING_ID = 95
--------------------------------------------------------------------------------
-- 개요           : 화면 표와 같은 순서 · 같은 행 (값이 없는 행은 화면에서도 안 나옴)
--                  주제처럼 값이 여러 개면 ', '로 이어 붙임 (화면과 같음)
------------------------------------------------------------------------------*/
WITH P AS (SELECT 95 AS DATASET_ID, 95 AS OFFERING_ID)
   , V AS (
SELECT A.ATTR_CD
     , COALESCE(CV.CODE_NM, OG.ORG_NM, M.VALUE_TXT, TRIM(TRAILING '.' FROM TRIM(TRAILING '0' FROM M.VALUE_NUM::TEXT)),
                M.VALUE_DT::TEXT || COALESCE(' ~ ' || M.VALUE_END_DT::TEXT, ''), M.VALUE_URI)
                                      AS VALUE
     , M.VALUE_NO
     , DENSE_RANK() OVER (PARTITION BY M.ATTRIBUTE_ID
                          ORDER BY CASE WHEN M.OFFERING_ID = P.OFFERING_ID THEN 1 ELSE 2 END)
                                      AS PICK
FROM P
INNER JOIN META.DATASET               D  ON D.DATASET_ID = P.DATASET_ID
INNER JOIN META.METADATA_VALUE        M  ON M.DATASET_VERSION_ID = D.CURRENT_VERSION_ID
INNER JOIN META.ATTRIBUTE             A  ON A.ATTRIBUTE_ID = M.ATTRIBUTE_ID
LEFT JOIN  CMM.CODE_VALUE             CV ON CV.CODE_VALUE_ID = M.CODE_VALUE_ID
LEFT JOIN  CMM.ORGANIZATION           OG ON OG.ORG_ID = M.ORG_ID
WHERE 1=1
AND (M.OFFERING_ID = P.OFFERING_ID OR (M.OFFERING_ID IS NULL AND M.IS_PREFERRED))
AND COALESCE(M.VALUE_TXT, M.VALUE_NUM::TEXT, M.VALUE_DT::TEXT, M.VALUE_URI, M.CODE_VALUE_ID::TEXT, M.ORG_ID::TEXT) IS NOT NULL
)
   , F AS (                                                       -- 속성별 첫 값 / 여러 값 이어 붙임
SELECT ATTR_CD
     , (ARRAY_AGG(VALUE ORDER BY VALUE_NO))[1]                    AS FIRST_VALUE
     , STRING_AGG(VALUE, ', ' ORDER BY VALUE_NO)                  AS ALL_VALUES
FROM V
WHERE PICK = 1
GROUP BY ATTR_CD
)
SELECT X.NO                           AS NO                       ---화면 순서
     , X.LABEL                        AS LABEL                    ---항목
     , X.VALUE                        AS VALUE                    ---값
FROM (
      SELECT  1 AS NO, '기관명'          AS LABEL, OG.ORG_NM AS VALUE
      FROM P INNER JOIN META.DATASET D ON D.DATASET_ID = P.DATASET_ID
             INNER JOIN META.DATASET_VERSION DV ON DV.DATASET_VERSION_ID = D.CURRENT_VERSION_ID
             LEFT JOIN CMM.ORGANIZATION OG ON OG.ORG_ID = DV.PROVIDER_ORG_ID
      UNION ALL SELECT  2, '데이터명',        (SELECT FIRST_VALUE FROM F WHERE ATTR_CD = 'DS_TITLE')
      UNION ALL SELECT  3, '수집 기간',       (SELECT REGEXP_REPLACE(FIRST_VALUE, '-\d\d-\d\d', '', 'g') FROM F WHERE ATTR_CD = 'DS_TEMPORAL')
      UNION ALL SELECT  4, '주제',            (SELECT ALL_VALUES  FROM F WHERE ATTR_CD = 'DS_THEME')
      UNION ALL SELECT  5, '데이터 항목정보', (SELECT FIRST_VALUE FROM F WHERE ATTR_CD = 'HDP_ITEM_INFO')
      UNION ALL SELECT  6, '테이블 수',       (SELECT FIRST_VALUE FROM F WHERE ATTR_CD = 'HDP_TABLE_CNT')
      UNION ALL SELECT  7, '컬럼 수',         (SELECT FIRST_VALUE FROM F WHERE ATTR_CD = 'HDP_COLUMN_CNT')
      UNION ALL SELECT  8, '데이터 파일 수',  (SELECT FIRST_VALUE FROM F WHERE ATTR_CD = 'HDP_FILE_CNT')
      UNION ALL SELECT  9, '환자 수',         COALESCE((SELECT FIRST_VALUE FROM F WHERE ATTR_CD = 'HDP_PATIENT_TXT'),
                                                       (SELECT FIRST_VALUE || '명' FROM F WHERE ATTR_CD = 'DS_NUMBEROFUNIQUEINDIVIDUALS'))
      UNION ALL SELECT 10, '최종 업데이트',   (SELECT FIRST_VALUE FROM F WHERE ATTR_CD = 'HDP_LAST_UPDATE')
      UNION ALL SELECT 11, '업데이트 주기',   (SELECT FIRST_VALUE FROM F WHERE ATTR_CD = 'HDP_UPDATE_CYCLE')
      UNION ALL SELECT 12, '데이터 샘플정보', (SELECT FIRST_VALUE FROM F WHERE ATTR_CD = 'HDP_SAMPLE_INFO')
      UNION ALL SELECT 13, '비고',            (SELECT FIRST_VALUE FROM F WHERE ATTR_CD = 'HDP_NOTE')
      UNION ALL SELECT 14, '신청 창구',       (SELECT O.APPLY_CHANNEL_NM FROM P INNER JOIN META.OFFERING O ON O.OFFERING_ID = P.OFFERING_ID)
      UNION ALL SELECT 15, '데이터 신청절차', (SELECT O.APPLY_TXT        FROM P INNER JOIN META.OFFERING O ON O.OFFERING_ID = P.OFFERING_ID)
     )                                X
WHERE 1=1
AND X.VALUE IS NOT NULL
ORDER BY X.NO
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_DTL95_003
-- 화면           : 데이터셋 상세 > 이 데이터로 연구된 논문 (처음 보이는 10편 + 제목 옆 숫자)
-- API            : GET /api/v2/datasets/95 (papers · paper_counts), 더 보기 = /api/v2/datasets/95/papers?offset=10
-- Source-Table   : RSCH.DATASET_DOCUMENT, RSCH.DOCUMENT, RSCH.DOCUMENT_AUTHOR
--------------------------------------------------------------------------------
-- Local 파라미터 : P.DATASET_ID = 95
--------------------------------------------------------------------------------
-- 개요           : 검수 완료 먼저 → 발행일 최신순 → 발행연도 → 문서ID 역순 (화면 순서와 같음)
--                  '더 보기'는 OFFSET 10, 20 … 으로 바꾸면 됨
--                  예상: 전체 11 · 검수 완료 0 · 자동 분류 11 (KCI 2)
------------------------------------------------------------------------------*/
WITH P AS (SELECT 95 AS DATASET_ID)
SELECT CASE WHEN A.APPROVAL_CD = '승인' THEN '검수 완료'
            ELSE '자동 분류'
            END                       AS MARK                     ---표시
     , B.TITLE                        AS TITLE                    ---제목
     , B.TITLE_EN                     AS TITLE_EN                 ---영문 제목 (KCI)
     , B.SUMMARY_KO                   AS SUMMARY_KO               ---한 줄 요약
     , (SELECT STRING_AGG(Y.FULL_NM, ', ' ORDER BY Y.AUTHOR_NO)
        FROM RSCH.DOCUMENT_AUTHOR Y
        WHERE Y.DOCUMENT_ID = B.DOCUMENT_ID AND Y.AUTHOR_NO <= 3)
                                      AS AUTHORS_3                ---저자 (앞 3명)
     , (SELECT COUNT(*) FROM RSCH.DOCUMENT_AUTHOR Y WHERE Y.DOCUMENT_ID = B.DOCUMENT_ID)
                                      AS AUTHOR_CNT               ---저자 수
     , B.VENUE_NM                     AS JOURNAL                  ---학술지
     , B.PUB_YR                       AS PUB_YEAR                 ---발행 연도
     , B.SOURCE_CD                    AS SOURCE                   ---출처 (PUBMED / KCI)
     , B.SOURCE_KEY                   AS SOURCE_KEY               ---PMID / KCI 논문 ID
     , COALESCE(A.EVIDENCE_TXT, A.JUDGE_REASON_TXT)
                                      AS REASON                   ---판정 근거 (화면 '판정 근거' 펼침)
     , COUNT(*) OVER ()                                           AS TOTAL_CNT     ---전체 (제목 옆)
     , COUNT(*) FILTER (WHERE A.APPROVAL_CD = '승인') OVER ()     AS CHECKED_CNT   ---검수 완료 (제목 옆)
FROM P
INNER JOIN
      RSCH.DATASET_DOCUMENT           A                           -- 데이터셋 × 문서 연결
                                      ON A.DATASET_ID = P.DATASET_ID
INNER JOIN
      RSCH.DOCUMENT                   B                           -- 문서 (논문)
                                      ON B.DOCUMENT_ID = A.DOCUMENT_ID
WHERE 1=1
AND A.VERDICT_CD = '확인'
AND COALESCE(A.APPROVAL_CD, '') <> '반려'
AND B.IS_RETRACTED = FALSE
ORDER BY (A.APPROVAL_CD = '승인') DESC NULLS LAST
       , B.PUB_DT DESC NULLS LAST
       , B.PUB_YR DESC NULLS LAST
       , B.DOCUMENT_ID DESC
LIMIT 10 OFFSET 0
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_DTL95_004
-- 화면           : 데이터셋 상세 > 이 데이터로 연구한 연구자 (칩 10개)
-- API            : GET /api/v2/datasets/95 (researchers)
-- Source-Table   : RSCH.DATASET_DOCUMENT, RSCH.DOCUMENT, RSCH.DOCUMENT_AUTHOR, RSCH.RESEARCHER
--------------------------------------------------------------------------------
-- Local 파라미터 : P.DATASET_ID = 95
--------------------------------------------------------------------------------
-- 개요           : 논문 수 많은 순 → 이름순 10명
------------------------------------------------------------------------------*/
WITH P AS (SELECT 95 AS DATASET_ID)
SELECT D.DISPLAY_NM                   AS NAME                     ---연구자
     , D.MAIN_ORG_NMS[1]              AS ORG                      ---대표 소속
     , COUNT(DISTINCT A.DOCUMENT_ID)  AS N                        ---논문 수 (칩의 'N편')
     , D.RESEARCHER_ID                AS RESEARCHER_ID            ---연구자 ID (누르면 상세 창)
FROM P
INNER JOIN
      RSCH.DATASET_DOCUMENT           A                           -- 공개 연결
                                      ON A.DATASET_ID = P.DATASET_ID
INNER JOIN
      RSCH.DOCUMENT                   B                           -- 문서 (논문)
                                      ON B.DOCUMENT_ID = A.DOCUMENT_ID
INNER JOIN
      RSCH.DOCUMENT_AUTHOR            C                           -- 문서 저자
                                      ON C.DOCUMENT_ID = A.DOCUMENT_ID
INNER JOIN
      RSCH.RESEARCHER                 D                           -- 연구자
                                      ON D.RESEARCHER_ID = C.RESEARCHER_ID
WHERE 1=1
AND A.VERDICT_CD = '확인'
AND COALESCE(A.APPROVAL_CD, '') <> '반려'
AND B.IS_RETRACTED = FALSE
GROUP BY D.RESEARCHER_ID
       , D.DISPLAY_NM
       , D.MAIN_ORG_NMS[1]
ORDER BY N DESC
       , NAME
LIMIT 10
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_DTL95_005
-- 화면           : 데이터셋 상세 > 관련 데이터셋 (카드 3개)
-- API            : GET /api/v2/datasets/95 (related)
-- Source-Table   : SRCH.SEARCH_DOC, META.DATASET
--------------------------------------------------------------------------------
-- Local 파라미터 : P.DATASET_ID = 95
--------------------------------------------------------------------------------
-- 개요           : 같은 기관의 다른 상위 데이터셋, 논문 많은 순 (같으면 데이터셋 ID 순) 3개
--                  예상: 국민건강정보데이터(자격 DB) · (진료 DB) · (맞춤형연구DB)
------------------------------------------------------------------------------*/
WITH P AS (SELECT 95 AS DATASET_ID)
   , R AS (
SELECT DISTINCT ON (S.DATASET_ID)
       S.DATASET_ID, S.OFFERING_ID, S.TITLE, S.ORG_NM, S.CATEGORY_CD, S.PERIOD_START_YR, S.PERIOD_END_YR, S.PAPER_CNT
FROM P
INNER JOIN
      META.DATASET                    D0                          -- 보고 있는 데이터셋 (상위 데이터셋 제외용)
                                      ON D0.DATASET_ID = P.DATASET_ID
INNER JOIN
      SRCH.SEARCH_DOC                 S                           -- 검색 문서
                                      ON S.ORG_ID = (SELECT X.ORG_ID FROM SRCH.SEARCH_DOC X WHERE X.DATASET_ID = P.DATASET_ID LIMIT 1)
INNER JOIN
      META.DATASET                    D                           -- 상위 데이터셋만
                                      ON D.DATASET_ID = S.DATASET_ID
WHERE 1=1
AND S.DATASET_ID <> P.DATASET_ID
AND D.PARENT_DATASET_ID IS NULL
AND D.DATASET_ID IS DISTINCT FROM D0.PARENT_DATASET_ID
ORDER BY S.DATASET_ID
)
SELECT R.CATEGORY_CD                  AS CATEGORY                 ---구분 배지
     , R.TITLE                        AS TITLE                    ---데이터명
     , R.ORG_NM                       AS ORG_NM                   ---기관
     , R.PERIOD_START_YR              AS TEMPORAL_START           ---수집 시작
     , R.PERIOD_END_YR                AS TEMPORAL_END             ---수집 끝
     , R.PAPER_CNT                    AS PAPER_CNT                ---논문 수
FROM R
ORDER BY R.PAPER_CNT DESC
       , R.DATASET_ID
LIMIT 3
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_DTL95_006
-- 화면           : 데이터셋 상세 > 오른쪽 이용 신청 카드 · 메타데이터 버전
-- API            : GET /api/v2/datasets/95?offering_id=95 (offering · versions)
-- Source-Table   : META.OFFERING, META.CATALOG, META.GUIDE, META.DATASET_VERSION
--------------------------------------------------------------------------------
-- Local 파라미터 : P.DATASET_ID = 95, P.OFFERING_ID = 95
--------------------------------------------------------------------------------
-- 개요           : 신청 방식 · 난이도 · 신청 창구 · IRB · 비용 · 제한 · 자료집 / 적용 · 종료된 버전 목록
------------------------------------------------------------------------------*/
WITH P AS (SELECT 95 AS DATASET_ID, 95 AS OFFERING_ID)
SELECT CASE WHEN O.ACCESS_TYPE_CD = 'PORTAL' THEN '포털에서 신청'
            ELSE CASE C.CHANNEL_CD WHEN '의데중' THEN '의료데이터 중심병원' WHEN '보빅' THEN '보건의료 빅데이터 플랫폼'
                 WHEN '공공직접' THEN '공공기관 직접 제공' WHEN 'Agent' THEN '협력 병원(CDM)' ELSE C.CHANNEL_CD END || '에서 신청'
            END                       AS APPLY_TITLE              ---카드 제목
     , O.DIFFICULTY_CD                AS DIFFICULTY               ---구득 난이도
     , O.ACCESS_URL                   AS ACCESS_URL               ---신청 버튼 주소
     , O.APPLY_CHANNEL_NM             AS APPLY_CHANNEL_NM         ---신청 창구
     , O.IRB_TXT                      AS IRB_TXT                  ---IRB
     , O.COST_TXT                     AS COST_TXT                 ---비용
     , O.RESTRICTION_TXT              AS RESTRICTION_TXT          ---제한 정보
     , G.TITLE                        AS GUIDE_TITLE              ---자료집
     , (SELECT STRING_AGG('v' || V.VERSION_NO || ' ' || V.STATUS_CD || ' ' || TO_CHAR(V.VALID_FROM_AT, 'YYYY. MM. DD.'), ' / '
                          ORDER BY V.VERSION_NO DESC)
        FROM META.DATASET_VERSION V
        WHERE V.DATASET_ID = P.DATASET_ID AND V.STATUS_CD IN ('적용', '종료'))
                                      AS VERSIONS                 ---메타데이터 버전
FROM P
INNER JOIN
      META.OFFERING                   O                           -- 보고 있는 창구
                                      ON O.OFFERING_ID = P.OFFERING_ID
LEFT JOIN
      META.CATALOG                    C                           -- 제공 창구
                                      ON C.CATALOG_ID = O.CATALOG_ID
LEFT JOIN
      META.GUIDE                      G                           -- 자료집
                                      ON G.GUIDE_CD = O.GUIDE_CD
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_SRCH_BSN_001
-- 화면           : 검색 > 데이터셋 탭 > 결과 카드 목록 (검색어: 부산대병원, 관련도순)
-- API            : GET /api/v2/datasets?q=부산대병원&sort=relevance
-- Source-Table   : SRCH.SEARCH_LV1(함수), SRCH.SEARCH_DOC, META.OFFERING, META.DATASET, META.CATALOG
--------------------------------------------------------------------------------
-- Local 파라미터 : P.KEYWORD = '부산대병원'
--------------------------------------------------------------------------------
-- 개요           : '부산대병원'은 기관 별칭 사전으로 부산대학교병원 · 양산부산대학교병원에 맞음 → 14건
--                  화면 순서 = 점수 높은 순 → 최종 업데이트 최신순 → 데이터명 → 제공 코드
--                  (지금은 의미검색 없이 키워드 점수만 씀 — 화면 '키워드 (모든 단어 포함)')
--                  0건이면 화면은 조사 떼기 → 일부 단어 포함 순으로 넓혀 다시 찾음 (이 쿼리는 첫 단계만)
------------------------------------------------------------------------------*/
WITH P AS (SELECT '부산대병원'::TEXT AS KEYWORD)
SELECT ROW_NUMBER() OVER (ORDER BY H.SCORE DESC
                                 , RPAD(REGEXP_REPLACE(COALESCE(S.UPDATED_NORM, ''), '\D', '', 'g'), 8, '0') DESC
                                 , S.TITLE COLLATE "C"
                                 , S.OFFERING_CD COLLATE "C")
                                      AS NO                       ---화면 순서
     , S.CATEGORY_CD                  AS CATEGORY                 ---구분 배지
     , S.TITLE                        AS TITLE                    ---데이터명
     , S.ORG_NM                       AS ORG_NM                   ---기관 · 수집 기간 줄
     , S.PERIOD_START_YR              AS TEMPORAL_START           ---수집 시작
     , S.PERIOD_END_YR                AS TEMPORAL_END             ---수집 끝
     , S.PERSONS_NUM                  AS PERSONS                  ---대상자 (있을 때만)
     , ARRAY_TO_STRING(S.KEYWORDS, ', ')
                                      AS KEYWORDS                 ---키워드 태그 (데이터명과 같은 것 빼고 4개)
     , CASE S.CHANNEL_CD WHEN '의데중' THEN '의료데이터 중심병원' WHEN '보빅' THEN '보건의료 빅데이터 플랫폼'
                 WHEN '공공직접' THEN '공공기관 직접 제공' WHEN 'Agent' THEN '협력 병원(CDM)' ELSE S.CHANNEL_CD END
                                      AS CHANNEL                  ---제공 창구
     , COALESCE(S.TABLE_CNT, 0)       AS TABLE_CNT                ---N개 테이블
     , S.PAPER_CNT                    AS PAPER_CNT                ---관련 논문 N편
     , S.UPDATED_NORM                 AS UPDATED_NORM             ---최종 업데이트
     , CASE WHEN O.ACCESS_TYPE_CD = 'PORTAL' THEN '포털 신청' ELSE '기관에서 신청' END
                                      AS ACCESS                   ---버튼 아래 문구
     , H.SCORE                        AS SCORE                    ---검색 점수
     , H.MATCHED                      AS MATCHED                  ---맞은 칸
     , S.OFFERING_CD                  AS OFFERING_CD              ---제공 코드
FROM P
CROSS JOIN LATERAL
      SRCH.SEARCH_LV1(P.KEYWORD)      H                           -- 키워드 검색 점수
INNER JOIN
      SRCH.SEARCH_DOC                 S                           -- 검색 문서 (카드 1장 = 1행)
                                      ON S.OFFERING_CD = H.OFFERING_CD
INNER JOIN
      META.OFFERING                   O                           -- 제공 (신청 방식)
                                      ON O.OFFERING_ID = S.OFFERING_ID
INNER JOIN
      META.DATASET                    D                           -- 운영 중인 데이터셋만
                                      ON D.DATASET_ID = S.DATASET_ID
WHERE 1=1
AND D.LIFECYCLE_CD = '운영'
ORDER BY NO
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_SRCH_BSN_002
-- 화면           : 검색 > 데이터셋 탭 > 왼쪽 필터 숫자 (검색어: 부산대병원)
-- API            : GET /api/v2/datasets?q=부산대병원 (facets)
-- Source-Table   : SRCH.SEARCH_LV1(함수), SRCH.SEARCH_DOC, META.OFFERING, META.DATASET
--------------------------------------------------------------------------------
-- Local 파라미터 : P.KEYWORD = '부산대병원'
--------------------------------------------------------------------------------
-- 개요           : 필터 목록(항목과 순서)은 전체 카탈로그 기준으로 고정, 숫자는 이번 검색 결과 기준 (0이면 흐리게)
--                  기관 필터는 전체에서 많은 순 12곳만
------------------------------------------------------------------------------*/
WITH P AS (SELECT '부산대병원'::TEXT AS KEYWORD)
   , ALLD AS (                                                    -- 전체 카탈로그 (운영 중)
SELECT S.*
     , CASE WHEN O.ACCESS_TYPE_CD = 'PORTAL' THEN '포털신청' ELSE '링크연결' END AS ACCESS_TYPE
FROM SRCH.SEARCH_DOC S
INNER JOIN META.OFFERING O ON O.OFFERING_ID = S.OFFERING_ID
INNER JOIN META.DATASET  D ON D.DATASET_ID = S.DATASET_ID AND D.LIFECYCLE_CD = '운영'
)
   , HIT AS (                                                     -- 이번 검색 결과
SELECT A.*
FROM ALLD A
WHERE A.OFFERING_CD IN (SELECT H.OFFERING_CD FROM P CROSS JOIN LATERAL SRCH.SEARCH_LV1(P.KEYWORD) H)
)
   , FV AS (                                                      -- 필터 항목 (전체 기준 / 검색 결과 기준)
SELECT 1 AS GRP, '구분'      AS FILTER, CATEGORY_CD AS VAL, 'ALL' AS K, OFFERING_ID FROM ALLD
UNION ALL SELECT 1, '구분',      CATEGORY_CD, 'HIT', OFFERING_ID FROM HIT
UNION ALL SELECT 2, '신청 방식', ACCESS_TYPE, 'ALL', OFFERING_ID FROM ALLD
UNION ALL SELECT 2, '신청 방식', ACCESS_TYPE, 'HIT', OFFERING_ID FROM HIT
UNION ALL SELECT 3, '제공 창구', CHANNEL_CD,  'ALL', OFFERING_ID FROM ALLD
UNION ALL SELECT 3, '제공 창구', CHANNEL_CD,  'HIT', OFFERING_ID FROM HIT
UNION ALL SELECT 4, '주제',      T,           'ALL', OFFERING_ID FROM ALLD, UNNEST(THEMES) T
UNION ALL SELECT 4, '주제',      T,           'HIT', OFFERING_ID FROM HIT,  UNNEST(THEMES) T
UNION ALL SELECT 5, '기관',      ORG_NM,      'ALL', OFFERING_ID FROM ALLD
UNION ALL SELECT 5, '기관',      ORG_NM,      'HIT', OFFERING_ID FROM HIT
)
SELECT X.FILTER                       AS FILTER                   ---필터
     , CASE WHEN X.GRP = 2 THEN CASE X.VAL WHEN '포털신청' THEN '이 포털에서 신청' ELSE '제공기관에서 신청' END
            WHEN X.GRP = 3 THEN CASE X.VAL WHEN '의데중' THEN '의료데이터 중심병원' WHEN '보빅' THEN '보건의료 빅데이터 플랫폼'
                                           WHEN '공공직접' THEN '공공기관 직접 제공' WHEN 'Agent' THEN '협력 병원(CDM)' ELSE X.VAL END
            ELSE X.VAL END            AS OPTION_NM                ---항목 (화면 이름)
     , X.HIT_CNT                      AS CNT                      ---이번 검색 결과 건수 (화면 숫자)
     , X.ALL_CNT                      AS ALL_CNT                  ---전체 건수 (순서 기준)
FROM (
      SELECT GRP, FILTER, VAL
           , COUNT(*) FILTER (WHERE K = 'ALL') AS ALL_CNT
           , COUNT(*) FILTER (WHERE K = 'HIT') AS HIT_CNT
           , ROW_NUMBER() OVER (PARTITION BY GRP ORDER BY COUNT(*) FILTER (WHERE K = 'ALL') DESC
                                                  , MIN(OFFERING_ID) FILTER (WHERE K = 'ALL')) AS RN   -- 같은 건수면 먼저 나온 순
      FROM FV
      WHERE VAL IS NOT NULL
      GROUP BY GRP, FILTER, VAL
     )                                X
WHERE 1=1
AND (X.GRP <> 5 OR X.RN <= 12)                                   -- 기관은 전체 상위 12곳만
ORDER BY X.GRP
       , X.RN
;

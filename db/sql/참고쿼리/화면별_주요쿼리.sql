/*==============================================================================
-- 보건의료데이터 중개포털 화면별 주요 쿼리
--------------------------------------------------------------------------------
-- 사용 방법     : DBeaver에서 쿼리 하나씩 블록 선택 후 실행 (Ctrl+Enter)
--                 :DATASET_ID 같은 파라미터는 실행할 때 값 입력 창이 뜸
-- 대상 DB       : 포털 DB (cmm · meta · srch · rsch · ai 스키마), pmd는 외부 원본(읽기 전용)
--------------------------------------------------------------------------------
-- 최초작성일     : 20261119
-- 최초작성자     : 이강산
-- 변경이력       : 20261119.최초작성
==============================================================================*/


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_HOME_001
-- 화면           : 홈 > 현황 숫자 4개
-- API            : GET /api/v2/stats
-- Source-Table   : SRCH.SEARCH_DOC, RSCH.V_PUBLIC_DOCUMENT, RSCH.RESEARCHER
--------------------------------------------------------------------------------
-- Local 파라미터 : 없음
--------------------------------------------------------------------------------
-- 개요           : 등록 데이터셋(제공 기준) · 실제 데이터셋 · 참여 기관 · 활용 논문 연결 · 연구자 수
------------------------------------------------------------------------------*/
SELECT (SELECT COUNT(*)                   FROM SRCH.SEARCH_DOC)          AS OFFERINGS        ---등록 데이터셋 (제공 기준)
     , (SELECT COUNT(DISTINCT DATASET_ID) FROM SRCH.SEARCH_DOC)          AS DATASETS         ---실제 데이터셋
     , (SELECT COUNT(DISTINCT ORG_ID)     FROM SRCH.SEARCH_DOC)          AS ORGS             ---참여 기관
     , (SELECT COUNT(*)                   FROM RSCH.V_PUBLIC_DOCUMENT)   AS LINKED_PAPERS    ---데이터 활용 논문 (연결 건수)
     , (SELECT COUNT(*)                   FROM RSCH.RESEARCHER)          AS RESEARCHERS      ---연구자
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_HOME_002
-- 화면           : 홈 > 리소스 탐색 카드 (구분별 건수)
-- API            : GET /api/v2/datasets (facets.category)
-- Source-Table   : SRCH.SEARCH_DOC
--------------------------------------------------------------------------------
-- Local 파라미터 : 없음
--------------------------------------------------------------------------------
-- 개요           : 공공 / 임상 구분별 데이터셋 수
------------------------------------------------------------------------------*/
SELECT A.CATEGORY_CD                  AS CATEGORY                 ---구분 (공공 / 임상)
     , COUNT(*)                       AS CNT                      ---건수
FROM SRCH.SEARCH_DOC                  A
GROUP BY A.CATEGORY_CD
ORDER BY CNT DESC
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_HOME_003
-- 화면           : 홈 > 리소스 탐색 카드 (주제별 건수)
-- API            : GET /api/v2/datasets (facets.topic)
-- Source-Table   : SRCH.SEARCH_DOC
--------------------------------------------------------------------------------
-- Local 파라미터 : 없음
--------------------------------------------------------------------------------
-- 개요           : 주제(THEMES 배열)를 펼쳐서 주제별 데이터셋 수
------------------------------------------------------------------------------*/
SELECT T.THEME                        AS TOPIC                    ---주제
     , COUNT(*)                       AS CNT                      ---건수
FROM SRCH.SEARCH_DOC                  A
   , UNNEST(A.THEMES)                 T(THEME)                    -- 주제 배열 펼치기
GROUP BY T.THEME
ORDER BY CNT DESC
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_MAP_001
-- 화면           : 데이터 맵 > 기관 × 주제 표
-- API            : GET /api/v2/datasets?limit=1000 (화면에서 집계)
-- Source-Table   : SRCH.SEARCH_DOC
--------------------------------------------------------------------------------
-- Local 파라미터 : 없음
--------------------------------------------------------------------------------
-- 개요           : 기관별 · 주제별 데이터셋 수 (주제 없는 데이터셋은 '기타')
------------------------------------------------------------------------------*/
SELECT A.ORG_NM                       AS ORG_NM                   ---기관
     , T.THEME                        AS TOPIC                    ---주제
     , COUNT(*)                       AS CNT                      ---건수
FROM SRCH.SEARCH_DOC                  A
   , UNNEST(COALESCE(A.THEMES, ARRAY['기타']::VARCHAR[]))
                                      T(THEME)                    -- 주제 배열 펼치기
GROUP BY A.ORG_NM
       , T.THEME
ORDER BY A.ORG_NM
       , CNT DESC
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_SRCH_001
-- 화면           : 검색 > 데이터셋 탭 (검색 결과 카드)
-- API            : GET /api/v2/datasets?q=
-- Source-Table   : SRCH.SEARCH_LV1(함수), SRCH.SEARCH_DOC
--------------------------------------------------------------------------------
-- Local 파라미터 : :KEYWORD (예: 국민건강영양조사)
--------------------------------------------------------------------------------
-- 개요           : 점수 계산은 DB 함수 하나 (검색 시험과 같은 규칙), 카드 내용은 검색 문서에서
------------------------------------------------------------------------------*/
SELECT H.SCORE                        AS SCORE                    ---검색 점수
     , H.MATCHED                      AS MATCHED                  ---맞은 칸
     , B.OFFERING_CD                  AS OFFERING_CD              ---제공 코드
     , B.TITLE                        AS TITLE                    ---데이터명
     , B.ORG_NM                       AS ORG_NM                   ---기관
     , B.CATEGORY_CD                  AS CATEGORY                 ---구분
     , B.CHANNEL_CD                   AS CHANNEL                  ---제공 창구
     , B.PERIOD_START_YR              AS TEMPORAL_START           ---수집 시작 연도
     , B.PERIOD_END_YR                AS TEMPORAL_END             ---수집 종료 연도
     , B.PAPER_CNT                    AS PAPER_CNT                ---관련 논문 수
     , B.UPDATED_NORM                 AS UPDATED_NORM             ---최종 업데이트
FROM SRCH.SEARCH_LV1(:KEYWORD)        H                           -- 키워드 검색 점수
INNER JOIN
      SRCH.SEARCH_DOC                 B                           -- 검색 문서 (카드 1장 = 1행)
                                      ON H.OFFERING_CD = B.OFFERING_CD
ORDER BY H.SCORE DESC
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_SRCH_002
-- 화면           : 검색 > 데이터셋 탭 (칸별 점수 기준)
-- API            : (검색 함수 내부)
-- Source-Table   : SRCH.SEARCH_WEIGHT
--------------------------------------------------------------------------------
-- Local 파라미터 : 없음
--------------------------------------------------------------------------------
-- 개요           : 데이터명 5 · 기관명 5 · 키워드 4 · 설명 2 · 그 밖 1
------------------------------------------------------------------------------*/
SELECT A.FIELD_CD                     AS FIELD_CD                 ---검색 칸
     , A.FIELD_NM                     AS FIELD_NM                 ---칸 이름
     , A.WEIGHT_NUM                   AS WEIGHT_NUM               ---점수
FROM SRCH.SEARCH_WEIGHT               A
ORDER BY A.WEIGHT_NUM DESC
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_SRCH_003
-- 화면           : 검색 > 항목 검색 탭
-- API            : GET /api/v2/elements?q=
-- Source-Table   : META.DATA_ELEMENT, META.DATA_TABLE, META.DATASET, SRCH.SEARCH_DOC
--------------------------------------------------------------------------------
-- Local 파라미터 : :KEYWORD (예: 음주)
--------------------------------------------------------------------------------
-- 개요           : 항목정의서가 있는 데이터셋에서 항목 이름 · 컬럼명 · 설명으로 찾기
------------------------------------------------------------------------------*/
SELECT C.DATASET_ID                   AS DATASET_ID               ---데이터셋 ID
     , D.TITLE                        AS TITLE                    ---데이터명
     , B.TABLE_NM                     AS TABLE_NAME               ---테이블
     , A.COLUMN_KO_NM                 AS COLUMN_NAME_KO           ---항목 (한글)
     , A.COLUMN_NM                    AS COLUMN_NAME              ---컬럼
     , A.DESCRIPTION_TXT              AS DESCRIPTION              ---설명
FROM META.DATA_ELEMENT                A
INNER JOIN
      META.DATA_TABLE                 B                           -- 데이터 테이블
                                      ON A.TABLE_ID = B.TABLE_ID
INNER JOIN
      META.DATASET                    C                           -- 데이터셋 (현재 버전의 항목만)
                                      ON B.DATASET_VERSION_ID = C.CURRENT_VERSION_ID
LEFT JOIN LATERAL
     (SELECT X.TITLE
      FROM SRCH.SEARCH_DOC X
      WHERE X.DATASET_ID = C.DATASET_ID
      LIMIT 1)                        D                           -- 데이터명
                                      ON TRUE
WHERE 1=1
AND (   A.COLUMN_KO_NM    ILIKE '%' || :KEYWORD || '%'
     OR A.COLUMN_NM       ILIKE '%' || :KEYWORD || '%'
     OR A.DESCRIPTION_TXT ILIKE '%' || :KEYWORD || '%')
ORDER BY C.DATASET_ID
       , B.TABLE_NO
       , A.ELEMENT_NO
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_DTL_001
-- 화면           : 데이터셋 상세 > 상단 기본 정보 · 오른쪽 이용 신청 카드
-- API            : GET /api/v2/datasets/{id}
-- Source-Table   : META.DATASET, META.DATASET_VERSION, META.OFFERING, META.CATALOG,
--                  CMM.ORGANIZATION, META.GUIDE
--------------------------------------------------------------------------------
-- Local 파라미터 : :DATASET_ID (예: 2 = 국민건강영양조사 기본 DB)
--------------------------------------------------------------------------------
-- 개요           : 데이터셋 1건의 창구별 제공 · 신청 방법 (창구가 여러 곳이면 여러 행)
------------------------------------------------------------------------------*/
SELECT A.DATASET_ID                   AS DATASET_ID               ---데이터셋 ID
     , A.DATASET_CD                   AS DATASET_CD               ---데이터셋 코드
     , A.CATEGORY_CD                  AS CATEGORY                 ---구분
     , C.OFFERING_CD                  AS OFFERING_CD              ---제공 코드
     , D.TITLE                        AS CATALOG_TITLE            ---제공 창구
     , E.ORG_NM                       AS PROVIDER                 ---제공 기관
     , C.ACCESS_TYPE_CD               AS ACCESS_TYPE_CD           ---신청 방식 (PORTAL / LINK)
     , C.ACCESS_URL                   AS ACCESS_URL               ---신청 주소
     , C.APPLY_CHANNEL_NM             AS APPLY_CHANNEL_NM         ---신청 창구
     , C.DIFFICULTY_CD                AS DIFFICULTY_CD            ---구득 난이도
     , C.IRB_TXT                      AS IRB_TXT                  ---IRB
     , C.COST_TXT                     AS COST_TXT                 ---비용
     , C.RESTRICTION_TXT              AS RESTRICTION_TXT          ---제한 정보
     , F.TITLE                        AS GUIDE_TITLE              ---자료집
FROM META.DATASET                     A
INNER JOIN
      META.DATASET_VERSION            B                           -- 현재 적용 버전
                                      ON A.CURRENT_VERSION_ID = B.DATASET_VERSION_ID
INNER JOIN
      META.OFFERING                   C                           -- 제공 (창구별 1행)
                                      ON A.DATASET_ID = C.DATASET_ID
LEFT JOIN
      META.CATALOG                    D                           -- 제공 창구
                                      ON C.CATALOG_ID = D.CATALOG_ID
LEFT JOIN
      CMM.ORGANIZATION                E                           -- 제공 기관
                                      ON B.PROVIDER_ORG_ID = E.ORG_ID
LEFT JOIN
      META.GUIDE                      F                           -- 자료집
                                      ON C.GUIDE_CD = F.GUIDE_CD
WHERE 1=1
AND A.DATASET_ID = :DATASET_ID
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_DTL_002
-- 화면           : 데이터셋 상세 > 데이터셋 상세 정보 표 (표준 메타데이터 전체 · 근거)
-- API            : GET /api/v2/datasets/{id} (groups)
-- Source-Table   : META.METADATA_VALUE, META.ATTRIBUTE, META.SOURCE_DOC, META.DATASET
--------------------------------------------------------------------------------
-- Local 파라미터 : :DATASET_ID
--------------------------------------------------------------------------------
-- 개요           : 칸 하나에 값 1행 + 충족 상태 + 근거 문서 · 위치 · 원문 구절
------------------------------------------------------------------------------*/
SELECT C.CLASS_CD                     AS CLASS_CD                 ---클래스 (데이터셋 / 배포 / 포털 확장 …)
     , C.LABEL_KO                     AS LABEL                    ---항목
     , C.RDF_PROPERTY                 AS RDF_PROPERTY             ---표준 속성
     , B.VALUE_NO                     AS VALUE_NO                 ---값 순번
     , COALESCE(B.VALUE_TXT, B.VALUE_NUM::TEXT, B.VALUE_DT::TEXT)
                                      AS VALUE                    ---값
     , B.FILL_STATUS_CD               AS FILL_STATUS              ---충족 상태
     , D.FILE_NM                      AS EVIDENCE_FILE            ---근거 문서
     , B.EVIDENCE_LOC_TXT             AS EVIDENCE_LOC             ---근거 위치
     , B.EVIDENCE_QUOTE_TXT           AS EVIDENCE_QUOTE           ---원문 구절
FROM META.DATASET                     A
INNER JOIN
      META.METADATA_VALUE             B                           -- 메타데이터 값 (현재 버전)
                                      ON A.CURRENT_VERSION_ID = B.DATASET_VERSION_ID
INNER JOIN
      META.ATTRIBUTE                  C                           -- 속성 정의
                                      ON B.ATTRIBUTE_ID = C.ATTRIBUTE_ID
LEFT JOIN
      META.SOURCE_DOC                 D                           -- 근거 문서
                                      ON B.EVIDENCE_DOC_ID = D.SOURCE_DOC_ID
WHERE 1=1
AND A.DATASET_ID = :DATASET_ID
AND (B.OFFERING_ID IS NULL OR B.IS_PREFERRED)                    -- 공통 값 + 대표 값
ORDER BY C.CLASS_CD
       , C.ATTRIBUTE_ID
       , B.VALUE_NO
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_DTL_003
-- 화면           : 데이터셋 상세 > 이 데이터로 연구된 논문
-- API            : GET /api/v2/datasets/{id}/papers
-- Source-Table   : RSCH.DATASET_DOCUMENT, RSCH.DOCUMENT
--------------------------------------------------------------------------------
-- Local 파라미터 : :DATASET_ID
--------------------------------------------------------------------------------
-- 개요           : 공개 기준 = 판정 '확인' (담당자 반려 제외, 철회 논문 제외)
--                  담당자 승인 = '검수 완료', 나머지 = '자동 분류' / 검수 완료 먼저, 최신순
------------------------------------------------------------------------------*/
SELECT CASE WHEN A.APPROVAL_CD = '승인' THEN '검수 완료'
            ELSE '자동 분류'
            END                       AS MARK                     ---화면 표시
     , B.SOURCE_CD                    AS SOURCE                   ---출처 (PUBMED / KCI)
     , B.SOURCE_KEY                   AS SOURCE_KEY               ---논문 키 (PMID / KCI ID)
     , B.TITLE                        AS TITLE                    ---제목
     , B.VENUE_NM                     AS JOURNAL                  ---학술지
     , B.PUB_YR                       AS PUB_YEAR                 ---발행 연도
     , A.JUDGED_BY_CD                 AS JUDGED_BY                ---판정 주체 (규칙 / AI / 사람 / 의정원)
     , COALESCE(A.EVIDENCE_TXT, A.JUDGE_REASON_TXT)
                                      AS REASON                   ---판정 근거
FROM RSCH.DATASET_DOCUMENT            A
INNER JOIN
      RSCH.DOCUMENT                   B                           -- 문서 (논문)
                                      ON A.DOCUMENT_ID = B.DOCUMENT_ID
WHERE 1=1
AND A.DATASET_ID = :DATASET_ID
AND A.VERDICT_CD = '확인'
AND COALESCE(A.APPROVAL_CD, '') <> '반려'
AND B.IS_RETRACTED = FALSE
ORDER BY (A.APPROVAL_CD = '승인') DESC NULLS LAST
       , B.PUB_DT DESC NULLS LAST
LIMIT 20
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_DTL_004
-- 화면           : 데이터셋 상세 > 논문 수 (상단 숫자 · 논문 칸 제목 옆)
-- API            : GET /api/v2/datasets/{id} (paper_counts)
-- Source-Table   : RSCH.DATASET_DOCUMENT, RSCH.DOCUMENT
--------------------------------------------------------------------------------
-- Local 파라미터 : :DATASET_ID
--------------------------------------------------------------------------------
-- 개요           : 전체 · 검수 완료 · KCI 논문 수
------------------------------------------------------------------------------*/
SELECT COUNT(*)                                           AS TOTAL        ---전체
     , COUNT(*) FILTER (WHERE A.APPROVAL_CD = '승인')       AS CHECKED      ---검수 완료
     , COUNT(*) FILTER (WHERE B.SOURCE_CD = 'KCI')          AS KCI          ---KCI 논문
FROM RSCH.DATASET_DOCUMENT            A
INNER JOIN
      RSCH.DOCUMENT                   B                           -- 문서 (논문)
                                      ON A.DOCUMENT_ID = B.DOCUMENT_ID
WHERE 1=1
AND A.DATASET_ID = :DATASET_ID
AND A.VERDICT_CD = '확인'
AND COALESCE(A.APPROVAL_CD, '') <> '반려'
AND B.IS_RETRACTED = FALSE
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_DTL_005
-- 화면           : 데이터셋 상세 > 이 데이터로 연구한 연구자
-- API            : GET /api/v2/datasets/{id} (researchers)
-- Source-Table   : RSCH.DATASET_DOCUMENT, RSCH.DOCUMENT, RSCH.DOCUMENT_AUTHOR, RSCH.RESEARCHER
--------------------------------------------------------------------------------
-- Local 파라미터 : :DATASET_ID
--------------------------------------------------------------------------------
-- 개요           : 공개 연결 논문의 저자를 논문 수 많은 순으로 10명
------------------------------------------------------------------------------*/
SELECT D.RESEARCHER_ID                AS RESEARCHER_ID            ---연구자 ID
     , D.DISPLAY_NM                   AS NAME                     ---연구자
     , D.MAIN_ORG_NMS[1]              AS ORG                      ---대표 소속
     , COUNT(DISTINCT A.DOCUMENT_ID)  AS N                        ---논문 수
FROM RSCH.DATASET_DOCUMENT            A
INNER JOIN
      RSCH.DOCUMENT                   B                           -- 문서 (논문)
                                      ON A.DOCUMENT_ID = B.DOCUMENT_ID
INNER JOIN
      RSCH.DOCUMENT_AUTHOR            C                           -- 문서 저자
                                      ON A.DOCUMENT_ID = C.DOCUMENT_ID
INNER JOIN
      RSCH.RESEARCHER                 D                           -- 연구자
                                      ON C.RESEARCHER_ID = D.RESEARCHER_ID
WHERE 1=1
AND A.DATASET_ID = :DATASET_ID
AND A.VERDICT_CD = '확인'
AND COALESCE(A.APPROVAL_CD, '') <> '반려'
AND B.IS_RETRACTED = FALSE
GROUP BY D.RESEARCHER_ID
       , D.DISPLAY_NM
       , D.MAIN_ORG_NMS[1]
ORDER BY N DESC
LIMIT 10
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_DTL_006
-- 화면           : 데이터셋 상세 > 관련 데이터셋
-- API            : GET /api/v2/datasets/{id} (related)
-- Source-Table   : SRCH.SEARCH_DOC, META.DATASET
--------------------------------------------------------------------------------
-- Local 파라미터 : :DATASET_ID
--------------------------------------------------------------------------------
-- 개요           : 같은 기관의 다른 데이터셋 (연도판 등 하위 데이터셋 제외), 논문 많은 순 3개
------------------------------------------------------------------------------*/
SELECT A.DATASET_ID                   AS DATASET_ID               ---데이터셋 ID
     , A.TITLE                        AS TITLE                    ---데이터명
     , A.ORG_NM                       AS ORG_NM                   ---기관
     , A.PAPER_CNT                    AS PAPER_CNT                ---관련 논문 수
FROM SRCH.SEARCH_DOC                  A
INNER JOIN
      META.DATASET                    B                           -- 데이터셋 (상위만)
                                      ON A.DATASET_ID = B.DATASET_ID
WHERE 1=1
AND A.ORG_ID = (SELECT X.ORG_ID FROM SRCH.SEARCH_DOC X WHERE X.DATASET_ID = :DATASET_ID LIMIT 1)
AND A.DATASET_ID <> :DATASET_ID
AND B.PARENT_DATASET_ID IS NULL
ORDER BY A.PAPER_CNT DESC
LIMIT 3
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_RSCH_001
-- 화면           : 검색 > 연구정보 탭 (연구자 카드)
-- API            : GET /api/v2/researchers?q=
-- Source-Table   : RSCH.RESEARCHER, RSCH.DOCUMENT_AUTHOR, RSCH.DATASET_DOCUMENT
--------------------------------------------------------------------------------
-- Local 파라미터 : :KEYWORD (이름 또는 소속, 예: Kyungdo Han)
--------------------------------------------------------------------------------
-- 개요           : 포털 데이터를 쓴 논문(공개 연결)이 있는 연구자만, 그 논문 수 많은 순
------------------------------------------------------------------------------*/
SELECT A.RESEARCHER_ID                AS RESEARCHER_ID            ---연구자 ID
     , A.DISPLAY_NM                   AS NAME                     ---연구자
     , A.MAIN_ORG_NMS[1]              AS ORG                      ---대표 소속
     , A.ORCID                        AS ORCID                    ---ORCID
     , COUNT(DISTINCT B.DOCUMENT_ID)  AS N                        ---활용 논문 수
FROM RSCH.RESEARCHER                  A
INNER JOIN
      RSCH.DOCUMENT_AUTHOR            B                           -- 문서 저자
                                      ON A.RESEARCHER_ID = B.RESEARCHER_ID
INNER JOIN
      RSCH.DATASET_DOCUMENT           C                           -- 공개 연결만
                                      ON B.DOCUMENT_ID = C.DOCUMENT_ID
                                     AND C.VERDICT_CD = '확인'
                                     AND COALESCE(C.APPROVAL_CD, '') <> '반려'
WHERE 1=1
AND (   A.DISPLAY_NM                          ILIKE '%' || :KEYWORD || '%'
     OR ARRAY_TO_STRING(A.MAIN_ORG_NMS, ' ')  ILIKE '%' || :KEYWORD || '%')
GROUP BY A.RESEARCHER_ID
       , A.DISPLAY_NM
       , A.MAIN_ORG_NMS[1]
       , A.ORCID
ORDER BY N DESC
LIMIT 30
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_RSCH_002
-- 화면           : 연구자 상세 창 > 사용한 데이터
-- API            : GET /api/v2/researchers/{id}
-- Source-Table   : RSCH.DOCUMENT_AUTHOR, RSCH.DATASET_DOCUMENT, SRCH.SEARCH_DOC
--------------------------------------------------------------------------------
-- Local 파라미터 : :RESEARCHER_ID (Q_RSCH_001 결과에서)
--------------------------------------------------------------------------------
-- 개요           : 그 연구자가 쓴 데이터셋별 논문 수
------------------------------------------------------------------------------*/
SELECT B.DATASET_ID                   AS DATASET_ID               ---데이터셋 ID
     , C.TITLE                        AS TITLE                    ---데이터명
     , COUNT(DISTINCT B.DOCUMENT_ID)  AS N                        ---논문 수
FROM RSCH.DOCUMENT_AUTHOR             A
INNER JOIN
      RSCH.DATASET_DOCUMENT           B                           -- 공개 연결만
                                      ON A.DOCUMENT_ID = B.DOCUMENT_ID
                                     AND B.VERDICT_CD = '확인'
                                     AND COALESCE(B.APPROVAL_CD, '') <> '반려'
LEFT JOIN LATERAL
     (SELECT X.TITLE
      FROM SRCH.SEARCH_DOC X
      WHERE X.DATASET_ID = B.DATASET_ID
      LIMIT 1)                        C                           -- 데이터명
                                      ON TRUE
WHERE 1=1
AND A.RESEARCHER_ID = :RESEARCHER_ID
GROUP BY B.DATASET_ID
       , C.TITLE
ORDER BY N DESC
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_RSCH_003
-- 화면           : 검색 > 연구정보 탭 (논문 목록)
-- API            : GET /api/v2/papers?q=
-- Source-Table   : PMD.PM_ARTICLE (외부 원본 · 읽기 전용)
--------------------------------------------------------------------------------
-- Local 파라미터 : :KEYWORD (영문, 예: tuberculosis — 화면에서는 한국어를 AI가 영어로 바꿔 넣음)
--------------------------------------------------------------------------------
-- 개요           : PubMed 최근 5년 논문, 제목 · 초록 전문검색 (철회 논문 제외)
------------------------------------------------------------------------------*/
SELECT A.PMID                         AS PMID                     ---PubMed ID
     , A.TITLE                        AS TITLE                    ---제목
     , A.JOURNAL_ISO                  AS JOURNAL                  ---학술지
     , A.PUB_YEAR                     AS PUB_YEAR                 ---발행 연도
FROM PMD.PM_ARTICLE                   A
WHERE 1=1
AND A.PUB_YEAR >= EXTRACT(YEAR FROM NOW())::INT - 4
AND COALESCE(A.RETRACTED, FALSE) = FALSE
AND TO_TSVECTOR('simple', COALESCE(A.TITLE, '') || ' ' || COALESCE(A.ABSTRACT, ''))
    @@ WEBSEARCH_TO_TSQUERY('simple', :KEYWORD)
ORDER BY A.PUB_DATE DESC NULLS LAST
LIMIT 20
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_ADM_001
-- 화면           : 관리자 > 처리할 일 · 논문 연결 검수
-- API            : GET /api/admin/meta/queue, /api/admin/papers
-- Source-Table   : RSCH.DATASET_DOCUMENT, SRCH.SEARCH_DOC
--------------------------------------------------------------------------------
-- Local 파라미터 : 없음
--------------------------------------------------------------------------------
-- 개요           : 데이터셋별 미검수 · 검수 전(공개 중) · 검수 완료 · 보류
------------------------------------------------------------------------------*/
SELECT A.DATASET_ID                                                           AS DATASET_ID   ---데이터셋 ID
     , B.TITLE                                                                AS TITLE        ---데이터명
     , COUNT(*) FILTER (WHERE A.VERDICT_CD = '미검수')                          AS UNREVIEWED   ---미검수
     , COUNT(*) FILTER (WHERE A.VERDICT_CD = '확인' AND A.APPROVAL_CD IS NULL)   AS AUTO_OPEN    ---검수 전 (자동 분류로 공개 중)
     , COUNT(*) FILTER (WHERE A.APPROVAL_CD = '승인')                           AS CHECKED      ---검수 완료
     , COUNT(*) FILTER (WHERE A.VERDICT_CD = '보류')                            AS HOLD         ---보류
FROM RSCH.DATASET_DOCUMENT            A
LEFT JOIN LATERAL
     (SELECT X.TITLE
      FROM SRCH.SEARCH_DOC X
      WHERE X.DATASET_ID = A.DATASET_ID
      LIMIT 1)                        B                           -- 데이터명
                                      ON TRUE
GROUP BY A.DATASET_ID
       , B.TITLE
ORDER BY AUTO_OPEN DESC
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_ADM_002
-- 화면           : 관리자 > 처리할 일 (검색 갱신 · 시험 기록)
-- API            : GET /api/admin/meta/search
-- Source-Table   : SRCH.REFRESH_RUN
--------------------------------------------------------------------------------
-- Local 파라미터 : 없음
--------------------------------------------------------------------------------
-- 개요           : 최근 갱신 10회 — 보류 · 실패가 있으면 실패 내용 확인
------------------------------------------------------------------------------*/
SELECT A.REFRESH_ID                   AS REFRESH_ID               ---갱신 ID
     , A.TRIGGER_TXT                  AS TRIGGER_TXT              ---갱신 계기
     , A.STARTED_AT                   AS STARTED_AT               ---시작 일시
     , A.STATUS_CD                    AS STATUS                   ---결과 (반영 / 보류 / 실패 / 시험)
     , A.DOC_CNT                      AS DOC_CNT                  ---검색 문서 수
     , A.PASS_CNT                     AS PASS_CNT                 ---시험 통과
     , A.FAIL_CNT                     AS FAIL_CNT                 ---시험 실패
     , A.FAIL_TXT                     AS FAIL_TXT                 ---실패 내용
FROM SRCH.REFRESH_RUN                 A
ORDER BY A.REFRESH_ID DESC
LIMIT 10
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_ADM_003
-- 화면           : 관리자 > AI 모델 관리 (업무 모델별 연결 순서)
-- API            : GET /api/admin/ai/models
-- Source-Table   : AI.MODEL
--------------------------------------------------------------------------------
-- Local 파라미터 : 없음
--------------------------------------------------------------------------------
-- 개요           : 업무 모델마다 앞 연결이 실패하면 다음 연결로 넘어가는 순서
------------------------------------------------------------------------------*/
SELECT A.MODEL_CD                     AS MODEL_CD                 ---업무 모델
     , ARRAY_TO_STRING(A.CHAIN, ' → ')
                                      AS CHAIN                    ---연결 순서
     , A.PARAMS_JSON                  AS PARAMS                   ---호출 설정
FROM AI.MODEL                         A
WHERE 1=1
AND CARDINALITY(A.CHAIN) > 0
ORDER BY A.MODEL_CD
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_ADM_004
-- 화면           : 관리자 > AI 모델 관리 (연결 점검 · 최근 7일 호출)
-- API            : GET /api/admin/ai/endpoints, /api/admin/ai/calls
-- Source-Table   : AI.ENDPOINT, AI.CALL_LOG
--------------------------------------------------------------------------------
-- Local 파라미터 : 없음
--------------------------------------------------------------------------------
-- 개요           : 연결별 상태 · 마지막 점검 결과 · 최근 7일 성공률 · 평균 응답 시간
------------------------------------------------------------------------------*/
SELECT A.ENDPOINT_CD                  AS ENDPOINT_CD              ---연결
     , A.MODEL_NM                     AS MODEL_NM                 ---호출 모델
     , A.STATUS_CD                    AS STATUS                   ---상태 (사용 / 중지)
     , A.LAST_CHECK_OK                AS LAST_CHECK_OK            ---마지막 점검 정상 여부
     , A.LAST_CHECK_MS                AS LAST_CHECK_MS            ---마지막 점검 응답 (ms)
     , B.CALL_CNT                     AS CALL_CNT_7D              ---최근 7일 호출
     , B.OK_RATE                      AS OK_RATE_7D               ---최근 7일 성공률 (%)
     , B.AVG_MS                       AS AVG_MS_7D                ---최근 7일 평균 응답 (ms)
FROM AI.ENDPOINT                      A
LEFT JOIN
     (SELECT X.ENDPOINT_CD
           , COUNT(*)                               AS CALL_CNT
           , ROUND(AVG(X.IS_OK::INT) * 100, 1)      AS OK_RATE
           , ROUND(AVG(X.LATENCY_MS))               AS AVG_MS
      FROM AI.CALL_LOG X
      WHERE X.CALLED_AT > NOW() - INTERVAL '7 days'
      GROUP BY X.ENDPOINT_CD)         B                           -- 최근 7일 호출 집계
                                      ON A.ENDPOINT_CD = B.ENDPOINT_CD
ORDER BY A.ENDPOINT_CD
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_OPS_001
-- 화면           : 관리자 > 운영 현황 (많이 찾은 검색어)
-- API            : GET /api/ops
-- Source-Table   : CMM.EVENT_LOG
--------------------------------------------------------------------------------
-- Local 파라미터 : 없음
--------------------------------------------------------------------------------
-- 개요           : 검색 이벤트 기록에서 검색어별 횟수
------------------------------------------------------------------------------*/
SELECT A.QUERY_TXT                    AS QUERY_TXT                ---검색어
     , COUNT(*)                       AS CNT                      ---횟수
FROM CMM.EVENT_LOG                    A
WHERE 1=1
AND A.EVENT_CD = 'SEARCH'
GROUP BY A.QUERY_TXT
ORDER BY CNT DESC
LIMIT 20
;


/*------------------------------------------------------------------------------
-- 쿼리 ID        : Q_OPS_002
-- 화면           : 관리자 > 운영 현황 (많이 본 데이터셋)
-- API            : GET /api/ops
-- Source-Table   : SRCH.SEARCH_DOC
--------------------------------------------------------------------------------
-- Local 파라미터 : 없음
--------------------------------------------------------------------------------
-- 개요           : 상세 조회수 · 신청 버튼 클릭 수 (이벤트 기록에서 셈한 값)
------------------------------------------------------------------------------*/
SELECT A.TITLE                        AS TITLE                    ---데이터명
     , A.VIEW_CNT                     AS VIEW_CNT                 ---조회
     , A.APPLY_CNT                    AS APPLY_CNT                ---신청 클릭
FROM SRCH.SEARCH_DOC                  A
ORDER BY A.VIEW_CNT DESC
LIMIT 20
;

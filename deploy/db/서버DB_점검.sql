-- 서버 DB 점검 (2026-12-07) — DBeaver 에서 블록별로 실행

-- [1] 올리기 전: 서버 상태 (공용 개발 DB hdbp_dev)
SELECT current_database() AS db, current_user AS usr, current_setting('server_version') AS ver;
SELECT extname, extversion, extnamespace::regnamespace AS sch FROM pg_extension WHERE extname IN ('vector', 'pg_trgm');
--   vector · pg_trgm 둘 다 있고 sch 가 public 이어야 함 (덤프 안의 타입 · 연산자가 public.vector · public.gin_trgm_ops 로 적혀 있음)
SELECT nspname, pg_get_userbyid(nspowner) AS owner, has_schema_privilege(current_user, oid, 'CREATE') AS can_create
  FROM pg_namespace WHERE nspname = 'hdp';
--   관리자가 hdp 를 만들어 준 경우: owner = hdbp_test 또는 can_create = true 여야 함 (12/7 V0013: 스키마 하나로)
--   없으면 DB CREATE 권한이 있어야 우리가 만들 수 있음:
SELECT has_database_privilege(current_user, current_database(), 'CREATE') AS can_create_schema;
SELECT nspname FROM pg_namespace WHERE nspname IN ('com', 'mtdt', 'srch', 'rsch', 'aply', 'ai')
UNION ALL SELECT 'public.schema_migration' WHERE to_regclass('public.schema_migration') IS NOT NULL;
--   0건이어야 함 (예전 스키마 · 적용 기록이 이미 있으면 덮어쓰지 말고 먼저 확인)

-- [2] 올린 뒤: 테이블별 행 수 — 내 PC 와 서버에서 각각 실행해 비교
SELECT table_schema AS sch, table_name AS tbl,
       (xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n FROM %I.%I', table_schema, table_name), false, true, '')))[1]::text::bigint AS cnt
  FROM information_schema.tables
 WHERE table_type = 'BASE TABLE'
   AND (table_schema = 'hdp' OR (table_schema = 'public' AND table_name = 'schema_migration'))
 ORDER BY 1, 2;

-- [3] 올린 뒤: 객체 수 (테이블 · 뷰 · 함수 · 인덱스)
SELECT n.nspname AS sch,
       count(*) FILTER (WHERE c.relkind IN ('r', 'p')) AS tbl,
       count(*) FILTER (WHERE c.relkind = 'v') AS vw,
       count(*) FILTER (WHERE c.relkind = 'i') AS idx,
       (SELECT count(*) FROM pg_proc p WHERE p.pronamespace = n.oid) AS fn
  FROM pg_namespace n LEFT JOIN pg_class c ON c.relnamespace = n.oid
 WHERE n.nspname = 'hdp'
 GROUP BY n.oid, n.nspname ORDER BY 1;

-- [4] 올린 뒤: 적용 기록 — 마지막 줄이 내 PC 와 같아야 함 (12/8 기준 V0016)
SELECT file_nm FROM public.schema_migration ORDER BY 1;

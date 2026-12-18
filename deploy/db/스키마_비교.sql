-- 내 PC DB ↔ 서버 DB 구조 비교 (2026-12-10) — DBeaver 에서 두 DB에 각각 실행
--   [1] 요약: 종류별 지문(md5). 두 DB 결과가 줄마다 같으면 구조 · 이름 · 코멘트가 모두 같음
--   [2] 상세: [1]에서 다른 줄이 있으면 실행해 CSV로 내보내기 → 비교
--   대상: hdp 스키마 (테이블 · 컬럼(이름 · 타입 · 순서 · NULL · 기본값) · 테이블/컬럼 코멘트 · 제약 · 인덱스 · 함수 · 시퀀스 · 뷰) + 적용 기록

-- [1] 요약
WITH d AS (
  -- 테이블 + 코멘트
  SELECT 'table' AS kind, c.relname AS k, coalesce(obj_description(c.oid, 'pg_class'), '') AS v
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'hdp' AND c.relkind IN ('r', 'p')
  UNION ALL
  -- 컬럼 + 타입 · NULL · 기본값 · 코멘트
  SELECT 'column', c.relname || '.' || a.attname,
         a.attnum || '|' || format_type(a.atttypid, a.atttypmod) || '|' || a.attnotnull || '|' ||
         coalesce(pg_get_expr(ad.adbin, ad.adrelid), '') || '|' || coalesce(col_description(c.oid, a.attnum), '')
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
    LEFT JOIN pg_attrdef ad ON ad.adrelid = c.oid AND ad.adnum = a.attnum
   WHERE n.nspname = 'hdp' AND c.relkind IN ('r', 'p')
  UNION ALL
  SELECT 'constraint', cl.relname || '.' || co.conname, pg_get_constraintdef(co.oid)
    FROM pg_constraint co JOIN pg_class cl ON cl.oid = co.conrelid JOIN pg_namespace n ON n.oid = cl.relnamespace
   WHERE n.nspname = 'hdp'
  UNION ALL
  SELECT 'index', indexname, indexdef FROM pg_indexes WHERE schemaname = 'hdp'
  UNION ALL
  SELECT 'function', p.proname || '(' || pg_get_function_identity_arguments(p.oid) || ')',
         md5(pg_get_functiondef(p.oid)) || '|' || coalesce(obj_description(p.oid, 'pg_proc'), '')
    FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'hdp' AND p.prokind = 'f'
  UNION ALL
  SELECT 'view', c.relname, md5(pg_get_viewdef(c.oid)) || '|' || coalesce(obj_description(c.oid, 'pg_class'), '')
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'hdp' AND c.relkind IN ('v', 'm')
  UNION ALL
  SELECT 'sequence', c.relname, '' FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'hdp' AND c.relkind = 'S'
  UNION ALL
  SELECT 'migration', file_nm, '' FROM public.schema_migration
)
SELECT kind, count(*) AS n, md5(string_agg(k || '=' || v, E'\n' ORDER BY k)) AS fingerprint
  FROM d GROUP BY kind ORDER BY kind;

-- [2] 상세 — [1]과 같은 목록을 줄 단위로 (CSV로 내보내 C:\hdp-proto\_xfer\ 에 저장: 스키마_로컬.csv / 스키마_서버.csv)
--   [1]의 WITH d AS (...) 부분을 그대로 쓰고 마지막 SELECT 만 아래로 바꿔 실행
-- SELECT kind, k, v FROM d ORDER BY kind, k;

-- [3] 참고: V0019 는 구조가 아니라 설정 값 변경 — 서버 적용 여부는 이 값으로 확인 (2000 이어야 함)
SELECT task_mdl_cd, clot_stng_cn->>'max_tokens' AS max_tokens FROM hdp.ai_task_mdl WHERE task_mdl_cd = 'ai-search';

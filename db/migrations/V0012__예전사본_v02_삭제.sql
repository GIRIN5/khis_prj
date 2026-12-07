-- V0012 예전 사본 스키마 삭제 (2026-12-07)
--   대상: v02_cmm · v02_hdp · v02_meta · v02_rsch · v02_srch (v0.2 구조의 사본 — 화면 · 배치 어디서도 쓰지 않음)
--   먼저 백업: python -m batch.db_dump --only v02_cmm v02_hdp v02_meta v02_rsch v02_srch
--   안전장치: v02_* 바깥의 객체(뷰 · 함수 · 외래키 등)가 v02_* 를 참조하면 아무것도 지우지 않고 멈춤
--   서버처럼 v02_* 가 없는 DB에서는 아무 일도 하지 않음
--   kci · pmd 는 대상 아님 (손대지 않음)

DO $chk$
DECLARE r record; e text := '';
BEGIN
  FOR r IN
    SELECT DISTINCT a.identity AS who, b.identity AS what
      FROM pg_depend d
      CROSS JOIN LATERAL pg_identify_object(d.classid, d.objid, d.objsubid) a
      CROSS JOIN LATERAL pg_identify_object(d.refclassid, d.refobjid, d.refobjsubid) b
     WHERE d.deptype IN ('n', 'a')
       AND b.schema IN ('v02_cmm', 'v02_hdp', 'v02_meta', 'v02_rsch', 'v02_srch')
       AND coalesce(a.schema,
             CASE d.classid   -- 규칙(뷰 본문) · 트리거 · 기본값 · 정책은 이름에 스키마가 없어서 걸린 테이블의 스키마로 판정
               WHEN 'pg_rewrite'::regclass THEN (SELECT c.relnamespace::regnamespace::text FROM pg_rewrite x JOIN pg_class c ON c.oid = x.ev_class  WHERE x.oid = d.objid)
               WHEN 'pg_trigger'::regclass THEN (SELECT c.relnamespace::regnamespace::text FROM pg_trigger x JOIN pg_class c ON c.oid = x.tgrelid   WHERE x.oid = d.objid)
               WHEN 'pg_attrdef'::regclass THEN (SELECT c.relnamespace::regnamespace::text FROM pg_attrdef x JOIN pg_class c ON c.oid = x.adrelid   WHERE x.oid = d.objid)
               WHEN 'pg_policy'::regclass  THEN (SELECT c.relnamespace::regnamespace::text FROM pg_policy  x JOIN pg_class c ON c.oid = x.polrelid  WHERE x.oid = d.objid)
             END, '') NOT IN ('v02_cmm', 'v02_hdp', 'v02_meta', 'v02_rsch', 'v02_srch')
  LOOP
    e := e || r.who || ' → ' || r.what || '; ';
  END LOOP;
  IF e <> '' THEN RAISE EXCEPTION 'V0012: v02_* 를 참조하는 객체가 있음 — %', e; END IF;

  FOR r IN
    SELECT n.nspname, count(c.oid) FILTER (WHERE c.relkind IN ('r', 'p')) AS n_tbl
      FROM pg_namespace n LEFT JOIN pg_class c ON c.relnamespace = n.oid
     WHERE n.nspname IN ('v02_cmm', 'v02_hdp', 'v02_meta', 'v02_rsch', 'v02_srch')
     GROUP BY 1 ORDER BY 1
  LOOP
    RAISE NOTICE 'V0012: % 삭제 (테이블 %개)', r.nspname, r.n_tbl;
  END LOOP;
END
$chk$;

DROP SCHEMA IF EXISTS v02_cmm  CASCADE;
DROP SCHEMA IF EXISTS v02_hdp  CASCADE;
DROP SCHEMA IF EXISTS v02_meta CASCADE;
DROP SCHEMA IF EXISTS v02_rsch CASCADE;
DROP SCHEMA IF EXISTS v02_srch CASCADE;

-- V0013 스키마를 하나로 합침 (2026-12-07): com · mtdt · srch · rsch · aply · ai → hdp
--   이유: 업무별 스키마 6개를 만들려면 DB 전체 CREATE 권한이 필요함. 스키마 하나면 관리자가 한 줄로 만들어 줄 수 있고
--         덤프 · 복원 · 권한 관리도 단순해짐. 테이블 이름이 모두 달라 합쳐도 겹치는 이름 없음 (주제영역은 정의서 · ERD 로 표현)
--   스키마 이름 hdp 는 임시 — 다른 파트와 논의 후 확정 (바꿀 때도 같은 방식으로 새 마이그레이션)
--   하는 일 (한 트랜잭션 — 하나라도 실패하면 전부 되돌아감)
--     0) 사전 점검: hdp 가 아직 없는지, 6개 스키마 안 객체 이름이 겹치지 않는지
--     1) hdp 스키마 생성 + 예전 스키마에 있던 권한(USAGE 등)을 그대로 부여
--     2) 테이블 · 뷰 · 시퀀스 · 함수 · 타입을 hdp 로 이동 (인덱스 · 제약 · 시퀀스 연결은 테이블을 따라감, 뷰 정의는 자동으로 따라감)
--     3) 함수 본문 · 코멘트 · 데이터(mtdt.atrb 저장 위치) 안의 "스키마.이름" 글자를 hdp.이름 으로
--     4) 빈 스키마 6개 삭제 (남은 객체가 있으면 삭제되지 않고 멈춤)
--   제외: kci · pmd(원천) · public.schema_migration(도구) · 변경이력의 대상 · 항목 글(기록 당시 이름표라 그대로)

DO $mv$
DECLARE
  sch   text[] := ARRAY['com', 'mtdt', 'srch', 'rsch', 'aply', 'ai'];
  r     record;
  names text;
  rx    text;
  def   text;
  ndef  text;
  e     text := '';
  n_fn  int := 0;
  n_cm  int := 0;
BEGIN
  -- 0) 사전 점검 ---------------------------------------------------------
  IF to_regnamespace('hdp') IS NOT NULL THEN RAISE EXCEPTION 'V0013: hdp 스키마가 이미 있음'; END IF;
  FOR r IN SELECT s FROM unnest(sch) s WHERE to_regnamespace(s) IS NULL LOOP
    e := e || r.s || ' ';
  END LOOP;
  IF e <> '' THEN RAISE EXCEPTION 'V0013: 없는 스키마 — % (V0011 을 먼저 적용)', e; END IF;

  FOR r IN
    SELECT relname AS nm, string_agg(relnamespace::regnamespace::text, ',') AS s
      FROM pg_class WHERE relnamespace::regnamespace::text = ANY (sch) GROUP BY relname HAVING count(*) > 1
    UNION ALL
    SELECT proname || '(' || pg_get_function_identity_arguments(oid) || ')', string_agg(pronamespace::regnamespace::text, ',')
      FROM pg_proc WHERE pronamespace::regnamespace::text = ANY (sch)
     GROUP BY proname, pg_get_function_identity_arguments(oid) HAVING count(*) > 1
    UNION ALL
    SELECT typname, string_agg(typnamespace::regnamespace::text, ',')
      FROM pg_type WHERE typnamespace::regnamespace::text = ANY (sch) GROUP BY typname HAVING count(*) > 1
  LOOP
    e := e || r.nm || '(' || r.s || ') ';
  END LOOP;
  IF e <> '' THEN RAISE EXCEPTION 'V0013: 합치면 이름이 겹침 — %', e; END IF;

  -- "스키마.이름" 을 찾는 정규식 (옮기기 전에, 실제 있는 객체 이름으로만)
  SELECT string_agg(nm, '|' ORDER BY length(nm) DESC, nm) INTO names FROM (
    SELECT DISTINCT relname AS nm FROM pg_class WHERE relnamespace::regnamespace::text = ANY (sch)
    UNION SELECT proname FROM pg_proc WHERE pronamespace::regnamespace::text = ANY (sch)
    UNION SELECT typname FROM pg_type WHERE typnamespace::regnamespace::text = ANY (sch) AND typrelid = 0
  ) x;
  rx := '\m(com|mtdt|srch|rsch|aply|ai)\.(' || names || ')\M';

  -- 1) hdp 생성 + 권한 ------------------------------------------------------
  CREATE SCHEMA hdp;
  COMMENT ON SCHEMA hdp IS '보건의료데이터 중개 포털 (공통 · 메타데이터 · 검색 · 연구정보 · 신청 · AI) — 이름은 임시';
  FOR r IN
    SELECT DISTINCT a.privilege_type AS priv, a.grantee
      FROM pg_namespace n, aclexplode(n.nspacl) a
     WHERE n.nspname = ANY (sch) AND a.grantee <> n.nspowner
  LOOP
    EXECUTE format('GRANT %s ON SCHEMA hdp TO %s', r.priv,
                   CASE WHEN r.grantee = 0 THEN 'PUBLIC' ELSE quote_ident(pg_get_userbyid(r.grantee)) END);
  END LOOP;

  -- 2) 이동 -------------------------------------------------------------
  FOR r IN SELECT oid::regclass::text AS obj, relkind FROM pg_class
            WHERE relnamespace::regnamespace::text = ANY (sch) AND relkind IN ('r', 'p') AND NOT relispartition LOOP
    EXECUTE format('ALTER TABLE %s SET SCHEMA hdp', r.obj);
  END LOOP;
  FOR r IN SELECT oid::regclass::text AS obj, relkind FROM pg_class
            WHERE relnamespace::regnamespace::text = ANY (sch) AND relkind IN ('v', 'm') LOOP
    EXECUTE format('ALTER %s %s SET SCHEMA hdp', CASE r.relkind WHEN 'v' THEN 'VIEW' ELSE 'MATERIALIZED VIEW' END, r.obj);
  END LOOP;
  FOR r IN SELECT c.oid::regclass::text AS obj FROM pg_class c       -- 테이블에 딸리지 않은 시퀀스만 (딸린 것은 테이블과 함께 이동함)
            WHERE c.relnamespace::regnamespace::text = ANY (sch) AND c.relkind = 'S'
              AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid AND d.deptype IN ('a', 'i')) LOOP
    EXECUTE format('ALTER SEQUENCE %s SET SCHEMA hdp', r.obj);
  END LOOP;
  FOR r IN SELECT oid::regprocedure::text AS obj, prokind FROM pg_proc WHERE pronamespace::regnamespace::text = ANY (sch) LOOP
    EXECUTE format('ALTER %s %s SET SCHEMA hdp', CASE r.prokind WHEN 'p' THEN 'PROCEDURE' WHEN 'a' THEN 'AGGREGATE' ELSE 'FUNCTION' END, r.obj);
  END LOOP;
  FOR r IN SELECT t.oid::regtype::text AS obj, t.typtype FROM pg_type t    -- 테이블 행 타입 · 배열 타입은 원래 것을 따라감
            WHERE t.typnamespace::regnamespace::text = ANY (sch) AND t.typrelid = 0 AND t.typtype IN ('e', 'd', 'r', 'c') LOOP
    EXECUTE format('ALTER %s %s SET SCHEMA hdp', CASE r.typtype WHEN 'd' THEN 'DOMAIN' ELSE 'TYPE' END, r.obj);
  END LOOP;

  -- 3) 글자 안의 이름 -------------------------------------------------------
  FOR r IN SELECT oid FROM pg_proc WHERE pronamespace = 'hdp'::regnamespace AND prosrc ~ rx LOOP
    def  := pg_get_functiondef(r.oid);
    ndef := regexp_replace(def, rx, 'hdp.\2', 'g');
    IF ndef <> def THEN EXECUTE ndef; n_fn := n_fn + 1; END IF;
  END LOOP;

  FOR r IN
    SELECT d.classoid, d.objoid, d.objsubid, d.description,
           CASE d.classoid
             WHEN 'pg_class'::regclass THEN
               CASE WHEN d.objsubid > 0 THEN format('COLUMN %s.%I', d.objoid::regclass, (SELECT attname FROM pg_attribute WHERE attrelid = d.objoid AND attnum = d.objsubid))
                    ELSE (SELECT CASE relkind WHEN 'v' THEN 'VIEW ' WHEN 'm' THEN 'MATERIALIZED VIEW ' WHEN 'S' THEN 'SEQUENCE ' WHEN 'i' THEN 'INDEX ' ELSE 'TABLE ' END
                            FROM pg_class WHERE oid = d.objoid) || d.objoid::regclass::text END
             WHEN 'pg_proc'::regclass THEN
               (SELECT CASE prokind WHEN 'p' THEN 'PROCEDURE ' ELSE 'FUNCTION ' END FROM pg_proc WHERE oid = d.objoid) || d.objoid::regprocedure::text
             WHEN 'pg_constraint'::regclass THEN
               (SELECT format('CONSTRAINT %I ON %s', conname, conrelid::regclass) FROM pg_constraint WHERE oid = d.objoid AND conrelid <> 0)
             WHEN 'pg_type'::regclass THEN 'TYPE ' || d.objoid::regtype::text
           END AS target
      FROM pg_description d
     WHERE d.description ~ rx
  LOOP
    IF r.target IS NULL THEN
      RAISE NOTICE 'V0013: 코멘트를 고치지 못함 (class %, oid %) — 내용: %', r.classoid::regclass, r.objoid, left(r.description, 80);
      CONTINUE;
    END IF;
    EXECUTE format('COMMENT ON %s IS %L', r.target, regexp_replace(r.description, rx, 'hdp.\2', 'g'));
    n_cm := n_cm + 1;
  END LOOP;

  EXECUTE format($u$UPDATE hdp.atrb SET strg_col_nm = regexp_replace(strg_col_nm, %L, 'hdp.\2', 'g') WHERE strg_col_nm ~ %L$u$, rx, rx);

  -- 4) 빈 스키마 삭제 (CASCADE 아님 — 무엇이든 남아 있으면 여기서 멈춤) --------------------
  FOR r IN SELECT s FROM unnest(sch) s LOOP
    EXECUTE format('DROP SCHEMA %I', r.s);
  END LOOP;

  RAISE NOTICE 'V0013: 완료 — 테이블 %개 · 뷰 %개 · 함수 %개(본문 수정 %개) · 코멘트 수정 %개',
    (SELECT count(*) FROM pg_class WHERE relnamespace = 'hdp'::regnamespace AND relkind IN ('r', 'p')),
    (SELECT count(*) FROM pg_class WHERE relnamespace = 'hdp'::regnamespace AND relkind = 'v'),
    (SELECT count(*) FROM pg_proc  WHERE pronamespace = 'hdp'::regnamespace), n_fn, n_cm;
END
$mv$;

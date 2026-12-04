-- V0010 (12/4) 논문 예전 요약(rsch.document.summary_ko) 삭제
--   summary_ko 는 AI 판정 때 덤으로 나온 1~2문장(데이터셋 쪽으로 치우침)이라 화면 · 검색 모두 새 한 줄 요약(oneline_ko, Claude)으로 바꿈
--   이 칸을 쓰던 뷰 rsch.v_public_document 는 정의에서 이 칸만 빼고 다시 만듦 (권한 · 설명 그대로)
--   실행 전 백업: python -m batch.db_dump
DO $$
DECLARE
  def  text;
  cmt  text;
  g    record;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                  WHERE table_schema = 'rsch' AND table_name = 'document' AND column_name = 'summary_ko') THEN
    RAISE NOTICE 'summary_ko 없음 — 건너뜀';
    RETURN;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_depend dep JOIN pg_rewrite rw ON rw.oid = dep.objid
              WHERE dep.refobjid = 'rsch.v_public_document'::regclass AND rw.ev_class <> 'rsch.v_public_document'::regclass) THEN
    RAISE EXCEPTION 'rsch.v_public_document 를 쓰는 다른 뷰가 있음 — 먼저 확인 필요';
  END IF;
  def := pg_get_viewdef('rsch.v_public_document'::regclass, true);
  cmt := obj_description('rsch.v_public_document'::regclass, 'pg_class');
  def := regexp_replace(def, '\s*d\.summary_ko,', '', 'g');
  IF def ~ 'summary_ko' THEN
    RAISE EXCEPTION '뷰 정의에서 summary_ko 를 못 뺌: %', def;
  END IF;
  CREATE TEMP TABLE _g ON COMMIT DROP AS
    SELECT grantee, privilege_type FROM information_schema.role_table_grants
     WHERE table_schema = 'rsch' AND table_name = 'v_public_document' AND grantee <> current_user;
  DROP VIEW rsch.v_public_document;
  ALTER TABLE rsch.document DROP COLUMN summary_ko;
  EXECUTE 'CREATE VIEW rsch.v_public_document AS ' || def;
  IF cmt IS NOT NULL THEN
    EXECUTE format('COMMENT ON VIEW rsch.v_public_document IS %L', cmt);
  END IF;
  FOR g IN SELECT * FROM _g LOOP
    EXECUTE format('GRANT %s ON rsch.v_public_document TO %I', g.privilege_type, g.grantee);
  END LOOP;
END $$;

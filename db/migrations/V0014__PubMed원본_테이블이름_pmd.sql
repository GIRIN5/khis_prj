-- V0014 PubMed 원본 테이블 이름 통일 (2026-12-07): pmd.pm_* → pmd.pmd_*
--   이유: KCI 원본은 kci.kci_* 이므로 같은 규칙(스키마명_대상)으로 맞춤. 이름은 우리 수집 도구(batch/papers/pubmed_fetch.py)가 정한 것
--   하는 일: 테이블 · 기본키 · 인덱스 이름의 앞머리 pm_ → pmd_ (ix_pm_ → ix_pmd_). 컬럼 · 데이터는 그대로
--   pmd 스키마가 없는 DB(서버 등)에서는 아무 일도 하지 않음

DO $rn$
DECLARE r record; e text := '';
BEGIN
  IF to_regnamespace('pmd') IS NULL THEN
    RAISE NOTICE 'V0014: pmd 스키마 없음 — 건너뜀';
    RETURN;
  END IF;

  -- 사전 점검: 바꿀 이름이 이미 있으면 멈춤
  FOR r IN
    SELECT c.relname FROM pg_class c
     WHERE c.relnamespace = 'pmd'::regnamespace AND c.relname ~ '^(ix_)?pm_'
       AND EXISTS (SELECT 1 FROM pg_class x WHERE x.relnamespace = c.relnamespace
                      AND x.relname = regexp_replace(c.relname, '^(ix_)?pm_', '\1pmd_'))
  LOOP
    e := e || r.relname || ' ';
  END LOOP;
  IF e <> '' THEN RAISE EXCEPTION 'V0014: 바꿀 이름이 이미 있음 — %', e; END IF;

  -- 1) 기본키 · 제약 이름 (제약 이름을 바꾸면 딸린 인덱스 이름도 같이 바뀜)
  FOR r IN SELECT conname, conrelid::regclass::text AS tbl FROM pg_constraint
            WHERE connamespace = 'pmd'::regnamespace AND conname ~ '^pm_' LOOP
    EXECUTE format('ALTER TABLE %s RENAME CONSTRAINT %I TO %I', r.tbl, r.conname, regexp_replace(r.conname, '^pm_', 'pmd_'));
  END LOOP;

  -- 2) 나머지 인덱스
  FOR r IN SELECT relname FROM pg_class
            WHERE relnamespace = 'pmd'::regnamespace AND relkind = 'i' AND relname ~ '^(ix_)?pm_' LOOP
    EXECUTE format('ALTER INDEX pmd.%I RENAME TO %I', r.relname, regexp_replace(r.relname, '^(ix_)?pm_', '\1pmd_'));
  END LOOP;

  -- 3) 테이블
  FOR r IN SELECT relname FROM pg_class
            WHERE relnamespace = 'pmd'::regnamespace AND relkind IN ('r', 'p') AND relname ~ '^pm_' LOOP
    EXECUTE format('ALTER TABLE pmd.%I RENAME TO %I', r.relname, regexp_replace(r.relname, '^pm_', 'pmd_'));
  END LOOP;

  IF EXISTS (SELECT 1 FROM pg_class WHERE relnamespace = 'pmd'::regnamespace AND relname ~ '^(ix_)?pm_') THEN
    RAISE EXCEPTION 'V0014: pm_ 로 시작하는 이름이 남음';
  END IF;
END
$rn$;

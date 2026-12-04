-- 기관 표(cmm.organization) 컬럼 순서 정리 (12/3)
--   PostgreSQL 은 컬럼 순서를 바꾸는 명령이 없어 표를 새로 만들어 옮김 — 데이터 · org_id · 기관코드는 그대로
--   함께 옮기는 것: 제약(PK · UNIQUE · CHECK · FK), 인덱스, 트리거, 코멘트, 권한, 다른 표의 FK, 이 표를 쓰는 뷰
--   새 순서: 기관코드 · org_id · 표기명 · 유형 · 상위 기관 · 설립 구분 · 사용 여부 → 이어짐 · 공식 기록 → 기타 정보 → 등록 · 수정
--   한 트랜잭션(batch.db_migrate) — 검사에 걸리면 아무것도 바뀌지 않음

-- 바뀐 뜻에 맞춰 코멘트 손봄 (새 표로 그대로 옮겨짐)
COMMENT ON COLUMN cmm.organization.org_id    IS '기관 일련번호 — 다른 표 연결용 내부 번호 (등록 순서, 밖으로 내보내지 않음)';
COMMENT ON COLUMN cmm.organization.is_active IS '사용 여부 — false = 다른 기관으로 합쳐졌거나 없어진 기관 (화면 · 검색에 안 보임, 이력 때문에 지우지 않음)';
COMMENT ON COLUMN cmm.organization.successor_org_id IS '이어진 기관 — 합쳐지거나 개편된 기관이 이어진 곳 (예: 통계청 → 국가데이터처)';

DO $mv$
DECLARE
    want text[] := ARRAY['org_cd', 'org_id', 'org_nm', 'org_type_cd', 'parent_org_id', 'found_type_cd', 'is_active',
                         'successor_org_id',
                         'official_src_cd', 'official_src_key', 'basis_url', 'basis_file_nm', 'confirmed_by', 'confirmed_dt',
                         'biz_reg_no', 'ndi_token', 'region_nm', 'link_method_cd', 'homepage_url',
                         'created_at', 'created_by', 'updated_at', 'updated_by'];
    t regclass := 'cmm.organization'::regclass;
    cols text[]; ddl text[] := '{}'; c record; r record; n int;
    fks jsonb := '[]'; vws jsonb := '[]'; own jsonb := '[]'; idx text[] := '{}'; trg text[] := '{}';
    ccm jsonb; tcm text; stmt text; grants text[] := '{}'; seq_last bigint; seq_called boolean;
BEGIN
    -- 0) 지금 컬럼이 모두 새 순서 목록에 있는지 (없는 컬럼은 맨 뒤에 붙임)
    SELECT array_agg(attname::text ORDER BY attnum) INTO cols FROM pg_attribute WHERE attrelid = t AND attnum > 0 AND NOT attisdropped;
    IF NOT want <@ cols THEN RAISE EXCEPTION '새 순서 목록에 DB에 없는 컬럼이 있음: %', (SELECT array_agg(x) FROM unnest(want) x WHERE x <> ALL (cols)); END IF;
    want := want || ARRAY(SELECT x FROM unnest(cols) WITH ORDINALITY u(x, o) WHERE x <> ALL (want) ORDER BY o);

    -- 1) 옮길 것 기록
    SELECT jsonb_object_agg(attname, col_description(t, attnum)) INTO ccm FROM pg_attribute WHERE attrelid = t AND attnum > 0 AND NOT attisdropped;
    tcm := obj_description(t, 'pg_class');
    FOR r IN SELECT conrelid::regclass::text tbl, conname, pg_get_constraintdef(oid) def FROM pg_constraint
              WHERE confrelid = t AND conrelid <> t LOOP
        fks := fks || jsonb_build_object('tbl', r.tbl, 'nm', r.conname, 'def', r.def);
    END LOOP;
    FOR r IN SELECT conname, pg_get_constraintdef(oid) def, contype FROM pg_constraint WHERE conrelid = t AND contype <> 'n'   -- NOT NULL(PG18 부터 제약으로 따로 보임)은 컬럼 정의에 들어 있음
              ORDER BY CASE contype WHEN 'p' THEN 1 WHEN 'u' THEN 2 WHEN 'c' THEN 3 ELSE 4 END LOOP
        own := own || jsonb_build_object('nm', r.conname, 'def', r.def);
    END LOOP;
    SELECT coalesce(array_agg(pg_get_indexdef(i.indexrelid)), '{}') INTO idx FROM pg_index i
     WHERE i.indrelid = t AND NOT EXISTS (SELECT 1 FROM pg_constraint k WHERE k.conindid = i.indexrelid AND k.conrelid = t);
    SELECT coalesce(array_agg(pg_get_triggerdef(oid)), '{}') INTO trg FROM pg_trigger WHERE tgrelid = t AND NOT tgisinternal;
    SELECT coalesce(array_agg(format('GRANT %s ON cmm.organization TO %s', a.privilege_type,
                     CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE quote_ident(pg_get_userbyid(a.grantee)) END)), '{}')
      INTO grants FROM pg_class cl, aclexplode(cl.relacl) a WHERE cl.oid = t AND a.grantee <> cl.relowner;
    -- 이 표를 쓰는 뷰 (뷰를 쓰는 뷰까지)
    FOR r IN WITH RECURSIVE v(oid, lvl) AS (
                 SELECT DISTINCT rw.ev_class, 1 FROM pg_depend d JOIN pg_rewrite rw ON rw.oid = d.objid
                  WHERE d.refobjid = t AND rw.ev_class <> t
                 UNION
                 SELECT DISTINCT rw.ev_class, v.lvl + 1 FROM v JOIN pg_depend d ON d.refobjid = v.oid
                   JOIN pg_rewrite rw ON rw.oid = d.objid WHERE rw.ev_class <> v.oid)
             SELECT cl.oid::regclass::text nm, cl.relkind, pg_get_viewdef(cl.oid) def, max(v.lvl) lvl,
                    obj_description(cl.oid, 'pg_class') cm,
                    (SELECT jsonb_object_agg(attname, col_description(cl.oid, attnum)) FROM pg_attribute
                      WHERE attrelid = cl.oid AND attnum > 0 AND col_description(cl.oid, attnum) IS NOT NULL) ccm
               FROM v JOIN pg_class cl ON cl.oid = v.oid GROUP BY cl.oid ORDER BY max(v.lvl) LOOP
        IF r.relkind <> 'v' THEN RAISE EXCEPTION '일반 뷰가 아닌 의존 객체가 있음: % (%) — 중단', r.nm, r.relkind; END IF;
        vws := vws || jsonb_build_object('nm', r.nm, 'def', r.def, 'lvl', r.lvl, 'cm', r.cm, 'ccm', r.ccm);
    END LOOP;

    -- 2) 다른 표의 FK · 뷰를 잠시 뗌
    FOR r IN SELECT * FROM jsonb_to_recordset(fks) x(tbl text, nm text, def text) LOOP
        EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', r.tbl, r.nm);
    END LOOP;
    FOR r IN SELECT * FROM jsonb_to_recordset(vws) x(nm text, lvl int) ORDER BY lvl DESC LOOP
        EXECUTE format('DROP VIEW %s', r.nm);
    END LOOP;

    -- 3) 새 순서로 표 만들기 → 데이터 옮김
    FOR c IN SELECT a.attname, format_type(a.atttypid, a.atttypmod) typ, a.attnotnull nn, a.attidentity idt,
                    pg_get_expr(d.adbin, d.adrelid) dflt, u.o
               FROM unnest(want) WITH ORDINALITY u(nm, o)
               JOIN pg_attribute a ON a.attrelid = t AND a.attname = u.nm
               LEFT JOIN pg_attrdef d ON d.adrelid = t AND d.adnum = a.attnum ORDER BY u.o LOOP
        ddl := ddl || (quote_ident(c.attname) || ' ' || c.typ
                || CASE c.idt WHEN 'a' THEN ' GENERATED ALWAYS AS IDENTITY' WHEN 'd' THEN ' GENERATED BY DEFAULT AS IDENTITY' ELSE '' END
                || CASE WHEN c.dflt IS NOT NULL THEN ' DEFAULT ' || c.dflt ELSE '' END
                || CASE WHEN c.nn THEN ' NOT NULL' ELSE '' END);
    END LOOP;
    SELECT last_value, is_called INTO seq_last, seq_called FROM cmm.organization_org_id_seq;
    EXECUTE 'CREATE TABLE cmm.organization_new (' || array_to_string(ddl, ', ') || ')';
    EXECUTE format('INSERT INTO cmm.organization_new (%s) OVERRIDING SYSTEM VALUE SELECT %s FROM cmm.organization',
                   (SELECT string_agg(quote_ident(x), ', ') FROM unnest(want) x), (SELECT string_agg(quote_ident(x), ', ') FROM unnest(want) x));
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n <> (SELECT count(*) FROM cmm.organization) THEN RAISE EXCEPTION '옮긴 행 수가 다름'; END IF;

    DROP TABLE cmm.organization;
    ALTER TABLE cmm.organization_new RENAME TO organization;
    ALTER SEQUENCE cmm.organization_new_org_id_seq RENAME TO organization_org_id_seq;
    PERFORM setval('cmm.organization_org_id_seq', seq_last, seq_called);
    -- PG18: 새 표를 만들 때 붙은 NOT NULL 제약 이름(organization_new_…)을 원래 이름으로
    FOR r IN SELECT conname FROM pg_constraint WHERE conrelid = 'cmm.organization'::regclass AND conname LIKE 'organization\_new\_%' LOOP
        EXECUTE format('ALTER TABLE cmm.organization RENAME CONSTRAINT %I TO %I', r.conname, 'organization_' || substr(r.conname, 18));
    END LOOP;

    -- 4) 제약 · 인덱스 · 트리거 · 코멘트 · 권한 다시
    FOR r IN SELECT * FROM jsonb_to_recordset(own) x(nm text, def text) LOOP
        EXECUTE format('ALTER TABLE cmm.organization ADD CONSTRAINT %I %s', r.nm, r.def);
    END LOOP;
    FOREACH stmt IN ARRAY idx LOOP EXECUTE stmt; END LOOP;
    FOREACH stmt IN ARRAY trg LOOP EXECUTE stmt; END LOOP;
    FOREACH stmt IN ARRAY grants LOOP EXECUTE stmt; END LOOP;
    EXECUTE format('COMMENT ON TABLE cmm.organization IS %L', tcm);
    FOR r IN SELECT key, value #>> '{}' v FROM jsonb_each(ccm) LOOP
        EXECUTE format('COMMENT ON COLUMN cmm.organization.%I IS %L', r.key, r.v);
    END LOOP;

    -- 5) 다른 표의 FK · 뷰 다시
    FOR r IN SELECT * FROM jsonb_to_recordset(fks) x(tbl text, nm text, def text) LOOP
        EXECUTE format('ALTER TABLE %s ADD CONSTRAINT %I %s', r.tbl, r.nm, r.def);
    END LOOP;
    FOR r IN SELECT * FROM jsonb_to_recordset(vws) x(nm text, def text, lvl int, cm text, ccm jsonb) ORDER BY lvl LOOP
        EXECUTE format('CREATE VIEW %s AS %s', r.nm, r.def);
        IF r.cm IS NOT NULL THEN EXECUTE format('COMMENT ON VIEW %s IS %L', r.nm, r.cm); END IF;
        FOR c IN SELECT key, value #>> '{}' v FROM jsonb_each(coalesce(r.ccm, '{}')) LOOP
            EXECUTE format('COMMENT ON COLUMN %s.%I IS %L', r.nm, c.key, c.v);
        END LOOP;
    END LOOP;

    -- 6) 확인: 모든 컬럼에 코멘트
    SELECT string_agg(attname, ', ') INTO stmt FROM pg_attribute
     WHERE attrelid = 'cmm.organization'::regclass AND attnum > 0 AND NOT attisdropped
       AND coalesce(col_description(attrelid, attnum), '') = '';
    IF stmt IS NOT NULL THEN RAISE EXCEPTION '코멘트 없는 컬럼: %', stmt; END IF;
END $mv$;

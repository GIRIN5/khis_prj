-- V0016 테이블 이름 앞에 업무영역을 붙임 (2026-12-08): cd → com_cd, datst → mtdt_datst, ltrt → rsch_ltrt …
--   이유: V0013 에서 스키마 6개를 hdp 하나로 합치면서, 스키마가 하던 "어느 업무 테이블인지" 구분이 이름에서 사라짐
--         (cd · inst · pvsn 만으로는 업무를 알 수 없고, srch_cnd(논문 수집 조건) · rsch_design(신청) · datst_ltrt(논문)처럼 이름과 업무가 어긋난 것도 있었음)
--   규칙: 예전 스키마 이름(com · mtdt · srch · rsch · aply · ai)을 그대로 접두어로 + V0011 표준 이름
--         이미 그 업무영역으로 시작하는 이름은 그대로 (mtdt_vl · srch_doc · aply_doc …)
--         tb_ 같은 형식 접두어는 붙이지 않음 (모든 테이블에 같은 글자라 정보가 늘지 않음, 행안부 지침에도 테이블 이름 형식은 없음)
--         뷰는 v_ + 업무영역 (v_nocs → v_mtdt_nocs). 함수 · 프로시저 이름은 그대로
--   하는 일 (한 트랜잭션)
--     0) 사전 점검: 바꿀 이름이 모두 있고 새 이름이 없는지, 대응표에 없는 테이블 · 뷰가 hdp 에 없는지
--     1) 테이블 · 뷰 이름 변경
--     2) 그 테이블의 제약(pk_ · fk_ · uk_ · ck_) · 인덱스(ix_ · ux_) · 시퀀스(sq_) 이름 안의 테이블 이름도 같이 변경
--        (이름이 '접두_예전테이블' 로 시작하는 것만 — 다른 모양은 바꾸지 않고 알림으로 남김)
--     3) 함수 본문 · 코멘트 · hdp.mtdt_atrb 저장 위치 안의 'hdp.예전이름' 글자를 새 이름으로
--     4) 다른 데이터 칸에 'hdp.예전이름' 글자가 남았는지 세어서 알림 (고치지는 않음)
--   제외: 변경이력(com_chg_hstry)의 대상 테이블 이름 · 코드 안의 논리 이름표(cmm.organization 등) — 기록 당시 이름표라 그대로

DO $mv$
DECLARE
  m jsonb := '{
    "clot_log":"ai_clot_log", "mdl_lnkg":"ai_mdl_lnkg", "task_mdl":"ai_task_mdl", "lrn_data":"ai_lrn_data",
    "utztn_aply":"aply_utztn_aply", "doc_tmplt":"aply_doc_tmplt", "doc_mdfcn_hstry":"aply_doc_mdfcn_hstry",
    "rsch_design":"aply_rsch_design", "cohrt_inq":"aply_cohrt_inq", "cohrt_inq_cnvy":"aply_cohrt_inq_cnvy",
    "agt":"com_agt", "chg_hstry":"com_chg_hstry", "cd_group":"com_cd_group", "cd":"com_cd", "evt_log":"com_evt_log",
    "inst_nm_list":"com_inst_nm_list", "ofcl_inst_list":"com_ofcl_inst_list", "inst":"com_inst",
    "atrb":"mtdt_atrb", "ctlg":"mtdt_ctlg", "datst_artcl":"mtdt_datst_artcl", "datst_tbl":"mtdt_datst_tbl", "datst":"mtdt_datst",
    "datst_jgmt":"mtdt_datst_jgmt", "datst_ver":"mtdt_datst_ver", "mdfcn_dmnd":"mtdt_mdfcn_dmnd", "dtbk":"mtdt_dtbk",
    "load_bndl":"mtdt_load_bndl", "pvsn":"mtdt_pvsn", "std_ver":"mtdt_std_ver", "std_ver_atrb":"mtdt_std_ver_atrb",
    "qlty_dgns_rslt":"mtdt_qlty_dgns_rslt", "sou_doc":"mtdt_sou_doc",
    "datst_ltrt":"rsch_datst_ltrt", "ltrt":"rsch_ltrt", "ltrt_aut":"rsch_ltrt_aut", "rscr":"rsch_rscr", "rscr_rul":"rsch_rscr_rul",
    "srch_cnd":"rsch_srch_cnd",
    "v_nocs":"v_mtdt_nocs", "v_stsf_prst":"v_mtdt_stsf_prst", "v_vl_inq":"v_mtdt_vl_inq", "v_rls_ltrt":"v_rsch_rls_ltrt",
    "v_updt_hldof":"v_srch_updt_hldof"}';
  keep  text[] := ARRAY['aply_doc', 'aply_hstry', 'aply_trgt', 'mtdt_vl', 'srch_doc', 'srch_wgvl', 'srch_test_case', 'srch_updt_hstry'];
  hdp   oid;
  r     record;
  k     text;
  v     text;
  rx    text;
  def   text;
  ndef  text;
  e     text := '';
  nm    text;
  n_tb  int := 0;
  n_obj int := 0;
  n_fn  int := 0;
  n_cm  int := 0;
  n_at  int := 0;
  cnt   bigint;
BEGIN
  hdp := to_regnamespace('hdp');
  IF hdp IS NULL THEN RAISE EXCEPTION 'V0016: hdp 스키마 없음 (V0013 을 먼저 적용)'; END IF;

  -- 0) 사전 점검 ---------------------------------------------------------
  FOR k, v IN SELECT * FROM jsonb_each_text(m) LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_class WHERE relnamespace = hdp AND relname = k AND relkind IN ('r', 'p', 'v', 'm')) THEN
      e := e || '없음:' || k || ' ';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_class WHERE relnamespace = hdp AND relname = v) THEN
      e := e || '이미있음:' || v || ' ';
    END IF;
  END LOOP;
  FOR r IN SELECT relname FROM pg_class
            WHERE relnamespace = hdp AND relkind IN ('r', 'p', 'v', 'm') AND NOT relispartition
              AND NOT (m ? relname) AND relname <> ALL (keep) LOOP
    e := e || '대응표에없음:' || r.relname || ' ';
  END LOOP;
  IF e <> '' THEN RAISE EXCEPTION 'V0016: 사전 점검 실패 — %', e; END IF;

  -- 'hdp.예전이름' 을 찾는 정규식 (긴 이름부터 — datst_ver 가 datst 보다 먼저)
  SELECT string_agg(key, '|' ORDER BY length(key) DESC, key) INTO rx FROM jsonb_object_keys(m) key;
  rx := '\mhdp\.(' || rx || ')\M';

  -- 1) + 2) 이름 변경 -----------------------------------------------------
  FOR k, v IN SELECT * FROM jsonb_each_text(m) ORDER BY 1 LOOP
    SELECT oid, relkind INTO r FROM pg_class WHERE relnamespace = hdp AND relname = k;
    -- 제약 (pk/uk 는 같은 이름의 인덱스도 함께 바뀜)
    FOR nm IN SELECT conname FROM pg_constraint WHERE conrelid = r.oid LOOP
      IF nm ~ ('^(pk|fk|uk|ck|ux)_' || k || '(_|$)') THEN
        EXECUTE format('ALTER TABLE hdp.%I RENAME CONSTRAINT %I TO %I', k, nm,
                       regexp_replace(nm, '^(pk|fk|uk|ck|ux)_' || k, '\1_' || v));
        n_obj := n_obj + 1;
      ELSE
        RAISE NOTICE 'V0016: 제약 이름 모양이 달라 그대로 둠 — %.%', k, nm;
      END IF;
    END LOOP;
    -- 제약에 딸리지 않은 인덱스
    FOR nm IN SELECT i.relname FROM pg_index x JOIN pg_class i ON i.oid = x.indexrelid
               WHERE x.indrelid = r.oid AND NOT EXISTS (SELECT 1 FROM pg_constraint c WHERE c.conindid = x.indexrelid AND c.conrelid = r.oid) LOOP
      IF nm ~ ('^(ix|ux|uk)_' || k || '(_|$)') THEN
        EXECUTE format('ALTER INDEX hdp.%I RENAME TO %I', nm, regexp_replace(nm, '^(ix|ux|uk)_' || k, '\1_' || v));
        n_obj := n_obj + 1;
      ELSE
        RAISE NOTICE 'V0016: 인덱스 이름 모양이 달라 그대로 둠 — %', nm;
      END IF;
    END LOOP;
    -- 테이블에 딸린 시퀀스 (serial · identity)
    FOR nm IN SELECT s.relname FROM pg_depend d JOIN pg_class s ON s.oid = d.objid
               WHERE d.classid = 'pg_class'::regclass AND d.refobjid = r.oid AND d.deptype IN ('a', 'i') AND s.relkind = 'S' LOOP
      IF nm ~ ('^sq_' || k || '_') THEN
        EXECUTE format('ALTER SEQUENCE hdp.%I RENAME TO %I', nm, regexp_replace(nm, '^sq_' || k, 'sq_' || v));
        n_obj := n_obj + 1;
      ELSE
        RAISE NOTICE 'V0016: 시퀀스 이름 모양이 달라 그대로 둠 — %', nm;
      END IF;
    END LOOP;
    -- 테이블 · 뷰
    EXECUTE format('ALTER %s hdp.%I RENAME TO %I',
                   CASE r.relkind WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW' ELSE 'TABLE' END, k, v);
    n_tb := n_tb + 1;
  END LOOP;

  -- 3) 글자 안의 이름 -------------------------------------------------------
  FOR r IN SELECT oid FROM pg_proc WHERE pronamespace = hdp AND prosrc ~ rx LOOP
    def := pg_get_functiondef(r.oid);
    ndef := def;
    FOR k, v IN SELECT * FROM jsonb_each_text(m) ORDER BY length(key) DESC LOOP
      ndef := regexp_replace(ndef, '\mhdp\.' || k || '\M', 'hdp.' || v, 'g');
    END LOOP;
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
             WHEN 'pg_namespace'::regclass THEN 'SCHEMA ' || quote_ident((SELECT nspname FROM pg_namespace WHERE oid = d.objoid))
           END AS target
      FROM pg_description d
     WHERE d.description ~ rx
  LOOP
    IF r.target IS NULL THEN
      RAISE NOTICE 'V0016: 코멘트를 고치지 못함 (class %, oid %) — 내용: %', r.classoid::regclass, r.objoid, left(r.description, 80);
      CONTINUE;
    END IF;
    def := r.description;
    FOR k, v IN SELECT * FROM jsonb_each_text(m) ORDER BY length(key) DESC LOOP
      def := regexp_replace(def, '\mhdp\.' || k || '\M', 'hdp.' || v, 'g');
    END LOOP;
    EXECUTE format('COMMENT ON %s IS %L', r.target, def);
    n_cm := n_cm + 1;
  END LOOP;

  -- mtdt_atrb.strg_col_nm (속성 값이 저장된 위치 'hdp.테이블.컬럼')
  FOR k, v IN SELECT * FROM jsonb_each_text(m) ORDER BY length(key) DESC LOOP
    UPDATE hdp.mtdt_atrb SET strg_col_nm = regexp_replace(strg_col_nm, '\mhdp\.' || k || '\M', 'hdp.' || v, 'g')
     WHERE strg_col_nm ~ ('\mhdp\.' || k || '\M');
    GET DIAGNOSTICS cnt = ROW_COUNT;
    n_at := n_at + cnt;
  END LOOP;

  -- 4) 다른 데이터 칸에 남은 'hdp.예전이름' 세기 (알림만) ------------------------------
  FOR r IN SELECT c.relname t, a.attname col FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
            WHERE c.relnamespace = hdp AND c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped
              AND a.atttypid IN ('text'::regtype, 'varchar'::regtype, 'bpchar'::regtype, 'jsonb'::regtype, 'json'::regtype)
              AND NOT (c.relname = 'mtdt_atrb' AND a.attname = 'strg_col_nm') LOOP
    EXECUTE format('SELECT count(*) FROM hdp.%I WHERE %I::text ~ %L', r.t, r.col, rx) INTO cnt;
    IF cnt > 0 THEN RAISE NOTICE 'V0016: 데이터에 예전 이름 글자가 남음 — %.% (%행)', r.t, r.col, cnt; END IF;
  END LOOP;

  RAISE NOTICE 'V0016: 완료 — 테이블·뷰 %개 이름 변경 · 제약/인덱스/시퀀스 %개 · 함수 본문 %개 · 코멘트 %개 · 저장 위치 %행',
    n_tb, n_obj, n_fn, n_cm, n_at;
END
$mv$;

-- V0023 데이터 유형(임상 · 공공 · R&D) 다중값 (2026-12-18)
--   결정(12/18): 한 데이터셋에 유형 여러 개 허용 · 비울 수 없음(최소 1개) · 응답은 dataTypes[] 배열
--   저장: 연결 테이블 hdp.mtdt_datst_se (데이터셋 1 : 유형 N, 코드표 CATEGORY 값만) — 검색 문서에는 배열 srch_doc.datst_se_list
--   판정(임시 기준, 기준결정대장): 데이터 관리기관(제공 기관)의 기관 분류로 기계적으로 — 유형마다 따로 판정해 맞는 것 전부
--     임상  = 기관 유형 '의료기관'
--     공공  = 설립 구분 '공공'
--     R&D   = 기관 유형 '연구기관' · '학회·협회'
--     컨소시엄은 '구성 기관 유형'(com_inst.cpst_inst_type_cd)을 기관 유형 대신 씀
--     하나도 안 맞으면 지금 값(mtdt_datst.datst_se_cd, 창구 기준)
--   판정 구분: '자동'(판정 함수가 넣음, 다시 판정하면 갈아 끼움) · '수동'(사람이 지정, 그 데이터셋은 자동 판정 안 함)
--   기존 칸 mtdt_datst.datst_se_cd 는 API · 웹이 모두 새 칸으로 옮긴 뒤 다른 번호로 지움
SET search_path = hdp, public;

-- 1) 기관: 컨소시엄의 구성 기관 유형 -------------------------------------------
ALTER TABLE com_inst ADD COLUMN IF NOT EXISTS cpst_inst_type_cd varchar(20);
COMMENT ON COLUMN com_inst.cpst_inst_type_cd IS '구성 기관 유형 코드 — 컨소시엄일 때만, 구성 기관들의 주된 기능 (공통코드 ORG_TYPE) · 데이터 유형 판정에 씀';

CREATE OR REPLACE FUNCTION hdp.inst_cpst_check() RETURNS trigger LANGUAGE plpgsql AS $f$
BEGIN
  IF NEW.cpst_inst_type_cd IS NOT NULL THEN
    IF NEW.inst_type_cd IS DISTINCT FROM '컨소시엄' THEN
      RAISE EXCEPTION '구성 기관 유형은 컨소시엄에만 넣음: % (%)', NEW.inst_nm, NEW.inst_type_cd;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM hdp.com_cd c JOIN hdp.com_cd_group g USING (cd_group_sn)
                    WHERE g.cd_group_cd = 'ORG_TYPE' AND c.cd_nm = NEW.cpst_inst_type_cd AND c.use_yn = 'Y'
                      AND c.cd_nm <> '컨소시엄') THEN
      RAISE EXCEPTION '구성 기관 유형 값이 공통코드 ORG_TYPE 에 없음: %', NEW.cpst_inst_type_cd;
    END IF;
  END IF;
  RETURN NEW;
END $f$;
DROP TRIGGER IF EXISTS inst_cpst_check ON com_inst;
CREATE TRIGGER inst_cpst_check BEFORE INSERT OR UPDATE ON com_inst FOR EACH ROW EXECUTE FUNCTION hdp.inst_cpst_check();

DO $c$
DECLARE n int;
BEGIN
  SELECT count(*) INTO n FROM com_inst WHERE inst_sn IN (17, 46) AND inst_type_cd = '컨소시엄'
     AND inst_nm IN ('국립대병원 (부산대, 전남대, 경북대)', '의료데이터중심병원 참여기관');
  IF n <> 2 THEN RAISE EXCEPTION '컨소시엄 기관 2곳(17 · 46) 이름 · 유형이 예상과 다름 — 중단'; END IF;
END $c$;
UPDATE com_inst SET cpst_inst_type_cd = '의료기관' WHERE inst_sn IN (17, 46);   -- 두 곳 모두 구성 기관이 병원

-- 2) 연결 테이블 -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS mtdt_datst_se (
  datst_sn    bigint      NOT NULL REFERENCES mtdt_datst (datst_sn),
  datst_se_cd varchar(10) NOT NULL,
  jgmt_se_cd  varchar(10) NOT NULL DEFAULT '자동' CHECK (jgmt_se_cd IN ('자동', '수동')),
  rgtr_id     varchar(64) NOT NULL DEFAULT current_user,
  reg_dt      timestamp   NOT NULL DEFAULT now(),
  PRIMARY KEY (datst_sn, datst_se_cd)
);
COMMENT ON TABLE  mtdt_datst_se IS '데이터셋 구분 — 데이터 유형(임상 · 공공 · R&D), 한 데이터셋에 여러 개 · 최소 1개 (12/18 V0023)';
COMMENT ON COLUMN mtdt_datst_se.datst_sn    IS '데이터셋 일련번호';
COMMENT ON COLUMN mtdt_datst_se.datst_se_cd IS '데이터셋 구분 코드 (공통코드 CATEGORY)';
COMMENT ON COLUMN mtdt_datst_se.jgmt_se_cd  IS '판정 구분 — 자동(판정 함수) / 수동(담당자 지정, 자동 판정에서 제외)';
COMMENT ON COLUMN mtdt_datst_se.rgtr_id     IS '등록자 ID';
COMMENT ON COLUMN mtdt_datst_se.reg_dt      IS '등록 일시';

CREATE OR REPLACE FUNCTION hdp.datst_se_code_check() RETURNS trigger LANGUAGE plpgsql AS $f$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM hdp.com_cd c JOIN hdp.com_cd_group g USING (cd_group_sn)
                  WHERE g.cd_group_cd = 'CATEGORY' AND c.cd = NEW.datst_se_cd AND c.use_yn = 'Y') THEN
    RAISE EXCEPTION '데이터 유형 값이 공통코드 CATEGORY 에 없음: %', NEW.datst_se_cd;
  END IF;
  RETURN NEW;
END $f$;
DROP TRIGGER IF EXISTS datst_se_code_check ON mtdt_datst_se;
CREATE TRIGGER datst_se_code_check BEFORE INSERT OR UPDATE ON mtdt_datst_se FOR EACH ROW EXECUTE FUNCTION hdp.datst_se_code_check();

-- 3) 판정 함수 (기계적 기준 — 여기 한 곳에만 둠) ---------------------------------
CREATE OR REPLACE FUNCTION hdp.judge_datst_se(p_dataset_ids bigint[] DEFAULT NULL, p_user text DEFAULT '판정 함수')
RETURNS integer LANGUAGE plpgsql AS $f$
DECLARE n integer;
BEGIN
  CREATE TEMP TABLE IF NOT EXISTS _dse (datst_sn bigint, cds text[]) ON COMMIT DROP;
  DELETE FROM _dse;
  INSERT INTO _dse
  SELECT t.datst_sn,
         CASE WHEN cardinality(t.a) > 0 THEN t.a ELSE ARRAY[t.old_cd] END
    FROM (SELECT d.datst_sn, d.datst_se_cd old_cd,
                 array_remove(ARRAY[
                   CASE WHEN coalesce(CASE WHEN i.inst_type_cd = '컨소시엄' THEN i.cpst_inst_type_cd END, i.inst_type_cd) = '의료기관' THEN '임상' END,
                   CASE WHEN i.fndn_se_cd = '공공' THEN '공공' END,
                   CASE WHEN coalesce(CASE WHEN i.inst_type_cd = '컨소시엄' THEN i.cpst_inst_type_cd END, i.inst_type_cd) IN ('연구기관', '학회·협회') THEN 'R&D' END
                 ], NULL) a
            FROM hdp.mtdt_datst d
            JOIN hdp.mtdt_datst_ver v ON v.datst_ver_sn = d.now_ver_sn
            JOIN hdp.com_inst i ON i.inst_sn = v.pvsn_inst_sn
           WHERE d.oper_stts_cd = '운영'
             AND (p_dataset_ids IS NULL OR d.datst_sn = ANY (p_dataset_ids))
             AND NOT EXISTS (SELECT 1 FROM hdp.mtdt_datst_se s WHERE s.datst_sn = d.datst_sn AND s.jgmt_se_cd = '수동')) t;
  DELETE FROM hdp.mtdt_datst_se s USING _dse x WHERE s.datst_sn = x.datst_sn AND s.jgmt_se_cd = '자동';
  INSERT INTO hdp.mtdt_datst_se (datst_sn, datst_se_cd, jgmt_se_cd, rgtr_id)
  SELECT x.datst_sn, c, '자동', p_user FROM _dse x, unnest(x.cds) c WHERE c IS NOT NULL;
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END $f$;
COMMENT ON FUNCTION hdp.judge_datst_se(bigint[], text) IS '데이터 유형 자동 판정 (12/18 임시 기준) — 제공 기관의 기관 분류로 임상 · 공공 · R&D, 수동 지정 데이터셋은 건드리지 않음';

-- 4) 비울 수 없음: 커밋 시점에 운영 데이터셋마다 1개 이상 ---------------------------
CREATE OR REPLACE FUNCTION hdp.datst_se_required() RETURNS trigger LANGUAGE plpgsql AS $f$
DECLARE sn bigint;
BEGIN
  sn := CASE WHEN TG_OP = 'DELETE' THEN OLD.datst_sn ELSE NEW.datst_sn END;
  IF EXISTS (SELECT 1 FROM hdp.mtdt_datst d WHERE d.datst_sn = sn AND d.oper_stts_cd = '운영')
     AND NOT EXISTS (SELECT 1 FROM hdp.mtdt_datst_se s WHERE s.datst_sn = sn) THEN
    IF TG_TABLE_NAME = 'mtdt_datst' THEN
      PERFORM hdp.judge_datst_se(ARRAY[sn], '등록 시 자동');        -- 새 데이터셋은 커밋 때 자동 판정
    END IF;
    IF NOT EXISTS (SELECT 1 FROM hdp.mtdt_datst_se s WHERE s.datst_sn = sn) THEN
      RAISE EXCEPTION '데이터 유형이 하나도 없는 운영 데이터셋: datst_sn %', sn;
    END IF;
  END IF;
  RETURN NULL;
END $f$;
DROP TRIGGER IF EXISTS datst_se_required ON mtdt_datst_se;
CREATE CONSTRAINT TRIGGER datst_se_required AFTER INSERT OR UPDATE OR DELETE ON mtdt_datst_se
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION hdp.datst_se_required();
DROP TRIGGER IF EXISTS datst_se_required ON mtdt_datst;
CREATE CONSTRAINT TRIGGER datst_se_required AFTER INSERT OR UPDATE OF oper_stts_cd, now_ver_sn ON mtdt_datst
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION hdp.datst_se_required();

-- 5) 첫 판정 ------------------------------------------------------------------
SELECT hdp.judge_datst_se(NULL, 'V0023');

-- 6) 검색 문서: 배열 칸 + 만드는 함수에 추가 ------------------------------------
ALTER TABLE srch_doc ADD COLUMN IF NOT EXISTS datst_se_list text[];
COMMENT ON COLUMN srch_doc.datst_se_list IS '데이터 유형 목록 (임상 · 공공 · R&D, 코드표 순) — 필터 · 건수 · 응답 dataTypes[] (12/18 V0023)';
DO $mig$
DECLARE src text;
  a3 text := 'hlth_ctgry_list, hlth_tpc_list)';
  b3 text := 'hlth_ctgry_list, hlth_tpc_list, datst_se_list)';
  a4 text := 'hdp.pick_arr(o.pvsn_sn, v.datst_ver_sn, ''DS_HEALTHTHEME'')' || chr(10) || 'FROM hdp.mtdt_pvsn o';
  b4 text := 'hdp.pick_arr(o.pvsn_sn, v.datst_ver_sn, ''DS_HEALTHTHEME''),' || chr(10)
          || '       (SELECT array_agg(x.datst_se_cd ORDER BY c.sort_seq) FROM hdp.mtdt_datst_se x'
          || ' JOIN hdp.com_cd c ON c.cd = x.datst_se_cd JOIN hdp.com_cd_group g ON g.cd_group_sn = c.cd_group_sn AND g.cd_group_cd = ''CATEGORY'''
          || ' WHERE x.datst_sn = d.datst_sn)' || chr(10) || 'FROM hdp.mtdt_pvsn o';
BEGIN
  src := pg_get_functiondef('hdp.build_search_doc'::regproc);
  IF position(a3 IN src) = 0 OR position(a4 IN src) = 0 THEN
    RAISE EXCEPTION 'build_search_doc 본문이 예상과 다름 — 바꿀 자리를 찾지 못해 중단';
  END IF;
  EXECUTE replace(replace(src, a3, b3), a4, b4);
END $mig$;
-- 검색 문서 다시 만들기는 이 파일이 아니라 별도로: CALL hdp.refresh_search_safe(NULL, '데이터 유형 다중값 V0023', '관리자', false);

-- V0024 배포 설명(DIST_DESCRIPTION, dct:description) 권장 → 필수 (2026-12-18)
--   근거: 의정원 결정(12/18) — 「261218_SCR-04_주요항목_구성안_최종」 8쪽 결정 3
--   적용 중인 표준 판(mtdt_std_ver 적용)의 항목 등급만 바꿈. 값이 없는 데이터셋 보완은 별도 (구성안 남은 확인 1)
SET search_path = hdp, public;

DO $c$
DECLARE n int;
BEGIN
  SELECT count(*) INTO n FROM mtdt_std_ver_atrb s JOIN mtdt_atrb a USING (atrb_sn) JOIN mtdt_std_ver v USING (std_ver_sn)
   WHERE v.stts_cd = '적용' AND a.atrb_cd = 'DIST_DESCRIPTION';
  IF n = 0 THEN RAISE EXCEPTION 'DIST_DESCRIPTION 이 적용 판에 없음 — 중단'; END IF;
END $c$;

INSERT INTO com_chg_hstry (trgt_tbl_nm, trgt_sn, artcl_nm, chg_se_cd, chg_bfr_cn, chg_aftr_cn, chg_rsn_cn, chnrg_id)
SELECT 'hdp.mtdt_std_ver_atrb', s.atrb_sn, 'rqt_level_cd', '수정', jsonb_build_object('std_ver_sn', s.std_ver_sn, 'rqt_level_cd', s.rqt_level_cd),
       jsonb_build_object('std_ver_sn', s.std_ver_sn, 'rqt_level_cd', '필수'), '의정원 결정(12/18): 배포 설명 권장 → 필수', 'V0024'
  FROM mtdt_std_ver_atrb s JOIN mtdt_atrb a USING (atrb_sn) JOIN mtdt_std_ver v USING (std_ver_sn)
 WHERE v.stts_cd = '적용' AND a.atrb_cd = 'DIST_DESCRIPTION' AND s.rqt_level_cd IS DISTINCT FROM '필수';

UPDATE mtdt_std_ver_atrb s SET rqt_level_cd = '필수'
  FROM mtdt_atrb a, mtdt_std_ver v
 WHERE a.atrb_sn = s.atrb_sn AND v.std_ver_sn = s.std_ver_sn AND v.stts_cd = '적용' AND a.atrb_cd = 'DIST_DESCRIPTION';

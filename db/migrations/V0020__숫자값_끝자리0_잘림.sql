-- V0020 숫자 값의 끝자리 0이 잘려 보이는 문제 (2026-12-15)
--   원인: 숫자 값(vl_cnt)을 글자로 바꿀 때 소수점 뒤 0만 지우려던 식 trim(trailing '0' …)이 정수에도 적용됨
--         예: 8870 → '887', 147460 → '14746', 테이블 수 10 → '1' (현재 버전 기준 122개 값)
--   조치: trim_scale(vl_cnt) — 소수점 아래 불필요한 0만 지움 (8870 → '8870', 1.50 → '1.5')
--         같은 식을 쓰던 앱 코드(공식 소스 dataset_repository.py · hdp-proto metadata.py)도 함께 수정
CREATE OR REPLACE VIEW hdp.v_mtdt_vl_inq AS
SELECT d.datst_cd,
    o.pvsn_cd,
    v.datst_ver_sn,
    v.ver_seq,
    v.stts_cd AS ver_stts_cd,
    a.atrb_cd,
    a.cls_cd,
    a.korn_nm,
    m.vl_seq,
    COALESCE(cv.cd_nm, og.inst_nm, m.vl_cn::character varying, trim_scale(m.vl_cnt)::text::character varying, (to_date(m.vl_ymd::text, 'YYYYMMDD'::text)::text || COALESCE(' ~ '::text || to_date(m.vl_end_ymd::text, 'YYYYMMDD'::text)::text, ''::text))::character varying, m.vl_url_addr) AS indct_vl_cn,
    m.orgtxt_cn,
    m.vl_src_cd,
    m.stsf_stts_cd,
    m.rprs_yn,
    m.rvw_stts_cd,
    m.vl_sn
   FROM hdp.mtdt_vl m
     JOIN hdp.mtdt_datst_ver v USING (datst_ver_sn)
     JOIN hdp.mtdt_datst d ON d.datst_sn = v.datst_sn
     JOIN hdp.mtdt_atrb a USING (atrb_sn)
     LEFT JOIN hdp.mtdt_pvsn o ON o.pvsn_sn = m.pvsn_sn
     LEFT JOIN hdp.com_cd cv ON cv.cd_sn = m.cd_sn
     LEFT JOIN hdp.com_inst og ON og.inst_sn = m.inst_sn;

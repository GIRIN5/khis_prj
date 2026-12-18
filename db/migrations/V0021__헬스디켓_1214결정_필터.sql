-- V0021 HealthDCAT-KR 12/14 의사결정 반영 (구조 · 코드표 · 검색 문서) — 2026. 12. 15.
--   1) 코드표: 질환(KCD 대분류 22, KCD-9) · 보건 범주(EHDS 제51조 17) · 보건 주제(HealthDCAT-AP R8 20) · 기본 주제(건강의료 + EU HEAL)
--   2) 항목: 보건 범주(DS_HEALTHCATEGORY, 필수) · 대상 링크(REC_PRIMARYTOPIC, 필수) 추가, 보조식별자 필수 → 선택
--      보건 주제 · 주제 항목의 코드표를 새 코드표로 연결 (예전 13개 주제 코드표 THEME 은 사용 안 함으로)
--   3) 검색 문서: 필터 '질환' = 코드값(DS_HASCODEVALUES)의 'KCD:범위' → 대분류 이름, '데이터 범주' · '보건 주제' 칸 추가,
--      데이터 유형(임상 · 공공 · R&D)은 데이터셋 구분(mtdt_datst.datst_se_cd)을 그대로 씀
--   값 채우기는 이 파일이 아니라 data/db/헬스디켓_1214결정_값반영_261215.sql
SET search_path = hdp, public;

-- 1) 코드표 -----------------------------------------------------------------
INSERT INTO com_cd_group (cd_group_cd, cd_group_nm, src_type_cd, src_nm, ver_nm, src_cn) VALUES
 ('KCD_CHAPTER', '질환 분류 (KCD 대분류)', 'LV1_VOCAB', '통계청 한국표준질병·사인분류', 'KCD-9', 'KCD-9(2026. 1. 1. 시행) 대분류(장) 22개. 코드값 칸에 KCD:범위 로 기록, 검색 필터 질환'),
 ('HEALTH_CATEGORY', '보건 범주', 'LV1_VOCAB', 'EU 2025/327 제51조 · HealthDCAT-AP R8 healthCategory', 'R8', '17개 범주. 국문 이름은 수행사 안, R8 코드와 조항 대응은 확인 중 — cd 는 조항 문자'),
 ('HEALTH_THEME', '보건 주제', 'LV1_VOCAB', 'HealthDCAT-AP R8 health-theme', 'R8', '20개. 국문 이름은 임시 번역 (공식 어휘에 이름 없음)'),
 ('DATA_THEME', '기본 주제', 'LV1_VOCAB', 'NIA 국가 데이터 분류체계 표 10 · EU Data Theme', NULL, '국가 8 건강의료 + EU HEAL — 모든 데이터셋 같은 값')
ON CONFLICT DO NOTHING;

INSERT INTO com_cd (cd_group_sn, cd, cd_nm, indct_nm, sort_seq)
SELECT g.cd_group_sn, v.cd, v.nm, v.ds, v.seq FROM (VALUES
  ('A00-B99', '특정 감염성 및 기생충성 질환', '감염성·기생충성 질환', 1),
  ('C00-D48', '신생물', '신생물(암)', 2),
  ('D50-D89', '혈액 및 조혈기관의 질환과 면역메커니즘을 침범한 특정 장애', '혈액·면역 질환', 3),
  ('E00-E90', '내분비, 영양 및 대사 질환', '내분비·영양·대사 질환', 4),
  ('F00-F99', '정신 및 행동 장애', '정신·행동 장애', 5),
  ('G00-G99', '신경계통의 질환', '신경계통 질환', 6),
  ('H00-H59', '눈 및 눈부속기의 질환', '눈 질환', 7),
  ('H60-H95', '귀 및 꼭지돌기의 질환', '귀 질환', 8),
  ('I00-I99', '순환계통의 질환', '순환계통 질환', 9),
  ('J00-J99', '호흡계통의 질환', '호흡계통 질환', 10),
  ('K00-K93', '소화계통의 질환', '소화계통 질환', 11),
  ('L00-L99', '피부 및 피부밑조직의 질환', '피부 질환', 12),
  ('M00-M99', '근골격계통 및 결합조직의 질환', '근골격계통 질환', 13),
  ('N00-N99', '비뇨생식계통의 질환', '비뇨생식계통 질환', 14),
  ('O00-O99', '임신, 출산 및 산후기', '임신·출산', 15),
  ('P00-P96', '출생전후기에 기원한 특정 병태', '출생전후기 병태', 16),
  ('Q00-Q99', '선천기형, 변형 및 염색체이상', '선천기형·염색체이상', 17),
  ('R00-R99', '달리 분류되지 않은 증상, 징후와 임상 및 검사의 이상소견', '증상·이상소견', 18),
  ('S00-T98', '손상, 중독 및 외인에 의한 특정 기타 결과', '손상·중독', 19),
  ('V01-Y98', '질병이환 및 사망의 외인', '사망·질병의 외인', 20),
  ('Z00-Z99', '건강상태 및 보건서비스 접촉에 영향을 주는 요인', '건강상태·보건서비스', 21),
  ('U00-U99', '특수목적 코드', '코로나19 등 특수목적', 22)
) v(cd, nm, ds, seq) CROSS JOIN com_cd_group g WHERE g.cd_group_cd = 'KCD_CHAPTER'
ON CONFLICT DO NOTHING;

INSERT INTO com_cd (cd_group_sn, cd, cd_nm, indct_nm, sort_seq)
SELECT g.cd_group_sn, v.cd, v.nm, v.ds, v.seq FROM (VALUES
  ('a', '전자의무기록(EHR) 데이터', NULL, 1),
  ('b', '건강 영향 요인 (사회경제·환경·행태)', NULL, 2),
  ('c', '보건의료 수요·자원·비용 집계 데이터', NULL, 3),
  ('d', '병원체 데이터', NULL, 4),
  ('e', '보건의료 행정 데이터 (청구·급여·조제)', NULL, 5),
  ('f', '유전·유전체 데이터', NULL, 6),
  ('g', '기타 분자·오믹스 데이터', NULL, 7),
  ('h', '의료기기 자동 생성 데이터', NULL, 8),
  ('i', '웰니스 앱 데이터', NULL, 9),
  ('j', '보건의료인 자격·전문 분야 데이터', NULL, 10),
  ('k', '인구 기반 보건 등록 (공공 보건 등록)', NULL, 11),
  ('l', '의료 등록·사망 등록 (레지스트리)', NULL, 12),
  ('m', '임상시험·임상연구 데이터', NULL, 13),
  ('n', '기타 의료기기 데이터', NULL, 14),
  ('o', '의약품·의료기기 등록 데이터', NULL, 15),
  ('p', '연구 코호트·설문·조사 데이터', NULL, 16),
  ('q', '바이오뱅크·연계 DB 데이터', NULL, 17)
) v(cd, nm, ds, seq) CROSS JOIN com_cd_group g WHERE g.cd_group_cd = 'HEALTH_CATEGORY'
ON CONFLICT DO NOTHING;

INSERT INTO com_cd (cd_group_sn, cd, cd_nm, indct_nm, sort_seq)
SELECT g.cd_group_sn, v.cd, v.nm, v.ds, v.seq FROM (VALUES
  ('LIFECOURSE_HEALTH', '생애주기 건강', NULL, 1),
  ('RESPIRATORY_DISEASES', '호흡기 질환', NULL, 2),
  ('CANCER_DISEASE', '암', NULL, 3),
  ('IMMUNIZATION_DISEASES', '예방접종 대상 질환', NULL, 4),
  ('TROPICAL_DISEASES', '열대 질환', NULL, 5),
  ('BLOOD_INFECTIONS', '혈액 매개 감염', NULL, 6),
  ('REPRODUCTIVE_HEALTH', '생식 건강', NULL, 7),
  ('MENTAL_HEALTH', '정신건강', NULL, 8),
  ('VECTOR_DISEASES', '매개체 감염 질환', NULL, 9),
  ('SENSORY_HEALTH', '감각기 건강(눈·귀)', NULL, 10),
  ('ENVIRONMENTAL_HEALTH', '환경 보건', NULL, 11),
  ('NONCOMMUNICABLE_DISEASES', '비감염성 질환', NULL, 12),
  ('ENTERIC_INFECTIONS', '장관 감염', NULL, 13),
  ('NUTRITION_SECURITY', '영양·식품 안전', NULL, 14),
  ('CLIMATE_HEALTH', '기후와 건강', NULL, 15),
  ('HEALTH_SYSTEMS', '보건의료 체계', NULL, 16),
  ('HEALTH_PRODUCTS', '보건의료 제품(의약품 등)', NULL, 17),
  ('INJURY_PREVENTION', '손상 예방', NULL, 18),
  ('EMERGENCY_SETTINGS', '응급·재난 상황', NULL, 19),
  ('ANTIMICROBIAL_CONTROL', '항생제 내성 관리', NULL, 20)
) v(cd, nm, ds, seq) CROSS JOIN com_cd_group g WHERE g.cd_group_cd = 'HEALTH_THEME'
ON CONFLICT DO NOTHING;

INSERT INTO com_cd (cd_group_sn, cd, cd_nm, indct_nm, eng_nm, sort_seq)
SELECT g.cd_group_sn, v.* FROM (VALUES
  ('8', '건강의료', '국가 데이터 분류체계 8번', NULL, 1),
  ('HEAL', '건강', 'EU Data Theme', 'http://publications.europa.eu/resource/authority/data-theme/HEAL', 2)
) v(cd, nm, ds, eng, seq) CROSS JOIN com_cd_group g WHERE g.cd_group_cd = 'DATA_THEME'
ON CONFLICT DO NOTHING;

UPDATE com_cd SET use_yn = 'N' WHERE cd_group_sn = (SELECT cd_group_sn FROM com_cd_group WHERE cd_group_cd = 'THEME' AND ver_nm IS NULL);

-- 2) 항목 -------------------------------------------------------------------
INSERT INTO mtdt_atrb (atrb_cd, src_se_cd, cls_cd, rdf_atrb_nm, eng_nm, korn_nm, dfn_cn, vl_type_cd, rept_prm_yn, cd_group_sn, strg_pstn_cd)
SELECT 'DS_HEALTHCATEGORY', 'HDCAT_KR', '데이터셋', 'healthdcatap:healthCategory', 'health category', '보건 범주',
       '데이터셋이 속하는 보건 데이터 범주 (EHDS 제51조 17개) — 12/14 결정으로 필수 추가', 'CODE', 'Y',
       (SELECT cd_group_sn FROM com_cd_group WHERE cd_group_cd = 'HEALTH_CATEGORY'), 'VALUE'
WHERE NOT EXISTS (SELECT 1 FROM mtdt_atrb WHERE atrb_cd = 'DS_HEALTHCATEGORY');
INSERT INTO mtdt_atrb (atrb_cd, src_se_cd, cls_cd, rdf_atrb_nm, eng_nm, korn_nm, dfn_cn, vl_type_cd, rept_prm_yn, strg_pstn_cd)
SELECT 'REC_PRIMARYTOPIC', 'HDCAT_KR', '카탈로그 레코드', 'foaf:primaryTopic', 'primary topic', '대상 링크',
       '레코드가 설명하는 데이터셋의 주소 — 12/14 결정으로 필수 추가. 포털 주소 확정 전에는 임시 값', 'URI', 'N', 'VALUE'
WHERE NOT EXISTS (SELECT 1 FROM mtdt_atrb WHERE atrb_cd = 'REC_PRIMARYTOPIC');

UPDATE mtdt_atrb SET cd_group_sn = (SELECT cd_group_sn FROM com_cd_group WHERE cd_group_cd = 'HEALTH_THEME') WHERE atrb_cd = 'DS_HEALTHTHEME';
UPDATE mtdt_atrb SET cd_group_sn = (SELECT cd_group_sn FROM com_cd_group WHERE cd_group_cd = 'DATA_THEME') WHERE atrb_cd = 'DS_THEME';

INSERT INTO mtdt_std_ver_atrb (std_ver_sn, atrb_sn, rqt_level_cd, indct_seq)
SELECT sv.std_ver_sn, a.atrb_sn, '필수',
       (SELECT x.indct_seq FROM mtdt_std_ver_atrb x JOIN mtdt_atrb y USING (atrb_sn) WHERE x.std_ver_sn = sv.std_ver_sn AND y.atrb_cd = CASE a.atrb_cd WHEN 'DS_HEALTHCATEGORY' THEN 'DS_THEME' ELSE 'REC_MODIFIED' END)
FROM mtdt_std_ver sv CROSS JOIN mtdt_atrb a
WHERE sv.stts_cd = '적용' AND a.atrb_cd IN ('DS_HEALTHCATEGORY', 'REC_PRIMARYTOPIC')
ON CONFLICT DO NOTHING;
UPDATE mtdt_std_ver_atrb s SET rqt_level_cd = '선택'
  FROM mtdt_atrb a WHERE a.atrb_sn = s.atrb_sn AND a.atrb_cd = 'DS_IDENTIFIER_ADMS';

-- 3) 검색 문서 --------------------------------------------------------------
ALTER TABLE srch_doc ADD COLUMN IF NOT EXISTS hlth_ctgry_list text[];
ALTER TABLE srch_doc ADD COLUMN IF NOT EXISTS hlth_tpc_list text[];
COMMENT ON COLUMN srch_doc.tpc_list IS '질환 목록 (KCD 대분류 이름) — 필터 ''질환'' (12/15 V0021, 예전: 13개 주제)';
COMMENT ON COLUMN srch_doc.hlth_ctgry_list IS '보건 범주 목록 — 필터 ''데이터 범주'' (12/15 V0021)';
COMMENT ON COLUMN srch_doc.hlth_tpc_list IS '보건 주제 목록 — 필터 ''보건 주제'' · 첫 화면 바로가기 (12/15 V0021)';

DO $mig$
DECLARE src text; n int;
  a1 text := 'CASE WHEN o.pvsn_cd ~ ''^(CD|DS)'' OR o.pvsn_cd ~ ''^k-([1-9]|1[0-2])$'' THEN ''공공'' ELSE ''임상'' END';
  b1 text := 'coalesce(d.datst_se_cd, ''임상'')';
  a2 text := 'hdp.pick_arr(o.pvsn_sn, v.datst_ver_sn, ''DS_THEME'')';
  b2 text := '(SELECT array_agg(coalesce(c.indct_nm, c.cd_nm) ORDER BY c.sort_seq) FROM unnest(hdp.pick_arr(o.pvsn_sn, v.datst_ver_sn, ''DS_HASCODEVALUES'')) x'
          || ' JOIN hdp.com_cd c ON c.cd = substr(x, 5) JOIN hdp.com_cd_group g ON g.cd_group_sn = c.cd_group_sn AND g.cd_group_cd = ''KCD_CHAPTER'' WHERE x LIKE ''KCD:%'')';
  a3 text := 'embd_vctr, embd_mdl_nm)';
  b3 text := 'embd_vctr, embd_mdl_nm, hlth_ctgry_list, hlth_tpc_list)';
  a4 text := 'THEN ob.embd_mdl_nm END' || chr(10) || 'FROM hdp.mtdt_pvsn o';
  b4 text := 'THEN ob.embd_mdl_nm END,' || chr(10)
          || '       hdp.pick_arr(o.pvsn_sn, v.datst_ver_sn, ''DS_HEALTHCATEGORY''),' || chr(10)
          || '       hdp.pick_arr(o.pvsn_sn, v.datst_ver_sn, ''DS_HEALTHTHEME'')' || chr(10) || 'FROM hdp.mtdt_pvsn o';
BEGIN
  src := pg_get_functiondef('hdp.build_search_doc'::regproc);
  IF position(a1 IN src) = 0 OR position(a2 IN src) = 0 OR position(a3 IN src) = 0 OR position(a4 IN src) = 0 THEN
    RAISE EXCEPTION 'build_search_doc 본문이 예상과 다름 — 바꿀 자리를 찾지 못해 중단';
  END IF;
  src := replace(replace(replace(replace(src, a1, b1), a2, b2), a3, b3), a4, b4);
  EXECUTE src;
END $mig$;

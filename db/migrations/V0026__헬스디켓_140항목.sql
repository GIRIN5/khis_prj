-- V0026 HealthDCAT-KR 140개 항목 (구조 · 항목 등록) — 2026-12-22
--   기준: 김도영 연구원 명세서(12월 공유본 138개) + 의정원 결정 12/14 · 12/18 = 필수 19 · 권장 37 · 선택 84
--   1) 칸 추가: mtdt_ctlg 4개 · mtdt_vl 2개   2) 새 표: mtdt_datst_conts(뉴스 · 활용사례)
--   3) 항목 84개 등록(권장 1 · 선택 83)       4) 배포방식 필수 → 권장, 데이터 관리기관 사용 안 함, 발행기관 정의 문구
--   표준 판(mtdt_std_ver)은 새로 만들지 않고 지금 적용 판에 이어 붙임. 데이터셋 값은 이 파일에서 채우지 않음
--   마지막 확인에서 개수가 안 맞으면 전체 취소됨
SET search_path = hdp, public;

-- 1) 칸 추가 -----------------------------------------------------------------
ALTER TABLE mtdt_ctlg ADD COLUMN tpc_cd_sn bigint, ADD COLUMN rght_cn varchar(4000), ADD COLUMN crt_inst_sn bigint, ADD COLUMN srvc_cn varchar(4000);
ALTER TABLE mtdt_ctlg ADD CONSTRAINT fk_mtdt_ctlg_tpc_cd_sn FOREIGN KEY (tpc_cd_sn) REFERENCES com_cd (cd_sn),
                      ADD CONSTRAINT fk_mtdt_ctlg_crt_inst_sn FOREIGN KEY (crt_inst_sn) REFERENCES com_inst (inst_sn);
COMMENT ON COLUMN mtdt_ctlg.tpc_cd_sn IS '주제 코드 일련번호 (dcat:theme, 선택)';
COMMENT ON COLUMN mtdt_ctlg.rght_cn IS '권리 내용 (dct:rights, 선택)';
COMMENT ON COLUMN mtdt_ctlg.crt_inst_sn IS '생성 기관 일련번호 (dct:creator, 선택)';
COMMENT ON COLUMN mtdt_ctlg.srvc_cn IS '서비스 내용 (dcat:service, 권장)';

ALTER TABLE mtdt_vl ADD COLUMN trgt_datst_sn bigint, ADD COLUMN vl_json_cn jsonb;
ALTER TABLE mtdt_vl ADD CONSTRAINT fk_mtdt_vl_trgt_datst_sn FOREIGN KEY (trgt_datst_sn) REFERENCES mtdt_datst (datst_sn);
CREATE INDEX ix_mtdt_vl_trgt_datst_sn ON mtdt_vl (trgt_datst_sn) WHERE trgt_datst_sn IS NOT NULL;
COMMENT ON COLUMN mtdt_vl.trgt_datst_sn IS '대상 데이터셋 일련번호 — 값이 다른 데이터셋일 때 (원천 데이터셋 등, FK)';
COMMENT ON COLUMN mtdt_vl.vl_json_cn IS '값 JSON 내용 — 구조가 있는 값 (데이터 품질 클래스)';

ALTER TABLE mtdt_atrb DROP CONSTRAINT ck_mtdt_atrb_vl_type_cd, DROP CONSTRAINT ck_mtdt_atrb_strg_pstn_cd;
ALTER TABLE mtdt_atrb
  ADD CONSTRAINT ck_mtdt_atrb_vl_type_cd CHECK (vl_type_cd IN ('TEXT','NUM','DATE','PERIOD','URI','CODE','ORG','LINK','DATST','JSON')),
  ADD CONSTRAINT ck_mtdt_atrb_strg_pstn_cd CHECK (strg_pstn_cd IN ('VALUE','OFFERING','DATASET','VERSION','CATALOG','SYSTEM','CONTS'));

-- 2) 새 표 -------------------------------------------------------------------
CREATE TABLE mtdt_datst_conts (
  conts_sn      bigint GENERATED ALWAYS AS IDENTITY,
  datst_sn      bigint NOT NULL,
  conts_se_cd   varchar(20) NOT NULL,
  ttl           varchar(256) NOT NULL,
  conts_cn      varchar(4000),
  thmb_url_addr varchar(2000),
  url_addr      varchar(2000),
  sort_seq      integer NOT NULL DEFAULT 1,
  reg_dt        timestamp NOT NULL DEFAULT now(),
  rgtr_id       varchar(20),
  CONSTRAINT pk_mtdt_datst_conts PRIMARY KEY (conts_sn),
  CONSTRAINT fk_mtdt_datst_conts_datst_sn FOREIGN KEY (datst_sn) REFERENCES mtdt_datst (datst_sn),
  CONSTRAINT ck_mtdt_datst_conts_conts_se_cd CHECK (conts_se_cd IN ('뉴스','활용사례'))
);
CREATE INDEX ix_mtdt_datst_conts_datst_sn ON mtdt_datst_conts (datst_sn);
COMMENT ON TABLE mtdt_datst_conts IS '데이터셋 콘텐츠 — 데이터셋의 뉴스 · 활용사례 1건 = 1행 (HealthDCAT-KR 데이터 큐레이션)';
COMMENT ON COLUMN mtdt_datst_conts.conts_sn IS '콘텐츠 일련번호';
COMMENT ON COLUMN mtdt_datst_conts.datst_sn IS '데이터셋 일련번호 (FK)';
COMMENT ON COLUMN mtdt_datst_conts.conts_se_cd IS '콘텐츠 구분 코드 (뉴스 / 활용사례)';
COMMENT ON COLUMN mtdt_datst_conts.ttl IS '제목 (ndi:newsTitle · ndi:usingTitle)';
COMMENT ON COLUMN mtdt_datst_conts.conts_cn IS '콘텐츠 내용 (ndi:newsBody · ndi:usingBody)';
COMMENT ON COLUMN mtdt_datst_conts.thmb_url_addr IS '썸네일 URL 주소 (ndi:newsThumbnail · ndi:usingThumbnail)';
COMMENT ON COLUMN mtdt_datst_conts.url_addr IS 'URL 주소 (ndi:newsLink · ndi:usingLink)';
COMMENT ON COLUMN mtdt_datst_conts.sort_seq IS '정렬 순서';
COMMENT ON COLUMN mtdt_datst_conts.reg_dt IS '등록 일시';
COMMENT ON COLUMN mtdt_datst_conts.rgtr_id IS '등록자 아이디';

-- 3) 항목 84개 ----------------------------------------------------------------
--    이름 · 정의는 명세서 원문. 명세서에 한글 이름이 없는 8개만 비고에 표시
CREATE TEMP TABLE new_atrb (seq int, cls varchar, cd varchar, rdf varchar, eng varchar, korn varchar, dfn varchar, vt varchar, rept char(1),
                            cg varchar, pstn varchar, col varchar, rmrk varchar, lv varchar, use_yn char(1)) ON COMMIT DROP;
INSERT INTO new_atrb VALUES
 (201, '카탈로그', 'CAT_RIGHTS', 'dct:rights', 'rights', '권리 정보', '카탈로그의 지식재산권, 이용 제한 및 접근 권한 정보', 'TEXT', 'N', NULL, 'CATALOG', 'hdp.mtdt_ctlg.rght_cn', NULL, '선택', 'Y'),
 (202, '카탈로그', 'CAT_HASPART', 'dct:hasPart', 'hasPart', '포함 카탈로그', '해당 카탈로그에 포함된 하위 카탈로그', 'TEXT', 'Y', NULL, 'SYSTEM', 'hdp.mtdt_ctlg.up_ctlg_sn', NULL, '선택', 'Y'),
 (203, '카탈로그', 'CAT_ISPARTOF', 'dct:isPartOf', 'isPartOf', '상위 카탈로그', '설명된 카탈로그가 물리적 또는 논리적으로 포함된 관련 카탈로그', 'TEXT', 'N', NULL, 'SYSTEM', 'hdp.mtdt_ctlg.up_ctlg_sn', NULL, '선택', 'Y'),
 (204, '카탈로그', 'CAT_RECORD', 'dcat:record', 'record', '레코드', '카탈로그의 일부인 카탈로그 레코드', 'TEXT', 'Y', NULL, 'SYSTEM', 'hdp.mtdt_pvsn.ctlg_sn', NULL, '선택', 'Y'),
 (205, '카탈로그', 'CAT_THEME', 'dcat:theme', 'theme', '주제', '데이터 카탈로그가 다루는 주제 또는 테마를 나타내는 속성', 'CODE', 'N', 'DATA_THEME', 'CATALOG', 'hdp.mtdt_ctlg.tpc_cd_sn', NULL, '선택', 'Y'),
 (206, '카탈로그', 'CAT_CATALOG', 'dcat:catalog', 'catalog', '카탈로그', '카탈로그의 내용 중 주요 콘텐츠가 포함된 카탈로그의 용도와 포함된 데이터를 표현', 'TEXT', 'Y', NULL, 'SYSTEM', 'hdp.mtdt_ctlg.up_ctlg_sn', NULL, '선택', 'Y'),
 (207, '카탈로그', 'CAT_CREATOR', 'dct:creator', 'creator', '생성기관', '카탈로그 제작을 담당하는 기관의 정보를 기입 ※ 이름(기관명), 홈페이지(기관 홈페이지), 이메일(대표 이메일), 대표 전화번호(개인번호 입력 지양, 없을 시 생략)', 'ORG', 'N', NULL, 'CATALOG', 'hdp.mtdt_ctlg.crt_inst_sn', NULL, '선택', 'Y'),
 (208, '데이터셋', 'DS_ALTERNATIVE', 'dct:alternative', 'alternative', '약어', '데이터셋의 공식 명칭 외에 사용되는 약어 또는 대체 명칭', 'TEXT', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (209, '데이터셋', 'DS_CONFORMSTO', 'dct:conformsTo', 'conformsTo', '준수 표준', '데이터셋이 준수하는 기술 표준 또는 규격', 'TEXT', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (210, '데이터셋', 'DS_CREATOR', 'dct:creator', 'creator', '생성자', '데이터셋의 생성에 책임이 있는 개인 또는 기관', 'ORG', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (211, '데이터셋', 'DS_PAGE', 'foaf:page', 'page', '관련 문서', '데이터셋에 대한 추가 정보를 제공하는 웹페이지 또는 문서', 'TEXT', 'Y', NULL, 'OFFERING', 'hdp.mtdt_pvsn.dtbk_cd', NULL, '선택', 'Y'),
 (212, '데이터셋', 'DS_ACCRUALPERIODICITY', 'dct:accrualPeriodicity', 'accrualPeriodicity', '갱신 주기', '데이터셋이 갱신되는 주기', 'TEXT', 'N', NULL, 'SYSTEM', 'hdp.mtdt_vl (HDP_UPDATE_CYCLE)', NULL, '선택', 'Y'),
 (213, '데이터셋', 'DS_HASVERSION', 'dcat:hasVersion', 'hasVersion', '관련 버전', '데이터셋의 다른 버전 또는 변형된 데이터셋 정보', 'TEXT', 'Y', NULL, 'DATASET', 'hdp.mtdt_datst.up_datst_sn', NULL, '선택', 'Y'),
 (214, '데이터셋', 'DS_HDABCOORDINATOR', 'healthdcatap:hdabCoordinator', 'hdabCoordinator', '보건의료데이터 접근기관 조정 담당기관', '데이터 접근 절차를 총괄·조정하는 보건의료데이터 접근기관(HDAB) 정보', 'ORG', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (215, '데이터셋', 'DS_ISREFERENCEDBY', 'dct:isReferencedBy', 'isReferencedBy', '피참조 자료', '데이터셋을 인용하거나 참조하는 논문 및 관련 자료', 'TEXT', 'Y', NULL, 'SYSTEM', 'hdp.rsch_datst_ltrt', NULL, '선택', 'Y'),
 (216, '데이터셋', 'DS_LANDINGPAGE', 'dcat:landingPage', 'landingPage', '랜딩 페이지', '데이터셋 및 관련 정보에 접근할 수 있는 웹페이지', 'URI', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (217, '데이터셋', 'DS_LANGUAGE', 'dct:language', 'language', '언어', '데이터셋에 사용된 언어', 'TEXT', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (218, '데이터셋', 'DS_MODIFIED', 'dct:modified', 'modified', '최근 수정일', '데이터셋이 변경되거나 수정된 가장 최근 날짜', 'TEXT', 'N', NULL, 'SYSTEM', 'hdp.mtdt_vl (HDP_LAST_UPDATE)', NULL, '선택', 'Y'),
 (219, '데이터셋', 'DS_PROVENANCE', 'dct:provenance', 'provenance', '데이터 출처 및 이력', '데이터셋의 수집 과정, 방법 및 원천 자료에 관한 이력 정보', 'TEXT', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (220, '데이터셋', 'DS_QUALIFIEDATTRIBUTION', 'prov:qualifiedAttribution', 'qualifiedAttribution', '책임 귀속', '데이터셋에 책임이 있는 개인 또는 기관과 해당 주체의 역할', 'TEXT', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (221, '데이터셋', 'DS_RELATION', 'dct:relation', 'relation', '관련 자원', '데이터셋과 연관된 다른 데이터셋, 문서 또는 서비스', 'TEXT', 'Y', NULL, 'DATASET', 'hdp.mtdt_datst.up_datst_sn', NULL, '선택', 'Y'),
 (222, '데이터셋', 'DS_ISSUED', 'dct:issued', 'issued', '최초 발행일', '데이터셋이 최초로 공식 발행 또는 공개된 날짜', 'DATE', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (223, '데이터셋', 'DS_SPATIALRESOLUTIONINMETERS', 'dcat:spatialResolutionInMeters', 'spatialResolutionInMeters', '공간 해상도', '데이터셋에서 구분 가능한 최소 공간적 거리(m)', 'NUM', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (224, '데이터셋', 'DS_TEMPORALRESOLUTION', 'dcat:temporalResolution', 'temporalResolution', '시간 해상도', '데이터셋에서 구분 가능한 최소 시간 간격', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (225, '데이터셋', 'DS_TYPE', 'dct:type', 'type', '데이터셋 유형', '데이터셋의 유형 또는 분류 정보', 'TEXT', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (226, '데이터셋', 'DS_HASVARIABLES', 'healthdcatap:hasVariables', 'hasVariables', '변수 정보', '데이터셋의 변수·열·필드 정보를 기술한 CSVW TableGroup과의 연결 정보', 'TEXT', 'Y', NULL, 'SYSTEM', 'hdp.mtdt_datst_artcl', '구조화된 데이터인 경우 필수 (명세서) — 1차는 비움', '선택', 'Y'),
 (227, '데이터셋', 'DS_VERSION', 'dcat:version', 'version', '버전', '데이터셋의 버전을 구분하기 위한 명칭 또는 식별자', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (228, '데이터셋', 'DS_VERSIONNOTES', 'adms:versionNotes', 'versionNotes', '버전 변경사항', '데이터셋의 현재 버전과 이전 버전 간 변경된 내용', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (229, '데이터셋', 'DS_WASGENERATEDBY', 'prov:wasGeneratedBy', 'wasGeneratedBy', '생성 활동', '데이터셋을 생성했거나 생성 배경이 된 활동', 'TEXT', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (230, '데이터셋', 'DS_HASVERSION_DCT', 'dct:hasVersion', 'hasVersion', '관련 버전(dct)', '설명된 데이터셋의 버전, 에디션 또는 각 색인 관련 데이터셋', 'DATST', 'Y', NULL, 'VALUE', NULL, '명세서에 한글 이름 없음 — 12/22 붙인 이름', '선택', 'Y'),
 (231, '데이터셋', 'DS_ISVERSIONOF', 'dct:isVersionOf', 'isVersionOf', '상위 버전', '설명된 데이터셋이 버전, 에디션 또는 각 색인 관련 데이터셋 참조', 'TEXT', 'Y', NULL, 'DATASET', 'hdp.mtdt_datst.up_datst_sn', '명세서에 한글 이름 없음 — 12/22 붙인 이름', '선택', 'Y'),
 (232, '데이터셋', 'DS_QUALIFIEDRELATION', 'dcat:qualifiedRelation', 'qualifiedRelation', '관계 설명', '다른 리소스와의 관계 설명에 대한 링크를 제공', 'TEXT', 'Y', NULL, 'VALUE', NULL, '명세서에 한글 이름 없음 — 12/22 붙인 이름', '선택', 'Y'),
 (233, '데이터셋', 'DS_SAMPLE', 'adms:sample', 'sample', '샘플 데이터', '데이터셋의 샘플 데이터 표시', 'TEXT', 'Y', NULL, 'VALUE', NULL, '명세서에 한글 이름 없음 — 12/22 붙인 이름', '선택', 'Y'),
 (234, '데이터셋', 'DS_SOURCE', 'dct:source', 'source', '원천 데이터셋', '설명된 데이터셋이 파생되는 원천 데이터셋 참조', 'DATST', 'Y', NULL, 'VALUE', NULL, '명세서에 한글 이름 없음 — 12/22 붙인 이름', '선택', 'Y'),
 (235, '데이터셋', 'DS_VERSIONINFO', 'owl:versionInfo', 'versionInfo', '버전 정보', '데이터셋의 버전 번호 또는 다른 버전 표기', 'TEXT', 'N', NULL, 'VALUE', NULL, '명세서에 한글 이름 없음 — 12/22 붙인 이름', '선택', 'Y'),
 (236, '데이터서비스', 'SVC_DESCRIPTION', 'dct:description', 'description', '설명', '데이터 서비스에 대한 상세 설명', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (237, '데이터서비스', 'SVC_FORMAT', 'dct:format', 'format', '형식', '데이터 서비스의 엔드포인트 URL(endpointURL)에 질의하여 반환받을 수 있는 데이터의 구조', 'TEXT', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (238, '데이터서비스', 'SVC_APPLICABLELEGISLATION', 'dcatap:applicableLegislation', 'applicableLegislation', '적용 법령', '데이터 서비스의 생성 또는 관리를 의무화하는 법령', 'TEXT', 'Y', NULL, 'VALUE', NULL, NULL, '권장', 'Y'),
 (239, '데이터서비스', 'SVC_ACCESSRIGHTS', 'dct:accessRights', 'accessRights', '접근 권한', '개인정보 보호, 보안 및 기타 정책에 따른 접근 권한 또는 제한 정보', 'CODE', 'N', 'ACCESS_RIGHTS', 'VALUE', NULL, NULL, '선택', 'Y'),
 (240, '데이터서비스', 'SVC_LANDINGPAGE', 'dcat:landingPage', 'landingPage', '랜딩 페이지', '데이터 서비스 및 관련 정보를 제공하는 원천 제공기관의 웹페이지', 'URI', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (241, '데이터서비스', 'SVC_PAGE', 'foaf:page', 'page', '문서', '데이터 서비스에 관한 정보를 제공하는 웹페이지 또는 문서', 'URI', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (242, '데이터서비스', 'SVC_LICENSE', 'dct:license', 'license', '라이선스', '데이터 서비스를 사용할 수 있는 라이선스를 기입', 'TEXT', 'N', NULL, 'VALUE', NULL, '명세서에 한글 이름 없음 — 12/22 붙인 이름', '선택', 'Y'),
 (243, '배포', 'DIST_ACCESSSERVICE', 'dcat:accessService', 'accessService', '접근 서비스', '데이터셋 배포 자료에 접근할 수 있도록 제공되는 데이터 서비스', 'TEXT', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (244, '배포', 'DIST_BYTESIZE', 'dcat:byteSize', 'byteSize', '파일 크기', '배포 파일의 크기를 바이트(Byte) 단위로 표시', 'NUM', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (245, '배포', 'DIST_CHECKSUM', 'spdx:checksum', 'checksum', '체크섬', '배포 파일의 변경 여부를 확인하기 위한 검증 정보', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (246, '배포', 'DIST_COMPRESSFORMAT', 'dcat:compressFormat', 'compressFormat', '압축 형식', '배포 파일의 용량을 줄이기 위해 사용된 압축 형식', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (247, '배포', 'DIST_PAGE', 'foaf:page', 'page', '관련 문서', '배포 자료에 대한 추가 정보를 제공하는 웹페이지 또는 문서', 'URI', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (248, '배포', 'DIST_DOWNLOADURL', 'dcat:downloadURL', 'downloadURL', '다운로드 URL', 'CSV, RDF 등 배포 파일을 직접 다운로드할 수 있는 URL', 'URI', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (249, '배포', 'DIST_HASPOLICY', 'odrl:hasPolicy', 'hasPolicy', '권리 정책', '배포 자료에 적용되는 권리 및 이용 정책 정보', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (250, '배포', 'DIST_LANGUAGE', 'dct:language', 'language', '언어', '배포 자료에 사용된 언어', 'TEXT', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (251, '배포', 'DIST_CONFORMSTO', 'dct:conformsTo', 'conformsTo', '준수 스키마', '배포 자료가 준수하는 데이터 모델, 스키마, 온톨로지 또는 프로파일', 'TEXT', 'Y', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (252, '배포', 'DIST_MEDIATYPE', 'dcat:mediaType', 'mediaType', '미디어 유형', '배포 파일의 미디어 유형(MIME Type)', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (253, '배포', 'DIST_MODIFIED', 'dct:modified', 'modified', '최근 수정일', '배포 자료가 변경되거나 수정된 가장 최근 날짜', 'DATE', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (254, '배포', 'DIST_PACKAGEFORMAT', 'dcat:packageFormat', 'packageFormat', '패키징 형식', '하나 이상의 관련 데이터 파일을 묶어 제공하는 파일 형식', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (255, '배포', 'DIST_ISSUED', 'dct:issued', 'issued', '최초 발행일', '배포 자료가 최초로 공식 발행 또는 공개된 날짜', 'DATE', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (256, '배포', 'DIST_RIGHTS', 'dct:rights', 'rights', '권리 정보', '배포 자료에 적용되는 지식재산권, 이용 제한 및 접근 권한 정보', 'TEXT', 'N', NULL, 'OFFERING', 'hdp.mtdt_pvsn.lmt_cn', NULL, '선택', 'Y'),
 (257, '배포', 'DIST_SPATIALRESOLUTIONINMETERS', 'dcat:spatialResolutionInMeters', 'spatialResolutionInMeters', '공간 해상도', '배포 자료에서 구분 가능한 최소 공간적 거리(m)', 'NUM', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (258, '배포', 'DIST_STATUS', 'adms:status', 'status', '배포 상태', '배포 자료의 관리 단계 및 상태 정보', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (259, '배포', 'DIST_TEMPORALRESOLUTION', 'dcat:temporalResolution', 'temporalResolution', '시간 해상도', '배포 자료에서 구분 가능한 최소 시간 간격', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (260, '배포', 'DIST_TITLE', 'dct:title', 'title', '제목', '배포 자료에 지정된 이름', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (261, '카탈로그 레코드', 'REC_DESCRIPTION', 'dct:description', 'description', '설명', '카탈로그에 대한 설명', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (262, '카탈로그 레코드', 'REC_TITLE', 'dct:title', 'title', '제목', '카탈로그에 지정된 이름', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (263, '카탈로그 레코드', 'REC_LANGUAGE', 'dct:language', 'language', '언어', '카탈로그에 있는 데이터셋의 메타데이터에 사용되는 언어(ISO 639-1 참조)', 'TEXT', 'N', NULL, 'SYSTEM', 'hdp.mtdt_ctlg.lang_cd', NULL, '선택', 'Y'),
 (264, '카탈로그 레코드', 'REC_SOURCE', 'dct:source', 'source', '원천 메타데이터', '데이터셋에 대한 메타데이터를 만드는 데 사용된 원천 메타데이터 참조', 'TEXT', 'N', NULL, 'SYSTEM', 'hdp.mtdt_vl.bss_doc_sn', '명세서에 한글 이름 없음 — 12/22 붙인 이름', '선택', 'Y'),
 (265, '데이터상품', 'NDI_FREEYN', 'ndi:freeYn', 'freeYn', '유·무료 여부', '상품의 유/무료를 기입(공백 시 무료)', 'TEXT', 'N', NULL, 'VALUE', NULL, '명세서상 빈칸은 ''무료'' 뜻 — 외부 연계 전 빈칸 확인 필요', '선택', 'Y'),
 (266, '데이터상품', 'NDI_PRICE', 'ndi:price', 'price', '상품 가격', '파일(건)당 가격 기입 ※ 숫자로만 기재 가능하며 공백 시 0 기입', 'NUM', 'N', NULL, 'VALUE', NULL, '명세서상 빈칸은 ''0'' 뜻 — 외부 연계 전 빈칸 확인 필요', '선택', 'Y'),
 (267, '데이터상품', 'NDI_DATATYPE', 'ndi:dataType', 'dataType', '데이터 유형', '데이터 유형을 기입(정형, 비정형, 혼합)', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (268, '데이터상품', 'NDI_MODITYPE', 'ndi:modiType', 'modiType', '데이터 생성방식', '데이터 생성방식을 기입(원천, 가공, 집계, 융합, 모름)', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (269, '데이터상품', 'NDI_FILESIZE', 'ndi:fileSize', 'fileSize', '파일 용량', '파일 용량을 기입', 'NUM', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (270, '데이터상품', 'NDI_FILEUNIT', 'ndi:fileUnit', 'fileUnit', '파일 용량 단위', 'BYTE, KB, MB, GB 등 용량의 단위', 'TEXT', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (271, '데이터 큐레이션', 'NDI_NEWSTITLE', 'ndi:newsTitle', 'newsTitle', '뉴스 제목', '데이터셋에 뉴스 제목(메타데이터 요소)을 추가하여 뉴스 내용과 연결된 명확한 식별자 제공', 'TEXT', 'Y', NULL, 'CONTS', 'hdp.mtdt_datst_conts.ttl', NULL, '선택', 'Y'),
 (272, '데이터 큐레이션', 'NDI_NEWSBODY', 'ndi:newsBody', 'newsBody', '뉴스 내용', '뉴스 내용을 기입', 'TEXT', 'Y', NULL, 'CONTS', 'hdp.mtdt_datst_conts.conts_cn', NULL, '선택', 'Y'),
 (273, '데이터 큐레이션', 'NDI_NEWSTHUMBNAIL', 'ndi:newsThumbnail', 'newsThumbnail', '뉴스 썸네일', '뉴스 썸네일 주소를 기입', 'URI', 'Y', NULL, 'CONTS', 'hdp.mtdt_datst_conts.thmb_url_addr', NULL, '선택', 'Y'),
 (274, '데이터 큐레이션', 'NDI_NEWSLINK', 'ndi:newsLink', 'newsLink', '뉴스 URL', '뉴스 주소를 기입', 'URI', 'Y', NULL, 'CONTS', 'hdp.mtdt_datst_conts.url_addr', NULL, '선택', 'Y'),
 (275, '데이터 큐레이션', 'NDI_USINGTITLE', 'ndi:usingTitle', 'usingTitle', '데이터 활용사례 제목', '데이터 활용사례 제목을 기입', 'TEXT', 'Y', NULL, 'CONTS', 'hdp.mtdt_datst_conts.ttl', NULL, '선택', 'Y'),
 (276, '데이터 큐레이션', 'NDI_USINGBODY', 'ndi:usingBody', 'usingBody', '데이터 활용사례 내용', '데이터 활용사례 내용을 기입', 'TEXT', 'Y', NULL, 'CONTS', 'hdp.mtdt_datst_conts.conts_cn', NULL, '선택', 'Y'),
 (277, '데이터 큐레이션', 'NDI_USINGTHUMBNAIL', 'ndi:usingThumbnail', 'usingThumbnail', '데이터 활용사례 썸네일', '데이터 활용사례 썸네일 주소를 기입', 'URI', 'Y', NULL, 'CONTS', 'hdp.mtdt_datst_conts.thmb_url_addr', NULL, '선택', 'Y'),
 (278, '데이터 큐레이션', 'NDI_USINGLINK', 'ndi:usingLink', 'usingLink', '데이터 활용사례 URL', '데이터 활용사례 주소를 기입', 'URI', 'Y', NULL, 'CONTS', 'hdp.mtdt_datst_conts.url_addr', NULL, '선택', 'Y'),
 (279, '데이터 큐레이션', 'NDI_FILEDN', 'ndi:fileDn', 'fileDn', '원본 데이터 다운로드 URL', '프로파일, 데이터 요약, 품질 검증, 샘플 항목을 위한 실제 데이터 다운로드 url ※ 외부로 노출되지 않으며 agent만 접근 가능(예: https://ndi.co.kr/data.csv)', 'URI', 'N', NULL, 'VALUE', NULL, '12/14 의정원 결정 — 적용 안 함', '선택', 'N'),
 (280, '데이터 큐레이션', 'NDI_SAMPLEDN', 'ndi:sampleDn', 'sampleDn', '샘플 데이터 다운로드 URL', '샘플 다운로드 url ※ 외부로 노출되지 않으며 agent만 접근 가능(예: https://ndi.co.kr/data.csv)', 'URI', 'N', NULL, 'VALUE', NULL, '12/14 의정원 결정 — 적용 안 함', '선택', 'N'),
 (281, '데이터 품질', 'NDI_SUMMARY', 'ndi:summary', 'summary', '요약정보', '큐레이션 요약정보를 json 형태로 기입', 'JSON', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (282, '데이터 품질', 'NDI_PROFILE', 'ndi:profile', 'profile', '프로파일링 정보', '프로파일링 정보를 json 형태로 기입', 'JSON', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (283, '데이터 품질', 'NDI_SAMPLE', 'ndi:sample', 'sample', '샘플 데이터', '샘플데이터를 json 형태로 기입', 'JSON', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y'),
 (284, '데이터 품질', 'NDI_QUALITY', 'ndi:quality', 'quality', '품질진단 정보', '품질진단 정보를 json 형태로 기입', 'JSON', 'N', NULL, 'VALUE', NULL, NULL, '선택', 'Y');

INSERT INTO mtdt_atrb (atrb_cd, src_se_cd, cls_cd, rdf_atrb_nm, eng_nm, korn_nm, dfn_cn, vl_type_cd, rept_prm_yn, cd_group_sn, strg_pstn_cd, strg_col_nm, com_rmrk_cn)
SELECT n.cd, 'HDCAT_KR', n.cls, n.rdf, n.eng, n.korn, n.dfn, n.vt, n.rept,
       (SELECT g.cd_group_sn FROM com_cd_group g WHERE g.cd_group_cd = n.cg), n.pstn, n.col, n.rmrk
  FROM new_atrb n ORDER BY n.seq;

INSERT INTO mtdt_std_ver_atrb (std_ver_sn, atrb_sn, rqt_level_cd, indct_seq, use_yn)
SELECT v.std_ver_sn, a.atrb_sn, n.lv, n.seq, n.use_yn
  FROM new_atrb n JOIN mtdt_atrb a ON a.atrb_cd = n.cd CROSS JOIN mtdt_std_ver v WHERE v.stts_cd = '적용';

INSERT INTO com_chg_hstry (trgt_tbl_nm, trgt_sn, artcl_nm, chg_se_cd, chg_aftr_cn, chg_rsn_cn, chnrg_id)
SELECT 'hdp.mtdt_atrb', a.atrb_sn, a.atrb_cd, '등록', jsonb_build_object('korn_nm', a.korn_nm, 'rqt_level_cd', n.lv, 'use_yn', n.use_yn),
       'HealthDCAT-KR 140개 항목 등록 (12/22)', 'V0026'
  FROM new_atrb n JOIN mtdt_atrb a ON a.atrb_cd = n.cd;

UPDATE mtdt_atrb SET strg_col_nm = 'hdp.mtdt_ctlg.srvc_cn' WHERE atrb_cd = 'CAT_SERVICE';

-- 4) 지금 있는 항목 3건 --------------------------------------------------------
INSERT INTO com_chg_hstry (trgt_tbl_nm, trgt_sn, artcl_nm, chg_se_cd, chg_bfr_cn, chg_aftr_cn, chg_rsn_cn, chnrg_id)
SELECT 'hdp.mtdt_std_ver_atrb', s.atrb_sn, x.col, '수정',
       jsonb_build_object('std_ver_sn', s.std_ver_sn, x.col, CASE x.col WHEN 'rqt_level_cd' THEN s.rqt_level_cd ELSE s.use_yn END),
       jsonb_build_object('std_ver_sn', s.std_ver_sn, x.col, x.aft), x.rsn, 'V0026'
  FROM (VALUES ('DS_DISTRIBUTION', 'rqt_level_cd', '권장', '명세서 12월 공유본 · 12/14 의정원 결정: 배포방식 필수 → 권장'),
               ('DS_PUBLISHER_MANAGER', 'use_yn', 'N', '명세서 12월 공유본: 발행기관과 중복이라 삭제 → 사용 안 함 (기관 연결 칸과 값은 유지)')) x(cd, col, aft, rsn)
  JOIN mtdt_atrb a ON a.atrb_cd = x.cd JOIN mtdt_std_ver_atrb s USING (atrb_sn) JOIN mtdt_std_ver v ON v.std_ver_sn = s.std_ver_sn AND v.stts_cd = '적용';

UPDATE mtdt_std_ver_atrb s SET rqt_level_cd = '권장' FROM mtdt_atrb a, mtdt_std_ver v
 WHERE a.atrb_sn = s.atrb_sn AND v.std_ver_sn = s.std_ver_sn AND v.stts_cd = '적용' AND a.atrb_cd = 'DS_DISTRIBUTION';
UPDATE mtdt_std_ver_atrb s SET use_yn = 'N' FROM mtdt_atrb a, mtdt_std_ver v
 WHERE a.atrb_sn = s.atrb_sn AND v.std_ver_sn = s.std_ver_sn AND v.stts_cd = '적용' AND a.atrb_cd = 'DS_PUBLISHER_MANAGER';

INSERT INTO com_chg_hstry (trgt_tbl_nm, trgt_sn, artcl_nm, chg_se_cd, chg_bfr_cn, chg_aftr_cn, chg_rsn_cn, chnrg_id)
SELECT 'hdp.mtdt_atrb', atrb_sn, 'dfn_cn', '수정', jsonb_build_object('dfn_cn', dfn_cn), jsonb_build_object('dfn_cn', '데이터를 게재하여 제공하는 기관의 정보 기입'),
       '명세서 12월 공유본 문구', 'V0026' FROM mtdt_atrb WHERE atrb_cd = 'DS_PUBLISHER';
UPDATE mtdt_atrb SET dfn_cn = '데이터를 게재하여 제공하는 기관의 정보 기입' WHERE atrb_cd = 'DS_PUBLISHER';

-- 5) 확인 — 필수 19 · 권장 37 · 선택 84 가 아니면 전체 취소 --------------------------
DO $c$
DECLARE a int; b int; c int; k int;
BEGIN
  SELECT count(*) FILTER (WHERE s.rqt_level_cd = '필수'), count(*) FILTER (WHERE s.rqt_level_cd = '권장'), count(*) FILTER (WHERE s.rqt_level_cd = '선택')
    INTO a, b, c
    FROM mtdt_std_ver_atrb s JOIN mtdt_std_ver v USING (std_ver_sn) JOIN mtdt_atrb t USING (atrb_sn)
   WHERE v.stts_cd = '적용' AND t.src_se_cd = 'HDCAT_KR' AND t.atrb_cd <> 'DS_PUBLISHER_MANAGER';
  SELECT count(*) INTO k FROM mtdt_std_ver WHERE stts_cd = '적용';
  IF (a, b, c, k) IS DISTINCT FROM (19, 37, 84, 1) THEN
    RAISE EXCEPTION 'V0026 확인 실패 — 필수 % · 권장 % · 선택 % · 적용 판 % (예상 19 · 37 · 84 · 1)', a, b, c, k;
  END IF;
END $c$;

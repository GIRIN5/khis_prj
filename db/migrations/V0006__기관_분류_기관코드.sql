-- 기관 분류 · 기관코드 정리 (12/3)
--   기관 유형(주된 기능) · 설립 구분 · 조직 형태를 칸을 나눠 기록 — 칸마다 값 하나
--   기관코드(org_cd) = 유형 앞자리 1 + 순번 6 (예: 1000001) — 화면 · API · 엑셀 · 회원 소속용
--   org_id 는 그대로 (다른 표 연결용, 밖으로 내보내지 않음)
--   유형 · 설립 구분 · 조직 형태의 값 목록은 공통코드(ORG_TYPE · ORG_FOUND · ORG_FORM)에서만 고를 수 있음
--   한 트랜잭션(batch.db_migrate) — 검사에 걸리면 아무것도 바뀌지 않음

-- 1) 공통코드
INSERT INTO cmm.code_set (set_cd, set_nm, system_type_cd, source_txt) VALUES
  ('ORG_TYPE',  '기관 유형 (주된 기능)', 'PORTAL', '한국표준산업분류(통계청)의 주된 활동 분류 원칙'),
  ('ORG_FOUND', '기관 설립 구분',        'PORTAL', '행정표준코드(행정안전부) · 공공기관 지정 현황'),
  ('ORG_FORM',  '기관 조직 형태',        'PORTAL', NULL);

INSERT INTO cmm.code_value (code_set_id, code, code_nm, sort_no)
SELECT s.code_set_id, v.code, v.nm, v.no FROM cmm.code_set s,
  (VALUES ('1', '의료기관', 1), ('2', '공공기관', 2), ('3', '연구기관', 3), ('4', '교육기관', 4), ('5', '학회·협회', 5), ('6', '산업체', 6), ('9', '기타', 7)) v(code, nm, no)
WHERE s.set_cd = 'ORG_TYPE';

INSERT INTO cmm.code_value (code_set_id, code, code_nm, sort_no)
SELECT s.code_set_id, v.code, v.nm, v.no FROM cmm.code_set s,
  (VALUES ('1', '공공', 1), ('2', '민간 비영리', 2), ('3', '민간 영리', 3)) v(code, nm, no)
WHERE s.set_cd = 'ORG_FOUND';

INSERT INTO cmm.code_value (code_set_id, code, code_nm, sort_no)
SELECT s.code_set_id, v.code, v.nm, v.no FROM cmm.code_set s,
  (VALUES ('1', '단독', 1), ('2', '하위 조직', 2), ('3', '한시 사업단', 3), ('4', '컨소시엄', 4)) v(code, nm, no)
WHERE s.set_cd = 'ORG_FORM';

-- 2) 칸 추가
ALTER TABLE cmm.organization
  ADD COLUMN org_cd        VARCHAR(7),
  ADD COLUMN found_type_cd VARCHAR(10),
  ADD COLUMN org_form_cd   VARCHAR(10) NOT NULL DEFAULT '단독';

-- 3) 지금 기관 63곳 값
CREATE TEMP TABLE _org (org_id bigint PRIMARY KEY, org_nm text, org_cd text, type_cd text, found_cd text, form_cd text, parent_id bigint) ON COMMIT DROP;
INSERT INTO _org VALUES
  (25, '가천대 길병원', '1000001', '의료기관', '민간 비영리', '단독', NULL),
  (38, '가톨릭대학교 서울성모병원', '1000002', '의료기관', '민간 비영리', '단독', NULL),
  (5, '강동경희대학교병원', '1000003', '의료기관', '민간 비영리', '단독', NULL),
  (6, '강릉아산병원', '1000004', '의료기관', '민간 비영리', '단독', NULL),
  (7, '강북삼성병원', '1000005', '의료기관', '민간 비영리', '단독', NULL),
  (8, '강원대학교병원', '1000006', '의료기관', '공공', '단독', NULL),
  (10, '건국대학교병원', '1000007', '의료기관', '민간 비영리', '단독', NULL),
  (11, '건양대학교병원', '1000008', '의료기관', '민간 비영리', '단독', NULL),
  (12, '경북대학교병원', '1000009', '의료기관', '공공', '단독', NULL),
  (13, '계명대학교 동산병원', '1000010', '의료기관', '민간 비영리', '단독', NULL),
  (14, '고려대학교의료원', '1000011', '의료기관', '민간 비영리', '단독', NULL),
  (17, '국립대병원 (부산대, 전남대, 경북대)', '1000012', '의료기관', '공공', '컨소시엄', NULL),
  (18, '국립암센터', '1000013', '의료기관', '공공', '단독', NULL),
  (20, '국립재활원', '1000014', '의료기관', '공공', '단독', NULL),
  (21, '국립정신건강센터', '1000015', '의료기관', '공공', '단독', NULL),
  (22, '국립중앙의료원', '1000016', '의료기관', '공공', '단독', NULL),
  (24, '국민건강보험 일산병원', '1000017', '의료기관', '공공', '단독', '23'),
  (1, '김안과병원', '1000018', '의료기관', '민간 비영리', '단독', NULL),
  (26, '대구가톨릭대학교의료원', '1000019', '의료기관', '민간 비영리', '단독', NULL),
  (29, '동국대학교일산병원', '1000020', '의료기관', '민간 비영리', '단독', NULL),
  (33, '부산대학교병원', '1000021', '의료기관', '공공', '단독', NULL),
  (34, '분당서울대학교병원', '1000022', '의료기관', '공공', '단독', NULL),
  (35, '삼성서울병원', '1000023', '의료기관', '민간 비영리', '단독', NULL),
  (36, '삼성창원병원', '1000024', '의료기관', '민간 비영리', '단독', NULL),
  (37, '서울대학교병원', '1000025', '의료기관', '공공', '단독', NULL),
  (39, '서울아산병원', '1000026', '의료기관', '민간 비영리', '단독', NULL),
  (32, '서울특별시보라매병원', '1000027', '의료기관', '공공', '단독', NULL),
  (40, '세브란스병원', '1000028', '의료기관', '민간 비영리', '단독', NULL),
  (41, '아주대학교병원', '1000029', '의료기관', '민간 비영리', '단독', NULL),
  (42, '양산부산대학교병원', '1000030', '의료기관', '공공', '단독', NULL),
  (44, '울산대학교병원', '1000031', '의료기관', '민간 비영리', '단독', NULL),
  (45, '원주세브란스기독병원', '1000032', '의료기관', '민간 비영리', '단독', NULL),
  (46, '의료데이터중심병원 참여기관', '1000033', '의료기관', NULL, '컨소시엄', NULL),
  (47, '이대서울병원', '1000034', '의료기관', '민간 비영리', '단독', NULL),
  (48, '전남대학교병원', '1000035', '의료기관', '공공', '단독', NULL),
  (49, '전북대학교병원', '1000036', '의료기관', '공공', '단독', NULL),
  (50, '중앙대학교병원', '1000037', '의료기관', '민간 비영리', '단독', NULL),
  (53, '차의과학대학교 분당차병원', '1000038', '의료기관', '민간 비영리', '단독', NULL),
  (55, '충남대학교병원', '1000039', '의료기관', '공공', '단독', NULL),
  (56, '충북대학교병원', '1000040', '의료기관', '공공', '단독', NULL),
  (58, '칠곡경북대학교병원', '1000041', '의료기관', '공공', '단독', NULL),
  (64, '한길안과병원', '1000042', '의료기관', '민간 비영리', '단독', NULL),
  (4, '한림대학교강남성심병원', '1000043', '의료기관', '민간 비영리', '단독', NULL),
  (66, '한림대학교성심병원', '1000044', '의료기관', '민간 비영리', '단독', NULL),
  (54, '한림대학교춘천성심병원', '1000045', '의료기관', '민간 비영리', '단독', NULL),
  (67, '한양대학교병원', '1000046', '의료기관', '민간 비영리', '단독', NULL),
  (68, '화순전남대학교병원', '1000047', '의료기관', '공공', '단독', NULL),
  (9, '건강보험심사평가원', '2000001', '공공기관', '공공', '단독', NULL),
  (15, '국가데이터처', '2000002', '공공기관', '공공', '단독', NULL),
  (16, '국가암데이터센터', '2000003', '공공기관', '공공', '하위 조직', '18'),
  (19, '국립장기조직혈액관리원', '2000004', '공공기관', '공공', '단독', NULL),
  (23, '국민건강보험공단', '2000005', '공공기관', '공공', '단독', NULL),
  (30, '병무청', '2000006', '공공기관', '공공', '단독', NULL),
  (69, '중앙암등록본부', '2000007', '공공기관', '공공', '하위 조직', '18'),
  (51, '질병관리청', '2000008', '공공기관', '공공', '단독', NULL),
  (61, '한국보건의료정보원', '2000009', '공공기관', '공공', '단독', NULL),
  (63, '한국지능정보사회진흥원', '2000010', '공공기관', '공공', '단독', NULL),
  (52, '국립보건연구원', '3000001', '연구기관', '공공', '단독', '51'),
  (57, '치매극복연구개발사업단', '3000002', '연구기관', '공공', '한시 사업단', NULL),
  (59, '한국과학기술정보연구원', '3000003', '연구기관', '공공', '단독', NULL),
  (60, '한국보건사회연구원', '3000004', '연구기관', '공공', '단독', NULL),
  (62, '한국장기이식연구단', '3000005', '연구기관', '민간 비영리', '단독', NULL),
  (27, '대한뇌졸중학회', '5000001', '학회·협회', '민간 비영리', '단독', NULL);

DO $chk$
DECLARE r record; n int := 0;
BEGIN
    FOR r IN SELECT m.org_id, m.org_nm, o.org_nm db_nm FROM _org m LEFT JOIN cmm.organization o ON o.org_id = m.org_id
             WHERE o.org_id IS NULL OR o.org_nm <> m.org_nm LOOP
        RAISE WARNING '기관 % 이름이 다름: 정리표 % / DB %', r.org_id, r.org_nm, r.db_nm; n := n + 1;
    END LOOP;
    IF n > 0 THEN RAISE EXCEPTION '정리표와 DB가 % 곳 다름 — 중단 (아무것도 바뀌지 않음)', n; END IF;
END $chk$;

UPDATE cmm.organization o
   SET org_cd = m.org_cd, org_type_cd = m.type_cd, found_type_cd = m.found_cd, org_form_cd = m.form_cd,
       parent_org_id = coalesce(m.parent_id, o.parent_org_id)
  FROM _org m WHERE o.org_id = m.org_id;

-- 정리표에 없는 기관(논문 소속 등으로 들어온 기관)은 예전 유형으로 옮기고 확인 대상으로 알림
UPDATE cmm.organization SET org_type_cd = CASE org_type_cd
        WHEN '의료기관' THEN '의료기관' WHEN '대학' THEN '교육기관' WHEN '학회' THEN '학회·협회'
        WHEN '연구기관' THEN '연구기관' WHEN '사업단·연구단' THEN '연구기관'
        WHEN '공공기관' THEN '공공기관' WHEN '중개포털' THEN '공공기관' WHEN '하위 조직' THEN '공공기관'
        ELSE '기타' END
 WHERE org_cd IS NULL;

DO $rest$
DECLARE r record; d int; n int;
BEGIN
    FOR r IN SELECT org_id, org_nm, org_type_cd FROM cmm.organization WHERE org_cd IS NULL ORDER BY org_type_cd, org_nm LOOP
        SELECT v.code::int INTO d FROM cmm.code_value v JOIN cmm.code_set s USING (code_set_id)
         WHERE s.set_cd = 'ORG_TYPE' AND v.code_nm = r.org_type_cd;
        SELECT coalesce(max(org_cd::int), d * 1000000) + 1 INTO n FROM cmm.organization
         WHERE org_cd::int BETWEEN d * 1000000 + 1 AND d * 1000000 + 999999;
        UPDATE cmm.organization SET org_cd = n::text WHERE org_id = r.org_id;
        RAISE NOTICE '정리표 밖 기관 — 유형 확인 필요: % % → % (%)', r.org_id, r.org_nm, n, r.org_type_cd;
    END LOOP;
END $rest$;

ALTER TABLE cmm.organization ALTER COLUMN org_cd SET NOT NULL;
ALTER TABLE cmm.organization ADD CONSTRAINT organization_org_cd_key UNIQUE (org_cd);

-- 4) 값 검사 — 유형 · 설립 구분 · 조직 형태는 공통코드에 있는 값만
CREATE FUNCTION cmm.org_code_ok(p_set text, p_nm text) RETURNS boolean LANGUAGE sql STABLE AS $f$
    SELECT p_nm IS NULL OR EXISTS (SELECT 1 FROM cmm.code_value v JOIN cmm.code_set s USING (code_set_id)
                                    WHERE s.set_cd = p_set AND v.code_nm = p_nm AND v.is_active)
$f$;

-- 5) 새 기관: 검사 후 기관코드가 비어 있으면 유형 앞자리 + 그 유형의 마지막 순번 다음
CREATE FUNCTION cmm.organization_before() RETURNS trigger LANGUAGE plpgsql AS $f$
DECLARE d int;
BEGIN
    IF NOT cmm.org_code_ok('ORG_TYPE', NEW.org_type_cd) THEN RAISE EXCEPTION '기관 유형 값이 공통코드에 없음: %', NEW.org_type_cd; END IF;
    IF NOT cmm.org_code_ok('ORG_FOUND', NEW.found_type_cd) THEN RAISE EXCEPTION '설립 구분 값이 공통코드에 없음: %', NEW.found_type_cd; END IF;
    IF NOT cmm.org_code_ok('ORG_FORM', NEW.org_form_cd) THEN RAISE EXCEPTION '조직 형태 값이 공통코드에 없음: %', NEW.org_form_cd; END IF;
    IF TG_OP = 'INSERT' AND NEW.org_cd IS NULL THEN
        SELECT coalesce(max(v.code::int), 9) INTO d FROM cmm.code_value v JOIN cmm.code_set s USING (code_set_id)
         WHERE s.set_cd = 'ORG_TYPE' AND v.code_nm = NEW.org_type_cd;
        PERFORM pg_advisory_xact_lock(hashtext('cmm.organization.org_cd'));
        SELECT (coalesce(max(org_cd::int), d * 1000000) + 1)::text INTO NEW.org_cd FROM cmm.organization
         WHERE org_cd::int BETWEEN d * 1000000 + 1 AND d * 1000000 + 999999;
    END IF;
    RETURN NEW;
END $f$;
CREATE TRIGGER organization_before BEFORE INSERT OR UPDATE ON cmm.organization FOR EACH ROW EXECUTE FUNCTION cmm.organization_before();

-- 6) 코멘트
COMMENT ON COLUMN cmm.organization.org_cd        IS '기관코드 — 유형 앞자리 1 + 순번 6 (화면 · API · 회원 소속용)';
COMMENT ON COLUMN cmm.organization.org_type_cd   IS '기관 유형 — 주된 기능 하나 (공통코드 ORG_TYPE)';
COMMENT ON COLUMN cmm.organization.found_type_cd IS '설립 구분 — 공공 / 민간 비영리 / 민간 영리 (공통코드 ORG_FOUND, 컨소시엄은 비울 수 있음)';
COMMENT ON COLUMN cmm.organization.org_form_cd   IS '조직 형태 — 단독 / 하위 조직 / 한시 사업단 / 컨소시엄 (공통코드 ORG_FORM)';
COMMENT ON COLUMN cmm.organization.parent_org_id IS '상위 기관 — 하위 조직은 소속 기관, 한시 사업단은 주관기관, 소속기관은 소관 기관';

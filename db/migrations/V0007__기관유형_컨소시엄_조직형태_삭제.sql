-- 기관 유형에 컨소시엄 추가 · 조직 형태 칸 삭제 (12/3)
--   컨소시엄(여러 기관의 묶음)은 한 기관의 기능으로 나눌 수 없어 기관 유형 8번으로 둠
--   조직 형태(org_form_cd)는 없앰
--     하위 조직 → 상위 기관(parent_org_id)이 있으면 하위 조직
--     컨소시엄 → 기관 유형 8번
--     한시 사업단 → 기능대로(연구기관). 사업이 끝나면 사용 안 함 처리
--   하위 조직 기준: 별도 법인이 아닌 내부 조직 · 소속기관이고, 상위 기관도 기관 표에 있을 때
--   한 트랜잭션(batch.db_migrate) — 검사에 걸리면 아무것도 바뀌지 않음

-- 0) 대상 기관 이름 확인
DO $chk$
DECLARE r record; n int := 0;
BEGIN
    FOR r IN SELECT m.id, m.nm, o.org_nm db_nm
               FROM (VALUES (17, '국립대병원 (부산대, 전남대, 경북대)'), (46, '의료데이터중심병원 참여기관'),
                            (19, '국립장기조직혈액관리원'), (51, '질병관리청')) m(id, nm)
               LEFT JOIN cmm.organization o ON o.org_id = m.id
              WHERE o.org_id IS NULL OR o.org_nm <> m.nm LOOP
        RAISE WARNING '기관 % 이름이 다름: 예상 % / DB %', r.id, r.nm, r.db_nm; n := n + 1;
    END LOOP;
    IF EXISTS (SELECT 1 FROM cmm.organization WHERE org_cd LIKE '8%') THEN
        RAISE WARNING '기관코드 8로 시작하는 기관이 이미 있음'; n := n + 1;
    END IF;
    IF n > 0 THEN RAISE EXCEPTION '확인 % 건 — 중단 (아무것도 바뀌지 않음)', n; END IF;
END $chk$;

-- 1) 공통코드: 기관 유형 8 컨소시엄 (기타는 맨 뒤로)
UPDATE cmm.code_value v SET sort_no = 8 FROM cmm.code_set s
 WHERE v.code_set_id = s.code_set_id AND s.set_cd = 'ORG_TYPE' AND v.code = '9';
INSERT INTO cmm.code_value (code_set_id, code, code_nm, sort_no)
SELECT code_set_id, '8', '컨소시엄', 7 FROM cmm.code_set WHERE set_cd = 'ORG_TYPE';

-- 2) 컨소시엄 2곳: 유형 · 기관코드
UPDATE cmm.organization SET org_type_cd = '컨소시엄', org_cd = '8000001' WHERE org_id = 17;
UPDATE cmm.organization SET org_type_cd = '컨소시엄', org_cd = '8000002' WHERE org_id = 46;

-- 3) 하위 조직 기준에 맞춤: 국립장기조직혈액관리원 → 질병관리청 소속
UPDATE cmm.organization SET parent_org_id = 51 WHERE org_id = 19;

-- 4) 값 검사 함수에서 조직 형태를 뺌 (나머지는 V0006 과 같음)
CREATE OR REPLACE FUNCTION cmm.organization_before() RETURNS trigger LANGUAGE plpgsql AS $f$
DECLARE d int;
BEGIN
    IF NOT cmm.org_code_ok('ORG_TYPE', NEW.org_type_cd) THEN RAISE EXCEPTION '기관 유형 값이 공통코드에 없음: %', NEW.org_type_cd; END IF;
    IF NOT cmm.org_code_ok('ORG_FOUND', NEW.found_type_cd) THEN RAISE EXCEPTION '설립 구분 값이 공통코드에 없음: %', NEW.found_type_cd; END IF;
    IF TG_OP = 'INSERT' AND NEW.org_cd IS NULL THEN
        SELECT coalesce(max(v.code::int), 9) INTO d FROM cmm.code_value v JOIN cmm.code_set s USING (code_set_id)
         WHERE s.set_cd = 'ORG_TYPE' AND v.code_nm = NEW.org_type_cd;
        PERFORM pg_advisory_xact_lock(hashtext('cmm.organization.org_cd'));
        SELECT (coalesce(max(org_cd::int), d * 1000000) + 1)::text INTO NEW.org_cd FROM cmm.organization
         WHERE org_cd::int BETWEEN d * 1000000 + 1 AND d * 1000000 + 999999;
    END IF;
    RETURN NEW;
END $f$;

-- 5) 조직 형태 칸 · 공통코드 삭제
ALTER TABLE cmm.organization DROP COLUMN org_form_cd;
DELETE FROM cmm.code_value v USING cmm.code_set s WHERE v.code_set_id = s.code_set_id AND s.set_cd = 'ORG_FORM';
DELETE FROM cmm.code_set WHERE set_cd = 'ORG_FORM';

-- 6) 코멘트
COMMENT ON COLUMN cmm.organization.org_type_cd   IS '기관 유형 — 주된 기능 하나, 여러 기관의 묶음은 컨소시엄 (공통코드 ORG_TYPE)';
COMMENT ON COLUMN cmm.organization.found_type_cd IS '설립 구분 — 공공 / 민간 비영리 / 민간 영리 (공통코드 ORG_FOUND, 컨소시엄은 비울 수 있음)';
COMMENT ON COLUMN cmm.organization.parent_org_id IS '상위 기관 — 별도 법인이 아닌 내부 조직 · 소속기관일 때, 상위 기관이 기관 표에 있으면 연결 (있으면 하위 조직)';

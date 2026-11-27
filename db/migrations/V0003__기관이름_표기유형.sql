-- 기관 이름 유형에 '표기' 추가 (11/27)
--   표기 = 화면 이름(organization.org_nm)과 같은 줄 — 공식 목록 이름과 다를 때
--   공식 = 공식 목록(행정표준코드 · 심평원 · 대학알리미 · KCI)에 적힌 이름. org_nm 이 공식 이름과 같으면 그 줄 하나가 '공식'
-- 지금까지는 기관을 만들 때 org_nm 을 무조건 '공식'으로 넣었음 (실제로는 의정원 리스트 등 원문 이름) → '표기'로 바로잡음.
-- 공식 이름은 관리자 › 기관 관리에서 확정할 때 공식 목록 후보로 채움

ALTER TABLE cmm.org_name DROP CONSTRAINT org_name_name_type_cd_check;
ALTER TABLE cmm.org_name ADD CONSTRAINT org_name_name_type_cd_check
    CHECK (name_type_cd IN ('표기', '공식', '줄임말', '표기변형', '옛이름', '영문'));

UPDATE cmm.org_name n SET name_type_cd = '표기'
FROM cmm.organization o
WHERE o.org_id = n.org_id AND n.name_nm = o.org_nm AND n.name_type_cd = '공식' AND o.std_src_cd IS NULL;

COMMENT ON COLUMN cmm.org_name.name_type_cd IS '이름 유형 — 표기(화면 이름) · 공식(공식 목록 이름) · 줄임말 · 표기변형 · 옛이름 · 영문';
COMMENT ON COLUMN cmm.organization.org_nm IS '표기명 — 화면에 보이는 기관 이름 (기관당 1개, 관리자가 확정)';
COMMENT ON COLUMN cmm.organization.confirmed_dt IS '확인일 — 표기명·공식명·근거를 확정한 날. 비어 있으면 미확정 기관 (관리자 › 기관 관리에서 확인)';

-- 기관 표준명의 근거 (11/27) — 표준명을 어느 공식 목록의 어느 코드에서 가져왔는지, 누가 언제 확인했는지
-- 값 채우기는 batch.org_dict_apply (기관명 대조표 확정=Y 줄)

ALTER TABLE cmm.organization
    ADD COLUMN std_src_cd    VARCHAR(10),
    ADD COLUMN src_code      VARCHAR(200),
    ADD COLUMN basis_url     VARCHAR(500),
    ADD COLUMN basis_file_nm VARCHAR(200),
    ADD COLUMN confirmed_by  VARCHAR(50),
    ADD COLUMN confirmed_dt  DATE;

ALTER TABLE cmm.organization
    ADD CONSTRAINT organization_std_src_cd_check
    CHECK (std_src_cd IS NULL OR std_src_cd IN ('사전', '행정', '심평원', '대학', 'KCI', '사람 판단'));

COMMENT ON COLUMN cmm.organization.std_src_cd    IS '기준 출처 — 표준명을 가져온 공식 목록 (행정=행정표준코드 / 심평원=요양기관 / 대학=대학알리미 / KCI=학술지 발행기관 / 사람 판단=목록에 없음)';
COMMENT ON COLUMN cmm.organization.src_code      IS '출처 코드 — 그 목록의 식별값 (행정기관코드 · 암호화 요양기호 · 학교명 · 발행기관명)';
COMMENT ON COLUMN cmm.organization.basis_url     IS '근거 URL — 목록을 내려받은 곳 또는 사람 판단 근거 페이지';
COMMENT ON COLUMN cmm.organization.basis_file_nm IS '기준 파일 — 대조에 쓴 목록 파일 이름 (기준일 포함)';
COMMENT ON COLUMN cmm.organization.confirmed_by  IS '확인자 — 표준명을 확정한 사람';
COMMENT ON COLUMN cmm.organization.confirmed_dt  IS '확인일 — 표준명을 확정한 날';

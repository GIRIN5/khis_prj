-- 공식 기관 목록 (11/27) — 공식 자료(행정표준코드 · 심평원 요양기관 개설 현황 · 대학알리미 · KCI)에 기재된 기관 기록을 그대로 보관
--   '공식' 이름은 이 표에서만 나옴 (관리자가 입력·수정하지 않음). 기관 표(cmm.organization)의 기준 출처·출처 코드가 이 표의 한 줄을 가리킴
--   자료를 새로 받으면 batch.org_index 가 갱신: 새 기록 추가 · 이름 바뀐 기록 고침(예전 이름은 변경 이력에) · 새 자료에 없는 기록은 지우지 않고 is_current = FALSE
--   폐지 기관(행정표준코드 '폐지 기관')도 넣음 — 폐지일 · 이어지는 기관(행정 '이전기관코드')으로 옛 이름 근거 확인

CREATE TABLE cmm.org_registry (
    registry_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    src_cd          VARCHAR(10)  NOT NULL CHECK (src_cd IN ('행정', '심평원', '대학', 'KCI')),
    src_code        VARCHAR(200) NOT NULL,
    official_nm     VARCHAR(300) NOT NULL,
    full_nm         VARCHAR(500),
    parent_nm       VARCHAR(300),
    region_nm       VARCHAR(100),
    kind_nm         VARCHAR(50),
    open_dt         DATE,
    close_dt        DATE,
    prev_code       VARCHAR(200),
    basis_url       VARCHAR(500),
    basis_file_nm   VARCHAR(200) NOT NULL,
    is_current      BOOLEAN      NOT NULL DEFAULT TRUE,
    first_seen_dt   DATE         NOT NULL DEFAULT current_date,
    last_seen_dt    DATE         NOT NULL DEFAULT current_date,
    updated_at      TIMESTAMP    NOT NULL DEFAULT now(),
    CONSTRAINT org_registry_src_key UNIQUE (src_cd, src_code)
);
CREATE INDEX org_registry_official_nm_idx ON cmm.org_registry (official_nm);

COMMENT ON TABLE  cmm.org_registry IS '공식 기관 목록 — 공식 자료에 기재된 기관 기록 원문 (행정표준코드 기관 단위 · 심평원 요양기관 개설 현황 병원급 · 대학알리미 학교 · KCI 발행기관)';
COMMENT ON COLUMN cmm.org_registry.registry_id   IS '공식 기록 일련번호';
COMMENT ON COLUMN cmm.org_registry.src_cd        IS '출처 — 행정 / 심평원 / 대학 / KCI';
COMMENT ON COLUMN cmm.org_registry.src_code      IS '출처 코드 — 행정기관코드 · 암호화 요양기호 · 학교명 · (소속 대학) 발행기관명';
COMMENT ON COLUMN cmm.org_registry.official_nm   IS '공식 이름 — 공식 자료에 기재된 그대로 (바꾸지 않음)';
COMMENT ON COLUMN cmm.org_registry.full_nm       IS '전체 이름 — 행정표준코드 전체기관명 (상위 기관이 붙은 이름)';
COMMENT ON COLUMN cmm.org_registry.parent_nm     IS '상위 — 행정 상위기관 / KCI 부설연구소 소속 대학';
COMMENT ON COLUMN cmm.org_registry.region_nm     IS '지역 — 시도 시군구 (심평원) / 지역 (대학)';
COMMENT ON COLUMN cmm.org_registry.kind_nm       IS '종별 — 요양종별 · 학교구분 · 기관 구분 · 행정 유형';
COMMENT ON COLUMN cmm.org_registry.open_dt       IS '생성·개설일';
COMMENT ON COLUMN cmm.org_registry.close_dt      IS '폐지일 — 행정표준코드 폐지 기관';
COMMENT ON COLUMN cmm.org_registry.prev_code     IS '이전 기관 코드 — 행정표준코드 이전기관코드 (이 기관이 이어받은 기관)';
COMMENT ON COLUMN cmm.org_registry.basis_url     IS '근거 URL — 자료를 내려받은 곳';
COMMENT ON COLUMN cmm.org_registry.basis_file_nm IS '기준 파일 — 마지막으로 이 기록을 확인한 자료 파일 (기준일 포함)';
COMMENT ON COLUMN cmm.org_registry.is_current    IS '현재 목록에 있음 — 최신 자료에 있으면 TRUE, 폐지 · 최신 자료에서 빠짐이면 FALSE';
COMMENT ON COLUMN cmm.org_registry.first_seen_dt IS '처음 적재한 날';
COMMENT ON COLUMN cmm.org_registry.last_seen_dt  IS '마지막으로 자료에서 확인한 날';
COMMENT ON COLUMN cmm.org_registry.updated_at    IS '마지막 변경 시각';

-- 기관 표의 기준 출처 · 출처 코드 → 공식 기록 (사람 판단은 코드가 비어 있어 연결 없음)
-- NOT VALID: 이 표는 비어 있는 채로 만들어지므로 이미 코드를 적어 둔 기관은 지금 검사하지 않음 (새로 쓰는 값만 검사).
--            batch.org_index --apply 로 목록을 채운 뒤 그 도구가 VALIDATE 함
ALTER TABLE cmm.organization ADD CONSTRAINT organization_registry_fkey
    FOREIGN KEY (std_src_cd, src_code) REFERENCES cmm.org_registry (src_cd, src_code) NOT VALID;

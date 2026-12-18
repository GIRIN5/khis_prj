-- V0022 코드표 설명 칸 (2026-12-17)
--   홈 '분류별 리소스 탐색' 카드 설명이 화면 코드(Home.jsx)에만 있고 DB · API 에는 없었음 → 코드표에 설명 칸을 두고 API-03 이 내려 줌
--   com_cd.expln_cn       : 코드 하나의 설명 (데이터 유형 임상 · 공공 · R&D, 보건 주제 20개 카드 설명)
--   com_cd_group.expln_cn : 코드 묶음 설명 (데이터 유형 묶음 = 홈 '전체' 카드, 보건 주제 묶음 = HealthDCAT-KR 기준 · 상위 4개 안내)
--   칸 이름 expln_cn 은 공통표준(V0011)의 '설명내용'과 같음. 값은 data/db/코드표_설명_입력_261217.sql
ALTER TABLE hdp.com_cd       ADD COLUMN IF NOT EXISTS expln_cn varchar(4000);
ALTER TABLE hdp.com_cd_group ADD COLUMN IF NOT EXISTS expln_cn varchar(4000);
COMMENT ON COLUMN hdp.com_cd.expln_cn       IS '설명내용 — 화면 카드 설명 등 (API-03 description)';
COMMENT ON COLUMN hdp.com_cd_group.expln_cn IS '설명내용 — 코드 묶음 설명 (API-03 total · categoryGroup)';

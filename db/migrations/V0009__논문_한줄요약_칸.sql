-- 논문 한 줄 요약(한국어) 칸 (12/3) — 연구정보 · 상세 논문 목록 P-09 용, batch.papers.paper_oneline 이 채움
--   기존 summary_ko 는 AI 판정 때 덤으로 나온 글(데이터셋 쪽으로 치우침)이라 따로 둠
--   화면 표시는 'AI 요약' 표시 · 원문 링크 · 출처 표기 조건 (협의 필요 항목 5)
ALTER TABLE rsch.document
    ADD COLUMN IF NOT EXISTS oneline_ko       text,
    ADD COLUMN IF NOT EXISTS oneline_model_nm varchar(100),
    ADD COLUMN IF NOT EXISTS oneline_at       timestamp;

COMMENT ON COLUMN rsch.document.oneline_ko       IS '한 줄 요약 (AI, 한국어 1문장 40~90자) — 초록 번역 아님, 화면에 ''AI 요약''으로 표시';
COMMENT ON COLUMN rsch.document.oneline_model_nm IS '한 줄 요약을 만든 AI 모델';
COMMENT ON COLUMN rsch.document.oneline_at       IS '한 줄 요약 생성 일시';

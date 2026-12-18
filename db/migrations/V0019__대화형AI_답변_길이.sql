-- V0019 대화형 AI 답변이 중간에 끊기는 문제 (2026-12-10)
--   원인: 업무 모델 ai-search 의 호출 설정 max_tokens = 900. 12/9 부터 근거 데이터셋을 최대 5건까지 보내면서
--         [요약] + 데이터셋 5건 설명이 900 토큰을 넘어 글 끝이 잘림 (예: '간암 임상 데이터 알려줘' → '…이후 K-CURE' 에서 끝)
--   조치: ai-search 만 2000 으로 (나머지 설정 · 다른 업무 모델은 그대로). 관리자 > AI 모델 관리 에서 바꾼 것과 같음
UPDATE hdp.ai_task_mdl
   SET clot_stng_cn = coalesce(clot_stng_cn, '{}'::jsonb) || '{"max_tokens": 2000}'::jsonb,
       mdfcn_dt = now()
 WHERE task_mdl_cd = 'ai-search';

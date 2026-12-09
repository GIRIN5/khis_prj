-- V0018 V0017 표 · 컬럼 이름을 공통표준(행정안전부 8차) 규칙에 맞춤 (2026-12-09)
--   규칙(V0011 과 같음): 공통표준 용어가 있으면 그 약어 → 없으면 표준 단어 약어 조합 → 그래도 없으면 기관 단어(org_words.txt)
--   V0017 은 동료 제안 이름 그대로였음 — 표준 단어에 없는 말(chat · intp · trc · prmpt · nrmlz · cand · intnt · smntc · rrnk · cache)과
--   뜻이 다른 약어(fnl = 완성, mrg = 결혼)가 섞여 있어 바꿈. 데이터는 그대로(이름만), 앱 코드도 같이 바꿈
--
--   srch_chat_intp → srch_cnvrs_anls (검색 대화 분석)   srch_chat_rslt → srch_cnvrs_rslt (검색 대화 결과)
--   srch_chat_trc  → srch_cnvrs_log  (검색 대화 로그)   com_ntc: 이름 그대로, 제목 · 내용만 공통표준 용어(공지제목 · 공지내용)

ALTER TABLE hdp.srch_chat_intp RENAME TO srch_cnvrs_anls;
ALTER TABLE hdp.srch_cnvrs_anls RENAME COLUMN prmpt_ver_nm TO anls_ver_nm;     -- 분석 버전 명 (프롬프트 판 + 모델)
ALTER TABLE hdp.srch_cnvrs_anls RENAME COLUMN rslt_cn TO anls_cn;              -- 분석 내용 (용어 ANLS_CN)
ALTER TABLE hdp.srch_cnvrs_anls RENAME COLUMN use_cnt TO use_nmtm;             -- 사용 횟수 (용어 USE_NMTM)
ALTER TABLE hdp.srch_cnvrs_anls RENAME CONSTRAINT pk_srch_chat_intp TO pk_srch_cnvrs_anls;
ALTER INDEX hdp.ix_srch_chat_intp_last_use_dt RENAME TO ix_srch_cnvrs_anls_last_use_dt;

ALTER TABLE hdp.srch_chat_rslt RENAME TO srch_cnvrs_rslt;
ALTER TABLE hdp.srch_cnvrs_rslt RENAME COLUMN nrmlz_key_cn TO srch_cnd_cn;     -- 검색 조건 내용 (대표어 + 기간 + 검색 대상)
ALTER TABLE hdp.srch_cnvrs_rslt RENAME COLUMN cand_list TO trgt_list;          -- 대상 목록 (등급을 매긴 후보)
ALTER TABLE hdp.srch_cnvrs_rslt RENAME COLUMN fnl_list TO slctn_list;          -- 선정 목록 (화면에 보이는 것)
ALTER TABLE hdp.srch_cnvrs_rslt RENAME COLUMN use_cnt TO use_nmtm;
ALTER TABLE hdp.srch_cnvrs_rslt RENAME CONSTRAINT pk_srch_chat_rslt TO pk_srch_cnvrs_rslt;
ALTER INDEX hdp.ix_srch_chat_rslt_last_use_dt RENAME TO ix_srch_cnvrs_rslt_last_use_dt;

ALTER TABLE hdp.srch_chat_trc RENAME TO srch_cnvrs_log;
ALTER TABLE hdp.srch_cnvrs_log RENAME COLUMN trc_sn TO log_sn;                 -- 로그 일련번호 (용어 LOG_SN)
ALTER TABLE hdp.srch_cnvrs_log RENAME COLUMN nrmlz_key_cn TO srch_cnd_cn;
ALTER TABLE hdp.srch_cnvrs_log RENAME COLUMN intnt_cd TO srch_trgt_cd;         -- 검색 대상 코드 (dataset · paper · researcher)
ALTER TABLE hdp.srch_cnvrs_log RENAME COLUMN slctn_cd TO slctn_mnbd_cd;        -- 선정 주체 코드 (server · ai) — rsch_datst_ltrt.jgmt_mnbd_cd 와 같은 짜임
ALTER TABLE hdp.srch_cnvrs_log RENAME COLUMN intp_stts_cd TO anls_stts_cd;     -- 분석 상태 코드
ALTER TABLE hdp.srch_cnvrs_log RENAME COLUMN intp_cn TO anls_cn;               -- 분석 내용
ALTER TABLE hdp.srch_cnvrs_log RENAME COLUMN smntc_cn TO mnng_srch_cn;         -- 의미 검색 내용
ALTER TABLE hdp.srch_cnvrs_log RENAME COLUMN mrg_list TO intg_list;            -- 통합 목록
ALTER TABLE hdp.srch_cnvrs_log RENAME COLUMN rrnk_cn TO grd_cn;                -- 등급 내용 (용어 GRD_CN)
ALTER TABLE hdp.srch_cnvrs_log RENAME COLUMN fnl_list TO slctn_list;
ALTER TABLE hdp.srch_cnvrs_log RENAME COLUMN cache_use_yn TO ruse_yn;          -- 재사용 여부 (용어 RUSE_YN)
ALTER TABLE hdp.srch_cnvrs_log RENAME CONSTRAINT pk_srch_chat_trc TO pk_srch_cnvrs_log;
ALTER INDEX hdp.ix_srch_chat_trc_reg_dt RENAME TO ix_srch_cnvrs_log_reg_dt;

-- com_ntc: 공통표준 용어 공지제목(NTC_TTL, 명V256) · 공지내용(NTC_CN, 내용V4000)
ALTER TABLE hdp.com_ntc RENAME COLUMN ttl TO ntc_ttl;
ALTER TABLE hdp.com_ntc ALTER COLUMN ntc_ttl TYPE varchar(256);
ALTER TABLE hdp.com_ntc ALTER COLUMN ntc_cn TYPE varchar(4000);

-- 자동 번호(IDENTITY) 시퀀스 이름도 hdp 규칙(sq_테이블_컬럼)으로
DO $sq$
DECLARE s text;
BEGIN
  s := pg_get_serial_sequence('hdp.srch_cnvrs_log', 'log_sn');
  IF s IS NOT NULL AND s <> 'hdp.sq_srch_cnvrs_log_log_sn' THEN EXECUTE format('ALTER SEQUENCE %s RENAME TO sq_srch_cnvrs_log_log_sn', s); END IF;
  s := pg_get_serial_sequence('hdp.com_ntc', 'ntc_sn');
  IF s IS NOT NULL AND s <> 'hdp.sq_com_ntc_ntc_sn' THEN EXECUTE format('ALTER SEQUENCE %s RENAME TO sq_com_ntc_ntc_sn', s); END IF;
END
$sq$;

-- 코멘트 (예전 이름이 들어간 것 · 바뀐 칸)
COMMENT ON TABLE hdp.srch_cnvrs_anls IS '검색 대화 분석 — 대화형 AI 질문 분석 저장, 같은 질문은 저장된 분석을 다시 씀 (AI 호출 없음 · 같은 분석). 90일 미사용 시 정리';
COMMENT ON COLUMN hdp.srch_cnvrs_anls.anls_ver_nm IS '분석 버전 명 — 분석 프롬프트 판 + 모델 (예: i1:claude-sonnet-5-5). 바뀌면 새로 분석';
COMMENT ON COLUMN hdp.srch_cnvrs_anls.anls_cn IS '분석 내용 — {is_data_query, corrected, intent, concepts[[대표어, 같은 뜻 말…]], conditions}';
COMMENT ON COLUMN hdp.srch_cnvrs_anls.use_nmtm IS '사용 횟수 — 저장된 분석을 쓴 횟수';

COMMENT ON TABLE hdp.srch_cnvrs_rslt IS '검색 대화 결과 — 대화형 AI 확정 결과 저장, 같은 검색 조건 + 자료 판 + 규칙 판이면 같은 데이터셋 (등급 AI 호출 없음). 90일 미사용 시 정리';
COMMENT ON COLUMN hdp.srch_cnvrs_rslt.srch_cnd_cn IS '검색 조건 내용 — 개념 대표어(가나다순) + 기간 조건 + 검색 대상 (예: 당뇨병|2020-|dataset)';
COMMENT ON COLUMN hdp.srch_cnvrs_rslt.trgt_list IS '대상 목록 — 등급을 매긴 후보 제공 코드(pvsn_cd), 최대 20';
COMMENT ON COLUMN hdp.srch_cnvrs_rslt.slctn_list IS '선정 목록 — 화면에 보이는 제공 코드 (점수 0.7 이상, 최대 5)';
COMMENT ON COLUMN hdp.srch_cnvrs_rslt.use_nmtm IS '사용 횟수 — 저장된 결과를 쓴 횟수';

COMMENT ON TABLE hdp.srch_cnvrs_log IS '검색 대화 로그 — 대화형 AI 단계별 검색 기록, 질문 1건 = 1행 (결과가 달라진 단계 추적). 90일 지나면 정리';
COMMENT ON COLUMN hdp.srch_cnvrs_log.log_sn IS '로그 일련번호 (자동 번호)';
COMMENT ON COLUMN hdp.srch_cnvrs_log.srch_cnd_cn IS '검색 조건 내용 (srch_cnvrs_rslt.srch_cnd_cn 과 같은 값)';
COMMENT ON COLUMN hdp.srch_cnvrs_log.srch_trgt_cd IS '검색 대상 코드 — dataset / paper / researcher';
COMMENT ON COLUMN hdp.srch_cnvrs_log.slctn_mnbd_cd IS '선정 주체 코드 — server(서버가 점수로 확정) / ai(답변 AI 가 고름, 등급 실패 시)';
COMMENT ON COLUMN hdp.srch_cnvrs_log.anls_stts_cd IS '분석 상태 코드 — cache(저장된 분석) / ai / fail:…';
COMMENT ON COLUMN hdp.srch_cnvrs_log.anls_cn IS '분석 내용 (srch_cnvrs_anls.anls_cn 과 같은 모양)';
COMMENT ON COLUMN hdp.srch_cnvrs_log.mnng_srch_cn IS '의미 검색 내용 — 의미 검색 후보 [[제공 코드, 유사도]]';
COMMENT ON COLUMN hdp.srch_cnvrs_log.intg_list IS '통합 목록 — 키워드 + 의미 검색을 합친 후보';
COMMENT ON COLUMN hdp.srch_cnvrs_log.grd_cn IS '등급 내용 — 후보별 관련성 점수 1.0 / 0.7 / 0.3 / 0';
COMMENT ON COLUMN hdp.srch_cnvrs_log.slctn_list IS '선정 목록 — 화면에 보인 제공 코드';
COMMENT ON COLUMN hdp.srch_cnvrs_log.ruse_yn IS '재사용 여부 — srch_cnvrs_rslt 에 저장된 결과를 썼는지';

COMMENT ON COLUMN hdp.com_ntc.ntc_ttl IS '공지 제목';
COMMENT ON COLUMN hdp.com_ntc.ntc_cn IS '공지 내용 — 글자 그대로(줄바꿈 유지), 4000자까지';

-- 업무 모델 설명에 든 표 이름
UPDATE hdp.ai_task_mdl SET expln_cn = replace(replace(expln_cn, 'srch_chat_intp', 'srch_cnvrs_anls'), 'srch_chat_rslt', 'srch_cnvrs_rslt')
 WHERE task_mdl_cd IN ('chat-interpret', 'chat-rerank');

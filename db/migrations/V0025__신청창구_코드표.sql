-- V0025 신청 창구 코드표 (2026-12-21)
--   근거: 의정원 「검색_데이터양식_정의서_2026-10-07_v2」 C-03 '데이터셋ID 접두어' — 접두어로 출처 · 구분 · 신청 창구가 정해짐
--         CD → 제공기관 직접 · DS- → 보건의료 빅데이터 통합 플랫폼 · K- → K-CURE 플랫폼 · N-N → 의료데이터 중심병원 창구
--   DB 에는 카탈로그의 창구 코드(mtdt_ctlg.cnter_cd → srch_doc.cnter_cd: 공공직접 · 보빅 · K-CURE · 의데중)만 있고 이름이 없어
--   화면 코드(Catalog.jsx CHANNEL_KO)에 이름을 직접 적어 쓰던 것을 코드표로 옮김 → API 가 이름을 내려 줌 (API-01 applyChannel · API-02 apply.channel)
--   이름은 C-03 글 그대로. 'Agent'(협력 병원)는 C-03 에 없어 넣지 않음
INSERT INTO hdp.com_cd_group (cd_group_cd, cd_group_nm, src_cn, expln_cn)
SELECT 'APPLY_CHANNEL', '신청 창구',
       '의정원 「검색_데이터양식_정의서_2026-10-07_v2」 C-03 데이터셋ID 접두어',
       '데이터셋을 신청하는 곳 — 카탈로그 창구 코드(cnter_cd)로 정해짐'
 WHERE NOT EXISTS (SELECT 1 FROM hdp.com_cd_group WHERE cd_group_cd = 'APPLY_CHANNEL');

INSERT INTO hdp.com_cd (cd_group_sn, cd, cd_nm, sort_seq)
SELECT g.cd_group_sn, v.cd, v.nm, v.s
  FROM hdp.com_cd_group g
 CROSS JOIN (VALUES ('공공직접', '제공기관 직접', 1),
                    ('보빅', '보건의료 빅데이터 통합 플랫폼', 2),
                    ('K-CURE', 'K-CURE 플랫폼', 3),
                    ('의데중', '의료데이터 중심병원 창구', 4)) v(cd, nm, s)
 WHERE g.cd_group_cd = 'APPLY_CHANNEL'
   AND NOT EXISTS (SELECT 1 FROM hdp.com_cd c WHERE c.cd_group_sn = g.cd_group_sn AND c.cd = v.cd);

# 검색 API v1 명세 (초안, 2026-11-24)

근거: 「261123_1차오픈_시스템구성_설명서_A4」 5쪽 'API 5종'. 구현: `portal/api_v1.py`
원칙: 화면은 이 5개만 부른다. 검색·점수·정렬·필터 건수·페이지 나누기는 API가 계산하고 화면에서 다시 하지 않는다. 형식 확정 후에는 항목 **추가만** 허용한다.

## 공통
| 항목 | 내용 |
|---|---|
| 방식 | 모두 `GET`, 응답은 JSON (UTF-8) |
| 오류 | HTTP 상태 코드 + `{"detail": "사용자에게 보여 줄 문장"}` — 422 입력 오류, 404 없음, 503 DB 점검 |
| 빈 값 | 값이 없으면 `null` 또는 빈 배열 `[]` (항목은 빠지지 않음). 화면은 값이 없는 줄을 숨긴다 |
| 로그인 | 필요 없음 (조회 비로그인 허용 여부는 의정원 결정 사항) |
| 이용 기록 | 검색(API-01, 검색어 있을 때)과 상세 조회(API-02)는 이용 기록에 남고, 상세 조회는 조회수를 1 올린다 |

## API-01 검색 — `GET /api/v1/datasets/search`
요청
| 이름 | 필수 | 설명 |
|---|---|---|
| q | 조건부 | 검색어 (100자 이내). 비어 있으면 아래 조건 중 하나 이상 필요 — 둘 다 없으면 422 (설명서 '빈 검색어는 오류 안내'). 전체 목록이 필요하면 category 에 모든 구분을 지정 |
| category | | 구분 (여러 개는 쉼표) |
| topic | | 주제 |
| org | | 기관명 (표준명) |
| channel | | 제공 창구 (K-CURE · 보빅 · 의데중 …) |
| apply_type | | 신청 방식 (링크연결 · 포털신청) |
| year_from · year_to | | 수집 기간과 겹치는 연도 |
| sort | | relevance(기본, 관련도) · recent(최신) · name(이름) · views(조회) · papers(활용 논문 — 설명서 4종에 더한 것) — 같으면 최신 → 가나다 |
| page · size | | 쪽 번호(1부터) · 쪽당 건수(기본 20, 최대 100) |

응답
| 항목 | 설명 |
|---|---|
| query · total · page · size · sort | 받은 조건과 전체 건수 |
| relaxed | 0건이라 넓혀 찾았을 때만 값: `step`(일부일치 · 끝말제거) · `used_query`(실제로 찾은 검색어) · `message`(화면 안내 문구). 넓히지 않았으면 `null` |
| items[] | 데이터셋 카드 (아래 '카드 항목') |
| facets | 필터별 건수 `category · topic · organization · channel · apply_type` — 각 `[{value, count}]`. 목록은 전체 카탈로그 기준으로 고정, 건수만 지금 조건 기준(0이어도 남김) |

카드 항목: `dataset_id · offering_id · offering_code · title · organization · catalog · channel · provider_type · category · description · keywords[] · themes[] · period{start_year, end_year, text} · updated · persons · records · apply_type · table_count · paper_count · view_count · same_data_count · score · matched_fields[]`

검색 규칙(설명서 4쪽): 모든 단어 포함 · 부분 일치 · 띄어쓰기 무시 · 4자리 숫자는 연도 · 기관 줄임말은 표준명으로 · 점수(데이터명 5 · 기관명 5 · 키워드 4 · 소개·항목정보 2 · 그 밖 1). 0건이면 하나라도 포함 → 끝말 떼고 하나라도. DB 함수 `srch.search_full` (검색 시험과 같은 함수)

## API-02 상세 — `GET /api/v1/datasets/{dataset_id}`
요청: `offering_id` (선택 — 같은 데이터를 여러 창구가 제공할 때 어느 창구 기준으로 볼지, 없으면 대표 창구)
요청: `version_id` (선택 — 이전 메타데이터 버전 보기, 신청 시점 기준 확인용)
응답: 카드 항목 전부 +
| 항목 | 설명 |
|---|---|
| kind | 데이터셋 종류 (단일 · 컬렉션 · 구성 …) |
| catalog | `{title, publisher}` |
| access | 이용 방법 `{apply_type, url, url_source, apply_channel, apply_guide, irb, cost, restriction, difficulty, guide_title}` — url: 신청하러 갈 기관 사이트. 데이터셋별 주소가 없으면 창구 기본 주소(url_source='창구 기본'), 둘 다 없으면 null |
| offerings[] | 같은 데이터를 제공하는 창구 목록 `{offering_id, offering_code, channel, provider_type, apply_type}` |
| structure | 구성 `{parent, children[], tables[{table_id, name, name_ko, level, row_count, element_count, elements[{element_id, seq, name, name_ko, description, data_type, sample_value, code_set_id, code_set, code_system, code_link_method, provided}]}]}` |
| metadata[] | HealthDCAT-KR 항목 `{class, label, items[{attribute_id, code, label, rdf, requirement, code_set_id, values[{seq, value, code, status, origin, missing_reason, scope, offering_code, evidence{file, location, raw, note, count}}]}]}` — status: 확보 · 시스템 부여 · 유추 가능 · 룰 정의 · 원본 필요 · 해당 없음 |
| papers | 이 데이터로 연구한 논문 `{total, reviewed(검수 완료), auto(자동 분류), items[10]}` |
| researchers[] | 이 데이터로 연구한 연구자 (논문 수 순) |
| related[] | 같은 기관의 다른 데이터 3건 |
| stats | `{view_count, apply_count}` |
| record | 등록 정보 `{issued, modified, status, conformsTo}` |
| fill_summary[] | 항목 채움 현황 `{status, count}` |
| version | `{version_id, seq, status, is_current, list[]}` — 메타데이터 버전 |
없으면 404

## API-03 주제 바로가기 — `GET /api/v1/topics`
응답: `total`, `groups[{key, label, items[{value, count, search}]}]` — `search`는 API-01에 그대로 넘길 조건 (예: `{"topic": "감염병"}`)
현재 groups: 구분(category) · 주제(topic 14개). **보건 범주(17) · 질환(KCD 대분류)은 기준 확정 후 같은 형식으로 추가** (HealthDCAT-KR 공백분석 3장)

## API-04 자동완성 — `GET /api/v1/search/suggest`
요청: `q` (50자 이내, 비면 빈 목록) · `limit` (기본 10, 최대 20)
응답: `items[{text, type, count, standard}]`, `elapsed_ms`
| 항목 | 설명 |
|---|---|
| type | 키워드 · 기관 · 데이터명 |
| count | 그 말이 들어간 데이터셋 수 |
| standard | 기관 줄임말·옛 이름이면 표준명 (예: 질병청 → 질병관리청), 아니면 null |
규칙: 후보는 카탈로그의 키워드·기관명(별칭 포함)·데이터명. 앞부분이 같은 것 → 가운데 포함 순, 같으면 많이 쓰인(데이터셋 수가 많은) 순 → 키워드 · 기관 · 데이터명 순. 띄어쓰기·기호 무시 (kcure = K-CURE). 후보 목록은 검색용 테이블이 바뀔 때만 다시 만든다. 목표 0.3초

## API-05 등록 규모 — `GET /api/v1/stats/summary`
응답
| 항목 | 설명 |
|---|---|
| datasets | 검색 대상 데이터셋 수 (검색용 테이블 줄 수 = 게시 건수) |
| by_provider_type | 제공유형별 `{결합, 공통}` |
| organizations | 기관 수 |
| papers | 공개 연결 논문 수 (판정 '확인', 반려·철회 제외 — 자동 분류 포함) |
| papers_reviewed | 그중 의정원 판정 또는 담당자 검수 완료 |
| datasets_unique | 실제 데이터 수 (여러 창구가 같은 데이터를 내면 1개) |
| researchers | 연구자 수 (활용 논문 저자) |
| as_of | 검색용 테이블 기준 시각 |

## 확인이 필요한 것
- 시작 화면 '등록 규모'의 논문 수는 papers_reviewed(검수 완료) 표시로 결정 (11/24)
- datasets: 설명서 355(결합 319 · 공통 36)와 달리 358 — 결합·공통이 아닌 3건 확인
- 조회 API 비로그인 허용 (의정원 결정)

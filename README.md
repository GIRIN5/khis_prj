# 보건의료데이터 중개포털 (hdp-proto)

메타데이터 기반 보건의료데이터 중개포털의 1차 오픈(2026. 12. 30.) 코드입니다.
1차 오픈 범위는 **데이터셋 검색 · 상세 · 대화형 AI 검색**이고, 2·3차 기능은 코드만 두고 꺼 두었습니다(화면에는 '준비 중').

기준 자료: 「261123_1차오픈_시스템구성_설명서_A4」 · 「261123_1차오픈_시스템구성도_A3」 · 「261123_HealthDCAT_KR_필수권장_공백분석_채움방안」

## 폴더 지도

| 폴더 | 무엇 | 1차 |
|---|---|---|
| `backend/` | API 서버 (FastAPI). 시작 파일 `backend/main.py` | ● |
| `batch/` | 운영 작업: 엑셀 적재 · 야간 갱신 · 논문 수집 | ● |
| `db/` | DB 변경 이력(`migrations/`) · 검색 함수 원본(`sql/`) | ● |
| `frontend/` | 화면 (React + Vite). `src/prototype/` 은 2·3차 화면 | ● |
| `deploy/` | 운영 서버 설정 (Nginx · gunicorn · systemd · 배포 스크립트) | ● |
| `docs/` | API 명세 · 운영 매뉴얼 · 개발환경 명세 · 보완 목록 · 정리 기록 | |
| `scripts/dev/` | 개발 PC 실행 파일 (.bat) | |
| `prototype/` | 2·3차 기능 코드 (꺼 둠): 연구설계 · 신청 · 코호트 · AI 문서 · 관리자 · 병원 Agent | |
| `data/` | 적재 기준·이력 · 기관 사전 · 논문 원자료 (git 제외) | |

## 이 기능은 이 파일

| 기능 | 화면 | API | 로직 |
|---|---|---|---|
| 데이터셋 검색 | `frontend/src/pages/Search.jsx` | `backend/api/v1.py` `/api/v1/datasets/search` | `backend/services/search.py` → DB 함수 `srch.search_full` (`db/sql/v03_search_full.sql`) |
| 상세 | `frontend/src/pages/DatasetDetail.jsx` | `backend/api/v1.py` `/api/v1/datasets/{id}` | `backend/services/metadata.py` `version_detail` |
| 주제 · 통계(시작 화면) | `frontend/src/pages/Home.jsx` | `/api/v1/topics` · `/api/v1/stats/summary` | `backend/api/v1.py` |
| 자동완성 | `frontend/src/components/Suggest.jsx` | `/api/v1/search/suggest` | `backend/api/v1.py` |
| 상세 부가 (내려받기 · 코드표 · 논문 더 보기 · 신청 클릭) | `DatasetDetail.jsx` | `backend/api/detail_extra.py` `/api/v2/...` | `metadata.py` · `papers.py` |
| 대화형 AI 검색 | `frontend/src/components/AiAssistant.jsx` | `backend/api/ask.py` `/api/v2/ask` | `search.py`(의미검색 포함) · `ai_gateway.py` |
| 논문 수 · 논문 목록 | 카드 · 상세 | v1 응답에 포함 | `backend/services/papers.py` |
| 기능 켜고 끄기 | `frontend/src/features.js` · `public/config.js` | 모든 요청 | `backend/core/ops.py` (`FEATURE_ROUTES`) · `.env` `FEATURES` |
| 엑셀 적재 | — | — | `batch/load_excel.py` |
| 야간 검색 문서 갱신 | — | — | `batch/nightly.py` → `metadata.refresh_search` |

## 개발 PC에서 실행

```powershell
cd C:\hdp-proto
scripts\dev\start_all.bat          # 점검 → API(8000) → 화면(5173) → 브라우저
scripts\dev\stop_all.bat           # 끄기
```
따로 켜기: `scripts\dev\run_portal.bat` (API) · `scripts\dev\run_frontend.bat` (화면)
처음 설치·새 PC: `docs/개발환경_구성_명세서.md` 5장

## 자주 쓰는 운영 명령 (hdp-proto 폴더에서)

```powershell
.\.venv\Scripts\python -m batch.load_excel 새엑셀.xlsx            # 엑셀 적재 미리 보기 → --apply 반영 → --undo 되돌리기
.\.venv\Scripts\python -m batch.embed_update                      # 적재 뒤 대화형 AI용 벡터 채우기
.\.venv\Scripts\python -m batch.org_dict_apply                    # 기관 사전 반영 미리 보기 → --apply
.\.venv\Scripts\python -m batch.search_check                      # 배포 전 검색 예시 확인 (서버가 켜져 있어야 함)
.\.venv\Scripts\python -m batch.nightly nightly-refresh           # 검색 문서 전체 갱신 + 검색 시험
.\.venv\Scripts\python -m batch.db_migrate status                 # DB 변경 이력 확인 (up: 적용)
```
논문 수집 순서는 `batch/papers/README.md`, 운영 서버 절차는 `docs/운영_매뉴얼.md`.

## 예전 코드

11/25 정리 전 상태는 git 태그 `before-cleanup` 에 있습니다. 무엇이 어디로 갔고 무엇을 지웠는지는 `docs/정리기록_261125.md`.

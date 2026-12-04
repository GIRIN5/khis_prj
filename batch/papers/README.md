# 논문 수집 (batch/papers)

데이터셋마다 "이 데이터로 나온 논문"을 찾아 연구정보(rsch)에 넣는 도구입니다. 화면의 논문 수 · 논문 목록 · 연구자가 여기서 나옵니다.
판정 질문은 하나: **이 논문이 이 데이터를 분석 자료로 썼는가.** 판정 '확인'이면 화면에 공개('자동 분류' 표시), 사람은 표본만 검수합니다.

## 순서 (hdp-proto 폴더에서 `.\.venv\Scripts\python -m ...`)

| 단계 | PubMed | KCI |
|---|---|---|
| 1. 원문 받기 → DB | `batch.papers.pubmed_fetch fetch` → `load` (pmd 스키마) | `batch.papers.kci_fetch fetch` → `load` (kci 스키마) |
| 2. 데이터셋별 후보 찾기 | `batch.papers.pubmed_match --set v2c` | `batch.papers.kci_match` |
| 3. 규칙 판정 | `batch.papers.pubmed_judge` | (4 뒤) `batch.papers.kci_judge --apply` |
| 4. AI 판정 ('검토'만) | `batch.papers.pubmed_ai_judge --all` (넣기 전에 — 결과를 넣을 때 씀) | (5에서) |
| 5. 연구정보에 넣기 | `batch.papers.pubmed_load_rsch` | `batch.papers.kci_load_rsch --apply` → `batch.papers.kci_ai_judge` → `--apply` |
| 6. 연구자 명단 | `batch.papers.researchers --apply` (둘 다 끝난 뒤) | |
| 7. 표본 검수 | `batch.papers.link_review` → `--import 파일.xlsx --apply` | |

각 도구는 미리 보기가 기본이고 `--apply` 로 DB에 씁니다. 자세한 옵션은 각 파일 맨 위 설명.

**PubMed 원본은 pmd 한 곳 (12/4).** 2단계(`pubmed_match`)가 찾은 논문 중 pmd 에 없는 것은 번호로 받아 pmd 에 먼저 넣고, 4단계는 제목 · 초록 · 저자를 pmd 에서 옮깁니다.
의정원 이관 · 수동 연결 등 다른 길로 들어온 논문은 `batch.papers.pubmed_fetch fill` 로 pmd 를 채운 뒤 6단계를 돌립니다.

## 파일

| 파일 | 하는 일 |
|---|---|
| `pubmed_client.py` | PubMed(NCBI E-utilities) 호출 공통 |
| `pubmed_fetch.py` | PubMed 원문 받기 · 적재 (국내 소속 · 사람 대상 · 최근 10년) |
| `pubmed_query_rules.py` | PubMed 검색식 규칙 (v2c) |
| `pubmed_query_v1.py` | 첫 검색식(v1) — `pubmed_match` 가 v1 유지분과 비교용으로 읽음 |
| `pubmed_match.py` | 데이터셋별 PubMed 후보 찾기 |
| `judge_rules.py` | '실제 사용' 판정 규칙 (r2) — PubMed · KCI 영문 공통 |
| `pubmed_judge.py` · `pubmed_ai_judge.py` | PubMed 규칙 판정 · AI 판정 |
| `pubmed_load_rsch.py` | PubMed 결과 → 연구정보(rsch) |
| `kci_fetch.py` | KCI 원문 받기 · 적재 (학술지 목록 `data/papers_raw/kci_med.csv`) |
| `kci_scope.py` · `kci_query_rules.py` | KCI 검색 범위 · 검색식 규칙 (k1) |
| `kci_match.py` · `kci_load_rsch.py` · `kci_judge.py` · `kci_ai_judge.py` | KCI 후보 찾기 · 넣기 · 규칙 판정 · AI 판정 |
| `researchers.py` | 연구자 명단 (의정원 R-10 동일인 · R-11 동명이인 규칙) |
| `link_review.py` | 논문 연결 표본 검수 |

원자료: `data/papers_raw/` (pubmed_raw · kci_raw · kci_med.csv) · 작업 결과 엑셀: `data/papers_work/`

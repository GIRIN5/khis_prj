# DB 표준화 도구 (V0011, 2026-12-07)

행정안전부 공공데이터 공통표준 8차(단어 · 용어 · 도메인)로 DB 이름 · 타입을 바꾸고, 코드의 SQL을 같이 바꾸는 데 쓴 도구.
운영 DB를 새로 만들 때나 대응표를 고쳐 다시 만들 때 재사용.

## 파일
| 파일 | 하는 일 |
|---|---|
| `spec.txt` · `org_words.txt` | 대응표 원본 — 테이블 · 컬럼별 한글 용어, 기관 단어 |
| `build.py` · `gen.py` · `export.py` | 용어 → 약어 · 도메인 · 타입 계산, 매핑표 엑셀 생성 (공통표준 CSV를 담은 `std.json` 필요) |
| `map_v0011.json` · `col_order.json` | 확정 대응표 (스키마 · 테이블 · 컬럼, 컬럼 순서) |
| `rw.py` | SQL 글 안의 이름을 새 이름으로 (쿼리 블록별 별칭 해석, 타입 바뀐 컬럼 변환, 결과 키 별칭 유지) |
| `gen_v0011.py` | 시험 DB 카탈로그 + 대응표 → `V0011__DB표준화_공통표준.sql` |
| `pyrw.py` | 파이썬 코드의 SQL 문자열 일괄 변환 |
| `manual_fix.py` | 자동 변환으로 안 되는 곳 손질 (동적 SET 절, 카탈로그 조회, 중첩 f-string 등) |
| `dbstd_final.py` | `backend/core/dbstd.py` 원본 (예전 컬럼명 → 표준명, 동적 SET 절용) |
| `seed.py` · `seed_fix.sql` | 시험 DB에 가짜 데이터 |
| `harness.py` | 백엔드 GET API 전부 호출 → 응답 모양 · SQL 오류 기록 (전후 비교) |
| `static_check.py` | 코드 안 SQL 문장을 EXPLAIN 으로 점검 (전후 비교) |
| `leftover.py` · `errsum.py` | 남은 예전 이름 찾기 · 오류 요약 |

## 순서 (다시 만들 때)
1. 사용자 PC: `python -m batch.db_migrate schema-dump` → `data/db/스키마_YYMMDD.sql`
2. 시험 PostgreSQL에 그 구조 복원 (`TEST_PG` 환경변수로 접속 정보)
3. `python gen_v0011.py <시험DB> V0011__....sql` → 시험 DB 복사본에 적용해 확인
4. 코드: 원본 복사본에 `python pyrw.py <폴더>` → `python manual_fix.py <폴더>`
5. 확인: `seed.py` → `harness.py`(전 · 후) · `static_check.py`(전 · 후) 비교

## 규칙 요약
- 이름: 공통표준 용어가 있으면 그 약어, 없으면 표준 단어 약어 조합. 기관 단어 25개 (`org_words.txt`)
- 스키마 cmm → com, meta → mtdt. 뷰는 `v_` + 표준 약어
- 제약 · 인덱스 · 시퀀스: `pk_테이블`, `fk_테이블_컬럼`, `uk_테이블_컬럼`, `ck_테이블_컬럼`, `ix_/ux_테이블_컬럼`, `sq_테이블_컬럼`
- 타입: 참거짓 → `char(1)` Y/N(+ CHECK), 날짜 → `char(8)` YYYYMMDD, 연도 → `char(4)`
- 코드: SQL은 표준 이름, 결과는 예전 이름 별칭 → 파이썬 · API 응답 키는 그대로. 타입 바뀐 컬럼은 읽을 때 예전 타입으로 되돌림
- 함수 · 프로시저 이름과 결과 칸 이름은 그대로 (본문만 새 이름)
- 제외: `kci` · `pmd`(원천 항목명), `v02_*`(V0012에서 삭제), `batch/oneoff`(지난 일회성 스크립트), `prototype/setup`(v0.2 설치 스크립트)

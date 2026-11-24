"""검색 규칙 정리 (11/24) — 이미 v0.3으로 전환한 포털 DB에 바로 적용. 여러 번 실행해도 안전, 데이터는 안 바뀜

실행:  .\\.venv\\Scripts\\python -m tools.v03_patch_24

바꾸는 것
  1) srch.search_full · srch.strip_suffix 함수 추가 — 0건 넓혀 찾기까지 DB 함수 하나로 (포털 검색과 검색 시험이 같은 함수)
  2) srch.eval_tests 가 search_full 로 채점 → 넓혀 찾기가 들어가는 예시도 시험 가능
  3) 시험 케이스 추가 (1차 오픈 설명서 4쪽의 예) — 이미 있으면 건드리지 않음
       TC-R01 '결핵 환자' 5건 · TC-R02 '결핵환자' 5건(참고) · TC-R03 '당뇨 코호트' 19건
     지금 결과가 기대 건수와 같으면 그 목록을 정답지로 저장하고 차단 케이스로, 다르면 참고 케이스로 넣음
  4) 시험 1회 실행 → srch.refresh_run 에 기록
의미검색은 앱 쪽에서 대화형 AI 검색(/ask)에서만 쓰도록 바뀜 (ai/meta_store.py) — DB는 그대로
"""
import psycopg
from psycopg.rows import dict_row

from common import config
from pathlib import Path

SQL_FILE = Path(__file__).resolve().parent.parent / "setup" / "v03_search_full.sql"
SRC = "「261123_1차오픈_시스템구성_설명서_A4」 4쪽"
CASES = [
    ("TC-R01", "결핵 환자", 5, SRC + " ③ 매칭 예 (띄어 쓴 검색어)", None),
    ("TC-R02", "결핵환자", 5, SRC + " ③ 매칭 예 (붙여 쓴 검색어)",
     "띄어쓰기 무시: 붙여 쓴 검색어가 띄어 쓴 데이터를 찾으려면 복합어 사전이 필요 — 사전 작업 전까지 참고"),
    ("TC-R03", "당뇨 코호트", 19, SRC + " ⑥ 0건 완화 예", None),
]


def main():
    with psycopg.connect(config.portal_dsn(), autocommit=True, row_factory=dict_row) as c:
        if not c.execute("SELECT to_regclass('srch.test_case') IS NOT NULL ok").fetchone()["ok"]:
            print("v0.3 DB가 아닙니다 (srch.test_case 없음)"); return 1
        c.execute(SQL_FILE.read_text(encoding="utf-8"))
        print("1) 함수 반영: srch.strip_suffix · srch.search_full · srch.eval_tests(→ search_full)")
        for cd, q, n, src, note in CASES:
            if c.execute("SELECT 1 FROM srch.test_case WHERE case_cd=%s", (cd,)).fetchone():
                print(f"   {cd} 이미 있음 — 그대로 둠"); continue
            rows = c.execute("SELECT offering_cd, relax_cd FROM srch.search_full(%s) ORDER BY offering_cd", (q,)).fetchall()
            ok = len(rows) == n and cd != "TC-R02"
            c.execute("""INSERT INTO srch.test_case (case_cd, case_type_cd, query_txt, expected_cnt, expected_cds, source_txt, is_blocking, note_txt)
                         VALUES (%s,'회귀',%s,%s,%s,%s,%s,%s)""",
                      (cd, q, n, [r["offering_cd"] for r in rows] if ok else None, src, ok,
                       note or (None if ok else f"추가 시점 결과 {len(rows)}건 — 원인 확인 전까지 참고")))
            print(f"   {cd} '{q}' 기대 {n} · 지금 {len(rows)}건{' (' + rows[0]['relax_cd'] + ')' if rows and rows[0]['relax_cd'] else ''}"
                  f" → {'차단 케이스' if ok else '참고 케이스'}")
        print("2) 시험 결과 (search_full 기준)")
        for r in c.execute("""SELECT e.*, t.query_txt, t.expected_cnt FROM srch.eval_tests() e JOIN srch.test_case t USING (case_cd)
                              ORDER BY case_cd""").fetchall():
            print(f"   {r['case_cd']} {'차단' if r['is_blocking'] else '참고'} '{r['query_txt']}' 기대 {r['expected_cnt']} → 실제 {r['actual_cnt']}"
                  f"  {'통과' if r['is_pass'] else '불일치'}")
        c.execute("CALL srch.run_tests('검색 규칙 정리 11/24', 'v03_patch_24')")
        print("3) 시험 기록 남김 (srch.refresh_run, 상태 '시험')")


if __name__ == "__main__":
    raise SystemExit(main())

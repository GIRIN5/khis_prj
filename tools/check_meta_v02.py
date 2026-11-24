"""DB 설계 v0.2 점검 (서버 없이 DB만). 아무것도 바꾸지 않음 — 시연용 변경은 모두 되돌림(ROLLBACK).

실행: .\\.venv\\Scripts\\python -m tools.check_meta_v02
  1) 건수: 제공 355 · 데이터셋(묶음 제외) · 묶음 · 공개 논문
  2) 검색 시험: 정답지(의정원 E 시트) 대로 나오는지
  3) 안전 갱신 시연: 관리자가 실수로 7-13을 '보류'로 바꾸고 승인 → 시험 실패 → 반영 안 됨(화면은 이전 그대로) → 되돌림
"""
import sys

import psycopg
from psycopg.rows import dict_row

from ai import meta_store as M
from common import config


def main():
    conn = psycopg.connect(config.portal_dsn(), row_factory=dict_row)
    ok = True
    c = conn.execute("""SELECT (SELECT count(*) FROM meta.offering) offerings,
                               (SELECT count(*) FROM meta.dataset d WHERE NOT EXISTS (SELECT 1 FROM meta.dataset x WHERE x.parent_dataset_id=d.dataset_id)
                                  AND EXISTS (SELECT 1 FROM meta.offering o WHERE o.dataset_id=d.dataset_id)) leaf_with_offering,
                               (SELECT count(*) FROM meta.dataset d WHERE EXISTS (SELECT 1 FROM meta.dataset x WHERE x.parent_dataset_id=d.dataset_id)) groups,
                               (SELECT count(*) FROM srch.search_doc) docs,
                               (SELECT count(DISTINCT pub_id) FROM rsch.dataset_publication WHERE verdict_cd='확인' AND approval_cd='승인') papers""").fetchone()
    print(f"[1] 제공 {c['offerings']} · 제공 있는 데이터셋(묶음 아님) {c['leaf_with_offering']} · 묶음 {c['groups']} · 검색 문서 {c['docs']} · 공개 논문 {c['papers']}")
    print("    ※ 묶음에는 K-CURE 공공 라이브러리 k-1·k-9·k-10(보고서의 구성 DB를 하위로 둠)이 포함 — 355 리스트 기준 316 = 313 + 3")
    if c["docs"] != c["offerings"]:
        print("    ! 검색 문서 수가 제공 수와 다름 — 관리자 '전체 갱신' 필요")
        ok = False
    print("[2] 검색 시험 (지금 검색 문서 기준)")
    for t in conn.execute("SELECT e.*, c.query_txt, c.expected_cnt FROM srch.eval_tests() e JOIN srch.test_case c USING (case_cd)").fetchall():
        print(f"    {t['case_cd']} '{t['query_txt']}' 기대 {t['expected_cnt']} · 실제 {t['actual_cnt']} → {'통과' if t['is_pass'] else '실패'}"
              f" ({'차단' if t['is_blocking'] else '참고'})")
        ok &= t["is_pass"] or not t["is_blocking"]
    print("[3] 안전 갱신 시연 (끝나면 되돌림)")
    before = conn.execute("SELECT count(*) n FROM srch.search_lv1('결핵')").fetchone()["n"]
    conn.execute("UPDATE meta.offering SET status_cd='보류' WHERE offering_cd='7-13'")
    did = conn.execute("SELECT dataset_id FROM meta.offering WHERE offering_cd='7-13'").fetchone()["dataset_id"]
    run = M.refresh_search(conn, [did], "점검 스크립트 시연")
    after = conn.execute("SELECT count(*) n FROM srch.search_lv1('결핵')").fetchone()["n"]
    print(f"    7-13 보류 → 갱신 결과 '{run['status_cd']}' (실패 {run['fail_cases']}) · '결핵' 검색 {before}건 → {after}건 (보류면 그대로여야 함)")
    ok &= run["status_cd"] == "보류" and before == after
    conn.rollback()
    print("    되돌림 완료")
    print("결과:", "정상" if ok else "확인 필요")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

"""논문 공개 기준 변경 (11/19) — 이미 v0.3으로 전환한 포털 DB에 바로 적용. 여러 번 실행해도 안전, 데이터는 안 바뀜

실행:  .\\.venv\\Scripts\\python -m tools.v03_patch_19

바꾸는 것 ("이 데이터로 나온 연구" 화면에 어떤 연결을 보여줄지)
  전: 판정 '확인' + 담당자 '승인' 만 공개
  후: 판정 '확인' 이면 공개 (담당자가 '반려'한 것만 숨김)
      담당자가 승인한 것 → 화면에 '검수 완료', 나머지 → '자동 분류' 로 표시
  1) rsch.v_public_document 뷰 조건, 공개용 색인(ix_dd_public) 조건, 승인 칸 설명
  2) 검색 문서의 '연구 논문 수'(paper_cnt) 다시 셈 → srch.refresh_search_safe
새로 설치할 때는 setup/v03_ddl.sql 에 이미 들어 있음. 되돌리려면 뷰 조건을 다시 approval_cd = '승인' 으로
"""
import psycopg

from common import config

WHO = "공개 기준 변경"
SQL = [
    """CREATE OR REPLACE VIEW rsch.v_public_document AS
       SELECT dd.dataset_id, dd.link_level_cd, dd.offering_id, d.*
       FROM rsch.dataset_document dd JOIN rsch.document d USING (document_id)
       WHERE dd.verdict_cd = '확인' AND coalesce(dd.approval_cd, '') <> '반려' AND NOT d.is_retracted""",
    """COMMENT ON VIEW rsch.v_public_document IS '공개 문서 (확인 + 반려 아님 + 철회 아님) — 데이터셋 상세 "이 데이터로 나온 연구". 사람 승인은 화면에 ''검수 완료''로 표시, 나머지는 ''자동 분류'' (11/19)'""",
    "DROP INDEX IF EXISTS rsch.ix_dd_public",
    "CREATE INDEX ix_dd_public ON rsch.dataset_document (dataset_id) WHERE verdict_cd = '확인'",
    """COMMENT ON TABLE rsch.dataset_document IS '데이터셋 × 문서 연결·판정 — 공개 조건: 판정 확인(담당자가 반려한 것 제외). 담당자 승인은 화면에 ''검수 완료''로 표시, 나머지는 ''자동 분류''. 판정 주체(규칙→AI→사람)와 근거 문장, 연결 수준을 함께 남김 (v0.2 dataset_publication 대체). 데이터를 분석에 쓴 연구만 연결 — 데이터 소개·설계 논문(cohort profile 등)은 제외 (11/17 결정, 공개 기준 11/19)'""",
    """COMMENT ON COLUMN rsch.dataset_document.approval_cd IS '담당자 검수: 승인(화면 ''검수 완료'') / 반려(화면에서 숨김) / NULL(자동 분류 그대로 공개) — 사람만 (11/19)'""",
]
CNT = """SELECT d.source_cd, count(*) FILTER (WHERE dd.approval_cd = '승인') checked,
                count(*) FILTER (WHERE dd.approval_cd IS NULL) auto, count(*) FILTER (WHERE dd.approval_cd = '반려') rejected
         FROM rsch.dataset_document dd JOIN rsch.document d USING (document_id)
         WHERE dd.verdict_cd = '확인' AND NOT d.is_retracted GROUP BY 1 ORDER BY 1"""


def main():
    with psycopg.connect(config.portal_dsn(), autocommit=True) as c:
        if not c.execute("SELECT to_regclass('rsch.dataset_document') IS NOT NULL").fetchone()[0]:
            print("v0.3 DB가 아닙니다 (rsch.dataset_document 없음)"); return 1
        before = c.execute("SELECT count(*) FROM rsch.v_public_document").fetchone()[0]
        for s in SQL:
            c.execute(s)
        after = c.execute("SELECT count(*) FROM rsch.v_public_document").fetchone()[0]
        print(f"■ 공개 연결: {before:,} → {after:,}")
        for src, chk, auto, rej in c.execute(CNT).fetchall():
            print(f"  {src:7} 검수 완료 {chk:,} · 자동 분류 {auto:,} · 반려(숨김) {rej:,}")
        print("■ 검색 문서의 연구 논문 수 다시 세는 중 …")
        c.execute("CALL srch.refresh_search_safe(NULL::bigint[], %s, %s, %s)", ("논문 공개 기준 변경 (확인이면 공개)", WHO, False))
        print("  완료. 포털 백엔드를 한 번 껐다 켜면(run_portal) 화면에 반영됩니다")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

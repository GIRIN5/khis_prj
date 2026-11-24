"""글쓰기 업무 AI의 추론(생각) 끄기 — 11/18 실측(tools/probe_speed) 근거. 여러 번 실행해도 안전.

실행:  .\\.venv\\Scripts\\python -m tools.ai_thinking_off          적용
       .\\.venv\\Scripts\\python -m tools.ai_thinking_off --undo   되돌리기 (추론 다시 켬)

실측 (Nemotron 3.5 Super, 같은 질문)
  연구 설계(JSON)  17.1초 → 5.0초 (JSON 정상) · 출력 2,875 → 780토큰 (생각 7,517자 → 0)
  문서 섹션(글)    12.0초 → 1.7초
  ※ 연구 설계는 답변 한도가 2,500토큰이라, 추론을 켠 상태에서는 생각에 한도를 써 버려 답이 잘리거나 예비 모델로 넘어갈 수 있었음

대상: 연구 설계 · 문서 작성 · 조건 해석 · 대화형 검색 · 검색어 변환
제외: 논문 검수 AI(paper-review) — 판정 정확도가 우선인 일괄 작업이고, 11/17 시범 판정이 추론을 켠 상태 기준이라 그대로 둠
변경 내용은 업무 모델 설정(params_json "thinking": false)이며 공통 변경 이력(cmm.audit_log)에 남음
"""
import sys

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from common import config

TARGETS = ["research-design", "doc-writer", "cohort-parse", "ai-search", "query-assist"]
REASON = "글쓰기 업무 추론 끄기 + 연결당 대기 45초 (11/18 실측: 연구 설계 17→5초, 문서 섹션 12→1.7초)"


def main():
    undo = "--undo" in sys.argv[1:]
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=False) as c:
        for m in TARGETS:
            r = c.execute("SELECT params_json p FROM ai.model WHERE model_cd=%s", (m,)).fetchone()
            if not r:
                print(f"  - {m}: 없음"); continue
            old = dict(r["p"] or {})
            # 화면에서 기다리는 업무라 연결 1개당 최대 45초 (기본 120초 × 예비 3개 = 최악 6분 → 3분)
            new = {k: v for k, v in old.items() if k not in ("thinking", "timeout_s")} if undo else {**old, "thinking": False, "timeout_s": 45}
            if new == old:
                print(f"  = {m}: 이미 {'켜짐' if undo else '꺼짐'}"); continue
            c.execute("UPDATE ai.model SET params_json=%s, updated_at=now() WHERE model_cd=%s", (Jsonb(new), m))
            c.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_val, after_val, reason_txt, changed_by)
                         VALUES ('ai.model', 0, %s, '수정', %s, %s, %s, '관리자')""",
                      (m, Jsonb({"column": "params", "value": str(old)}), Jsonb({"column": "params", "value": str(new)}),
                       ("되돌림: " if undo else "") + REASON))
            print(f"  + {m}: {old} → {new}")
        c.commit()
    print("완료. 백엔드는 다음 호출부터 바로 적용됩니다 (재시작 필요 없음).")


if __name__ == "__main__":
    main()

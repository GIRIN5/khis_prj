"""'AI 초안'이 왜 아직 느린지 나눠서 재기 (11/18). DB는 읽기만 (실측 호출 1건만 AI 호출 기록에 남음)

실행:  .\\.venv\\Scripts\\python -m tools.diag_ai_speed      결과를 그대로 붙여 주세요
"""
import time

import psycopg
from psycopg.rows import dict_row

from ai import design as D
from ai.criteria import concept_map
from ai.gateway import generate
from common import config


def main():
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True) as c:
        print("■ 최근 AI 호출 10건 (화면에서 누른 것 포함)")
        for r in c.execute("""SELECT to_char(called_at,'HH24:MI:SS') t, model_cd, endpoint_cd, latency_ms, tokens_out, output_chars, is_ok,
                                     fallback_rank, left(coalesce(error_txt,''),60) err FROM ai.call_log ORDER BY call_id DESC LIMIT 10"""):
            print(f"  {r['t']} {r['model_cd']:<16} {r['endpoint_cd']:<30} {r['latency_ms'] / 1000:6.1f}초 출력{r['tokens_out'] or '-':>6}토큰 "
                  f"{r['output_chars'] or 0:>5}자 {'성공' if r['is_ok'] else '실패'} 예비{r['fallback_rank']} {r['err']}")
        m = c.execute("SELECT params_json, chain FROM ai.model WHERE model_cd='research-design'").fetchone()
        print(f"\n■ 연구 설계 모델 설정: {m['params_json']} · 연결 순서 {m['chain']}")

        print("\n■ 단계별 시간 (AI 초안 버튼 1번과 같은 순서)")
        t = time.time(); cmap = concept_map(c); a = time.time() - t
        print(f"  ① 개념 목록 읽기        {a:6.2f}초 ({len(cmap)}개)")
        intent = "제2형 당뇨병 환자에서 메트포르민 복용군과 비복용군의 심근경색 발생 위험 비교"
        t = time.time(); prompt = D.design_prompt(intent, cmap); b = time.time() - t
        print(f"  ② 질문 만들기          {b:6.2f}초 (질문 {len(D.DESIGN_SYSTEM) + len(prompt):,}자)")
        t = time.time()
        try:
            raw, meta = generate(c, "research-design", D.DESIGN_SYSTEM, prompt, want_json=True, ref_type="diag")
            g = time.time() - t
            print(f"  ③ AI 호출             {g:6.2f}초 · {meta['endpoint_id']} · 예비 {meta['fallback']} · 시도 {meta['attempts']}")
        except Exception as e:  # noqa: BLE001
            print(f"  ③ AI 호출 실패 {time.time() - t:.1f}초: {e}"); return
        t = time.time(); design, w = D.validate_design(raw, cmap); v = time.time() - t
        print(f"  ④ 검증                {v:6.2f}초")
        t = time.time(); D.applicability(c, design, cmap); ap = time.time() - t
        print(f"  ⑤ 병원별 적용 가능성     {ap:6.2f}초 (설계 화면이 열릴 때 따로 부름)")
        print(f"\n  합계 약 {a + b + g + v + ap:.1f}초")


if __name__ == "__main__":
    main()

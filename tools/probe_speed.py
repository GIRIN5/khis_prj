"""AI 응답 속도 실측 — 연구 설계·문서 작성처럼 '글을 쓰는' 업무가 왜 느린지, 무엇을 바꾸면 빨라지는지 (11/18)

실행 (hdp-proto 폴더에서):  .\\.venv\\Scripts\\python -m tools.probe_speed
결과 표를 그대로 복사해서 붙여 주세요. 5~10분 걸림. 포털 DB(개념 목록)를 읽기만 하고 아무것도 바꾸지 않음.

재는 것 (같은 질문, 모델 × 설정)
  - 기본          : 지금 포털과 같은 호출
  - 추론 끄기 A    : chat_template_kwargs.enable_thinking=false  (요청 본문 설정)
  - 추론 끄기 B    : 시스템 지시 맨 앞에 '/no_think'
  - 추론 끄기 C    : 시스템 지시 맨 앞에 'detailed thinking off'
  - 스트리밍       : 첫 글자가 화면에 나오기까지 걸리는 시간(체감 속도)
칸: 전체 초 · 첫 글자 초 · 출력 토큰 · 보이는 글자 수 · '생각'에 쓴 비율(추정) · JSON 정상 여부
"""
import json
import re
import time

import httpx
import psycopg
from psycopg.rows import dict_row

from ai import design as D
from ai.criteria import concept_map
from common import config

NV = "https://integrate.api.nvidia.com/v1"
MODELS = ["nvidia/nemotron-3.5-super-vl-120b-a12b", "nvidia/nemotron-3.5-lightning-30b-a3b"]
SETTINGS = [
    ("기본", {}, ""),
    ("추론 끄기 A", {"chat_template_kwargs": {"enable_thinking": False}}, ""),
    ("추론 끄기 B", {}, "/no_think"),
    ("추론 끄기 C", {}, "detailed thinking off"),
]
DOC_SYS = "당신은 보건의료 연구계획서 작성 보조자입니다. 주어진 자료만 근거로 한국어 개조식 문단을 씁니다. 수치를 지어내지 마세요."
DOC_USER = ("섹션: 연구 배경 및 필요성 (400~600자)\n과제명: 제2형 당뇨병 환자에서 메트포르민 복용 여부에 따른 심근경색 발생 위험\n"
            "활용 데이터: 3개 상급종합병원 OMOP CDM (2015~2024, 대상자 약 12만 명)\n선행연구: [1] 메트포르민의 심혈관 보호 효과 메타분석 (2023)")


def call(model, system, user, extra, prefix, want_json, stream):
    body = {"model": model, "temperature": 0.2, "max_tokens": 4000, "stream": stream,
            "messages": [{"role": "system", "content": (prefix + "\n" if prefix else "") + system},
                         {"role": "user", "content": user}], **extra}
    if stream:
        body["stream_options"] = {"include_usage": True}
    h = {"Authorization": f"Bearer {config.NVIDIA_API_KEY}"}
    t0 = time.time(); first = None; text = ""; think = ""; usage = {}
    if not stream:
        r = httpx.post(f"{NV}/chat/completions", headers=h, json=body, timeout=240)
        if r.status_code >= 400:
            return {"err": f"{r.status_code} {r.text[:80]}"}
        j = r.json(); m = j["choices"][0]["message"]
        text, think, usage = m.get("content") or "", m.get("reasoning_content") or m.get("reasoning") or "", j.get("usage") or {}
    else:
        with httpx.stream("POST", f"{NV}/chat/completions", headers=h, json=body, timeout=240) as r:
            if r.status_code >= 400:
                return {"err": f"{r.status_code} {r.read()[:80]!r}"}
            for line in r.iter_lines():
                if not line.startswith("data: ") or line.endswith("[DONE]"):
                    continue
                j = json.loads(line[6:])
                usage = j.get("usage") or usage
                for c in j.get("choices") or []:
                    d = c.get("delta") or {}
                    if d.get("content"):
                        first = first or time.time()
                        text += d["content"]
                    think += d.get("reasoning_content") or d.get("reasoning") or ""
    sec = time.time() - t0
    ok = None
    if want_json:
        try:
            json.loads(re.sub(r"^```(json)?|```$", "", text.strip(), flags=re.M).strip()); ok = "정상"
        except Exception:  # noqa: BLE001
            ok = "깨짐"
    tout = usage.get("completion_tokens")
    return {"sec": sec, "first": (first - t0) if first else None, "tout": tout, "chars": len(text),
            "think": len(think), "json": ok}


def main():
    if not config.NVIDIA_API_KEY:
        print("NVIDIA_API_KEY 가 .env 에 없습니다"); return
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        cmap = concept_map(c)
    tasks = [("연구 설계(JSON)", D.DESIGN_SYSTEM, D.design_prompt("제2형 당뇨병 환자에서 메트포르민 복용군과 비복용군의 심근경색 발생 위험 비교", cmap), True),
             ("문서 섹션(글)", DOC_SYS, DOC_USER, False)]
    print(f"{'업무':<12} {'모델':<10} {'설정':<10} {'전체초':>6} {'첫글자':>6} {'출력토큰':>8} {'글자':>6} {'생각글자':>8} JSON")
    for tname, sys_, user, wj in tasks:
        for m in MODELS:
            short = "super" if "super" in m else "lightning"
            for sname, extra, prefix in SETTINGS:
                r = call(m, sys_, user, extra, prefix, wj, stream=False)
                if "err" in r:
                    print(f"{tname:<12} {short:<10} {sname:<10} 오류 {r['err']}"); continue
                print(f"{tname:<12} {short:<10} {sname:<10} {r['sec']:6.1f} {'-':>6} {r['tout'] or '-':>8} {r['chars']:6} {r['think']:8} {r['json'] or ''}", flush=True)
            r = call(m, sys_, user, {}, "", wj, stream=True)
            if "err" not in r:
                print(f"{tname:<12} {short:<10} {'스트리밍':<10} {r['sec']:6.1f} {r['first'] or 0:6.1f} {r['tout'] or '-':>8} {r['chars']:6} {r['think']:8} {r['json'] or ''}", flush=True)
            else:
                print(f"{tname:<12} {short:<10} 스트리밍   오류 {r['err']}")
    print("\n읽는 법: '생각글자'가 크고 '추론 끄기'에서 전체초가 크게 줄면 → 추론을 끄는 설정을 업무 모델에 넣음 (JSON 정상인지 함께 확인)")


if __name__ == "__main__":
    main()

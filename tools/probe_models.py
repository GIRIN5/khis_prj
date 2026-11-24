"""NVIDIA NIM / Gemini 모델 실측 (한국어 품질·JSON 준수·속도·임베딩 검색 정확도).
실행: .\.venv\Scripts\python -m tools.probe_models      (결과를 그대로 복사해서 붙여주세요)
"""
import json, math, os, re, time
import httpx
from common import config  # noqa: F401  (.env 로드)

NV = "https://integrate.api.nvidia.com/v1"
NK = os.environ.get("NVIDIA_API_KEY", "")
GK = os.environ.get("GEMINI_API_KEY", "") or os.environ.get("LLM_API_KEY", "")
H = {"Authorization": f"Bearer {NK}"}

CHAT = ["nvidia/nemotron-3.5-super-vl-120b-a12b", "nvidia/nemotron-3.5-lightning-30b-a3b",
        "nvidia/nemotron-3-super-120b-a12b", "nvidia/nemotron-3-ultra-550b-a55b", "openai/gpt-oss-20b"]
EXTRA_PAT = r"qwen|deepseek|kimi|llama-3\.3|llama-4|mistral-large|mistral-medium|gemma-4|glm|exaone|gpt-oss-120b|minimax"
EMB = ["nvidia/nemotron-3.5-embed-1b", "nvidia/nemotron-3-embed-1b", "nvidia/llama-3.2-nv-embedqa-1b-v1", "nvidia/llama-nemotron-embed-vl-1b-v2",
       "nvidia/nv-embedqa-mistral-7b-v2", "snowflake/arctic-embed-l", "nvidia/embed-qa-4"]

SYS = ("당신은 의료 빅데이터 연구 설계 보조자입니다. 반드시 JSON 하나만 출력하세요. 설명 문장 금지. "
       '스키마: {"title": str, "exposure_group": str, "comparison_group": str, "outcome": str, '
       '"inclusion": [str], "exclusion": [str], "rationale": str}  (모든 값은 한국어)')
USER = "제2형 당뇨병 환자에서 메트포르민 복용군과 비복용군의 심근경색 발생 위험을 비교하는 후향적 코호트 연구를 설계해줘. 50세 이상, 기존 심근경색 환자는 제외."


def chat_nv(model):
    body = {"model": model, "messages": [{"role": "system", "content": SYS}, {"role": "user", "content": USER}],
            "max_tokens": 2000, "temperature": 0.2}
    r = httpx.post(f"{NV}/chat/completions", headers=H, json=body, timeout=180)
    if r.status_code >= 400:
        raise RuntimeError(f"{r.status_code} {r.text[:150]}")
    m = r.json()["choices"][0]["message"]
    return m.get("content") or "", r.json().get("usage", {})


def chat_gemini(model):
    r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                   params={"key": GK}, timeout=180,
                   json={"systemInstruction": {"parts": [{"text": SYS}]},
                         "contents": [{"role": "user", "parts": [{"text": USER}]}],
                         "generationConfig": {"responseMimeType": "application/json"}})
    if r.status_code >= 400:
        raise RuntimeError(f"{r.status_code} {r.text[:150]}")
    return "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"]), {}


def judge(text):
    t = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        j = json.loads(t)
    except Exception:
        m = re.search(r"\{.*\}", t, re.S)
        try:
            j = json.loads(m.group(0)) if m else None
        except Exception:
            j = None
    keys = {"title", "exposure_group", "comparison_group", "outcome", "inclusion", "exclusion", "rationale"}
    s = json.dumps(j, ensure_ascii=False) if j else t
    hangul = len(re.findall(r"[가-힣]", s)) / max(1, len(re.findall(r"[A-Za-z가-힣]", s)))
    excl_ok = bool(j) and any("심근경색" in x for x in (j.get("exclusion") or []))
    return {"json": bool(j), "keys": (len(keys & set(j)) if j else 0), "hangul": round(hangul, 2),
            "excl_mi": excl_ok, "think_leak": "<think>" in text, "sample": (j or {}).get("title") if j else t[:80]}


def run_chat(label, fn, model):
    t0 = time.time()
    try:
        text, usage = fn(model)
        ms = int((time.time() - t0) * 1000)
        print(f"  {label:<48} {ms:>6}ms  {judge(text)}  out_tok={usage.get('completion_tokens')}")
    except Exception as e:  # noqa: BLE001
        print(f"  {label:<48} FAIL {str(e)[:160]}")


QUERY = "제2형 당뇨병 환자의 메트포르민 복용과 심근경색 위험"
DOCS = [  # (relevant?, text)
    (1, "Metformin use and risk of myocardial infarction in patients with type 2 diabetes: a retrospective cohort study."),
    (1, "제2형 당뇨병 환자에서 메트포르민 복용군과 비복용군의 심혈관 사건 발생 비교 연구 계획"),
    (1, "Cardiovascular outcomes of biguanide therapy among diabetic adults: population-based analysis"),
    (0, "Asthma exacerbations in children exposed to air pollution: a time-series analysis."),
    (0, "만성 폐쇄성 폐질환 환자의 천식 동반 여부에 따른 입원 위험 비교"),
    (0, "Deep learning for chest X-ray triage in emergency departments."),
    (0, "고혈압 환자의 염분 섭취와 혈압 변화에 대한 영양 교육 효과"),
]


def emb_nv(model, texts, kind):
    body = {"model": model, "input": texts, "input_type": kind, "encoding_format": "float", "truncate": "END"}
    r = httpx.post(f"{NV}/embeddings", headers=H, json=body, timeout=120)
    if r.status_code >= 400:
        raise RuntimeError(f"{r.status_code} {r.text[:150]}")
    return [d["embedding"] for d in r.json()["data"]]


def emb_gemini(model, texts, kind):
    out = []
    for t in texts:
        r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:embedContent",
                       params={"key": GK}, timeout=60,
                       json={"content": {"parts": [{"text": t}]},
                             "taskType": "RETRIEVAL_QUERY" if kind == "query" else "RETRIEVAL_DOCUMENT"})
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code} {r.text[:150]}")
        out.append(r.json()["embedding"]["values"])
    return out


def cos(a, b):
    return sum(x * y for x, y in zip(a, b)) / ((math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))) or 1)


def run_emb(label, fn, model):
    t0 = time.time()
    try:
        q = fn(model, [QUERY], "query")[0]
        ds = fn(model, [d for _, d in DOCS], "passage")
        sc = [cos(q, d) for d in ds]
        rank = sorted(range(len(DOCS)), key=lambda i: -sc[i])
        top3 = sum(DOCS[i][0] for i in rank[:3])
        gap = min(sc[i] for i in range(len(DOCS)) if DOCS[i][0]) - max(sc[i] for i in range(len(DOCS)) if not DOCS[i][0])
        print(f"  {label:<48} {int((time.time()-t0)*1000):>6}ms  dim={len(q)}  top3관련={top3}/3  "
              f"분리여유={gap:+.3f}  순위={[('O' if DOCS[i][0] else 'x') for i in rank]}")
    except Exception as e:  # noqa: BLE001
        print(f"  {label:<48} FAIL {str(e)[:160]}")


def check_configured(ids):
    """setup_ai.py 에 넣어 둔 연결(모델 ID)이 실제 NVIDIA 목록에 있는지 - 없으면 관리자 > AI 모델 관리에서 모델명 수정"""
    from setup.setup_ai import ENDPOINTS
    print("\n[포털에 설정된 연결 점검]")
    for e in ENDPOINTS:
        code, prov, model, kind = e[0], e[1], e[2], e[3]
        if prov != "nvidia":
            continue
        print(f"  {code:<32} {model:<46} {'있음' if model in ids else '목록에 없음 → ID 확인 필요'}")
        if kind == "rerank":
            try:
                r = httpx.post(e[7] or "", headers=H, timeout=60, json={"model": model, "query": {"text": QUERY},
                               "passages": [{"text": d} for _, d in DOCS]})
                print(f"    rerank 호출 {r.status_code} {r.text[:120]}")
            except Exception as x:  # noqa: BLE001
                print(f"    rerank 호출 실패 {str(x)[:120]}")


def main():
    ids = sorted(m["id"] for m in httpx.get(f"{NV}/models", headers=H, timeout=30).json()["data"])
    print(f"[NVIDIA 전체 모델 {len(ids)}개]\n  " + "\n  ".join(ids))
    check_configured(ids)
    extra = [i for i in ids if re.search(EXTRA_PAT, i, re.I) and i not in CHAT and "embed" not in i]
    print("\n[생성 모델 시험] (json=JSON 파싱, keys=7개 중, hangul=한글 비율, excl_mi=제외조건 반영)")
    for m in CHAT + extra[:6]:
        if m in ids:
            run_chat("NV " + m, chat_nv, m)
            time.sleep(2)
    if GK:
        for gm in ("gemini-3.8-flash", "gemini-3.5-flash-lite"):
            run_chat("GEMINI " + gm, chat_gemini, gm)
    print("\n[임베딩 시험] (한글 질의 → 영문/한글 문서 7건, 관련 3건이 위에 오면 정상)")
    for m in EMB:
        if m in ids:
            run_emb("NV " + m, emb_nv, m)
    if GK:
        run_emb("GEMINI gemini-embedding-001", emb_gemini, "gemini-embedding-001")


if __name__ == "__main__":
    main()

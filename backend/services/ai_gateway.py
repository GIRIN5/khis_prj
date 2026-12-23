"""AI 게이트웨이 - 프로그램의 모든 AI 호출은 이 모듈 하나만 거친다.

구조 (SFR-006 AI 모델 관리와 같은 구조)
  * 업무 모델 (ai.model)   : '연구설계 생성', '신청 문서 작성', '검색 임베딩' 처럼 업무 단위의 AI.
                                 버전·상태·적용 영역을 관리하고, 어떤 연결을 어떤 순서로 쓸지(chain)를 가진다.
  * 연결 (ai.endpoint)        : 실제로 호출하는 외부/내부 모델. NVIDIA NIM, Gemini, (향후) 사내 GPU의 OpenAI 호환 서버.

호출 규칙
  * 업무 모델의 chain 순서대로 시도하고, 실패(한도 초과·혼잡·오류)하면 기다리지 않고 바로 다음 연결로 넘어간다.
  * 모든 연결이 실패하면 가짜 결과를 만들지 않고 AIUnavailable 을 올린다 (화면에 'AI 연결 실패'로 표시).
  * 모든 시도를 ai.call_log 에 남긴다 → 모델별 지연시간·오류율·대체(fallback) 비율 산출.
  * 임베딩은 대체하지 않는다: 모델마다 벡터 공간이 달라 섞으면 검색이 망가지기 때문 (바꿀 때는 전체 재임베딩).
"""
import json
import logging
import math
import os
import re
import time

import httpx

from backend.core import config
from backend.core.db import Borrow

log = logging.getLogger("hdp.ai")
CONNECT_TIMEOUT = 5      # 연결 자체가 안 되면(방화벽 등) 오래 기다리지 않고 다음 연결로

NVIDIA_BASE = "https://integrate.api.nvidia.com/v1"
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"


class AIError(Exception):
    pass


class AIUnavailable(AIError):
    """업무 모델에 연결된 모든 AI가 실패"""
    def __init__(self, msg, attempts=None):
        super().__init__(msg)
        self.attempts = attempts or []


# ------------------------------------------------------------------ 공통
def _timeout(p) -> httpx.Timeout:
    return httpx.Timeout(p.get("timeout_s") or config.AI_TIMEOUT, connect=CONNECT_TIMEOUT)


def _gemini_headers(key) -> dict:
    return {"x-goog-api-key": key}          # 주소(?key=)에 넣으면 로그 · 오류 글에 키가 남음


def _key(ep) -> str:
    name = ep.get("key_env") or {"nvidia": "NVIDIA_API_KEY", "gemini": "GEMINI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}.get(ep["provider"], "")
    return (getattr(config, name, None) or os.getenv(name, "") or "").strip() if name else ""


def _quota_info(r: httpx.Response) -> str:
    """429 응답 본문에서 어떤 한도에 걸렸는지(quotaId · 한도값)와 다시 시도할 때까지의 시간만 뽑음 (12/8)
    예: 'quota=EmbedContentRequestsPerDayPerProjectPerModel-FreeTier(1000) retry=34s'
    본문을 앞 240자로 자르면 이 정보가 잘려서, 분당 한도인지 하루 한도인지 알 수 없었음"""
    try:
        details = (r.json().get("error") or {}).get("details") or []
    except Exception:  # noqa: BLE001
        return ""
    quotas, retry = [], ""
    for d in details:
        t = d.get("@type", "")
        if t.endswith("QuotaFailure"):
            for v in d.get("violations") or []:
                quotas.append(f"{v.get('quotaId', '?')}({v.get('quotaValue', '?')})")
        elif t.endswith("RetryInfo"):
            retry = d.get("retryDelay", "")
    out = []
    if quotas:
        out.append("quota=" + ",".join(quotas))
    if retry:
        out.append("retry=" + retry)
    return " ".join(out)


def _raise_for(r: httpx.Response):
    if r.status_code >= 400:
        q = _quota_info(r) if r.status_code == 429 else ""
        detail = r.text[:240].replace("\n", " ")
        raise AIError(f"HTTP {r.status_code}: " + (f"[{q}] " if q else "") + detail)


def quota_wait(msg: str):
    """429 메시지 → (하루 한도인가, 기다릴 초). 하루 한도면 기다려도 소용없음"""
    daily = bool(re.search(r"PerDay", msg or ""))
    m = re.search(r"retry=(\d+(?:\.\d+)?)s", msg or "")
    return daily, (int(float(m.group(1))) + 2 if m else 62)


def clean_text(text: str) -> str:
    """추론형 모델의 <think> 블록, 전체를 감싼 코드펜스 제거"""
    t = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    m = re.fullmatch(r"```(?:\w+)?\s*(.*?)\s*```", t, flags=re.S)
    return m.group(1).strip() if m else t


def parse_json(text: str):
    t = clean_text(text)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", t, flags=re.S)
        if not m:
            raise AIError("AI 응답에서 JSON을 찾지 못했습니다")
        body = m.group(0)
        try:
            return json.loads(body)
        except json.JSONDecodeError as e:
            # 흔한 깨짐만 고쳐서 한 번 더: 끝 쉼표 · 둥근따옴표 · 주석 줄 (내용은 바꾸지 않음)
            fixed = re.sub(r",\s*([}\]])", r"\1", body)
            fixed = fixed.replace("\u201c", '"').replace("\u201d", '"')
            fixed = re.sub(r"^\s*//.*$", "", fixed, flags=re.M)
            try:
                return json.loads(fixed)
            except json.JSONDecodeError:
                raise AIError(f"AI 응답 JSON 형식 오류: {e} · 앞부분 {body[max(0, e.pos - 60):e.pos + 20]!r}") from e


def cosine(a, b):
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


# DB 설계 v0.3 (ai 스키마) — 컬럼 이름은 바뀌었지만 코드·화면은 예전 이름(model_id·endpoint_id·status …)으로 읽도록 별칭
EP_SQL = """SELECT mdl_lnkg_cd endpoint_id, splr_cd provider, mdl_nm model_name, mdl_knd_cd kind, url_addr base_url, cert_vrbl_nm key_env,
                   stts_cd status, vctr_dim_cnt dims, rmrk_cn note, last_chck_dt last_check_at, (last_chck_scs_yn = 'Y') last_check_ok, last_chck_rspns_ms last_check_ms, last_chck_rslt_cn last_check_msg, reg_dt created_at
            FROM hdp.ai_mdl_lnkg"""
MODEL_SQL = """SELECT task_mdl_cd model_id, mdl_nm model_nm, prps_cn purpose, aplcn_scp_cn area, mdl_type_cd model_type, ver_nm version,
                      stts_cd status, lnkg_seq_list chain, clot_stng_cn params, expln_cn description, mdfcn_dt updated_at FROM hdp.ai_task_mdl"""
CALL_SQL = """SELECT c.clot_sn call_id, c.task_mdl_cd model_id, c.mdl_lnkg_cd endpoint_id, e.splr_cd provider, e.mdl_nm model_name,
                     c.inpt_ltr_cnt input_chars, c.otpt_ltr_cnt output_chars, c.inpt_tkn_cnt tokens_in, c.otpt_tkn_cnt tokens_out, c.prcs_nocs item_cnt, c.rspns_hr_ms latency_ms, (c.scs_yn = 'Y') ok, c.err_cn error_msg,
                     c.lnkg_rnk fallback_rank, c.task_se_nm ref_type, c.task_trgt_sn ref_id, c.clot_dt created_at
              FROM hdp.ai_clot_log c LEFT JOIN hdp.ai_mdl_lnkg e ON e.mdl_lnkg_cd = c.mdl_lnkg_cd"""


def log_call(conn, *, model_id, ep, input_chars, output_chars, latency_ms, ok, error_msg=None, tokens_in=None,
             tokens_out=None, item_cnt=None, fallback_rank=0, ref_type=None, ref_id=None):
    if getattr(conn, "kind", None) == "read":      # 대기 DB 는 읽기 전용 — 기록은 주 DB 에
        conn = Borrow("write")
    try:
        return _insert_call(conn, model_id, ep, input_chars, output_chars, latency_ms, ok, error_msg, tokens_in, tokens_out, item_cnt,
                            fallback_rank, ref_type, ref_id)
    except Exception as e:  # noqa: BLE001 - 기록 실패가 응답을 막지 않게
        log.warning("AI 호출 기록 실패: %s", str(e)[:120])
        return None


def _insert_call(conn, model_id, ep, input_chars, output_chars, latency_ms, ok, error_msg, tokens_in, tokens_out, item_cnt,
                 fallback_rank, ref_type, ref_id):
    return conn.execute(
        """INSERT INTO hdp.ai_clot_log (task_mdl_cd, mdl_lnkg_cd, inpt_ltr_cnt, otpt_ltr_cnt,
           inpt_tkn_cnt, otpt_tkn_cnt, prcs_nocs, rspns_hr_ms, scs_yn, err_cn, lnkg_rnk, task_se_nm, task_trgt_sn)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,CASE (%s)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END,%s,%s,%s,%s) RETURNING clot_sn call_id""",
        (model_id, ep["endpoint_id"], input_chars, output_chars, tokens_in,
         tokens_out, item_cnt, latency_ms, ok, (error_msg or "")[:500] or None, fallback_rank, ref_type, ref_id)).fetchone()["call_id"]


# ------------------------------------------------------------------ 공급자별 호출 (생성)
def _chat_openai(ep, key, system, user, p, want_json):
    """NVIDIA NIM 과 사내 OpenAI 호환 서버(vLLM 등) 공통"""
    base = (ep.get("base_url") or NVIDIA_BASE).rstrip("/")
    body = {"model": ep["model_name"], "temperature": p.get("temperature", 0.3),
            "max_tokens": p.get("max_tokens", 2000),
            "messages": [{"role": "system", "content": (p.get("system_prefix") + "\n" if p.get("system_prefix") else "") + system},
                         {"role": "user", "content": user}]}
    # 모델별 추가 설정 (업무 모델 params_json 의 extra_body) — 예: 추론(생각) 끄기 {"chat_template_kwargs": {"enable_thinking": false}}
    # 어떤 설정이 먹는지는 tools/probe_speed.py 로 실측해서 관리자 > AI 모델 관리에서 넣음 (11/18)
    body.update(p.get("extra_body") or {})
    # 추론(생각) 끄기: 업무 모델 params_json 의 "thinking": false. Nemotron 계열만 이 설정을 받음 (11/18 실측: 연구 설계 17→5초, 문서 섹션 12→1.7초)
    if p.get("thinking") is False and "nemotron" in (ep.get("model_name") or "").lower():
        body["chat_template_kwargs"] = {**body.get("chat_template_kwargs", {}), "enable_thinking": False}
    r = httpx.post(f"{base}/chat/completions", json=body, timeout=_timeout(p),
                   headers={"Authorization": f"Bearer {key}"} if key else {})
    _raise_for(r)
    j = r.json()
    msg = (j.get("choices") or [{}])[0].get("message") or {}
    u = j.get("usage") or {}
    return msg.get("content") or "", u.get("prompt_tokens"), u.get("completion_tokens")


def _chat_gemini(ep, key, system, user, p, want_json):
    gen = {"temperature": p.get("temperature", 0.3), "maxOutputTokens": max(4096, p.get("max_tokens", 2000) * 2)}
    if want_json:
        gen["responseMimeType"] = "application/json"
    r = httpx.post(f"{GEMINI_BASE}/models/{ep['model_name']}:generateContent", headers=_gemini_headers(key),
                   timeout=_timeout(p),
                   json={"systemInstruction": {"parts": [{"text": system}]},
                         "contents": [{"role": "user", "parts": [{"text": user}]}], "generationConfig": gen})
    _raise_for(r)
    j = r.json()
    cands = j.get("candidates") or []
    if not cands:
        raise AIError(f"Gemini 응답 없음 (차단 사유: {j.get('promptFeedback')})")
    text = "".join(x.get("text", "") for x in (cands[0].get("content") or {}).get("parts", []))
    u = j.get("usageMetadata") or {}
    return text, u.get("promptTokenCount"), u.get("candidatesTokenCount")


ANTHROPIC_BASE = "https://api.anthropic.com/v1"


def _chat_anthropic(ep, key, system, user, p, want_json):
    """Claude (Anthropic Messages API) — 12/4 추가 (논문 연결 판정 등)
    · Sonnet 5.5 는 thinking 을 안 적으면 '스스로 생각(adaptive)'이 기본이라 답 한도를 생각에 다 쓸 수 있음 → between_tools 로 끔
    · temperature · top_p 는 이 모델에서 기본값 외에는 400 오류 → 보내지 않음 (platform.claude.com/docs/en/build-with-claude/thinking)
    · JSON 전용 모드가 없어 '…JSON만 출력' 지시를 따르게 하고, 앞뒤 ``` 표시는 호출하는 쪽 JSON 파싱이 걷어냄"""
    body = {"model": ep["model_name"], "max_tokens": p.get("max_tokens", 2000), "thinking": {"type": "between_tools"},
            "system": (p.get("system_prefix") + "\n" if p.get("system_prefix") else "") + system,
            "messages": [{"role": "user", "content": user}]}
    r = httpx.post(f"{(ep.get('base_url') or ANTHROPIC_BASE).rstrip('/')}/messages", json=body,
                   timeout=_timeout(p),
                   headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    _raise_for(r)
    j = r.json()
    if j.get("stop_reason") == "refusal":
        raise AIError("Claude 가 응답을 거부함 (refusal)")
    text = "".join(b.get("text", "") for b in j.get("content") or [] if b.get("type") == "text")
    u = j.get("usage") or {}
    return text, u.get("input_tokens"), u.get("output_tokens")


CHAT = {"nvidia": _chat_openai, "openai_compat": _chat_openai, "gemini": _chat_gemini, "anthropic": _chat_anthropic}


# ------------------------------------------------------------------ 공급자별 호출 (임베딩)
def _embed_openai(ep, key, texts, kind):
    base = (ep.get("base_url") or NVIDIA_BASE).rstrip("/")
    out = []
    for i in range(0, len(texts), 16):
        body = {"model": ep["model_name"], "input": texts[i:i + 16], "encoding_format": "float"}
        if ep["provider"] == "nvidia":
            body.update(input_type=kind, truncate="END")      # NVIDIA 검색용 임베딩은 질의/문서 구분 필요
        r = httpx.post(f"{base}/embeddings", json=body, timeout=_timeout(ep),
                       headers={"Authorization": f"Bearer {key}"} if key else {})
        _raise_for(r)
        out += [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d.get("index", 0))]
    return out


def _gemini2_text(t, kind):
    """gemini-embedding-2 는 taskType 을 받지 않고 글 앞 머리말로 질의/문서를 구분 (공식 문서, 2026-04)
    문서는 첫 줄을 제목으로 씀: 'title: 제목 | text: 나머지'"""
    if kind == "query":
        return f"task: search result | query: {t}"
    head, _, rest = t.partition("\n")
    return f"title: {head.strip() or 'none'} | text: {rest.strip() or head.strip()}"


def _embed_gemini(ep, key, texts, kind):
    out = []
    v2 = ep["model_name"].startswith("gemini-embedding-2")
    task = "RETRIEVAL_QUERY" if kind == "query" else "RETRIEVAL_DOCUMENT"
    for i in range(0, len(texts), 50):
        if v2:
            reqs = [{"model": f"models/{ep['model_name']}", "content": {"parts": [{"text": _gemini2_text(t, kind)[:30000]}]}}
                    for t in texts[i:i + 50]]
        else:
            reqs = [{"model": f"models/{ep['model_name']}", "content": {"parts": [{"text": t[:8000]}]}, "taskType": task}
                    for t in texts[i:i + 50]]
        if ep.get("dims") and v2:
            for q in reqs:
                q["outputDimensionality"] = int(ep["dims"])
        r = httpx.post(f"{GEMINI_BASE}/models/{ep['model_name']}:batchEmbedContents", headers=_gemini_headers(key),
                       json={"requests": reqs}, timeout=_timeout(ep))
        if v2 and r.status_code in (400, 404):          # 묶음 호출을 안 받으면 한 건씩
            for q in reqs:
                body = {k: v for k, v in q.items() if k != "model"}
                r1 = httpx.post(f"{GEMINI_BASE}/models/{ep['model_name']}:embedContent", headers=_gemini_headers(key),
                                json=body, timeout=_timeout(ep))
                _raise_for(r1)
                out.append(r1.json()["embedding"]["values"])
            continue
        _raise_for(r)
        out += [e["values"] for e in r.json()["embeddings"]]
    return out


EMBED = {"nvidia": _embed_openai, "openai_compat": _embed_openai, "gemini": _embed_gemini}


# ------------------------------------------------------------------ 조회
def get_model(conn, model_id):
    m = conn.execute(MODEL_SQL + " WHERE task_mdl_cd=%s", (model_id,)).fetchone()
    if not m:
        raise AIError(f"업무 모델 '{model_id}'이(가) 등록되어 있지 않습니다 (setup 실행 필요)")
    return m


def chain_endpoints(conn, model):
    rows = {r["endpoint_id"]: r for r in conn.execute(
        EP_SQL + " WHERE mdl_lnkg_cd = ANY(%s)", (list(model["chain"] or []),))}
    return [rows[e] for e in (model["chain"] or []) if e in rows]


def model_status(conn, model_id):
    """화면 상단 'AI 상태' 표시용: 첫 번째로 쓸 수 있는 연결"""
    m = get_model(conn, model_id)
    for ep in chain_endpoints(conn, m):
        if ep["status"] == "사용" and (_key(ep) or ep["provider"] == "openai_compat"):
            return {"model_id": model_id, "model_nm": m["model_nm"], "status": m["status"],
                    "endpoint_id": ep["endpoint_id"], "model_name": ep["model_name"],
                    "last_check_ok": ep["last_check_ok"], "last_check_at": ep["last_check_at"]}
    return {"model_id": model_id, "model_nm": m["model_nm"], "status": m["status"], "endpoint_id": None}


# ------------------------------------------------------------------ 진입점: 생성
def generate(conn, model_id, system, user, *, want_json=False, ref_type=None, ref_id=None, params=None):
    """업무 모델로 생성. 반환: (결과 dict|str, 메타 dict)"""
    m = get_model(conn, model_id)
    if m["status"] == "중지":
        raise AIUnavailable(f"관리자가 '{m['model_nm']}' 사용을 중지했습니다 (관리자 > AI 모델 관리)")
    p = {**(m["params"] or {}), **(params or {})}
    attempts, began = [], time.time()
    for rank, ep in enumerate(chain_endpoints(conn, m)):
        if ep["kind"] != "chat":
            continue
        if p.get("deadline_s") and time.time() - began > p["deadline_s"]:     # 화면이 기다리는 호출은 전체 시간도 제한
            break
        if ep["status"] != "사용":
            attempts.append({"endpoint_id": ep["endpoint_id"], "error": "연결 중지 상태"})
            continue
        key = _key(ep)
        if not key and ep["provider"] != "openai_compat":
            attempts.append({"endpoint_id": ep["endpoint_id"], "error": f"API 키 없음 (.env 의 {ep['key_env']})"})
            continue
        t0 = time.time()
        try:
            text, tin, tout = CHAT[ep["provider"]](ep, key, system, user, p, want_json)
            text = clean_text(text)
            if not text:
                raise AIError("빈 응답")
            result = parse_json(text) if want_json else text
            ms = int((time.time() - t0) * 1000)
            call_id = log_call(conn, model_id=model_id, ep=ep, input_chars=len(system) + len(user), output_chars=len(text),
                               tokens_in=tin, tokens_out=tout, latency_ms=ms, ok=True, fallback_rank=rank,
                               ref_type=ref_type, ref_id=ref_id)
            return result, {"call_id": call_id, "model_id": model_id, "model_nm": m["model_nm"], "version": m["version"],
                            "endpoint_id": ep["endpoint_id"], "model_name": ep["model_name"],
                            "latency_ms": ms, "fallback": rank > 0, "attempts": attempts}
        except Exception as e:  # noqa: BLE001  - 어떤 오류든 다음 연결로
            msg = str(e) if isinstance(e, AIError) else f"{e.__class__.__name__}: {e}"
            log_call(conn, model_id=model_id, ep=ep, input_chars=len(system) + len(user), output_chars=0,
                     latency_ms=int((time.time() - t0) * 1000), ok=False, error_msg=msg, fallback_rank=rank,
                     ref_type=ref_type, ref_id=ref_id)
            attempts.append({"endpoint_id": ep["endpoint_id"], "error": msg[:200]})
    detail = " / ".join(f"{a['endpoint_id']}: {a['error']}" for a in attempts) or "연결된 AI가 없습니다"
    raise AIUnavailable(f"AI 연결 실패 - {detail}", attempts)


# ------------------------------------------------------------------ 진입점: 생성 (실시간 스트리밍, 11/26)
def _sse_lines(r):
    for line in r.iter_lines():
        if line.startswith("data:"):
            d = line[5:].strip()
            if d and d != "[DONE]":
                yield json.loads(d)


def _stream_openai(ep, key, system, user, p):
    base = (ep.get("base_url") or NVIDIA_BASE).rstrip("/")
    body = {"model": ep["model_name"], "temperature": p.get("temperature", 0.3), "max_tokens": p.get("max_tokens", 2000), "stream": True,
            "messages": [{"role": "system", "content": (p.get("system_prefix") + "\n" if p.get("system_prefix") else "") + system},
                         {"role": "user", "content": user}]}
    body.update(p.get("extra_body") or {})
    if p.get("thinking") is False and "nemotron" in (ep.get("model_name") or "").lower():
        body["chat_template_kwargs"] = {**body.get("chat_template_kwargs", {}), "enable_thinking": False}
    with httpx.stream("POST", f"{base}/chat/completions", json=body, timeout=_timeout(p),
                      headers={"Authorization": f"Bearer {key}"} if key else {}) as r:
        if r.status_code >= 400:
            r.read()
            _raise_for(r)
        for j in _sse_lines(r):
            t = ((j.get("choices") or [{}])[0].get("delta") or {}).get("content")
            if t:
                yield t


def _stream_gemini(ep, key, system, user, p):
    gen = {"temperature": p.get("temperature", 0.3), "maxOutputTokens": max(4096, p.get("max_tokens", 2000) * 2)}
    with httpx.stream("POST", f"{GEMINI_BASE}/models/{ep['model_name']}:streamGenerateContent", params={"alt": "sse"}, headers=_gemini_headers(key),
                      timeout=_timeout(p),
                      json={"systemInstruction": {"parts": [{"text": system}]},
                            "contents": [{"role": "user", "parts": [{"text": user}]}], "generationConfig": gen}) as r:
        if r.status_code >= 400:
            r.read()
            _raise_for(r)
        for j in _sse_lines(r):
            for c in (j.get("candidates") or [])[:1]:
                for part in (c.get("content") or {}).get("parts", []):
                    if part.get("text"):
                        yield part["text"]


def _stream_anthropic(ep, key, system, user, p):
    """Claude 스트리밍 (12/4) — 설정은 _chat_anthropic 과 같음 (생각 끔 · temperature 안 보냄). 글 조각(text_delta)만 내보냄"""
    body = {"model": ep["model_name"], "max_tokens": p.get("max_tokens", 2000), "thinking": {"type": "between_tools"}, "stream": True,
            "system": (p.get("system_prefix") + "\n" if p.get("system_prefix") else "") + system,
            "messages": [{"role": "user", "content": user}]}
    with httpx.stream("POST", f"{(ep.get('base_url') or ANTHROPIC_BASE).rstrip('/')}/messages", json=body,
                      timeout=_timeout(p),
                      headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}) as r:
        if r.status_code >= 400:
            r.read()
            _raise_for(r)
        for j in _sse_lines(r):
            if j.get("type") == "content_block_delta" and (j.get("delta") or {}).get("type") == "text_delta":
                yield j["delta"].get("text") or ""
            elif j.get("type") == "error":
                raise AIError(f"Claude 스트리밍 오류: {(j.get('error') or {}).get('message')}")
            elif j.get("type") == "message_delta" and (j.get("delta") or {}).get("stop_reason") == "max_tokens":
                # 12/10: 답변이 max_tokens 에서 잘림 — 화면에는 잘린 글이 그대로 감. 설정(업무 모델 호출 설정)을 늘려야 함
                logging.getLogger("hdp.ai").warning("Claude 답변이 max_tokens(%s)에서 잘림: %s", body["max_tokens"], ep.get("endpoint_id"))


STREAM = {"nvidia": _stream_openai, "openai_compat": _stream_openai, "gemini": _stream_gemini, "anthropic": _stream_anthropic}


def _visible(full):
    """지금까지 받은 글에서 화면에 보여 줄 부분: 닫힌 <think>…</think> 는 지우고, 아직 안 닫힌 <think> 부터는 숨김"""
    t = re.sub(r"<think>.*?</think>", "", full, flags=re.S)
    k = t.find("<think>")
    return (t if k < 0 else t[:k]).lstrip()


def generate_stream(conn, model_id, system, user, *, ref_type=None, ref_id=None, params=None):
    """업무 모델로 생성하되 글자가 만들어지는 대로 내보냄. ("delta", 글자) … ("done", 메타) 를 차례로 yield.
    첫 글자가 나오기 전에 실패하면 다음 연결로 넘어가고(generate 와 같은 순서), 글자가 나온 뒤 실패하면 AIError"""
    m = get_model(conn, model_id)
    if m["status"] == "중지":
        raise AIUnavailable(f"관리자가 '{m['model_nm']}' 사용을 중지했습니다 (관리자 > AI 모델 관리)")
    p = {**(m["params"] or {}), **(params or {})}
    attempts = []
    for rank, ep in enumerate(chain_endpoints(conn, m)):
        if ep["kind"] != "chat" or ep["provider"] not in STREAM:
            continue
        if ep["status"] != "사용":
            attempts.append({"endpoint_id": ep["endpoint_id"], "error": "연결 중지 상태"})
            continue
        key = _key(ep)
        if not key and ep["provider"] != "openai_compat":
            attempts.append({"endpoint_id": ep["endpoint_id"], "error": f"API 키 없음 (.env 의 {ep['key_env']})"})
            continue
        t0, full, sent, first_ms = time.time(), "", 0, None
        try:
            for piece in STREAM[ep["provider"]](ep, key, system, user, p):
                full += piece
                vis = _visible(full)
                if len(vis) > sent:
                    if first_ms is None:
                        first_ms = int((time.time() - t0) * 1000)
                    yield "delta", vis[sent:]
                    sent = len(vis)
            text = clean_text(full)
            if not text:
                raise AIError("빈 응답")
            ms = int((time.time() - t0) * 1000)
            log_call(conn, model_id=model_id, ep=ep, input_chars=len(system) + len(user), output_chars=len(text),
                     latency_ms=ms, ok=True, fallback_rank=rank, ref_type=ref_type, ref_id=ref_id)
            yield "done", {"model_name": ep["model_name"], "latency_ms": ms, "first_token_ms": first_ms, "fallback": rank > 0}
            return
        except Exception as e:  # noqa: BLE001
            msg = str(e) if isinstance(e, AIError) else f"{e.__class__.__name__}: {e}"
            log_call(conn, model_id=model_id, ep=ep, input_chars=len(system) + len(user), output_chars=len(full),
                     latency_ms=int((time.time() - t0) * 1000), ok=False, error_msg=msg, fallback_rank=rank,
                     ref_type=ref_type, ref_id=ref_id)
            if sent:                       # 이미 글자를 내보낸 뒤면 다른 모델로 이어 쓸 수 없음
                raise AIError(f"답변 도중 연결이 끊겼습니다 ({msg[:120]})")
            attempts.append({"endpoint_id": ep["endpoint_id"], "error": msg[:200]})
    detail = " / ".join(f"{a['endpoint_id']}: {a['error']}" for a in attempts) or "연결된 AI가 없습니다"
    raise AIUnavailable(f"AI 연결 실패 - {detail}", attempts)


# ------------------------------------------------------------------ 진입점: 임베딩
def embed_endpoint(conn):
    m = get_model(conn, "embedding")
    eps = [e for e in chain_endpoints(conn, m) if e["kind"] == "embed"]
    if not eps:
        raise AIUnavailable("검색 임베딩 모델에 연결이 지정되지 않았습니다")
    return eps[0]


def embed(conn, texts, kind="passage", ref_type=None, timeout_s=None):
    """반환: (벡터 목록, endpoint_id). kind = passage(문서) / query(검색어)"""
    ep = {**embed_endpoint(conn), "timeout_s": timeout_s}
    if ep["status"] != "사용":
        raise AIUnavailable(f"임베딩 연결({ep['endpoint_id']})이 중지 상태입니다")
    key = _key(ep)
    if not key and ep["provider"] != "openai_compat":
        raise AIUnavailable(f"임베딩 API 키 없음 (.env 의 {ep['key_env']})")
    t0 = time.time()
    try:
        vecs = EMBED[ep["provider"]](ep, key, list(texts), kind)
    except Exception as e:  # noqa: BLE001
        msg = str(e) if isinstance(e, AIError) else f"{e.__class__.__name__}: {e}"
        log_call(conn, model_id="embedding", ep=ep, input_chars=sum(len(t) for t in texts), output_chars=0,
                 item_cnt=len(texts), latency_ms=int((time.time() - t0) * 1000), ok=False, error_msg=msg,
                 ref_type=ref_type)
        raise AIUnavailable(f"임베딩 실패 - {msg[:200]}") from e
    log_call(conn, model_id="embedding", ep=ep, input_chars=sum(len(t) for t in texts), output_chars=0,
             item_cnt=len(texts), latency_ms=int((time.time() - t0) * 1000), ok=True, ref_type=ref_type)
    return vecs, ep["endpoint_id"]


# ------------------------------------------------------------------ 진입점: 리랭킹 (하이브리드 검색 상위 후보 재정렬, 11/03)
def rerank(conn, query, passages, ref_type=None):
    """반환: 각 passage 의 점수 목록(입력 순서). 리랭커 연결이 없거나 실패하면 AIUnavailable"""
    m = get_model(conn, "rerank")
    if m["status"] == "중지":
        raise AIUnavailable("리랭커 사용 중지")
    eps = [e for e in chain_endpoints(conn, m) if e["kind"] == "rerank" and e["status"] == "사용"]
    if not eps:
        raise AIUnavailable("리랭커 연결 없음")
    ep = eps[0]
    key = _key(ep)
    if not key:
        raise AIUnavailable(f"리랭커 API 키 없음 (.env 의 {ep['key_env']})")
    t0 = time.time()
    try:
        r = httpx.post(ep["base_url"], timeout=_timeout(ep), headers={"Authorization": f"Bearer {key}"},
                       json={"model": ep["model_name"], "query": {"text": query[:2000]},
                             "passages": [{"text": (p or "")[:2000]} for p in passages], "truncate": "END"})
        _raise_for(r)
        scores = [0.0] * len(passages)
        for x in r.json().get("rankings", []):
            scores[x["index"]] = float(x.get("logit", x.get("score", 0)))
    except Exception as e:  # noqa: BLE001
        msg = str(e) if isinstance(e, AIError) else f"{e.__class__.__name__}: {e}"
        log_call(conn, model_id="rerank", ep=ep, input_chars=len(query), output_chars=0, item_cnt=len(passages),
                 latency_ms=int((time.time() - t0) * 1000), ok=False, error_msg=msg, ref_type=ref_type)
        raise AIUnavailable(f"리랭킹 실패 - {msg[:200]}") from e
    log_call(conn, model_id="rerank", ep=ep, input_chars=len(query), output_chars=0, item_cnt=len(passages),
             latency_ms=int((time.time() - t0) * 1000), ok=True, ref_type=ref_type)
    return scores


# ------------------------------------------------------------------ 연결 점검 (관리자)
def check_endpoint(conn, endpoint_id):
    ep = conn.execute(EP_SQL + " WHERE mdl_lnkg_cd=%s", (endpoint_id,)).fetchone()
    if not ep:
        raise AIError("연결 없음")
    key = _key(ep)
    t0 = time.time()
    ok, msg = True, "정상"
    try:
        if not key and ep["provider"] != "openai_compat":
            raise AIError(f"API 키 없음 (.env 의 {ep['key_env']})")
        if ep["kind"] == "embed":
            v = EMBED[ep["provider"]](ep, key, ["연결 점검"], "query")[0]
            msg = f"정상 (벡터 {len(v)}차원)"
        elif ep["kind"] == "rerank":
            r = httpx.post(ep["base_url"], timeout=_timeout(ep), headers={"Authorization": f"Bearer {key}"},
                           json={"model": ep["model_name"], "query": {"text": "당뇨 코호트"},
                                 "passages": [{"text": "diabetes cohort"}, {"text": "weather"}]})
            _raise_for(r)
            msg = f"정상 (순위 {len(r.json().get('rankings', []))}건)"
        else:
            text, _, _ = CHAT[ep["provider"]](ep, key, "짧게 답하세요.", "'정상'이라고만 답하세요.",
                                              {"temperature": 0, "max_tokens": 200}, False)
            msg = f"정상 (응답: {clean_text(text)[:30]})"
    except Exception as e:  # noqa: BLE001
        ok, msg = False, (str(e) if isinstance(e, AIError) else f"{e.__class__.__name__}: {e}")[:300]
    ms = int((time.time() - t0) * 1000)
    log_call(conn, model_id=None, ep=ep, input_chars=0, output_chars=0, latency_ms=ms, ok=ok,
             error_msg=None if ok else msg, ref_type="연결점검")
    conn.execute("""UPDATE hdp.ai_mdl_lnkg SET last_chck_dt=now(), last_chck_scs_yn=CASE (%s)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END, last_chck_rspns_ms=%s,
                    last_chck_rslt_cn=%s WHERE mdl_lnkg_cd=%s""", (ok, ms, msg, endpoint_id))
    return {"endpoint_id": endpoint_id, "ok": ok, "latency_ms": ms, "message": msg}

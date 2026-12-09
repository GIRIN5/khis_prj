"""대화형 AI 검색 — 근거 데이터셋 고르기 (12/9 V0017)

순서: ① 질문 해석(AI, 저장해 다시 씀) → ② 후보 찾기(키워드 + 의미검색, 최대 20) → ③ 후보 등급(AI, 1.0/0.7/0.3/0)
      → ④ 서버가 0.7 이상 최대 5개 확정(결과 저장해 다시 씀) → 답변 AI 는 확정된 데이터셋만 설명
같은 질문 → 같은 해석 → 같은 정규화 키 → 같은 데이터셋 (데이터 · 규칙이 바뀌면 판 이름이 달라져 새로 만듦)
AI 가 실패하면 예전 방식으로 대신함: 해석 실패 → 규칙으로 주제어 / 등급 실패 → 후보 8건을 답변 AI 에 넘겨 고르게 함(slctn_mnbd_cd = ai)
저장 · 기록 표(hdp.srch_cnvrs_anls · srch_cnvrs_rslt · srch_cnvrs_log)가 없거나 DB 오류면 저장만 건너뜀 — 검색은 그대로
근거: 「공동 DB(hdp) 대화형 AI 검색 전용 테이블 설명서 v1.0」(12/9)
"""
import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor

from backend.core.db import read_conn, write_conn
from backend.services import ai_gateway as G
from backend.services import metadata as M
from backend.services import search as SR

log = logging.getLogger("hdp.chat")

# ── 규칙 값 (바꾸면 규칙 판이 바뀌어 저장된 결과를 다시 만듦) ──
INTP_VER = "i2"          # 해석 프롬프트 판 (12/9 i2: 넓힌 말 related 추가 — '상기도' → 호흡기 데이터를 못 찾던 문제)
RRNK_VER = "r3"          # 등급 프롬프트 판 (12/9 r2: 더 넓은 분야 데이터는 0.7)
N_CAND = 20              # 등급을 매길 후보 수
MIN_GRADE = 0.7          # 화면에 보일 최소 점수
MAX_FINAL = 5            # 화면에 보일 최대 개수
N_FALLBACK = 8           # 등급 실패 시 답변 AI 에 넘길 후보 수 (예전 방식)
MIN_CAND = 8             # 후보가 이보다 적으면 의미검색 가까운 순으로 채움 (기준값 - SIM_RELAX 까지, 거르는 건 등급 단계)
SIM_RELAX = 0.10
RELATED_W = 0.5          # 넓힌 말로 걸린 키워드 점수 비중
SINGLE_W = 0.7           # 개념이 여럿일 때 대표어 하나로만 걸린 키워드 점수 비중
SEL_VER = "s7"           # s5: 등급 2번 동시에 → 높은 쪽 (12/9 시험: 시간 늘지 않음, 경계 후보 흔들림 줄임)
N_GRADE = 2              # 등급을 동시에 매기는 횟수 (높은 쪽을 씀)
KW_WORKERS = 4           # 키워드 검색 동시 실행 수 (읽기 연결 풀 10개 안에서)

POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="chat")
KEEP_DAYS = 90
GRADES = (1.0, 0.7, 0.3, 0.0)

PII = re.compile(r"\d{6}\s*-\s*[1-4]\d{6}|01[016789][\s-]?\d{3,4}[\s-]?\d{4}|\b0\d{1,2}[\s-]\d{3,4}[\s-]\d{4}\b|[\w.+-]+@[\w-]+\.[\w.]+")

INTP_SYSTEM = """보건의료데이터 중개포털 검색창에 들어온 질문을 검색용으로 해석한다. JSON 하나만 출력한다.
{"is_data_query": true/false, "corrected": "오탈자를 고친 질문", "intent": "dataset|paper|researcher",
 "concepts": [["대표어", "같은 뜻 말", "영어"], ...], "related": ["넓힌 말", ...], "conditions": {"from": 연도|null, "to": 연도|null}}
- concepts: 질문에서 찾을 대상(질환 · 대상 집단 · 자료 종류 · 기관 등) 하나당 한 묶음. 첫 낱말이 대표어(한국어, 포털 데이터명에 쓰일 말).
  같은 뜻 말은 최대 4개(줄임말 · 다른 표기 · 영어). '데이터', '자료', '정보', '현황', '관련', '찾아줘' 같은 말은 넣지 않는다.
- related: 질문 대상이 속한 더 넓은 분야와 가까운 이웃 개념, 한국어로 최대 6개. 포털 데이터명 · 키워드에 실제로 쓰일 말로.
  예: '상기도' → ["호흡기", "호흡기 질환", "감기", "인플루엔자", "비염", "부비동염"] / '당뇨' → ["대사질환", "만성질환", "혈당"]
  concepts 와 겹치는 말, '데이터' 같은 일반어는 넣지 않는다.
- intent: 논문 · 선행연구를 찾으면 paper, 연구자를 찾으면 researcher, 그 밖은 dataset.
- conditions: '2020년 이후' → from 2020, '2015~2019' → from 2015, to 2019. 없으면 null.
- [앞 주제]가 있고 질문이 '그중', '거기서'처럼 앞 대화를 가리키면 앞 주제의 묶음을 이어서 넣는다.
- 인사 · 포털 사용법처럼 데이터를 찾는 질문이 아니면 is_data_query false, concepts [].
설명 · 코드블록 없이 JSON만."""

RRNK_SYSTEM = """보건의료데이터 중개포털의 후보 데이터셋이 질문에 얼마나 맞는지 등급을 매긴다. JSON 하나만 출력한다: {"C1": 1.0, "C2": 0.3, ...}
등급: 1.0 = 질문의 대상(질환 · 집단 · 자료 종류)을 직접 담은 데이터 / 0.7 = 질문 대상을 포함하는 더 넓은 분야 데이터, 또는 질문에 쓸 수 있는 관련 분야 데이터
      (예: '상기도' 질문에 '호흡기 질환 데이터' · '인플루엔자 검사 환자 데이터'는 0.7)
      0.3 = 일부 항목만 겹쳐 약함 / 0 = 관계없음
- 후보에 적힌 데이터명 · 설명 · 키워드 · 기간만 보고 판단한다. 짐작으로 올려 주지 않는다.
- 기간 조건은 서버가 이미 확인함 — 후보는 모두 그 기간과 겹치므로 기간으로 등급을 깎지 않는다 (시작 연도가 더 이르러도 됨).
- 모든 후보에 등급을 매긴다. 설명 없이 JSON만."""


def norm(q):
    return re.sub(r"\s+", " ", (q or "").lower()).strip()[:200]


def has_pii(q):
    return bool(PII.search(q or ""))


# ------------------------------------------------------------------ 표 · 판
_tables = {"ok": None, "at": 0}


def tables_ok(conn):
    """저장 · 기록 표가 있는지 (5분마다 다시 확인)"""
    if _tables["ok"] is None or time.time() - _tables["at"] > 300:
        r = conn.execute("""SELECT to_regclass('hdp.srch_cnvrs_anls') IS NOT NULL a, to_regclass('hdp.srch_cnvrs_rslt') IS NOT NULL b,
                                   to_regclass('hdp.srch_cnvrs_log') IS NOT NULL c""").fetchone()
        _tables.update(ok=r["a"] and r["b"] and r["c"], at=time.time())
    return _tables["ok"]


def task_model(conn, mid):
    """업무 모델 코드와 현재 쓰는 모델 이름 — 행이 없으면(V0017 전) 대화형 AI(ai-search) 로 대신"""
    for m in (mid, "ai-search"):
        try:
            st = G.model_status(conn, m)
            return m, st.get("model_name") or "none"
        except G.AIError:
            continue
    return "ai-search", "none"


_dv = {"v": None, "at": 0}


def data_ver(conn):
    """데이터 판 — 검색 문서 건수 · 임베딩 건수 · 마지막 갱신 · 내용 요약값 (1분 동안 재사용)"""
    if _dv["v"] is None or time.time() - _dv["at"] > 60:
        r = conn.execute("""SELECT count(*) n, count(embd_vctr) e, to_char(max(updt_dt), 'YYMMDDHH24MI') t,
                                   md5(string_agg(pvsn_cd || ':' || coalesce(ttl, '') || ':' || coalesce(length(expln_cn), 0) || ':' || coalesce(embd_mdl_nm, ''),
                                                  ',' ORDER BY pvsn_sn)) h FROM hdp.srch_doc""").fetchone()
        _dv.update(v=f"{r['n']}:{r['e']}:{r['t'] or '-'}:{(r['h'] or '')[:10]}"[:40], at=time.time())
    return _dv["v"]


_clean = {"day": None}


def cleanup():
    """90일 지난 행 정리 — 프로세스마다 하루 한 번"""
    today = time.strftime("%Y-%m-%d")
    if _clean["day"] == today:
        return
    _clean["day"] = today
    try:
        with write_conn() as c:
            c.execute(f"DELETE FROM hdp.srch_cnvrs_anls WHERE last_use_dt < now() - interval '{KEEP_DAYS} days'")
            c.execute(f"DELETE FROM hdp.srch_cnvrs_rslt WHERE last_use_dt < now() - interval '{KEEP_DAYS} days'")
            c.execute(f"DELETE FROM hdp.srch_cnvrs_log WHERE reg_dt < now() - interval '{KEEP_DAYS} days'")
    except Exception as e:  # noqa: BLE001
        log.warning("대화형 AI 저장표 정리 실패: %s", e)


def _write(sql, args):
    try:
        with write_conn() as c:
            c.execute(sql, args)
    except Exception as e:  # noqa: BLE001 - 저장 실패해도 검색은 계속
        log.warning("대화형 AI 저장 실패: %s", str(e)[:200])


# ------------------------------------------------------------------ ① 해석
def _valid_intp(j):
    if not isinstance(j, dict):
        return None
    concepts = []
    for c in j.get("concepts") or []:
        if isinstance(c, str):
            c = [c]
        if isinstance(c, list):
            ws = [str(w).strip() for w in c if str(w).strip()][:5]
            if ws:
                concepts.append(ws)
    cond = j.get("conditions") if isinstance(j.get("conditions"), dict) else {}

    def yr(v):
        try:
            v = int(str(v)[:4])
            return v if 1900 <= v <= 2100 else None
        except (TypeError, ValueError):
            return None
    intent = j.get("intent") if j.get("intent") in ("dataset", "paper", "researcher") else "dataset"
    related = [str(w).strip() for w in (j.get("related") or []) if isinstance(w, str) and str(w).strip()][:6]
    return {"is_data_query": bool(j.get("is_data_query", True)), "corrected": str(j.get("corrected") or "")[:300], "related": related,
            "intent": intent, "concepts": concepts[:5], "conditions": {"from": yr(cond.get("from")), "to": yr(cond.get("to"))}}


def _gen_ep(conn, endpoint_id, system, user):
    """시험용: 업무 모델 연결 순서를 거치지 않고 특정 연결로 바로 (JSON)"""
    ep = conn.execute(G.EP_SQL + " WHERE mdl_lnkg_cd=%s", (endpoint_id,)).fetchone()
    if not ep:
        raise G.AIError(f"연결 없음: {endpoint_id}")
    text, _tin, _tout = G.CHAT[ep["provider"]](ep, G._key(ep), system, user, {"max_tokens": 1500}, True)
    return G.parse_json(G.clean_text(text))


def interpret(conn, q, prev_terms="", use_store=True, ep=None):
    """반환: (해석 dict | None, 상태 cache/ai/fail:…)"""
    key = norm((prev_terms + " ▸ " if prev_terms else "") + q)
    mid, model = task_model(conn, "chat-interpret")
    ver = f"{INTP_VER}:{model}"[:120]
    if use_store:
        row = conn.execute("SELECT anls_cn FROM hdp.srch_cnvrs_anls WHERE srwrd_cn=%s AND anls_ver_nm=%s", (key, ver)).fetchone()
        if row:
            _write("UPDATE hdp.srch_cnvrs_anls SET use_nmtm=use_nmtm+1, last_use_dt=now() WHERE srwrd_cn=%s AND anls_ver_nm=%s", (key, ver))
            return row["anls_cn"], "cache"
    user = (f"[앞 주제] {prev_terms}\n" if prev_terms else "") + f"[질문] {q}"
    try:
        if ep:
            j = _gen_ep(conn, ep, INTP_SYSTEM, user)
        else:
            j, _meta = G.generate(conn, mid, INTP_SYSTEM, user, want_json=True, ref_type="chat_interpret")
    except (G.AIError, ValueError) as e:
        return None, f"fail:{str(e)[:30]}"
    it = _valid_intp(j)
    if not it:
        return None, "fail:형식"
    if use_store and not has_pii(q):
        _write("""INSERT INTO hdp.srch_cnvrs_anls (srwrd_cn, anls_ver_nm, anls_cn, mdl_nm) VALUES (%s, %s, %s, %s)
                  ON CONFLICT (srwrd_cn, anls_ver_nm) DO NOTHING""", (key, ver, json.dumps(it, ensure_ascii=False), model))
    return it, "ai"


def reps_of(it):
    return [c[0] for c in it["concepts"] if c]


def norm_key(it):
    c = it["conditions"]
    return "|".join([",".join(sorted(reps_of(it))), f"{c.get('from') or ''}-{c.get('to') or ''}", it["intent"]])[:400]


# ------------------------------------------------------------------ ② 후보
def _norm_title(t):
    """연도 · 기간 표기와 기호를 뺀 이름 — 'OO DB(2022)' · 'OO DB(2009~2020)' · 'OO DB' 를 같은 데이터로 (related.py 와 같음)"""
    t = re.sub(r"\d{4}\s*년?", "", (t or "").lower())
    return re.sub(r"[^0-9a-z가-힣]", "", t)


SERIES_MAX = 25          # 자식이 이보다 많은 상위 데이터셋은 우산 묶음(의데중 전체 등) — 같은 데이터 판단에 쓰지 않음 (12/9)


def _cards(conn):
    rows = conn.execute(SR.CARD_SQL + " ORDER BY s.pvsn_sn").fetchall()
    series = {r["cd"]: r["sid"] for r in conn.execute(
        """SELECT s.pvsn_cd cd, coalesce(d.up_datst_sn, d.datst_sn) sid FROM hdp.srch_doc s JOIN hdp.mtdt_datst d ON d.datst_sn = s.datst_sn""")}
    from collections import Counter
    size = Counter(series.values())
    for r in rows:                                   # 검색 결과 카드와 같은 모양으로 (SR.search 와 같음)
        r["access_type"] = M.ACCESS_KO.get(r.pop("access_type_cd"), "링크연결")
        sid = series.get(r["offering_cd"], r["dataset_id"])
        r["series_id"] = sid if size[sid] <= SERIES_MAX else ("self", r["dataset_id"])
        r["name_key"] = _norm_title(r["title"])
    return {r["offering_cd"]: r for r in rows}


_vec = {"key": None, "rows": None}


def _doc_vectors(conn, model_id):
    """검색 문서 벡터 — 자료 판이 같으면 프로세스 안에 두고 다시 씀 (매번 355 × 차원 수를 DB 에서 읽으면 1초 남짓 걸림)"""
    key = (model_id, data_ver(conn))
    if _vec["key"] != key:
        _vec.update(key=key, rows={r["cd"]: r["v"] for r in conn.execute(
            "SELECT pvsn_cd cd, embd_vctr v FROM hdp.srch_doc WHERE embd_mdl_nm=%s", (model_id,))})
    return _vec["rows"]


def _span(r):
    """같은 데이터 여러 판 가운데 고를 때: 최근까지 · 더 오래 모은 것 (끝 연도 → 시작 연도가 이른 것)"""
    return ((r["temporal_end"] or 0), -(r["temporal_start"] or 9999))


def _kw_one(text):
    with read_conn() as c:
        return [(h["offering_cd"], float(h["score"] or 0)) for h in c.execute("SELECT offering_cd, score FROM hdp.search_full(%s)", (text,))]


def _period_ok(r, cond):
    f, t = cond.get("from"), cond.get("to")
    if not (f or t):
        return True
    s, e = r["temporal_start"], r["temporal_end"]
    if not s:
        return True          # 기간 미기재는 빼지 않음 (등급 단계에서 판단)
    if f and e and e < f:
        return False
    return not (t and s > t)


def candidates(conn, it, q):
    """키워드(대표어 · 같은 뜻 말 조합, 최대 6번) + 의미검색 → 점수순 최대 N_CAND
    반환: (후보 카드 목록, 기록용 {kw: [...], sem: [[cd, sim]...]})"""
    tt = {}
    t = time.time()
    cards = _cards(conn)
    tt["cards"] = time.time() - t; t = time.time()
    combos = [[]]
    for c in it["concepts"][:3]:
        combos = [x + [w] for x in combos for w in c[:3]][:6]
    # 키워드: 대표어 · 같은 뜻 말 조합(가중치 1) + 넓힌 말 낱말 하나씩(가중치 0.5, 대표어로 0건이어도 위 분야 데이터가 후보에 들게)
    # 여러 번 부르는 검색 함수는 동시에 실행하고, 그동안 의미검색을 함 (12/9 속도)
    jobs = [(" ".join(w), 1.0) for w in combos if w] + [(w, RELATED_W) for w in (it.get("related") or [])]
    if len(it["concepts"]) > 1:                          # 개념이 둘 이상('소아 천식')이면 대표어 하나씩도 — 둘 다 담은 데이터가 없을 때 '천식' 데이터가 후보에 들게 (12/9)
        jobs += [(c[0], SINGLE_W) for c in it["concepts"][:3] if c]
    with ThreadPoolExecutor(max_workers=KW_WORKERS) as ex:
        futs = [(ex.submit(_kw_one, text), wt) for text, wt in jobs]
        sem = {}
        sem_text = " ".join(dict.fromkeys([it.get("corrected") or q] + [w for c in it["concepts"] for w in c[1:3]] + (it.get("related") or [])[:4]))
        try:
            min_sim, floor, weight, _max_extra = SR._embed_params(conn)
            qv, model_id = SR._query_vec(conn, sem_text)      # 짧은 말 하나('상기도')만 임베딩하면 유사도가 낮게 나와 같은 뜻 말 · 넓힌 말을 붙임 (12/9)
            for cd, v in _doc_vectors(conn, model_id).items():
                sem[cd] = round(G.cosine(qv, v), 3)
        except Exception as e:  # noqa: BLE001 - 의미검색 실패 시 키워드만
            min_sim, floor, weight = 9, 0, 0
            log.info("대화형 AI 의미검색 생략: %s", str(e)[:80])
        tt["sem"] = time.time() - t
        kw = {}
        for f, wt in futs:
            try:
                for cd, sc in f.result():
                    kw[cd] = max(kw.get(cd, 0), wt * sc)
            except Exception as e:  # noqa: BLE001 - 검색 한 번이 실패해도 나머지로
                log.warning("대화형 AI 키워드 검색 실패: %s", str(e)[:120])
    tt["kw+sem"] = time.time() - t
    tt["kw_n"] = len(jobs)
    scored = []
    for cd, r in cards.items():
        s = sem.get(cd, 0)
        if cd not in kw and s < min_sim:
            continue
        if not _period_ok(r, it["conditions"]):
            continue
        scored.append((kw.get(cd, 0) + weight * max(s - floor, 0), cd))
    scored.sort(key=lambda x: (-x[0], x[1]))
    if len(scored) < MIN_CAND and sem:                   # 후보가 적으면 의미검색 가까운 순으로 채움 — 관계없는 것은 등급 단계에서 걸러짐 (12/9)
        have = {cd for _, cd in scored}
        for cd, s in sorted(sem.items(), key=lambda x: -x[1]):
            if len(scored) >= MIN_CAND or s < min_sim - SIM_RELAX:
                break
            if cd not in have and cd in cards and _period_ok(cards[cd], it["conditions"]):
                scored.append((weight * max(s - floor, 0), cd))
    # 같은 데이터(연도판 · 작은 묶음)는 점수가 가장 높은 1건만 후보로 — 연도판 17건이 후보 자리를 다 차지하던 문제 (12/9 '소아 천식')
    #   묶음 안에서는 점수가 가장 높은 판의 점수로, 대표는 최근까지 · 가장 오래 모은 판(통합본)으로
    grp, rep_of = {}, {}
    for sc, cd in scored:
        r = cards[cd]
        keys = [("s", r["series_id"]), ("n", r["org_name"], r["name_key"])]
        g = next((grp[k] for k in keys if k in grp), None)
        if g is None:
            g = len(rep_of)
            rep_of[g] = [sc, cd]
        elif _span(r) > _span(cards[rep_of[g][1]]):
            rep_of[g][1] = cd
        for k in keys:
            grp[k] = g
    uniq = sorted(((sc, cd) for sc, cd in rep_of.values()), key=lambda x: (-x[0], x[1]))
    top = [cards[cd] for _, cd in uniq[:N_CAND]]
    for r in top:
        r["sim"] = sem.get(r["offering_cd"], 0)
    trace = {"kw": sorted(kw, key=lambda c: -kw[c])[:50],
             "sem": sorted([[c, v] for c, v in sem.items()], key=lambda x: -x[1])[:20], "sem_text": sem_text, "tt": tt}   # 기준값 아래도 상위 20 기록 (점검용)
    return top, trace


# ------------------------------------------------------------------ ③ 등급
def grade(conn, q, it, cands, ep=None):
    """반환: {제공 코드: 점수} | None(실패)"""
    if not cands:
        return {}
    if conn is None:                                     # 다른 스레드에서 부를 때 (등급 여러 번 동시에)
        with write_conn() as c:
            return grade(c, q, it, cands, ep)
    mid, _model = task_model(conn, "chat-rerank")
    c = it["conditions"]
    lines = [f"[질문] {q}"]
    if c.get("from") or c.get("to"):
        lines.append(f"[기간 조건 — 서버 확인 완료] {c.get('from') or ''}~{c.get('to') or ''}")
    lines.append("[후보]")
    for k, r in enumerate(cands, 1):
        lines.append(f"C{k} | {r['title']} | {r['org_name']} | 기간 {r['temporal_start'] or '?'}~{r['temporal_end'] or '?'} "
                     f"| 키워드 {r['keywords'] or '-'} | {(r['description'] or '')[:300]}")
    try:
        if ep:
            j = _gen_ep(conn, ep, RRNK_SYSTEM, "\n".join(lines))
        else:
            j, _meta = G.generate(conn, mid, RRNK_SYSTEM, "\n".join(lines), want_json=True, ref_type="chat_rerank")
    except (G.AIError, ValueError, Exception):  # noqa: BLE001
        return None
    if not isinstance(j, dict):
        return None
    out = {}
    for k, r in enumerate(cands, 1):
        try:
            v = float(j.get(f"C{k}", 0))
        except (TypeError, ValueError):
            v = 0.0
        out[r["offering_cd"]] = min(GRADES, key=lambda g: abs(g - v))      # 1.0 / 0.7 / 0.3 / 0 중 가장 가까운 값
    return out


def grade_n(q, it, cands, n=N_GRADE):
    """등급을 n번 동시에 매겨 후보마다 높은 쪽 — 하나가 실패하면 나머지로, 모두 실패하면 None"""
    if not cands:
        return {}
    gs = [g for g in (f.result() for f in [POOL.submit(grade, None, q, it, cands) for _ in range(n)]) if g is not None]
    if not gs:
        return None
    return {cd: max(g.get(cd, 0) for g in gs) for cd in gs[0]}


def select(scores, cands):
    """점수 0.7 이상, 같은 데이터(묶음 · 연도판)는 1건, 최대 5 — 점수 → 후보 순서"""
    order = {r["offering_cd"]: k for k, r in enumerate(cands)}
    byc = {r["offering_cd"]: r for r in cands}
    passed = sorted([cd for cd, v in scores.items() if v >= MIN_GRADE and cd in byc], key=lambda cd: (-scores[cd], order[cd]))
    # 같은 묶음(상위 데이터셋) · 연도만 다른 같은 이름은 1건만 — 등급이 같으면 최근까지 · 더 오래 모은 것 (12/9 '미세먼지' → 대기오염 DB 연도판 5건)
    best = {}
    for cd in passed:
        r = byc[cd]
        k = r["series_id"]
        same = next((x for x, b in best.items()                        # 같은 묶음, 또는 같은 기관의 같은 이름(연도판) — 다른 기관의 같은 이름은 다른 데이터
                     if x == k or (byc[b]["name_key"] == r["name_key"] and byc[b]["org_name"] == r["org_name"])), None)
        if same is None:
            best[k] = cd
        elif scores[cd] == scores[best[same]] and _span(r) > _span(byc[best[same]]):
            best[same] = cd
    return sorted(best.values(), key=lambda cd: (-scores[cd], order[cd]))[:MAX_FINAL]


def evaluate(conn, q, n_grade=2, interp_ep=None, grade_ep=None):
    """시험용 (저장 · 기록 안 함): 해석 새로 → 후보 → 등급 n번 동시에. 방식별 선정 결과와 걸린 시간"""
    t = time.time()
    it, st = interpret(conn, q, "", use_store=False, ep=interp_ep)
    t_anls = time.time() - t
    if not it or not it["concepts"]:
        return {"q": q, "anls": st, "selected": {}}
    t = time.time()
    cands, ctr = candidates(conn, it, q)
    t_cand = time.time() - t
    t = time.time()
    futs = [POOL.submit(grade, None, q, it, cands, grade_ep) for _ in range(n_grade)]
    gs = [f.result() for f in futs]
    t_grd = time.time() - t
    gs = [g for g in gs if g is not None]
    out = {"q": q, "reps": reps_of(it), "related": it.get("related"), "n_cand": len(cands),
           "cands": [r["offering_cd"] for r in cands], "grades": gs,
           "series": {r["offering_cd"]: [r["series_id"], r["name_key"]] for r in cands},
           "ms": {"anls": int(t_anls * 1000), "cand": int(t_cand * 1000), "grd": int(t_grd * 1000)}}
    if gs:
        g1 = gs[0]
        gmax = {cd: max(g.get(cd, 0) for g in gs) for cd in g1}
        gmean = {cd: sum(g.get(cd, 0) for g in gs) / len(gs) for cd in g1}
        out["selected"] = {"single": select(g1, cands), "max": select(gmax, cands),
                           "mean": select({cd: (v if v >= 0.65 else 0) for cd, v in gmean.items()}, cands)}
    return out


def rule_ver(conn):
    _m1, interp_model = task_model(conn, "chat-interpret")
    _m2, rerank_model = task_model(conn, "chat-rerank")
    return f"{INTP_VER}/{RRNK_VER}/{SEL_VER}/{MIN_GRADE}/{MAX_FINAL}/{N_CAND}:{interp_model}:{rerank_model}"[:120]


# ------------------------------------------------------------------ 전체
def pick(conn, q, prev_terms="", side=None):
    """근거 데이터셋 고르기. 반환 dict:
       datasets(답변 AI 에 줄 카드), terms(논문 검색 · 다음 질문용 주제어), intent, selection(server|ai), trace(기록용)"""
    t0 = time.time()
    store = tables_ok(conn)
    if store:
        cleanup()
    t1 = time.time()
    it, st = interpret(conn, q, prev_terms, use_store=store)
    tr = {"anls_stts_cd": st, "anls_cn": it, "tt": {"anls": time.time() - t1}}
    if not it or not it["concepts"]:
        return {"datasets": None, "terms": None, "intent": (it or {}).get("intent"), "selection": None, "trace": tr, "t0": t0, "store": store}
    terms = " ".join(reps_of(it))
    # side(terms, intent): 근거 데이터셋과 상관없는 일(주제어로 논문 찾기)을 후보 찾기 · 등급과 동시에 (12/9 속도)
    fut = POOL.submit(side, terms, it["intent"]) if side else None
    key, dv, rv = norm_key(it), data_ver(conn), rule_ver(conn)
    tr["srch_cnd_cn"] = key
    if store:
        row = conn.execute("""SELECT trgt_list, scr_cn, slctn_list FROM hdp.srch_cnvrs_rslt
                              WHERE srch_cnd_cn=%s AND data_ver_nm=%s AND rul_ver_nm=%s""", (key, dv, rv)).fetchone()
        if row:
            _write("""UPDATE hdp.srch_cnvrs_rslt SET use_nmtm=use_nmtm+1, last_use_dt=now()
                      WHERE srch_cnd_cn=%s AND data_ver_nm=%s AND rul_ver_nm=%s""", (key, dv, rv))
            cards = _cards(conn)
            ds = [cards[cd] for cd in row["slctn_list"] if cd in cards]
            tr.update(grd_cn=row["scr_cn"], slctn_list=row["slctn_list"], ruse_yn="Y", slctn_mnbd_cd="server")
            return {"datasets": ds, "terms": terms, "intent": it["intent"], "selection": "server", "trace": tr, "t0": t0, "store": store, "side": fut}
    cands, ctr = candidates(conn, it, q)
    tr.update(kywd_list=ctr["kw"], mnng_srch_cn=ctr["sem"], intg_list=[r["offering_cd"] for r in cands], rmrk_cn=f"의미검색 글: {ctr['sem_text']}"[:300])
    tr["tt"].update(ctr["tt"])
    t1 = time.time()
    scores = grade_n(q, it, cands)
    tr["tt"]["grd"] = time.time() - t1
    if scores is None:                                   # 등급 실패 → 예전 방식(답변 AI 가 후보 중에서 고름), 저장 안 함
        tr.update(slctn_mnbd_cd="ai", rmrk_cn="등급 AI 실패 — 후보 8건을 답변 AI 에 넘김")
        return {"datasets": cands[:N_FALLBACK], "terms": terms, "intent": it["intent"], "selection": "ai", "trace": tr, "t0": t0, "store": store, "side": fut}
    fin = select(scores, cands)
    ds = [r for r in cands if r["offering_cd"] in fin]
    ds.sort(key=lambda r: fin.index(r["offering_cd"]))
    tr.update(grd_cn=scores, slctn_list=fin, slctn_mnbd_cd="server")
    if store and fin:                                    # 빈 결과는 저장하지 않음 — 저장하면 같은 질문이 계속 0건으로 굳음 (12/9 '상기도')
        _write("""INSERT INTO hdp.srch_cnvrs_rslt (srch_cnd_cn, data_ver_nm, rul_ver_nm, trgt_list, scr_cn, slctn_list)
                  VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
               (key, dv, rv, [r["offering_cd"] for r in cands], json.dumps(scores), fin))
    return {"datasets": ds, "terms": terms, "intent": it["intent"], "selection": "server", "trace": tr, "t0": t0, "store": store, "side": fut}


def timing(res):
    tt = (res or {}).get("trace", {}).get("tt") or {}
    return " ".join(f"{k}={v:.1f}s" if isinstance(v, float) else f"{k}={v}" for k, v in tt.items())


def save_trace(q, res, remark=None):
    """질문 1건 = 1행 기록 (개인정보로 보이는 질문은 원문 · 해석을 비움)"""
    if not res or not res.get("store"):
        return
    tr = res["trace"]
    pii = has_pii(q)
    _write("""INSERT INTO hdp.srch_cnvrs_log (qstn_cn, srch_cnd_cn, srch_trgt_cd, slctn_mnbd_cd, anls_stts_cd, anls_cn, kywd_list, mnng_srch_cn,
                                           intg_list, grd_cn, slctn_list, ruse_yn, rmrk_cn, rspns_hr_ms)
              VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
           (None if pii else q[:1000], tr.get("srch_cnd_cn"), res.get("intent"), tr.get("slctn_mnbd_cd"), (tr.get("anls_stts_cd") or "")[:40],
            None if pii or tr.get("anls_cn") is None else json.dumps(tr["anls_cn"], ensure_ascii=False),
            tr.get("kywd_list"), json.dumps(tr["mnng_srch_cn"]) if tr.get("mnng_srch_cn") is not None else None, tr.get("intg_list"),
            json.dumps(tr["grd_cn"]) if tr.get("grd_cn") is not None else None, tr.get("slctn_list"), tr.get("ruse_yn", "N"),
            ((tr.get("rmrk_cn") or "") + (" · " + remark if remark else ""))[:500] or None, int((time.time() - res["t0"]) * 1000)))


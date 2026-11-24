"""임베딩 모델 비교 — 데이터셋 의미검색에 어떤 모델을 쓸지 고르기 위한 시험 (11/23)

DB·화면은 바꾸지 않음. 벡터는 파일(data/ai/embed_cache)에만 저장, 결과는 엑셀 한 장.

실행 (hdp-proto 폴더, 인터넷 필요):
  .\\.venv\\Scripts\\python -m tools.embed_compare                         3개 모델 비교 (공개 모델은 설치돼 있을 때만)
  .\\.venv\\Scripts\\python -m tools.embed_compare --local none            API 모델 2개만
  .\\.venv\\Scripts\\python -m tools.embed_compare --local nlpai-lab/KURE-v1   공개 모델을 다른 것으로

비교 모델
  ① gemini-embedding-2        Google, API (키: .env 의 LLM_API_KEY 또는 GEMINI_API_KEY), 3072차원
  ② nemotron-3.5-embed-1b     NVIDIA, API (키: NVIDIA_API_KEY), 2048차원 — 지금 '검색 임베딩' 업무 모델에 지정된 것
  ③ 공개 모델 (기본 BAAI/bge-m3) 이 PC에서 직접 돌림 — 외부 API 없음. 처음 한 번 설치 필요:
       .\\.venv\\Scripts\\pip install sentence-transformers     (torch 포함 약 2GB, 모델 파일 약 2GB 첫 실행 때 내려받음)

방법
  - 검색 문서 358건(제공 단위)마다 '데이터명 / 기관 / 주제 / 키워드 / 기간 / 설명'을 한 덩어리 글로 만들어 모델별 벡터
  - 검색어 20개 → 모델별로 가장 가까운 데이터셋 상위 10건. 같은 검색어의 지금 키워드 검색 상위 10건도 나란히
  - 채점(대략): 검색어마다 '정답으로 볼 데이터셋'을 데이터명 단어로 정해 두고, 상위 10건 중 몇 건이 맞는지
    · 결핵 · 국립암센터 암 은 의정원 인수 시험 정답(제공 코드) 그대로
    · 나머지는 제목 단어 기준이라 거친 기준 — 숫자보다 엑셀의 실제 목록을 눈으로 보는 게 우선
결과: data/ai/임베딩_비교_YYMMDD.xlsx
"""
import argparse
import hashlib
import json
import math
import re
import sys
import time
from datetime import date
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from common import config

OUT = Path(__file__).resolve().parent.parent / "data" / "ai"
CACHE = OUT / "embed_cache"

# (검색어, 정답 기준) — 정답 기준: 제공 코드 목록 또는 데이터명 정규식, None = 채점 안 함(눈으로만)
QUERIES = [
    ("결핵", ["CD003", "CD010", "DS-026", "1-1", "3-2", "7-13"]),
    ("국립암센터 암", ["DS-036", "k-24"]),
    ("심정지 환자 데이터", r"심장정지|심정지"),
    ("임산부 출산 자료", r"산모|임신|임산부|출산|분만|모자|신생아"),
    ("치매 환자 연구", r"치매"),
    ("대기오염이 건강에 미치는 영향", r"대기오염|환경"),
    ("당뇨병 환자 진료 기록", r"당뇨"),
    ("응급실 손상 환자", r"응급|손상"),
    ("우울증 정신건강 실태", r"정신|우울"),
    ("건강검진 결과", r"검진"),
    ("소아 호흡기 질환", r"소아|호흡"),
    ("예방접종 이력", r"예방접종|접종"),
    ("병원 전자의무기록 CDM", r"CDM|Baseline|CDW"),
    ("유전체 오믹스 데이터", r"유전체|오믹스|게놈|바이오뱅크|인체자원"),
    ("의료 영상 인공지능 학습", r"영상|AI|인공지능|학습용"),
    ("사망 원인 통계", r"사망"),
    ("국민건강영양조사", r"국민건강영양조사"),
    ("코로나19 확진자", r"코로나|COVID"),
    ("노인 낙상 골절", None),
    ("흡연 음주 생활습관", None),
]
TOPK = 10


def doc_text(r):
    """첫 줄 = 데이터명 — 실제 저장(ai.meta_store.embed_doc_text)과 같은 글"""
    from ai.meta_store import embed_doc_text
    return embed_doc_text(r)


def norm(v):
    s = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / s for x in v]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def h(t):
    return hashlib.sha1(t.encode("utf-8")).hexdigest()[:16]


class Api:
    def __init__(self, label, ep, step=64):
        self.label, self.ep, self.step = label, ep, step

    def embed(self, texts, kind):
        from ai import gateway as G
        return G.EMBED[self.ep["provider"]](self.ep, G._key(self.ep), texts, kind)


class Local:
    def __init__(self, name):
        from sentence_transformers import SentenceTransformer   # 설치 안 돼 있으면 ImportError
        self.label, self.m = name, SentenceTransformer(name)

    def embed(self, texts, kind):
        return [list(map(float, v)) for v in self.m.encode(texts, batch_size=8, normalize_embeddings=True, show_progress_bar=False)]


def cached_embed(model, texts, kind):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / (re.sub(r"[^\w.-]", "_", model.label) + f"_{kind}.json")
    store = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    todo = [t for t in dict.fromkeys(texts) if h(t) not in store]
    t0 = time.time()
    if todo:
        step = getattr(model, "step", 64)
        i = 0
        tries = 0
        while i < len(todo):
            part = todo[i:i + step]
            try:
                vecs = model.embed(part, kind)
            except Exception as e:  # noqa: BLE001
                m = str(e)
                if "429" in m and tries < 30:          # 무료 등급 분당 한도 — 기다렸다가 같은 묶음 다시 (받은 것은 파일에 저장돼 있음)
                    wait = int(re.search(r"retry in (\d+)", m).group(1)) + 2 if re.search(r"retry in (\d+)", m) else 62
                    tries += 1
                    print(f"    {model.label}: 사용 한도(429) — {wait}초 기다렸다 다시 ({tries}회째)", flush=True)
                    time.sleep(wait)
                    continue
                raise
            for t, v in zip(part, vecs):
                store[h(t)] = norm(v)
            f.write_text(json.dumps(store), encoding="utf-8")
            i += step
            print(f"    {model.label} {kind}: {min(i, len(todo))}/{len(todo)}", flush=True)
    return [store[h(t)] for t in texts], (time.time() - t0) if todo else None


def keyword_top(conn, q):
    rows = conn.execute("""SELECT s.offering_cd, h.score FROM srch.search_lv1(%s) h JOIN srch.search_doc s USING (offering_cd)
                           ORDER BY h.score DESC, s.title""", (q,)).fetchall()
    how = ""
    if not rows:
        rows = conn.execute("""SELECT s.offering_cd, h.score FROM srch.search_lv1(%s, TRUE) h JOIN srch.search_doc s USING (offering_cd)
                               ORDER BY h.score DESC, s.title""", (q,)).fetchall()
        how = "넓힘"
    return [r["offering_cd"] for r in rows], how


def is_hit(rule, d):
    if rule is None:
        return None
    if isinstance(rule, list):
        return d["offering_cd"] in rule
    return bool(re.search(rule, d["title"] or "", re.I))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", default="BAAI/bge-m3", help="공개 모델 이름 (none = 빼기)")
    ap.add_argument("--gemini-dims", type=int, default=3072)
    a = ap.parse_args()
    from ai import gateway as G
    conn = psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True)
    config.AI_TIMEOUT = 120
    docs = conn.execute("""SELECT offering_cd, title, org_nm, themes, keywords, period_txt, description_txt FROM srch.search_doc
                           ORDER BY offering_id""").fetchall()
    by_cd = {d["offering_cd"]: d for d in docs}
    texts = [doc_text(d) for d in docs]
    print(f"■ 검색 문서 {len(docs)}건 · 검색어 {len(QUERIES)}개")

    models = []
    gem_key = (getattr(config, "GEMINI_API_KEY", "") or "").strip()
    if gem_key:
        models.append(Api("gemini-embedding-2", {"provider": "gemini", "model_name": "gemini-embedding-2", "base_url": None,
                                                 "key_env": "GEMINI_API_KEY", "dims": a.gemini_dims}, step=20))
    else:
        print("  - gemini-embedding-2: .env 에 LLM_API_KEY / GEMINI_API_KEY 가 없어 뺌")
    ep = conn.execute(G.EP_SQL + " WHERE endpoint_cd = 'nv:nemotron-3.5-embed-1b'").fetchone()
    models.append(Api("nemotron-3.5-embed-1b", ep or {"provider": "nvidia", "model_name": "nvidia/nemotron-3.5-embed-1b",
                                                      "base_url": None, "key_env": "NVIDIA_API_KEY"}))
    if a.local.lower() != "none":
        try:
            print(f"  - 공개 모델 {a.local} 불러오는 중 (처음이면 내려받기 몇 분)…")
            models.append(Local(a.local))
        except ImportError:
            print("  - 공개 모델: sentence-transformers 가 설치돼 있지 않아 뺌. 넣으려면:\n"
                  "      .\\.venv\\Scripts\\pip install sentence-transformers   후 다시 실행")
        except Exception as e:  # noqa: BLE001
            print(f"  - 공개 모델 {a.local}: 불러오기 실패로 뺌 ({str(e)[:150]})")

    res = {}          # model → {"doc_s", "q_ms", "err", "tops": {q: [cd]}}
    for m in models:
        print(f"■ {m.label}")
        r = {"doc_s": None, "q_ms": None, "err": "", "tops": {}, "dims": None}
        try:
            dv, t_doc = cached_embed(m, texts, "passage")
            r["doc_s"], r["dims"] = t_doc, len(dv[0])
            t0 = time.time()
            qv, _ = cached_embed(m, [q for q, _ in QUERIES], "query")
            r["q_ms"] = round((time.time() - t0) * 1000 / len(QUERIES))
            for (q, _), v in zip(QUERIES, qv):
                sims = sorted(((dot(v, d), docs[i]["offering_cd"]) for i, d in enumerate(dv)), reverse=True)[:TOPK]
                r["tops"][q] = [(cd, round(s, 3)) for s, cd in sims]
        except Exception as e:  # noqa: BLE001
            r["err"] = str(e)[:300]
            print(f"  ! 실패: {r['err']}")
        res[m.label] = r

    kw = {q: keyword_top(conn, q) for q, _ in QUERIES}

    # ---------------- 엑셀
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    OUT.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active; ws.title = "요약"
    GRAY = PatternFill("solid", fgColor="D9D9D9"); OK = PatternFill("solid", fgColor="E2EFDA"); NEW = PatternFill("solid", fgColor="FFF2CC")
    labels = ["키워드 검색(지금)"] + list(res)
    ws.append(["항목"] + labels)
    scored = [(q, rule) for q, rule in QUERIES if rule is not None]

    def p_at(lst, rule):
        top = [by_cd[c] for c in lst[:TOPK] if c in by_cd]
        return sum(1 for d in top if is_hit(rule, d)) / TOPK if top else 0

    def first_hit(lst, rule):
        for i, c in enumerate(lst[:TOPK], 1):
            if c in by_cd and is_hit(rule, by_cd[c]):
                return i
        return None
    rows = {"벡터 차원": [None], "문서 358건 임베딩 시간(초, 처음 1회)": [None], "검색어 1개 임베딩(ms)": [None], "오류": [""],
            f"상위 {TOPK}건 중 맞는 비율 (채점 {len(scored)}개 평균)": [round(sum(p_at(kw[q][0], r) for q, r in scored) / len(scored), 2)],
            f"첫 정답이 상위 {TOPK}건 안에 든 검색어 수": [sum(1 for q, r in scored if first_hit(kw[q][0], r))],
            "키워드 결과가 0건인 검색어 수": [sum(1 for q, _ in QUERIES if not kw[q][0])]}
    for lab, r in res.items():
        tops = {q: [c for c, _ in v] for q, v in r["tops"].items()}
        rows["벡터 차원"].append(r["dims"])
        rows["문서 358건 임베딩 시간(초, 처음 1회)"].append(round(r["doc_s"], 1) if r["doc_s"] else ("-" if r["err"] else "캐시 사용"))
        rows["검색어 1개 임베딩(ms)"].append(r["q_ms"])
        rows["오류"].append(r["err"])
        k = f"상위 {TOPK}건 중 맞는 비율 (채점 {len(scored)}개 평균)"
        rows[k].append(round(sum(p_at(tops.get(q, []), rr) for q, rr in scored) / len(scored), 2) if tops else None)
        rows[f"첫 정답이 상위 {TOPK}건 안에 든 검색어 수"].append(sum(1 for q, rr in scored if first_hit(tops.get(q, []), rr)) if tops else None)
        rows["키워드 결과가 0건인 검색어 수"].append("-")
    for k, v in rows.items():
        ws.append([k] + v)
    ws.append([])
    ws.append(["읽는 법"])
    for line in ["채점은 대략 기준: 결핵 · 국립암센터 암은 의정원 인수 시험 정답, 나머지는 '데이터명에 이 단어가 있으면 정답'으로 봄",
                 "의미검색은 키워드 검색을 대신하는 게 아니라 '키워드에 안 걸리는 것을 더 찾아 주는' 용도 — '검색어별' 시트의 노란 칸(키워드 결과에 없던 새 결과)을 눈으로 확인",
                 "점수(유사도)는 모델마다 눈금이 달라 모델끼리 숫자를 비교하지 말 것"]:
        ws.append([line])

    ws2 = wb.create_sheet("검색어별")
    ws2.append(["검색어", "정답 기준", "순위"] + labels)
    for q, rule in QUERIES:
        kl, how = kw[q]
        rule_txt = "인수 시험 정답 " + ", ".join(rule) if isinstance(rule, list) else (f"데이터명에 /{rule}/" if rule else "채점 안 함")
        for i in range(TOPK):
            row = [q if i == 0 else "", rule_txt if i == 0 else "", i + 1]
            fills = [None, None, None]
            c = kl[i] if i < len(kl) else None
            row.append(f"{by_cd[c]['title']} ({by_cd[c]['org_nm']})" + (" [넓힘]" if how and i == 0 else "") if c else "")
            fills.append(OK if c and is_hit(rule, by_cd[c]) else None)
            for lab in res:
                t = res[lab]["tops"].get(q, [])
                if i < len(t):
                    cd, s = t[i]
                    d = by_cd[cd]
                    row.append(f"{d['title']} ({d['org_nm']}) · {s}")
                    fills.append(OK if is_hit(rule, d) else (NEW if cd not in kl else None))
                else:
                    row.append(""); fills.append(None)
            ws2.append(row)
            for j, f in enumerate(fills, 1):
                if f:
                    ws2.cell(ws2.max_row, j).fill = f
        ws2.append([])
    for w in (ws, ws2):
        for c in w[1]:
            c.font = Font(bold=True); c.fill = GRAY
    ws.column_dimensions["A"].width = 46
    for col in "BCDE":
        ws.column_dimensions[col].width = 24
    for col, wd in zip("ABCDEFG", [22, 30, 6, 44, 44, 44, 44]):
        ws2.column_dimensions[col].width = wd
    for row in ws2.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=c.column >= 4)
    ws2.freeze_panes = "D2"
    ws3 = wb.create_sheet("색 설명")
    ws3.append(["초록 칸", "정답 기준에 맞는 데이터셋"]); ws3["A1"].fill = OK
    ws3.append(["노란 칸", "키워드 검색 결과에는 없던데, 의미검색이 새로 찾은 데이터셋 (맞는지 눈으로 확인)"]); ws3["A2"].fill = NEW
    ws3.column_dimensions["B"].width = 80
    f = OUT / f"임베딩_비교_{date.today():%y%m%d}.xlsx"
    wb.save(f)
    print(f"■ 결과: {f}")
    for k, v in rows.items():
        print(f"  {k}: " + " · ".join(f"{lab} {x}" for lab, x in zip(labels, v)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

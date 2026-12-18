"""데이터셋 상세의 '관련 데이터셋' (D-18) — 최대 3건, 비슷한 것이 없으면 0건 (12/4 규칙 확정)

점수 = 임베딩(의미) 유사도 + 0.2 × 글자 유사도 + 주제 · 질환 보정
  - 글자 유사도: 데이터명 · 키워드 · 설명의 글자 두 개 단위 TF-IDF 코사인
    (비중을 낮춘 이유: 같은 기관 데이터는 설명 양식이 같아 글자만 많이 겹침)
  - 겹치는 주제 1개당 +0.03 (최대 2개) — 많은 데이터에 붙는 흔한 주제(건강검진·조사, 청구·보험·사망)는 +0.01
  - 둘 다 질환이 있으면 같을 때 +0.08, 다를 때 -0.08
  - 질환 없는 일반 데이터(자격 · 조사 등)에서 특정 질환 데이터로는 -0.05
보여 주는 기준
  - 점수 0.85 이상이면 보여 줌
  - 0.80~0.85는 1위와 0.08 이내이고, 겹치는 주제 · 질환 · 키워드가 하나라도 있을 때만
  - 0.80 미만은 보여 주지 않음 → 비슷한 데이터가 없으면 3건을 억지로 채우지 않음
다양성: 같은 묶음(자료집의 연도판 등) 제외 · 이름이 같으면 한 건만 · 한 기관 최대 2건
임베딩이 없는 데이터셋은 예전 글자 유사도 방식(related_text)으로 대신함

숫자는 아래 설정값 — 20개로 맞추고 처음 보는 30개 두 번(seed 1204, 2)으로 검증함
  (batch.related_compare --check, 맞음 70~73% · 애매 20% · 틀림 7~10%)
  운영하며 데이터가 늘면 다시 볼 수 있게 한곳에 모아 둠
검색용 테이블(srch.search_doc)이 바뀔 때만 다시 계산 (프로세스 안 캐시)
"""
import math
import re
from collections import Counter

# ── 설정값 ──
W_TEXT = 0.20            # 글자 유사도 비중
THEME_BONUS = 0.03       # 겹치는 주제 1개당
THEME_BONUS_GENERIC = 0.01
GENERIC_THEME = {"건강검진·조사", "청구·보험·사망"}
DISEASE_SAME, DISEASE_DIFF = 0.08, -0.08
GENERAL_TO_DISEASE = -0.05
SHOW_ALWAYS = 0.85       # 이 점수 이상이면 보여 줌
FLOOR = 0.80             # 이 점수 미만은 보여 주지 않음
GAP = 0.08               # FLOOR~SHOW_ALWAYS 구간은 1위와 이만큼 이내일 때만
LIMIT, ORG_CAP = 3, 2

_cache = {"sig": None, "docs": None}
_DISEASE = re.compile(r"(?:위|간|폐|대장|유방|갑상선|췌장|전립선|자궁경부|자궁|난소|담낭|담도|식도|방광|혈액|소아|신장)암|당뇨|결핵|치매|뇌졸중|심혈관|심장|고혈압|콩팥|간질환|폐질환|천식|COPD|정신|우울|감염|코로나|장기이식|희귀", re.I)
_GENERIC = {"데이터", "자료", "정보", "라이브러리", "임상", "공공", "환자", "db", "레지스트리", "코호트", "특화", "기본", "표본형", "맞춤형"}


def _norm_title(t):
    """연도 · 기간 표기와 기호를 뺀 이름 — 'OO DB(2022)' · 'OO DB(2009~2020)' · 'OO DB' 를 같은 데이터로 (12/9)"""
    t = re.sub(r"\d{4}\s*년?", "", (t or "").lower())
    return re.sub(r"[^0-9a-z가-힣]", "", t)


SERIES_MAX = 25   # 상위 데이터셋 아래 자식이 이보다 많으면 '연도판 묶음'이 아니라 우산 묶음(예: 의료데이터중심병원 전체) — 같은 묶음으로 보지 않음 (12/9)


def _words(t):
    return {w for w in re.findall(r"[가-힣a-zA-Z]{2,}", (t or "").lower()) if w not in _GENERIC}


def _grams(s):
    s = re.sub(r"[^0-9a-z가-힣]", "", (s or "").lower())
    return [s[i:i + 2] for i in range(len(s) - 1)]


def _unit(v):
    if v is None:
        return None
    if isinstance(v, str):                      # pgvector 어댑터가 없을 때 '[0.1,0.2,...]' 문자열로 옴
        v = [float(x) for x in v.strip("[]").split(",") if x]
    v = list(v)
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _load(conn):
    sig = conn.execute("SELECT count(*) n, max(updt_dt) t FROM hdp.srch_doc").fetchone()
    sig = (sig["n"], sig["t"])
    if _cache["sig"] == sig:
        return _cache["docs"]
    rows = conn.execute("""
        SELECT s.pvsn_sn offering_id, s.datst_sn dataset_id, s.ttl title, s.inst_sn org_id, s.inst_nm org_nm, s.thss_cnt paper_cnt, (s.clct_bgng_yr)::int temporal_start, (s.clct_end_yr)::int temporal_end, s.trpr_cnt persons, s.hlth_tpc_list themes, s.kywd_list keywords, s.expln_cn description_txt,
               s.embd_vctr embedding, coalesce(d.up_datst_sn, d.datst_sn) series_id
          FROM hdp.srch_doc s JOIN hdp.mtdt_datst d ON d.datst_sn = s.datst_sn
         WHERE d.oper_stts_cd = '운영'""").fetchall()
    bags = [Counter(_grams(r["title"]) * 3 + _grams(" ".join(r["keywords"] or [])) * 2 + _grams(r["description_txt"])) for r in rows]
    df = Counter(g for b in bags for g in b)
    n = len(rows) or 1
    for r, b in zip(rows, bags):
        v = {g: c * math.log(n / df[g]) for g, c in b.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1
        r["vec"] = {g: x / norm for g, x in v.items()}
        r["name_key"] = _norm_title(r["title"])
        r["words"] = _words(r["title"])
        r["theme_set"] = set(r["themes"] or [])
        r["disease"] = {m.group(0).upper() if m.group(0).isascii() else m.group(0) for m in _DISEASE.finditer(r["title"] or "")}
        r["cancer"] = "암" in (r["title"] or "")
        r["kw"] = {k.strip().lower() for k in (r["keywords"] or []) if k and len(k.strip()) >= 2}
        r["unit"] = _unit(r.pop("embedding"))
    size = Counter(r["series_id"] for r in rows)
    for r in rows:                                   # 우산 묶음(자식이 많은 상위 데이터셋)은 묶음으로 보지 않고 자기 자신만 (12/9: 의데중 전체가 한 묶음으로 잡혀 서로 관련 데이터셋에서 빠지던 문제)
        if size[r["series_id"]] > SERIES_MAX:
            r["series_id"] = ("self", r["dataset_id"])
    _cache.update(sig=sig, docs=rows)
    return rows


def _cos(a, b):
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(k, 0.0) for k, x in a.items())


def _pick(scored, limit):
    out, names, series, orgs = [], set(), set(), Counter()
    for s, r in scored:
        if r["name_key"] in names or r["series_id"] in series or orgs[r["org_id"]] >= ORG_CAP:
            continue
        names.add(r["name_key"]); series.add(r["series_id"]); orgs[r["org_id"]] += 1
        out.append((s, r))
        if len(out) == limit:
            break
    return out


def reason(me, r):
    """화면 · 제안 자료용 연결 이유 — 겹치는 주제 · 질환 · 키워드"""
    parts = []
    th = me["theme_set"] & r["theme_set"]
    if th:
        parts.append("같은 주제: " + ", ".join(sorted(th)))
    dz = me["disease"] & r["disease"]
    if dz:
        parts.append("같은 질환: " + ", ".join(sorted(dz)))
    kw = sorted(me["kw"] & r["kw"])
    if kw:
        parts.append("공통 키워드: " + ", ".join(kw[:3]))
    return " · ".join(parts) or "설명 내용이 비슷함"


def scored(conn, offering_id, limit=LIMIT):
    """[(점수, 데이터셋 행)] — 위 규칙대로 고른 최대 limit 건"""
    docs = _load(conn)
    me = next((r for r in docs if r["offering_id"] == offering_id), None)
    if not me:
        return []
    if not me["unit"]:
        return [(None, r) for r in related_text(conn, offering_id, limit)]
    sc = []
    for r in docs:
        if r["offering_id"] == offering_id or r["series_id"] == me["series_id"] or not r["unit"]:
            continue
        th = me["theme_set"] & r["theme_set"]
        dz = me["disease"] & r["disease"]
        s = sum(x * y for x, y in zip(me["unit"], r["unit"])) + W_TEXT * _cos(me["vec"], r["vec"])
        s += sum(THEME_BONUS_GENERIC if t in GENERIC_THEME else THEME_BONUS for t in sorted(th)[:2])
        if me["disease"] and r["disease"]:
            s += DISEASE_SAME if dz else DISEASE_DIFF
        elif r["disease"] and not me["disease"]:
            s += GENERAL_TO_DISEASE
        if s < SHOW_ALWAYS and not (th or dz or (me["kw"] & r["kw"])):
            continue
        sc.append((s, r))
    if not sc:
        return []
    best = max(x[0] for x in sc)
    sc = [x for x in sc if x[0] >= SHOW_ALWAYS or (x[0] >= FLOOR and x[0] >= best - GAP)]
    sc.sort(key=lambda x: (-x[0], -(x[1]["paper_cnt"] or 0), x[1]["title"] or ""))
    return _pick(sc, limit)


def related(conn, offering_id, limit=LIMIT):
    return [r for _, r in scored(conn, offering_id, limit)]


def related_text(conn, offering_id, limit=LIMIT, min_score=0.12):
    """예전(12/3) 글자 유사도 방식 — 임베딩이 없는 데이터셋용, 비교표의 (나)"""
    docs = _load(conn)
    me = next((r for r in docs if r["offering_id"] == offering_id), None)
    if not me:
        return []
    sc = []
    for r in docs:
        if r["offering_id"] == offering_id or r["series_id"] == me["series_id"]:
            continue
        s = _cos(me["vec"], r["vec"])
        s += 0.1 * min(2, len(me["theme_set"] & r["theme_set"]))
        s += 0.15 if me["words"] & r["words"] else 0
        if me["disease"] and r["disease"]:
            s = s + 0.3 if me["disease"] & r["disease"] else s * 0.5
        elif me["cancer"] and r["cancer"]:
            s += 0.1
        if s >= min_score:
            sc.append((s, r))
    sc.sort(key=lambda x: (-x[0], -(x[1]["paper_cnt"] or 0), x[1]["title"] or ""))
    return [r for _, r in _pick(sc, limit)]

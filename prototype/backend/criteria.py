"""조건(포함·제외·결과변수 등) 공통 처리 - 코호트 탐색·연구 설계·AI 해석이 함께 쓴다.

조건 1개(item) 형식
  {"domain": "Condition"|"Measurement"|"Drug"|"Procedure"|"Visit",
   "concept_id": int,
   "descendants": bool,            # 하위 개념 포함 (계열 개념은 항상 포함)
   "min_count": int,               # n회 이상 (기본 1)
   "value_min": num, "value_max": num,   # 검사값 범위 (검사만)
   "min_days": int,                # 총 처방일수 n일 이상 (약품만)
   "window": {"dir": "before"|"after", "days": int}}   # 인덱스일 기준 기간 (연구 설계만)

원칙: 조건은 반드시 표준 개념(concept_id)으로 저장한다. 병원 Agent가 같은 기준으로 집계하고,
      포털이 '없는 코드'·'병원별 적용 가능성'을 기계적으로 검증할 수 있게 하기 위함.
"""
import copy

DOMAINS = ("Condition", "Measurement", "Drug", "Procedure", "Visit")
DOMAIN_KOR = {"Condition": "진단", "Measurement": "검사", "Drug": "약품", "Procedure": "처치·시술", "Visit": "방문"}
OUTCOME_DOMAINS = ("Condition", "Procedure", "Visit")


# ------------------------------------------------------------------ 어휘 조회
# v0.3: 표준 개념은 cmm.code_value 의 코드 그룹 OMOP_CONCEPT (code = concept_id). 상하위는 상위 코드 칸 → 재귀로 펼침
CONCEPT_SQL = """SELECT c.cd::bigint concept_id, c.cd_nm concept_name, coalesce(c.indct_nm, c.cd_nm) concept_kor,
       c.dmn_cd domain_id, NULL::text vocabulary_id, c.jgmt_word_list[1] concept_code, c.unit_nm unit,
       CASE WHEN (c.bndl_yn = 'Y') THEN '계열' ELSE '개별' END concept_class, coalesce(c.jgmt_word_list, '{}') source_codes,
       coalesce(c.synm_list, '{}') synonyms, c.cd_sn code_value_id, c.up_cd_sn parent_code_value_id
FROM hdp.com_cd c JOIN hdp.com_cd_group s ON s.cd_group_sn = c.cd_group_sn AND s.cd_group_cd = 'OMOP_CONCEPT'"""


def ancestors(conn):
    """(상위, 하위, 단계) 전체 — 자기 자신은 단계 0. v0.2 tb_concept_ancestor 와 같은 모양"""
    return conn.execute("""WITH RECURSIVE c AS (
                             SELECT v.cd_sn id, v.up_cd_sn pid, v.cd::bigint cid FROM hdp.com_cd v
                             JOIN hdp.com_cd_group s ON s.cd_group_sn = v.cd_group_sn AND s.cd_group_cd = 'OMOP_CONCEPT'),
                           a AS (SELECT id, id did, cid a, cid d, 0 levels FROM c
                                 UNION ALL SELECT p.id, a.did, p.cid, a.d, a.levels + 1 FROM a JOIN c x ON x.id = a.id JOIN c p ON p.id = x.pid)
                           SELECT a ancestor_concept_id, d descendant_concept_id, levels FROM a""").fetchall()


def _child_cnt(anc):
    n = {}
    for r in anc:
        n[r["ancestor_concept_id"]] = n.get(r["ancestor_concept_id"], -1) + 1
    return n


def concept_map(conn):
    cc = _child_cnt(ancestors(conn))
    rows = conn.execute(CONCEPT_SQL + " WHERE c.dmn_cd = ANY(%s)", (list(DOMAINS),)).fetchall()
    return {r["concept_id"]: {**r, "child_cnt": cc.get(r["concept_id"], 0)} for r in rows}


def descendants(conn, ids):
    """{개념: [자기 자신 + 하위 개념들]}"""
    out = {i: [i] for i in ids}
    for r in ancestors(conn):
        if r["ancestor_concept_id"] in out and r["levels"] > 0:
            out[r["ancestor_concept_id"]].append(r["descendant_concept_id"])
    return out


def availability(conn):
    """개념별 병원 보유 현황 — 11/18 결정(#16): 병원별 개념 요약(conceptSummary)은 저장하지 않음 (Achilles 연구 후 결정).
    그동안은 빈 값. 실제 병원별 건수는 '모수 확인'(코호트 질의)으로 확인"""
    return {}


def search(conn, q="", domains=None, limit=30):
    """개념 검색: 한글명·영문명·동의어·원천코드(KCD/LOINC/ATC). 결과마다 병원 보유 현황 포함."""
    q = (q or "").strip()
    doms = [d for d in (domains or DOMAINS) if d in DOMAINS]
    anc = ancestors(conn)
    cc = _child_cnt(anc)
    kor = {r["concept_id"]: r["concept_kor"] for r in conn.execute(CONCEPT_SQL).fetchall()}
    parent = {r["descendant_concept_id"]: kor.get(r["ancestor_concept_id"]) for r in anc if r["levels"] == 1}
    rows = conn.execute(f"""
        SELECT * FROM (SELECT c.concept_id, c.concept_name, c.concept_kor, c.domain_id, c.vocabulary_id, c.concept_code, c.unit,
               c.concept_class, c.source_codes, c.synonyms,
               CASE WHEN %(q)s = '' THEN 0
                    WHEN lower(c.concept_kor) = lower(%(q)s) OR EXISTS (SELECT 1 FROM unnest(c.synonyms) s WHERE lower(s) = lower(%(q)s)) THEN 100
                    WHEN EXISTS (SELECT 1 FROM unnest(c.source_codes) s WHERE upper(s) = upper(%(q)s)) THEN 95
                    WHEN c.concept_kor ILIKE %(pre)s THEN 80
                    WHEN EXISTS (SELECT 1 FROM unnest(c.source_codes) s WHERE s ILIKE %(pre)s) THEN 70
                    WHEN EXISTS (SELECT 1 FROM unnest(c.synonyms) s WHERE s ILIKE %(pre)s) THEN 65
                    WHEN c.concept_kor ILIKE %(like)s OR EXISTS (SELECT 1 FROM unnest(c.synonyms) s WHERE s ILIKE %(like)s) THEN 50
                    WHEN c.concept_name ILIKE %(like)s THEN 40
                    ELSE 0 END AS rank
        FROM ({CONCEPT_SQL}) c
        WHERE c.domain_id = ANY(%(d)s)) x""", {"q": q, "pre": f"{q}%", "like": f"%{q}%", "d": doms}).fetchall()
    av = availability(conn)
    out = []
    for r in rows:
        if q and not r["rank"]:
            continue
        a = av.get(r["concept_id"], {"org_cnt": 0, "persons": 0, "orgs": []})
        out.append({**r, "child_cnt": cc.get(r["concept_id"], 0), "parent_kor": parent.get(r["concept_id"]), "avail": a})
    if q:
        out.sort(key=lambda r: (-r["rank"], -r["avail"]["persons"], r["concept_kor"]))
    else:   # 검색어 없으면: 영역별로 병원 데이터가 많은 순
        out.sort(key=lambda r: (DOMAINS.index(r["domain_id"]), r["concept_class"] != "계열", -r["avail"]["persons"]))
    return out[:limit]


# ------------------------------------------------------------------ 검증·정규화
def _num(v):
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def clean_item(it, cmap, where, warn, allow_window=False, domains=DOMAINS):
    """조건 1개 검증·정규화. 문제가 있으면 warn 에 기록하고 고치거나(None 반환 시) 뺀다."""
    if not isinstance(it, dict):
        return None
    try:
        cid = int(it.get("concept_id"))
    except (TypeError, ValueError):
        cid = -1
    c = cmap.get(cid)
    if not c:
        warn.append({"level": "error", "msg": f"{where}: 표준 어휘에 없는 코드({it.get('concept_id')})를 뺐습니다"})
        return None
    if c["domain_id"] not in domains:
        warn.append({"level": "error", "msg": f"{where}: {c['concept_kor']}({DOMAIN_KOR[c['domain_id']]})는 여기에 쓸 수 없어 뺐습니다"})
        return None
    if it.get("domain") and it["domain"] != c["domain_id"]:
        warn.append({"level": "warn", "msg": f"{where}: {c['concept_kor']} 영역을 {DOMAIN_KOR[c['domain_id']]}(으)로 바로잡았습니다"})
    x = {"domain": c["domain_id"], "concept_id": cid}
    if c["child_cnt"]:
        x["descendants"] = True if c["concept_class"] == "계열" else bool(it.get("descendants", True))
    if c["domain_id"] == "Measurement":
        lo, hi = _num(it.get("value_min")), _num(it.get("value_max"))
        op, v = it.get("op"), _num(it.get("value"))          # 이전 형식(op/value) 호환
        if v is not None and op in (">=", ">"):
            lo = v if lo is None else lo
        elif v is not None and op in ("<=", "<"):
            hi = v if hi is None else hi
        elif v is not None and op == "=":
            lo, hi = v, v
        if lo is not None and hi is not None and lo > hi:
            lo, hi = hi, lo
            warn.append({"level": "warn", "msg": f"{where}: {c['concept_kor']} 값 범위의 최소·최대를 바꿨습니다"})
        if lo is not None:
            x["value_min"] = lo
        if hi is not None:
            x["value_max"] = hi
    if c["domain_id"] == "Drug" and it.get("min_days"):
        try:
            n = int(it["min_days"])
            if n > 0:
                x["min_days"] = min(n, 7300)
        except (TypeError, ValueError):
            pass
    try:
        n = int(it.get("min_count") or 1)
        if n > 1:
            x["min_count"] = min(n, 100)
    except (TypeError, ValueError):
        pass
    w = it.get("window")
    if w:
        if not allow_window:
            warn.append({"level": "warn", "msg": f"{where}: '인덱스일 기준 기간'은 연구 설계에서만 쓸 수 있어 뺐습니다"})
        elif w.get("dir") in ("before", "after"):
            try:
                x["window"] = {"dir": w["dir"], "days": max(1, min(int(w.get("days") or 365), 3650))}
            except (TypeError, ValueError):
                pass
    return x


def clean_list(items, cmap, where, warn, allow_window=False, domains=DOMAINS):
    out = []
    for it in items or []:
        x = clean_item(it, cmap, where, warn, allow_window, domains)
        if x:
            out.append(x)
    return out


def item_name(it, cmap):
    if not it:
        return "-"
    c = cmap.get(it.get("concept_id"))
    if not c:
        return f'?{it.get("concept_id")}'
    nm = c["concept_kor"]
    if c["child_cnt"] and c["concept_class"] != "계열":
        nm += " (하위 포함)" if it.get("descendants", True) else " (해당 코드만)"
    u = c.get("unit") or ""
    lo, hi = it.get("value_min"), it.get("value_max")
    if lo is None and hi is None and it.get("value") is not None:   # 이전 형식
        nm += f' {it.get("op", ">=")} {it["value"]:g}{u}'
    elif lo is not None and hi is not None:
        nm += f" {lo:g}~{hi:g}{u}"
    elif lo is not None:
        nm += f" ≥ {lo:g}{u}"
    elif hi is not None:
        nm += f" ≤ {hi:g}{u}"
    if it.get("min_count", 1) > 1:
        nm += f' {it["min_count"]}회 이상'
    if it.get("min_days"):
        nm += f' 총 {it["min_days"]}일 이상 처방'
    w = it.get("window")
    if w:
        nm += f' (인덱스일 {"전" if w["dir"] == "before" else "후"} {w["days"]}일 이내)'
    return nm


def crit_text(crit, cmap):
    parts = []
    if crit.get("gender"):
        parts.append({"M": "남성", "F": "여성"}[crit["gender"]])
    if crit.get("age_min") is not None or crit.get("age_max") is not None:
        parts.append(f'{crit.get("age_min") if crit.get("age_min") is not None else ""}~{crit.get("age_max") if crit.get("age_max") is not None else ""}세')
    if crit.get("include"):
        parts.append("포함: " + ", ".join(item_name(i, cmap) for i in crit["include"]))
    if crit.get("exclude"):
        parts.append("제외: " + ", ".join(item_name(i, cmap) for i in crit["exclude"]))
    return " / ".join(parts) or "조건 없음"


# ------------------------------------------------------------------ Agent 로 보내기 전 확장 (하위 개념 포함)
def expand(conn, crit: dict) -> dict:
    """descendants 가 켜진 조건을 실제 코드 목록(concept_ids)으로 펼친다. Agent는 목록만 보고 집계한다."""
    c = copy.deepcopy(crit)
    items = list(c.get("include") or []) + list(c.get("exclude") or [])
    items += [x for x in (c.get("index_item"), c.get("outcome")) if x]
    need = [int(i["concept_id"]) for i in items if i.get("descendants", True)]
    dmap = descendants(conn, need) if need else {}
    for i in items:
        cid = int(i["concept_id"])
        i["concept_ids"] = dmap.get(cid, [cid]) if i.get("descendants", True) else [cid]
    return c


# ------------------------------------------------------------------ AI 프롬프트용
ITEM_SCHEMA = """item = {"domain": "Condition"|"Measurement"|"Drug"|"Procedure"|"Visit", "concept_id": int,
        "descendants"?: bool  (하위 개념 포함, 기본 true),
        "min_count"?: int     ("2회 이상 진단" 등),
        "value_min"?: number, "value_max"?: number   (검사값 범위, 검사만. 예: HbA1c 7.0 이상 → value_min 7.0),
        "min_days"?: int      (총 처방일수, 약품만. 예: "90일 이상 복용" → 90),
        "window"?: {"dir": "before"|"after", "days": int}  (인덱스일 기준 기간, 연구 설계에서만)}"""


def concept_lines(cmap):
    """AI에 줄 개념 목록 (계열 개념 표시 · 원천코드 포함)"""
    order = sorted(cmap.values(), key=lambda c: (DOMAINS.index(c["domain_id"]), c["concept_class"] != "계열", c["concept_kor"]))
    return "\n".join(f'- {c["concept_id"]} | {DOMAIN_KOR[c["domain_id"]]} | {c["concept_kor"]} | {c["concept_name"]}'
                     f' | {",".join(c["source_codes"] or [])}' + (" | 계열(하위 포함)" if c["concept_class"] == "계열" else "")
                     + (f' | 단위 {c["unit"]}' if c.get("unit") else "") for c in order)

"""SFR-013 비교군·대조군 기반 코호트 설계.

  ① 연구 의도(자연어, 코호트 탐색 조건이 있으면 함께) → AI가 설계 JSON 생성
  ② 검증·보정(가드레일): 없는 개념 제거, 결과변수 분리, 두 군 중복 방지, 인덱스일(관찰 시작) 기본값, 시점 편향 경고
  ③ 적용 가능성 검증: 병원별 메타데이터(데이터셋 개념 요약·기간)에 설계의 개념이 실제로 있는지
  ④ 규모·분포 사전검증: 병원 Agent가 군별 대상자 수·성별·연령·결과 발생 수를 집계(10명 미만 억제)

용어 (RFP 기준): 기준군(대조군) = reference_group, 비교군 = comparison_group
"""
import copy
import re
import json

from prototype.backend import criteria as CR

MIN_GROUP = 100          # 군별 최소 표본(프로토타입 기준값)
MIN_EVENTS = 10          # 군별 최소 결과 발생 수
MAX_RATIO = 5.0          # 두 군 크기 비율 경고 기준
DIST_GAP = 0.15          # 성별·고령 비율 차이 경고 기준(15%p)
DEFAULT_FOLLOWUP = 1825  # 기본 관찰기간 5년

GROUPS = [("reference_group", "기준군(대조군)"), ("comparison_group", "비교군")]
DOMAINS = CR.DOMAINS
DOMAIN_KOR = CR.DOMAIN_KOR

EXAMPLES = [
    "제2형 당뇨병 환자에서 메트포르민 복용군과 비복용군의 심근경색 발생 위험 비교",
    "50세 이상 고혈압 환자 중 아토르바스타틴 복용 여부에 따른 뇌졸중 발생 비교",
    "당뇨 환자에서 HbA1c 7.0 이상 군과 미만 군의 만성 콩팥병 발생 비교",
]


# ------------------------------------------------------------------ 공통
concept_map = CR.concept_map
item_name = CR.item_name


def _names(items, cmap):
    return [item_name(i, cmap) for i in items or []]


def empty_design():
    return {"title": "", "objective": "", "design_type": "후향적 코호트",
            "population": {"gender": None, "age_min": None, "age_max": None, "period": {}, "include": [], "exclude": []},
            "reference_group": {"label": "기준군(대조군)", "include": [], "exclude": [], "index_item": None},
            "comparison_group": {"label": "비교군", "include": [], "exclude": [], "index_item": None},
            "outcome": None, "followup_days": DEFAULT_FOLLOWUP, "exclude_prior_outcome": True,
            "covariates": ["나이", "성별"], "rationale": ""}


# ------------------------------------------------------------------ ① AI 설계 생성
DESIGN_SYSTEM = """당신은 보건의료 빅데이터 연구 설계 전문가입니다. 연구자의 연구 의도를 OMOP CDM 기반 후향적 코호트 설계로 구조화합니다.
규칙:
- 반드시 아래 스키마의 JSON 하나만 출력하세요. 설명 문장, 코드블록 금지.
- concept_id 는 제공된 '사용 가능 개념 목록'의 값만 쓰세요. 목록에 없는 개념이 필요하면 넣지 말고 notes 에 적으세요.
- comparison_group(비교군)은 관심 노출이 있는 군, reference_group(기준군=대조군)은 비교 기준이 되는 군입니다.
- 두 군은 겹치면 안 됩니다. 예) 비교군 include 약품 X ↔ 기준군 exclude 약품 X. 검사값 기준이면 비교군 >= 값, 기준군 < 값.
- 결과변수(outcome)는 선정 조건(include/exclude)에 넣지 마세요. 결과변수 기왕력 제외는 exclude_prior_outcome=true 로 표현합니다.
- 코호트 탐색 조건이 주어지면 그것을 공통 대상(population)으로 우선 반영하세요.
- 연구 의도가 약 계열·질환군을 말하면 '계열' 개념을 쓰세요 (예: "스타틴 복용" → 스타틴 계열, "당뇨병 전체" → 당뇨병(계열)).
- 횟수·처방일수·검사값 범위·인덱스일 전후 기간이 언급되면 item 의 min_count / min_days / value_min·value_max / window 로 표현하세요.
  예) "인덱스일 전 1년 내 심근경색 병력 제외" → exclude 에 {"domain":"Condition","concept_id":..,"window":{"dir":"before","days":365}}
- 결과변수는 진단·처치·방문(입원 등) 개념 중 하나입니다.
- 모든 텍스트 값은 한국어로 쓰세요. rationale 에는 두 군을 이렇게 나눈 이유(비교 논리)를 2~3문장으로 쓰세요.
스키마:
{"title": str, "objective": str, "design_type": "후향적 코호트",
 "population": {"gender": "M"|"F"|null, "age_min": int|null, "age_max": int|null,
                "period": {"from": "YYYY-MM-DD"|null, "to": "YYYY-MM-DD"|null}, "include": [item], "exclude": [item]},
 "reference_group": {"label": str, "include": [item], "exclude": [item]},
 "comparison_group": {"label": str, "include": [item], "exclude": [item]},
 "outcome": {"domain": "Condition"|"Procedure"|"Visit", "concept_id": int, "descendants"?: bool} | null,
 "followup_days": int, "exclude_prior_outcome": bool,
 "covariates": [str], "rationale": str, "notes": [str]}
""" + CR.ITEM_SCHEMA


def design_prompt(intent, cmap, cohort_criteria=None):
    concepts = CR.concept_lines(cmap)
    parts = [f"사용 가능 개념 목록 (concept_id | 영역 | 한글명 | 영문명 | 원천코드 | 계열 여부):\n{concepts}"]
    if cohort_criteria:
        parts.append("코호트 탐색 조건(공통 대상으로 반영):\n" + json.dumps(cohort_criteria, ensure_ascii=False))
    parts.append(f"연구 의도:\n{intent}")
    return "\n\n".join(parts)


# ------------------------------------------------------------------ ② 검증·보정
def _cid(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return -1


def validate_design(raw: dict, cmap: dict):
    """AI 결과(또는 사람이 고친 설계)를 검증·보정. 반환: (설계, 경고 목록)"""
    w = []
    base = empty_design()
    d = copy.deepcopy(raw or {})
    for k, v in base.items():
        if d.get(k) in (None, "") and k not in ("outcome",):
            d[k] = copy.deepcopy(v)
    for key in ("population", "reference_group", "comparison_group"):
        if not isinstance(d.get(key), dict):
            d[key] = copy.deepcopy(base[key])
        for k, v in base[key].items():
            d[key].setdefault(k, copy.deepcopy(v))

    def clean(items, where):
        return CR.clean_list(items, cmap, where, w, allow_window=True)

    names = {"population": "공통 대상", "reference_group": "기준군", "comparison_group": "비교군"}
    for key, nm in names.items():
        for k in ("include", "exclude"):
            d[key][k] = clean(d[key].get(k), f"{nm} {'포함' if k == 'include' else '제외'}")
    for key, _ in GROUPS:
        ix = d[key].get("index_item")
        if ix:
            ix = {k: v for k, v in ix.items() if k not in ("window", "min_count", "min_days")}
        d[key]["index_item"] = (clean([ix], f"{names[key]} 인덱스") or [None])[0] if ix else None

    out = d.get("outcome")
    if out:
        o = CR.clean_item({k: v for k, v in out.items() if k in ("domain", "concept_id", "descendants")}, cmap,
                          "결과변수", w, domains=CR.OUTCOME_DOMAINS)
        if not o:
            d["outcome"] = None
        else:
            c = cmap[o["concept_id"]]
            d["outcome"] = o
            for key in names:
                before = len(d[key]["include"])
                d[key]["include"] = [i for i in d[key]["include"] if i["concept_id"] != c["concept_id"]]
                if len(d[key]["include"]) < before:
                    w.append({"level": "warn", "msg": f"결과변수({c['concept_kor']})가 {names[key]} 포함 조건에 있어 뺐습니다 (결과는 관찰기간 중 발생으로 측정)"})
    else:
        d["outcome"] = None
        w.append({"level": "warn", "msg": "결과변수가 없습니다. 규모는 확인할 수 있지만 결과 발생 비교는 할 수 없습니다"})

    ref, cmp_ = d["reference_group"], d["comparison_group"]
    # 두 군 중복 방지: 비교군을 정의하는 약품/진단을 기준군에서 제외
    for it in cmp_["include"]:
        if it["domain"] in ("Drug", "Condition", "Procedure") and not it.get("window") and \
                it["concept_id"] not in {x["concept_id"] for x in ref["include"] + ref["exclude"]}:
            ref["exclude"].append({k: v for k, v in it.items() if k in ("domain", "concept_id", "descendants")})
            w.append({"level": "warn", "msg": f"기준군에 '{cmap[it['concept_id']]['concept_kor']} 제외'를 추가했습니다 (두 군이 겹치지 않도록)"})
    if not cmp_["include"] and not cmp_["exclude"]:
        w.append({"level": "error", "msg": "비교군 조건이 비어 있습니다"})
    if json.dumps([ref["include"], ref["exclude"]], sort_keys=True) == json.dumps([cmp_["include"], cmp_["exclude"]], sort_keys=True):
        w.append({"level": "error", "msg": "기준군과 비교군 조건이 같습니다"})
    shared = {i["concept_id"] for i in ref["include"] if i["domain"] == "Measurement" and not i.get("window")} & \
             {i["concept_id"] for i in cmp_["include"] if i["domain"] == "Measurement" and not i.get("window")}
    for cid in shared:
        w.append({"level": "warn", "msg": f"{cmap[cid]['concept_kor']}: 검사는 반복 측정되므로 한 환자가 두 군 조건을 모두 만족할 수 있습니다. "
                                          "인덱스일 기준 '최초 측정값'으로 군을 나누는 것을 권장합니다"})

    # 인덱스일(관찰 시작) 기본값: 군을 정의하는 항목의 최초 발생일, 없으면 공통 대상의 첫 포함 조건
    pop = d["population"]
    strip = lambda i: {k: v for k, v in i.items() if k not in ("window", "min_count", "min_days")} if i else None  # noqa: E731
    plain_pop = [i for i in pop["include"] if not i.get("window")]
    anchor = strip(next((i for i in plain_pop if i["domain"] == "Condition"), plain_pop[0] if plain_pop else None))
    for key, nm in GROUPS:
        g = d[key]
        if not g.get("index_item"):
            plain = [i for i in g["include"] if not i.get("window")]
            g["index_item"] = strip(plain[0]) if plain else anchor
    for key, nm in GROUPS:
        if not d[key].get("index_item") and any(i.get("window") for i in pop["include"] + pop["exclude"] + d[key]["include"] + d[key]["exclude"]):
            w.append({"level": "warn", "msg": f"{nm}: 인덱스일이 없어 '인덱스일 기준 기간' 조건은 무시됩니다"})
    ri, ci = ref.get("index_item"), cmp_.get("index_item")
    if not ri or not ci:
        w.append({"level": "warn", "msg": "인덱스일(관찰 시작 기준)을 정할 포함 조건이 없습니다. 공통 대상에 진단 조건을 추가하세요"})
    elif ri["domain"] != ci["domain"] or ri["concept_id"] != ci["concept_id"]:
        w.append({"level": "warn", "msg": f"관찰 시작 시점이 다릅니다 (기준군: {item_name(ri, cmap)} 최초일, 비교군: {item_name(ci, cmap)} 최초일). "
                                          "시점 차이로 인한 편향(immortal time bias)을 분석 단계에서 보정해야 합니다"})

    for k in ("age_min", "age_max"):
        if pop.get(k) not in (None, ""):
            try:
                pop[k] = int(pop[k])
                if not 0 <= pop[k] <= 120:
                    raise ValueError
            except (TypeError, ValueError):
                w.append({"level": "warn", "msg": f"나이 조건({pop[k]})이 올바르지 않아 뺐습니다"}); pop[k] = None
        else:
            pop[k] = None
    if pop.get("gender") not in ("M", "F"):
        pop["gender"] = None
    pop["period"] = {k: v for k, v in (pop.get("period") or {}).items() if k in ("from", "to") and v}
    try:
        d["followup_days"] = max(30, min(int(d.get("followup_days") or DEFAULT_FOLLOWUP), 7300))
    except (TypeError, ValueError):
        d["followup_days"] = DEFAULT_FOLLOWUP
    d["exclude_prior_outcome"] = bool(d.get("exclude_prior_outcome", True))
    d["covariates"] = [str(x) for x in (d.get("covariates") or [])][:15]
    for n in d.pop("notes", None) or []:
        w.append({"level": "info", "msg": f"AI 메모: {n}"})
    for key, nm in GROUPS:
        d[key]["label"] = (d[key].get("label") or nm).strip()
    return d, w


# ------------------------------------------------------------------ 코호트 질의 조건 (Agent로 보냄)
def group_criteria(d: dict, key: str) -> dict:
    pop, g = d["population"], d[key]
    crit = {"gender": pop.get("gender"), "age_min": pop.get("age_min"), "age_max": pop.get("age_max"),
            "period": pop.get("period") or {},
            "include": (pop.get("include") or []) + (g.get("include") or []),
            "exclude": (pop.get("exclude") or []) + (g.get("exclude") or []),
            "index_item": g.get("index_item")}
    if d.get("outcome"):
        crit["outcome"] = {**d["outcome"], "followup_days": d.get("followup_days") or DEFAULT_FOLLOWUP,
                           "exclude_prior": bool(d.get("exclude_prior_outcome", True))}
    return crit


# ------------------------------------------------------------------ ③ 적용 가능성 (병원 메타데이터 기준)
def applicability(conn, d: dict, cmap: dict) -> dict:
    # 의료기관 Agent 데이터셋(현재 버전). 11/18 #16: 병원별 개념 요약은 저장하지 않으므로 개념 칸은 '모수 확인'으로 확인
    from backend.services import metadata as M
    vids = [r["current_version_id"] for r in conn.execute(
        "SELECT now_ver_sn current_version_id FROM hdp.mtdt_datst WHERE sou_lnkg_nm LIKE 'agent:%%' AND now_ver_sn IS NOT NULL ORDER BY datst_sn")]
    ds = []
    for x in M.doc_inputs(conn, vids):
        org = conn.execute("SELECT pvsn_inst_sn provider_org_id FROM hdp.mtdt_datst_ver WHERE datst_ver_sn=%s",
                           (x["dataset_version_id"],)).fetchone()["provider_org_id"]
        m = re.findall(r"\d{4}-\d{2}-\d{2}", x["temporal"] or "")
        ds.append({"dataset_id": x["dataset_id"], "org_id": org, "org_nm": x["org_nm"], "title": x["title"],
                   "temporal_start": m[0] if m else None, "temporal_end": m[1] if len(m) > 1 else None, "cs": None})
    roles = []
    pop = d["population"]
    all_items = pop["include"] + pop["exclude"] + [x for k, _ in GROUPS for x in d[k]["include"] + d[k]["exclude"]] + \
        ([d["outcome"]] if d.get("outcome") else [])
    dmap = CR.descendants(conn, list({i["concept_id"] for i in all_items}))
    roles += [("공통 포함", i) for i in pop["include"]] + [("공통 제외", i) for i in pop["exclude"]]
    for key, nm in GROUPS:
        roles += [(f"{nm[:3]} 포함", i) for i in d[key]["include"]] + [(f"{nm[:3]} 제외", i) for i in d[key]["exclude"]]
    if d.get("outcome"):
        roles.append(("결과변수", d["outcome"]))
    rows, seen = [], set()
    for role, it in roles:
        k = (role, it["concept_id"])
        if k in seen:
            continue
        seen.add(k)
        cells = {}
        codes = set(dmap.get(it["concept_id"], [it["concept_id"]]) if it.get("descendants", True) else [it["concept_id"]])
        for x in ds:
            if x["cs"] is None:      # 개념 요약 없음 → 알 수 없음 (화면: '모수 확인 필요')
                cells[x["org_id"]] = {"present": None, "persons": None, "via_children": False}
                continue
            lst = (x["cs"] or {}).get(it["domain"], [])
            hits = [c for c in lst if c.get("concept_id") in codes]
            exact = next((c for c in hits if c["concept_id"] == it["concept_id"]), None)
            cells[x["org_id"]] = {"present": bool(hits),
                                  "persons": exact.get("persons") if exact else (sum(c.get("persons") or 0 for c in hits) or None),
                                  "via_children": bool(hits) and not exact}
        rows.append({"role": role, "name": item_name(it, cmap), "domain": DOMAIN_KOR[it["domain"]],
                     "concept_id": it["concept_id"], "cells": cells, "essential": not role.endswith("제외")})
    per = []
    pf, pt = (pop.get("period") or {}).get("from"), (pop.get("period") or {}).get("to")
    for x in ds:
        missing = [r["name"] for r in rows if r["essential"] and r["cells"][x["org_id"]]["present"] is False]
        s, e = str(x["temporal_start"] or ""), str(x["temporal_end"] or "")
        period_ok = not ((pf and e and e < pf) or (pt and s and s > pt))
        per.append({"org_id": x["org_id"], "org_nm": x["org_nm"], "dataset_id": x["dataset_id"], "title": x["title"],
                    "temporal": f"{s} ~ {e}", "period_ok": period_ok, "missing": missing,
                    "usable": period_ok and not missing})
    warnings = []
    for p in per:
        if not p["period_ok"]:
            warnings.append({"level": "error", "msg": f"{p['org_nm']}: 데이터 기간({p['temporal']})이 연구 기간과 겹치지 않습니다"})
        elif p["missing"]:
            warnings.append({"level": "warn", "msg": f"{p['org_nm']}: 메타데이터에 없는 개념 - {', '.join(p['missing'])} (이 기관은 해당 조건을 적용할 수 없음)"})
    usable = [p for p in per if p["usable"]]
    if not ds:
        warnings.append({"level": "error", "msg": "게시된 병원 메타데이터가 없습니다 (Agent 실행 필요)"})
    elif not usable:
        warnings.append({"level": "error", "msg": "설계의 모든 조건을 적용할 수 있는 기관이 없습니다"})
    else:
        warnings.append({"level": "ok", "msg": f"{len(usable)}/{len(per)}개 기관이 연구 기간 조건을 만족합니다"})
    if ds and all(x["cs"] is None for x in ds):
        warnings.append({"level": "info", "msg": "병원별 개념 보유 여부는 메타데이터에 없습니다 — '모수 확인'을 실행하면 병원별 실제 대상자 수를 받습니다"})
    return {"orgs": per, "rows": rows, "warnings": warnings}


# ------------------------------------------------------------------ ④ 규모·분포 사전검증
def size_summary(groups: dict):
    """groups = {"reference_group": dispatches, "comparison_group": dispatches} (모두 완료 상태)"""
    w, summ = [], {}
    for g, dispatches in groups.items():
        tot, sup, male, female, old, ev, ev_sup = 0, [], 0, 0, 0, 0, False
        for x in dispatches:
            r = x.get("result") or {}
            if x.get("status") != "DONE":
                sup.append(f"{x['org_nm']}(오류)"); continue
            if r.get("total") is None:
                sup.append(x["org_nm"]); continue
            tot += r["total"]
            male += r["by_gender"].get("남") or 0
            female += r["by_gender"].get("여") or 0
            old += sum(v or 0 for k, v in r["by_age"].items() if int(k[:-1]) >= 70)
            if "outcome_n" in r:
                if r["outcome_n"] is None:
                    ev_sup = True
                else:
                    ev += r["outcome_n"]
        has_out = any("outcome_n" in (x.get("result") or {}) for x in dispatches)
        summ[g] = {"total": tot, "suppressed_orgs": sup,
                   "male_ratio": round(male / (male + female), 3) if male + female else None,
                   "old_ratio": round(old / tot, 3) if tot else None,
                   "outcome_n": ev if has_out else None, "outcome_suppressed": ev_sup,
                   "outcome_rate": round(ev / tot, 4) if has_out and tot else None}
        label = dict(GROUPS)[g]
        if sup:
            w.append({"level": "warn", "msg": f"{label}: {', '.join(sup)} 은(는) 10명 미만이거나 오류라 합계에서 빠졌습니다"})
        if tot < MIN_GROUP:
            w.append({"level": "error", "msg": f"{label} 표본 부족: {tot:,}명 (< {MIN_GROUP}명) → 조건 완화 또는 기관 추가 검토"})
        if has_out and ev < MIN_EVENTS:
            ev_txt = f"{ev}건" + (" + 10건 미만 억제 기관" if ev and ev_sup else "") if ev else "기관마다 10건 미만"
            w.append({"level": "warn", "msg": f"{label} 결과 발생이 {ev_txt}으로 적어 비교 검정력이 부족할 수 있습니다 (관찰기간·대상 확대 검토)"})
    a, b = summ.get("reference_group", {}), summ.get("comparison_group", {})
    if a.get("total") and b.get("total"):
        ratio = max(a["total"], b["total"]) / min(a["total"], b["total"])
        summ["ratio"] = round(ratio, 2)
        if ratio > MAX_RATIO:
            w.append({"level": "warn", "msg": f"두 군 크기 불균형 {ratio:.1f}:1 → 성향점수 매칭 등 균형화 권장"})
        for key, nm in [("male_ratio", "남성 비율"), ("old_ratio", "70세 이상 비율")]:
            if a.get(key) is not None and b.get(key) is not None and abs(a[key] - b[key]) > DIST_GAP:
                w.append({"level": "warn", "msg": f"{nm} 차이 {abs(a[key] - b[key]) * 100:.0f}%p "
                                                  f"(기준군 {a[key] * 100:.0f}% · 비교군 {b[key] * 100:.0f}%) → 보정 변수로 포함 필요"})
    if not any(x["level"] in ("error", "warn") for x in w):
        w.append({"level": "ok", "msg": "두 군 모두 비교 분석 가능한 규모입니다"})
    return summ, w


# ------------------------------------------------------------------ 문서용 표현
def describe_design(d, cmap):
    pop = d["population"]
    age = ""
    if pop.get("age_min") is not None or pop.get("age_max") is not None:
        age = f'{pop.get("age_min") if pop.get("age_min") is not None else ""}~{pop.get("age_max") if pop.get("age_max") is not None else ""}세'
    out = {
        "연구과제명": d.get("title"), "연구 목적": d.get("objective"), "연구 유형": d.get("design_type"),
        "공통 대상": {"성별": {"M": "남성", "F": "여성"}.get(pop.get("gender"), "전체"), "나이": age or "제한 없음",
                  "기간": pop.get("period") or "기관별 전체 관찰기간",
                  "포함": _names(pop["include"], cmap), "제외": _names(pop["exclude"], cmap)},
        "결과변수": item_name(d["outcome"], cmap) if d.get("outcome") else None,
        "관찰기간(일)": d.get("followup_days"), "결과변수 기왕력 제외": d.get("exclude_prior_outcome"),
        "보정 변수": d.get("covariates") or [], "비교 논리": d.get("rationale"),
    }
    for key, nm in GROUPS:
        g = d[key]
        out[nm] = {"이름": g.get("label"), "포함": _names(g["include"], cmap), "제외": _names(g["exclude"], cmap),
                   "관찰 시작(인덱스일)": f"{item_name(g.get('index_item'), cmap)} 최초 발생일" if g.get("index_item") else None}
    return out


def group_table(d, cmap):
    """심의신청서 '비교군·대조군 정의' 섹션의 고정 표 (AI가 쓰지 않음 → 설계와 항상 일치)"""
    ref, cmp_ = d["reference_group"], d["comparison_group"]
    j = lambda xs: ", ".join(_names(xs, cmap)) or "-"  # noqa: E731
    pop = d["population"]
    common = "; ".join(filter(None, [
        {"M": "남성", "F": "여성"}.get(pop.get("gender")),
        (f'{pop.get("age_min") or ""}~{pop.get("age_max") or ""}세' if pop.get("age_min") is not None or pop.get("age_max") is not None else None),
        f"포함: {j(pop['include'])}", f"제외: {j(pop['exclude'])}"]))
    return {"type": "table", "caption": "기준군(대조군)·비교군 정의 (연구 설계에서 자동 생성)",
            "columns": ["구분", f"기준군(대조군) · {ref.get('label')}", f"비교군 · {cmp_.get('label')}"],
            "rows": [["공통 대상", common, common],
                     ["군 포함 조건", j(ref["include"]), j(cmp_["include"])],
                     ["군 제외 조건", j(ref["exclude"]), j(cmp_["exclude"])],
                     ["관찰 시작(인덱스일)", f"{item_name(ref.get('index_item'), cmap)} 최초 발생일",
                      f"{item_name(cmp_.get('index_item'), cmap)} 최초 발생일"],
                     ["결과변수 · 관찰기간", f"{item_name(d.get('outcome'), cmap)} · {d.get('followup_days')}일",
                      f"{item_name(d.get('outcome'), cmap)} · {d.get('followup_days')}일"]]}


def size_table(size_check):
    """'요청 데이터 및 대상 기관' 섹션의 고정 표: 기관별 군 규모 (사전검증 결과)"""
    if not size_check or size_check.get("status") != "완료":
        return None
    rows, orgs = [], {}
    for g, nm in GROUPS:
        for x in size_check["groups"].get(g, []):
            r = x.get("result") or {}
            o = orgs.setdefault(x["org_nm"], {})
            o[g] = r.get("total")
            o[g + "_ev"] = r.get("outcome_n")
    fmt = lambda v: "<10" if v is None else f"{v:,}"  # noqa: E731
    for org, o in orgs.items():
        rows.append([org, fmt(o.get("reference_group")), fmt(o.get("comparison_group")),
                     f'{fmt(o.get("reference_group_ev"))} / {fmt(o.get("comparison_group_ev"))}'])
    s = size_check.get("summary") or {}
    rows.append(["합계", f'{s.get("reference_group", {}).get("total", 0):,}', f'{s.get("comparison_group", {}).get("total", 0):,}',
                 f'{s.get("reference_group", {}).get("outcome_n") or 0:,} / {s.get("comparison_group", {}).get("outcome_n") or 0:,}'])
    return {"type": "table", "caption": "기관별 예상 규모 (병원 Agent 사전집계, 10명 미만 억제)",
            "columns": ["기관", "기준군(대조군)", "비교군", "결과 발생 (기준/비교)"], "rows": rows}

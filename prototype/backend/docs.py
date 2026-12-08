"""SFR-008 연구계획서 · SFR-013 심의신청서 - 섹션 단위 AI 작성 엔진 (두 문서 공통).

  * 컨텍스트 자동 조립: 신청 정보·유형, 담은 데이터셋(메타데이터·항목정의서·포함 개념), 코호트 탐색 결과,
    연구 설계(기준군/비교군), 적용 가능성, 규모 사전검증, 연구자가 고른 참고 문헌
  * 섹션 하나씩 생성 → 섹션별 다시 쓰기 / 지시하며 고쳐쓰기 / 직접 편집
  * 표처럼 사실이 정해진 부분(군 정의표, 기관별 규모표, 데이터셋 표)은 AI가 쓰지 않고 데이터에서 만든다(fixed)
  * 검증: 빈 섹션, 없는 문헌 번호, 근거 없는 'N명', 연구자가 채울 빈칸
  * 설계·데이터가 바뀌면 그 이후 생성된 섹션에 '다시 생성 권장' 표시 (ctx_hash 비교)
  * 연구자 수정 기록(aply.doc_edit) → 같은 서식·섹션의 다음 작성 때 예시로 제공 + 섹션별 평균 수정률 표시
"""
import difflib
import hashlib
import json
import re

from prototype.backend import design as D

DOC_TYPES = ("연구계획서", "심의신청서")
REQUEST_TYPES = ("중개포털", "AI바우처", "테스트베드")
TYPE_RULES = [
    ("테스트베드", r"실증|테스트\s*베드|현장\s*(?:적용|설치)|도입\s*효과|판독\s*시간|솔루션"),
    ("AI바우처", r"AI\s*모델|인공지능|딥러닝|머신러닝|학습\s*데이터|라벨링|예측\s*모델|바우처|모델\s*개발"),
]


def detect_type(text: str):
    """신청 유형 제안 (사용자가 최종 선택). 반환: (유형, 근거 단어들)"""
    for t, rx in TYPE_RULES:
        hits = re.findall(rx, text or "", flags=re.I)
        if hits:
            return t, sorted(set(h.strip() for h in hits))
    return "중개포털", []


TPL_SQL = """SELECT tmplt_cd template_id, tmplt_nm template_nm, doc_type_cd doc_type, aplcn_trgt_cn apply_to, sect_cn sections,
                    ver_seq version, mdfcn_dt updated_at FROM hdp.aply_doc_tmplt"""


def template(conn, template_id):
    return conn.execute(TPL_SQL + " WHERE tmplt_cd=%s", (template_id,)).fetchone()


def pick_template(conn, doc_type, request_type):
    rows = conn.execute(TPL_SQL + " WHERE doc_type_cd=%s", (doc_type,)).fetchall()
    return next((t for t in rows if t["apply_to"] == request_type), None) or \
        next((t for t in rows if t["apply_to"] == "공통"), None) or (rows[0] if rows else None)


def new_sections(template):
    return [{"key": s["key"], "title": s["title"], "guide": s.get("guide", ""), "fixed": s.get("fixed"),
             "content": "", "origin": "empty", "ai_text": None, "ai": None, "ctx_hash": None, "checks": [],
             "instruction": None} for s in template["sections"]]


# ------------------------------------------------------------------ 컨텍스트
def _period(t):
    m = re.findall(r"\d{4}-\d{2}-\d{2}", t or "")
    return (m[0] if m else None), (m[1] if len(m) > 1 else None)


def appl_versions(conn, appl):
    """신청이 가리키는 데이터셋 버전: 제출 후에는 제출 시점에 고정한 버전(aply.application_item), 작성 중에는 현재 적용 버전"""
    if appl.get("status") not in ("작성중", "보완요청") and appl.get("meta_version_ids"):
        return list(appl["meta_version_ids"])
    ids = list(appl.get("meta_dataset_ids") or [])
    if not ids:
        return []
    cur = {r["dataset_id"]: r["current_version_id"] for r in conn.execute(
        "SELECT datst_sn dataset_id, now_ver_sn current_version_id FROM hdp.mtdt_datst WHERE datst_sn = ANY(%s)", (ids,))}
    return [cur[i] for i in ids if cur.get(i)]


DESIGN_SQL = """SELECT r.rsch_design_sn design_id, r.rsch_prps_cn intent_text, r.design_cn design, r.vrfc_rslt_cn validation,
       r.trgt_scl_cn size_check, r.clot_sn ai_call_id, r.rgtr_id created_by, r.reg_dt created_at, r.mdfcn_dt updated_at,
       (SELECT min(q.cohrt_inq_sn) FROM hdp.aply_cohrt_inq q WHERE q.rsch_design_sn = r.rsch_design_sn
         AND coalesce(q.orgtxt_cnd_cn, '') NOT LIKE '[연구설계 #%%') cohort_query_id,
       (SELECT json_build_object('call_id', c.clot_sn, 'model_id', c.task_mdl_cd, 'endpoint_id', c.mdl_lnkg_cd, 'model_name', e.mdl_nm,
                                 'latency_ms', c.rspns_hr_ms, 'fallback', c.lnkg_rnk > 0)
        FROM hdp.ai_clot_log c LEFT JOIN hdp.ai_mdl_lnkg e ON e.mdl_lnkg_cd = c.mdl_lnkg_cd WHERE c.clot_sn = r.clot_sn) ai_meta
FROM hdp.aply_rsch_design r"""


def design_get(conn, design_id):
    """연구 설계 (화면 모양). 출발한 코호트 질의 = 이 설계에 연결된 질의 중 '모수 확인'용이 아닌 첫 질의"""
    return conn.execute(DESIGN_SQL + " WHERE r.rsch_design_sn=%s", (design_id,)).fetchone() if design_id else None


def load_inputs(conn, appl):
    from backend.services import metadata as M
    from prototype.backend.proto_routes import cohort_get
    datasets = []
    for d in M.doc_inputs(conn, appl_versions(conn, appl)):
        s, e = _period(d["temporal"])
        try:
            persons = int(float(d["persons"])) if d["persons"] else None
        except ValueError:
            persons = None
        # 11/18 #16: 병원별 개념 요약(conceptSummary)은 저장하지 않음 → 포함 개념 목록 없음
        datasets.append({**d, "org_nm": d["org_nm"] or "-", "catalog_type": d["category"], "temporal_start": s, "temporal_end": e,
                         "person_cnt": persons, "access_method": d["access"], "cs": {}})
    design = design_get(conn, appl.get("design_id"))
    cohort = cohort_get(conn, appl["cohort_query_id"]) if appl.get("cohort_query_id") else None
    return datasets, design, cohort


def _crit_text(crit, cmap):
    from prototype.backend.criteria import crit_text
    return crit_text(crit, cmap)


def build_context(conn, appl, datasets, design, cohort, cmap):
    ctx = {"신청 유형": appl["request_type"],
           "신청 정보": {"연구과제명": appl.get("title"), "활용 목적(연구자 작성)": appl.get("purpose"),
                     "신청자": appl.get("applicant_nm"), "소속": appl.get("affiliation"),
                     "제공 방식": appl.get("provide_type")},
           "활용 데이터": []}
    for d in datasets:
        cs = d["cs"] or {}
        ctx["활용 데이터"].append({
            "기관": d["org_nm"], "데이터셋": d["title"], "구분": f'{d["catalog_type"]} · {d.get("dataset_type") or ""}',
            "메타데이터 버전": f'v{d.get("version_seq")}', "설명": (d.get("description") or "")[:300],
            "기간": f'{d["temporal_start"] or ""}~{d["temporal_end"] or ""}', "대상자(약)": d["person_cnt"],
            "인구범위": (d.get("population") or "")[:200] or None, "접근 권한": d["access_method"],
            "개인정보": d.get("personal"), "키워드": (d.get("keywords") or [])[:8],
            "테이블·항목": {f'{t["table_nm"]}({t["table_kor"] or ""})': (t["items"] or "")[:160] for t in d["tables"]},
            **({"포함 진단": [c["name"] for c in cs.get("Condition", [])][:12],
                "포함 검사": [c["name"] for c in cs.get("Measurement", [])][:12],
                "포함 약품": [c["name"] for c in cs.get("Drug", [])][:12],
                "포함 처치·시술": [c["name"] for c in cs.get("Procedure", [])][:10]} if cs else {})})
    if cohort:
        res = {x["org_nm"]: (x["result"] or {}).get("total") for x in cohort["dispatches"] if x["status"] == "DONE"}
        ctx["코호트 탐색 결과"] = {"조건": _crit_text(cohort["criteria"], cmap),
                              "기관별 대상자 수(10명 미만은 null)": res,
                              "합계": sum(v for v in res.values() if v)}
    if design:
        ctx["연구 설계"] = D.describe_design(design["design"], cmap)
        sc = design.get("size_check") or {}
        if sc.get("status") == "완료":
            s = sc["summary"]
            ctx["규모 사전검증"] = {nm: {"대상자 수": s[g]["total"], "결과 발생 수": s[g].get("outcome_n"),
                                     "남성 비율": s[g].get("male_ratio"), "70세 이상 비율": s[g].get("old_ratio")}
                                for g, nm in D.GROUPS}
            ctx["규모 사전검증 경고"] = [w["msg"] for w in sc.get("warnings", []) if w["level"] != "ok"]
    return ctx


def ctx_hash(ctx):
    return hashlib.md5(json.dumps(ctx, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:12]


def allowed_numbers(ctx):
    nums = set()
    for d in ctx.get("활용 데이터", []):
        if d.get("대상자(약)"):
            nums.add(int(d["대상자(약)"]))
    c = ctx.get("코호트 탐색 결과") or {}
    nums.update(v for v in (c.get("기관별 대상자 수(10명 미만은 null)") or {}).values() if v)
    if c.get("합계"):
        nums.add(c["합계"])
    for g in (ctx.get("규모 사전검증") or {}).values():
        nums.update(v for v in (g.get("대상자 수"), g.get("결과 발생 수")) if v)
    sz = ctx.get("규모 사전검증") or {}
    if len(sz) == 2:
        nums.add(sum((g.get("대상자 수") or 0) for g in sz.values()))
    return nums


# ------------------------------------------------------------------ 고정 블록 (AI가 쓰지 않는 표)
def fixed_block(kind, datasets, design, cmap):
    if kind == "group_table":
        return D.group_table(design["design"], cmap) if design else \
            {"type": "notice", "text": "연구 설계를 연결하면 기준군(대조군)·비교군 정의표가 자동으로 들어갑니다."}
    if kind == "size_table":
        t = D.size_table(design.get("size_check")) if design else None
        return t or {"type": "notice", "text": "연구 설계에서 '규모 사전검증'을 하면 기관별 예상 규모표가 자동으로 들어갑니다."}
    if kind == "dataset_table":
        if not datasets:
            return {"type": "notice", "text": "활용 데이터셋을 담으면 데이터 목록표가 자동으로 들어갑니다."}
        return {"type": "table", "caption": "활용 데이터 (포털 메타데이터에서 자동 생성)",
                "columns": ["기관", "데이터셋 (메타데이터 버전)", "기간", "대상자(약)", "접근 권한"],
                "rows": [[d["org_nm"], f'{d["title"]} (v{d.get("version_seq")})', f'{d["temporal_start"] or ""} ~ {d["temporal_end"] or ""}',
                          f'{d["person_cnt"]:,}명' if d["person_cnt"] else "-", d["access_method"] or "-"]
                         for d in datasets]}
    return None


# ------------------------------------------------------------------ 프롬프트
def system_prompt(doc_type):
    return f"""당신은 보건의료 데이터 활용 {doc_type} 작성 보조자입니다. 한국어 공문서 문체(…한다/…이다)로 씁니다.
규칙:
- 지금은 지정된 섹션 하나만 씁니다. 섹션 제목은 쓰지 말고 본문만 출력하세요.
- 제공된 '자료'와 '참고 문헌'만 근거로 쓰세요. 자료에 없는 숫자(환자 수, 성능 목표치, 예산, 날짜 등)는 지어내지 말고 '[목표 AUC 입력]'처럼 대괄호 빈칸으로 남기세요.
- 문헌은 제공된 번호로 [1], [2]처럼만 인용하고, 목록에 없는 번호는 쓰지 마세요. 문헌이 없으면 인용하지 마세요.
- '이 섹션에 붙는 표'가 있으면 표의 내용을 문장으로 되풀이하지 말고, 표를 해설하거나 보충하는 문장만 쓰세요.
- 마크다운 제목(#)·굵게(**)는 쓰지 마세요. 필요하면 '- ' 목록을 쓸 수 있습니다.
- 분량은 3~8문장(또는 목록 3~7개) 정도로 간결하게 쓰세요.
- '과거 연구자 수정 예시'가 있으면 그 문체와 구성을 따르세요.
- '다른 섹션(참고)'은 문서 전체의 흐름을 맞추기 위한 참고입니다. 근거의 우선순위는 '자료' > '연구자 작성' 섹션 > 'AI 작성' 섹션입니다.
  · 대상·비교군·관찰기간·결과변수·용어를 다른 섹션과 일치시키되, 다른 섹션의 내용을 되풀이하지 말고 이 섹션의 역할만 쓰세요.
  · 다른 섹션에만 있고 '자료'에 없는 숫자·사실은 근거로 쓰지 마세요.
  · 다른 섹션이 '자료'와 어긋나면 '자료'를 따르고, 본문 맨 끝에 [확인 필요: 어느 섹션의 무엇이 자료와 다른지]를 한 줄로 남기세요."""


def section_prompt(doc_type, template, sec, ctx, refs, examples, fixed, instruction=None, current=None, others=None):
    body = {
        "문서": doc_type, "서식": template["template_nm"], "신청 유형": ctx["신청 유형"],
        "전체 섹션 구성": [s["title"] for s in template["sections"]],
        "작성할 섹션": {"제목": sec["title"], "작성 지침": sec.get("guide")},
        "자료": {k: v for k, v in ctx.items() if k != "신청 유형"},
        "참고 문헌": [{"번호": i + 1, "유형": r.get("doc_type"), "제목": r["title"], "출처": r.get("journal") or r.get("org") or r["source"],
                    "연도": r.get("pub_year"), "요약": (r.get("abstract") or r.get("ai_summary") or "")[:500]} for i, r in enumerate(refs)],
    }
    if fixed and fixed.get("type") == "table":
        body["이 섹션에 붙는 표"] = {"제목": fixed["caption"], "열": fixed["columns"], "행": fixed["rows"]}
    if others:
        body["다른 섹션(참고)"] = [{"문서": o["doc_type"], "섹션": o["title"], "작성": o["by"], "내용": o["text"]} for o in others]
    if examples:
        body["과거 연구자 수정 예시"] = examples
    if instruction:
        body["현재 내용"] = current or ""
        body["연구자 요청"] = instruction
        body["지시"] = "현재 내용을 연구자 요청에 맞게 고쳐 쓰세요. 요청과 무관한 부분은 유지하세요."
    return json.dumps(body, ensure_ascii=False, indent=1, default=str)


# ------------------------------------------------------------------ 검증
def check_section(sec, refs, allowed, fixed=None):
    out = []
    text = sec.get("content") or ""
    if not text.strip():
        if not (fixed and fixed.get("type") == "table"):
            out.append({"level": "error", "msg": "내용이 비어 있습니다"})
        return out
    for n in sorted(set(re.findall(r"\[(\d+)\]", text)), key=int):
        if not 1 <= int(n) <= len(refs):
            out.append({"level": "error", "msg": f"참고 문헌 목록에 없는 번호 [{n}]를 인용했습니다"})
    for num in re.findall(r"(\d{1,3}(?:,\d{3})+|\d{2,})\s*명", text):
        v = int(num.replace(",", ""))
        if v not in allowed:
            out.append({"level": "warn", "msg": f"'{num}명'은 포털 자료에서 확인되지 않는 숫자입니다 (AI가 만든 숫자일 수 있음)"})
    for m in re.findall(r"\[확인 필요[:：]\s*([^\]]{1,200})\]", text):
        out.append({"level": "warn", "msg": f"다른 섹션과 자료가 어긋남: {m.strip()}"})
    blanks = [b for b in re.findall(r"\[[^\]\d][^\]]{0,40}\]", text) if not b.startswith("[확인 필요")]
    if blanks:
        out.append({"level": "blank", "msg": f"채워야 할 빈칸 {len(blanks)}곳: {', '.join(blanks[:3])}{' …' if len(blanks) > 3 else ''}"})
    return out


def edit_ratio(a, b):
    return round(1 - difflib.SequenceMatcher(None, a or "", b or "").ratio(), 3)


# ------------------------------------------------------------------ 피드백 (연구자 수정 학습)
def feedback(conn, template_id):
    rows = conn.execute("""SELECT e.sect_nm section_key, e.mdfcn_rt edit_ratio, e.last_cn human_text FROM hdp.aply_doc_mdfcn_hstry e
                           JOIN hdp.aply_doc d USING (aply_doc_sn) WHERE d.tmplt_cd=%s
                           ORDER BY e.mdfcn_sn DESC LIMIT 200""", (template_id,)).fetchall()
    agg = {}
    for r in rows:
        a = agg.setdefault(r["section_key"], {"sum": 0.0, "n": 0, "examples": []})
        a["sum"] += float(r["edit_ratio"]); a["n"] += 1
        if float(r["edit_ratio"]) >= 0.3 and len(a["examples"]) < 2:
            a["examples"].append(r["human_text"][:600])
    return {k: {"avg_edit": round(a["sum"] / a["n"], 3), "samples": a["n"], "examples": a["examples"]}
            for k, a in agg.items()}


def record_edits(conn, doc, model_lookup=None):
    """저장 시점: AI가 쓴 섹션을 연구자가 고쳤으면 수정 기록을 남긴다 (모델·연결은 AI 호출 기록 ai_call_id 로)"""
    n = 0
    for s in doc["sections"]:
        if not s.get("ai_text") or s["content"] == s["ai_text"]:
            continue
        dup = conn.execute("""SELECT 1 FROM hdp.aply_doc_mdfcn_hstry WHERE aply_doc_sn=%s AND sect_nm=%s AND last_cn=%s""",
                           (doc["doc_id"], s["key"], s["content"])).fetchone()
        if dup:
            continue
        conn.execute("""INSERT INTO hdp.aply_doc_mdfcn_hstry (aply_doc_sn, sect_nm, ai_rcmdtn_cn, last_cn, mdfcn_rt, clot_sn)
                        VALUES (%s,%s,%s,%s,%s,%s)""",
                     (doc["doc_id"], s["key"], s["ai_text"], s["content"], edit_ratio(s["ai_text"], s["content"]),
                      (s.get("ai") or {}).get("call_id")))
        n += 1
    return n


def search_terms(appl, datasets, design, cmap):
    """추천 검색어: 과제명·목적 + 설계·데이터에 쓰인 개념(한글명+영문명)"""
    kws = []
    if design:
        d = design["design"]
        items = d["population"]["include"] + d["comparison_group"]["include"] + ([d["outcome"]] if d.get("outcome") else [])
        for it in items:
            c = cmap.get(it["concept_id"])
            if c:
                kws += [c["concept_kor"], c["concept_name"]]
    for ds in datasets:
        cs = ds["cs"] or {}
        kws += [c["name"] for c in cs.get("Condition", [])[:3]]
        kws += [k for k in (ds.get("keywords") or [])[:3]]
    kws = list(dict.fromkeys(k for k in kws if k))
    query = " ".join(filter(None, [appl.get("title"), appl.get("purpose"), " ".join(kws)]))
    return query, kws


# ------------------------------------------------------------------ 다른 섹션 참고 (연구계획서 ↔ 심의신청서 포함)
OTHER_PER_SEC = 600      # 섹션당 글자 수
OTHER_TOTAL = 6000       # 한 번 호출에 넘기는 다른 섹션 전체 글자 수


def sec_by(s):
    return "연구자 작성" if s.get("origin") == "edited" else "AI 작성(연구자 검토 전)"


def appl_docs(conn, appl_id):
    return conn.execute("""SELECT aply_doc_sn doc_id, doc_type_cd doc_type, sect_cn sections FROM hdp.aply_doc
                           WHERE aply_sn=%s AND (now_yn = 'Y') ORDER BY aply_doc_sn""", (appl_id,)).fetchall()


def other_sections(all_docs, doc_id, key):
    """이 섹션을 뺀 나머지 섹션(같은 신청의 두 문서). 우선순위: 같은 문서·연구자 작성 > 다른 문서·연구자 작성
    > 같은 문서·AI 작성 > 다른 문서·AI 작성. 섹션당·전체 글자 수 제한"""
    items = []
    for d in all_docs:
        for i, s in enumerate(d["sections"] or []):
            text = (s.get("content") or "").strip()
            if not text or (d["doc_id"] == doc_id and s["key"] == key):
                continue
            rank = (0 if s.get("origin") == "edited" else 2) + (0 if d["doc_id"] == doc_id else 1)
            items.append((rank, d["doc_id"] != doc_id, i, {
                "doc_type": d["doc_type"], "key": s["key"], "title": s["title"], "by": sec_by(s),
                "text": text[:OTHER_PER_SEC] + ("…" if len(text) > OTHER_PER_SEC else "")}))
    out, total = [], 0
    for _, _, _, o in sorted(items, key=lambda x: (x[0], x[1], x[2])):
        if total + len(o["text"]) > OTHER_TOTAL:
            continue
        out.append(o); total += len(o["text"])
    return out


def others_hash(others):
    return hashlib.md5(json.dumps([(o["doc_type"], o["key"], o["text"]) for o in others], ensure_ascii=False)
                       .encode()).hexdigest()[:12]


# ------------------------------------------------------------------ 근거 점검 (작성 전 최소 근거 / 섹션별 사용 근거)
# 섹션 key → 그 섹션이 제대로 쓰이려면 필요한 자료
NEEDS = {
    "title": ["과제명·목적"], "objective": ["활용 목적"], "expected": ["활용 목적"],
    "background": ["활용 목적", "참고 문헌"],
    "data": ["활용 데이터"], "data_request": ["연구 설계", "규모 사전검증"],
    "method": ["연구 설계"], "design": ["연구 설계"], "population": ["연구 설계"], "groups": ["연구 설계"],
    "analysis": ["연구 설계"], "outcome": ["연구 설계"],
    "labeling": ["활용 목적", "활용 데이터"], "ai_model": ["활용 목적", "활용 데이터"], "performance": ["활용 목적"],
    "solution": ["활용 목적"], "site": ["활용 목적"], "protocol": ["활용 목적"], "metrics": ["활용 목적"],
    "safety": ["활용 목적"], "privacy": ["활용 데이터"],
}


def _have(ctx, refs):
    info = ctx.get("신청 정보") or {}
    title, purpose = (info.get("연구과제명") or "").strip(), (info.get("활용 목적(연구자 작성)") or "").strip()
    return {"과제명": bool(title), "활용 목적": len(purpose) >= 10, "과제명·목적": bool(title or purpose),
            "활용 데이터": bool(ctx.get("활용 데이터")), "코호트 탐색": bool(ctx.get("코호트 탐색 결과")),
            "연구 설계": bool(ctx.get("연구 설계")), "규모 사전검증": bool(ctx.get("규모 사전검증")),
            "참고 문헌": bool(refs)}


def readiness(ctx, refs):
    """AI 작성 최소 조건: (과제명 또는 활용 목적) + (연구 설계·활용 데이터·코호트 중 하나)"""
    h = _have(ctx, refs)
    missing = []
    if not h["과제명·목적"]:
        missing.append("활용 신청 1단계의 과제명 또는 활용 목적")
    if not (h["연구 설계"] or h["활용 데이터"] or h["코호트 탐색"]):
        missing.append("연구 설계 연결, 데이터셋 담기, 코호트 결과 담기 중 하나")
    return {"ok": not missing, "missing": missing}


def basis(sec, ctx, refs, others):
    """이 섹션이 무엇을 근거로 쓰였는지(쓰일지) / 무엇이 비어 있는지"""
    h = _have(ctx, refs)
    used = []
    if h["과제명"]:
        used.append("과제명")
    if h["활용 목적"]:
        used.append("활용 목적")
    if h["활용 데이터"]:
        used.append(f"데이터셋 {len(ctx['활용 데이터'])}개")
    if h["코호트 탐색"]:
        used.append("코호트 탐색 결과")
    if h["연구 설계"]:
        used.append("연구 설계")
    if h["규모 사전검증"]:
        used.append("규모 사전검증")
    if refs:
        used.append(f"참고 문헌 {len(refs)}건")
    if others:
        n_h = sum(1 for o in others if o["by"] == "연구자 작성")
        used.append(f"다른 섹션 {len(others)}개" + (f"(연구자 작성 {n_h})" if n_h else ""))
    missing = [n for n in NEEDS.get(sec["key"], []) if not h.get(n)]
    return {"used": used, "missing": missing, "weak": bool(missing)}


# ------------------------------------------------------------------ 일관성 점검 (두 문서 전체를 한 번에)
CONSIST_SYSTEM = """당신은 보건의료 데이터 활용 신청 문서(연구계획서·심의신청서)의 검토자입니다. JSON 하나만 출력하세요.
할 일: 섹션들 사이, 그리고 섹션과 '자료' 사이에서 서로 어긋나는 내용만 찾습니다. 문장 다듬기·일반 조언은 하지 마세요.
또한 섹션 내용이 그 섹션의 '작성 지침'(서식)에서 크게 벗어나면(다른 섹션의 내용을 쓰거나 지침의 핵심 항목이 빠짐) level "주의", problem 앞에 "[서식 이탈]"을 붙여 알려 주세요.
찾을 것: 대상·선정/제외 기준, 기준군(대조군)·비교군 정의, 관찰 시작일·관찰기간, 결과변수, 분석 방법, 데이터 기간·기관·규모,
         가명처리·분석 장소·반출 범위, 연구 기간, 과제명·목적이 서로 다르거나 '자료'와 다른 곳.
각 문제는 관련 섹션 번호(예: P3, D5)를 2개 이상(또는 섹션 1개 + "자료") 적으세요. 없으면 빈 목록.
스키마: {"issues": [{"level": "오류"|"주의", "where": ["P3", "D5"|"자료"], "problem": str, "fix": str}]}"""


def consistency_input(ctx, all_docs, per_sec=1200):
    ids, lines = {}, []
    for d in all_docs:
        pre = "P" if d["doc_type"] == "연구계획서" else "D"
        for i, s in enumerate(d["sections"] or []):
            sid = f"{pre}{i + 1}"
            ids[sid] = {"doc_id": d["doc_id"], "doc_type": d["doc_type"], "key": s["key"], "title": s["title"]}
            text = (s.get("content") or "").strip()
            if text:
                lines.append({"번호": sid, "문서": d["doc_type"], "섹션": s["title"], "작성 지침": s.get("guide") or "",
                              "작성": sec_by(s), "내용": text[:per_sec]})
    body = {"자료": {k: v for k, v in ctx.items() if k in ("신청 정보", "연구 설계", "규모 사전검증", "코호트 탐색 결과")}
                    | {"활용 데이터": [{k: d[k] for k in ("기관", "데이터셋", "기간", "대상자(약)")} for d in ctx.get("활용 데이터", [])]},
            "섹션": lines}
    return ids, json.dumps(body, ensure_ascii=False, indent=1, default=str), len(lines)


def clean_issues(raw, ids):
    out = []
    for it in (raw or {}).get("issues", []) if isinstance(raw, dict) else []:
        if not isinstance(it, dict) or not str(it.get("problem") or "").strip():
            continue
        where = [w for w in (it.get("where") or []) if isinstance(w, str)]
        secs = [ids[w.strip().upper()] for w in where if w.strip().upper() in ids]
        if not secs:        # 존재하지 않는 섹션만 가리키면 버림 (AI가 지어낸 위치)
            continue
        out.append({"level": "오류" if it.get("level") == "오류" else "주의", "sections": secs,
                    "with_data": any(w.strip() == "자료" for w in where),
                    "problem": str(it["problem"]).strip()[:400], "fix": str(it.get("fix") or "").strip()[:400]})
    return out[:15]

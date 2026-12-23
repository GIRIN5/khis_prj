"""연구자 영역 API: 연구 설계(SFR-013) · 활용 신청 · 연구계획서(SFR-008) · 심의신청서(SFR-013)."""
import logging
import re

from fastapi import APIRouter, Body, Depends, HTTPException
from psycopg.types.json import Jsonb

from prototype.backend import design as D
from prototype.backend import docs as DOC
from prototype.backend import kb
from prototype.backend import appl_store as S
from backend.services import papers as P
from backend.services.ai_gateway import AIError, generate

router = APIRouter(prefix="/api/research", tags=["research"])


def _db():
    from backend.core.db import db
    yield from db()


def _app():
    import prototype.backend.proto_routes as a
    return a


def _ai_fail(e: AIError):
    logging.getLogger("hdp.ai").warning("AI 호출 실패: %s", str(e)[:300])      # 원인은 로그에만
    raise HTTPException(503, {"message": "지금은 AI 기능을 사용할 수 없습니다. 잠시 후 다시 시도해 주세요."})


# ================================================================ 연구 설계 (SFR-013)
@router.get("/examples")
def examples():
    return {"design": D.EXAMPLES}


def _design(conn, design_id):
    r = DOC.design_get(conn, design_id)
    if not r:
        raise HTTPException(404, "설계를 찾을 수 없습니다")
    return r


@router.get("/designs")
def designs(conn=Depends(_db)):
    return conn.execute(f"""SELECT design_id, design->>'title' title, intent_text, cohort_query_id,
                                   size_check->>'status' size_status, updated_at,
                                   (SELECT count(*) FROM hdp.aply_utztn_aply a WHERE a.rsch_design_sn=r.design_id) appl_cnt
                            FROM ({DOC.DESIGN_SQL}) r ORDER BY design_id DESC LIMIT 50""").fetchall()


@router.post("/designs")
def design_create(b: dict = Body(...), conn=Depends(_db)):
    """AI 설계 생성. manual=true 면 빈 설계(코호트 조건이 있으면 공통 대상으로)로 시작"""
    cmap = D.concept_map(conn)
    intent = (b.get("intent") or "").strip()
    cq = None
    if b.get("cohort_query_id"):
        cq = _app().cohort_get(conn, b["cohort_query_id"])
    meta = None
    if b.get("manual"):
        raw = D.empty_design()
        if cq:
            c = cq["criteria"]
            raw["population"].update({k: c.get(k) for k in ("gender", "age_min", "age_max", "period", "include", "exclude")})
        raw["title"] = intent[:80]
    else:
        if len(intent) < 5:
            raise HTTPException(400, "연구 의도를 한 문장 이상 입력하세요")
        try:
            raw, meta = generate(conn, "research-design", D.DESIGN_SYSTEM,
                                 D.design_prompt(intent, cmap, cq["criteria"] if cq else None),
                                 want_json=True, ref_type="design")
        except AIError as e:
            _ai_fail(e)
    design, warnings = D.validate_design(raw, cmap)
    did = conn.execute("""INSERT INTO hdp.aply_rsch_design (rsch_prps_cn, design_cn, vrfc_rslt_cn, clot_sn)
                          VALUES (%s,%s,%s,%s) RETURNING rsch_design_sn design_id""",
                       (intent, Jsonb(design), Jsonb(warnings), (meta or {}).get("call_id"))).fetchone()["design_id"]
    if meta:
        conn.execute("UPDATE hdp.ai_clot_log SET task_trgt_sn=%s WHERE clot_sn=%s", (did, meta["call_id"]))
    if b.get("cohort_query_id"):    # 출발한 코호트 질의를 이 설계에 연결 (질의 → 설계 FK)
        conn.execute("UPDATE hdp.aply_cohrt_inq SET rsch_design_sn=%s WHERE cohrt_inq_sn=%s AND rsch_design_sn IS NULL",
                     (did, b["cohort_query_id"]))
    return {**_design(conn, did), "raw": raw}


@router.get("/designs/{design_id}")
def design_get(design_id: int, conn=Depends(_db)):
    r = _design(conn, design_id)
    r["applications"] = conn.execute("SELECT aply_sn appl_id, ttl title, stts_cd status FROM hdp.aply_utztn_aply WHERE rsch_design_sn=%s",
                                     (design_id,)).fetchall()
    return r


@router.put("/designs/{design_id}")
def design_update(design_id: int, b: dict = Body(...), conn=Depends(_db)):
    _design(conn, design_id)
    design, warnings = D.validate_design(b["design"], D.concept_map(conn))
    conn.execute("""UPDATE hdp.aply_rsch_design SET design_cn=%s, vrfc_rslt_cn=%s, trgt_scl_cn=NULL, mdfcn_dt=now()
                    WHERE rsch_design_sn=%s""", (Jsonb(design), Jsonb(warnings), design_id))
    return _design(conn, design_id)


@router.get("/designs/{design_id}/applicability")
def design_applicability(design_id: int, conn=Depends(_db)):
    r = _design(conn, design_id)
    return D.applicability(conn, r["design"], D.concept_map(conn))


@router.post("/designs/{design_id}/size-check")
def size_check_start(design_id: int, conn=Depends(_db)):
    r = _design(conn, design_id)
    app = _app()
    ids = {}
    for g, nm in D.GROUPS:
        crit = D.group_criteria(r["design"], g)
        ids[g] = app.cohort_query({"criteria": crit, "nl_text": f"[연구설계 #{design_id}] {nm}", "design_id": design_id},
                                  conn)["query_id"]
    conn.execute("UPDATE hdp.aply_rsch_design SET trgt_scl_cn=%s WHERE rsch_design_sn=%s",
                 (Jsonb({"query_ids": ids, "status": "진행중"}), design_id))
    return {"query_ids": ids}


@router.get("/designs/{design_id}/size-check")
def size_check_status(design_id: int, conn=Depends(_db)):
    r = _design(conn, design_id)
    sc = r["size_check"]
    if not sc:
        return {"status": "미실행"}
    if sc.get("status") == "완료":
        return sc
    app = _app()
    groups = {g: app.cohort_status(qid, conn)["dispatches"] for g, qid in sc["query_ids"].items()}
    done = all(x["status"] in ("DONE", "ERROR") for ds in groups.values() for x in ds)
    out = {"status": "완료" if done else "진행중", "query_ids": sc["query_ids"], "groups": groups}
    if done:
        summary, warnings = D.size_summary(groups)
        out.update(summary=summary, warnings=warnings)
        slim = {g: [{"org_id": x["org_id"], "org_nm": x["org_nm"], "status": x["status"], "result": x["result"]}
                    for x in ds] for g, ds in groups.items()}
        conn.execute("UPDATE hdp.aply_rsch_design SET trgt_scl_cn=%s WHERE rsch_design_sn=%s",
                     (Jsonb({**out, "groups": slim}), design_id))
    return out


# ================================================================ 활용 신청
EDITABLE = ("request_type", "applicant_nm", "affiliation", "title", "purpose", "meta_dataset_ids", "cohort_query_id",
            "design_id", "provide_type")


def _appl(conn, appl_id):
    a = S.get(conn, appl_id)
    if not a:
        raise HTTPException(404, "신청을 찾을 수 없습니다")
    return a


def _doc_progress(doc):
    secs = doc["sections"]
    return {"doc_id": doc["doc_id"], "doc_type": doc["doc_type"], "template_id": doc["template_id"],
            "total": len(secs), "filled": sum(1 for s in secs if (s.get("content") or "").strip()),
            "ai": sum(1 for s in secs if s.get("origin") == "ai"),
            "edited": sum(1 for s in secs if s.get("origin") == "edited"), "updated_at": doc["updated_at"]}


def appl_detail(conn, appl_id):
    a = _appl(conn, appl_id)
    vids = DOC.appl_versions(conn, a)
    a["datasets"] = conn.execute("""SELECT d.datst_sn dataset_id, coalesce(s.title, d.datst_cd) title, d.datst_se_cd category, d.datst_type_cd dataset_type,
                                           o.inst_nm org_nm, s.person_cnt persons, v.datst_ver_sn dataset_version_id, v.ver_seq version_seq,
                                           CASE s.access_type_cd WHEN 'PORTAL' THEN '포털신청' ELSE '링크연결' END access_type, s.access_url
                                    FROM hdp.mtdt_datst_ver v JOIN hdp.mtdt_datst d USING (datst_sn)
                                    LEFT JOIN LATERAL (SELECT x.ttl title, x.trpr_cnt person_cnt, f.aply_mth_cd access_type_cd, f.acs_url_addr access_url FROM hdp.srch_doc x
                                                       JOIN hdp.mtdt_pvsn f USING (pvsn_sn) WHERE x.datst_sn=d.datst_sn
                                                       ORDER BY (x.pvsn_cd=d.datst_cd) DESC LIMIT 1) s ON TRUE
                                    LEFT JOIN hdp.com_inst o ON o.inst_sn=v.pvsn_inst_sn
                                    WHERE v.datst_ver_sn = ANY(%s) ORDER BY d.datst_sn""", (vids,)).fetchall()
    a["dataset_ids"] = [d["dataset_id"] for d in a["datasets"]]
    dz = DOC.design_get(conn, a["design_id"])
    a["design"] = {"design_id": dz["design_id"], "title": (dz["design"] or {}).get("title"),
                   "size_status": (dz["size_check"] or {}).get("status")} if dz else None
    a["cohort"] = None
    if a["cohort_query_id"]:
        q = _app().cohort_status(a["cohort_query_id"], conn)
        a["cohort"] = {"query_id": q["query_id"], "nl_text": q["nl_text"],
                       "total": sum((x["result"] or {}).get("total") or 0 for x in q["dispatches"] if x["status"] == "DONE")}
    a["docs"] = [_doc_progress(d) for d in S.docs_of(conn, appl_id)]
    a["history"] = S.history(conn, appl_id)
    a["type_suggest"] = dict(zip(("request_type", "evidence"), DOC.detect_type(f'{a["title"] or ""} {a["purpose"] or ""}')))
    return a


@router.get("/detect-type")
def detect_type(text: str = ""):
    t, ev = DOC.detect_type(text)
    return {"request_type": t, "evidence": ev}


@router.get("/applications")
def my_applications(conn=Depends(_db)):
    rows = conn.execute(f"""SELECT a.appl_id, a.request_type, a.title, a.status, a.updated_at, a.submitted_at,
                                   cardinality(a.meta_dataset_ids) ds_cnt, a.design_id, a.cohort_query_id,
                                   (SELECT json_agg(json_build_object('doc_type', d.doc_type_cd, 'sections', d.sect_cn))
                                    FROM hdp.aply_doc d WHERE d.aply_sn=a.appl_id AND (d.now_yn = 'Y')) docs
                            FROM ({S.APPL_SQL}) a ORDER BY a.appl_id DESC""").fetchall()
    for r in rows:
        r["docs"] = [{"doc_type": d["doc_type"], "total": len(d["sections"]),
                      "filled": sum(1 for s in d["sections"] if (s.get("content") or "").strip())}
                     for d in (r["docs"] or [])]
    return rows


@router.post("/applications")
def appl_create(b: dict = Body(...), conn=Depends(_db)):
    vals = {k: b.get(k) for k in EDITABLE}
    vals["request_type"] = vals["request_type"] if vals["request_type"] in DOC.REQUEST_TYPES else "중개포털"
    vals["meta_dataset_ids"] = [int(x) for x in vals["meta_dataset_ids"] or b.get("dataset_ids") or []]
    if vals["design_id"] and not vals["title"]:
        t = conn.execute("SELECT design_cn->>'title' t, design_cn->>'objective' o FROM hdp.aply_rsch_design WHERE rsch_design_sn=%s",
                         (vals["design_id"],)).fetchone()
        if t:
            vals["title"], vals["purpose"] = t["t"], vals["purpose"] or t["o"]
    if vals["design_id"] and not vals["meta_dataset_ids"]:   # 설계에서 온 경우: 코호트를 집계한 의료기관 데이터셋 자동 담기
        vals["meta_dataset_ids"] = [r["dataset_id"] for r in conn.execute(
            "SELECT datst_sn dataset_id FROM hdp.mtdt_datst WHERE sou_lnkg_nm LIKE 'agent:%%' AND now_ver_sn IS NOT NULL")]
    vals["provide_type"] = vals["provide_type"] or "안심활용센터"
    with conn.transaction():
        aid = S.create(conn, vals)
        S.add_hist(conn, aid, "작성중", "신청서 작성 시작", vals.get("applicant_nm"))
    return appl_detail(conn, aid)


@router.get("/applications/{appl_id}")
def appl_get(appl_id: int, conn=Depends(_db)):
    return appl_detail(conn, appl_id)


@router.put("/applications/{appl_id}")
def appl_update(appl_id: int, b: dict = Body(...), conn=Depends(_db)):
    a = _appl(conn, appl_id)
    if a["status"] not in ("작성중", "보완요청"):
        raise HTTPException(409, "제출된 신청은 수정할 수 없습니다")
    sets = {k: b[k] for k in EDITABLE if k in b}
    if "request_type" in sets and sets["request_type"] not in DOC.REQUEST_TYPES:
        raise HTTPException(400, "신청 유형 오류")
    if sets:
        S.update(conn, appl_id, dict(sets))
    # 신청 유형이 바뀌면 아직 쓰지 않은 연구계획서는 새 유형 서식으로 교체
    if "request_type" in sets and sets["request_type"] != a["request_type"]:
        doc = next(iter(S.docs_of(conn, appl_id, "연구계획서")), None)
        if doc and not any((s.get("content") or "").strip() for s in doc["sections"]) and not S.versions(conn, doc):
            S.doc_delete(conn, doc["doc_id"])
    return appl_detail(conn, appl_id)


@router.post("/applications/{appl_id}/docs/{doc_type}")
def doc_ensure(appl_id: int, doc_type: str, conn=Depends(_db)):
    if doc_type not in DOC.DOC_TYPES:
        raise HTTPException(400, "문서 유형 오류")
    a = _appl(conn, appl_id)
    doc = next(iter(S.docs_of(conn, appl_id, doc_type)), None)
    if not doc:
        tpl = DOC.pick_template(conn, doc_type, a["request_type"])
        if not tpl:
            raise HTTPException(500, "서식이 없습니다 (setup 실행 필요)")
        doc = S.doc_create(conn, appl_id, doc_type, tpl, DOC.new_sections(tpl))
    return doc_get(doc["doc_id"], conn)


@router.post("/applications/{appl_id}/submit")
def appl_submit(appl_id: int, conn=Depends(_db)):
    a = _appl(conn, appl_id)
    if a["status"] not in ("작성중", "보완요청"):
        raise HTTPException(409, "이미 제출된 신청입니다")
    problems = []
    if not (a["title"] or "").strip():
        problems.append("연구과제명이 없습니다")
    if not (a["applicant_nm"] or "").strip():
        problems.append("신청자 이름이 없습니다")
    if not a["meta_dataset_ids"]:
        problems.append("활용 데이터셋이 없습니다")
    docs = {d["doc_type"]: d for d in S.docs_of(conn, appl_id)}
    for t in DOC.DOC_TYPES:
        d = docs.get(t)
        if not d:
            problems.append(f"{t}를 작성하지 않았습니다"); continue
        full = doc_get(d["doc_id"], conn)
        empty = [s["title"] for s in full["sections"] if not (s["content"] or "").strip()
                 and not (s.get("fixed_block") or {}).get("type") == "table"]
        errs = [s["title"] for s in full["sections"] if any(c["level"] == "error" for c in s["checks"])
                and (s["content"] or "").strip()]
        if empty:
            problems.append(f"{t}: 빈 섹션 - {', '.join(empty)}")
        if errs:
            problems.append(f"{t}: 오류가 있는 섹션 - {', '.join(errs)}")
    if problems:
        raise HTTPException(422, {"message": "제출 전에 확인할 것이 있습니다", "problems": problems})
    with conn.transaction():
        for d in docs.values():
            _snapshot(conn, d, "제출본")
        S.pin_versions(conn, appl_id)     # 제출 시점의 메타데이터 버전을 고정 (이후 메타데이터가 바뀌어도 신청 시점 기준)
        conn.execute("UPDATE hdp.aply_utztn_aply SET stts_cd='접수', sbmsn_dt=now(), mdfcn_dt=now() WHERE aply_sn=%s",
                     (appl_id,))
        conn.execute("""INSERT INTO hdp.com_evt_log (evt_se_cd, evt_cd, trgt_cn) SELECT '이용', 'APPLY', s.pvsn_cd FROM hdp.srch_doc s
                        JOIN hdp.mtdt_datst d USING (datst_sn) WHERE s.datst_sn = ANY(%s) AND s.pvsn_cd = d.datst_cd""", (a["meta_dataset_ids"],))
        S.add_hist(conn, appl_id, "접수", "온라인 제출", a["applicant_nm"])
    # 제출된 연구계획서는 '비슷한 포털 연구계획서' 검색 대상 (v0.3: 신청 문서를 직접 찾으므로 따로 색인하지 않음)
    return appl_detail(conn, appl_id)


# ================================================================ 신청 문서 (연구계획서 · 심의신청서)
def _doc(conn, doc_id):
    d = S.doc(conn, doc_id)
    if not d:
        raise HTTPException(404, "문서를 찾을 수 없습니다")
    return d


def _refs(conn, ids, ext=None):
    """인용 문헌 = 지식베이스 자료(doc_id: PubMed 인용·포털 연구계획서). 번호는 이 순서대로 [1],[2]..."""
    rows = {r["doc_id"]: r for r in kb.docs_by_ids(conn, ids)}
    return [rows[i] for i in ids or [] if i in rows] + [{**e, "ext": True} for e in ext or []]


def _doc_env(conn, doc):
    a = _appl(conn, doc["appl_id"])
    cmap = D.concept_map(conn)
    datasets, design, cohort = DOC.load_inputs(conn, a)
    ctx = DOC.build_context(conn, a, datasets, design, cohort, cmap)
    tpl = DOC.template(conn, doc["template_id"])
    return a, cmap, datasets, design, ctx, tpl


@router.get("/docs/{doc_id}")
def doc_get(doc_id: int, conn=Depends(_db)):
    doc = _doc(conn, doc_id)
    a, cmap, datasets, design, ctx, tpl = _doc_env(conn, doc)
    refs = _refs(conn, doc["refs"], doc.get("ext_refs"))
    allowed = DOC.allowed_numbers(ctx)
    h = DOC.ctx_hash(ctx)
    all_docs = DOC.appl_docs(conn, doc["appl_id"])
    for s in doc["sections"]:
        _decorate(s, doc, all_docs, datasets, design, cmap, ctx, refs, allowed, h)
    doc["refs_detail"] = refs
    doc["readiness"] = DOC.readiness(ctx, refs)
    doc["sibling"] = [{"doc_id": d["doc_id"], "doc_type": d["doc_type"],
                       "filled": sum(1 for x in d["sections"] or [] if (x.get("content") or "").strip())}
                      for d in all_docs if d["doc_id"] != doc_id]
    doc["hints"] = DOC.feedback(conn, doc["template_id"])
    doc["template"] = {"template_id": tpl["template_id"], "template_nm": tpl["template_nm"], "version": tpl["version"]}
    doc["application"] = {"appl_id": a["appl_id"], "title": a["title"], "request_type": a["request_type"],
                          "status": a["status"]}
    doc["context"] = ctx
    doc["versions"] = S.versions(conn, doc)
    return doc


def _decorate(s, doc, all_docs, datasets, design, cmap, ctx, refs, allowed, h):
    """화면용 계산 값: 고정 표, 검증, 다시 생성 권장(자료 변경), 다른 섹션 변경, 사용 근거"""
    others = DOC.other_sections(all_docs, doc["doc_id"], s["key"])
    s["fixed_block"] = DOC.fixed_block(s["fixed"], datasets, design, cmap) if s.get("fixed") else None
    s["checks"] = DOC.check_section(s, refs, allowed, s["fixed_block"])
    s["stale"] = bool(s.get("ctx_hash")) and s["ctx_hash"] != h
    s["others_changed"] = s.get("origin") == "ai" and bool(s.get("others_hash")) and s["others_hash"] != DOC.others_hash(others)
    s["basis"] = DOC.basis(s, ctx, refs, others)
    return others


VIEW_KEYS = ("fixed_block", "stale", "others_changed", "basis", "checks", "_saved")


def _save_sections(conn, doc_id, sections):
    clean = [{k: v for k, v in s.items() if k not in VIEW_KEYS} for s in sections]
    S.doc_save(conn, doc_id, sections=clean)


def _editable(conn, doc):
    st = conn.execute("SELECT stts_cd status_cd FROM hdp.aply_utztn_aply WHERE aply_sn=%s", (doc["appl_id"],)).fetchone()["status_cd"]
    if st not in ("작성중", "보완요청"):
        raise HTTPException(409, "제출된 문서는 수정할 수 없습니다")


@router.post("/docs/{doc_id}/sections/{key}/generate")
def section_generate(doc_id: int, key: str, b: dict = Body(default={}), conn=Depends(_db)):
    doc = _doc(conn, doc_id)
    _editable(conn, doc)
    a, cmap, datasets, design, ctx, tpl = _doc_env(conn, doc)
    sec = next((s for s in doc["sections"] if s["key"] == key), None)
    if not sec:
        raise HTTPException(404, "섹션 없음")
    refs = _refs(conn, doc["refs"], doc.get("ext_refs"))
    instruction = (b.get("instruction") or "").strip() or None
    ready = DOC.readiness(ctx, refs)
    if not ready["ok"] and not (instruction and (sec.get("content") or "").strip()):
        raise HTTPException(422, {"message": "AI가 참고할 자료가 부족해 작성하지 않았습니다. 먼저 채워 주세요: "
                                             + " / ".join(ready["missing"]), "missing": ready["missing"]})
    hints = DOC.feedback(conn, doc["template_id"]).get(key, {})
    fixed = DOC.fixed_block(sec["fixed"], datasets, design, cmap) if sec.get("fixed") else None
    all_docs = DOC.appl_docs(conn, doc["appl_id"])
    others = DOC.other_sections(all_docs, doc_id, key)
    try:
        text, meta = generate(conn, "doc-writer", DOC.system_prompt(doc["doc_type"]),
                              DOC.section_prompt(doc["doc_type"], tpl, sec, ctx, refs, hints.get("examples"), fixed,
                                                 instruction, sec.get("content"), others),
                              ref_type="doc", ref_id=doc_id)
    except AIError as e:
        _ai_fail(e)
    sec.update(content=text, ai_text=text, origin="ai", ctx_hash=DOC.ctx_hash(ctx), instruction=instruction,
               others_hash=DOC.others_hash(others), others_used=[f'{o["doc_type"]}·{o["title"]}' for o in others],
               ai={k: meta.get(k) for k in ("call_id", "model_id", "version", "endpoint_id", "model_name", "latency_ms", "fallback")})
    _save_sections(conn, doc_id, doc["sections"])
    cited = [r["doc_id"] for i, r in enumerate(refs) if r.get("doc_id") and f"[{i + 1}]" in text]
    if cited:
        kb.log_usage(conn, cited, doc["doc_type"], doc_id)
    _decorate(sec, doc, DOC.appl_docs(conn, doc["appl_id"]), datasets, design, cmap, ctx, refs,
              DOC.allowed_numbers(ctx), DOC.ctx_hash(ctx))
    return sec


@router.put("/docs/{doc_id}/sections/{key}")
def section_save(doc_id: int, key: str, b: dict = Body(...), conn=Depends(_db)):
    doc = _doc(conn, doc_id)
    _editable(conn, doc)
    sec = next((s for s in doc["sections"] if s["key"] == key), None)
    if not sec:
        raise HTTPException(404, "섹션 없음")
    content = b.get("content") or ""
    if content != sec.get("content"):
        sec["content"] = content
        sec["origin"] = "empty" if not content.strip() else ("ai" if content == sec.get("ai_text") else "edited")
        _save_sections(conn, doc_id, doc["sections"])
    a, cmap, datasets, design, ctx, tpl = _doc_env(conn, doc)
    _decorate(sec, doc, DOC.appl_docs(conn, doc["appl_id"]), datasets, design, cmap, ctx, _refs(conn, doc["refs"], doc.get("ext_refs")),
              DOC.allowed_numbers(ctx), DOC.ctx_hash(ctx))
    return sec


@router.put("/docs/{doc_id}/refs")
def doc_refs(doc_id: int, b: dict = Body(...), conn=Depends(_db)):
    doc = _doc(conn, doc_id)
    _editable(conn, doc)
    ids = [int(x) for x in b.get("doc_ids") or []]
    if b.get("add_pmids"):          # PubMed 논문을 인용 목록에 추가 (pmd → 인용 문헌으로 등록)
        ids += [i for i in P.to_kb(conn, [str(x) for x in b["add_pmids"]]) if i not in ids]
    ids = ids[:15]
    ext = []
    S.doc_save(conn, doc_id, refs=ids, ext_refs=ext)
    return {"refs": _refs(conn, ids, ext), "ext_refs": ext}


@router.get("/docs/{doc_id}/recommend")
def doc_recommend(doc_id: int, q: str = "", conn=Depends(_db)):
    """선행연구 추천 (11/04: 화면에서 필요한 곳에 배치). ① 담은 데이터셋으로 실제 연구된 논문(검수·승인)
    ② 과제명·목적·설계 개념으로 PubMed 최근 5년 검색 ③ 비슷한 포털 연구계획서"""
    doc = _doc(conn, doc_id)
    a = _appl(conn, doc["appl_id"])
    cmap = D.concept_map(conn)
    datasets, design, _ = DOC.load_inputs(conn, a)
    query, kws = DOC.search_terms(a, datasets, design, cmap)
    cited = {r["source_key"] for r in conn.execute(
        "SELECT src_idntf_no source_key FROM hdp.rsch_ltrt WHERE src_cd='PUBMED' AND ltrt_sn = ANY(%s)", (list(doc["refs"] or []),))}
    linked = []
    for d in datasets:
        for p in P.dataset_papers(conn, d["dataset_id"], limit=5):
            linked.append({**p, "dataset_title": d["title"], "cited": p["pmid"] in cited})
    search_q = q.strip() or " ".join(filter(None, [a.get("title"), " ".join(kws[:4])]))
    res = P.search(conn, search_q, limit=10) if search_q else {"items": [], "mode": "-", "query_used": "", "total": 0}
    for p in res["items"]:
        p["cited"] = p["pmid"] in cited
    similar = []
    if query.strip():
        similar, _ = kb.search(conn, query, k=4, keywords=kws, doc_types=["포털 연구계획서"])
        similar = [x for x in similar if x["title"] != a["title"]]
    return {"query": search_q, "query_used": res.get("query_used"), "mode": res.get("mode"), "total": res.get("total"),
            "linked": linked, "papers": res["items"], "similar": similar}


@router.post("/applications/{appl_id}/consistency")
def doc_consistency(appl_id: int, conn=Depends(_db)):
    """연구계획서·심의신청서 전체를 AI가 한 번에 읽고 서로(또는 자료와) 어긋나는 곳만 찾는다. 글은 고치지 않음"""
    a = _appl(conn, appl_id)
    all_docs = DOC.appl_docs(conn, appl_id)
    cmap = D.concept_map(conn)
    datasets, design, cohort = DOC.load_inputs(conn, a)
    ctx = DOC.build_context(conn, a, datasets, design, cohort, cmap)
    ids, body, n = DOC.consistency_input(ctx, all_docs)
    empty = [{"doc_type": d["doc_type"], "key": x["key"], "title": x["title"]}
             for d in all_docs for x in d["sections"] or [] if not (x.get("content") or "").strip()]
    if n < 2:
        raise HTTPException(422, "점검하려면 작성된 섹션이 2개 이상 있어야 합니다")
    try:
        raw, meta = generate(conn, "doc-writer", DOC.CONSIST_SYSTEM, body, want_json=True,
                             ref_type="doc_consistency", ref_id=appl_id)
    except AIError as e:
        _ai_fail(e)
    return {"issues": DOC.clean_issues(raw, ids), "checked": n, "empty": empty,
            "ai": {k: meta[k] for k in ("model_name", "latency_ms", "fallback")}}


def _snapshot(conn, doc, memo):
    ver = S.snapshot(conn, doc, memo)
    DOC.record_edits(conn, doc)
    return ver


@router.post("/docs/{doc_id}/versions")
def doc_version_save(doc_id: int, b: dict = Body(default={}), conn=Depends(_db)):
    doc = _doc(conn, doc_id)
    ver = _snapshot(conn, doc, b.get("memo") or "임시저장")
    return {"version": ver}


@router.get("/docs/{doc_id}/versions/{version}")
def doc_version_get(doc_id: int, version: int, conn=Depends(_db)):
    v = S.version_get(conn, _doc(conn, doc_id), version)
    if not v:
        raise HTTPException(404)
    return v


# ================================================================ 관리자: 신청·심의 관리
admin = APIRouter(prefix="/api/admin/applications", tags=["admin"])
FLOW = ["접수", "서류검토", "DRB심의", "승인", "제공완료"]


@admin.get("")
def admin_list(conn=Depends(_db)):
    rows = conn.execute(f"""SELECT a.*, cardinality(a.meta_dataset_ids) ds_cnt FROM ({S.APPL_SQL}) a
                            WHERE a.status <> '작성중' ORDER BY coalesce(a.submitted_at, a.created_at) DESC""").fetchall()
    for r in rows:
        r["history"] = S.history(conn, r["appl_id"])
    return {"flow": FLOW, "items": rows}


@admin.get("/{appl_id}")
def admin_get(appl_id: int, conn=Depends(_db)):
    a = appl_detail(conn, appl_id)
    a["documents"] = [doc_get(d["doc_id"], conn) for d in a["docs"]]
    if a["design_id"]:
        r = _design(conn, a["design_id"])
        cmap = D.concept_map(conn)
        a["design_full"] = {"design": r["design"], "described": D.describe_design(r["design"], cmap),
                            "group_table": D.group_table(r["design"], cmap), "size_check": r["size_check"]}
    return a


@admin.post("/{appl_id}/status")
def admin_status(appl_id: int, b: dict = Body(...), conn=Depends(_db)):
    _appl(conn, appl_id)
    st = b.get("status")
    if st not in FLOW + ["반려", "보완요청"]:
        raise HTTPException(400, "상태 값 오류")
    with conn.transaction():
        conn.execute("UPDATE hdp.aply_utztn_aply SET stts_cd=%s, mdfcn_dt=now() WHERE aply_sn=%s", (st, appl_id))
        S.add_hist(conn, appl_id, st, b.get("memo") or "관리자 처리", "관리자")
    return appl_detail(conn, appl_id)

"""2·3차 기능 API (꺼 둠) — Agent 수신 · 표준 개념 · 코호트(Lv3) · 운영 현황 · 서버 준비 확인(/api/stats)

예전 portal/app.py 에 함께 있던 것을 떼어 냄 (11/25 코드 정리). 운영(APP_ENV=prod)에서는 기능 스위치로 503 '준비 중'
"""
import hashlib
import hmac
import json
import re
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Body, Depends, Header, HTTPException
from psycopg.types.json import Jsonb

from backend.core import config
from backend.core.db import db
from prototype.backend.vocab import TABLE_KOR

router = APIRouter()


def log_if(conn, org, if_type, status, record_cnt=None, nbytes=None, message=None):
    """연계 실행 기록 → cmm.event_log (이벤트 종류 '연계', 대상 = Agent 코드)"""
    conn.execute("INSERT INTO hdp.com_evt_log (evt_se_cd, evt_cd, trgt_cn, stts_cd, nocs, trsm_cpct, msg_cn) "
                 "VALUES ('연계',%s,%s,%s,%s,%s,%s)", (if_type, org, status, record_cnt, nbytes, message))


# =====================================================================
# Agent 전용 API (병원 Agent가 호출) — v0.3: cmm.agent (키는 해시로만 보관)
# =====================================================================
def key_hash(key: str) -> str:
    return "sha256:" + hashlib.sha256((key or "").encode()).hexdigest()


def agent_auth(x_agent_key: str = Header(...), x_org_id: str = Header(...), conn=Depends(db)):
    row = conn.execute("SELECT cert_hash_no api_key_hash FROM hdp.com_agt WHERE agt_cd=%s", (x_org_id,)).fetchone()
    if not row or not hmac.compare_digest(row["api_key_hash"], key_hash(x_agent_key)):
        raise HTTPException(401, "Agent 인증 실패")
    return x_org_id


def _agent_id(conn, org):
    return conn.execute("SELECT agt_sn agent_id FROM hdp.com_agt WHERE agt_cd=%s", (org,)).fetchone()["agent_id"]


@router.post("/api/agent/heartbeat", tags=["agent"])
def heartbeat(body: dict = Body(...), org=Depends(agent_auth), conn=Depends(db)):
    conn.execute("UPDATE hdp.com_agt SET last_lnkg_idnty_dt=now(), agt_ver_nm=%s, stts_cd='정상' WHERE agt_cd=%s",
                 (body.get("version"), org))
    return {"ok": True}


@router.get("/api/agent/std-terms", tags=["agent"])
def std_terms(org=Depends(agent_auth), conn=Depends(db)):
    """표준 용어 (코드 그룹 STD_TERM)"""
    return conn.execute("""SELECT v.cd term_id, v.cd_nm term_nm, v.jgmt_word_list[1] description, v.col_ptrn_list[1] column_nm
                           FROM hdp.com_cd v JOIN hdp.com_cd_group s USING (cd_group_sn) WHERE s.cd_group_cd='STD_TERM'""").fetchall()


@router.get("/api/agent/concepts", tags=["agent"])
def agent_concepts(org=Depends(agent_auth), conn=Depends(db)):
    from prototype.backend import criteria as CR
    return conn.execute(f"SELECT concept_id, concept_name, concept_kor, domain_id FROM ({CR.CONCEPT_SQL}) c").fetchall()


PII_COL = re.compile(r"(person_source_value|(^|_)(name|nm)$|rrn|jumin|phone|tel|addr|email)")


def _agent_elems(conn, dataset_id):
    """지난번 받은 항목 (현재 버전, 없으면 가장 최근 버전)"""
    v = conn.execute("""SELECT coalesce(d.now_ver_sn, (SELECT max(datst_ver_sn) FROM hdp.mtdt_datst_ver x
                                                                  WHERE x.datst_sn=d.datst_sn)) v
                        FROM hdp.mtdt_datst d WHERE d.datst_sn=%s""", (dataset_id,)).fetchone()["v"]
    return {r["k"]: (r["data_type_txt"], r["column_ko_nm"]) for r in conn.execute(
        """SELECT t.tbl_eng_nm||'.'||e.col_nm k, e.data_frm_nm data_type_txt, e.col_korn_nm column_ko_nm FROM hdp.mtdt_datst_artcl e
           JOIN hdp.mtdt_datst_tbl t USING (datst_tbl_sn) WHERE t.datst_ver_sn=%s""", (v,))} if v else {}


@router.post("/api/agent/metadata", tags=["agent"])
def receive_metadata(p: dict = Body(...), org=Depends(agent_auth), conn=Depends(db)):
    """Agent 메타데이터 수신 → 포털 2차 개인정보 검수 → meta.* 버전 등록(첫 전송은 바로 적용, 이후 변경은 관리자 승인 대기)
    검수 결과·항목 변경은 cmm.audit_log, 품질 진단은 meta.quality_result, 연계 기록은 cmm.event_log"""
    from backend.services import metadata as M
    from prototype.backend import agent_sync as AS
    nbytes = len(json.dumps(p, ensure_ascii=False).encode())
    code = f"AGENT-{org}-{p['dataset_key']}"[:40]
    with conn.transaction():
        prev = conn.execute("SELECT datst_sn dataset_id FROM hdp.mtdt_datst WHERE datst_cd=%s", (code,)).fetchone()
        old_elems = _agent_elems(conn, prev["dataset_id"]) if prev else {}
        new_elems = {f'{t["table_nm"]}.{e["column_nm"]}': (e["data_type"], e["element_nm"])
                     for t in p["tables"] for e in t["elements"]}
        diff = {"added": sorted(set(new_elems) - set(old_elems)),
                "removed": sorted(set(old_elems) - set(new_elems)),
                "changed": sorted(k for k in set(new_elems) & set(old_elems) if new_elems[k] != old_elems[k])}
        changed = not prev or any(diff.values())

        # 포털 측 2차 검수: Agent가 놓친 개인정보 컬럼이 있으면 반려 (등록하지 않음)
        leaked = [k for k in new_elems if PII_COL.search(k.split(".")[1])]
        status = "반려" if leaked else "게시"
        reason = (f"개인정보 의심 항목 포함: {', '.join(leaked)}" if leaked else
                  f"Agent가 개인정보 {len(p.get('pii_findings') or [])}건을 탐지·제외함. 자동 승인")
        org_nm = conn.execute("SELECT o.inst_nm org_nm FROM hdp.com_agt a JOIN hdp.com_inst o USING (inst_sn) WHERE a.agt_cd=%s",
                              (org,)).fetchone()["org_nm"]
        vid = None
        if not leaked:
            vid = AS.sync_agent(conn, org, org_nm, {**p, "tables": [{**t, "table_kor": TABLE_KOR.get(t["table_nm"], (None, None))[0]}
                                                                for t in p["tables"]]})
        ds = conn.execute("SELECT datst_sn dataset_id FROM hdp.mtdt_datst WHERE datst_cd=%s", (code,)).fetchone()
        ds_id = ds["dataset_id"] if ds else 0
        version = conn.execute("SELECT ver_seq version_no FROM hdp.mtdt_datst_ver WHERE datst_ver_sn=%s",
                               (vid,)).fetchone()["version_no"] if vid else None
        conn.execute("""INSERT INTO hdp.com_chg_hstry (trgt_tbl_nm, trgt_sn, chg_se_cd, chg_aftr_cn, chg_rsn_cn, chnrg_id)
                        VALUES ('meta.dataset',%s,'검수',%s,%s,'포털 자동 검수')""",
                     (ds_id, Jsonb(p.get("pii_findings") or []), f"{'반려' if leaked else '자동승인'}: {reason} [{code}]"))
        if vid and changed and prev:
            conn.execute("""INSERT INTO hdp.com_chg_hstry (trgt_tbl_nm, trgt_sn, chg_se_cd, chg_aftr_cn, chg_rsn_cn, chnrg_id)
                            VALUES ('meta.dataset',%s,'수정',%s,%s,'Agent')""", (ds_id, Jsonb(diff), f"항목정의서 개정 v{version}"))
        if vid:
            with conn.cursor() as cur:
                cur.executemany(
                    """INSERT INTO hdp.mtdt_qlty_dgns_rslt (datst_ver_sn, datst_tbl_sn, artcl_sn, dgns_rul_cd, insp_nocs, err_nocs, err_rt)
                       SELECT %(v)s, t.datst_tbl_sn, e.artcl_sn, %(rule)s, %(chk)s, %(err)s, %(ratio)s
                       FROM (SELECT 1) one
                       LEFT JOIN hdp.mtdt_datst_tbl t ON t.datst_ver_sn=%(v)s AND lower(t.tbl_eng_nm)=lower(split_part(%(tg)s,'.',1))
                       LEFT JOIN hdp.mtdt_datst_artcl e ON e.datst_tbl_sn=t.datst_tbl_sn AND lower(e.col_nm)=lower(split_part(%(tg)s,'.',2))""",
                    [{"v": vid, "rule": q["rule_id"], "chk": q["checked_cnt"], "err": q["error_cnt"], "ratio": q["error_ratio"],
                      "tg": q.get("target") or ""} for q in p.get("quality") or []])
                # 규칙 이름·유형은 코드 그룹 QUALITY_RULE (처음 보는 규칙이면 추가)
                cur.executemany(
                    """INSERT INTO hdp.com_cd (cd_group_sn, cd, cd_nm, dmn_cd)
                       SELECT cd_group_sn, %s, %s, %s FROM hdp.com_cd_group WHERE cd_group_cd='QUALITY_RULE' ON CONFLICT DO NOTHING""",
                    [(q["rule_id"], q["rule_nm"], q["rule_type"]) for q in p.get("quality") or []])
        log_if(conn, org, "메타데이터 전송", "성공", len(new_elems), nbytes, f"v{version or '-'} {status}")
    summary = f'+{len(diff["added"])} -{len(diff["removed"])} ~{len(diff["changed"])}' if changed else "변경없음"
    return {"dataset_id": ds_id, "status": status, "version": version, "diff_summary": summary}


# 코호트 전달 상태: DB(v0.3) 대기/전송/완료/실패 ↔ Agent·화면 PENDING/SENT/DONE/ERROR
ST_API = {"대기": "PENDING", "전송": "SENT", "완료": "DONE", "실패": "ERROR"}


@router.get("/api/agent/tasks", tags=["agent"])
def agent_tasks(org=Depends(agent_auth), conn=Depends(db)):
    conn.execute("UPDATE hdp.com_agt SET last_lnkg_idnty_dt=now(), stts_cd='정상' WHERE agt_cd=%s", (org,))
    return conn.execute(
        "UPDATE hdp.aply_cohrt_inq_cnvy d SET stts_cd='전송', trsm_dt=now() FROM hdp.aply_cohrt_inq q "
        "WHERE d.cohrt_inq_sn=q.cohrt_inq_sn AND d.agt_sn=%s AND d.stts_cd='대기' "
        "RETURNING d.cnvy_sn dispatch_id, d.cohrt_inq_sn AS query_id, coalesce(q.expn_cnd_cn, q.cnd_cn) AS criteria",
        (_agent_id(conn, org),)).fetchall()


@router.post("/api/agent/tasks/{dispatch_id}/result", tags=["agent"])
def agent_result(dispatch_id: int, body: dict = Body(...), org=Depends(agent_auth), conn=Depends(db)):
    aid = _agent_id(conn, org)
    if body.get("ok"):
        res = body["result"]
        conn.execute("UPDATE hdp.aply_cohrt_inq_cnvy SET stts_cd='완료', cmptn_dt=now(), rslt_cn=%s, req_ms=%s "
                     "WHERE cnvy_sn=%s AND agt_sn=%s", (Jsonb(res), res.get("elapsed_ms"), dispatch_id, aid))
        log_if(conn, org, "코호트 결과 회신", "성공", 1, len(json.dumps(res).encode()), f"dispatch #{dispatch_id}")
    else:
        conn.execute("UPDATE hdp.aply_cohrt_inq_cnvy SET stts_cd='실패', cmptn_dt=now(), err_cn=%s "
                     "WHERE cnvy_sn=%s AND agt_sn=%s", (body.get("error"), dispatch_id, aid))
        log_if(conn, org, "코호트 결과 회신", "실패", 0, None, body.get("error"))
    return {"ok": True}


# =====================================================================
# 사용자 화면용 API  (v0.2의 /api/datamap · /api/datasets · /api/elements 는 화면이 /api/v2/* 로 옮겨 삭제)
# =====================================================================
@router.get("/api/stats")
def stats(conn=Depends(db)):
    """서버 준비 확인용 (start_all.bat 이 켜질 때까지 이 주소를 확인함) + 간단 현황"""
    return conn.execute("""SELECT (SELECT count(*) FROM hdp.com_inst) orgs, (SELECT count(*) FROM hdp.mtdt_datst) datasets,
                                  (SELECT count(*) FROM hdp.mtdt_pvsn) offerings, (SELECT count(*) FROM hdp.mtdt_datst_artcl) elements,
                                  (SELECT count(*) FROM hdp.com_agt) agents""").fetchone()


AGENT_STATUS_SQL = """CASE WHEN a.agt_sn IS NULL THEN '수동등록'
                           WHEN a.last_lnkg_idnty_dt > now() - interval '60 seconds' THEN '정상'
                           WHEN a.last_lnkg_idnty_dt IS NULL THEN '미접속' ELSE '응답없음' END"""


@router.get("/api/concepts")
def concepts(domain: Optional[str] = None, conn=Depends(db)):
    """전체 표준 개념 (화면 표시용 이름 조회). 검색은 /api/concepts/search"""
    from prototype.backend import criteria as CR
    doms = [domain] if domain else list(CR.DOMAINS)
    rows = [r for r in CR.concept_map(conn).values() if r["domain_id"] in doms]
    return sorted(rows, key=lambda r: (r["domain_id"], r["concept_kor"]))


@router.get("/api/concepts/search")
def concepts_search(q: str = "", domains: str = "", limit: int = 30, conn=Depends(db)):
    """개념 검색: 한글명·영문명·동의어·원천코드(KCD/LOINC/ATC)"""
    from prototype.backend import criteria as CR
    return CR.search(conn, q, [d for d in domains.split(",") if d] or None, min(limit, 100))


@router.get("/api/concepts/{concept_id}/children")
def concept_children(concept_id: int, conn=Depends(db)):
    from prototype.backend import criteria as CR
    cmap = CR.concept_map(conn)
    rows = [{"concept_id": r["descendant_concept_id"], "levels": r["levels"],
             **{k: cmap.get(r["descendant_concept_id"], {}).get(k) for k in ("concept_kor", "concept_code", "concept_class")}}
            for r in CR.ancestors(conn) if r["ancestor_concept_id"] == concept_id and r["levels"] > 0]
    return sorted(rows, key=lambda r: (r["levels"], r["concept_kor"] or ""))


# ---------------------------------------------------------------- 코호트 (Lv3)
PARSE_SYSTEM = """당신은 보건의료 데이터 코호트 조건 해석기입니다. 연구자가 한국어로 쓴 대상자 조건을 표준 개념 기반 JSON으로 바꿉니다.
규칙:
- JSON 하나만 출력하세요. 설명 문장·코드블록 금지.
- concept_id 는 제공된 '사용 가능 개념 목록'의 값만 쓰세요. 맞는 개념이 없으면 넣지 말고 notes 에 "'○○'에 해당하는 표준 개념이 없음"이라고 적으세요.
- 약 계열·질환군을 말하면 '계열' 개념을 쓰세요 (예: "스타틴" → 스타틴 계열, "암 환자" → 악성 신생물(계열)).
- "~없는", "~제외", "~가 아닌" 은 exclude 로 보내세요.
- 횟수("2회 이상")는 min_count, 복용 기간("90일 이상 복용")은 min_days, 검사값("HbA1c 7 이상", "6.5~8")은 value_min/value_max 로 표현하세요.
- 이 화면에는 인덱스일이 없으므로 window 는 쓰지 마세요.
- 나이: "60대" → age_min 60, age_max 69. "60세 이상" → age_min 60. 성별: "M"|"F"|null. 기간: "2018년 이후" → period.from "2018-01-01".
스키마: {"gender": "M"|"F"|null, "age_min": int|null, "age_max": int|null, "period": {"from"?: "YYYY-MM-DD", "to"?: "YYYY-MM-DD"},
        "include": [item], "exclude": [item], "notes": [str]}
"""


@router.post("/api/cohort/parse")
def cohort_parse(body: dict = Body(...), conn=Depends(db)):
    """자연어 → 표준 개념 조건. AI(업무모델 cohort-parse)로 해석하고, AI에 연결할 수 없으면 규칙 해석기로 대신한다."""
    from prototype.backend import criteria as CR
    from backend.services.ai_gateway import AIError, generate
    text = (body.get("text") or "").strip()
    cmap = CR.concept_map(conn)
    if body.get("mode") != "rule" and len(text) >= 2:
        try:
            raw, meta = generate(conn, "cohort-parse", PARSE_SYSTEM + CR.ITEM_SCHEMA,
                                 f"사용 가능 개념 목록 (concept_id | 영역 | 한글명 | 영문명 | 원천코드 | 계열 여부):\n{CR.concept_lines(cmap)}"
                                 f"\n\n조건:\n{text}", want_json=True, ref_type="cohort_parse")
            warn = []
            crit = {"gender": raw.get("gender") if raw.get("gender") in ("M", "F") else None,
                    "age_min": raw.get("age_min"), "age_max": raw.get("age_max"),
                    "period": {k: v for k, v in (raw.get("period") or {}).items() if k in ("from", "to") and v},
                    "include": CR.clean_list(raw.get("include"), cmap, "포함", warn),
                    "exclude": CR.clean_list(raw.get("exclude"), cmap, "제외", warn)}
            for k in ("age_min", "age_max"):
                try:
                    crit[k] = int(crit[k]) if crit[k] not in (None, "") else None
                except (TypeError, ValueError):
                    crit[k] = None
            notes = _crit_notes(crit, cmap) + [f"AI 메모: {n}" for n in raw.get("notes") or []] + [w["msg"] for w in warn]
            return {"criteria": crit, "notes": notes, "parser": f"AI ({meta['model_name'].split('/')[-1]})",
                    "ai": True, "fallback": meta.get("fallback")}
        except AIError as e:
            res = _rule_parse(text, conn)
            res["parser"] = "규칙 기반 (AI 연결 실패로 대체)"
            res["notes"].append(f"AI 연결 실패: {str(e)[:120]}")
            return res
    return _rule_parse(text, conn)


def _crit_notes(crit, cmap):
    from prototype.backend import criteria as CR
    notes = []
    if crit.get("gender"):
        notes.append("성별=" + {"M": "남성", "F": "여성"}[crit["gender"]])
    if crit.get("age_min") is not None or crit.get("age_max") is not None:
        notes.append(f'나이={crit.get("age_min") or ""}~{crit.get("age_max") or ""}')
    if crit.get("period"):
        notes.append(f'기간={crit["period"].get("from", "")}~{crit["period"].get("to", "")}')
    notes += ["포함: " + CR.item_name(i, cmap) for i in crit["include"]]
    notes += ["제외: " + CR.item_name(i, cmap) for i in crit["exclude"]]
    return notes


def _rule_parse(text, conn):
    """규칙 기반 해석기 (정규식 + 동의어 사전). AI를 쓸 수 없을 때 사용"""
    from prototype.backend import criteria as CR
    crit = {"gender": None, "age_min": None, "age_max": None, "include": [], "exclude": [], "period": {}}
    if re.search(r"여성|여자|여환", text):
        crit["gender"] = "F"
    elif re.search(r"남성|남자|남환", text):
        crit["gender"] = "M"
    m = re.search(r"(\d{1,3})\s*(?:세|살)?\s*[~\-]\s*(\d{1,3})\s*(?:세|살)", text)
    if m:
        crit["age_min"], crit["age_max"] = int(m.group(1)), int(m.group(2))
    else:
        if m := re.search(r"(\d{1,3})\s*(?:세|살)\s*(이상|초과)", text):
            crit["age_min"] = int(m.group(1)) + (1 if m.group(2) == "초과" else 0)
        if m := re.search(r"(\d{1,3})\s*(?:세|살)\s*(이하|미만)", text):
            crit["age_max"] = int(m.group(1)) - (1 if m.group(2) == "미만" else 0)
        if m := re.search(r"(\d)0\s*대", text):
            crit["age_min"], crit["age_max"] = int(m.group(1)) * 10, int(m.group(1)) * 10 + 9
    if m := re.search(r"(\d{4})\s*년?\s*[~\-]\s*(\d{4})", text):
        crit["period"] = {"from": f"{m.group(1)}-01-01", "to": f"{m.group(2)}-12-31"}
    elif m := re.search(r"(\d{4})\s*년\s*(?:이후|부터)", text):
        crit["period"] = {"from": f"{m.group(1)}-01-01"}

    cmap = CR.concept_map(conn)
    cands = []
    for c in cmap.values():
        for s_ in set([c["concept_kor"].replace("(계열)", "").strip()] + list(c["synonyms"])):
            if len(s_) >= 2 or re.match(r"[A-Za-z]", s_):
                cands.append((s_, c))
    cands.sort(key=lambda x: (-len(x[0]), x[1]["concept_class"] != "개별"))
    used, found = [], {}
    for syn, c in cands:
        pat = re.escape(syn) if re.search(r"[가-힣]", syn) else rf"(?<![A-Za-z]){re.escape(syn)}(?![A-Za-z])"
        for mm in re.finditer(pat, text, flags=re.I):
            if any(a < mm.end() and mm.start() < b for a, b in used) or c["concept_id"] in found:
                continue
            used.append((mm.start(), mm.end()))
            item = {"domain": c["domain_id"], "concept_id": c["concept_id"]}
            tail = text[mm.end(): mm.end() + 30]
            if c["domain_id"] == "Measurement":
                if v := re.match(r"\s*(?:수치|값|결과)?\s*(?:이|가)?\s*(\d+(?:\.\d+)?)\s*[~\-]\s*(\d+(?:\.\d+)?)", tail):
                    item["value_min"], item["value_max"] = float(v.group(1)), float(v.group(2))
                elif v := re.match(r"\s*(?:수치|값|결과)?\s*(?:이|가)?\s*(\d+(?:\.\d+)?)\s*(?:%|mg/dL|mg/dl)?\s*(이상|초과|이하|미만)?", tail):
                    if v.group(1):
                        if (v.group(2) or "이상") in ("이상", "초과"):
                            item["value_min"] = float(v.group(1))
                        else:
                            item["value_max"] = float(v.group(1))
            if n := re.match(r"\s*(?:진단|처방|시행)?\s*(\d+)\s*회\s*이상", tail):
                item["min_count"] = int(n.group(1))
            if c["domain_id"] == "Drug" and (n := re.match(r"\s*(?:을|를)?\s*(\d+)\s*일\s*이상", tail)):
                item["min_days"] = int(n.group(1))
            neg = re.match(r"[^,，.]{0,14}?(?:제외|없는|없음|아닌|미보유|미복용|비복용)", tail)
            kind = "exclude" if neg else "include"
            warn = []
            item = CR.clean_item(item, cmap, kind, warn)
            if item:
                crit[kind].append(item)
                found[c["concept_id"]] = kind
    return {"criteria": crit, "notes": _crit_notes(crit, cmap), "parser": "규칙 기반", "ai": False}


@router.post("/api/cohort/query")
def cohort_query(body: dict = Body(...), conn=Depends(db)):
    """코호트 질의 등록 → Agent마다 전달 1행(대기). body.design_id 가 있으면 연구 설계의 질의로 연결"""
    from prototype.backend import criteria as CR
    crit = body["criteria"]
    if not (crit.get("include") or crit.get("gender") or crit.get("age_min") or crit.get("age_max")):
        raise HTTPException(400, "조건을 하나 이상 입력하세요")
    agents = [r["agent_id"] for r in conn.execute(
        "SELECT agt_sn agent_id FROM hdp.com_agt WHERE %s::text[] IS NULL OR agt_cd = ANY(%s::text[]) ORDER BY agt_sn",
        (body.get("orgs"), body.get("orgs")))]
    with conn.transaction():
        # 화면에서 고른 조건(crit)은 그대로 저장하고, Agent에는 하위 개념까지 펼친 코드 목록을 보낸다
        qid = conn.execute("""INSERT INTO hdp.aply_cohrt_inq (rsch_design_sn, orgtxt_cnd_cn, cnd_cn, expn_cnd_cn)
                              VALUES (%s,%s,%s,%s) RETURNING cohrt_inq_sn cohort_query_id""",
                           (body.get("design_id"), body.get("nl_text"), Jsonb(crit), Jsonb(CR.expand(conn, crit)))).fetchone()["cohort_query_id"]
        for a in agents:
            conn.execute("INSERT INTO hdp.aply_cohrt_inq_cnvy (cohrt_inq_sn, agt_sn, stts_cd) VALUES (%s,%s,'대기')", (qid, a))
    return {"query_id": qid}


def cohort_get(conn, query_id):
    """코호트 질의 + 기관별 전달 (화면 모양: query_id · nl_text · criteria · dispatches[org_id · org_nm · status · result …])"""
    q = conn.execute("""SELECT cohrt_inq_sn query_id, rsch_design_sn design_id, orgtxt_cnd_cn nl_text, cnd_cn criteria, expn_cnd_cn criteria_expanded,
                               rqstr_id requested_by, reg_dt created_at FROM hdp.aply_cohrt_inq WHERE cohrt_inq_sn=%s""", (query_id,)).fetchone()
    if not q:
        return None
    q["dispatches"] = conn.execute(f"""
        SELECT d.cnvy_sn dispatch_id, d.cohrt_inq_sn query_id, a.agt_cd org_id, o.inst_nm org_nm,
               CASE d.stts_cd {' '.join(f"WHEN '{k}' THEN '{v}'" for k, v in ST_API.items())} END status,
               d.trsm_dt sent_at, d.cmptn_dt done_at, d.req_ms elapsed_ms, d.rslt_cn result, d.err_cn error_msg, {AGENT_STATUS_SQL} agent_status,
               extract(epoch FROM (coalesce(d.cmptn_dt, now()) - q.reg_dt)) * 1000 AS wall_ms
        FROM hdp.aply_cohrt_inq_cnvy d JOIN hdp.aply_cohrt_inq q USING (cohrt_inq_sn)
        JOIN hdp.com_agt a USING (agt_sn) JOIN hdp.com_inst o ON o.inst_sn = a.inst_sn
        WHERE d.cohrt_inq_sn=%s ORDER BY a.agt_cd""", (query_id,)).fetchall()
    return q


@router.get("/api/cohort/query/{query_id}")
def cohort_status(query_id: int, conn=Depends(db)):
    q = cohort_get(conn, query_id)
    if not q:
        raise HTTPException(404)
    return q


# ---------------------------------------------------------------- 운영 현황
@router.get("/api/ops")
def ops(conn=Depends(db)):
    agents = conn.execute(f"""SELECT a.agt_cd org_id, o.inst_nm org_nm, a.agt_ver_nm agent_version, a.last_lnkg_idnty_dt last_heartbeat,
                                     {AGENT_STATUS_SQL} status
                              FROM hdp.com_agt a JOIN hdp.com_inst o USING (inst_sn) ORDER BY a.agt_cd""").fetchall()
    logs = conn.execute("""SELECT e.evt_sn exec_id, e.ocrn_dt exec_at, e.trgt_cn org_id, coalesce(o.inst_nm, e.trgt_cn) org_nm,
                                  e.evt_cd if_type, e.stts_cd status, e.nocs record_cnt, e.trsm_cpct bytes, e.msg_cn message
                           FROM hdp.com_evt_log e LEFT JOIN hdp.com_agt a ON a.agt_cd = e.trgt_cn
                           LEFT JOIN hdp.com_inst o ON o.inst_sn = a.inst_sn
                           WHERE e.evt_se_cd = '연계' ORDER BY e.evt_sn DESC LIMIT 40""").fetchall()
    # 품질 진단: Agent 데이터셋의 현재 버전 결과 (규칙 이름·유형은 코드 그룹 QUALITY_RULE). 품질점수 = 100 × (1 − 평균 오류 비율)
    quality = conn.execute("""
        SELECT d.datst_sn dataset_id, coalesce(s.title, d.datst_cd) title, o.inst_nm org_nm,
               round(100 * (1 - avg(r.err_rt) OVER (PARTITION BY d.datst_sn)), 1) quality_score,
               r.dgns_rul_cd rule_id, cv.cd_nm rule_nm, cv.dmn_cd rule_type,
               coalesce(t.tbl_eng_nm || coalesce('.' || e.col_nm, ''), '-') target, r.insp_nocs checked_cnt, r.err_nocs error_cnt, r.err_rt error_ratio
        FROM hdp.mtdt_datst d JOIN hdp.mtdt_datst_ver v ON v.datst_ver_sn = d.now_ver_sn
        JOIN hdp.mtdt_qlty_dgns_rslt r ON r.datst_ver_sn = v.datst_ver_sn
        LEFT JOIN hdp.mtdt_datst_tbl t ON t.datst_tbl_sn = r.datst_tbl_sn LEFT JOIN hdp.mtdt_datst_artcl e ON e.artcl_sn = r.artcl_sn
        LEFT JOIN hdp.com_inst o ON o.inst_sn = v.pvsn_inst_sn
        LEFT JOIN hdp.com_cd cv ON cv.cd = r.dgns_rul_cd AND cv.cd_group_sn = (SELECT cd_group_sn code_set_id FROM hdp.com_cd_group WHERE cd_group_cd='QUALITY_RULE')
        LEFT JOIN LATERAL (SELECT x.ttl title FROM hdp.srch_doc x WHERE x.datst_sn = d.datst_sn LIMIT 1) s ON TRUE
        WHERE d.sou_lnkg_nm LIKE 'agent:%%' ORDER BY d.datst_sn, r.dgns_rul_cd""").fetchall()
    reviews = conn.execute("""SELECT l.chg_hstry_sn review_id, l.chg_dt reviewed_at, coalesce(s.title, d.datst_cd, '(등록 안 됨)') title,
                                     split_part(l.chg_rsn_cn, ':', 1) result, trim(substr(l.chg_rsn_cn, strpos(l.chg_rsn_cn, ':') + 1)) reason
                              FROM hdp.com_chg_hstry l LEFT JOIN hdp.mtdt_datst d ON d.datst_sn = l.trgt_sn
                              LEFT JOIN LATERAL (SELECT x.ttl title FROM hdp.srch_doc x WHERE x.datst_sn = d.datst_sn LIMIT 1) s ON TRUE
                              WHERE l.trgt_tbl_nm = 'meta.dataset' AND l.chg_se_cd = '검수' ORDER BY l.chg_hstry_sn DESC LIMIT 10""").fetchall()
    return {"agents": agents, "logs": logs, "quality": quality, "reviews": reviews,
            "now": datetime.now(timezone.utc)}

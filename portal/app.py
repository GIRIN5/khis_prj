"""헬스데이터포털 프로토타입 - 포털 백엔드 API (FastAPI).

실행:  python -m uvicorn portal.app:app --port 8000 --reload
API 문서(자동): http://127.0.0.1:8000/docs
화면: 프론트엔드(React)는 frontend/ 폴더에서 별도 실행 -> http://127.0.0.1:5173
      (frontend 를 빌드(npm run build)해 두면 이 서버가 8000 포트에서 화면까지 같이 제공)
"""
import hashlib
import hmac
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import psycopg
from fastapi import Body, Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from common import config
from setup.vocab import TABLE_KOR

# 운영(APP_ENV=prod): API 문서(/docs) 끔 · CORS 끔(화면과 API를 Nginx가 같은 주소로 제공) — 11/24 운영 구조
app = FastAPI(title="보건의료데이터 중개포털 API", version="0.4.0",
              docs_url=None if config.IS_PROD else "/docs", redoc_url=None, openapi_url=None if config.IS_PROD else "/openapi.json")
from portal import ops  # noqa: E402
ops.install(app)   # 로그 · 요청 기록 · 기능 스위치(꺼진 기능은 503 '준비 중') · /healthz · /readyz
if not config.IS_PROD:
    # 개발: React 개발서버(5173)에서 직접 호출하는 경우 대비 (기본은 Vite 프록시를 쓰므로 필요 없음)
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                       allow_methods=["*"], allow_headers=["*"])
FRONT_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


def db():
    """주 DB 연결 (커넥션 풀, common.db — 11/24 운영 구조)"""
    from common.db import write_db
    yield from write_db()


if not (FRONT_DIST / "index.html").exists() and not config.IS_PROD:
    @app.get("/", include_in_schema=False)
    def index():
        return {"message": "헬스데이터포털 API 서버입니다. 화면은 http://127.0.0.1:5173 (frontend: npm run dev)",
                "docs": "/docs"}


def log_if(conn, org, if_type, status, record_cnt=None, nbytes=None, message=None):
    """연계 실행 기록 → cmm.event_log (이벤트 종류 '연계', 대상 = Agent 코드)"""
    conn.execute("INSERT INTO cmm.event_log (event_type_cd, event_cd, target_txt, status_cd, record_cnt, bytes, message_txt) "
                 "VALUES ('연계',%s,%s,%s,%s,%s,%s)", (if_type, org, status, record_cnt, nbytes, message))


# =====================================================================
# Agent 전용 API (병원 Agent가 호출) — v0.3: cmm.agent (키는 해시로만 보관)
# =====================================================================
def key_hash(key: str) -> str:
    return "sha256:" + hashlib.sha256((key or "").encode()).hexdigest()


def agent_auth(x_agent_key: str = Header(...), x_org_id: str = Header(...), conn=Depends(db)):
    row = conn.execute("SELECT api_key_hash FROM cmm.agent WHERE agent_cd=%s", (x_org_id,)).fetchone()
    if not row or not hmac.compare_digest(row["api_key_hash"], key_hash(x_agent_key)):
        raise HTTPException(401, "Agent 인증 실패")
    return x_org_id


def _agent_id(conn, org):
    return conn.execute("SELECT agent_id FROM cmm.agent WHERE agent_cd=%s", (org,)).fetchone()["agent_id"]


@app.post("/api/agent/heartbeat", tags=["agent"])
def heartbeat(body: dict = Body(...), org=Depends(agent_auth), conn=Depends(db)):
    conn.execute("UPDATE cmm.agent SET last_heartbeat_at=now(), agent_version_txt=%s, status_cd='정상' WHERE agent_cd=%s",
                 (body.get("version"), org))
    return {"ok": True}


@app.get("/api/agent/std-terms", tags=["agent"])
def std_terms(org=Depends(agent_auth), conn=Depends(db)):
    """표준 용어 (코드 그룹 STD_TERM)"""
    return conn.execute("""SELECT v.code term_id, v.code_nm term_nm, v.match_terms[1] description, v.col_patterns[1] column_nm
                           FROM cmm.code_value v JOIN cmm.code_set s USING (code_set_id) WHERE s.set_cd='STD_TERM'""").fetchall()


@app.get("/api/agent/concepts", tags=["agent"])
def agent_concepts(org=Depends(agent_auth), conn=Depends(db)):
    from ai import criteria as CR
    return conn.execute(f"SELECT concept_id, concept_name, concept_kor, domain_id FROM ({CR.CONCEPT_SQL}) c").fetchall()


PII_COL = re.compile(r"(person_source_value|(^|_)(name|nm)$|rrn|jumin|phone|tel|addr|email)")


def _agent_elems(conn, dataset_id):
    """지난번 받은 항목 (현재 버전, 없으면 가장 최근 버전)"""
    v = conn.execute("""SELECT coalesce(d.current_version_id, (SELECT max(dataset_version_id) FROM meta.dataset_version x
                                                                  WHERE x.dataset_id=d.dataset_id)) v
                        FROM meta.dataset d WHERE d.dataset_id=%s""", (dataset_id,)).fetchone()["v"]
    return {r["k"]: (r["data_type_txt"], r["column_ko_nm"]) for r in conn.execute(
        """SELECT t.table_nm||'.'||e.column_nm k, e.data_type_txt, e.column_ko_nm FROM meta.data_element e
           JOIN meta.data_table t USING (table_id) WHERE t.dataset_version_id=%s""", (v,))} if v else {}


@app.post("/api/agent/metadata", tags=["agent"])
def receive_metadata(p: dict = Body(...), org=Depends(agent_auth), conn=Depends(db)):
    """Agent 메타데이터 수신 → 포털 2차 개인정보 검수 → meta.* 버전 등록(첫 전송은 바로 적용, 이후 변경은 관리자 승인 대기)
    검수 결과·항목 변경은 cmm.audit_log, 품질 진단은 meta.quality_result, 연계 기록은 cmm.event_log"""
    from ai import meta_store as M
    nbytes = len(json.dumps(p, ensure_ascii=False).encode())
    code = f"AGENT-{org}-{p['dataset_key']}"[:40]
    with conn.transaction():
        prev = conn.execute("SELECT dataset_id FROM meta.dataset WHERE dataset_cd=%s", (code,)).fetchone()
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
        org_nm = conn.execute("SELECT o.org_nm FROM cmm.agent a JOIN cmm.organization o USING (org_id) WHERE a.agent_cd=%s",
                              (org,)).fetchone()["org_nm"]
        vid = None
        if not leaked:
            vid = M.sync_agent(conn, org, org_nm, {**p, "tables": [{**t, "table_kor": TABLE_KOR.get(t["table_nm"], (None, None))[0]}
                                                                for t in p["tables"]]})
        ds = conn.execute("SELECT dataset_id FROM meta.dataset WHERE dataset_cd=%s", (code,)).fetchone()
        ds_id = ds["dataset_id"] if ds else 0
        version = conn.execute("SELECT version_no FROM meta.dataset_version WHERE dataset_version_id=%s",
                               (vid,)).fetchone()["version_no"] if vid else None
        conn.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, action_cd, after_val, reason_txt, changed_by)
                        VALUES ('meta.dataset',%s,'검수',%s,%s,'포털 자동 검수')""",
                     (ds_id, Jsonb(p.get("pii_findings") or []), f"{'반려' if leaked else '자동승인'}: {reason} [{code}]"))
        if vid and changed and prev:
            conn.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, action_cd, after_val, reason_txt, changed_by)
                            VALUES ('meta.dataset',%s,'수정',%s,%s,'Agent')""", (ds_id, Jsonb(diff), f"항목정의서 개정 v{version}"))
        if vid:
            with conn.cursor() as cur:
                cur.executemany(
                    """INSERT INTO meta.quality_result (dataset_version_id, table_id, element_id, rule_cd, checked_cnt, error_cnt, error_ratio)
                       SELECT %(v)s, t.table_id, e.element_id, %(rule)s, %(chk)s, %(err)s, %(ratio)s
                       FROM (SELECT 1) one
                       LEFT JOIN meta.data_table t ON t.dataset_version_id=%(v)s AND lower(t.table_nm)=lower(split_part(%(tg)s,'.',1))
                       LEFT JOIN meta.data_element e ON e.table_id=t.table_id AND lower(e.column_nm)=lower(split_part(%(tg)s,'.',2))""",
                    [{"v": vid, "rule": q["rule_id"], "chk": q["checked_cnt"], "err": q["error_cnt"], "ratio": q["error_ratio"],
                      "tg": q.get("target") or ""} for q in p.get("quality") or []])
                # 규칙 이름·유형은 코드 그룹 QUALITY_RULE (처음 보는 규칙이면 추가)
                cur.executemany(
                    """INSERT INTO cmm.code_value (code_set_id, code, code_nm, domain_cd)
                       SELECT code_set_id, %s, %s, %s FROM cmm.code_set WHERE set_cd='QUALITY_RULE' ON CONFLICT DO NOTHING""",
                    [(q["rule_id"], q["rule_nm"], q["rule_type"]) for q in p.get("quality") or []])
        log_if(conn, org, "메타데이터 전송", "성공", len(new_elems), nbytes, f"v{version or '-'} {status}")
    summary = f'+{len(diff["added"])} -{len(diff["removed"])} ~{len(diff["changed"])}' if changed else "변경없음"
    return {"dataset_id": ds_id, "status": status, "version": version, "diff_summary": summary}


# 코호트 전달 상태: DB(v0.3) 대기/전송/완료/실패 ↔ Agent·화면 PENDING/SENT/DONE/ERROR
ST_API = {"대기": "PENDING", "전송": "SENT", "완료": "DONE", "실패": "ERROR"}


@app.get("/api/agent/tasks", tags=["agent"])
def agent_tasks(org=Depends(agent_auth), conn=Depends(db)):
    conn.execute("UPDATE cmm.agent SET last_heartbeat_at=now(), status_cd='정상' WHERE agent_cd=%s", (org,))
    return conn.execute(
        "UPDATE aply.cohort_dispatch d SET status_cd='전송', sent_at=now() FROM aply.cohort_query q "
        "WHERE d.cohort_query_id=q.cohort_query_id AND d.agent_id=%s AND d.status_cd='대기' "
        "RETURNING d.dispatch_id, d.cohort_query_id AS query_id, coalesce(q.criteria_expanded, q.criteria_json) AS criteria",
        (_agent_id(conn, org),)).fetchall()


@app.post("/api/agent/tasks/{dispatch_id}/result", tags=["agent"])
def agent_result(dispatch_id: int, body: dict = Body(...), org=Depends(agent_auth), conn=Depends(db)):
    aid = _agent_id(conn, org)
    if body.get("ok"):
        res = body["result"]
        conn.execute("UPDATE aply.cohort_dispatch SET status_cd='완료', done_at=now(), result_json=%s, elapsed_ms=%s "
                     "WHERE dispatch_id=%s AND agent_id=%s", (Jsonb(res), res.get("elapsed_ms"), dispatch_id, aid))
        log_if(conn, org, "코호트 결과 회신", "성공", 1, len(json.dumps(res).encode()), f"dispatch #{dispatch_id}")
    else:
        conn.execute("UPDATE aply.cohort_dispatch SET status_cd='실패', done_at=now(), error_txt=%s "
                     "WHERE dispatch_id=%s AND agent_id=%s", (body.get("error"), dispatch_id, aid))
        log_if(conn, org, "코호트 결과 회신", "실패", 0, None, body.get("error"))
    return {"ok": True}


# =====================================================================
# 사용자 화면용 API  (v0.2의 /api/datamap · /api/datasets · /api/elements 는 화면이 /api/v2/* 로 옮겨 삭제)
# =====================================================================
@app.get("/api/stats")
def stats(conn=Depends(db)):
    """서버 준비 확인용 (start_all.bat 이 켜질 때까지 이 주소를 확인함) + 간단 현황"""
    return conn.execute("""SELECT (SELECT count(*) FROM cmm.organization) orgs, (SELECT count(*) FROM meta.dataset) datasets,
                                  (SELECT count(*) FROM meta.offering) offerings, (SELECT count(*) FROM meta.data_element) elements,
                                  (SELECT count(*) FROM cmm.agent) agents""").fetchone()


AGENT_STATUS_SQL = """CASE WHEN a.agent_id IS NULL THEN '수동등록'
                           WHEN a.last_heartbeat_at > now() - interval '60 seconds' THEN '정상'
                           WHEN a.last_heartbeat_at IS NULL THEN '미접속' ELSE '응답없음' END"""


@app.get("/api/concepts")
def concepts(domain: Optional[str] = None, conn=Depends(db)):
    """전체 표준 개념 (화면 표시용 이름 조회). 검색은 /api/concepts/search"""
    from ai import criteria as CR
    doms = [domain] if domain else list(CR.DOMAINS)
    rows = [r for r in CR.concept_map(conn).values() if r["domain_id"] in doms]
    return sorted(rows, key=lambda r: (r["domain_id"], r["concept_kor"]))


@app.get("/api/concepts/search")
def concepts_search(q: str = "", domains: str = "", limit: int = 30, conn=Depends(db)):
    """개념 검색: 한글명·영문명·동의어·원천코드(KCD/LOINC/ATC)"""
    from ai import criteria as CR
    return CR.search(conn, q, [d for d in domains.split(",") if d] or None, min(limit, 100))


@app.get("/api/concepts/{concept_id}/children")
def concept_children(concept_id: int, conn=Depends(db)):
    from ai import criteria as CR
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


@app.post("/api/cohort/parse")
def cohort_parse(body: dict = Body(...), conn=Depends(db)):
    """자연어 → 표준 개념 조건. AI(업무모델 cohort-parse)로 해석하고, AI에 연결할 수 없으면 규칙 해석기로 대신한다."""
    from ai import criteria as CR
    from ai.gateway import AIError, generate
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
    from ai import criteria as CR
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
    from ai import criteria as CR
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


@app.post("/api/cohort/query")
def cohort_query(body: dict = Body(...), conn=Depends(db)):
    """코호트 질의 등록 → Agent마다 전달 1행(대기). body.design_id 가 있으면 연구 설계의 질의로 연결"""
    from ai import criteria as CR
    crit = body["criteria"]
    if not (crit.get("include") or crit.get("gender") or crit.get("age_min") or crit.get("age_max")):
        raise HTTPException(400, "조건을 하나 이상 입력하세요")
    agents = [r["agent_id"] for r in conn.execute(
        "SELECT agent_id FROM cmm.agent WHERE %s::text[] IS NULL OR agent_cd = ANY(%s::text[]) ORDER BY agent_id",
        (body.get("orgs"), body.get("orgs")))]
    with conn.transaction():
        # 화면에서 고른 조건(crit)은 그대로 저장하고, Agent에는 하위 개념까지 펼친 코드 목록을 보낸다
        qid = conn.execute("""INSERT INTO aply.cohort_query (design_id, nl_txt, criteria_json, criteria_expanded)
                              VALUES (%s,%s,%s,%s) RETURNING cohort_query_id""",
                           (body.get("design_id"), body.get("nl_text"), Jsonb(crit), Jsonb(CR.expand(conn, crit)))).fetchone()["cohort_query_id"]
        for a in agents:
            conn.execute("INSERT INTO aply.cohort_dispatch (cohort_query_id, agent_id, status_cd) VALUES (%s,%s,'대기')", (qid, a))
    return {"query_id": qid}


def cohort_get(conn, query_id):
    """코호트 질의 + 기관별 전달 (화면 모양: query_id · nl_text · criteria · dispatches[org_id · org_nm · status · result …])"""
    q = conn.execute("""SELECT cohort_query_id query_id, design_id, nl_txt nl_text, criteria_json criteria, criteria_expanded,
                               requested_by, created_at FROM aply.cohort_query WHERE cohort_query_id=%s""", (query_id,)).fetchone()
    if not q:
        return None
    q["dispatches"] = conn.execute(f"""
        SELECT d.dispatch_id, d.cohort_query_id query_id, a.agent_cd org_id, o.org_nm,
               CASE d.status_cd {' '.join(f"WHEN '{k}' THEN '{v}'" for k, v in ST_API.items())} END status,
               d.sent_at, d.done_at, d.elapsed_ms, d.result_json result, d.error_txt error_msg, {AGENT_STATUS_SQL} agent_status,
               extract(epoch FROM (coalesce(d.done_at, now()) - q.created_at)) * 1000 AS wall_ms
        FROM aply.cohort_dispatch d JOIN aply.cohort_query q USING (cohort_query_id)
        JOIN cmm.agent a USING (agent_id) JOIN cmm.organization o ON o.org_id = a.org_id
        WHERE d.cohort_query_id=%s ORDER BY a.agent_cd""", (query_id,)).fetchall()
    return q


@app.get("/api/cohort/query/{query_id}")
def cohort_status(query_id: int, conn=Depends(db)):
    q = cohort_get(conn, query_id)
    if not q:
        raise HTTPException(404)
    return q


# ---------------------------------------------------------------- 운영 현황
@app.get("/api/ops")
def ops(conn=Depends(db)):
    agents = conn.execute(f"""SELECT a.agent_cd org_id, o.org_nm, a.agent_version_txt agent_version, a.last_heartbeat_at last_heartbeat,
                                     {AGENT_STATUS_SQL} status
                              FROM cmm.agent a JOIN cmm.organization o USING (org_id) ORDER BY a.agent_cd""").fetchall()
    logs = conn.execute("""SELECT e.event_id exec_id, e.occurred_at exec_at, e.target_txt org_id, coalesce(o.org_nm, e.target_txt) org_nm,
                                  e.event_cd if_type, e.status_cd status, e.record_cnt, e.bytes, e.message_txt message
                           FROM cmm.event_log e LEFT JOIN cmm.agent a ON a.agent_cd = e.target_txt
                           LEFT JOIN cmm.organization o ON o.org_id = a.org_id
                           WHERE e.event_type_cd = '연계' ORDER BY e.event_id DESC LIMIT 40""").fetchall()
    # 품질 진단: Agent 데이터셋의 현재 버전 결과 (규칙 이름·유형은 코드 그룹 QUALITY_RULE). 품질점수 = 100 × (1 − 평균 오류 비율)
    quality = conn.execute("""
        SELECT d.dataset_id, coalesce(s.title, d.dataset_cd) title, o.org_nm,
               round(100 * (1 - avg(r.error_ratio) OVER (PARTITION BY d.dataset_id)), 1) quality_score,
               r.rule_cd rule_id, cv.code_nm rule_nm, cv.domain_cd rule_type,
               coalesce(t.table_nm || coalesce('.' || e.column_nm, ''), '-') target, r.checked_cnt, r.error_cnt, r.error_ratio
        FROM meta.dataset d JOIN meta.dataset_version v ON v.dataset_version_id = d.current_version_id
        JOIN meta.quality_result r ON r.dataset_version_id = v.dataset_version_id
        LEFT JOIN meta.data_table t ON t.table_id = r.table_id LEFT JOIN meta.data_element e ON e.element_id = r.element_id
        LEFT JOIN cmm.organization o ON o.org_id = v.provider_org_id
        LEFT JOIN cmm.code_value cv ON cv.code = r.rule_cd AND cv.code_set_id = (SELECT code_set_id FROM cmm.code_set WHERE set_cd='QUALITY_RULE')
        LEFT JOIN LATERAL (SELECT x.title FROM srch.search_doc x WHERE x.dataset_id = d.dataset_id LIMIT 1) s ON TRUE
        WHERE d.lv3_source_ref LIKE 'agent:%%' ORDER BY d.dataset_id, r.rule_cd""").fetchall()
    reviews = conn.execute("""SELECT l.audit_id review_id, l.changed_at reviewed_at, coalesce(s.title, d.dataset_cd, '(등록 안 됨)') title,
                                     split_part(l.reason_txt, ':', 1) result, trim(substr(l.reason_txt, strpos(l.reason_txt, ':') + 1)) reason
                              FROM cmm.audit_log l LEFT JOIN meta.dataset d ON d.dataset_id = l.entity_id
                              LEFT JOIN LATERAL (SELECT x.title FROM srch.search_doc x WHERE x.dataset_id = d.dataset_id LIMIT 1) s ON TRUE
                              WHERE l.entity_nm = 'meta.dataset' AND l.action_cd = '검수' ORDER BY l.audit_id DESC LIMIT 10""").fetchall()
    return {"agents": agents, "logs": logs, "quality": quality, "reviews": reviews,
            "now": datetime.now(timezone.utc)}


# ---------------------------------------------------------------- 연구자 영역 · 관리자 AI 영역
from portal.research_routes import admin as admin_appl_router  # noqa: E402
from portal.research_routes import router as research_router  # noqa: E402
from portal.admin_ai_routes import router as admin_ai_router  # noqa: E402
from portal.meta_routes import admin as admin_meta_router  # noqa: E402
from portal.meta_routes import router as meta_router  # noqa: E402
from portal.paper_routes import admin as admin_paper_router  # noqa: E402
from portal.paper_routes import router as paper_router  # noqa: E402
from portal.api_v1 import router as api_v1_router  # noqa: E402
from fastapi import Request  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402


@app.exception_handler(psycopg.errors.UndefinedTable)
@app.exception_handler(psycopg.errors.UndefinedColumn)
def missing_table(request: Request, exc):
    hint = "DB 구조가 최신이 아닙니다. upgrade.bat 을 실행한 뒤 백엔드를 다시 켜세요 (PubMed·기존 신청은 유지)."
    return JSONResponse(status_code=503, content={"detail": hint, "db_error": str(exc).splitlines()[0]})

app.include_router(research_router)
app.include_router(admin_appl_router)
app.include_router(admin_ai_router)
app.include_router(meta_router)
app.include_router(admin_meta_router)
app.include_router(paper_router)
app.include_router(admin_paper_router)
app.include_router(api_v1_router)          # 검색 API 5종 (1차 오픈 설명서 5쪽, 11/24)


# ---------------------------------------------------------------- 빌드된 React 화면 제공 (있을 때만)
# 반드시 모든 API 라우트 뒤에 둔다 ("/"에 마운트하므로 앞에 두면 API를 가로챔)
if (FRONT_DIST / "index.html").exists():
    app.mount("/", StaticFiles(directory=FRONT_DIST, html=True), name="frontend")


# =====================================================================
# 검색 문서 야간 배치 (DB 설계 v0.2) — 매일 config.NIGHTLY_REFRESH_AT 에 전체 갱신 + 시험. 실패하면 반영하지 않고 '처리할 일'에 보류
# =====================================================================
def _nightly_loop():
    import threading
    import time as _t

    def run():
        from ai import meta_store as M
        while True:
            try:
                at = config.NIGHTLY_REFRESH_AT
                if at and datetime.now().strftime("%H:%M") == at:
                    with psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True) as c:
                        done = c.execute("""SELECT 1 FROM srch.refresh_run WHERE trigger_txt='야간 배치'
                                            AND started_at::date = current_date""").fetchone()
                        if not done:
                            r = M.refresh_search(c, None, "야간 배치", "야간 배치")
                            print(f"[야간 배치] 검색 문서 갱신: {r['status_cd']} (통과 {r['pass_cnt']}, 실패 {r['fail_cases']})")
            except Exception as e:  # noqa: BLE001 - 배치 실패가 서버를 멈추면 안 됨 (refresh_run 에 '실패'로 남음)
                print(f"[야간 배치] 오류: {e}")
            _t.sleep(30)
    threading.Thread(target=run, name="nightly-search-refresh", daemon=True).start()


@app.on_event("startup")
def _start_nightly():
    # 운영은 앱 안에서 돌리지 않음 — WAS가 2대라 중복 실행됨. systemd timer 가 tools.batch 를 한 대에서만 실행 (11/24)
    if config.BATCH_IN_APP and config.NIGHTLY_REFRESH_AT:
        _nightly_loop()

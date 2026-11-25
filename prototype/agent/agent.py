"""의료기관 배포용 Agent (프로토타입).

병원 내부망에서 실행된다고 가정한다.
 - 자기 병원 OMOP CDM DB에만 접속한다. (원천데이터는 밖으로 내보내지 않음)
 - 포털이 병원을 직접 호출할 수 없으므로(방화벽), Agent가 포털을 주기적으로 '폴링'해서 일을 가져간다.

하는 일
 1) 스캔: 테이블/컬럼 프로파일링 -> 메타데이터·항목정의서 자동 생성 -> 개인정보 컬럼 탐지/제외 -> 품질점검 -> 포털 전송
 2) 코호트: 포털에 쌓인 코호트 질의를 가져와 병원 DB에서 집계 -> 소수셀 억제 후 숫자만 회신

실행:  python -m prototype.agent.agent --org PNU
"""
import argparse
import re
import sys
import time
from datetime import date, datetime

import httpx
import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from backend.core import config

AGENT_VERSION = "0.1.0"
SCHEMA = "cdm"
SKIP_TABLES = {"concept", "cdm_source"}
MIN_CELL = 10                       # 소수셀 억제 기준: 10명 미만은 '<10'으로만 표시

# ------------------------------------------------------------ 개인정보 탐지 규칙
PII_NAME_RULES = [
    (re.compile(r"^person_source_value$"), "원내 환자번호(직접 식별자)"),
    (re.compile(r"(^|_)(name|nm|patient_nm)$"), "성명 추정 컬럼"),
    (re.compile(r"(rrn|jumin|ssn|resident)"), "주민등록번호 추정 컬럼"),
    (re.compile(r"(phone|tel|mobile)"), "전화번호 추정 컬럼"),
    (re.compile(r"(addr|address|email)"), "주소/이메일 추정 컬럼"),
]
PII_VALUE_RULES = [
    (re.compile(r"^\d{6}-?[1-4]\d{6}$"), "주민등록번호 형식 값 발견"),
    (re.compile(r"^01\d-?\d{3,4}-?\d{4}$"), "휴대전화번호 형식 값 발견"),
    (re.compile(r"^[A-Z]\d{7,}$"), "환자번호 형식 값 발견"),
]

# ------------------------------------------------------------ 품질 규칙 (OMOP DQD 방식 축약)
LAB_PLAUSIBLE = {3004410: (3, 20), 3004501: (20, 1000), 3028437: (10, 400), 3016723: (0.1, 20)}
DQ_RULES = [
    ("DQ01", "검사결과값 누락", "완전성", "measurement.value_as_number",
     "SELECT count(*) FROM cdm.measurement", "SELECT count(*) FROM cdm.measurement WHERE value_as_number IS NULL"),
    ("DQ02", "검사 단위 누락", "완전성", "measurement.unit_concept_id",
     "SELECT count(*) FROM cdm.measurement WHERE value_as_number IS NOT NULL",
     "SELECT count(*) FROM cdm.measurement WHERE value_as_number IS NOT NULL AND unit_concept_id IS NULL"),
    ("DQ03", "표준코드 미매핑 진단(concept_id=0)", "적합성", "condition_occurrence.condition_concept_id",
     "SELECT count(*) FROM cdm.condition_occurrence",
     "SELECT count(*) FROM cdm.condition_occurrence c LEFT JOIN cdm.concept k ON k.concept_id=c.condition_concept_id WHERE k.concept_id IS NULL"),
    ("DQ04", "검사값 비정상 범위", "타당성", "measurement.value_as_number",
     "SELECT count(*) FROM cdm.measurement WHERE value_as_number IS NOT NULL",
     "SELECT count(*) FROM cdm.measurement WHERE value_as_number IS NOT NULL AND (" +
     " OR ".join(f"(measurement_concept_id={c} AND (value_as_number<{lo} OR value_as_number>{hi}))"
                 for c, (lo, hi) in LAB_PLAUSIBLE.items()) + ")"),
    ("DQ05", "방문 종료일이 시작일보다 빠름", "시간정합성", "visit_occurrence.visit_end_date",
     "SELECT count(*) FROM cdm.visit_occurrence",
     "SELECT count(*) FROM cdm.visit_occurrence WHERE visit_end_date < visit_start_date"),
    ("DQ06", "출생 이전 진단일", "시간정합성", "condition_occurrence.condition_start_date",
     "SELECT count(*) FROM cdm.condition_occurrence",
     "SELECT count(*) FROM cdm.condition_occurrence c JOIN cdm.person p USING (person_id) "
     "WHERE extract(year FROM c.condition_start_date) < p.year_of_birth"),
    ("DQ07", "투약 종료일이 시작일보다 빠름", "시간정합성", "drug_exposure.drug_exposure_end_date",
     "SELECT count(*) FROM cdm.drug_exposure",
     "SELECT count(*) FROM cdm.drug_exposure WHERE drug_exposure_end_date < drug_exposure_start_date"),
]


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def suppress(n):
    """소수셀 억제: 10명 미만이면 None(화면에는 '<10')"""
    return n if n >= MIN_CELL else None


class Agent:
    def __init__(self, org: str):
        if org not in config.HOSPITALS:
            sys.exit(f"알 수 없는 기관코드: {org} (가능: {', '.join(config.HOSPITALS)})")
        self.org = org
        self.org_nm, self.db, key = config.HOSPITALS[org]
        self.http = httpx.Client(base_url=config.PORTAL_URL, timeout=30,
                                 headers={"X-Agent-Key": key, "X-Org-Id": org})
        self.terms = {}
        self.concepts = {}

    def db_conn(self):
        return psycopg.connect(config.dsn(self.db), row_factory=dict_row)

    # -------------------------------------------------------- 포털 통신
    def heartbeat(self):
        self.http.post("/api/agent/heartbeat", json={"version": AGENT_VERSION}).raise_for_status()

    def load_reference(self):
        self.terms = {t["column_nm"]: t for t in self.http.get("/api/agent/std-terms").json()}
        self.concepts = {c["concept_id"]: c for c in self.http.get("/api/agent/concepts").json()}
        log(f"표준용어 {len(self.terms)}건, 표준어휘 {len(self.concepts)}건 수신")

    # -------------------------------------------------------- 1) 스캔 & 메타데이터
    def detect_pii(self, cur, table, col, dtype):
        for rx, why in PII_NAME_RULES:
            if rx.search(col):
                return why
        if dtype in ("character varying", "text", "character"):
            q = sql.SQL("SELECT {c}::text v FROM {s}.{t} WHERE {c} IS NOT NULL LIMIT 200").format(
                c=sql.Identifier(col), s=sql.Identifier(SCHEMA), t=sql.Identifier(table))
            vals = [r["v"] for r in cur.execute(q).fetchall()]
            for rx, why in PII_VALUE_RULES:
                hits = sum(1 for v in vals if rx.match(v))
                if vals and hits / len(vals) > 0.5:
                    return why
        return None

    def profile_column(self, cur, table, col, dtype, row_cnt):
        ident = dict(c=sql.Identifier(col), s=sql.Identifier(SCHEMA), t=sql.Identifier(table))
        stat = cur.execute(sql.SQL(
            "SELECT count(*) - count({c}) AS nulls, count(DISTINCT {c}) AS dist FROM {s}.{t}").format(**ident)).fetchone()
        info = {"null_ratio": round(stat["nulls"] / row_cnt, 4) if row_cnt else None,
                "distinct_cnt": stat["dist"], "min_val": None, "max_val": None, "top_values": None}
        is_key = col.endswith("_id") and not col.endswith("concept_id")
        if dtype in ("integer", "bigint", "numeric", "date", "smallint") and not is_key:
            mm = cur.execute(sql.SQL("SELECT min({c})::text mn, max({c})::text mx FROM {s}.{t}").format(**ident)).fetchone()
            info["min_val"], info["max_val"] = mm["mn"], mm["mx"]
        if not is_key and 0 < stat["dist"] <= 30:
            rows = cur.execute(sql.SQL(
                "SELECT {c}::text v, count(*) n FROM {s}.{t} WHERE {c} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 15"
            ).format(**ident)).fetchall()
            tops = []
            for r in rows:
                if r["n"] < MIN_CELL:          # 빈도 10 미만은 메타데이터에도 싣지 않음
                    continue
                label = r["v"]
                if col.endswith("concept_id") and r["v"].lstrip("-").isdigit():
                    c = self.concepts.get(int(r["v"]))
                    label = f'{r["v"]} ({c["concept_kor"]})' if c else (f'{r["v"]} (미매핑)' if r["v"] == "0" else r["v"])
                tops.append({"value": label, "count": r["n"]})
            info["top_values"] = tops or None
        return info

    def concept_summary(self, cur):
        """데이터셋에 들어있는 진단/검사/약품 종류별 대상자 수 (소수셀 억제)"""
        out = {}
        for domain, tbl, col in [("Condition", "condition_occurrence", "condition_concept_id"),
                                 ("Measurement", "measurement", "measurement_concept_id"),
                                 ("Drug", "drug_exposure", "drug_concept_id"),
                                 ("Procedure", "procedure_occurrence", "procedure_concept_id"),
                                 ("Visit", "visit_occurrence", "visit_concept_id")]:
            rows = cur.execute(sql.SQL(
                "SELECT {c} cid, count(DISTINCT person_id) n FROM {s}.{t} GROUP BY 1 ORDER BY 2 DESC").format(
                c=sql.Identifier(col), s=sql.Identifier(SCHEMA), t=sql.Identifier(tbl))).fetchall()
            items = []
            for r in rows:
                c = self.concepts.get(r["cid"])
                if not c:
                    continue
                items.append({"concept_id": r["cid"], "name": c["concept_kor"], "persons": suppress(r["n"])})
            out[domain] = items
        return out

    def run_quality(self, cur):
        results = []
        for rid, nm, typ, target, q_total, q_err in DQ_RULES:
            total = cur.execute(q_total).fetchone()["count"]
            err = cur.execute(q_err).fetchone()["count"]
            results.append({"rule_id": rid, "rule_nm": nm, "rule_type": typ, "target": target,
                            "checked_cnt": total, "error_cnt": err,
                            "error_ratio": round(err / total, 5) if total else 0})
        penalty = sum(min(15, r["error_ratio"] * 1000) for r in results)
        return results, round(max(0, 100 - penalty), 1)

    def scan(self):
        t0 = time.time()
        log("스캔 시작: 테이블 프로파일링 / 메타데이터 생성")
        with self.db_conn() as conn, conn.cursor() as cur:
            src = cur.execute("SELECT * FROM cdm.cdm_source").fetchone()
            tables = [r["table_name"] for r in cur.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema=%s ORDER BY table_name",
                (SCHEMA,)).fetchall() if r["table_name"] not in SKIP_TABLES]
            order = ["person", "observation_period", "visit_occurrence", "condition_occurrence",
                     "measurement", "drug_exposure", "procedure_occurrence"]
            tables.sort(key=lambda x: order.index(x) if x in order else 99)
            out_tables, pii = [], []
            for t in tables:
                row_cnt = cur.execute(sql.SQL("SELECT count(*) FROM {s}.{t}").format(
                    s=sql.Identifier(SCHEMA), t=sql.Identifier(t))).fetchone()["count"]
                cols = cur.execute(
                    "SELECT column_name, data_type FROM information_schema.columns "
                    "WHERE table_schema=%s AND table_name=%s ORDER BY ordinal_position", (SCHEMA, t)).fetchall()
                elements = []
                for c in cols:
                    col, dtype = c["column_name"], c["data_type"]
                    why = self.detect_pii(cur, t, col, dtype)
                    if why:
                        pii.append({"table": t, "column": col, "reason": why, "action": "메타데이터에서 제외"})
                        log(f"  ! 개인정보 탐지 -> 제외: {t}.{col} ({why})")
                        continue
                    term = self.terms.get(col, {})
                    prof = self.profile_column(cur, t, col, dtype, row_cnt)
                    elements.append({
                        "column_nm": col, "element_nm": term.get("term_nm", col),
                        "description": term.get("description"), "data_type": dtype,
                        "std_term_id": term.get("term_id"),
                        "code_system": {"condition_concept_id": "OMOP(SNOMED/KCD)", "measurement_concept_id": "OMOP(LOINC)",
                                        "drug_concept_id": "OMOP(RxNorm/ATC)", "procedure_concept_id": "OMOP",
                                        "unit_concept_id": "UCUM", "condition_source_value": "KCD"}.get(col),
                        **prof})
                out_tables.append({"table_nm": t, "row_cnt": row_cnt, "elements": elements})
                log(f"  - {t}: {row_cnt:,}행, 항목 {len(elements)}개")

            period = cur.execute("SELECT min(observation_period_start_date) s, max(observation_period_end_date) e "
                                 "FROM cdm.observation_period").fetchone()
            persons = cur.execute("SELECT count(*) FROM cdm.person").fetchone()["count"]
            summary = self.concept_summary(cur)
            dq, score = self.run_quality(cur)

        themes = [c["name"] for c in summary["Condition"] if c["persons"]]
        keywords = ["OMOP CDM", "EHR", "임상데이터"] + [c["name"] for c in summary["Measurement"][:15]] + \
                   [c["name"] for c in summary["Drug"][:15]] + [c["name"] for c in summary["Procedure"][:10]]
        payload = {
            "dataset_key": "omop-cdm",
            "title": f'{self.org_nm} OMOP CDM 임상데이터',
            "description": src["source_description"],
            "themes": themes, "keywords": keywords,
            "temporal_start": str(period["s"]), "temporal_end": str(period["e"]),
            "person_cnt": round(persons, -2),          # 대상자 수는 100단위로 범주화
            "record_cnt": sum(t["row_cnt"] for t in out_tables),
            "update_freq": "월",
            "dcat": {"@type": "dcat:Dataset", "conformsTo": f'OMOP CDM {src["cdm_version"]}',
                     "vocabularyVersion": src["vocabulary_version"], "publisher": self.org_nm,
                     "accessRights": "제한(DRB 심의 후 제공)", "registration": "Agent 자동생성",
                     "agentVersion": AGENT_VERSION, "conceptSummary": summary},
            "tables": out_tables, "pii_findings": pii, "quality": dq, "quality_score": score,
        }
        r = self.http.post("/api/agent/metadata", json=payload)
        r.raise_for_status()
        res = r.json()
        log(f"메타데이터 전송 완료 ({time.time() - t0:.1f}초) -> 포털 처리결과: {res.get('status')}, "
            f"버전 {res.get('version')}, 변경 {res.get('diff_summary')}, 품질점수 {score}")

    # -------------------------------------------------------- 2) 코호트 질의
    # 영역별 (테이블, 개념 컬럼, 날짜 컬럼)
    TBL = {"Condition": ("condition_occurrence", "condition_concept_id", "condition_start_date"),
           "Measurement": ("measurement", "measurement_concept_id", "measurement_date"),
           "Drug": ("drug_exposure", "drug_concept_id", "drug_exposure_start_date"),
           "Procedure": ("procedure_occurrence", "procedure_concept_id", "procedure_date"),
           "Visit": ("visit_occurrence", "visit_concept_id", "visit_start_date")}
    OPS = {">": ">", ">=": ">=", "<": "<", "<=": "<=", "=": "="}

    def item_sql(self, item, k, params, person, period, idx=None):
        """조건 1개 → SQL 식.
        item = {domain, concept_ids|concept_id, value_min?, value_max?, (op, value)?, min_count?, min_days?,
                window?: {dir: before|after, days}}
        idx = 인덱스일 SQL 식 (window 조건용)"""
        t, ccol, dcol = self.TBL[item["domain"]]
        ids = [int(x) for x in (item.get("concept_ids") or [item["concept_id"]])]
        params[f"{k}c"] = ids
        cond = [f"x.person_id = {person}", f"x.{ccol} = ANY(%({k}c)s)"]
        if item["domain"] == "Measurement":
            if item.get("value_min") is not None:
                cond.append(f"x.value_as_number >= %({k}lo)s"); params[f"{k}lo"] = float(item["value_min"])
            if item.get("value_max") is not None:
                cond.append(f"x.value_as_number <= %({k}hi)s"); params[f"{k}hi"] = float(item["value_max"])
            if item.get("op") in self.OPS and item.get("value") is not None:      # 이전 형식 호환
                cond.append(f"x.value_as_number {self.OPS[item['op']]} %({k}v)s"); params[f"{k}v"] = float(item["value"])
        if period.get("from"):
            cond.append(f"x.{dcol} >= %(pf)s"); params["pf"] = period["from"]
        if period.get("to"):
            cond.append(f"x.{dcol} <= %(pt)s"); params["pt"] = period["to"]
        w = item.get("window")
        if w and idx:
            params[f"{k}w"] = int(w.get("days") or 365)
            if w.get("dir") == "after":
                cond.append(f"x.{dcol} > {idx} AND x.{dcol} <= {idx} + %({k}w)s")
            else:
                cond.append(f"x.{dcol} <= {idx} AND x.{dcol} >= {idx} - %({k}w)s")
        body = f"FROM cdm.{t} x WHERE {' AND '.join(cond)}"
        if item["domain"] == "Drug" and item.get("min_days"):
            params[f"{k}n"] = int(item["min_days"])
            return f"(SELECT coalesce(sum(x.days_supply), 0) {body}) >= %({k}n)s"
        if int(item.get("min_count") or 1) > 1:
            params[f"{k}n"] = int(item["min_count"])
            return f"(SELECT count(*) {body}) >= %({k}n)s"
        return f"EXISTS (SELECT 1 {body})"

    def build_cohort_sql(self, c: dict):
        where, params = [], {}
        ref_year = date.today().year
        if c.get("gender") in ("M", "F"):
            where.append("p.gender_concept_id = %(g)s")
            params["g"] = 8507 if c["gender"] == "M" else 8532
        if c.get("age_min") is not None:
            where.append("%(ry)s - p.year_of_birth >= %(amin)s")
            params["amin"] = int(c["age_min"])
        if c.get("age_max") is not None:
            where.append("%(ry)s - p.year_of_birth <= %(amax)s")
            params["amax"] = int(c["age_max"])
        params["ry"] = ref_year
        period = c.get("period") or {}

        # 인덱스일(관찰 시작): 군을 정의하는 항목의 최초 발생일 (연구 설계 SFR-013). 없으면 '한 번이라도' 기준
        idx_sel, post = "", []
        ix = c.get("index_item")
        if ix and ix.get("domain") in self.TBL:
            t, ccol, dcol = self.TBL[ix["domain"]]
            ix1 = {**ix, "min_count": 1, "min_days": None, "window": None}
            inner = self.item_sql(ix1, "ix", params, "p.person_id", period)
            idx_sel = ", (" + inner.replace("EXISTS (SELECT 1 ", f"(SELECT min(x.{dcol}) ", 1) + ") AS idx"
            post.append("b.idx IS NOT NULL")
        # 포함/제외 조건: 인덱스일 기준 기간(window)이 있는 조건은 인덱스일을 구한 뒤에 적용
        for kind in ("include", "exclude"):
            for i, item in enumerate(c.get(kind) or []):
                if item.get("domain") not in self.TBL:
                    continue
                k = f"{kind[:2]}{i}"
                if item.get("window") and idx_sel:
                    e = self.item_sql(item, k, params, "b.person_id", period, idx="b.idx")
                    post.append(e if kind == "include" else f"NOT {e}")
                else:
                    e = self.item_sql({**item, "window": None}, k, params, "p.person_id", period)
                    where.append(e if kind == "include" else f"NOT {e}")
        base = f"SELECT p.person_id, p.gender_concept_id, %(ry)s - p.year_of_birth AS age{idx_sel} FROM cdm.person p"
        if where:
            base += " WHERE " + " AND ".join(where)
        # 결과변수: 인덱스일 이후 관찰기간 안의 발생 (기왕력 제외 옵션)
        out_sel, out_row = "FALSE", ""
        oc = c.get("outcome")
        if oc and oc.get("domain") in self.TBL:
            t, ccol, dcol = self.TBL[oc["domain"]]
            params["oc"] = [int(x) for x in (oc.get("concept_ids") or [oc["concept_id"]])]
            ex = f"FROM cdm.{t} o WHERE o.person_id = b.person_id AND o.{ccol} = ANY(%(oc)s)"
            if idx_sel:
                params["fu"] = int(oc.get("followup_days") or 1825)
                out_sel = f"EXISTS (SELECT 1 {ex} AND o.{dcol} > b.idx AND o.{dcol} <= b.idx + %(fu)s)"
                if oc.get("exclude_prior", True):
                    post.append(f"NOT EXISTS (SELECT 1 {ex} AND o.{dcol} <= b.idx)")
            else:
                out_sel = f"EXISTS (SELECT 1 {ex})"
            out_row = "UNION ALL SELECT 'outcome', NULL, count(*) FILTER (WHERE has_out) FROM cohort"
        post_where = ("WHERE " + " AND ".join(post)) if post else ""
        q = f"""WITH b AS ({base}),
                cohort AS (SELECT b.*, {out_sel} AS has_out FROM b {post_where})
                SELECT 'total' k, NULL::text v, count(*) n FROM cohort
                UNION ALL SELECT 'gender', gender_concept_id::text, count(*) FROM cohort GROUP BY 2
                UNION ALL SELECT 'age', (least(age, 89) / 10 * 10)::text, count(*) FROM cohort GROUP BY 2
                {out_row}"""
        return q, params

    def run_cohort(self, criteria: dict):
        q, params = self.build_cohort_sql(criteria)
        t0 = time.time()
        with self.db_conn() as conn:
            rows = conn.execute(q, params).fetchall()
        res = {"total": None, "by_gender": {}, "by_age": {}}
        for r in rows:
            if r["k"] == "total":
                res["total"] = suppress(r["n"])
            elif r["k"] == "outcome":
                res["outcome_n"] = suppress(r["n"])
            elif r["k"] == "gender":
                res["by_gender"][{"8507": "남", "8532": "여"}.get(r["v"], r["v"])] = suppress(r["n"])
            else:
                res["by_age"][f'{r["v"]}대'] = suppress(r["n"])
        res["by_age"] = dict(sorted(res["by_age"].items(), key=lambda kv: int(kv[0][:-1])))
        if res["total"] is None:
            # 전체가 10명 미만이면 세부 분포도 공개하지 않음 (어떤 범주가 존재하는지도 정보가 됨)
            res["by_gender"], res["by_age"] = {}, {}
            if "outcome_n" in res:
                res["outcome_n"] = None
        else:
            # 2차 억제: 억제된 칸이 하나뿐이면 '합계-나머지'로 역산 가능하므로 다음으로 작은 칸도 억제
            for k in ("by_gender", "by_age"):
                d = res[k]
                if list(d.values()).count(None) == 1 and len(d) > 1:
                    smallest = min((kk for kk, v in d.items() if v is not None), key=lambda kk: d[kk])
                    d[smallest] = None
        res["elapsed_ms"] = int((time.time() - t0) * 1000)
        res["min_cell"] = MIN_CELL
        return res

    def poll_tasks(self):
        tasks = self.http.get("/api/agent/tasks").json()
        for t in tasks:
            log(f"코호트 질의 수신 #{t['dispatch_id']} (질의 {t['query_id']})")
            try:
                res = self.run_cohort(t["criteria"])
                self.http.post(f"/api/agent/tasks/{t['dispatch_id']}/result", json={"ok": True, "result": res})
                shown = res["total"] if res["total"] is not None else f"<{MIN_CELL}"
                log(f"  -> 집계 {shown}명, {res['elapsed_ms']}ms, 회신 완료 (원천데이터 전송 없음)")
            except Exception as e:  # noqa: BLE001
                self.http.post(f"/api/agent/tasks/{t['dispatch_id']}/result", json={"ok": False, "error": str(e)})
                log(f"  -> 오류: {e}")
        return len(tasks)

    # -------------------------------------------------------- 메인 루프
    def run(self, interval: float, rescan_min: float, once: bool):
        log(f"Agent 시작: {self.org_nm} (DB={self.db}, 포털={config.PORTAL_URL})")
        while True:
            try:
                self.heartbeat()
                break
            except httpx.HTTPError as e:
                log(f"포털 접속 대기 중... ({e.__class__.__name__}) 포털(run_portal.bat)이 켜져 있는지 확인하세요")
                time.sleep(3)
        self.load_reference()
        for i in range(1, 4):      # 포털이 일시 오류(동시 전송 충돌 등)면 다시 보냄 (11/16)
            try:
                self.scan()
                break
            except httpx.HTTPError as e:
                log(f"메타데이터 전송 실패 ({i}/3): {e} — 5초 뒤 다시 보냄" if i < 3 else f"메타데이터 전송 실패 (3/3): {e} — 포털 로그 확인")
                time.sleep(5)
        last_scan, last_hb = time.time(), time.time()
        if once:
            self.poll_tasks()
            return
        log(f"코호트 질의 폴링 시작 ({interval}초 간격). 종료: Ctrl+C")
        while True:
            try:
                self.poll_tasks()
                if time.time() - last_hb > 30:
                    self.heartbeat()
                    last_hb = time.time()
                if rescan_min and time.time() - last_scan > rescan_min * 60:
                    self.scan()
                    last_scan = time.time()
            except httpx.HTTPError as e:
                log(f"포털 통신 오류: {e}")
            time.sleep(interval)


def main():
    ap = argparse.ArgumentParser(description="헬스데이터포털 의료기관 Agent (프로토타입)")
    ap.add_argument("--org", required=True, help="기관코드: PNU / KNU / CNU")
    ap.add_argument("--interval", type=float, default=2.0, help="코호트 질의 폴링 간격(초)")
    ap.add_argument("--rescan", type=float, default=0, help="메타데이터 재스캔 주기(분), 0이면 시작 시 1회")
    ap.add_argument("--once", action="store_true", help="스캔 + 대기중 질의 1회 처리 후 종료(테스트용)")
    a = ap.parse_args()
    try:
        Agent(a.org).run(a.interval, a.rescan, a.once)
    except KeyboardInterrupt:
        log("Agent 종료")


if __name__ == "__main__":
    main()

"""관리자 영역 API: AI 모델 관리(SFR-006) · 서식 조회 + 화면 상단 AI 상태."""
from fastapi import APIRouter, Body, Depends, HTTPException
from psycopg.types.json import Jsonb

from ai import gateway as G

router = APIRouter(tags=["admin-ai"])


def _db():
    from portal.app import db  # 순환 import 방지
    yield from db()


# ---------------------------------------------------------------- 공용: AI 상태 (상단 표시)
@router.get("/api/ai/status")
def ai_status(conn=Depends(_db)):
    out = {}
    for mid in ("doc-writer", "research-design", "embedding", "ai-search", "rerank"):
        try:
            out[mid] = G.model_status(conn, mid)
        except G.AIError as e:
            out[mid] = {"model_id": mid, "error": str(e)}
    last = conn.execute("""SELECT is_ok ok, endpoint_cd endpoint_id, called_at created_at FROM ai.call_log WHERE model_cd IS NOT NULL
                           ORDER BY call_id DESC LIMIT 1""").fetchone()
    out["last_call"] = last
    return out


# ---------------------------------------------------------------- SFR-006 AI 모델 관리
A = "/api/admin/ai"
STATS_SQL = """SELECT {key} k, count(*) calls, count(*) FILTER (WHERE ok) ok_cnt,
                      round(avg(latency_ms) FILTER (WHERE ok)) avg_ms,
                      percentile_disc(0.95) WITHIN GROUP (ORDER BY latency_ms) FILTER (WHERE ok) p95_ms,
                      count(*) FILTER (WHERE ok AND fallback_rank > 0) fallback_cnt, max(created_at) last_call,
                      sum(tokens_out) tokens_out
               FROM (""" + G.CALL_SQL + """) c WHERE created_at > now() - interval '30 days' AND {key} IS NOT NULL GROUP BY 1"""


@router.get(A + "/models")
def models(conn=Depends(_db)):
    stats = {r["k"]: r for r in conn.execute(STATS_SQL.format(key="model_id"))}
    edits = {r["model_id"]: r for r in conn.execute(
        """SELECT c.model_cd model_id, count(*) n, round(avg(e.edit_ratio), 3) avg_edit FROM aply.doc_edit e
           JOIN ai.call_log c ON c.call_id = e.ai_call_id GROUP BY 1""")}
    rows = conn.execute("SELECT * FROM (" + G.MODEL_SQL + """) m
                           ORDER BY array_position(ARRAY['생성형 LLM','임베딩','리랭커','규칙기반']::text[], model_type::text),
                                    array_position(ARRAY['운영','개발','계획','중지']::text[], status::text), model_id""").fetchall()
    for m in rows:
        m["stats"] = stats.get(m["model_id"])
        m["edits"] = edits.get(m["model_id"])
    return rows


@router.put(A + "/models/{model_id}")
def model_update(model_id: str, b: dict = Body(...), conn=Depends(_db)):
    cur = conn.execute(G.MODEL_SQL + " WHERE model_cd=%s", (model_id,)).fetchone()
    if not cur:
        raise HTTPException(404)
    labels = {"status": "상태변경", "version": "버전변경", "chain": "연결변경", "params": "정보수정", "description": "정보수정"}
    for col, action in labels.items():
        if col not in b or b[col] == cur[col]:
            continue
        val = b[col]
        if col == "status" and val not in ("운영", "개발", "계획", "중지"):
            raise HTTPException(400, "상태 값 오류")
        if col == "chain":
            known = {r["endpoint_cd"] for r in conn.execute("SELECT endpoint_cd FROM ai.endpoint")}
            val = [e for e in val if e in known]
        dbcol = {"status": "status_cd", "version": "version_txt", "chain": "chain", "params": "params_json", "description": "description_txt"}[col]
        conn.execute(f"UPDATE ai.model SET {dbcol}=%s, updated_at=now() WHERE model_cd=%s",
                     (Jsonb(val) if col == "params" else val, model_id))
        # 모델 변경 이력은 공통 변경 이력으로 (v0.3 — 옛 tb_ai_model_hist 흡수). 대상 행은 문자 코드라 field_nm 에 모델 코드
        conn.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_val, after_val, reason_txt, changed_by)
                        VALUES ('ai.model', 0, %s, %s, %s, %s, %s, '관리자')""",
                     (model_id, {"상태변경": "상태변경", "버전변경": "배포"}.get(action, "수정"),
                      Jsonb({"column": col, "value": str(cur[col])}), Jsonb({"column": col, "value": str(val), "action": action}), b.get("memo")))
    return conn.execute(G.MODEL_SQL + " WHERE model_cd=%s", (model_id,)).fetchone()


@router.get(A + "/models/{model_id}/history")
def model_history(model_id: str, conn=Depends(_db)):
    return conn.execute("""SELECT audit_id hist_id, field_nm model_id, coalesce(after_val->>'action', action_cd) action,
                                  coalesce(before_val->>'value', before_val #>> '{}') before_val, coalesce(after_val->>'value', after_val #>> '{}') after_val,
                                  reason_txt memo, changed_at created_at
                           FROM cmm.audit_log WHERE entity_nm='ai.model' AND field_nm=%s ORDER BY audit_id DESC""", (model_id,)).fetchall()


@router.get(A + "/endpoints")
def endpoints(conn=Depends(_db)):
    stats = {r["k"]: r for r in conn.execute(STATS_SQL.format(key="endpoint_id"))}
    rows = conn.execute("SELECT * FROM (" + G.EP_SQL + ") e ORDER BY kind, created_at, endpoint_id").fetchall()
    used = {}
    for m in conn.execute("SELECT model_cd model_id, model_nm, chain FROM ai.model"):
        for i, e in enumerate(m["chain"] or []):
            used.setdefault(e, []).append({"model_id": m["model_id"], "model_nm": m["model_nm"], "rank": i})
    for r in rows:
        r["stats"] = stats.get(r["endpoint_id"])
        r["used_by"] = used.get(r["endpoint_id"], [])
        r["has_key"] = bool(G._key(r)) or r["provider"] == "openai_compat"
    return rows


@router.post(A + "/endpoints/{endpoint_id}/check")
def endpoint_check(endpoint_id: str, conn=Depends(_db)):
    return G.check_endpoint(conn, endpoint_id)


@router.put(A + "/endpoints/{endpoint_id}")
def endpoint_update(endpoint_id: str, b: dict = Body(...), conn=Depends(_db)):
    if b.get("status") not in ("사용", "중지"):
        raise HTTPException(400, "상태 값 오류")
    conn.execute("UPDATE ai.endpoint SET status_cd=%s WHERE endpoint_cd=%s", (b["status"], endpoint_id))
    return conn.execute(G.EP_SQL + " WHERE endpoint_cd=%s", (endpoint_id,)).fetchone()


@router.get(A + "/calls")
def calls(limit: int = 50, model_id: str | None = None, conn=Depends(_db)):
    return conn.execute(G.CALL_SQL + """ WHERE (%(m)s::text IS NULL OR c.model_cd=%(m)s)
                           ORDER BY c.call_id DESC LIMIT %(n)s""", {"m": model_id, "n": min(limit, 200)}).fetchall()


@router.get(A + "/daily")
def daily(conn=Depends(_db)):
    """최근 14일 일자별 호출·오류·평균 지연 (차트용)"""
    return conn.execute("""SELECT (called_at AT TIME ZONE 'Asia/Seoul')::date d, model_cd model_id, count(*) calls,
                                  count(*) FILTER (WHERE NOT is_ok) errors, round(avg(latency_ms) FILTER (WHERE is_ok)) avg_ms
                           FROM ai.call_log WHERE called_at > now() - interval '14 days' AND model_cd IS NOT NULL
                           GROUP BY 1, 2 ORDER BY 1, 2""").fetchall()


# ---------------------------------------------------------------- 서식 (SFR-008 / SFR-016 연계) - 조회 (편집은 다음 단계)
@router.get("/api/admin/templates")
def templates(conn=Depends(_db)):
    rows = conn.execute("""SELECT template_cd template_id, template_nm, doc_type_cd doc_type, apply_to_txt apply_to, sections_json sections,
                                  version_no version, updated_at FROM aply.doc_template ORDER BY doc_type_cd, template_cd""").fetchall()
    used = {r["template_id"]: r["n"] for r in conn.execute(
        "SELECT template_cd template_id, count(DISTINCT application_id) n FROM aply.application_doc GROUP BY 1")}
    fb = {}
    for r in conn.execute("""SELECT d.template_cd template_id, e.section_key, count(*) n, round(avg(e.edit_ratio), 3) avg_edit
                             FROM aply.doc_edit e JOIN aply.application_doc d USING (app_doc_id) GROUP BY 1, 2"""):
        fb.setdefault(r["template_id"], {})[r["section_key"]] = {"n": r["n"], "avg_edit": r["avg_edit"]}
    for t in rows:
        t["used"] = used.get(t["template_id"], 0)
        t["feedback"] = fb.get(t["template_id"], {})
    return rows

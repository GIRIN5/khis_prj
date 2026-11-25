"""상세 화면 부가 API (1차 오픈) — 메타데이터 내려받기(DCAT) · 코드표 보기 · 논문 더 보기 · 신청 링크 클릭 기록

주소는 예전 그대로 /api/v2/... (화면 호환). 기능 스위치: backend/core/ops.py FEATURE_ROUTES
"""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from backend.core.db import db as _db
from backend.services import metadata as M
from backend.services import papers as P

router = APIRouter(prefix="/api/v2", tags=["dataset-detail"])


def _split(v):
    return [x for x in (v or "").split(",") if x] or None


def _event(conn, code, target, q=None):
    conn.execute("INSERT INTO cmm.event_log (event_type_cd, event_cd, target_txt, query_txt) VALUES ('이용',%s,%s,%s)", (code, target, q))


@router.get("/datasets/{dataset_id}/papers")
def dataset_papers(dataset_id: int, offset: int = 0, limit: int = 20, conn=Depends(_db)):
    return {"items": P.dataset_papers(conn, dataset_id, limit=min(limit, 100), offset=offset), "counts": P.dataset_paper_counts(conn, dataset_id)}


@router.get("/code-sets/{code_set_id}")
def code_set(code_set_id: int, conn=Depends(_db)):
    return M.code_values(conn, code_set_id)


@router.post("/datasets/{dataset_id}/apply-click")
def apply_click(dataset_id: int, offering_id: int | None = None, conn=Depends(_db)):
    oid = offering_id or M.main_offering(conn, dataset_id)
    o = conn.execute("SELECT offering_cd FROM meta.offering WHERE offering_id=%s", (oid,)).fetchone()
    if o:
        _event(conn, "APPLY", o["offering_cd"])
        conn.execute("UPDATE srch.search_doc SET apply_cnt = apply_cnt + 1 WHERE offering_id=%s", (oid,))
    return {"ok": True}


@router.get("/dcat/{dataset_id}")
def dcat(dataset_id: int, offering_id: int | None = None, conn=Depends(_db)):
    """공개 메타데이터 (HealthDCAT-KR JSON-LD 형태, 현재 적용 버전). 제공(창구)은 dcat:distribution 으로"""
    d = conn.execute("SELECT current_version_id FROM meta.dataset WHERE dataset_id=%s", (dataset_id,)).fetchone()
    if not d:
        raise HTTPException(404)
    v = M.version_detail(conn, d["current_version_id"], offering_id=offering_id)
    out = {"@context": {"dcat": "http://www.w3.org/ns/dcat#", "dct": "http://purl.org/dc/terms/",
                        "healthdcatap": "http://healthdataportal.eu/ns/health#", "dpv": "https://w3id.org/dpv#"},
           "@type": "dcat:Dataset", "dct:identifier": v["dataset_code"], "dct:conformsTo": v["record"]["conformsTo"],
           "dct:issued": str(v["created_at"]), "dct:modified": str(v["updated_at"])}
    for g in v["groups"]:
        for i in g["items"]:
            vals = [x["value"] for x in i["values"] if x["value"]]
            if not vals:
                continue
            key = i["rdf"] + ("#manager" if i["attr_code"] == "DS_PUBLISHER_MANAGER" else "")
            tgt = out if g["class"] == "데이터셋" else out.setdefault(f"hdp:{g['class']}", {})
            tgt[key] = vals if i["repeatable"] or len(vals) > 1 else vals[0]
    out["dcat:distribution"] = [{"@type": "dcat:Distribution", "dct:identifier": o["offering_cd"], "dct:title": o["catalog_title"],
                                 "dcat:accessURL": o["access_url"], "hdp:channel": o["channel_cd"], "hdp:providerType": o["provider_type_cd"]}
                                for o in v["offerings"] if o["status_cd"] == "게시"]
    return out

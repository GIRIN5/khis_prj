"""PubMed(NCBI E-utilities) 호출 공통 - batch.papers.pubmed_fetch 등 PubMed 적재·점검 도구가 쓴다.
외부 연구정보 수집 출처는 PubMed 하나 (ScienceON·NTIS·DataON·공공데이터포털 연계는 2026-11-06 제거)."""
import os
import defusedxml.ElementTree as ET  # noqa: F401  (도구에서 C.ET 로 사용 · 외부 XML 안전하게 읽기, 시큐어코딩 12/22)

import httpx

TIMEOUT = 60
UA = "hdp-proto/1.0 (health data portal prototype)"
MONTH = {m: f"{i + 1:02d}" for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}


def _client():
    return httpx.Client(timeout=TIMEOUT, headers={"User-Agent": UA}, follow_redirects=True)


def _ncbi_params():
    p = {"tool": "hdp-proto"}
    if os.getenv("NCBI_API_KEY"):
        p["api_key"] = os.getenv("NCBI_API_KEY")
    if os.getenv("NCBI_EMAIL"):
        p["email"] = os.getenv("NCBI_EMAIL")
    return p

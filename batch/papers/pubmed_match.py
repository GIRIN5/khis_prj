"""우리 검색식으로 PubMed 에서 데이터셋 연관 논문 찾기 → 의정원 논문DB(1,923편)와 비교 (2026-11-17 시험)

실행 (hdp-proto 폴더에서, 인터넷 필요):
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_match              검색 + 논문 정보 받기 + 비교 보고서
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_match --compare     이미 받은 결과로 비교만 다시
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_match --only KNHANES,TB   일부 검색식만
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_match --set v2      v2 검색식(일반 규칙 ①~③ 자동 적용, batch.papers.pubmed_query_rules)
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_match --set v2b     v2 + 규칙 ①-b(핵심 단어 근접 검색)
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_match --set v2c     v2b 에서 근접 검색은 '고유' 판정 묶음만

  * 검색식: batch.papers.pubmed_query_v1 (의정원 검색식·논문 목록은 보지 않고 작성)
  * 기간: 최근 5년 (발행일 2022-01-01 ~ 2026-12-31)
  * 비교: 의정원이 2025:2026 으로 한정한 데이터셋은 양쪽 모두 2025년 이후 논문만 비교 (기간 맞춤)
  * 의정원 검색식(rsch.search_query 작성 '의정원', 23종)도 그대로 다시 돌려 10/07 수집 건수와 재현 여부를 함께 봄
  * 의정원이 연결하지 않은 286개 영역은 정답지가 없으므로 묶음별 건수 + 표본 검토 시트로 따로 정리
  * PubMed E-utilities 공개 API. 키 없이 초당 3회. .env 에 NCBI_API_KEY 가 있으면 초당 10회
  * DB는 읽기만 (rsch.document · rsch.dataset_document 판정 주체 '의정원' = 의정원 판정, meta.offering = 제공→데이터셋)
    단, 찾은 논문 중 pmd 에 없는 것은 pmd 에 넣음 (12/4)

결과: data/papers_work/pubmed_match/
  hits.csv          검색식별로 찾은 PMID
  articles.csv      찾은 논문 정보 (제목·학술지·연도·DOI·저자 소속)
  ours.csv          우리 배정: 제공 코드 × PMID (+ 배분 규칙)
  비교보고서_YYMMDD.xlsx   요약 · 검색식별 · 데이터셋별 · 의정원만(놓침) · 우리만 · 의정원검색식_재실행 · 보류영역 · 표본검토
"""
import argparse
import random
import csv
import json
import os
import re
import sys
import time
import defusedxml.ElementTree as ET  # 외부 XML 안전하게 읽기 (시큐어코딩 12/22)
from collections import defaultdict
from datetime import date

import httpx
import psycopg
from psycopg.rows import dict_row

from batch.papers import pubmed_fetch as PF

from backend.core import config
from batch.papers.pubmed_query_v1 import CANCER, KCURE_HOSP, Q
from batch.papers import pubmed_query_v1 as _v1

OUT = config.ROOT / "data" / "papers_work" / "pubmed_match"
CACHE = OUT / "cache"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
YEAR_FROM, YEAR_TO = date.today().year - 4, date.today().year     # 최근 5년 (2022~2026)
KEY = os.getenv("NCBI_API_KEY", "").strip()
WAIT = 0.12 if KEY else 0.38
MAX_PER_QUERY = 9999
ES = "es_"            # 검색 결과 캐시 파일 앞글자 (v2 는 es2_)
TAG = ""


def log(m):
    print(time.strftime("[%H:%M:%S] ") + m, flush=True)


# ------------------------------------------------------------------ PubMed
class PubMed:
    def __init__(self):
        self.http = httpx.Client(timeout=60, headers={"User-Agent": "hdp-proto/1.0 (pubmed_trial)"})
        self.last = 0

    def get(self, ep, **p):
        p.update(tool="hdp-proto", **({"api_key": KEY} if KEY else {}))
        for i in range(5):
            gap = time.time() - self.last
            if gap < WAIT:
                time.sleep(WAIT - gap)
            self.last = time.time()
            try:
                r = self.http.post(f"{EUTILS}/{ep}", data=p)
                if r.status_code == 429 or r.status_code >= 500:
                    raise httpx.HTTPStatusError(str(r.status_code), request=r.request, response=r)
                r.raise_for_status()
                return r
            except httpx.HTTPError as e:
                log(f"  ! {ep} 재시도 {i + 1}/5: {e}")
                time.sleep(2 + i * 3)
        raise RuntimeError(f"PubMed {ep} 실패")

    def _es(self, term, y1=None, y2=None):
        p = dict(db="pubmed", term=term, retmax=MAX_PER_QUERY, retmode="json")
        if y1:
            p.update(datetype="pdat", mindate=f"{y1}/01/01", maxdate=f"{y2}/12/31")
        j = self.get("esearch.fcgi", **p).json()["esearchresult"]
        return int(j.get("count", 0)), j.get("idlist", []), j.get("querytranslation", "")

    def count(self, term):
        """최근 5년 창 안의 건수만. 반환 (건수, 구절이 PubMed 색인에 없음 여부)"""
        j = self.get("esearch.fcgi", db="pubmed", term=term, retmax=0, retmode="json", datetype="pdat",
                     mindate=f"{YEAR_FROM}/01/01", maxdate=f"{YEAR_TO}/12/31").json()["esearchresult"]
        wl, el = j.get("warninglist") or {}, j.get("errorlist") or {}
        return int(j.get("count", 0)), bool(wl.get("quotedphrasesnotfound") or el.get("phrasesnotfound"))

    def search(self, term, window=True):
        """window=True: 최근 5년 창. 1만 건이 넘으면 연도별로 나눠 받음 (PubMed 1회 상한 9,999건)"""
        if not window:
            return self._es(term)
        n, ids, tr = self._es(term, YEAR_FROM, YEAR_TO)
        if n > MAX_PER_QUERY:
            ids = []
            for y in range(YEAR_FROM, YEAR_TO + 1):
                ny, iy, _ = self._es(term, y, y)
                if ny > MAX_PER_QUERY:
                    log(f"  ! {y}년만 {ny:,}건 — 앞 {MAX_PER_QUERY:,}건만 받음")
                ids += iy
        return n, ids, tr

    def fetch(self, pmids):
        root = ET.fromstring(self.get("efetch.fcgi", db="pubmed", id=",".join(pmids), retmode="xml").content)
        out = []
        for a in root.findall(".//PubmedArticle"):
            mc = a.find("MedlineCitation")
            art = mc.find("Article")
            txt = lambda e: "".join(e.itertext()).strip() if e is not None else ""  # noqa: E731
            year = mc.findtext("Article/Journal/JournalIssue/PubDate/Year") or (mc.findtext("Article/Journal/JournalIssue/PubDate/MedlineDate") or "")[:4]
            doi = next((x.text for x in a.findall(".//ArticleId") if x.get("IdType") == "doi"), "")
            affs = sorted({txt(x) for x in art.findall(".//AffiliationInfo/Affiliation")})
            out.append({"pmid": mc.findtext("PMID"), "title": txt(art.find("ArticleTitle")),
                        "abstract": " ".join(txt(x) for x in art.findall("Abstract/AbstractText")),
                        "journal": art.findtext("Journal/ISOAbbreviation") or art.findtext("Journal/Title") or "",
                        "year": year, "doi": doi or "", "affiliations": " | ".join(affs)[:4000]})
        return out


# ------------------------------------------------------------------ 배분 규칙
def years_in(text):
    ys = set()
    for a, b in re.findall(r"\b(20[0-2]\d)\s*(?:-|–|—|~|to|through|and)\s*(20[0-2]\d)\b", text):
        a, b = int(a), int(b)
        if a <= b <= a + 20:
            ys.update(range(a, b + 1))
    ys.update(int(y) for y in re.findall(r"\b(20[0-2]\d)\b", text))
    return {y for y in ys if 2007 <= y <= 2024}


def rule_knhanes(art):
    ys = years_in(f'{art["title"]} {art["abstract"]}')
    return ["CD001"] + [f"DS-{y - 2006:03d}" for y in sorted(ys)]


def rule_knhanes_air(art):
    ys = years_in(f'{art["title"]} {art["abstract"]}')
    out = {"CD007"}
    for y in ys:
        out.add({2007: "DS-019", 2008: "DS-020", 2021: "DS-022", 2022: "DS-023"}.get(y, "DS-021" if 2009 <= y <= 2020 else None))
    return sorted(x for x in out if x)


def has(text, *ws):
    t = text.lower()
    return any(w.lower() in t for w in ws)


def rule_nhis(art):
    t = f'{art["title"]} {art["abstract"]}'
    out = set()
    if has(t, "sample cohort", "NHIS-NSC", "National Sample Cohort", "NHIS-NHID"):
        out.add("CD006")
    if has(t, "health screening cohort", "NHIS-HEALS", "HEALS"):
        out.add("CD022")
    if has(t, "senior cohort", "elderly cohort", "NHIS-Senior", "older adult cohort"):
        out.add("CD023")
    if has(t, "long-term care"):
        out.add("CD028")
    if out:
        return sorted(out)
    out = {"CD029", "CD024", "CD025", "DS-049"}           # 맞춤형 연구 DB · 자격 · 진료
    if has(t, "health screening", "health examination", "health check-up", "health checkup", "health check"):
        out |= {"CD026", "DS-050", "DS-051"}
    if has(t, "cancer screening"):
        out.add("DS-058")
        for k, cd in {"breast": "DS-054", "colorectal": "DS-055", "cervical": "DS-056", "liver": "DS-057", "hepatocellular": "DS-057",
                      "gastric": "DS-059", "stomach": "DS-059"}.items():
            if has(t, k):
                out.add(cd)
    if has(t, "mortality", "death", "died"):
        out.add("DS-053")
    if has(t, "medical institution", "hospital characteristics", "healthcare provider", "hospital volume"):
        out |= {"CD027", "DS-052"}
    return sorted(out)


KC_SAMPLE = {"간암": "k-2", "대장암": "k-3", "위암": "k-9", "유방암": "k-10", "췌장암": "k-11", "폐암": "k-12"}
KC_STAGE = {"간암": "k-4", "대장암": "k-5", "위암": "k-6", "유방암": "k-7", "폐암": "k-8"}
KC_CLIN = {  # (병원, 암종 또는 Baseline) → K-CURE 제공 + 같은 데이터의 의데중 제공
    ("건양대", "Baseline"): ["k-13"], ("건양대", "유방암"): ["k-14"], ("건양대", "간암"): ["k-15"], ("건양대", "폐암"): ["k-16"], ("건양대", "전립선암"): ["k-17"],
    ("고려대", "Baseline"): ["k-18"], ("고려대", "유방암"): ["k-19"], ("고려대", "대장암"): ["k-20"], ("고려대", "췌장암"): ["k-21"], ("고려대", "전립선암"): ["k-22"],
    ("국립암센터", "Baseline"): ["k-23"], ("국립암센터", "위암"): ["k-25", "5-24"], ("국립암센터", "유방암"): ["k-26", "5-23"],
    ("국립암센터", "대장암"): ["k-27", "5-26"], ("국립암센터", "간암"): ["k-28", "5-25"], ("국립암센터", "췌장암"): ["k-29", "5-27"],
    ("국립암센터", "폐암"): ["k-30", "5-28"], ("국립암센터", "신장암"): ["k-31"], ("국립암센터", "전립선암"): ["k-32"],
    ("길", "Baseline"): ["k-33"], ("길", "위암"): ["k-34"], ("길", "대장암"): ["k-35"], ("길", "췌장암"): ["k-36"], ("길", "신장암"): ["k-37"],
    ("대구가톨릭", "Baseline"): ["k-38"], ("대구가톨릭", "유방암"): ["k-40"], ("대구가톨릭", "대장암"): ["k-41"], ("대구가톨릭", "폐암"): ["k-42"],
    ("대구가톨릭", "전립선암"): ["k-43"], ("동국대일산", "췌장암"): ["k-44"], ("보라매", "췌장암"): ["k-45"],
    ("부산대", "Baseline"): ["k-46"], ("부산대", "위암"): ["k-47", "2-02"], ("부산대", "대장암"): ["k-48", "2-03"], ("부산대", "폐암"): ["k-49", "2-04"],
    ("부산대", "전립선암"): ["k-50", "2-05"],
    ("분당서울대", "Baseline"): ["k-51"], ("분당서울대", "유방암"): ["k-52"], ("분당서울대", "대장암"): ["k-53"], ("분당서울대", "폐암"): ["k-54"],
    ("분당서울대", "신장암"): ["k-55"],
    ("삼성서울", "Baseline"): ["k-56"], ("삼성서울", "유방암"): ["k-57"], ("삼성서울", "간암"): ["k-58"], ("삼성서울", "췌장암"): ["k-59"], ("삼성서울", "신장암"): ["k-60"],
    ("서울대", "Baseline"): ["k-61"], ("서울대", "위암"): ["k-62", "4-18"], ("서울대", "간암"): ["k-63", "4-19"], ("서울대", "폐암"): ["k-64", "4-20"],
    ("서울대", "신장암"): ["k-65", "4-21"],
    ("서울아산", "Baseline"): ["k-66"], ("서울아산", "유방암"): ["k-68", "5-19"], ("서울아산", "대장암"): ["k-69", "5-20"], ("서울아산", "췌장암"): ["k-70", "5-21"],
    ("서울아산", "신장암"): ["k-71", "5-22"],
    ("세브란스", "Baseline"): ["k-72"], ("세브란스", "위암"): ["k-73", "6-5"], ("세브란스", "간암"): ["k-74"], ("세브란스", "췌장암"): ["k-75", "6-6"],
    ("세브란스", "신장암"): ["k-76", "6-4", "6-7"],
    ("아주대", "Baseline"): ["k-77"], ("아주대", "유방암"): ["k-78", "6-14"], ("아주대", "간암"): ["k-79", "6-11"], ("아주대", "폐암"): ["k-80", "6-15"],
    ("아주대", "전립선암"): ["k-81", "6-16"], ("울산대", "췌장암"): ["k-82", "7-12"], ("울산대", "전립선암"): ["7-11"],
    ("전북대", "Baseline"): ["k-83"], ("전북대", "유방암"): ["k-84"], ("전북대", "대장암"): ["k-85"], ("전북대", "폐암"): ["k-86"], ("전북대", "전립선암"): ["k-87"],
    ("한림대", "Baseline"): ["k-88"], ("한림대", "유방암"): ["k-89"], ("한림대", "대장암"): ["k-90"], ("한림대", "폐암"): ["k-91"], ("한림대", "전립선암"): ["k-92"],
    ("화순전남대", "Baseline"): ["k-93"], ("화순전남대", "위암"): ["k-94"], ("화순전남대", "유방암"): ["k-95"], ("화순전남대", "간암"): ["k-96"],
    ("화순전남대", "대장암"): ["k-97"], ("화순전남대", "췌장암"): ["k-98"], ("화순전남대", "전립선암"): ["k-99"],
}


def rule_kcure(art):
    t = f'{art["title"]} {art["abstract"]}'
    cancers = [c for c, ws in CANCER.items() if has(t, *ws)]
    out = set()
    public = has(t, "public library", "cancer public", "registry", "National Health Insurance", "Statistics Korea", "sample")
    clinical = has(t, "clinical library", "clinical data", "hospital", "electronic medical record")
    if public or not clinical:
        out |= {"CD030", "k-1"}
        for c in cancers:
            if has(t, "sample", "sampled"):
                out.add(KC_SAMPLE.get(c))
            if has(t, "stage", "staging"):
                out.add(KC_STAGE.get(c))
    if clinical:
        out.add("CD031")
        hosps = [h for h, ws in KCURE_HOSP.items() if has(art["affiliations"], *ws)]
        for h in hosps:
            for c in cancers + (["Baseline"] if has(t, "baseline") else []):
                out.update(KC_CLIN.get((h, c), []))
    return sorted(x for x in out if x)


RULES = {"knhanes": rule_knhanes, "knhanes_air": rule_knhanes_air, "nhis": rule_nhis, "kcure": rule_kcure}


# ------------------------------------------------------------------ 의정원 검색식 (DB rsch.search_query 작성 '의정원', 10/07 수집분)
def kd_queries(conn):
    """의정원 검색식 23종: 수집일(fetched_at)이 있는 행만. 예전 hdp-proto 가 넣은 내부 검색어(수집일 없음)는 제외"""
    # 12/4 — v0.3 테이블로 고침 (예전 rsch.pub_query → rsch.search_query 작성 주체 '의정원', 데이터셋은 배열 칸)
    rows = conn.execute("""SELECT q.srch_cnd_cn query_txt, min(q.srch_cnd_sn) qid, max(q.srch_nocs) hit, array_agg(DISTINCT x.ds) ds,
                                  array_agg(DISTINCT o.pvsn_cd ORDER BY o.pvsn_cd) offs
                           FROM hdp.rsch_srch_cnd q CROSS JOIN unnest(q.datst_sn_list) x(ds) JOIN hdp.mtdt_pvsn o ON o.datst_sn = x.ds
                           WHERE q.wrt_mnbd_cd = '의정원' AND q.src_cd = 'PUBMED' GROUP BY q.srch_cnd_cn ORDER BY 2""").fetchall()
    return [dict(code=f"KD{i:02d}", term=r["query_txt"], hit=r["hit"], ds=set(r["ds"]), offs=r["offs"]) for i, r in enumerate(rows, 1)]


def run_kd(kd):
    pm = PubMed()
    for k in kd:
        f = CACHE / f"kd_{k['code']}.json"
        if f.exists() and json.loads(f.read_text(encoding="utf-8")).get("term") == k["term"]:
            j = json.loads(f.read_text(encoding="utf-8"))
        else:
            n, ids, _ = pm.search(k["term"], window=False)
            j = {"term": k["term"], "count": n, "ids": ids}
            f.write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
            log(f"의정원 {k['code']}  {n:>6,}건 (10/07: {k['hit'] or 0:,}건)")
        k["count"], k["ids"] = j["count"], set(j["ids"])


# ------------------------------------------------------------------ 실행
def run_search(only=None):
    CACHE.mkdir(parents=True, exist_ok=True)
    pm = PubMed()
    hits, info = [], []
    for code, offs, term, rule, note in Q:
        if only and code not in only:
            continue
        f = CACHE / f"{ES}{code}.json"
        olds = [CACHE / f"{p}{code}.json" for p in ("es_", "es2_", "es3_", "es4_") if p != ES]   # 다른 버전에서 같은 검색식을 돌렸으면 재사용
        same = [x for x in olds if x.exists() and json.loads(x.read_text(encoding="utf-8")).get("term") == term]
        if f.exists() and json.loads(f.read_text(encoding="utf-8")).get("term") == term:
            j = json.loads(f.read_text(encoding="utf-8"))
        elif same:
            j = json.loads(same[0].read_text(encoding="utf-8"))
            f.write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
        else:
            n, ids, tr = pm.search(term)
            j = {"term": term, "count": n, "ids": ids, "translation": tr}
            f.write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
            log(f"{code:<14} {n:>6,}건{' (상한 ' + str(MAX_PER_QUERY) + '건만)' if n > MAX_PER_QUERY else ''}")
        info.append((code, j["count"], len(j["ids"])))
        hits += [(code, p) for p in j["ids"]]
    # 논문 정보 (12/4 변경) — 찾은 논문은 먼저 pmd(PubMed 원본)에 넣고, 정보는 pmd 에서 읽음
    #   예전: 여기서 PubMed 를 다시 받아 몇 칸만 뽑아 쓰고 원본은 버림 → pmd 에 없는 논문은 저자 · MeSH 가 비었음 (4,882건)
    #   지금: pmd 에 없는 PMID 만 번호로 받아 원본 보관 + pmd 적재 (pubmed_fetch.fill_ids) → articles.json 은 pmd 에서 만든 사본
    ids = sorted({p for _, p in hits})
    log(f"찾은 논문 {len(ids):,}건 — pmd 에 없는 것만 PubMed 에서 받아 pmd 에 넣음")
    PF.fill_ids(ids, "match")
    with psycopg.connect(config.portal_dsn()) as c:
        arts = PF.articles_from_pmd(c, ids)
    miss = len(ids) - len(arts)
    if miss:
        log(f"  ! pmd 에도 PubMed 에도 없는 PMID {miss:,}건 (삭제 · 병합된 번호) — 논문 정보 없이 건너뜀")
    art_f = CACHE / "articles.json"                  # 예전 버전(v1 · v2 …) 비교에도 쓰므로 합쳐서 저장
    allarts = json.loads(art_f.read_text(encoding="utf-8")) if art_f.exists() else {}
    allarts.update(arts)
    art_f.write_text(json.dumps(allarts, ensure_ascii=False), encoding="utf-8")
    return hits, arts, info


def ai_cache(conn, set_cd="v2c"):
    """AI 판정 캐시 (검색식코드|PMID → [판정, 근거, 모델]). 파일이 없으면 연구정보에 저장된 AI 판정으로 다시 만듦 (12/4)
    — 11/17 캐시 파일이 지워져 있었음. 판정 결과는 DB(rsch.dataset_document 판정 주체 'AI')에 그대로 있으므로 그걸로 복원"""
    f = CACHE / f"ai_judge_{set_cd}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    out = {}
    for r in conn.execute("""SELECT q.srch_cnd_cd query_cd, d.src_idntf_no source_key, dd.jgmt_cd verdict_cd, dd.bss_cn evidence_txt, dd.jgmt_mdl_nm judge_model_nm
                               FROM hdp.rsch_datst_ltrt dd JOIN hdp.rsch_ltrt d USING (ltrt_sn)
                               JOIN hdp.rsch_srch_cnd q ON q.srch_cnd_sn = dd.srch_cnd_sn
                              WHERE dd.jgmt_mnbd_cd = 'AI' AND q.srch_cnd_bndl_cd = %s AND d.src_cd = 'PUBMED'""", (set_cd,)):
        r = list(r.values()) if isinstance(r, dict) else list(r)
        out.setdefault(f"{r[0]}|{r[1]}", [r[2], r[3] or "", r[4] or ""])
    CACHE.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    log(f"AI 판정 캐시 없음 → 연구정보의 AI 판정 {len(out):,}건으로 복원 ({f.name})")
    return out


def load_kd_cache(kd):
    for k in kd:
        f = CACHE / f"kd_{k['code']}.json"
        j = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"count": None, "ids": []}
        k["count"], k["ids"] = j["count"], set(j["ids"])


def load_cache():
    hits, info = [], []
    for code, *_ in Q:
        f = CACHE / f"{ES}{code}.json"
        if f.exists():
            j = json.loads(f.read_text(encoding="utf-8"))
            info.append((code, j["count"], len(j["ids"])))
            hits += [(code, p) for p in j["ids"]]
    arts = json.loads((CACHE / "articles.json").read_text(encoding="utf-8"))
    return hits, arts, info


def assign(hits, arts):
    qmap = {code: (offs, rule) for code, offs, _, rule, _ in Q}
    ours = set()
    for code, pmid in hits:
        offs, rule = qmap[code]
        a = arts.get(pmid)
        if not a:
            continue
        for o in (RULES[rule](a) if rule else offs):
            ours.add((o, pmid, code))
    return ours


def write_csv(name, header, rows):
    with open(OUT / name, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def group_of(code, offering, kc_clin):
    if code.startswith("H_"):
        return "병원 단독 특화데이터"
    if code == "KCURE":
        return "K-CURE 임상 라이브러리" if offering in kc_clin else "K-CURE 공공"
    return {"NHIS": "건보 세부 DB", "DEMENTIA_NMC": "국립중앙의료원 치매관리", "NHIS_ILSAN": "일산병원 EMR",
            "BOBIG_CDM": "보빅 국립대병원 CDM"}.get(code, "공공·기관 데이터")


KC_CLIN_OFFS = {o for v in KC_CLIN.values() for o in v} | {"CD031"}


def compare(hits, arts, info, kd=None, conn=None, save=True, prev=None, rule_log=None):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    conn = conn or psycopg.connect(config.portal_dsn(), row_factory=dict_row)
    kd = kd if kd is not None else kd_queries(conn)
    kd_ds = set().union(*[k["ds"] for k in kd]) if kd else set()          # 의정원이 연결한 데이터셋 (69개)
    # 기간 맞춤: 의정원 검색식이 2025:2026 으로 한정된 데이터셋은 2025년 이후만 비교
    ds_from = defaultdict(lambda: YEAR_FROM)
    for k in kd:
        if "2025:2026[dp]" in k["term"]:
            for d in k["ds"]:
                ds_from[d] = max(ds_from[d], 2025)
    yr = lambda p: int(arts.get(p, {}).get("year") or 0) or YEAR_TO  # noqa: E731
    off2ds = {r["offering_cd"]: r["dataset_id"] for r in conn.execute("SELECT pvsn_cd offering_cd, datst_sn dataset_id FROM hdp.mtdt_pvsn")}
    ds_name = {r["dataset_id"]: r["nm"] for r in conn.execute(
        """SELECT d.datst_sn dataset_id, coalesce(s.title, d.datst_cd) || ' (' || coalesce(s.org_nm,'') || ')' nm FROM hdp.mtdt_datst d
           LEFT JOIN LATERAL (SELECT ttl title, inst_nm org_nm FROM hdp.srch_doc x WHERE x.datst_sn=d.datst_sn ORDER BY pvsn_sn LIMIT 1) s ON TRUE""")}
    ds_cds = defaultdict(list)
    for cd, d in off2ds.items():
        ds_cds[d].append(cd)
    # 의정원 판정 (같은 기간만)
    key = conn.execute("""SELECT dp.datst_sn dataset_id, p.src_idntf_no pmid, dp.jgmt_cd verdict_cd, p.ttl title, (p.pblcn_yr)::int pub_yr FROM hdp.rsch_datst_ltrt dp
                          JOIN hdp.rsch_ltrt p USING (ltrt_sn) WHERE p.src_cd='PUBMED' AND dp.jgmt_mnbd_cd = '의정원'""").fetchall()
    theirs = {(r["dataset_id"], r["pmid"]) for r in key if r["verdict_cd"] == "확인" and (r["pub_yr"] or 0) >= ds_from[r["dataset_id"]]}
    verdict = {(r["dataset_id"], r["pmid"]): r["verdict_cd"] for r in key}
    their_title = {r["pmid"]: (r["title"], r["pub_yr"]) for r in key}
    ours_raw = assign(hits, arts)
    if save:
        write_csv("ours.csv", ["offering_cd", "pmid", "query_cd"], sorted(ours_raw))
    ours_all = {(off2ds[o], p) for o, p, _ in ours_raw if o in off2ds}
    # 비교는 의정원이 연결한 69개 데이터셋 안에서, 기간을 맞춰서
    ours = {(d, p) for d, p in ours_all if d in kd_ds and yr(p) >= ds_from[d]}
    q_of = defaultdict(set)
    for o, p, c in ours_raw:
        if o in off2ds:
            q_of[(off2ds[o], p)].add(c)
    T_p, O_p = {p for _, p in theirs}, {p for _, p in ours}
    both_pairs = theirs & ours
    wb = Workbook()
    hd = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="1F3864")

    def sheet(title, header, rows, widths=None):
        ws = wb.create_sheet(title) if wb.active.title != "Sheet" else wb.active
        ws.title = title
        ws.append(header)
        for c in ws[1]:
            c.font, c.fill = hd, fill
        for r in rows:
            ws.append(list(r))
        for i, w in enumerate(widths or [], 1):
            ws.column_dimensions[chr(64 + i)].width = w
        ws.freeze_panes = "A2"

    s = [("비교 범위", f"의정원이 연결한 데이터셋 {len(kd_ds)}개 (나머지 영역은 '보류영역' 시트)"),
         ("기간", f"{YEAR_FROM}~{YEAR_TO} 발행. 단 의정원이 2025:2026 으로 한정한 데이터셋 {sum(1 for d in kd_ds if ds_from[d] == 2025)}개는 2025~ 만"),
         ("의정원 판정 '확인' 논문 (기간 내)", len(T_p)), ("우리가 찾아 데이터셋에 배정한 논문", len(O_p)),
         ("둘 다 (논문 기준)", len(T_p & O_p)), ("의정원 논문 중 우리가 찾은 비율 (재현율)", f"{len(T_p & O_p) / max(len(T_p), 1):.1%}"),
         ("우리만 찾은 논문", len(O_p - T_p)),
         ("— 그중 의정원이 '제외'·'보류'로 판정한 논문", len({p for d, p in ours if verdict.get((d, p)) in ("제외", "보류")} - T_p)),
         ("— 그중 의정원 목록에 아예 없는 논문", len(O_p - set(their_title))),
         ("의정원 '확인' (데이터셋 × 논문 쌍)", len(theirs)), ("우리 배정 (데이터셋 × 논문 쌍)", len(ours)),
         ("둘 다 (쌍 기준)", len(both_pairs)), ("쌍 기준 재현율", f"{len(both_pairs) / max(len(theirs), 1):.1%}"),
         ("우리 쌍 중 의정원 '확인'과 일치 (정밀도 근사)", f"{len(both_pairs) / max(len(ours), 1):.1%}")]
    if not save:
        return s
    sheet("요약", ["항목", "값"], s, [48, 30])
    if prev:
        labels = list(prev)
        pvs = [dict(prev[x]) for x in labels]
        sheet("이전대비", ["항목"] + labels + [f"{TAG.strip('_') or 'v1'} (이번)"], [(k, *[pv.get(k, "") for pv in pvs], v) for k, v in s],
              [48] + [24] * (len(labels) + 1))
    if rule_log:
        sheet("규칙판정", ["검색식", "구분", "이름·약어", "PubMed 건수(5년)", "비율", "판정"],
              [(r["code"], r["kind"], r["term"], r["total"], "" if r.get("foreign") is None else f"{r['foreign']:.0%}"
                + (" (정식명·한국 동반)" if r["kind"] == "약어" else " (외국)"), r["decision"]) for r in rule_log], [16, 10, 52, 14, 22, 50])
    # 검색식별
    qrows = []
    for code, offs, term, rule, note in Q:
        n_hit = next((x for x in info if x[0] == code), (code, 0, 0))
        ds_set = {off2ds[o] for o in offs if o in off2ds}
        th = {(d, p) for d, p in theirs if d in ds_set}
        ou = {(d, p) for d, p in ours_all if d in ds_set and code in q_of[(d, p)] and (d not in kd_ds or (d, p) in ours)}
        tp, op = {p for _, p in th}, {p for _, p in ou}
        qrows.append((code, note, ", ".join(offs[:6]) + (" …" if len(offs) > 6 else ""), n_hit[1], len(op), len(tp), len(tp & op),
                      f"{len(tp & op) / len(tp):.0%}" if tp else "-", term))
    sheet("검색식별", ["검색식", "메모", "대상 제공", "PubMed 건수", "우리 논문", "의정원 논문", "겹침", "재현율", "검색식"],
          qrows, [16, 26, 30, 11, 10, 11, 8, 8, 120])
    # 데이터셋별
    drows = []
    for d in sorted({d for d, _ in theirs} | {d for d, _ in ours}):
        th = {p for dd, p in theirs if dd == d}
        ou = {p for dd, p in ours if dd == d}
        drows.append((", ".join(sorted(ds_cds[d])), ds_name.get(d, d), len(ou), len(th), len(th & ou),
                      f"{len(th & ou) / len(th):.0%}" if th else "-"))
    drows.sort(key=lambda r: -r[3])
    sheet("데이터셋별", ["제공 코드", "데이터셋", "우리", "의정원", "겹침", "재현율"], drows, [26, 60, 8, 8, 8, 8])
    # 놓친 논문 / 우리만
    miss = sorted(((", ".join(sorted(ds_cds[d])), ds_name.get(d, d), p, their_title[p][1], their_title[p][0],
                    "검색은 됐지만 다른 데이터셋으로 배정" if p in O_p else "검색 안 됨") for d, p in theirs - ours), key=lambda r: r[1])
    sheet("의정원만(놓침)", ["제공 코드", "데이터셋", "PMID", "연도", "제목", "원인"], miss, [24, 50, 11, 6, 100, 30])
    extra = sorted(((", ".join(sorted(ds_cds[d])), ds_name.get(d, d), p, arts.get(p, {}).get("year", ""), arts.get(p, {}).get("title", ""),
                     verdict.get((d, p), "의정원 목록 없음"), ", ".join(sorted(q_of[(d, p)]))) for d, p in ours - theirs), key=lambda r: r[1])
    sheet("우리만", ["제공 코드", "데이터셋", "PMID", "연도", "제목", "의정원 판정", "검색식"], extra, [24, 50, 11, 6, 100, 16, 16])
    # 의정원 검색식 재실행: 10/07 건수와 오늘 건수, 의정원 '확인' 논문을 다시 찾는지
    all_conf = defaultdict(set)
    for r in key:
        if r["verdict_cd"] == "확인":
            all_conf[r["dataset_id"]].add(r["pmid"])
    krows = []
    for k in kd:
        conf = set().union(*[all_conf[d] for d in k["ds"]]) if k["ds"] else set()
        got = conf & k["ids"]
        mine = {p for d, p in ours_all if d in k["ds"]}
        krows.append((k["code"], ", ".join(k["offs"][:6]) + (" …" if len(k["offs"]) > 6 else ""), k["hit"], k["count"],
                      len(conf), len(got), f"{len(got) / len(conf):.0%}" if conf else "-", len(conf & mine), k["term"]))
    sheet("의정원검색식_재실행", ["코드", "대상 제공", "10/07 건수", "오늘 건수", "의정원 확인 논문(전 기간)", "오늘 검색에도 나옴", "재현",
                           "우리 검색식도 찾음(2022~)", "의정원 검색식"], krows, [8, 30, 10, 10, 14, 14, 8, 16, 120])
    # 보류 영역 (의정원이 연결하지 않은 데이터셋): 묶음별 건수
    rest = [(o, p, c) for o, p, c in ours_raw if o in off2ds and off2ds[o] not in kd_ds]
    rest_off = sorted(o for o, d in off2ds.items() if d not in kd_ds and not o.startswith("AGENT"))
    g_off, g_pair, g_pub = defaultdict(set), defaultdict(set), defaultdict(set)
    for o, p, c in rest:
        g = group_of(c, o, KC_CLIN_OFFS)
        g_off[g].add(o)
        g_pair[g].add((o, p))
        g_pub[g].add(p)
    target = defaultdict(set)
    for code, offs, _, rule, _ in Q:
        for o in offs + (sorted(KC_CLIN_OFFS) if rule == "kcure" else []):
            if o in off2ds and off2ds[o] not in kd_ds:
                target[group_of(code, o, KC_CLIN_OFFS)].add(o)
    covered = set().union(*target.values()) if target else set()
    brows = [(g, len(target[g]), len(g_off[g]), len(g_pub[g]), len(g_pair[g]),
              f"{len(g_pair[g]) / len(g_off[g]):.1f}" if g_off[g] else "-") for g in sorted(target, key=lambda x: -len(target[x]))]
    brows.append(("검색식 없음", len([o for o in rest_off if o not in covered]), 0, 0, 0, "-"))
    sheet("보류영역", ["묶음", "대상 제공 수", "논문이 붙은 제공 수", "찾은 논문 수", "제공 × 논문 쌍", "제공당 논문"], brows, [26, 12, 18, 12, 14, 12])
    # 표본 검토: 묶음별 무작위 10편 (판정은 사람이 기입)
    rnd = random.Random(20261117)
    srows = []
    for g in [r[0] for r in brows if r[0] in g_pair]:
        pairs = sorted(g_pair[g])
        for o, p in rnd.sample(pairs, min(10, len(pairs))):
            a = arts.get(p, {})
            srows.append((g, o, ds_name.get(off2ds[o], ""), p, f"https://pubmed.ncbi.nlm.nih.gov/{p}/", a.get("year", ""), a.get("title", ""),
                          (a.get("affiliations") or "")[:300], "", ""))
    sheet("표본검토", ["묶음", "제공 코드", "데이터셋", "PMID", "PubMed", "연도", "제목", "저자 소속(앞부분)", "판정(확인/제외/보류)", "근거"],
          srows, [22, 10, 40, 11, 36, 6, 90, 60, 18, 40])
    f = OUT / f"비교보고서{TAG}_{date.today():%y%m%d}.xlsx"
    wb.save(f)
    for k, v in s:
        log(f"  {k}: {v}" + "".join(f"   ({lb}: {dict(pv).get(k)})" for lb, pv in (prev or {}).items() if k in dict(pv)))
    log(f"보고서: {f}")


def build_v2(prox=False, strict=False):
    """규칙 ①~③ 으로 공공 데이터 검색식 생성 + 소속 기반(병원 단독·일산병원·보빅)은 v1 그대로"""
    from batch.papers.pubmed_query_rules import S, build
    f = CACHE / "count.json"
    cache = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    pm = PubMed()
    k = f"{YEAR_FROM}-{YEAR_TO}"
    n_new = [0]

    def count(term):
        key = f"{k}|{term}"
        if key not in cache:
            cache[key] = list(pm.count(term))
            n_new[0] += 1
            if n_new[0] % 50 == 0:
                f.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
                log(f"  규칙 판정용 건수 조회 {n_new[0]}회")
        return tuple(cache[key])

    log("규칙 ①~③ 판정 (PubMed 건수 조회) …")
    q2, rule_log = build(count, prox=prox, prox_strict=strict)
    f.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    done = {c for c, *_ in q2}
    keep = [x for x in _v1.Q if x[0] not in done]          # H_* · NHIS_ILSAN · BOBIG_CDM
    log(f"  건수 조회 {n_new[0]}회 · 규칙 생성 검색식 {len(q2)}개 + v1 유지 {len(keep)}개")
    return q2 + keep, rule_log


def main():
    global Q, OUT, ES, TAG
    ap = argparse.ArgumentParser()
    ap.add_argument("--compare", action="store_true", help="이미 받은 결과로 비교만")
    ap.add_argument("--only", default="", help="검색식 코드 (쉼표)")
    ap.add_argument("--set", default="v1", choices=["v1", "v2", "v2b", "v2c"], help="v1: 사람이 쓴 검색식 / v2: 일반 규칙 ①~③ / v2b: + ①-b 근접 검색 / v2c: 근접은 고유할 때만")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    only = {x.strip() for x in a.only.split(",") if x.strip()} or None
    conn = psycopg.connect(config.portal_dsn(), row_factory=dict_row)
    kd = kd_queries(conn)
    CACHE.mkdir(parents=True, exist_ok=True)
    prev = rule_log = None
    if a.set in ("v2", "v2b", "v2c"):
        # 이전 결과(이미 받은 것)로 비교 기준값 계산
        prev = {}
        load_kd_cache(kd)
        try:
            h1, a1, i1 = load_cache()
            prev["v1 (사람이 쓴 검색식)"] = compare(h1, a1, i1, kd, conn, save=False)
            earlier = [("v2", "es2_", "v2 (규칙 ①~③)", False, False), ("v2b", "es3_", "v2b (+①-b 근접)", True, False)]
            for st, es, label, px, strict in earlier[:["v2", "v2b", "v2c"].index(a.set)]:
                if any(CACHE.glob(f"{es}*.json")):
                    Q, _ = build_v2(prox=px, strict=strict)
                    ES = es
                    hh, aa, ii = load_cache()
                    prev[label] = compare(hh, aa, ii, kd, conn, save=False)
        except FileNotFoundError:
            pass
        Q, rule_log = build_v2(prox=a.set in ("v2b", "v2c"), strict=a.set == "v2c")
        ES, TAG = {"v2": ("es2_", "_v2"), "v2b": ("es3_", "_v2b"), "v2c": ("es4_", "_v2c")}[a.set]
        OUT = OUT / a.set
        OUT.mkdir(parents=True, exist_ok=True)
    if a.compare:
        hits, arts, info = load_cache()
        load_kd_cache(kd)
    else:
        log(f"우리 검색식 {len(Q)}개 + 의정원 검색식 {len(kd)}종 · 기간 {YEAR_FROM}~{YEAR_TO} · {'API 키 있음' if KEY else 'API 키 없음(초당 3회)'}")
        hits, arts, info = run_search(only)
        run_kd(kd)
    write_csv("queries.csv", ["query_cd", "offerings", "query", "rule", "note"], [(c, ";".join(o), t, r, n) for c, o, t, r, n in Q])
    write_csv("hits.csv", ["query_cd", "pmid"], hits)
    write_csv("articles.csv", ["pmid", "year", "journal", "doi", "title", "affiliations"],
              [(a["pmid"], a["year"], a["journal"], a["doi"], a["title"], a["affiliations"]) for a in arts.values()])
    compare(hits, arts, info, kd, conn, prev=prev, rule_log=rule_log)
    return 0


if __name__ == "__main__":
    sys.exit(main())

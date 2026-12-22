"""PubMed 초기 적재 실측 - 실제 범위·실제 방식으로 받아서 원본 보관 + DB 적재 + 결과 요약
범위: 국내 소속(북한 제외) + 사람 대상(humans) + 최근 10년(발행일)  ※ --from 으로 시작 연도 변경

실행 (hdp-proto 폴더에서, 순서대로):
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_fetch count                  1) 건수·예상 시간만 확인 (수 분)
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_fetch fetch --sample         2) 최근 1개월만 받아 보기
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_fetch fetch                  3) 전체 받기 (중단 후 다시 실행하면 이어 받음)
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_fetch load                   4) 받은 원본 XML → DB (pmd 스키마)
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_fetch report                 5) 결과 요약 (복사해서 붙여 주세요)
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_fetch fill [--dry]            연구정보에는 있는데 pmd 에 없는 논문을 번호로 받아 채움 (12/4)

방식
 - 공식 API(E-utilities)만 사용. API 키는 .env 의 NCBI_API_KEY (화면에 출력하지 않음)
 - esearch 는 한 번에 1만 건까지만 목록을 주므로, 'PubMed 등록일(edat)' 기준 월 단위로 나눠 받음
   (등록일은 모든 논문에 하나씩 있어 빠짐·중복 없이 나뉨. 분기 갱신도 같은 기준을 씀)
   한 달이 9,000건을 넘으면 자동으로 더 잘게 나눔
 - efetch 는 PMID 200개씩 XML 로 받음 → data/papers_raw/pubmed_raw/ 에 .xml.gz 원본 그대로 보관
 - DB 는 기존 프로토타입 테이블(tb_kb_document)을 건드리지 않고, 포털 DB 안 별도 스키마 'pmd' 에 넣음
"""
import argparse
import calendar
import datetime as dt
import gzip
import json
import os
import re
import sys
import time
import defusedxml.ElementTree as ET  # 외부 XML 안전하게 읽기 (시큐어코딩 12/22)
from pathlib import Path

from backend.core import config  # noqa: F401  (.env 로드)
from batch.papers import pubmed_client as C

ES = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
EF = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
HAS_KEY = bool(os.getenv("NCBI_API_KEY"))
WAIT = 0.11 if HAS_KEY else 0.35          # 키 있으면 초당 10회, 없으면 3회 이하
BATCH = 200
SPLIT_AT = 9000
KR = 'Korea[ad] NOT "Democratic People\'s Republic of Korea"[ad]'
RAW = config.ROOT / "data" / "papers_raw" / "pubmed_raw"
SCHEMA = "pmd"


def base_term(y0):
    return f"({KR}) AND humans[mh] AND {y0}:{dt.date.today().year}[dp]"


def window_term(y0, d0, d1):
    return f"{base_term(y0)} AND {d0:%Y/%m/%d}:{d1:%Y/%m/%d}[edat]"


# ------------------------------------------------------------------ HTTP (재시도 포함)
def _call(c, method, url, **kw):
    for i in range(6):
        try:
            r = c.post(url, **kw) if method == "post" else c.get(url, **kw)
            if r.status_code in (429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {r.status_code}")
            r.raise_for_status()
            time.sleep(WAIT)
            return r
        except Exception as e:  # noqa: BLE001
            if i == 5:
                raise
            w = 2 ** i
            print(f"    ! {e} → {w}초 후 재시도 ({i + 1}/5)")
            time.sleep(w)


def esearch(c, term, retmax=0):
    r = _call(c, "get", ES, params={"db": "pubmed", "term": term, "retmax": retmax, "retmode": "json",
                                    **C._ncbi_params()})
    res = r.json()["esearchresult"]
    return int(res.get("count") or 0), res.get("idlist", [])


# ------------------------------------------------------------------ 기간 나누기
def months(y0):
    """등록일(edat) 기준 월 목록. 발행일보다 먼저 등록되는 논문(전자 선출판)이 있어 1년 앞부터 시작"""
    today = dt.date.today()
    yield dt.date(1900, 1, 1), dt.date(y0 - 2, 12, 31)    # 그보다 이전 등록분 (재등록·정정 등 예외) 한 구간으로
    y, m = y0 - 1, 1
    while (y, m) <= (today.year, today.month):
        last = calendar.monthrange(y, m)[1]
        yield dt.date(y, m, 1), min(dt.date(y, m, last), today)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def split_windows(c, y0, d0, d1):
    """한 구간이 SPLIT_AT 건을 넘으면 반으로 나눔 → [(d0, d1, 건수)]"""
    n, _ = esearch(c, window_term(y0, d0, d1))
    if n <= SPLIT_AT or d0 == d1:
        return [(d0, d1, n)]
    mid = d0 + (d1 - d0) // 2
    return split_windows(c, y0, d0, mid) + split_windows(c, y0, mid + dt.timedelta(days=1), d1)


def plan(c, y0, sample=False):
    ms = list(months(y0))
    if sample:
        today = dt.date.today()
        first = (today.replace(day=1) - dt.timedelta(days=1)).replace(day=1)   # 지난달
        ms = [(first, today.replace(day=1) - dt.timedelta(days=1))]
    out = []
    for k, (d0, d1) in enumerate(ms, 1):
        out += split_windows(c, y0, d0, d1)
        print(f"\r  구간 조회 중 {k}/{len(ms)}", end="", flush=True)
    print("\r" + " " * 30 + "\r", end="")
    if not sample:      # 오늘 이후 날짜로 찍힌 등록분(시차 등) 대비 마지막 구간
        t0, t1 = dt.date.today() + dt.timedelta(days=1), dt.date(dt.date.today().year + 1, 12, 31)
        out.append((t0, t1, esearch(c, window_term(y0, t0, t1))[0]))
    return out


# ------------------------------------------------------------------ 1) count
def cmd_count(a):
    t0 = time.time()
    with C._client() as c:
        total, _ = esearch(c, base_term(a.y0))
        print(f"PubMed 초기 적재 범위 실측 · API 키 {'있음' if HAS_KEY else '없음'}")
        print(f"  검색식: {base_term(a.y0)}")
        print(f"  전체 건수: {total:,}건\n")
        print("■ 등록일(edat) 월별 나눔")
        ws = plan(c, a.y0)
    s = sum(n for *_, n in ws)
    by_year = {}
    for d0, _, n in ws:
        by_year[d0.year] = by_year.get(d0.year, 0) + n
    for y, n in sorted(by_year.items()):
        lab = f"~{a.y0 - 2}" if y == 1900 else str(y)
        print(f"  {lab:<6} {n:>8,}건")
    ws_tail = [w for w in ws if w[0] > dt.date.today()]
    if ws_tail and ws_tail[0][2]:
        print(f"  (오늘 이후 등록일 {ws_tail[0][2]:,}건 포함)")
    mx = max(ws, key=lambda w: w[2])
    print(f"\n  나눈 구간 {len(ws)}개 · 구간 합계 {s:,}건 (전체 {total:,}건과 {'일치' if s == total else f'차이 {total - s:+,}'})")
    print(f"  가장 큰 구간 {mx[0]}~{mx[1]} {mx[2]:,}건 (1만 건 제한 이내: {'예' if mx[2] < 10000 else '아니오'})")
    calls = -(-s // BATCH)
    print(f"\n■ 예상: efetch {calls:,}회 (200건씩) · 1회 1.8초 가정 시 약 {calls * 1.8 / 3600:.1f}시간"
          f" · 원본 XML 압축 약 {s * 4.5 / 1024:,.0f}MB 추정")
    print(f"  (count 소요 {time.time() - t0:.0f}초)")


# ------------------------------------------------------------------ 2~3) fetch
def cmd_fetch(a):
    RAW.mkdir(parents=True, exist_ok=True)
    t_all = time.time()
    with C._client() as c:
        ws = plan(c, a.y0, a.sample)
        total = sum(n for *_, n in ws)
        print(f"받을 구간 {len(ws)}개 · {total:,}건 · 저장 위치 {RAW}")
        got_all, calls_all, sec_fetch = 0, 0, 0.0
        for k, (d0, d1, n) in enumerate(ws, 1):
            wdir = RAW / f"edat_{d0:%Y%m%d}_{d1:%Y%m%d}"
            man = wdir / "manifest.json"
            if man.exists() and json.loads(man.read_text(encoding="utf-8")).get("done"):
                continue
            if n == 0:
                continue
            wdir.mkdir(exist_ok=True)
            tw = time.time()
            idf = wdir / "ids.json"          # 이어 받을 때 같은 PMID 묶음을 쓰도록 목록을 고정
            if idf.exists():
                ids = json.loads(idf.read_text(encoding="utf-8"))
                cnt = len(ids)
            else:
                cnt, ids = esearch(c, window_term(a.y0, d0, d1), retmax=9999)
                idf.write_text(json.dumps(ids), encoding="utf-8")
            got, calls, missing = 0, 0, 0
            for b, i in enumerate(range(0, len(ids), BATCH), 1):
                f = wdir / f"batch_{b:04d}.xml.gz"
                part = ids[i:i + BATCH]
                if f.exists():
                    got += len(part)
                    continue
                tb = time.time()
                r = _call(c, "post", EF, data={"db": "pubmed", "id": ",".join(part), "retmode": "xml",
                                               **C._ncbi_params()})
                sec_fetch += time.time() - tb
                calls += 1
                body = r.content
                n_art = body.count(b"<PubmedArticle>") + body.count(b"<PubmedBookArticle>")
                missing += len(part) - n_art
                tmp = f.with_suffix(".tmp")
                with gzip.open(tmp, "wb") as g:
                    g.write(body)
                tmp.replace(f)
                got += n_art
            man.write_text(json.dumps({"from": str(d0), "to": str(d1), "count": cnt, "ids": len(ids),
                                       "fetched": got, "missing": missing, "calls": calls,
                                       "seconds": round(time.time() - tw, 1), "done": True,
                                       "at": dt.datetime.now().isoformat(timespec="seconds")},
                                      ensure_ascii=False), encoding="utf-8")
            got_all += got
            calls_all += calls
            el = time.time() - t_all
            print(f"  [{k}/{len(ws)}] {d0}~{d1} {cnt:,}건 → {got:,}건 받음"
                  + (f" (응답 누락 {missing})" if missing else "")
                  + f" · {time.time() - tw:.0f}초 · 누적 {got_all:,}건 {el / 60:.1f}분")
    if calls_all:
        print(f"\n완료: {got_all:,}건 · efetch {calls_all:,}회 · 1회 평균 {sec_fetch / calls_all:.2f}초 · "
              f"총 {(time.time() - t_all) / 60:.1f}분")
    else:
        print("\n새로 받을 구간이 없습니다 (이미 받은 구간은 건너뜀).")


# ------------------------------------------------------------------ 파싱
def _t(el):
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip() if el is not None else None


def _date(el):
    if el is None:
        return None
    y = el.findtext("Year")
    if not y:
        md = el.findtext("MedlineDate") or ""
        m = re.search(r"\d{4}", md)
        return m.group(0) if m else None
    mo = el.findtext("Month") or ""
    mo = C.MONTH.get(mo[:3], mo) if not mo.isdigit() else mo
    d = el.findtext("Day")
    return "-".join(x.zfill(2) if i else x for i, x in enumerate([y, mo, d]) if x)


KR_RE = re.compile(r"Korea", re.I)
DPRK_RE = re.compile(r"Democratic People|DPRK|Pyongyang", re.I)


def _orcid(el):
    for i in el.findall("Identifier"):
        if (i.get("Source") or "").upper() == "ORCID" and i.text:
            m = re.search(r"\d{4}-\d{4}-\d{4}-\d{3}[\dX]", i.text)
            return m.group(0) if m else i.text.strip()
    return None


def _person(pmid, s, el, role):
    affs = [_t(x) for x in el.findall("AffiliationInfo/Affiliation")]
    kr = any(KR_RE.search(x or "") and not DPRK_RE.search(x or "") for x in affs)
    return {"pmid": pmid, "seq": s, "role": role, "last_name": el.findtext("LastName"),
            "fore_name": el.findtext("ForeName"), "initials": el.findtext("Initials"),
            "collective": el.findtext("CollectiveName"), "affiliations": affs, "is_kr": kr,
            "orcid": _orcid(el), "equal_contrib": el.get("EqualContrib") == "Y"}


def parse(art, raw_file):
    """PubmedArticle 1건 → {테이블: [행(dict)]}"""
    mc = art.find("MedlineCitation")
    pmid = mc.findtext("PMID")
    a = mc.find("Article")
    j = a.find("Journal")
    ji = j.find("JournalIssue") if j is not None else None
    mj = mc.find("MedlineJournalInfo")
    pdata = art.find("PubmedData")
    abst = []
    for t in a.findall("Abstract/AbstractText"):
        lab = t.get("Label")
        abst.append(f"{lab}: {_t(t)}" if lab else _t(t))
    ids = {e.get("IdType"): e.text for e in art.findall("PubmedData/ArticleIdList/ArticleId")}
    hist = {e.get("PubStatus"): _date(e) for e in art.findall("PubmedData/History/PubMedPubDate")}
    out = {t: [] for t in CHILD}

    # 저자 + 연구단(Investigator): 같은 표, 역할로 구분 (저자가 앞 번호)
    s = 0
    for au in a.findall("AuthorList/Author"):
        s += 1
        out["pmd_author"].append(_person(pmid, s, au, "저자"))
    for iv in mc.findall("InvestigatorList/Investigator"):
        s += 1
        out["pmd_author"].append(_person(pmid, s, iv, "연구단"))

    # MeSH + 보충 주제어: 같은 표, 구분 칸으로 나눔
    s = 0
    for h in mc.findall("MeshHeadingList/MeshHeading"):
        s += 1
        dn, qs = h.find("DescriptorName"), h.findall("QualifierName")
        out["pmd_mesh"].append({"pmid": pmid, "seq": s, "mesh_type": "주제어", "descriptor": dn.text,
                               "descriptor_ui": dn.get("UI"),
                               "major": dn.get("MajorTopicYN") == "Y" or any(q.get("MajorTopicYN") == "Y" for q in qs),
                               "qualifiers": [q.text for q in qs]})
    for sm in mc.findall("SupplMeshList/SupplMeshName"):
        s += 1
        out["pmd_mesh"].append({"pmid": pmid, "seq": s, "mesh_type": f"보충({sm.get('Type') or ''})",
                               "descriptor": sm.text, "descriptor_ui": sm.get("UI"), "major": False,
                               "qualifiers": []})

    out["pmd_keyword"] = [{"pmid": pmid, "seq": s, "keyword": _t(k), "major": k.get("MajorTopicYN") == "Y"}
                         for s, k in enumerate(mc.findall("KeywordList/Keyword"), 1) if _t(k)]
    out["pmd_grant"] = [{"pmid": pmid, "seq": s, "grant_id": g.findtext("GrantID"), "agency": g.findtext("Agency"),
                        "country": g.findtext("Country")} for s, g in enumerate(a.findall("GrantList/Grant"), 1)]
    out["pmd_chemical"] = [{"pmid": pmid, "seq": s, "substance": ch.findtext("NameOfSubstance"),
                           "substance_ui": (ch.find("NameOfSubstance").get("UI") if ch.find("NameOfSubstance") is not None else None),
                           "registry_number": ch.findtext("RegistryNumber")}
                          for s, ch in enumerate(mc.findall("ChemicalList/Chemical"), 1)]
    s = 0
    for d in a.findall("DataBankList/DataBank"):
        for acc in d.findall("AccessionNumberList/AccessionNumber") or [None]:
            s += 1
            out["pmd_databank"].append({"pmid": pmid, "seq": s, "bank_name": d.findtext("DataBankName"),
                                       "accession": acc.text if acc is not None else None})
    out["pmd_correction"] = [{"pmid": pmid, "seq": s, "ref_type": cc.get("RefType"), "ref_source": cc.findtext("RefSource"),
                             "ref_pmid": cc.findtext("PMID")}
                            for s, cc in enumerate(mc.findall("CommentsCorrectionsList/CommentsCorrections"), 1)]
    out["pmd_other_abstract"] = [{"pmid": pmid, "seq": s, "abs_type": oa.get("Type"), "language": oa.get("Language"),
                                 "abstract": "\n".join(_t(x) for x in oa.findall("AbstractText") if _t(x)) or None,
                                 "copyright": oa.findtext("CopyrightInformation")}
                                for s, oa in enumerate(mc.findall("OtherAbstract"), 1)]
    s = 0
    if pdata is not None:
        for r in pdata.iter("Reference"):
            s += 1
            rid = {e.get("IdType"): e.text for e in r.findall("ArticleIdList/ArticleId")}
            out["pmd_reference"].append({"pmid": pmid, "seq": s, "citation": _t(r.find("Citation")),
                                        "ref_pmid": rid.get("pubmed"), "ref_doi": rid.get("doi"),
                                        "ref_pmcid": rid.get("pmc")})

    pub_date = _date(ji.find("PubDate")) if ji is not None else None
    issn = j.find("ISSN") if j is not None else None
    pub_types = [x.text for x in a.findall("PublicationTypeList/PublicationType") if x.text]
    retracted = "Retracted Publication" in pub_types or any(c["ref_type"] == "RetractionIn" for c in out["pmd_correction"])
    out["pmd_article"] = [{
        "pmid": pmid, "title": _t(a.find("ArticleTitle")), "abstract": "\n".join(x for x in abst if x) or None,
        "journal": j.findtext("Title") if j is not None else None,
        "journal_iso": j.findtext("ISOAbbreviation") if j is not None else None,
        "issn": issn.text if issn is not None else None, "issn_type": issn.get("IssnType") if issn is not None else None,
        "issn_linking": mj.findtext("ISSNLinking") if mj is not None else None,
        "nlm_id": mj.findtext("NlmUniqueID") if mj is not None else None,
        "medline_ta": mj.findtext("MedlineTA") if mj is not None else None,
        "journal_country": mj.findtext("Country") if mj is not None else None,
        "volume": ji.findtext("Volume") if ji is not None else None, "issue": ji.findtext("Issue") if ji is not None else None,
        "pages": a.findtext("Pagination/MedlinePgn"), "start_page": a.findtext("Pagination/StartPage"),
        "end_page": a.findtext("Pagination/EndPage"),
        "elocation": [f"{e.get('EIdType')}:{e.text}" for e in a.findall("ELocationID") if e.text],
        "pub_date": pub_date, "pub_year": int(pub_date[:4]) if pub_date and pub_date[:4].isdigit() else None,
        "article_date": _date(a.find("ArticleDate")), "languages": [x.text for x in a.findall("Language") if x.text],
        "pub_types": pub_types, "pub_status": art.findtext("PubmedData/PublicationStatus"),
        "doi": ids.get("doi"), "pmcid": ids.get("pmc"), "pii": ids.get("pii"),
        "entrez_date": hist.get("entrez"), "medline_date": hist.get("medline"),
        "date_completed": _date(mc.find("DateCompleted")), "date_revised": _date(mc.find("DateRevised")),
        "citation_subsets": [x.text for x in mc.findall("CitationSubset") if x.text],
        "copyright": a.findtext("Abstract/CopyrightInformation"), "coi": _t(mc.find("CoiStatement")),
        "retracted": retracted, "has_kr_author": any(p["is_kr"] for p in out["pmd_author"] if p["role"] == "저자"),
        "raw_file": raw_file}]
    return out


# 테이블 정의: 컬럼명 → 타입  (기존 표에는 없는 칸만 ALTER 로 추가되므로 이미 넣은 데이터도 유지됨)
TABLES = {
    "pmd_article": {
        "pmid": "VARCHAR(12) PRIMARY KEY", "title": "TEXT", "abstract": "TEXT", "journal": "TEXT", "journal_iso": "TEXT",
        "issn": "TEXT", "issn_type": "TEXT", "issn_linking": "TEXT", "nlm_id": "TEXT", "medline_ta": "TEXT",
        "journal_country": "TEXT", "volume": "TEXT", "issue": "TEXT", "pages": "TEXT", "start_page": "TEXT",
        "end_page": "TEXT", "elocation": "TEXT[]", "pub_date": "TEXT", "pub_year": "INT", "article_date": "TEXT",
        "languages": "TEXT[]", "pub_types": "TEXT[]", "pub_status": "TEXT", "doi": "TEXT", "pmcid": "TEXT", "pii": "TEXT",
        "entrez_date": "TEXT", "medline_date": "TEXT", "date_completed": "TEXT", "date_revised": "TEXT",
        "citation_subsets": "TEXT[]", "copyright": "TEXT", "coi": "TEXT", "retracted": "BOOLEAN",
        "has_kr_author": "BOOLEAN", "raw_file": "TEXT", "loaded_at": "TIMESTAMPTZ DEFAULT now()"},
    "pmd_author": {"pmid": "VARCHAR(12)", "seq": "INT", "role": "TEXT", "last_name": "TEXT", "fore_name": "TEXT",
                  "initials": "TEXT", "collective": "TEXT", "affiliations": "TEXT[]", "is_kr": "BOOLEAN",
                  "orcid": "TEXT", "equal_contrib": "BOOLEAN"},
    "pmd_mesh": {"pmid": "VARCHAR(12)", "seq": "INT", "mesh_type": "TEXT", "descriptor": "TEXT", "descriptor_ui": "TEXT",
                "major": "BOOLEAN", "qualifiers": "TEXT[]"},
    "pmd_keyword": {"pmid": "VARCHAR(12)", "seq": "INT", "keyword": "TEXT", "major": "BOOLEAN"},
    "pmd_grant": {"pmid": "VARCHAR(12)", "seq": "INT", "grant_id": "TEXT", "agency": "TEXT", "country": "TEXT"},
    "pmd_reference": {"pmid": "VARCHAR(12)", "seq": "INT", "citation": "TEXT", "ref_pmid": "TEXT", "ref_doi": "TEXT",
                     "ref_pmcid": "TEXT"},
    "pmd_chemical": {"pmid": "VARCHAR(12)", "seq": "INT", "substance": "TEXT", "substance_ui": "TEXT",
                    "registry_number": "TEXT"},
    "pmd_databank": {"pmid": "VARCHAR(12)", "seq": "INT", "bank_name": "TEXT", "accession": "TEXT"},
    "pmd_correction": {"pmid": "VARCHAR(12)", "seq": "INT", "ref_type": "TEXT", "ref_source": "TEXT", "ref_pmid": "TEXT"},
    "pmd_other_abstract": {"pmid": "VARCHAR(12)", "seq": "INT", "abs_type": "TEXT", "language": "TEXT",
                          "abstract": "TEXT", "copyright": "TEXT"},
}
CHILD = [t for t in TABLES if t != "pmd_article"]
INDEXES = [("pmd_article", "pub_year"), ("pmd_article", "doi"), ("pmd_article", "issn"), ("pmd_article", "issn_linking"),
           ("pmd_mesh", "descriptor"), ("pmd_reference", "ref_pmid"), ("pmd_reference", "ref_doi"),
           ("pmd_chemical", "substance"), ("pmd_databank", "accession")]


def ddl():
    out = [f"CREATE SCHEMA IF NOT EXISTS {SCHEMA};"]
    for t, cols in TABLES.items():
        body = ", ".join(f"{c} {ty}" for c, ty in cols.items())
        pk = "" if t == "pmd_article" else ", PRIMARY KEY (pmid, seq)"
        out.append(f"CREATE TABLE IF NOT EXISTS {SCHEMA}.{t} ({body}{pk});")
        for c, ty in cols.items():
            if "PRIMARY KEY" not in ty:
                out.append(f"ALTER TABLE {SCHEMA}.{t} ADD COLUMN IF NOT EXISTS {c} {ty};")
    out += [f"CREATE INDEX IF NOT EXISTS ix_{t}_{c} ON {SCHEMA}.{t} ({c});" for t, c in INDEXES]
    return "\n".join(out)


# ------------------------------------------------------------------ 4) load
def cmd_load(a, files=None):
    import psycopg
    files = files or sorted(RAW.glob("*/batch_*.xml.gz"))
    if not files:
        print("받은 원본이 없습니다. 먼저 fetch 를 실행하세요.")
        return
    t0 = time.time()
    n_art = 0
    acols = [c for c in TABLES["pmd_article"] if c != "loaded_at"]
    upsert = (f"INSERT INTO {SCHEMA}.pmd_article ({','.join(acols)}) VALUES ({','.join(['%s'] * len(acols))}) "
              f"ON CONFLICT (pmid) DO UPDATE SET " + ", ".join(f"{c}=EXCLUDED.{c}" for c in acols if c != "pmid")
              + ", loaded_at=now()")
    with psycopg.connect(config.portal_dsn()) as conn:
        conn.execute(ddl())
        conn.commit()
        for k, f in enumerate(files, 1):
            rel = str(f.relative_to(RAW))
            rows = {t: [] for t in TABLES}
            with gzip.open(f, "rb") as g:
                for _, el in ET.iterparse(g, events=("end",)):
                    if el.tag == "PubmedArticle":
                        for t, rs in parse(el, rel).items():
                            rows[t] += rs
                        el.clear()
            pmids = [r["pmid"] for r in rows["pmd_article"]]
            with conn.cursor() as cur:
                for t in CHILD:
                    cur.execute(f"DELETE FROM {SCHEMA}.{t} WHERE pmid = ANY(%s)", (pmids,))
                cur.executemany(upsert, [tuple(r[c] for c in acols) for r in rows["pmd_article"]])
                for t in CHILD:
                    if not rows[t]:
                        continue
                    cols = list(TABLES[t])
                    with cur.copy(f"COPY {SCHEMA}.{t} ({','.join(cols)}) FROM STDIN") as cp:
                        for r in rows[t]:
                            cp.write_row(tuple(r[c] for c in cols))
            conn.commit()
            n_art += len(pmids)
            if k % 50 == 0 or k == len(files):
                print(f"  [{k}/{len(files)}] 누적 {n_art:,}건 · {(time.time() - t0) / 60:.1f}분")
    print(f"\n적재 완료: {n_art:,}건 · {(time.time() - t0) / 60:.1f}분")


# ------------------------------------------------------------------ fill: 연구정보에는 있는데 pmd 에 없는 논문 채우기 (12/4)
from psycopg.rows import tuple_row


def missing_in_pmd(conn, ids):
    """PMID 목록 중 pmd 에 없는 것"""
    ids = sorted({str(x) for x in ids if str(x).isdigit()})
    if not ids:
        return []
    have = {r[0] for r in conn.cursor(row_factory=tuple_row).execute(f"SELECT pmid FROM {SCHEMA}.pmd_article WHERE pmid = ANY(%s)", (ids,))}
    return [x for x in ids if x not in have]


def fill_ids(ids, tag):
    """PMID 를 번호로 직접 받아(efetch, 조건 없음) 원본 XML 보관 + pmd 적재. 이미 pmd 에 있는 것은 건너뜀. 반환: 받은 건수
    tag: 보관 폴더 이름 앞부분 (rsch_fill · match …) → data/papers_raw/pubmed_raw/{tag}_YYMMDD_HHMM/"""
    import psycopg
    with psycopg.connect(config.portal_dsn()) as conn:
        conn.execute(ddl())
        conn.commit()
        ids = missing_in_pmd(conn, ids)
    if not ids:
        return 0
    wdir = RAW / f"{tag}_{dt.datetime.now():%y%m%d_%H%M}"
    wdir.mkdir(parents=True, exist_ok=True)
    (wdir / "ids.json").write_text(json.dumps(ids), encoding="utf-8")
    files, got = [], 0
    with C._client() as c:
        for b, i in enumerate(range(0, len(ids), BATCH), 1):
            f = wdir / f"batch_{b:04d}.xml.gz"
            r = _call(c, "post", EF, data={"db": "pubmed", "id": ",".join(ids[i:i + BATCH]), "retmode": "xml", **C._ncbi_params()})
            tmp = f.with_suffix(".tmp")
            with gzip.open(tmp, "wb") as g:
                g.write(r.content)
            tmp.replace(f)
            got += r.content.count(b"<PubmedArticle>")
            files.append(f)
    print(f"pmd 에 없던 {len(ids):,}건 → 받음 {got:,}건 ({wdir.name})")
    cmd_load(None, files)
    return got


def articles_from_pmd(conn, ids):
    """pmd 에서 논문 정보 (pubmed_match · pubmed_load_rsch 가 쓰던 모양 그대로): pmid → {title, abstract, journal, year, doi, affiliations, pub_date}"""
    # 호출 쪽 연결이 dict_row 여도 순서로 읽도록 tuple_row 커서 사용
    rows = conn.cursor(row_factory=tuple_row).execute(f"""
        SELECT a.pmid, a.title, a.abstract, coalesce(a.journal_iso, a.journal) journal, a.pub_year, a.doi, a.pub_date,
               (SELECT string_agg(DISTINCT x, ' | ') FROM {SCHEMA}.pmd_author u, unnest(u.affiliations) x WHERE u.pmid = a.pmid) affs
          FROM {SCHEMA}.pmd_article a WHERE a.pmid = ANY(%s)""", (sorted({str(x) for x in ids}),)).fetchall()
    return {r[0]: {"pmid": r[0], "title": r[1] or "", "abstract": r[2] or "", "journal": r[3] or "", "year": str(r[4] or ""),
                   "doi": r[5] or "", "pub_date": r[6], "affiliations": (r[7] or "")[:4000]} for r in rows}


def cmd_fill(a):
    """rsch.document 의 PubMed 논문 중 pmd 에 없는 PMID 를 번호로 직접 받아(efetch) 원본 보관 + pmd 적재 (12/4)
    왜: pmd 는 'Korea[ad] AND humans[mh]' 조건으로 받았고, 데이터셋별 논문 찾기(pubmed_match)는 'Korea*[tiab]'(제목 · 초록)로
        PubMed 에 직접 검색함 — 조건이 달라 찾기에서만 걸린 논문은 pmd 에 없어 저자 · MeSH 가 비었음.
        12/4 부터 pubmed_match 도 찾은 논문을 pmd 에 먼저 넣으므로, 이 명령은 의정원 이관 · 수동 연결 등 다른 길로 들어온 논문용
    --dry : 건수만 보고 받지 않음"""
    import psycopg
    with psycopg.connect(config.portal_dsn()) as conn:
        conn.execute(ddl())
        conn.commit()
        ids = [r[0] for r in conn.execute(f"""
            SELECT DISTINCT d.src_idntf_no source_key FROM hdp.rsch_ltrt d
             WHERE d.src_cd = 'PUBMED' AND d.src_idntf_no ~ '^[0-9]+$'
               AND NOT EXISTS (SELECT 1 FROM {SCHEMA}.pmd_article a WHERE a.pmid = d.src_idntf_no)""").fetchall()]
    print(f"pmd 에 없는 PubMed 논문 {len(ids):,}건")
    if not ids or a.dry:
        return
    fill_ids(ids, "rsch_fill")
    print("다음: python -m batch.papers.researchers --apply  (저자 복사 · 연구자 명단 다시 만들기)")


# ------------------------------------------------------------------ 5) report
def cmd_report(a):
    import psycopg
    mans = [json.loads(p.read_text(encoding="utf-8")) for p in RAW.glob("edat_*/manifest.json")]
    raw_mb = sum(p.stat().st_size for p in RAW.glob("edat_*/batch_*.xml.gz")) / 1024 / 1024
    print("■ 수집 (fetch)")
    if mans:
        calls = sum(m["calls"] for m in mans)
        sec = sum(m["seconds"] for m in mans)
        print(f"  구간 {len(mans)}개 · 검색 건수 {sum(m['count'] for m in mans):,} · 받은 건수 {sum(m['fetched'] for m in mans):,}"
              f" · 응답 누락 {sum(m['missing'] for m in mans):,}")
        print(f"  efetch {calls:,}회 · 소요 {sec / 60:.1f}분" + (f" · 1회 평균 {sec / calls:.2f}초" if calls else "")
              + f" · 원본 압축 {raw_mb:,.1f}MB")
    print("\n■ DB (pmd 스키마)")
    with psycopg.connect(config.portal_dsn()) as conn:
        q = lambda s: conn.execute(s).fetchone()  # noqa: E731
        n = q(f"SELECT count(*) FROM {SCHEMA}.pmd_article")[0]
        for t in ["pmd_article"] + CHILD:
            cnt, size = q(f"SELECT count(*), pg_size_pretty(pg_total_relation_size('{SCHEMA}.{t}')) FROM {SCHEMA}.{t}")
            print(f"  {t:<17} {cnt:>11,}행  {size}")
        if not n:
            return
        print("\n■ 항목 채움률")
        for label, cond in [("초록 있음", "abstract IS NOT NULL"), ("DOI 있음", "doi IS NOT NULL"),
                            ("PMC 무료 본문 있음", "pmcid IS NOT NULL"),
                            ("MeSH 있음", f"pmid IN (SELECT pmid FROM {SCHEMA}.pmd_mesh)"),
                            ("키워드 있음", f"pmid IN (SELECT pmid FROM {SCHEMA}.pmd_keyword)"),
                            ("연구비 정보 있음", f"pmid IN (SELECT pmid FROM {SCHEMA}.pmd_grant)"),
                            ("한국 소속 저자 확인됨", "has_kr_author"),
                            ("제1저자가 한국 소속", f"pmid IN (SELECT pmid FROM {SCHEMA}.pmd_author WHERE seq=1 AND role='저자' AND is_kr)"),
                            ("영어 외 언어 포함", "NOT ('eng' = ALL(languages))"),
                            ("학술지 ISSN 있음", "coalesce(issn, issn_linking) IS NOT NULL"),
                            ("ORCID 저자 있음", f"pmid IN (SELECT pmid FROM {SCHEMA}.pmd_author WHERE orcid IS NOT NULL)"),
                            ("화학물질·약물 있음", f"pmid IN (SELECT pmid FROM {SCHEMA}.pmd_chemical)"),
                            ("임상시험 등록번호 있음", f"pmid IN (SELECT pmid FROM {SCHEMA}.pmd_databank)"),
                            ("참고문헌 있음", f"pmid IN (SELECT pmid FROM {SCHEMA}.pmd_reference)"),
                            ("다른 언어 초록 있음", f"pmid IN (SELECT pmid FROM {SCHEMA}.pmd_other_abstract)"),
                            ("초록 저작권 문구 있음", "copyright IS NOT NULL"),
                            ("철회 논문", "retracted")]:
            c = q(f"SELECT count(*) FROM {SCHEMA}.pmd_article WHERE {cond}")[0]
            print(f"  {label:<18} {c:>9,}건  {c / n * 100:5.1f}%")
        print("\n■ 발행연도별")
        for y, c in conn.execute(f"SELECT pub_year, count(*) FROM {SCHEMA}.pmd_article GROUP BY 1 ORDER BY 1"):
            print(f"  {y}  {c:>8,}")
        print("\n■ 연구비 지원기관 상위 10")
        for ag, c in conn.execute(f"SELECT agency, count(DISTINCT pmid) FROM {SCHEMA}.pmd_grant "
                                  f"GROUP BY 1 ORDER BY 2 DESC LIMIT 10"):
            print(f"  {c:>7,}  {ag}")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["count", "fetch", "load", "report", "fill"])
    ap.add_argument("--dry", action="store_true", help="fill: 건수만")
    ap.add_argument("--from", dest="y0", type=int, default=dt.date.today().year - 10)
    ap.add_argument("--sample", action="store_true", help="지난달 1개월만 받기")
    a = ap.parse_args()
    {"count": cmd_count, "fetch": cmd_fetch, "load": cmd_load, "report": cmd_report, "fill": cmd_fill}[a.cmd](a)


if __name__ == "__main__":
    main()

"""KCI(한국학술지인용색인) 논문 전체 받기 - OAI-PMH 로 원본 보관 + DB 적재 + 결과 요약

실행 (hdp-proto 폴더에서, 순서대로):
  .\\.venv\\Scripts\\python -m batch.papers.kci_fetch sample                  1) 한 달치만 받아 보고 속도·건수 확인 (수 분)
  .\\.venv\\Scripts\\python -m batch.papers.kci_fetch fetch                   2) 전체 받기 (중단 후 다시 실행하면 이어 받음)
  .\\.venv\\Scripts\\python -m batch.papers.kci_fetch load                    3) 받은 원본 XML → DB (kci 스키마)
  .\\.venv\\Scripts\\python -m batch.papers.kci_fetch report                  4) 결과 요약 (복사해서 붙여 주세요)

방식
 - KCI 공식 OAI-PMH (https://open.kci.go.kr/oai/request) 사용. 인증키 필요 없음
   ※ Open API(articleSearch)는 '제목'이 필수 검색조건이라 전체 받기에 쓸 수 없음
 - 논문 세트(ARTI)를 메타데이터 형식 oai_kci 로, KCI '최종 저장일(datestamp)' 기준 월 단위로 나눠 받음
   (KCI 저장소 최초 저장일 2013-03-21 ~ 오늘). 한 번에 100건씩, resumptionToken 으로 다음 묶음을 이어 받음
 - 받은 응답은 data/papers_raw/kci_raw/ARTI_YYYYMM/page_NNNN.xml.gz 로 원본 그대로 보관
   묶음마다 진행 상태(state.json)를 저장하므로 중간에 꺼도 그 자리부터 이어 받음
 - 같은 논문이 수정되면 나중 달에 다시 나올 수 있음 → DB 적재 때 논문ID(article-id) 기준으로 최신 것만 남김
 - 보건의료 여부는 KCI가 분야로 걸러 주지 않으므로, 적재 때 학술지 ISSN 을 KCI 학술지 목록(kci_med.csv)의
   '학술지 연구분야'와 맞춰 is_med(의약학) 표시. 전체를 넣고 표시만 하므로 기준은 나중에 바꿀 수 있음
 - 이용 조건: KCI 데이터 제공 서비스는 공공누리 '출처표시' 조건 (포털 노출 시 출처 표시 필요)
"""
import argparse
import calendar
import csv
import datetime as dt
import gzip
import json
import re
import sys
import time
import defusedxml.ElementTree as ET  # 외부 XML 안전하게 읽기 (시큐어코딩 12/22)
from pathlib import Path

import httpx

from backend.core import config  # noqa: F401  (.env 로드)

BASE = "https://open.kci.go.kr/oai/request"
UA = "hdp-proto/1.0 (health data portal prototype)"
SET = "ARTI"
PREFIX = "oai_kci"
EARLIEST = dt.date(2013, 3, 1)       # Identify 의 earliestDatestamp 2013-03-21
WAIT = 1.0                           # 요청 사이 1초 (기관 서버 부담 최소화)
RAW = config.ROOT / "data" / "papers_raw" / "kci_raw"
SCHEMA = "kci"
JOURNAL_CSV = [config.ROOT / "data" / "papers_raw" / "kci_med.csv"]


# ------------------------------------------------------------------ HTTP (재시도 포함)
def _client():
    return httpx.Client(timeout=120, headers={"User-Agent": UA}, follow_redirects=True)


def _call(c, params):
    for i in range(7):
        try:
            r = c.get(BASE, params=params)
            if r.status_code in (429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {r.status_code}")
            r.raise_for_status()
            time.sleep(WAIT)
            return r
        except Exception as e:  # noqa: BLE001
            if i == 6:
                raise
            w = min(2 ** (i + 1), 120)
            print(f"\n    ! {e} → {w}초 후 재시도 ({i + 1}/6)")
            time.sleep(w)


def _err_code(body: bytes):
    m = re.search(rb'<error code="([^"]+)"', body[:3000])
    return m.group(1).decode() if m else None


def _token(body: bytes):
    m = re.search(rb"<resumptionToken[^>]*>([^<]*)</resumptionToken>", body[-3000:])
    return m.group(1).decode().strip() if m and m.group(1).strip() else None


# ------------------------------------------------------------------ 기간 나누기
def months(d_from=EARLIEST, d_to=None):
    d_to = d_to or dt.date.today()
    y, m = d_from.year, d_from.month
    while (y, m) <= (d_to.year, d_to.month):
        last = calendar.monthrange(y, m)[1]
        yield dt.date(y, m, 1), min(dt.date(y, m, last), d_to)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def fetch_window(c, d0, d1, max_pages=None):
    """한 달 구간을 끝까지(또는 max_pages 까지) 받음 → (이번에 받은 건수, 호출 수, 초)"""
    wdir = RAW / f"{SET}_{d0:%Y%m}"
    st_f = wdir / "state.json"
    st = json.loads(st_f.read_text(encoding="utf-8")) if st_f.exists() else {}
    if st.get("done"):
        return 0, 0, 0.0
    wdir.mkdir(parents=True, exist_ok=True)
    page = st.get("page", 0)
    token = st.get("token")
    got, calls, t0 = 0, 0, time.time()
    while True:
        if max_pages and calls >= max_pages:
            break
        params = {"verb": "ListRecords", "resumptionToken": token} if token else \
                 {"verb": "ListRecords", "set": SET, "metadataPrefix": PREFIX,
                  "from": f"{d0:%Y-%m-%d}", "until": f"{d1:%Y-%m-%d}"}
        r = _call(c, params)
        calls += 1
        body = r.content
        code = _err_code(body)
        if code == "noRecordsMatch":
            st.update(done=True)
            break
        if code:
            raise RuntimeError(f"OAI 오류 {code}: {body[:300]!r}")
        n = body.count(b"<record>")
        page += 1
        f = wdir / f"page_{page:05d}.xml.gz"
        tmp = f.with_suffix(".tmp")
        with gzip.open(tmp, "wb") as g:
            g.write(body)
        tmp.replace(f)
        got += n
        token = _token(body)
        st.update(page=page, token=token, records=st.get("records", 0) + n,
                  seconds=round(st.get("seconds", 0) + (time.time() - t0), 1))
        t0 = time.time()
        if not token:
            st.update(done=True)
        st["at"] = dt.datetime.now().isoformat(timespec="seconds")
        st_f.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
        print(f"\r    {d0:%Y-%m} {page:,}쪽 · 이 달 누적 {st['records']:,}건", end="", flush=True)
        if not token:
            break
    st.setdefault("from", str(d0))
    st.setdefault("to", str(d1))
    st["at"] = dt.datetime.now().isoformat(timespec="seconds")
    st_f.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    return got, calls, st.get("seconds", 0)


# ------------------------------------------------------------------ 1) sample
def cmd_sample(a):
    """지난달 한 달치 앞부분(최대 --pages 쪽)만 받아 속도·크기 측정. 받은 파일은 fetch 때 이어서 씀"""
    today = dt.date.today()
    d1 = today.replace(day=1) - dt.timedelta(days=1)
    d0 = d1.replace(day=1)
    print(f"KCI OAI-PMH 시험 받기 · 구간 {d0}~{d1} · 최대 {a.pages}쪽(쪽당 100건)")
    t = time.time()
    with _client() as c:
        r = _call(c, {"verb": "Identify"})
        print("  저장소 연결 확인:", "OK" if b"<Identify>" in r.content else r.content[:200])
        got, calls, _ = fetch_window(c, d0, d1, max_pages=a.pages)
    print()
    files = sorted((RAW / f"{SET}_{d0:%Y%m}").glob("page_*.xml.gz"))
    size = sum(p.stat().st_size for p in files)
    n = sum(_count_records(p) for p in files)
    sec = time.time() - t
    print(f"\n■ 결과: {calls}회 호출 · {got:,}건 · {sec:.0f}초 (1회 평균 {sec / max(calls, 1):.1f}초, 대기 1초 포함)")
    if n:
        print(f"  원본 압축 크기 1건당 약 {size / n / 1024:.1f}KB")
        print(f"  → 100만 건 기준 예상: 약 {1e6 / 100 * sec / max(calls, 1) / 3600:.1f}시간 · 압축 약 {size / n * 1e6 / 1024 ** 3:.1f}GB")
    st = RAW / f"{SET}_{d0:%Y%m}" / "state.json"
    if st.exists():
        s = json.loads(st.read_text(encoding="utf-8"))
        print(f"  이 달 끝까지 받음: {'예' if s.get('done') else '아니오 (fetch 때 이어 받음)'}")


def _count_records(p):
    with gzip.open(p, "rb") as g:
        return g.read().count(b"<record>")


# ------------------------------------------------------------------ 2) fetch
def cmd_fetch(a):
    RAW.mkdir(parents=True, exist_ok=True)
    d_from = dt.date(a.year_from, 1, 1) if a.year_from else EARLIEST
    ws = list(months(max(d_from, EARLIEST)))
    print(f"받을 구간 {len(ws)}개월 ({ws[0][0]:%Y-%m} ~ {ws[-1][1]:%Y-%m}) · 저장 위치 {RAW}")
    print("  ※ 중간에 Ctrl+C 로 멈춰도 다시 실행하면 이어 받습니다.")
    t_all = time.time()
    got_all, calls_all = 0, 0
    with _client() as c:
        for k, (d0, d1) in enumerate(ws, 1):
            got, calls, _ = fetch_window(c, d0, d1)
            if not calls:
                continue
            got_all += got
            calls_all += calls
            el = time.time() - t_all
            print(f"\r  [{k}/{len(ws)}] {d0:%Y-%m} → {got:,}건 · 누적 {got_all:,}건 · {el / 60:.1f}분" + " " * 10)
    if calls_all:
        print(f"\n완료: 이번 실행 {got_all:,}건 · 호출 {calls_all:,}회 · 총 {(time.time() - t_all) / 60:.1f}분")
    else:
        print("\n새로 받을 구간이 없습니다 (이미 받은 구간은 건너뜀).")


# ------------------------------------------------------------------ 파싱
def _ln(tag):
    return tag.rsplit("}", 1)[-1]


def _txt(el):
    if el is None:
        return None
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip() or None


def norm_issn(s):
    s = re.sub(r"[^0-9Xx]", "", s or "").upper()
    return f"{s[:4]}-{s[4:]}" if len(s) == 8 else None


def load_journals():
    """KCI 학술지 목록 → {ISSN: (학술지 연구분야, 학술지명)}, {학술지명: 연구분야}"""
    f = next((p for p in JOURNAL_CSV if p.exists()), None)
    by_issn, by_name = {}, {}
    if not f:
        print("  ! KCI 학술지 목록(kci_med.csv)을 찾지 못해 is_med 를 채우지 않습니다.")
        return by_issn, by_name, None
    with open(f, encoding="utf-8-sig") as fp:
        for r in csv.DictReader(fp):
            field = (r.get("학술지 연구분야") or "").strip()
            for k in ("국제표준연속 간행물번호(전자식)", "국제표준연속 간행물번호(종이식)"):
                i = norm_issn(r.get(k))
                if i:
                    by_issn[i] = field
            if r.get("학술지명(국문)"):
                by_name[r["학술지명(국문)"].strip()] = field
    return by_issn, by_name, f


def parse(rec, raw_file, jmap):
    by_issn, by_name = jmap
    hd = {_ln(e.tag): e.text for e in rec.find("{*}header")}
    md = rec.find("{*}metadata")
    if md is None:
        return None
    ok = next(iter(md), None)
    if ok is None:
        return None
    if _ln(ok.tag) == "dc":           # 이어받기 쪽은 KCI 서버가 oai_dc 로 줌 (아래 parse_dc 설명)
        return parse_dc(ok, hd, raw_file, jmap)
    ji = ok.find("{*}journalInfo")
    ai = ok.find("{*}articleInfo")
    g = lambda p, t: _txt(p.find("{*}" + t)) if p is not None else None  # noqa: E731
    titles = {e.get("lang"): _txt(e) for e in ai.findall("{*}title-group/{*}article-title")}
    abstracts = {e.get("lang"): _txt(e) for e in ai.findall("{*}abstract-group/{*}abstract")}
    pissn, eissn = norm_issn(g(ji, "pissn")), norm_issn(g(ji, "eissn"))
    jname = g(ji, "journal-name")
    jfield = by_issn.get(pissn) or by_issn.get(eissn) or by_name.get(jname or "")
    yr = g(ji, "pub-year")
    cc = g(ai, "citation-count")
    art = {
        "article_id": ai.get("article-id"), "oai_id": hd.get("identifier"), "datestamp": hd.get("datestamp"),
        "journal_name": jname, "pissn": pissn, "eissn": eissn, "publisher": g(ji, "publisher-name"),
        "pub_year": int(yr) if yr and yr.isdigit() else None, "pub_mon": g(ji, "pub-mon"),
        "volume": g(ji, "volume"), "issue": g(ji, "issue"),
        "category": g(ai, "article-categories"), "regular": g(ai, "article-regularity"),
        "title": titles.get("original"), "title_en": titles.get("english"), "title_foreign": titles.get("foreign"),
        "abstract": abstracts.get("original"), "abstract_en": abstracts.get("english"),
        "language": g(ai, "language"), "fpage": g(ai, "fpage"), "lpage": g(ai, "lpage"),
        "open_yn": g(ai, "orte-open-yn"), "doi": norm_doi(g(ai, "doi")), "uci": g(ai, "uci"),
        "citation_count": int(cc) if cc and cc.isdigit() else None, "url": g(ai, "url"), "verified": g(ai, "verified"),
        "journal_field": jfield or None,
        "is_med": (jfield or "").startswith("의약학") if jfield else None,
        "raw_file": raw_file,
    }
    authors = []
    for s, au in enumerate(ai.findall("{*}author-name/{*}author"), 1):
        authors.append({"article_id": art["article_id"], "seq": s, "name": g(au, "name"),
                        "affiliation": g(au, "affiliation")})
    return art, authors



def norm_doi(*vals):
    """'http://dx.doi.org/10.xxx', 'DOI 10.xxx', '10.xxx' → '10.xxx' (접두어만 있으면 None)"""
    for v in vals:
        m = re.search(r"10\.\d{4,}/\S+", v or "")
        if m:
            return m.group(0).rstrip(".,;")
    return None


_JINFO = re.compile(r"^(?P<j>.*), (?P<v>[^,()]*)\((?P<i>[^()]*)\),\s*(?P<s>[^,]*?)(?:,\s*pp\.\s*(?P<f>[^-\s]*)-(?P<l>\S*))?\s*$")


def _creators(texts):
    """'김지훈(서울대학교); 이태윤((주)보람엔지니어링)' → [(이름, 소속)] — 소속은 첫 '(' 부터 마지막 ')' 까지"""
    out = []
    for t in texts:
        for part in (t or "").split(";"):
            part = part.strip()
            if not part:
                continue
            k = part.find("(")
            if k > 0 and part.endswith(")"):
                out.append((part[:k].strip(), part[k + 1:-1].strip() or None))
            else:
                out.append((part, None))
    return out


def parse_dc(dc, hd, raw_file, jmap):
    """oai_dc 형식 레코드 → parse() 와 같은 모양.
    KCI 서버는 한 달 구간의 첫 쪽만 요청한 형식(oai_kci)으로 주고, resumptionToken 으로 이어받는 쪽은
    oai_dc 로 준다 (토큰에 형식 정보가 빠짐 — 11/17 확인, 받은 쪽의 99%). oai_dc 에도 필요한 값이 대부분 있어
    다시 받지 않고 여기서 읽는다. oai_dc 에 없는 값: eissn 구분(ISSN 1개만 → pissn 칸), 공개여부·검증여부"""
    by_issn, by_name = jmap
    els = list(dc)
    def all_(tag, **attr):
        return [e for e in els if _ln(e.tag) == tag and all(e.get(k) == v for k, v in attr.items())]
    def one(tag, **attr):
        r = all_(tag, **attr)
        return _txt(r[0]) if r else None
    titles = {e.get("lang"): _txt(e) for e in all_("title")}
    abstracts = {e.get("lang"): _txt(e) for e in all_("description")}
    ids = {}
    issn = None
    for e in all_("identifier"):
        ids[e.get("type")] = _txt(e)
        if e.get("issn"):
            issn = e.get("issn")
    jinfo = ids.get("journalInfo") or ""
    m = _JINFO.match(jinfo)
    jname = (m.group("j") if m else jinfo.split(",")[0]).strip() or None
    issn = norm_issn(issn)
    jfield = by_issn.get(issn) or by_name.get(jname or "")
    date = one("date") or ""
    dm = re.match(r"(\d{4})(?:-(\d{1,2}))?", date)
    cc = ids.get("citedCnt")
    art = {
        "article_id": ids.get("artiId"), "oai_id": hd.get("identifier"), "datestamp": hd.get("datestamp"),
        "journal_name": jname, "pissn": issn, "eissn": None, "publisher": one("publisher"),
        "pub_year": int(dm.group(1)) if dm else None, "pub_mon": dm.group(2) if dm and dm.group(2) else None,
        "volume": (m.group("v").strip() or None) if m else None, "issue": (m.group("i").strip() or None) if m else None,
        "category": one("subject"), "regular": ids.get("regularity"),
        "title": titles.get("original"), "title_en": titles.get("english"), "title_foreign": titles.get("foreign"),
        "abstract": abstracts.get("original"), "abstract_en": abstracts.get("english"),
        "language": one("language"), "fpage": m.group("f") if m else None, "lpage": m.group("l") if m else None,
        "open_yn": None, "doi": norm_doi(ids.get("doi"), *[_txt(e) for e in all_("source")]),
        "uci": ids.get("uci") or None,
        "citation_count": int(cc) if cc and cc.isdigit() else None, "url": one("url"), "verified": None,
        "journal_field": jfield or None,
        "is_med": (jfield or "").startswith("의약학") if jfield else None,
        "raw_file": raw_file,
    }
    authors = [{"article_id": art["article_id"], "seq": k, "name": n, "affiliation": a}
               for k, (n, a) in enumerate(_creators([_txt(e) for e in all_("creator")]), 1)]
    return art, authors

TABLES = {
    "kci_article": {
        "article_id": "VARCHAR(20) PRIMARY KEY", "oai_id": "TEXT", "datestamp": "DATE", "journal_name": "TEXT",
        "pissn": "TEXT", "eissn": "TEXT", "publisher": "TEXT", "pub_year": "INT", "pub_mon": "TEXT", "volume": "TEXT",
        "issue": "TEXT", "category": "TEXT", "regular": "TEXT", "title": "TEXT", "title_en": "TEXT",
        "title_foreign": "TEXT", "abstract": "TEXT", "abstract_en": "TEXT", "language": "TEXT", "fpage": "TEXT",
        "lpage": "TEXT", "open_yn": "TEXT", "doi": "TEXT", "uci": "TEXT", "citation_count": "INT", "url": "TEXT",
        "verified": "TEXT", "journal_field": "TEXT", "is_med": "BOOLEAN", "raw_file": "TEXT",
        "loaded_at": "TIMESTAMPTZ DEFAULT now()"},
    "kci_author": {"article_id": "VARCHAR(20)", "seq": "INT", "name": "TEXT", "affiliation": "TEXT"},
}
INDEXES = [("kci_article", "pub_year"), ("kci_article", "is_med"), ("kci_article", "pissn"), ("kci_article", "eissn"),
           ("kci_article", "doi"), ("kci_article", "journal_field"), ("kci_author", "article_id")]


def ddl():
    out = [f"CREATE SCHEMA IF NOT EXISTS {SCHEMA};"]
    for t, cols in TABLES.items():
        body = ", ".join(f"{c} {ty}" for c, ty in cols.items())
        pk = "" if t == "kci_article" else ", PRIMARY KEY (article_id, seq)"
        out.append(f"CREATE TABLE IF NOT EXISTS {SCHEMA}.{t} ({body}{pk});")
    out += [f"CREATE INDEX IF NOT EXISTS ix_{t}_{c} ON {SCHEMA}.{t} ({c});" for t, c in INDEXES]
    return "\n".join(out)


def iter_files():
    return sorted(RAW.glob(f"{SET}_*/page_*.xml.gz"))


# ------------------------------------------------------------------ 3) load
def cmd_load(a):
    import psycopg
    files = iter_files()
    if not files:
        print("받은 원본이 없습니다. 먼저 sample 또는 fetch 를 실행하세요.")
        return
    by_issn, by_name, jf = load_journals()
    print(f"원본 {len(files):,}쪽 · 학술지 목록 {jf.name if jf else '없음'} (ISSN {len(by_issn):,}개)")
    t0 = time.time()
    acols = [c for c in TABLES["kci_article"] if c != "loaded_at"]
    # 같은 논문이 여러 달에 나오면 datestamp 가 더 최근(같으면 나중에 읽은 것)만 남김
    upsert = (f"INSERT INTO {SCHEMA}.kci_article ({','.join(acols)}) VALUES ({','.join(['%s'] * len(acols))}) "
              f"ON CONFLICT (article_id) DO UPDATE SET "
              + ", ".join(f"{c}=EXCLUDED.{c}" for c in acols if c != "article_id")
              + f", loaded_at=now() WHERE {SCHEMA}.kci_article.datestamp IS NULL "
              f"OR EXCLUDED.datestamp >= {SCHEMA}.kci_article.datestamp")
    n_art = n_del = 0
    with psycopg.connect(config.portal_dsn()) as conn:
        conn.execute(ddl())
        conn.commit()
        for k, f in enumerate(files, 1):
            rel = str(f.relative_to(RAW)).replace("\\", "/")
            arts, auths, dels = {}, {}, {}
            with gzip.open(f, "rb") as g:
                for _, el in ET.iterparse(g, events=("end",)):
                    if _ln(el.tag) == "record":
                        h = el.find("{*}header")
                        if h is not None and h.get("status") in ("delete", "deleted"):
                            hid = {_ln(e.tag): e.text for e in h}
                            dels[hid.get("identifier")] = hid.get("datestamp")
                            el.clear()
                            continue
                        p = parse(el, rel, (by_issn, by_name))
                        if p and p[0]["article_id"]:
                            arts[p[0]["article_id"]] = p[0]
                            auths[p[0]["article_id"]] = p[1]
                        el.clear()
            if dels:   # KCI 가 삭제로 알린 논문 (header status=delete) — 그 날짜 이전에 적재된 것만 지움
                with conn.cursor() as cur:
                    cur.executemany(f"DELETE FROM {SCHEMA}.kci_author WHERE article_id IN (SELECT article_id FROM "
                                    f"{SCHEMA}.kci_article WHERE oai_id = %s AND datestamp <= %s)", list(dels.items()))
                    cur.executemany(f"DELETE FROM {SCHEMA}.kci_article WHERE oai_id = %s AND datestamp <= %s",
                                    list(dels.items()))
                conn.commit()
                n_del += len(dels)
            if not arts:
                continue
            ids = list(arts)
            with conn.cursor() as cur:
                cur.executemany(upsert, [tuple(r[c] for c in acols) for r in arts.values()])
                # 저자는 DB 에 남은 버전(최신)의 원본 파일 기준으로만 교체
                cur.execute(f"SELECT article_id FROM {SCHEMA}.kci_article WHERE article_id = ANY(%s) AND raw_file = %s",
                            (ids, rel))
                keep = [r[0] for r in cur.fetchall()]
                if keep:
                    cur.execute(f"DELETE FROM {SCHEMA}.kci_author WHERE article_id = ANY(%s)", (keep,))
                    cols = list(TABLES["kci_author"])
                    with cur.copy(f"COPY {SCHEMA}.kci_author ({','.join(cols)}) FROM STDIN") as cp:
                        for i in keep:
                            for r in auths[i]:
                                cp.write_row(tuple(r[c] for c in cols))
            conn.commit()
            n_art += len(ids)
            if k % 200 == 0 or k == len(files):
                print(f"  [{k:,}/{len(files):,}] 누적 {n_art:,}건 · {(time.time() - t0) / 60:.1f}분")
    print(f"\n적재 완료: 읽은 레코드 {n_art:,}건 · 삭제 알림 {n_del:,}건 · {(time.time() - t0) / 60:.1f}분")


# ------------------------------------------------------------------ 4) report
def cmd_report(a):
    import psycopg
    sts = [json.loads(p.read_text(encoding="utf-8")) for p in RAW.glob(f"{SET}_*/state.json")]
    raw_mb = sum(p.stat().st_size for p in iter_files()) / 1024 / 1024
    print("■ 수집 (OAI-PMH)")
    if sts:
        print(f"  구간 {len(sts)}개월 (완료 {sum(1 for s in sts if s.get('done'))}) · 받은 레코드 "
              f"{sum(s.get('records', 0) for s in sts):,} · 쪽 {sum(s.get('page', 0) for s in sts):,} · "
              f"소요 {sum(s.get('seconds', 0) for s in sts) / 3600:.1f}시간 · 원본 압축 {raw_mb:,.1f}MB")
        big = sorted(sts, key=lambda s: -s.get("records", 0))[:3]
        print("  가장 큰 달: " + ", ".join(f"{s.get('from', '?')[:7]} {s.get('records', 0):,}건" for s in big))
    print(f"\n■ DB ({SCHEMA} 스키마)")
    with psycopg.connect(config.portal_dsn()) as conn:
        q = lambda s: conn.execute(s).fetchone()  # noqa: E731
        for t in TABLES:
            cnt, size = q(f"SELECT count(*), pg_size_pretty(pg_total_relation_size('{SCHEMA}.{t}')) FROM {SCHEMA}.{t}")
            print(f"  {t:<12} {cnt:>11,}행  {size}")
        n = q(f"SELECT count(*) FROM {SCHEMA}.kci_article")[0]
        if not n:
            return
        print("\n■ 보건의료(의약학) 표시")
        for label, cond in [("의약학 학술지 논문", "is_med"), ("그 외 분야 학술지", "is_med = false"),
                            ("학술지 분야 확인 안 됨", "is_med IS NULL")]:
            c = q(f"SELECT count(*) FROM {SCHEMA}.kci_article WHERE {cond}")[0]
            print(f"  {label:<16} {c:>10,}건  {c / n * 100:5.1f}%")
        print("\n■ 의약학 세부 분야 (학술지 연구분야 2단계)")
        for f_, c in conn.execute(f"SELECT split_part(journal_field,' > ',2), count(*) FROM {SCHEMA}.kci_article "
                                  f"WHERE is_med GROUP BY 1 ORDER BY 2 DESC"):
            print(f"  {c:>9,}  {f_ or '(세부 없음)'}")
        print("\n■ 항목 채움률 (전체 / 의약학)")
        m = q(f"SELECT count(*) FROM {SCHEMA}.kci_article WHERE is_med")[0] or 1
        for label, cond in [("국문 초록", "abstract IS NOT NULL"), ("영문 초록", "abstract_en IS NOT NULL"),
                            ("영문 제목", "title_en IS NOT NULL"), ("DOI", "doi IS NOT NULL"),
                            ("원문 공개(Y)", "open_yn = 'Y'"), ("ISSN(종이·전자 중 하나)", "coalesce(pissn, eissn) IS NOT NULL")]:
            c1 = q(f"SELECT count(*) FROM {SCHEMA}.kci_article WHERE {cond}")[0]
            c2 = q(f"SELECT count(*) FROM {SCHEMA}.kci_article WHERE is_med AND {cond}")[0]
            print(f"  {label:<20} {c1 / n * 100:5.1f}%  / {c2 / m * 100:5.1f}%")
        print("\n■ 발행연도별 (전체 / 의약학)")
        for y, c1, c2 in conn.execute(f"SELECT pub_year, count(*), count(*) FILTER (WHERE is_med) FROM {SCHEMA}.kci_article "
                                      f"GROUP BY 1 ORDER BY 1"):
            print(f"  {y}  {c1:>9,}  {c2:>8,}")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["sample", "fetch", "load", "report"])
    ap.add_argument("--pages", type=int, default=20, help="sample: 받을 최대 쪽 수 (쪽당 100건)")
    ap.add_argument("--from", dest="year_from", type=int, default=None,
                    help="fetch: 이 연도 1월부터의 저장일(datestamp)만 받기 (기본: 2013-03 전체)")
    a = ap.parse_args()
    {"sample": cmd_sample, "fetch": cmd_fetch, "load": cmd_load, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    main()

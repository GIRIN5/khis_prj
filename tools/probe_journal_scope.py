"""B안 사전 실측: MeSH 없는(MEDLINE 미색인·처리 중) 국내 소속 논문을 '학술지 기준'으로 넣을 때
  - 몇 건이 추가되는지
  - 그 기준이 '사람 대상' 논문을 얼마나 정확히 가려내는지 (MeSH 있는 논문을 정답지로 검증)
실행: .\\.venv\\Scripts\\python -m tools.probe_journal_scope          (처음 약 20~25분, 이후 재실행은 저장분 사용)
  기준 ① KCI 의약학 학술지 (kci_med.csv 의 '학술지 연구분야'가 의약학, ISSN 일치)
  기준 ② NLM 학술지 주제 분류 (NLM Catalog 의 Broad Subject Term 이 보건의료)
받는 것: 논문별 학술지 정보·제목뿐 (본문 XML 안 받음, DB 저장 안 함). 중간 결과: data\\pubmed_journal_probe\\
결과를 그대로 복사해서 붙여주세요.
"""
import collections
import csv
import json
import random
import re
import sys
import time
import xml.etree.ElementTree as ET

from common import config  # noqa: F401  (.env 로드)
from ai import pubmed_client as C
from tools import pubmed_bulk as PB

ES = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
SUM = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
EF = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
KR = '(Korea[ad] NOT "Democratic People\'s Republic of Korea"[ad]) AND 2016:2026[dp]'
TARGET = f"{KR} NOT medline[sb]"            # 추가 대상: MeSH 없는 국내 소속
TRUTH = f"{KR} AND medline[sb]"             # 정답지: MeSH 있는 국내 소속 (사람 여부를 알 수 있음)
OUT = config.ROOT / "data" / "pubmed_journal_probe"

# NLM Broad Subject Term 중 보건의료로 볼 분야 (잠정안 - 결과 보고 조정)
HEALTH_KW = ["medicine", "medical", "health", "nursing", "dentistry", "oral", "surgery", "pharmac", "toxicolog",
             "psychiatr", "neurolog", "cardiolog", "vascular", "gastroenterolog", "hepat", "oncolog", "neoplasm",
             "pediatric", "geriatric", "obstetric", "gynecolog", "ophthalmolog", "otolaryngolog", "radiolog",
             "nuclear medicine", "patholog", "allergy", "immunolog", "communicable", "endocrinolog", "dermatolog",
             "urolog", "nephrolog", "pulmonary", "rheumatolog", "anesthesiolog", "orthoped", "rehabilitation",
             "nutrition", "epidemiolog", "hematolog", "critical care", "clinical laboratory", "complementary",
             "physical therapy", "sports medicine", "occupational", "environmental health", "infectious",
             "genetics, medical", "psycholog", "behavioral", "diagnostic imaging", "biomedical engineering"]
BIO_KW = ["biochem", "molecular biology", "cell biology", "genetics", "microbiolog", "biotechnolog", "physiolog",
          "biology", "neurosciences", "virolog"]


def get(c, url, method="get", **kw):
    for i in range(6):
        try:
            r = c.post(url, **kw) if method == "post" else c.get(url, **kw)
            if r.status_code in (429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {r.status_code}")
            r.raise_for_status()
            if (kw.get("params") or kw.get("data") or {}).get("retmode") == "json":
                r.json()                     # 빈 응답·깨진 응답도 재시도 대상
            elif not r.content.strip():
                raise RuntimeError("빈 응답")
            time.sleep(PB.WAIT)
            return r
        except Exception as e:  # noqa: BLE001
            if i == 5:
                raise
            print(f"\n    ! {e} → {2 ** i}초 후 재시도")
            time.sleep(2 ** i)


def ids_of(c, term):
    return get(c, ES, params={"db": "pubmed", "term": term, "retmax": 9999, "retmode": "json",
                              **C._ncbi_params()}).json()["esearchresult"].get("idlist", [])


def summarize(c, ids, store):
    new = [i for i in ids if i not in store]
    for i in range(0, len(new), 400):
        res = get(c, SUM, "post", data={"db": "pubmed", "id": ",".join(new[i:i + 400]), "retmode": "json",
                                        **C._ncbi_params()}).json().get("result", {})
        for pid in res.get("uids", []):
            x = res[pid]
            store[pid] = {"nlm": x.get("nlmuniqueid"), "issn": x.get("issn"), "essn": x.get("essn"),
                          "j": x.get("fulljournalname") or x.get("source"), "t": (x.get("title") or "")[:160]}


def is_health(h):
    return any(k in h.lower() for k in HEALTH_KW)


def is_bio(h):
    return any(k in h.lower() for k in BIO_KW)


def norm_issn(s):
    s = re.sub(r"[^0-9Xx]", "", s or "").upper()
    return f"{s[:4]}-{s[4:]}" if len(s) == 8 else None


def load(p):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save(p, v):
    p.write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    f_art, f_tr, f_cat = OUT / "target.json", OUT / "truth.json", OUT / "nlm_catalog3.json"
    arts, truth, cat = load(f_art), load(f_tr), load(f_cat)
    t0 = time.time()
    months = list(PB.months(2016))
    with C._client() as c:
        # ---- 1) 추가 대상 전체: PMID(등록일 월 단위) → 학술지 정보
        total = int(get(c, ES, params={"db": "pubmed", "term": TARGET, "retmax": 0, "retmode": "json",
                                       **C._ncbi_params()}).json()["esearchresult"]["count"])
        print(f"추가 대상: MeSH 없는 국내 소속 논문 {total:,}건 (저장분 {len(arts):,}건)")
        if len(arts) < total * 0.99:
            for k, (d0, d1) in enumerate(months, 1):
                summarize(c, ids_of(c, f"({TARGET}) AND {d0:%Y/%m/%d}:{d1:%Y/%m/%d}[edat]"), arts)
                print(f"\r  학술지 정보 {k}/{len(months)}개월 · {len(arts):,}건 · {(time.time() - t0) / 60:.1f}분",
                      end="", flush=True)
                if k % 3 == 0:
                    save(f_art, arts)
            save(f_art, arts)
            print()

        # ---- 2) 정답지 표본: 2016~2025년 매년 6월 등록분 (MeSH 있는 국내 소속) + 사람 여부
        if not truth:
            for y in range(2016, 2026):
                w = f"{y}/06/01:{y}/06/30[edat]"
                ids = ids_of(c, f"({TRUTH}) AND {w}")
                hum = set(ids_of(c, f"({TRUTH}) AND {w} AND humans[mh]"))
                ani = set(ids_of(c, f"({TRUTH}) AND {w} AND animals[mh] NOT humans[mh]"))
                tmp = {}
                summarize(c, ids, tmp)
                for pid, v in tmp.items():
                    v["h"] = "사람" if pid in hum else ("동물" if pid in ani else "기타")
                    truth[pid] = v
                print(f"\r  정답지 표본 {y}년 6월 · 누적 {len(truth):,}건", end="", flush=True)
            save(f_tr, truth)
            print()

        # ---- 3) NLM Catalog 주제 분류 (방식 A: NLM ID로 바로 efetch → 실패 시 방식 B: [nlmid] 검색 후 efetch)
        nlm_ids = sorted({a["nlm"] for a in list(arts.values()) + list(truth.values()) if a.get("nlm")} - set(cat))
        print(f"NLM Catalog 조회 대상 학술지 {len(nlm_ids):,}종")

        def parse_cat(xml):
            got = {}
            try:
                root = ET.fromstring(xml)
            except ET.ParseError:
                return got
            for rec in root.iter():
                if not rec.tag.endswith("NLMCatalogRecord"):
                    continue
                nid = next((e.text for e in rec.iter() if e.tag.endswith("NlmUniqueID") and e.text), None)
                if nid:
                    subj = {e.text.strip() for e in rec.iter() if e.tag.endswith("BroadJournalHeading") and e.text}
                    for mh in rec.iter():           # 학술지에 붙은 MeSH 주제어 (예: Gastroenterology, Neoplasms)
                        if mh.tag.endswith("MeshHeading"):
                            subj |= {d.text.strip() for d in mh if d.tag.endswith("DescriptorName") and d.text}
                    got[nid.strip()] = {"broad": sorted(subj)}
            return got

        diag = True
        for i in range(0, len(nlm_ids), 100):
            part = nlm_ids[i:i + 100]
            xml = get(c, EF, "post", data={"db": "nlmcatalog", "id": ",".join(part), "retmode": "xml",
                                           **C._ncbi_params()}).content
            (OUT / "nlm_raw").mkdir(exist_ok=True)
            (OUT / "nlm_raw" / f"batch_{i // 100:03d}.xml").write_bytes(xml)
            got = parse_cat(xml)
            how = "A"
            if not got:
                uids = get(c, ES, "post", data={"db": "nlmcatalog", "term": " OR ".join(f"{x}[nlmid]" for x in part),
                                                "retmax": 500, "retmode": "json", **C._ncbi_params()}
                           ).json()["esearchresult"].get("idlist", [])
                if uids:
                    xml = get(c, EF, "post", data={"db": "nlmcatalog", "id": ",".join(uids), "retmode": "xml",
                                                   **C._ncbi_params()}).content
                    got = parse_cat(xml)
                how = "B"
            if diag:
                n_b = sum(1 for v in got.values() if v["broad"])
                print(f"  [진단] 첫 묶음: 방식 {how} · 학술지 레코드 {len(got)}/{len(part)}종 · 주제 분류 있는 것 {n_b}종")
                if not n_b:
                    print("  [진단] 응답 앞부분:", xml[:600].decode("utf-8", "replace").replace("\n", " "))
                diag = False
            cat.update(got)
            for x in part:
                cat.setdefault(x, {"broad": []})
            print(f"\r  NLM Catalog {min(i + 100, len(nlm_ids))}/{len(nlm_ids)}", end="", flush=True)
        save(f_cat, cat)
        print()

    # ---- KCI 의약학 ISSN
    BASIC = ("수의학", "약학", "약리학", "생화학", "생리학", "해부학", "미생물학", "면역학")
    kci, kci_vet, kci_basic = set(), set(), set()
    with open(config.ROOT / "kci_med.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            field = r.get("학술지 연구분야") or ""
            if field.startswith("의약학"):
                for k in ("국제표준연속 간행물번호(전자식)", "국제표준연속 간행물번호(종이식)"):
                    if norm_issn(r.get(k)):
                        sub = field.split(" > ")[1] if " > " in field else ""
                        (kci_vet if sub == "수의학" else kci).add(norm_issn(r.get(k)))
                        if sub in BASIC:
                            kci_basic.add(norm_issn(r.get(k)))
    kci_all = kci | kci_vet

    def classify(store):
        k_, n_, b_, v_ = set(), set(), set(), set()
        kb_ = set()
        for pid, a in store.items():
            iss = {norm_issn(a.get("issn")), norm_issn(a.get("essn"))}
            if iss & kci:
                k_.add(pid)
                if not iss & kci_basic:
                    kb_.add(pid)
            elif iss & kci_vet:
                v_.add(pid)
            br = cat.get(a.get("nlm") or "", {}).get("broad", [])
            if any(is_health(h) for h in br):
                n_.add(pid)
            elif any(is_bio(h) for h in br):
                b_.add(pid)
        return k_, n_, b_, v_, kb_

    # ---- 결과 A: 추가 건수
    n = len(arts)
    a_k, a_n, a_b, a_v, a_kb = classify(arts)
    no_head = sum(1 for a in arts.values() if not cat.get(a.get("nlm") or "", {}).get("broad"))
    print(f"\n■ 1. 기준별 추가 건수 (MeSH 없는 국내 소속 {n:,}건 중)")
    for label, s in [("① KCI 의약학 (수의학 포함)", a_k | a_v), ("① KCI 의약학 (수의학 제외)", a_k), ("①' 기초의학·약학도 제외", a_kb), ("② NLM 보건의료 분야", a_n), ("② + 기초생명과학(경계)", a_n | a_b),
                     ("① 또는 ②", a_k | a_n)]:
        print(f"  {label:<22} {len(s):>8,}건  {len(s) / n * 100:5.1f}%")
    print(f"  (겹침 {len(a_k & a_n):,}건 · ①에만 {len(a_k - a_n):,}건 · ②에만 {len(a_n - a_k):,}건 · "
          f"NLM 분류 없는 학술지 논문 {no_head:,}건 · KCI 의약학 ISSN {len(kci_all):,}개, 그중 수의학 {len(kci_vet):,}개)")

    # ---- 결과 B: 정확도 검증 (정답지)
    t = truth
    hum = {p for p, v in t.items() if v["h"] == "사람"}
    t_k, t_n, t_b, t_v, t_kb = classify(t)
    print(f"\n■ 2. 정확도 검증 - MeSH 있는 국내 소속 논문 표본 {len(t):,}건 (사람 {len(hum):,} · "
          f"동물 {sum(v['h'] == '동물' for v in t.values()):,} · 기타 {sum(v['h'] == '기타' for v in t.values()):,})")
    print("  기준                     걸린 논문   정밀도(걸린 것 중 사람)   재현율(사람 중 걸린 것)")
    for label, s in [("① KCI 의약학 (수의학 포함)", t_k | t_v), ("① KCI 의약학 (수의학 제외)", t_k), ("①' 기초의학·약학도 제외", t_kb), ("② NLM 보건의료 분야", t_n), ("② + 기초생명과학(경계)", t_n | t_b),
                     ("① 또는 ②", t_k | t_n)]:
        if not s:
            print(f"  {label:<22} {0:>8,}건")
            continue
        hit = len(s & hum)
        an = sum(1 for p in s if t[p]["h"] == "동물")
        print(f"  {label:<22} {len(s):>8,}건   {hit / len(s) * 100:5.1f}% (동물 {an / len(s) * 100:4.1f}%)"
              f"            {hit / len(hum) * 100:5.1f}%")
    miss = collections.Counter(t[p]["j"] for p in hum - t_k - t_n)
    print("  ※ 사람 대상인데 두 기준 모두에서 빠진 학술지 상위 10:")
    for j, k in miss.most_common(10):
        print(f"     {k:>5,}  {j}")
    fp = collections.Counter(t[p]["j"] for p in (t_k | t_n) - hum)
    print("  ※ 기준에 걸렸지만 사람 대상이 아닌 논문이 많은 학술지 상위 10:")
    for j, k in fp.most_common(10):
        print(f"     {k:>5,}  {j}")

    # ---- 결과 C: 분류 목록·학술지·제목 표본
    head_cnt = collections.Counter(h for a in arts.values() for h in cat.get(a.get("nlm") or "", {}).get("broad", []))
    print("\n■ 3. 추가 대상의 NLM 주제 분류 상위 40 ([보건]=② 포함, [경계]=기초생명과학)")
    for h, k in head_cnt.most_common(40):
        print(f"  {'[보건]' if is_health(h) else ('[경계]' if is_bio(h) else '      ')} {k:>7,}  {h}")

    def top_j(ids, label, m):
        print(f"\n■ {label}")
        for j, k in collections.Counter(arts[p]["j"] for p in ids).most_common(m):
            print(f"  {k:>6,}  {j}")

    top_j(a_k - a_n, "4. ①에만 걸린 학술지 상위 (NLM 분류로는 못 잡는 국내지)", 15)
    top_j(set(arts) - a_k - a_n, "5. 어느 기준에도 안 걸린 학술지 상위 (빠지는 쪽)", 25)
    random.seed(7)
    pick = random.sample(sorted(a_k | a_n), min(30, len(a_k | a_n)))
    print("\n■ 6. ① 또는 ②로 추가될 논문 제목 무작위 30건 (사람 대상인지 눈으로 확인)")
    for p in pick:
        print(f"  - [{arts[p]['j'][:30]}] {arts[p]['t'][:110]}")
    print(f"\n(소요 {(time.time() - t0) / 60:.1f}분 · 중간 결과 {OUT})")


if __name__ == "__main__":
    main()

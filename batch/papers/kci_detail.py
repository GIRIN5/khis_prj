"""KCI 논문 상세 정보 받기 (Open API articleDetail) — 저자 키워드 · 저자 영문명 · 역할 · ORCID · 참고문헌 · 등재 구분 (12/28)

실행 (hdp-proto 폴더, 사무실 PC — KCI 에 등록한 IP 에서만 됨):
  .\\.venv\\Scripts\\python -m batch.papers.kci_detail sample            공개 논문 중 100편만 받아 채움률 확인 (약 3분)
  .\\.venv\\Scripts\\python -m batch.papers.kci_detail fetch             공개 논문 전체 받기 (중단 후 다시 실행하면 이어 받음)
  .\\.venv\\Scripts\\python -m batch.papers.kci_detail report            받은 파일 기준 채움률

 - 대상: 화면에 공개되는 논문 중 KCI 논문ID 가 있는 것 (KCI 논문 + PubMed 논문인데 KCI 에도 있는 것)
 - 원본만 data/papers_raw/kci_detail/논문ID.xml.gz 로 보관. DB 는 읽기만 함
 - 키는 .env 의 KCI_API_KEY. 응답 안에 키가 그대로 들어 있어 저장 전에 지움. 화면 · 오류 문구에도 내보내지 않음
"""
import argparse
import gzip
import os
import random
import re
import sys
import time

import defusedxml.ElementTree as ET
import httpx

from backend.core import config

URL = "https://open.kci.go.kr/po/openapi/openApiSearch.kci"
RAW = config.ROOT / "data" / "papers_raw" / "kci_detail"
WAIT = 1.0          # 요청 사이 1초 (기관 서버 부담 최소화)
STOP_AFTER = 5      # 연속 실패가 이만큼이면 멈춤
KO = re.compile("[가-힣]")


def targets():
    import psycopg
    with psycopg.connect(config.portal_dsn()) as c:
        rows = c.execute("""
            WITH pub AS (SELECT l.ltrt_sn, l.src_cd, l.src_idntf_no, l.etc_src_idntf_no_list e FROM hdp.rsch_ltrt l
                          WHERE l.rcntt_yn <> 'Y' AND EXISTS (SELECT 1 FROM hdp.rsch_datst_ltrt r WHERE r.ltrt_sn = l.ltrt_sn
                                AND r.jgmt_cd = '확인' AND coalesce(r.aprv_cd, '') <> '반려'))
            SELECT src_idntf_no, 'KCI' FROM pub WHERE src_cd = 'KCI'
            UNION SELECT substr(k, 5), 'PUBMED' FROM pub, unnest(e) k WHERE src_cd = 'PUBMED' AND k LIKE 'KCI:%'
            ORDER BY 1""").fetchall()
    return {r[0]: r[1] for r in rows if re.fullmatch(r"ART\d+", r[0] or "")}


def call(c, key, aid):
    """→ (응답에서 키를 지운 본문, 건수). 키가 든 주소가 오류 문구로 나가지 않게 종류만 알림"""
    for i in range(4):
        try:
            r = c.get(URL, params={"apiCode": "articleDetail", "key": key, "id": aid})
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}")
            body = re.sub(rb"<key>.*?</key>", b"<key/>", r.content, flags=re.S).replace(key.encode(), b"")
            out = ET.fromstring(body).find("outputData")
            total = out.findtext("result/total") if out is not None else None
            if total is None:
                msg = " ".join("".join(out.itertext()).split())[:200] if out is not None else "응답 모양이 다름"
                raise ValueError(msg or "결과 없음")
            return body, int(total)
        except ValueError:
            raise
        except Exception as e:  # noqa: BLE001
            why = str(e) if isinstance(e, RuntimeError) else type(e).__name__
            if i == 3:
                raise RuntimeError(why) from None
            time.sleep(2 ** (i + 1))


def fetch(ids):
    key = (os.getenv("KCI_API_KEY") or "").strip()
    if not key:
        sys.exit(".env 에 KCI_API_KEY 가 없습니다")
    RAW.mkdir(parents=True, exist_ok=True)
    todo = [a for a in ids if not (RAW / f"{a}.xml.gz").exists()]
    print(f"대상 {len(ids):,}편 · 이미 받음 {len(ids) - len(todo):,} · 받을 것 {len(todo):,} (Ctrl+C 로 멈춰도 이어 받음)")
    got = none = bad = run = 0
    t0 = time.time()
    with httpx.Client(timeout=60, headers={"User-Agent": "hdp-proto/1.0"}) as c:
        for n, aid in enumerate(todo, 1):
            try:
                body, total = call(c, key, aid)
                f = RAW / f"{aid}.xml.gz"
                tmp = f.with_suffix(".tmp")
                with gzip.open(tmp, "wb") as g:
                    g.write(body)
                tmp.replace(f)
                got += total > 0
                none += total == 0
                run = 0
            except (RuntimeError, ValueError) as e:
                bad += 1
                run += 1
                print(f"\n  ! {aid}: {e}")
                if run >= STOP_AFTER:
                    print("연속으로 실패해서 멈춥니다. 위 문구를 보여 주세요.")
                    break
            time.sleep(WAIT)
            if n % 10 == 0 or n == len(todo):
                print(f"\r  {n:,}/{len(todo):,} · {(time.time() - t0) / 60:.1f}분", end="", flush=True)
    print(f"\n받음 {got:,} · KCI 에 없음 {none:,} · 실패 {bad:,}")


def parse(body):
    """논문 1편 → 있는지 여부"""
    rec = ET.fromstring(body).find("outputData/record")
    if rec is None:
        return None
    j, a = rec.find("journalInfo"), rec.find("articleInfo")
    t = lambda p, x: ((p.findtext(x) if p is not None else "") or "").strip()  # noqa: E731
    kw = [(k.text or "").strip() for k in a.findall("keyword-group/keyword")]
    kw = [k for k in kw if k]
    au = a.findall("author-group/author")
    cc = a.find("citation-count")
    return {"kw": len(kw), "ko": sum(bool(KO.search(k)) for k in kw), "en": sum(not KO.search(k) for k in kw),
            "au": len(au), "orcid": sum(bool((u.get("orc-id") or "").strip()) for u in au),
            "eng": sum(bool(t(u, "name-eng")) for u in au),
            "role": sum(bool((u.get("author-division") or u.get("author-part") or "").strip()) for u in au),
            "ref": len(rec.findall("referenceInfo/reference")), "kci": bool(t(j, "kci-registration")),
            "foreign": bool(t(j, "foreign-registration")), "wos": bool(cc is not None and (cc.get("wos") or "").strip()),
            "wos1": bool(cc is not None and (cc.get("wos") or "0").strip() not in ("", "0")), "fwci": bool(t(a, "fwci"))}


def report(src):
    rows = {}
    for a in src:
        f = RAW / f"{a}.xml.gz"
        if f.exists():
            rows[a] = parse(gzip.open(f, "rb").read())
    for name, ok in (("전체", None), ("KCI 논문", "KCI"), ("PubMed 논문(KCI 에도 있음)", "PUBMED")):
        x = [r for a, r in rows.items() if r and (ok is None or src[a] == ok)]
        if not x:
            continue
        n, m = len(x), sum(r["au"] for r in x) or 1
        pc = lambda c, d: f"{c:,} ({int(1000 * c / d) / 10}%)"  # noqa: E731
        print(f"\n■ {name} {n:,}편 · 저자 {m:,}명")
        for lab, k in (("키워드", "kw"), ("  국문 키워드", "ko"), ("  영문 키워드", "en"), ("참고문헌", "ref"), ("KCI 등재 구분", "kci"),
                       ("해외 등재 구분", "foreign"), ("WOS 피인용(0 포함)", "wos"), ("WOS 피인용 1회 이상", "wos1"), ("FWCI", "fwci")):
            print(f"  {lab}: {pc(sum(bool(r[k]) for r in x), n)}")
        for lab, k in (("저자 영문명", "eng"), ("저자 역할", "role"), ("저자 ORCID", "orcid")):
            print(f"  {lab}(저자 기준): {pc(sum(r[k] for r in x), m)}")
        print(f"  키워드 있는 논문의 평균 개수: {sum(r['kw'] for r in x) / (sum(bool(r['kw']) for r in x) or 1):.1f}")
    print(f"\nKCI 에 없음: {sum(r is None for r in rows.values()):,}편")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["sample", "fetch", "report"])
    ap.add_argument("--n", type=int, default=100)
    a = ap.parse_args()
    src = targets()
    ids = sorted(src)
    if a.cmd == "sample":
        ids = sorted(random.Random(1228).sample(ids, min(a.n, len(ids))))
        src = {i: src[i] for i in ids}
    if a.cmd != "report":
        fetch(ids)
    report(src)


if __name__ == "__main__":
    main()

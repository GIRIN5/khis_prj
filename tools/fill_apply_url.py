"""신청 링크(외부 기관 사이트) 채우기 (11/24) — 1차 오픈 '데이터 신청은 기관 사이트로 링크' 전제

실행:  .\\.venv\\Scripts\\python -m tools.fill_apply_url            (미리 보기만 — DB 안 바뀜)
       .\\.venv\\Scripts\\python -m tools.fill_apply_url --apply    (반영)
되돌리기: .\\.venv\\Scripts\\python -m tools.fill_apply_url --undo  (이 도구가 넣은 창구 기본 주소만 지움)

규칙 (원천 값은 덮어쓰지 않음)
  1) 데이터셋별 신청 주소(meta.offering.access_url)가 있으면 그대로 씀
  2) 보빅 데이터는 데이터셋별 상세 화면으로 (11/24 보빅 사이트 확인)
       https://hcdl.mohw.go.kr/catalog/detail/Y/{테이블명}/{보빅 기관코드}  — 테이블명은 우리 설명의 '테이블명 …'
       · 비회원에게 보이는 70건(아래 HCDL_PUBLIC)만 상세 화면, 나머지는 그 기관의 카탈로그 목록(?instSpcd=)
       · 국립대병원 3곳 묶음(CDM 8건)은 기관을 하나로 정할 수 없어 카탈로그 목록
     → meta.offering.access_url 이 비어 있을 때만 넣고, 넣은 목록은 data/apply_url_fill_261124.json 에 남김(--undo 용)
  3) 그래도 없으면 창구(카탈로그) 기본 주소(meta.catalog.homepage_url) — API-02 access.url_source='창구 기본'
       · K-CURE 임상 / 공공 라이브러리 → K-CURE 포털 '임상 데이터 신청' / '공공 데이터 신청' 화면
       · 의데중 컨소시엄 → 컨소시엄 데이터의 원천 주소가 하나면 그 주소, 아니면 K-CURE 포털의 그 컨소시엄 소개 화면
  3) 원천 주소 끝의 오타 ')' 정리 (예: https://data.cnuh.co.kr/data/index.do))
주소는 모두 '유추' 값 — 의정원·창구 확인 전까지 확정값 아님
"""
import sys

import psycopg
from psycopg.rows import dict_row

from common import config

MARK = "fill_apply_url 11/24"
HCDL = "https://hcdl.mohw.go.kr/"
KC_CLC = "https://k-cure.mohw.go.kr/portal/dac/clc/inf/viewClcInfSummary.do"
KC_PUB = "https://k-cure.mohw.go.kr/portal/dac/clc/pub/viewPubInfSummary.do"
MDC = "https://k-cure.mohw.go.kr/portal/pfm/kif/dat/viewPfmKifDat.do"
KC_CON = {"고려": "con1/viewPfmKifConKor", "부산": "con2/viewPfmKifConBu", "삼성": "con3/viewPfmKifConSam", "서울대": "con4/viewPfmKifConSnu",
          "서울성모": "con5/viewPfmKifConSung", "세브란스": "con6/viewPfmKifConSeb", "한림": "con7/viewPfmKifConHan"}
HCDL_INST = {"건강보험심사평가원": "H0002", "국민건강보험공단": "H0001", "국립암센터": "H0003", "질병관리청": "H0004",
             "국민건강보험공단 일산병원": "H0005", "국립중앙의료원": "H0006", "국립장기조직 혈액관리원": "H0007", "국립장기조직혈액관리원": "H0007",
             "국립재활원": "H0008", "국가데이터처": "H0009", "병무청": "H0014"}
# 보빅 데이터 카탈로그 조회(비회원) 11/24 — 기관별 데이터셋 상세 화면이 열리는 테이블
HCDL_PUBLIC = set("""DTH MMA_BASE MMA_BYPJ HN17_ALL HN18_ALL HN19_ALL HN20_ALL HN21_ALL HN22_ALL HN23_ALL HN24_ALL TBDONR TBTRNS
 DSSICD DSSINF TWJHC200 TWJHC300 TWJHC400 TWJHC530 CANCER CSP DCC DCM DPC DRL DST D_OBJ D_SCR1 D_SCR2 D_SCR3 TCS TRT
 BFC G1EQ G1E_OBJ INST TG_DTH FT_CRE_BODY_VTSG FT_CRE_DGNS FT_CRE_LAB_EXM FT_CRE_PTH_EXM FT_CRE_RDTR FT_CRE_SRGR FT_CRE_TDH_EXM
 FT_CRE_VIST LT_CRE_PT""".split())
FILL_LOG = __import__("pathlib").Path(__file__).resolve().parent.parent / "data" / "apply_url_fill_261124.json"


def hcdl_rows(c):
    """보빅 데이터: 설명의 '테이블명 XXX' 로 보빅 상세 주소를 만든다"""
    import re
    out = []
    for r in c.execute("""SELECT o.offering_id, o.offering_cd, s.title, s.org_nm, s.description_txt FROM meta.offering o
                          JOIN srch.search_doc s USING (offering_id) WHERE s.channel_cd='보빅' AND coalesce(o.access_url,'')=''
                          ORDER BY o.offering_cd""").fetchall():
        m = re.search(r"테이블명\s+([A-Za-z0-9_]+)", r["description_txt"] or "")
        tbl, inst = (m.group(1) if m else None), HCDL_INST.get(r["org_nm"] or "")
        if tbl and inst and tbl in HCDL_PUBLIC:
            url, how = f"https://hcdl.mohw.go.kr/catalog/detail/Y/{tbl}/{inst}", "데이터셋 상세"
        elif inst:
            url, how = f"https://hcdl.mohw.go.kr/static/cat/catalogList?instSpcd={inst}", "기관 카탈로그 목록(비회원 비공개)"
        else:
            url, how = "https://hcdl.mohw.go.kr/static/cat/catalogList", "카탈로그 목록(여러 기관 묶음)"
        out.append({**r, "url": url, "how": how, "tbl": tbl})
    return out


def proposal(c):
    cats = c.execute("""SELECT c.catalog_id, c.catalog_cd, c.title, c.channel_cd, c.homepage_url,
                               count(o.offering_id) n, count(o.offering_id) FILTER (WHERE coalesce(o.access_url,'') <> '') with_url,
                               array_agg(DISTINCT rtrim(o.access_url, ')')) FILTER (WHERE coalesce(o.access_url,'') <> '') urls
                        FROM meta.catalog c JOIN meta.offering o USING (catalog_id)
                        JOIN meta.dataset d ON d.dataset_id = o.dataset_id AND d.lifecycle_cd = '운영'
                        GROUP BY 1,2,3,4,5 ORDER BY c.channel_cd, c.title""").fetchall()
    out = []
    for x in cats:
        t, ch, urls = x["title"] or "", x["channel_cd"], x["urls"] or []
        if ch == "보빅":
            new, why = HCDL + "static/cat/catalogList", "보빅 카탈로그 목록 (데이터셋별 주소를 못 만든 경우만)"
        elif ch == "K-CURE" and "공공" in t:
            new, why = KC_PUB, "K-CURE 공공 라이브러리 화면 (원천 주소)"
        elif ch == "K-CURE":
            new, why = KC_CLC, "K-CURE 임상 라이브러리 화면 (원천 주소)"
        elif ch == "의데중" and len(urls) == 1:
            new, why = urls[0], "컨소시엄 데이터의 원천 주소가 하나"
        elif ch == "의데중":
            k = next((k for k in KC_CON if k in t), None)
            new, why = (f"https://k-cure.mohw.go.kr/portal/pfm/kif/{KC_CON[k]}.do", f"원천 주소 {len(urls)}개 — K-CURE 포털의 {k} 컨소시엄 화면") if k \
                else (MDC, f"원천 주소 {len(urls)}개 — 의료데이터 중심병원 안내 화면")
        else:
            new, why = None, "창구 기본 주소 없음 (데이터셋별 주소만)"
        out.append({**x, "new": new if not x["homepage_url"] else None, "why": why})
    return out


def main():
    apply, undo = "--apply" in sys.argv, "--undo" in sys.argv
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        if undo:
            n = c.execute("UPDATE meta.catalog SET homepage_url=NULL, updated_at=now() WHERE homepage_url IS NOT NULL AND description_txt LIKE %s",
                          (f"%[{MARK}]%",)).rowcount
            c.execute("UPDATE meta.catalog SET description_txt = nullif(trim(replace(description_txt, %s::text, '')), '') WHERE description_txt LIKE %s",
                      (f"[{MARK}]", f"%[{MARK}]%"))
            m = 0
            if FILL_LOG.exists():
                import json
                for x in json.loads(FILL_LOG.read_text(encoding="utf-8")):
                    m += c.execute("UPDATE meta.offering SET access_url=NULL WHERE offering_id=%s AND access_url=%s", (x["offering_id"], x["url"])).rowcount
            c.commit(); print(f"창구 기본 주소 {n}건 · 보빅 데이터셋 주소 {m}건 지움"); return
        typo = c.execute("SELECT count(*) n FROM meta.offering WHERE access_url LIKE '%)'").fetchone()["n"]
        hc = hcdl_rows(c)
        rows = proposal(c)
        before = after = total = 0
        print(f"{'창구':<6} {'카탈로그':<34} {'데이터':>4} {'원천주소':>6} → 창구 기본 주소")
        for r in rows:
            total += r["n"]; before += r["with_url"]
            base = r["homepage_url"] or r["new"]
            after += r["n"] if base else r["with_url"]
            print(f"{r['channel_cd'] or '-':<6} {r['title'][:34]:<34} {r['n']:>4} {r['with_url']:>6} → "
                  f"{'(이미 있음) ' + r['homepage_url'] if r['homepage_url'] else (r['new'] or '-')}  ※ {r['why']}")
        from collections import Counter
        print(f"\n보빅 데이터셋별 주소 {len(hc)}건: " + " · ".join(f"{k} {v}" for k, v in Counter(x['how'] for x in hc).items()))
        for x in hc[:5]:
            print(f"   {x['offering_cd']} {x['title'][:20]} → {x['url']}")
        print(f"\n신청 링크가 있는 데이터: 지금 {before} / {total} → 반영 후 {after} / {total}  (원천 주소 끝 ')' 오타 {typo}건 정리)")
        if not apply:
            print("미리 보기입니다. 반영하려면 --apply"); return
        c.execute("UPDATE meta.offering SET access_url = rtrim(access_url, ')') WHERE access_url LIKE '%)'")
        import json
        for x in hc:
            c.execute("UPDATE meta.offering SET access_url=%s WHERE offering_id=%s AND coalesce(access_url,'')=''", (x["url"], x["offering_id"]))
        FILL_LOG.write_text(json.dumps([{"offering_id": x["offering_id"], "offering_cd": x["offering_cd"], "url": x["url"], "how": x["how"]} for x in hc],
                                       ensure_ascii=False, indent=1), encoding="utf-8")
        for r in rows:
            if r["new"]:
                c.execute("""UPDATE meta.catalog SET homepage_url=%s, updated_at=now(),
                             description_txt = concat_ws(' ', description_txt, %s::text) WHERE catalog_id=%s""",
                          (r["new"], f"[{MARK}]", r["catalog_id"]))
        c.commit()
        print("반영했습니다. 되돌리려면 --undo")


if __name__ == "__main__":
    main()

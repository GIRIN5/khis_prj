"""KCI 검색식(k1)에 걸린 논문을 연구정보(rsch)에 후보로 넣기 (11/19)

실행 (hdp-proto 폴더, batch.papers.kci_match 를 돌린 뒤):
  .\\.venv\\Scripts\\python -m batch.papers.kci_load_rsch            미리보기 — 무엇이 몇 건 들어갈지 세기만 하고 DB는 그대로
  .\\.venv\\Scripts\\python -m batch.papers.kci_load_rsch --apply    실제로 넣기

넣는 것
  - rsch.search_query    : 검색식 벌 'k1' · 출처 KCI — 대상 데이터셋 · 배분 규칙은 같은 코드의 PubMed 검색식(v2c)과 같음
  - rsch.document        : 걸린 KCI 논문. 같은 논문이 이미 있으면(PubMed 등) 새 행을 만들지 않고 '다른 출처 키'에 KCI:논문ID 를 붙임
                           같은 논문 판정: ① DOI 같음 ② 영문 제목(영숫자만 비교) + 발행연도 같음
  - rsch.document_author : 새로 넣은 KCI 논문의 저자 (국문 이름 · 소속 원문)
  - rsch.dataset_document: 논문 × 데이터셋 연결, 판정은 '미검수' (규칙 → AI 판정은 다음 단계)
                           배분: 배분 규칙이 있는 검색식(국건영 연도판 · 건보 · K-CURE)은 PubMed와 같은 규칙을 국 · 영문 제목 · 초록에 적용
                           이미 있는 연결(PubMed로 들어와 판정 · 승인된 것 포함)은 건드리지 않음
여러 번 실행해도 결과가 같음 (이미 있는 행은 건너뜀). kci 영역은 읽기만 함
"""
import re
import sys
from collections import Counter, defaultdict

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from backend.core import config
from batch.papers import kci_match as K
from batch.papers import kci_query_rules as SP

LANG = {"한국어": "ko", "영어": "en", "일본어": "ja", "중국어": "zh", "독일어": "de", "프랑스어": "fr", "kor": "ko", "ko": "ko", "eng": "en", "en": "en", "jpn": "ja", "chi": "zh", "zho": "zh", "ger": "de", "fre": "fr", "spa": "es"}
NT = lambda s: re.sub(r"[^0-9a-z]", "", (s or "").lower())  # noqa: E731


def rules():
    """PubMed 검색식과 같은 배분 규칙 (batch.papers.pubmed_match.RULES)"""
    try:
        from batch.papers.pubmed_match import RULES
        return RULES
    except Exception as e:  # noqa: BLE001
        print(f"  ! 배분 규칙을 불러오지 못함 ({e}) — 규칙 대상 검색식은 대상 제공 전체에 연결")
        return {}


def main(apply=False):
    dsn = config.portal_dsn() if config else __import__("os").environ["KQ_DSN"]
    R = rules()
    n = Counter()
    with psycopg.connect(dsn, row_factory=dict_row) as c:
        q = lambda s, a=None: c.execute(s, a).fetchall()  # noqa: E731
        hits = q("SELECT query_cd, article_id FROM kci.kci_query_hit WHERE set_cd = %s", (SP.SET_CD,))
        if not hits:
            print("kci.kci_query_hit 에 결과가 없음 — 먼저 batch.papers.kci_match 를 돌려 주세요"); return
        base = {r["query_cd"]: r for r in q("""SELECT srch_cnd_cd query_cd, srch_cnd_cn query_txt, rul_inpt_cn spec_json, datst_sn_list dataset_ids, aprt_rul_cd alloc_rule_cd, jgmt_crtr_cn criteria_txt
                                                FROM hdp.rsch_srch_cnd WHERE srch_cnd_bndl_cd = %s AND src_cd = 'PUBMED'""", (SP.BASE_SET,))}
        off = {r["offering_cd"]: r for r in q("SELECT pvsn_sn offering_id, pvsn_cd offering_cd, datst_sn dataset_id FROM hdp.mtdt_pvsn")}
        print(f"■ 걸린 결과 {len(hits):,}건 (검색식 {len({h['query_cd'] for h in hits})}개 · 논문 {len({h['article_id'] for h in hits}):,}편)")

        # 1) 검색식 벌 k1
        cnt = Counter(h["query_cd"] for h in hits)
        qid = {}
        for code, b in base.items():
            _, _, _, txt, _ = K.build(code, b["query_txt"])
            spec = dict(b["spec_json"] or {}) | {"kci_from": SP.BASE_SET, "health_only": code in SP.HEALTH_ONLY}
            if apply:
                r = c.execute("""INSERT INTO hdp.rsch_srch_cnd (srch_cnd_cd, srch_cnd_bndl_cd, src_cd, wrt_mnbd_cd, datst_sn_list, srch_cnd_cn, rul_inpt_cn,
                                        aprt_rul_cd, jgmt_crtr_cn, clct_bgng_yr, srch_nocs, excn_dt, use_yn)
                                 VALUES (%s,%s,'KCI','포털',%s,%s,%s,%s,%s,(%s)::text,%s, now(), CASE (TRUE)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END)
                                 ON CONFLICT (srch_cnd_bndl_cd, src_cd, srch_cnd_cd) DO UPDATE
                                 SET srch_cnd_cn = EXCLUDED.srch_cnd_cn, rul_inpt_cn = EXCLUDED.rul_inpt_cn, srch_nocs = EXCLUDED.srch_nocs, excn_dt = now()
                                 RETURNING srch_cnd_sn query_id""",
                              (code, SP.SET_CD, b["dataset_ids"], txt, Jsonb(spec), b["alloc_rule_cd"], b["criteria_txt"],
                               SP.MIN_YEAR, cnt.get(code, 0))).fetchone()
                qid[code] = r["query_id"]
            n["검색식"] += 1

        # 2) 문서
        ids = sorted({h["article_id"] for h in hits})
        arts = {r["article_id"]: r for r in q("""SELECT article_id, title, title_en, abstract, abstract_en, journal_name, pub_year, doi, url, language
                                                 FROM kci.kci_article WHERE article_id = ANY(%s)""", (ids,))}
        auth = defaultdict(list)
        for r in q("SELECT article_id, seq, name, affiliation FROM kci.kci_author WHERE article_id = ANY(%s) ORDER BY article_id, seq", (ids,)):
            auth[r["article_id"]].append(r)
        doc = {r["source_key"]: r["document_id"] for r in q("SELECT src_idntf_no source_key, ltrt_sn document_id FROM hdp.rsch_ltrt WHERE src_cd = 'KCI'")}
        for r in q("SELECT ltrt_sn document_id, k FROM hdp.rsch_ltrt, unnest(etc_src_idntf_no_list) k WHERE k LIKE 'KCI:%%'"):
            doc.setdefault(r["k"][4:], r["document_id"])
        by_doi = {r["d"]: r["document_id"] for r in q("SELECT lower(doi_no) d, ltrt_sn document_id FROM hdp.rsch_ltrt WHERE doi_no IS NOT NULL")}
        by_title = {}
        for r in q("SELECT ltrt_sn document_id, (pblcn_yr)::int pub_yr, coalesce(eng_ttl, ttl) t FROM hdp.rsch_ltrt WHERE (pblcn_yr)::int >= %s", (SP.MIN_YEAR - 1,)):
            k = NT(r["t"])
            if len(k) > 20:
                by_title.setdefault((k, r["pub_yr"]), r["document_id"])
        for aid in ids:
            a = arts.get(aid)
            if not a:
                n["KCI 원본 없음"] += 1; continue
            if aid in doc:
                n["문서 이미 있음"] += 1; continue
            doi = (a["doi"] or "").strip() or None
            same = by_doi.get(doi.lower()) if doi else None
            how = "DOI"
            if not same and len(NT(a["title_en"])) > 20:
                same, how = by_title.get((NT(a["title_en"]), a["pub_year"])), "영문 제목 + 연도"
            if same:
                if apply:
                    c.execute("""UPDATE hdp.rsch_ltrt SET etc_src_idntf_no_list = array_append(coalesce(etc_src_idntf_no_list, '{}'), %s),
                                        eng_ttl = coalesce(eng_ttl, %s)
                                 WHERE ltrt_sn = %s AND NOT (%s = ANY(coalesce(etc_src_idntf_no_list, '{}')))""",
                              (f"KCI:{aid}", a["title_en"], same, f"KCI:{aid}"))
                doc[aid] = same
                n[f"같은 논문 합침 ({how})"] += 1
                continue
            if apply:
                did = c.execute("""INSERT INTO hdp.rsch_ltrt (src_cd, src_idntf_no, doc_type_cd, ttl, eng_ttl, abst_cn, ispl_nm, pblcn_yr,
                                          doi_no, url_addr, lang_cd, aut_cnt)
                                   VALUES ('KCI', %s, '논문', %s, %s, %s, %s, (%s)::text, %s, %s, %s, %s) RETURNING ltrt_sn document_id""",
                                (aid, a["title"] or a["title_en"] or "(제목 없음)", a["title_en"], a["abstract"] or a["abstract_en"],
                                 a["journal_name"], a["pub_year"], doi, a["url"], LANG.get((a["language"] or "").lower()),
                                 len(auth[aid]) or None)).fetchone()["document_id"]
                for u in auth[aid]:
                    c.execute("""INSERT INTO hdp.rsch_ltrt_aut (ltrt_sn, aut_seq, whol_nm, ogdp_cn)
                                 VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""", (did, u["seq"], u["name"], u["affiliation"]))
            else:
                did = -len(doc) - 1
            doc[aid] = did
            if doi: by_doi[doi.lower()] = did
            k = NT(a["title_en"])
            if len(k) > 20: by_title.setdefault((k, a["pub_year"]), did)
            n["KCI 논문 새로 추가"] += 1
            n["저자 추가"] += len(auth[aid])

        # 3) 연결 (미검수)
        exist = {(r["dataset_id"], r["document_id"]) for r in q("SELECT datst_sn dataset_id, ltrt_sn document_id FROM hdp.rsch_datst_ltrt")}
        for h in hits:
            code, aid = h["query_cd"], h["article_id"]
            b, did, a = base.get(code), doc.get(aid), arts.get(aid)
            if not (b and did and a):
                continue
            offs_all = [o for o in (b["spec_json"] or {}).get("offerings", []) if o in off]
            rule = R.get(b["alloc_rule_cd"] or "")
            if rule:
                art = {"title": f'{a["title"] or ""} {a["title_en"] or ""}', "abstract": f'{a["abstract"] or ""} {a["abstract_en"] or ""}',
                       "affiliations": " | ".join(u["affiliation"] or "" for u in auth[aid])}
                offs = [o for o in rule(art) if o in off] or offs_all
            else:
                offs = offs_all
            specific = len(offs_all) > 1 and len(offs) < len(offs_all)
            for o in sorted(set(offs)):
                key = (off[o]["dataset_id"], did)
                if key in exist:
                    n["연결 이미 있음 (PubMed 판정 등 그대로)"] += 1; continue
                exist.add(key)
                if apply:
                    c.execute("""INSERT INTO hdp.rsch_datst_ltrt (datst_sn, ltrt_sn, srch_cnd_sn, lnkg_level_cd, pvsn_sn, jgmt_cd, memo_cn)
                                 VALUES (%s,%s,%s,%s,%s,'미검수',%s) ON CONFLICT (datst_sn, ltrt_sn) DO NOTHING""",
                              (key[0], did, qid.get(code), "제공" if specific else "계열", off[o]["offering_id"] if specific else None,
                               f"KCI 검색식 {SP.SET_CD} 후보"))
                n["연결 추가 (미검수)"] += 1
        if apply:
            c.commit()
        else:
            c.rollback()
    print("■ " + ("적재 완료" if apply else "미리보기 (DB 변경 없음 — 넣으려면 --apply)"))
    for k, v in n.items():
        print(f"  {k}: {v:,}")


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)

"""v0.3 초기 적재 — PubMed 논문 검색 · 판정 시범(11/17, 검색식 벌 v2c) 결과를 연구정보(rsch)에 넣기

실행 (hdp-proto 폴더, v0.3 전환 뒤, 인터넷 불필요):
  .\\.venv\\Scripts\\python -m batch.papers.pubmed_load_rsch

넣는 것
  - rsch.search_query : 검색식 벌 'v2c' (규칙으로 만든 검색식 + v1 유지분) — 대상 데이터셋 · 규칙 입력(spec) · 기간
  - rsch.document     : v2c 검색으로 찾은 논문 (제목 · 초록 · 학술지 · 연도 · DOI). 이미 있는 PMID(의정원 1,923편)는 그대로 둠
                        12/4 부터 논문 정보 · 저자는 pmd(PubMed 원본)에서 — pmd 에 없으면 먼저 받아 넣음 (pubmed_fetch.fill_ids)
  - rsch.document_author : pmd 저자를 바로 넣음 (저자가 없는 PubMed 문서 전체)
                        DOI가 다른 문서와 같으면 새 행을 만들지 않고 그 문서의 '다른 출처 키'에 PMID를 붙임 (11/17 #10 · #12)
  - rsch.dataset_document : 논문 × 데이터셋 연결과 판정
        규칙 판정(batch.papers.judge_rules) → 확인 / 제외 / 검토
        규칙이 '검토'로 남긴 것 → AI 판정 결과(cache/ai_judge_v2c.json, 11/17 전체 실행) — 확인 / 제외 / 보류
        판정 규칙 대상이 아닌 검색식(병원 소속 기반 등) → 미검수
        의정원이 이미 판정한 (데이터셋, 논문)은 덮어쓰지 않음
        승인(approval)은 비워 둠 → 화면 공개는 담당자 승인 뒤 (공개 조건: 판정 확인 AND 승인)
  여러 번 실행해도 결과가 같음 (이미 있는 행은 건너뜀)
"""
import csv
import json
from collections import Counter, defaultdict

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from backend.core import config
from batch.papers import pubmed_fetch as PF
from batch.papers import pubmed_match as T
from batch.papers.judge_rules import judge
from batch.papers.pubmed_query_rules import S

SET = "v2c"


def main():
    out = T.OUT / SET
    arts = json.loads((T.CACHE / "articles.json").read_text(encoding="utf-8"))
    with psycopg.connect(config.portal_dsn()) as _c:
        ai = T.ai_cache(_c, SET)                  # 파일이 없으면 DB 의 AI 판정으로 복원 (12/4)
    _, rule_log = T.build_v2(prox=True, strict=True)          # 저장된 건수만 사용 (새 조회 없음)
    generic = frozenset(r["term"].lower() for r in rule_log if r["kind"] in ("이름", "이름(파생)") and "한국 조건" in r["decision"])
    spec = {d["code"]: d for d in S}
    log_of = defaultdict(list)
    for r in rule_log:
        if r.get("code"):
            log_of[r["code"]].append(r)

    conn = psycopg.connect(config.dsn(config.PORTAL_DB), row_factory=dict_row)
    off = {r["offering_cd"]: r for r in conn.execute("SELECT pvsn_sn offering_id, pvsn_cd offering_cd, datst_sn dataset_id FROM hdp.mtdt_pvsn")}
    n = Counter()

    # 1) 검색식 벌 v2c
    qid = {}
    with open(out / "queries.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            offs = [o for o in r["offerings"].split(";") if o]
            dss = sorted({off[o]["dataset_id"] for o in offs if o in off})
            sp = spec.get(r["query_cd"])
            row = conn.execute("""
                INSERT INTO hdp.rsch_srch_cnd (srch_cnd_cd, srch_cnd_bndl_cd, src_cd, wrt_mnbd_cd, datst_sn_list, srch_cnd_cn, rul_inpt_cn, rul_jgmt_cn,
                       aprt_rul_cd, jgmt_crtr_cn, clct_bgng_yr, clct_end_yr, use_yn)
                VALUES (%s,%s,'PUBMED','포털',%s,%s,%s,%s,%s,%s,(%s)::text,(%s)::text,CASE (TRUE)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END)
                ON CONFLICT (srch_cnd_bndl_cd, src_cd, srch_cnd_cd) DO UPDATE SET srch_cnd_cn = EXCLUDED.srch_cnd_cn
                RETURNING srch_cnd_sn query_id""",
                (r["query_cd"], SET, dss, r["query"],
                 Jsonb({k: sp[k] for k in ("names", "acr", "ctx", "extra", "exclude", "note") if k in sp} | {"offerings": offs}) if sp else Jsonb({"offerings": offs, "note": r.get("note")}),
                 Jsonb(log_of.get(r["query_cd"])) if log_of.get(r["query_cd"]) else None,
                 r.get("rule") or None, (sp or {}).get("note"), T.YEAR_FROM, T.YEAR_TO)).fetchone()
            qid[r["query_cd"]] = row["query_id"]
            n["검색식"] += 1
    # 의정원 검색식 벌은 지금 쓰는 벌이 아니므로 사용 여부를 끔 (기록은 남김)
    conn.execute("UPDATE hdp.rsch_srch_cnd SET use_yn = CASE ((srch_cnd_bndl_cd = %s))::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END WHERE src_cd = 'PUBMED'", (SET,))

    # 2) 문서
    pairs = defaultdict(set)
    with open(out / "ours.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            pairs[(r["query_cd"], r["pmid"])].add(r["offering_cd"])
    # 12/4 — 논문 정보는 pmd(PubMed 원본)에서: 연결할 논문이 pmd 에 없으면 먼저 받아 넣고, 제목 · 초록 등은 pmd 값으로 (저자도 아래에서 pmd 로)
    need = sorted({p for _, p in pairs})
    PF.fill_ids(need, "load")
    arts.update(PF.articles_from_pmd(conn, need))
    doc = {r["source_key"]: r["document_id"] for r in conn.execute("SELECT src_idntf_no source_key, ltrt_sn document_id FROM hdp.rsch_ltrt WHERE src_cd='PUBMED'")}
    by_doi = {r["d"]: r["document_id"] for r in conn.execute("SELECT lower(doi_no) d, ltrt_sn document_id FROM hdp.rsch_ltrt WHERE doi_no IS NOT NULL")}
    for pmid in sorted({p for _, p in pairs}):
        if pmid in doc:
            continue
        a = arts.get(pmid)
        if not a:
            n["논문 정보 없음"] += 1
            continue
        doi = (a.get("doi") or "").strip() or None
        if doi and doi.lower() in by_doi:          # 같은 DOI = 같은 문서 → 다른 출처 키로
            did = by_doi[doi.lower()]
            conn.execute("UPDATE hdp.rsch_ltrt SET etc_src_idntf_no_list = array_append(coalesce(etc_src_idntf_no_list,'{}'), %s) WHERE ltrt_sn=%s AND NOT (%s = ANY(coalesce(etc_src_idntf_no_list,'{}')))",
                         (f"PUBMED:{pmid}", did, f"PUBMED:{pmid}"))
            doc[pmid] = did
            n["DOI 같아 합침"] += 1
            continue
        yr = int(a["year"]) if str(a.get("year") or "").isdigit() else None
        did = conn.execute("""INSERT INTO hdp.rsch_ltrt (src_cd, src_idntf_no, doc_type_cd, ttl, abst_cn, ispl_nm, pblcn_yr, doi_no, url_addr)
                              VALUES ('PUBMED',%s,'논문',%s,%s,%s,(%s)::text,%s,%s) RETURNING ltrt_sn document_id""",
                           (pmid, a.get("title") or "(제목 없음)", a.get("abstract"), a.get("journal"), yr, doi,
                            f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/")).fetchone()["document_id"]
        doc[pmid] = did
        if doi:
            by_doi[doi.lower()] = did
        n["문서 추가"] += 1

    # 2-b) 저자 — pmd 에서 바로 (예전엔 나중에 batch.papers.researchers 가 채움 → pmd 에 없던 논문은 비었음)
    k = conn.execute("""INSERT INTO hdp.rsch_ltrt_aut (ltrt_sn, aut_seq, whol_nm, aut_abbr_nm, orcid_no, ogdp_cn)
        SELECT d.ltrt_sn, a.seq, coalesce(nullif(trim(coalesce(a.fore_name,'') || ' ' || coalesce(a.last_name,'')), ''), a.collective),
               nullif(trim(coalesce(a.last_name,'') || ' ' || coalesce(a.initials,'')), ''), left(a.orcid, 19), a.affiliations[1]
          FROM hdp.rsch_ltrt d JOIN pmd.pmd_author a ON a.pmid = d.src_idntf_no AND coalesce(a.role, '저자') = '저자'
         WHERE d.src_cd = 'PUBMED' AND NOT EXISTS (SELECT 1 FROM hdp.rsch_ltrt_aut x WHERE x.ltrt_sn = d.ltrt_sn)
        ON CONFLICT DO NOTHING""").rowcount
    n["저자 행 추가 (pmd)"] += k
    # 2-c) 저자 키워드 — pmd 에서 (예전엔 옮기지 않아 화면용 논문 표의 키워드가 비어 있었음, 12/29). 빈 칸만 채움
    k = conn.execute("""UPDATE hdp.rsch_ltrt d SET kywd_list = x.k
          FROM (SELECT pmid, array_agg(keyword ORDER BY seq) k FROM pmd.pmd_keyword GROUP BY pmid) x
         WHERE d.src_cd = 'PUBMED' AND d.src_idntf_no = x.pmid AND coalesce(cardinality(d.kywd_list), 0) = 0""").rowcount
    n["키워드 채움 (pmd)"] += k
    conn.execute("""UPDATE hdp.rsch_ltrt d SET aut_cnt = x.n FROM (SELECT ltrt_sn document_id, count(*) n FROM hdp.rsch_ltrt_aut GROUP BY 1) x
                     WHERE x.document_id = d.ltrt_sn AND d.aut_cnt IS DISTINCT FROM x.n AND d.src_cd = 'PUBMED'""")

    # 3) 연결 · 판정
    offs_of_query = defaultdict(set)
    for (q, _), offs in pairs.items():
        offs_of_query[q] |= offs
    for (q, pmid), offs in sorted(pairs.items()):
        did = doc.get(pmid)
        if not did:
            continue
        a = arts.get(pmid, {})
        if q in spec:
            v, why, ev = judge(q, a.get("title", ""), a.get("abstract", ""), generic)
            by, model = "규칙", None
            if v == "검토":
                x = ai.get(f"{q}|{pmid}")
                if x and x[0] in ("확인", "제외", "보류"):
                    v, ev, model, by, why = x[0], x[1], x[2], "AI", "규칙 검토 → AI 판정"
                else:
                    v = "미검수"
        else:
            v, why, ev, by, model = "미검수", "판정 규칙 대상 아님 (소속 기반 검색식)", None, None, None
        specific = len(offs_of_query[q]) > 1 and len(offs) < len(offs_of_query[q])
        for o in sorted(offs):
            if o not in off:
                continue
            r = conn.execute("""
                INSERT INTO hdp.rsch_datst_ltrt (datst_sn, ltrt_sn, srch_cnd_sn, lnkg_level_cd, pvsn_sn, jgmt_cd, jgmt_mnbd_cd,
                       jgmt_rsn_cn, bss_cn, jgmt_mdl_nm, jgmt_dt)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, CASE WHEN %s::text IS NULL THEN NULL ELSE now() END)
                ON CONFLICT (datst_sn, ltrt_sn) DO NOTHING""",
                (off[o]["dataset_id"], did, qid.get(q), "제공" if specific else "계열", off[o]["offering_id"] if specific else None,
                 v, by, (why or "")[:200] or None, ev or None, model, by))
            n[f"연결 {v}" if r.rowcount else "연결 이미 있음(의정원 판정 등)"] += 1

    # 3-b) AI 판정을 다시 했으면(pubmed_ai_judge --all --redo) 이미 있는 연결도 새 판정으로 (12/4)
    #      대상: 판정 주체가 AI 이거나 규칙 '검토'로 미검수인 연결, 담당자 승인 · 반려가 없는 것만 (사람 · 의정원 판정은 그대로)
    for key, x in ai.items():
        q, pmid = key.split("|", 1)
        if not x or x[0] not in ("확인", "제외", "보류") or q not in qid or pmid not in doc:
            continue
        r = conn.execute("""UPDATE hdp.rsch_datst_ltrt SET jgmt_cd=%s, bss_cn=%s, jgmt_mdl_nm=%s, jgmt_mnbd_cd='AI',
                                   jgmt_rsn_cn='규칙 검토 → AI 판정', jgmt_dt=now()
                             WHERE ltrt_sn=%s AND srch_cnd_sn=%s AND aprv_cd IS NULL
                               AND (jgmt_mnbd_cd = 'AI' OR (coalesce(jgmt_mnbd_cd, '규칙') = '규칙' AND jgmt_cd = '미검수'))
                               AND (jgmt_cd, coalesce(jgmt_mdl_nm, '')) IS DISTINCT FROM (%s, %s)""",
                         (x[0], x[1] or None, x[2] or None, doc[pmid], qid[q], x[0], x[2] or ""))
        if r.rowcount:
            n[f"AI 판정 갱신 → {x[0]}"] += r.rowcount
    conn.commit()
    T.log("v0.3 논문 초기 적재 (검색식 벌 v2c)")
    for k, c in sorted(n.items()):
        T.log(f"  {k}: {c:,}")
    for r in conn.execute("""SELECT jgmt_mnbd_cd judged_by_cd, jgmt_cd verdict_cd, count(*) n FROM hdp.rsch_datst_ltrt GROUP BY 1,2 ORDER BY 1,2"""):
        T.log(f"  [전체] {r['judged_by_cd'] or '-'} · {r['verdict_cd']}: {r['n']:,}")


if __name__ == "__main__":
    main()

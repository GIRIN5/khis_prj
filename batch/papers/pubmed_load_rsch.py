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
    off = {r["offering_cd"]: r for r in conn.execute("SELECT offering_id, offering_cd, dataset_id FROM meta.offering")}
    n = Counter()

    # 1) 검색식 벌 v2c
    qid = {}
    with open(out / "queries.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            offs = [o for o in r["offerings"].split(";") if o]
            dss = sorted({off[o]["dataset_id"] for o in offs if o in off})
            sp = spec.get(r["query_cd"])
            row = conn.execute("""
                INSERT INTO rsch.search_query (query_cd, query_set_cd, source_cd, author_cd, dataset_ids, query_txt, spec_json, build_log,
                       alloc_rule_cd, criteria_txt, period_from_yr, period_to_yr, is_active)
                VALUES (%s,%s,'PUBMED','포털',%s,%s,%s,%s,%s,%s,%s,%s,TRUE)
                ON CONFLICT (query_set_cd, source_cd, query_cd) DO UPDATE SET query_txt = EXCLUDED.query_txt
                RETURNING query_id""",
                (r["query_cd"], SET, dss, r["query"],
                 Jsonb({k: sp[k] for k in ("names", "acr", "ctx", "extra", "exclude", "note") if k in sp} | {"offerings": offs}) if sp else Jsonb({"offerings": offs, "note": r.get("note")}),
                 Jsonb(log_of.get(r["query_cd"])) if log_of.get(r["query_cd"]) else None,
                 r.get("rule") or None, (sp or {}).get("note"), T.YEAR_FROM, T.YEAR_TO)).fetchone()
            qid[r["query_cd"]] = row["query_id"]
            n["검색식"] += 1
    # 의정원 검색식 벌은 지금 쓰는 벌이 아니므로 사용 여부를 끔 (기록은 남김)
    conn.execute("UPDATE rsch.search_query SET is_active = (query_set_cd = %s) WHERE source_cd = 'PUBMED'", (SET,))

    # 2) 문서
    pairs = defaultdict(set)
    with open(out / "ours.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            pairs[(r["query_cd"], r["pmid"])].add(r["offering_cd"])
    # 12/4 — 논문 정보는 pmd(PubMed 원본)에서: 연결할 논문이 pmd 에 없으면 먼저 받아 넣고, 제목 · 초록 등은 pmd 값으로 (저자도 아래에서 pmd 로)
    need = sorted({p for _, p in pairs})
    PF.fill_ids(need, "load")
    arts.update(PF.articles_from_pmd(conn, need))
    doc = {r["source_key"]: r["document_id"] for r in conn.execute("SELECT source_key, document_id FROM rsch.document WHERE source_cd='PUBMED'")}
    by_doi = {r["d"]: r["document_id"] for r in conn.execute("SELECT lower(doi) d, document_id FROM rsch.document WHERE doi IS NOT NULL")}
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
            conn.execute("UPDATE rsch.document SET alt_keys = array_append(coalesce(alt_keys,'{}'), %s) WHERE document_id=%s AND NOT (%s = ANY(coalesce(alt_keys,'{}')))",
                         (f"PUBMED:{pmid}", did, f"PUBMED:{pmid}"))
            doc[pmid] = did
            n["DOI 같아 합침"] += 1
            continue
        yr = int(a["year"]) if str(a.get("year") or "").isdigit() else None
        did = conn.execute("""INSERT INTO rsch.document (source_cd, source_key, doc_type_cd, title, abstract_txt, venue_nm, pub_yr, doi, url)
                              VALUES ('PUBMED',%s,'논문',%s,%s,%s,%s,%s,%s) RETURNING document_id""",
                           (pmid, a.get("title") or "(제목 없음)", a.get("abstract"), a.get("journal"), yr, doi,
                            f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/")).fetchone()["document_id"]
        doc[pmid] = did
        if doi:
            by_doi[doi.lower()] = did
        n["문서 추가"] += 1

    # 2-b) 저자 — pmd 에서 바로 (예전엔 나중에 batch.papers.researchers 가 채움 → pmd 에 없던 논문은 비었음)
    k = conn.execute("""INSERT INTO rsch.document_author (document_id, author_no, full_nm, short_nm, orcid, affiliation_txt)
        SELECT d.document_id, a.seq, coalesce(nullif(trim(coalesce(a.fore_name,'') || ' ' || coalesce(a.last_name,'')), ''), a.collective),
               nullif(trim(coalesce(a.last_name,'') || ' ' || coalesce(a.initials,'')), ''), left(a.orcid, 19), a.affiliations[1]
          FROM rsch.document d JOIN pmd.pm_author a ON a.pmid = d.source_key AND coalesce(a.role, '저자') = '저자'
         WHERE d.source_cd = 'PUBMED' AND NOT EXISTS (SELECT 1 FROM rsch.document_author x WHERE x.document_id = d.document_id)
        ON CONFLICT DO NOTHING""").rowcount
    n["저자 행 추가 (pmd)"] += k
    conn.execute("""UPDATE rsch.document d SET author_cnt = x.n FROM (SELECT document_id, count(*) n FROM rsch.document_author GROUP BY 1) x
                     WHERE x.document_id = d.document_id AND d.author_cnt IS DISTINCT FROM x.n AND d.source_cd = 'PUBMED'""")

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
                INSERT INTO rsch.dataset_document (dataset_id, document_id, query_id, link_level_cd, offering_id, verdict_cd, judged_by_cd,
                       judge_reason_txt, evidence_txt, judge_model_nm, judged_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, CASE WHEN %s::text IS NULL THEN NULL ELSE now() END)
                ON CONFLICT (dataset_id, document_id) DO NOTHING""",
                (off[o]["dataset_id"], did, qid.get(q), "제공" if specific else "계열", off[o]["offering_id"] if specific else None,
                 v, by, (why or "")[:200] or None, ev or None, model, by))
            n[f"연결 {v}" if r.rowcount else "연결 이미 있음(의정원 판정 등)"] += 1

    # 3-b) AI 판정을 다시 했으면(pubmed_ai_judge --all --redo) 이미 있는 연결도 새 판정으로 (12/4)
    #      대상: 판정 주체가 AI 이거나 규칙 '검토'로 미검수인 연결, 담당자 승인 · 반려가 없는 것만 (사람 · 의정원 판정은 그대로)
    for key, x in ai.items():
        q, pmid = key.split("|", 1)
        if not x or x[0] not in ("확인", "제외", "보류") or q not in qid or pmid not in doc:
            continue
        r = conn.execute("""UPDATE rsch.dataset_document SET verdict_cd=%s, evidence_txt=%s, judge_model_nm=%s, judged_by_cd='AI',
                                   judge_reason_txt='규칙 검토 → AI 판정', judged_at=now()
                             WHERE document_id=%s AND query_id=%s AND approval_cd IS NULL
                               AND (judged_by_cd = 'AI' OR (coalesce(judged_by_cd, '규칙') = '규칙' AND verdict_cd = '미검수'))
                               AND (verdict_cd, coalesce(judge_model_nm, '')) IS DISTINCT FROM (%s, %s)""",
                         (x[0], x[1] or None, x[2] or None, doc[pmid], qid[q], x[0], x[2] or ""))
        if r.rowcount:
            n[f"AI 판정 갱신 → {x[0]}"] += r.rowcount
    conn.commit()
    T.log("v0.3 논문 초기 적재 (검색식 벌 v2c)")
    for k, c in sorted(n.items()):
        T.log(f"  {k}: {c:,}")
    for r in conn.execute("""SELECT judged_by_cd, verdict_cd, count(*) n FROM rsch.dataset_document GROUP BY 1,2 ORDER BY 1,2"""):
        T.log(f"  [전체] {r['judged_by_cd'] or '-'} · {r['verdict_cd']}: {r['n']:,}")


if __name__ == "__main__":
    main()

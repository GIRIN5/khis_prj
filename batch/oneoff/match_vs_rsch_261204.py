"""12/4 확인용 (읽기 전용) — pubmed_match 를 pmd 기준으로 바꾼 뒤 배정 결과(ours.csv)가 연구정보에 들어간 v2c 연결과 같은지

  python -m batch.oneoff.match_vs_rsch_261204
"""
import csv
from collections import Counter

import psycopg

from backend.core import config

F = config.ROOT / "data" / "papers_work" / "pubmed_match" / "v2c" / "ours.csv"


def main():
    with psycopg.connect(config.portal_dsn()) as c:
        off = {r[0]: r[1] for r in c.execute("SELECT offering_cd, dataset_id FROM meta.offering")}
        db = {(r[0], r[1]) for r in c.execute("""
            SELECT dd.dataset_id, d.source_key FROM rsch.dataset_document dd JOIN rsch.document d USING (document_id)
              JOIN rsch.search_query q ON q.query_id = dd.query_id
             WHERE d.source_cd = 'PUBMED' AND q.query_set_cd = 'v2c'""")}
    new, qof = set(), {}
    with open(F, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["offering_cd"] in off:
                new.add((off[r["offering_cd"]], r["pmid"]))
                qof.setdefault((off[r["offering_cd"]], r["pmid"]), r["query_cd"])
    both = db & new
    with psycopg.connect(config.portal_dsn()) as c:
        alldb = {(r[0], r[1]): r[2] for r in c.execute("""
            SELECT dd.dataset_id, d.source_key, coalesce(q.query_set_cd, '(검색식 없음)') FROM rsch.dataset_document dd JOIN rsch.document d USING (document_id)
              LEFT JOIN rsch.search_query q ON q.query_id = dd.query_id WHERE d.source_cd = 'PUBMED'""")}
    print(f"연구정보 v2c 연결 {len(db):,}쌍 · 새 배정 {len(new):,}쌍 · 같음 {len(both):,}쌍")
    rest = new - db
    other = {x: alldb[x] for x in rest if x in alldb}
    print(f"  새 배정에만 {len(rest):,}쌍 중 연구정보에 다른 검색식으로 이미 있음 {len(other):,}쌍 ({dict(Counter(other.values()))}) · 정말 없음 {len(rest) - len(other):,}쌍")
    gone = rest - set(other)
    print("  정말 없는 쌍 — 검색식별: " + ", ".join(f"{k} {v:,}" for k, v in Counter(qof[x] for x in gone).most_common(12)))
    with psycopg.connect(config.portal_dsn()) as c:
        inr2 = {r[0] for r in c.execute("SELECT source_key FROM rsch.document WHERE source_cd='PUBMED' AND source_key = ANY(%s)", (sorted({p for _, p in gone}),))}
    print(f"  정말 없는 쌍의 논문 {len({p for _, p in gone}):,}편 — 연구정보에 있는 논문 {len({p for _, p in gone} & inr2):,} · 새로 걸린 논문 {len({p for _, p in gone} - inr2):,}")
    print("  정말 없는 쌍 예시: " + ", ".join(f"{d}/{p}({qof[(d, p)]})" for d, p in sorted(gone)[:10]))
    print(f"  연구정보에만 {len(db - new):,}쌍 · 새 배정에만 {len(new - db):,}쌍")
    only = new - db
    with psycopg.connect(config.portal_dsn()) as c:
        inr = {r[0] for r in c.execute("SELECT source_key FROM rsch.document WHERE source_cd='PUBMED' AND source_key = ANY(%s)", (sorted({p for _, p in only}),))}
        old = {r[0] for r in c.execute("SELECT DISTINCT d.source_key FROM rsch.dataset_document dd JOIN rsch.document d USING (document_id) "
                                        "JOIN rsch.search_query q ON q.query_id = dd.query_id WHERE q.query_set_cd='v2c' AND d.source_key = ANY(%s)",
                                        (sorted({p for _, p in only}),))}
    print(f"  새 배정에만 있는 논문 {len({p for _, p in only}):,}편 — v2c 로 이미 다른 데이터셋에 연결된 논문 {len({p for _, p in only} & old):,} · "
          f"연구정보에는 있으나 v2c 연결 없음 {len(({p for _, p in only} & inr) - old):,} · 연구정보에 없음(새로 걸린 논문) {len({p for _, p in only} - inr):,}")
    print("  새 배정에만 — 검색식별: " + ", ".join(f"{k} {v:,}" for k, v in Counter(qof[x] for x in only).most_common(12)))
    for name, s in (("연구정보에만", db - new), ("새 배정에만", new - db)):
        if s:
            print(f"  {name} 예시: " + ", ".join(f"{d}/{p}" for d, p in sorted(s)[:8]))


if __name__ == "__main__":
    main()

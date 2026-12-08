"""'유사한 논문'(의미검색)용 논문 벡터 채우기 — 공개 논문 중 벡터가 없는 것만 (12/8)

쓰는 곳: 연구정보 탭 검색 결과가 5건 미만일 때 '유사한 논문' (backend.services.papers.similar_papers)
모델: 검색 문서와 같은 임베딩 모델 (AI 모델 관리 'embedding') — 모델이 다르면 유사한 논문을 찾지 않음
언제: 논문 적재 · 판정 반영(pubmed_load_rsch · kci_load_rsch · link_review) 뒤
실행 (hdp-proto 폴더, 인터넷 필요):
  .\\.venv\\Scripts\\python -m batch.papers.embed_ltrt            벡터 없는 공개 논문만
  .\\.venv\\Scripts\\python -m batch.papers.embed_ltrt --all      공개 논문 전부 다시 (모델을 바꿨을 때)
  .\\.venv\\Scripts\\python -m batch.papers.embed_ltrt --count    몇 건인지만
"""
import sys
import time

import psycopg
from psycopg.rows import dict_row

from backend.core import config
from backend.services.ai_gateway import AIUnavailable, embed, quota_wait
from backend.services.papers import PUBLIC

BATCH = 20


def doc_text(r):
    """논문 1건 → 임베딩할 글. 첫 줄 = 제목 (gemini-embedding 은 첫 줄을 제목으로 씀 — 검색 문서와 같은 방식)"""
    parts = [r["ttl"] or r["eng_ttl"] or "",
             r["eng_ttl"] if r["ttl"] and r["eng_ttl"] and r["eng_ttl"] != r["ttl"] else "",
             r["smry_cn"] or "",
             f"키워드: {', '.join(r['kywd_list'] or [])}" if r["kywd_list"] else "",
             f"사용 데이터: {r['ds']}" if r["ds"] else "",
             (r["abst_cn"] or "")[:1500]]
    return "\n".join(x for x in parts if x.strip())


def main(argv):
    redo = "--all" in argv
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True) as c:
        rows = c.execute(f"""SELECT p.ltrt_sn, p.ttl, p.eng_ttl, p.smry_cn, p.kywd_list, p.abst_cn,
                                    (SELECT string_agg(DISTINCT s.ttl, ', ') FROM hdp.rsch_datst_ltrt dp JOIN hdp.srch_doc s ON s.datst_sn = dp.datst_sn
                                      WHERE dp.ltrt_sn = p.ltrt_sn AND {PUBLIC}) ds
                             FROM hdp.rsch_ltrt p
                             WHERE NOT (p.rcntt_yn = 'Y') AND p.ltrt_sn IN (SELECT dp.ltrt_sn FROM hdp.rsch_datst_ltrt dp WHERE {PUBLIC})
                               {"" if redo else "AND p.embd_vctr IS NULL"}
                             ORDER BY p.ltrt_sn""").fetchall()
        print(f"대상 공개 논문: {len(rows)}건 ({'전부 다시' if redo else '벡터 없는 것만'})")
        if "--count" in argv or not rows:
            return 0
        i, tries, model = 0, 0, None
        while i < len(rows):
            b = rows[i:i + BATCH]
            try:
                vecs, model = embed(c, [doc_text(r) for r in b], kind="passage", ref_type="ltrt_similar")
            except AIUnavailable as e:
                if "429" not in str(e):
                    raise
                daily, wait = quota_wait(str(e))
                if daily:                              # 하루 한도 — 기다려도 안 풀림. 여기까지 채운 것은 저장됨
                    print(f"  하루 한도에 걸림 — 중단 ({i}/{len(rows)}건 채움). 한도가 풀리면 같은 명령으로 이어서 실행")
                    print(f"  {str(e)[:200]}")
                    return 1
                if tries >= 10:                        # 분당 한도가 10번 연속 안 풀림
                    raise
                tries += 1
                print(f"  분당 한도 — {wait}초 기다림")
                time.sleep(wait)
                continue
            tries = 0                                  # 성공하면 연속 대기 횟수 초기화
            for r, v in zip(b, vecs):
                c.execute("UPDATE hdp.rsch_ltrt SET embd_vctr = %s, embd_mdl_nm = %s WHERE ltrt_sn = %s", (v, model, r["ltrt_sn"]))
            i += len(b)
            if i % 200 < BATCH:
                print(f"  {i}/{len(rows)}")
        print(f"채움: {len(rows)}건 · 모델 {model}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

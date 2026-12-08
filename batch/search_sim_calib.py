"""'유사한 데이터셋/논문' 기준값(similar_min_sim) 정하기용 점검표 (12/8)

검색어마다 검색어 문장 ↔ 검색 문서(또는 공개 논문) 유사도를 구해서,
  · 키워드 검색 건수(지금 규칙)
  · 기준값별로 남는 건수 (0.60 ~ 0.80 — gemini-embedding-2 는 관련 없는 글도 0.5 이상이 나와서 그 아래는 볼 필요 없음, 12/8 1차 점검)
  · 1위 점수 · 5위 점수 · '1위에서 0.03/0.05 이내' 건수 (검색어마다 점수 높낮이가 달라서 1위 기준 상대값도 같이 봄)
  · 가까운 순 상위 15건의 제목 · 유사도
를 표로 남김. 표를 보고 "관련 있는 것과 없는 것이 갈리는 점수"를 고르면 그 값이 기준값.
검색어: 실제 검색 기록(evt_log 'SEARCH') + 검색 시험 문항 + 아래 예시 + 명령줄에 준 검색어

실행 (hdp-proto 폴더, 인터넷 필요 — 검색어마다 임베딩 1번):
  .\\.venv\\Scripts\\python -m batch.search_sim_calib                  데이터셋
  .\\.venv\\Scripts\\python -m batch.search_sim_calib --papers         공개 논문 (논문 벡터를 채운 뒤)
  .\\.venv\\Scripts\\python -m batch.search_sim_calib 간암 "심정지 환자"   검색어를 직접 줄 때 (기록 · 시험 문항 대신)
결과: data/검색/ (검색어 하나 끝날 때마다 저장 — 중간에 멈춰도 남음)
검색어 벡터는 data/검색/_검색어벡터_캐시.json 에 남겨서, 다시 돌려도 이미 한 검색어는 임베딩을 부르지 않음 (무료 한도 절약)
  유사도_기준값_점검_[데이터셋|논문]_YYMMDD_HHMM.csv (엑셀로 열림)
기준값을 정하면: AI 모델 관리 > 검색 임베딩(embedding) 호출 설정에 "similar_min_sim": 값 을 넣음
"""
import csv
import json
import sys
import time
from datetime import datetime

import psycopg
from psycopg.rows import dict_row

from backend.core import config
from backend.services import search as SR
from backend.services.ai_gateway import AIUnavailable, quota_wait, cosine
from backend.services.papers import PUBLIC

EXAMPLES = ["당뇨 코호트", "심정지 환자", "기린 환자", "흡연자의 골밀도", "상기도", "기흉", "소아 비만", "치매 영상",
            "암 환자 생존", "코로나 백신 부작용", "임산부 약물", "결핵 추적 연구"]
STEPS = [0.60, 0.62, 0.64, 0.65, 0.66, 0.68, 0.70, 0.72, 0.74, 0.76, 0.78, 0.80]
SHOW = [0.60, 0.65, 0.68, 0.70, 0.72, 0.75]   # 화면에 찍는 것 (표에는 STEPS 전부)
GAPS = [0.03, 0.05]
TOP = 15


CACHE = config.ROOT / "data" / "검색" / "_검색어벡터_캐시.json"


def _load_cache():
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _qvec(c, q, cache):
    """검색어 벡터 — 파일 캐시에 있으면 그대로, 없으면 임베딩 1번 (하루 한도면 멈춤)"""
    if q in cache:
        return cache[q]["v"], cache[q]["m"]
    for _ in range(10):
        try:
            v, m = SR._query_vec(c, q)
            cache[q] = {"v": list(v), "m": m}
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
            return v, m
        except AIUnavailable as e:
            if "429" not in str(e):
                raise
            daily, wait = quota_wait(str(e))
            if daily:
                raise RuntimeError(f"임베딩 하루 한도에 걸림 — 한도가 풀린 뒤 다시 실행 ({str(e)[:160]})")
            print(f"  분당 한도 — {wait}초 기다림")
            time.sleep(wait)
    raise RuntimeError("임베딩 한도 대기 초과")


def _save(out, rows):
    cols = (["검색어", "키워드결과", "1위점수", "5위점수"] + [f"1위-{g:.2f} 이내" for g in GAPS]
            + [f"≥{s:.2f}" for s in STEPS] + [f"{k}위" for k in range(1, TOP + 1)])
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def main(argv):
    papers = "--papers" in argv
    given = [a for a in argv if not a.startswith("--")]
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True) as c:
        if given:
            qs = given
        else:
            qs = [r["q"] for r in c.execute("""
                SELECT DISTINCT lower(trim(regexp_replace(srwrd_cn, '\\s+', ' ', 'g'))) q FROM hdp.com_evt_log
                 WHERE evt_cd = 'SEARCH' AND char_length(trim(coalesce(srwrd_cn, ''))) BETWEEN 2 AND 40
                UNION SELECT lower(trim(srwrd_cn)) FROM hdp.srch_test_case WHERE use_yn = 'Y'""")]
            qs = sorted(set(qs) | set(EXAMPLES))
        if papers:
            docs = c.execute(f"""SELECT p.ltrt_sn id, coalesce(p.ttl, p.eng_ttl) title, p.embd_vctr v, p.embd_mdl_nm m FROM hdp.rsch_ltrt p
                                 WHERE p.embd_vctr IS NOT NULL AND NOT (p.rcntt_yn = 'Y')
                                   AND p.ltrt_sn IN (SELECT dp.ltrt_sn FROM hdp.rsch_datst_ltrt dp WHERE {PUBLIC})""").fetchall()
        else:
            docs = c.execute("SELECT pvsn_sn id, ttl || ' (' || coalesce(inst_nm, '') || ')' title, embd_vctr v, embd_mdl_nm m FROM hdp.srch_doc WHERE embd_vctr IS NOT NULL").fetchall()
        print(f"검색어 {len(qs)}개 · 대상 {'공개 논문' if papers else '검색 문서'} {len(docs)}건 · 지금 기준값 {SR.similar_min_sim(c)}")
        out = config.ROOT / "data" / "검색" / f"유사도_기준값_점검_{'논문' if papers else '데이터셋'}_{datetime.now():%y%m%d_%H%M}.csv"
        out.parent.mkdir(parents=True, exist_ok=True)
        cache = _load_cache()
        print(f"  캐시에 있는 검색어 {sum(1 for q in qs if q in cache)}개 (임베딩 안 부름)")
        rows = []
        for i, q in enumerate(qs, 1):
            try:
                qv, model = _qvec(c, q, cache)
            except RuntimeError as e:
                print(f"  멈춤: {e}")
                break
            sims = sorted(((cosine(qv, d["v"]), d["title"]) for d in docs if d["m"] == model), reverse=True)
            if papers:
                kw = c.execute("SELECT count(*) n FROM hdp.search_ltrt_full(%s, NULL)", (q,)).fetchone()["n"]
            else:
                kw = c.execute("SELECT count(*) n FROM hdp.search_full(%s)", (q,)).fetchone()["n"]
            top1 = sims[0][0] if sims else 0
            row = {"검색어": q, "키워드결과": kw, "1위점수": f"{top1:.3f}",
                   "5위점수": f"{sims[4][0]:.3f}" if len(sims) >= 5 else ""}
            for g in GAPS:
                row[f"1위-{g:.2f} 이내"] = sum(1 for x, _ in sims if x >= top1 - g)
            for s in STEPS:
                row[f"≥{s:.2f}"] = sum(1 for x, _ in sims if x >= s)
            for k, (x, t) in enumerate(sims[:TOP], 1):
                row[f"{k}위"] = f"{x:.3f} {t}"
            rows.append(row)
            _save(out, rows)
            print(f"  [{i}/{len(qs)}] {q} — 키워드 {kw}건 · 1위 {top1:.3f} · "
                  + " ".join(f"{s:.2f}:{sum(1 for x, _ in sims if x >= s)}" for s in SHOW))
        print(f"저장: {out} ({len(rows)}/{len(qs)}개)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""PubMed 논문(pmd 스키마) 검색 · 데이터셋 연결 검수 · 인용.

  * 외부 연구정보는 PubMed 하나 (10/20·10/22·11/03·11/04 확정). 원본 적재는 batch.papers.pubmed_fetch (pmd 스키마)
  * 검색·근거 범위: 최근 5년 (11/04 '초기 구축 범위 최근 5년' - 관리자 화면·환경변수로 바꿀 수 있음)
  * 데이터셋 상세의 '이 데이터로 연구된 논문' = 해당 데이터셋을 실제 분석에 쓴 논문만 (11/03 확정)
      검색어로 후보 찾기 → AI가 초록 근거로 판정(확인/제외/보류) → 관리자 승인(사람만) → 공개
      (의정원 「검색기능 설명서」 P-10·P-11·P-12 방식. AI는 승인 칸을 쓰지 않음)
"""
import os
import logging
import re
from datetime import date

from backend.core import config
from backend.core.guard import Breaker
from backend.services.ai_gateway import AIError, generate

log = logging.getLogger("hdp.papers")

YEARS = int(os.getenv("PAPER_YEARS", "5"))
_TR_CACHE = {}
_AI = Breaker()          # 번역 AI 가 연달아 실패하면 1분 동안 부르지 않음 (한국어로만 찾음)


def has_pmd(conn):
    return bool(conn.execute("SELECT to_regclass('pmd.pmd_article') IS NOT NULL ok").fetchone()["ok"])


def year_from(years=None):
    return date.today().year - int(years or YEARS) + 1


def english_terms(conn, q):
    """한국어 검색어 → PubMed 검색용 영어 검색어 (AI). 실패하면 원문 그대로. 반환: (검색어, 방식)"""
    q = (q or "").strip()
    if not re.search(r"[가-힣]", q):
        return q, "원문"
    if q in _TR_CACHE:
        return _TR_CACHE[q], "AI 번역(캐시)"
    if _AI.is_open():
        return q, "원문 (AI 번역 실패)"
    try:
        r, _ = generate(conn, "query-assist",
                        "보건의료 문헌 검색 보조. 한국어 검색어를 PubMed 검색용 영어 검색어로 바꾼다. JSON만 출력.",
                        f'검색어: "{q}"\n규칙: 의학 용어는 표준 영어(MeSH 용어 우선)로, 2~6개 단어, 동의어는 OR 로 묶어도 됨, '
                        f'설명 금지.\n출력: {{"query": "..."}}', want_json=True, ref_type="paper_query",
                        params={"timeout_s": config.SEARCH_AI_TIMEOUT, "deadline_s": config.SEARCH_AI_TIMEOUT})
        _AI.ok()
        t = str(r.get("query") or "").strip()
        if t:
            if len(_TR_CACHE) > 5000:
                _TR_CACHE.clear()
            _TR_CACHE[q] = t
            return t, "AI 번역"
    except (AIError, AttributeError) as e:
        _AI.fail()
        log.warning("논문 검색어 영어 번역 실패 — 원래 검색어로 찾음: %s", str(e)[:200])
    return q, "원문 (AI 번역 실패)"


def _authors(conn, pmids):
    """저자: 게시 대상 문서(rsch.document_author) 우선, 없으면 PubMed 원본(pmd.pmd_author)"""
    out = {}
    for r in conn.execute("""SELECT p.src_idntf_no pmid, a.aut_seq author_no, a.whol_nm nm, a.ogdp_cn aff, a.inst_nm org, a.rscr_sn rid FROM hdp.rsch_ltrt p
                             JOIN hdp.rsch_ltrt_aut a USING (ltrt_sn) WHERE p.src_idntf_no = ANY(%s)
                             ORDER BY 1, 2""", (list(pmids),)).fetchall():
        out.setdefault(r["pmid"], []).append({"name": r["nm"], "aff": r["aff"], "org": r["org"], "rid": r["rid"]})   # rid: 연구자(이름 누르면 그 연구자 논문)
    rest = [x for x in pmids if x not in out and str(x).isdigit()]          # PubMed 원본은 PMID(숫자)만 — KCI 'ART…' 제외
    if rest and has_pmd(conn) and conn.execute("SELECT to_regclass('pmd.pmd_author') IS NOT NULL ok").fetchone()["ok"]:
        for r in conn.execute("""SELECT pmid, seq, coalesce(fore_name||' '||last_name, collective) nm, affiliations[1] aff
                                 FROM pmd.pmd_author WHERE pmid = ANY(%s) AND coalesce(role,'저자')='저자' ORDER BY pmid, seq""",
                              (rest,)).fetchall():
            out.setdefault(r["pmid"], []).append({"name": r["nm"], "aff": r["aff"]})
    kci = [x for x in pmids if x not in out and str(x).startswith("ART")]   # KCI 원본 저자 (게시 대상이 아닌 KCI 논문)
    if kci and has_kci(conn):
        for r in conn.execute("SELECT article_id pmid, name nm, affiliation aff FROM kci.kci_author WHERE article_id = ANY(%s) ORDER BY 1, seq",
                              (kci,)).fetchall():
            out.setdefault(r["pmid"], []).append({"name": r["nm"], "aff": r["aff"]})
    return out


# 공개 기준 (11/19): 판정 '확인'이면 공개, 담당자가 '반려'한 것만 숨김. 사람이 승인한 것은 '검수 완료', 나머지는 '자동 분류'로 표시
PUBLIC = "dp.jgmt_cd='확인' AND coalesce(dp.aprv_cd,'')<>'반려'"


def _linked(conn, pmids, approved_only=True):
    """논문 → 사용 데이터. 연도판·하위 데이터셋은 상위 데이터셋도 함께 연결돼 있으면 상위 하나로 접음 (예: 국건영 기본 DB(2007)~(2024) → 기본 DB)"""
    out = {}
    cond = f"AND {PUBLIC}" if approved_only else ""
    for r in conn.execute(f"""SELECT p.src_idntf_no pmid, d.datst_sn dataset_id, d.up_datst_sn parent_dataset_id, coalesce(s.title, d.datst_cd) title, o.inst_nm org_name
                              FROM hdp.rsch_datst_ltrt dp JOIN hdp.rsch_ltrt p USING (ltrt_sn) JOIN hdp.mtdt_datst d USING (datst_sn)
                              LEFT JOIN LATERAL (SELECT ttl title FROM hdp.srch_doc x WHERE x.datst_sn=d.datst_sn LIMIT 1) s ON TRUE
                              LEFT JOIN hdp.mtdt_datst_ver v ON v.datst_ver_sn=d.now_ver_sn
                              LEFT JOIN hdp.com_inst o ON o.inst_sn=v.pvsn_inst_sn
                              WHERE p.src_idntf_no = ANY(%s) {cond} ORDER BY d.datst_sn""", (list(pmids),)).fetchall():
        out.setdefault(r["pmid"], []).append(r)
    for k, rows in out.items():
        ids = {r["dataset_id"] for r in rows}
        keep = [r for r in rows if r["parent_dataset_id"] not in ids]
        out[k] = [{"dataset_id": r["dataset_id"], "title": r["title"], "org_name": r["org_name"]} for r in keep]
    return out


def decorate(conn, rows, abstract_len=320):
    ids = [r["pmid"] for r in rows]
    if not ids:
        return rows
    au, ln = _authors(conn, ids), _linked(conn, ids)
    for r in rows:
        a = au.get(r["pmid"], [])
        r["authors"] = a[:3]
        r["author_cnt"] = len(a)
        r["datasets"] = ln.get(r["pmid"], [])
        if abstract_len and r.get("abstract"):
            r["abstract"] = r["abstract"][:abstract_len] + ("…" if len(r["abstract"]) > abstract_len else "")
    return rows


def has_kci(conn):
    return bool(conn.execute("SELECT to_regclass('kci.kci_article') IS NOT NULL ok").fetchone()["ok"])


def _kci_terms(q):
    """KCI 검색어: 띄어쓰기로 나눈 낱말 (따옴표·기호 제거). 한국어는 번역하지 않고 그대로 찾음"""
    return [t for t in re.split(r"\s+", re.sub(r"[\"'()\[\]{}<>,;:!?]", " ", q or "")) if t][:8]


def _kci_search(conn, q, y, lim):
    """KCI 의약학 논문(kci.kci_article, is_med) — 낱말이 모두 제목·초록(국문·영문) 어딘가에 있는 논문. 제목에 있으면 점수를 더 줌"""
    terms = _kci_terms(q)
    p = {"y": y, "lim": lim}
    where, score = ["a.is_med", "a.pub_year >= %(y)s"], []
    for i, t in enumerate(terms):
        p[f"t{i}"] = f"%{t}%"
        k = f"%(t{i})s"
        where.append(f"(a.title ILIKE {k} OR a.title_en ILIKE {k} OR a.abstract ILIKE {k} OR a.abstract_en ILIKE {k})")
        score.append(f"(CASE WHEN a.title ILIKE {k} THEN 3 WHEN a.title_en ILIKE {k} THEN 2 ELSE 1 END)")
    w = " AND ".join(where)
    order = (" + ".join(score) + " DESC, " if score else "") + "a.pub_year DESC, a.article_id DESC"
    total = conn.execute(f"SELECT count(*) n FROM kci.kci_article a WHERE {w}", p).fetchone()["n"]
    rows = conn.execute(f"""SELECT a.article_id pmid, 'KCI' source, a.title, a.title_en, a.abstract, a.journal_name journal, a.pub_year,
                                   NULL pub_date, a.doi, ARRAY[]::text[] pub_types
                            FROM kci.kci_article a WHERE {w} ORDER BY {order} LIMIT %(lim)s""", p).fetchall()
    return total, rows


def _pubmed_search(conn, qe, y, lim):
    p = {"q": qe, "y": y, "lim": lim}
    where = "WHERE a.pub_year >= %(y)s AND coalesce(a.retracted,false)=false"
    if qe.strip():
        where += " AND to_tsvector('simple', coalesce(a.title,'') || ' ' || coalesce(a.abstract,'')) @@ websearch_to_tsquery('simple', %(q)s)"
    total = conn.execute(f"SELECT count(*) n FROM pmd.pmd_article a {where}", p).fetchone()["n"]
    order = ("ts_rank(to_tsvector('simple', coalesce(a.title,'') || ' ' || coalesce(a.abstract,'')), websearch_to_tsquery('simple', %(q)s)) DESC,"
             if qe.strip() else "") + " a.pub_date DESC NULLS LAST"
    rows = conn.execute(f"""SELECT a.pmid, 'PUBMED' source, a.title, a.abstract, a.journal_iso journal, a.pub_year, a.pub_date, a.doi, a.pub_types
                            FROM pmd.pmd_article a {where} ORDER BY {order} LIMIT %(lim)s""", p).fetchall()
    return total, rows


def search(conn, q, years=None, limit=20, offset=0, translate=True):
    """최근 N년 논문 검색 — PubMed(영어로 바꿔 전문검색) + KCI(한국어 그대로) 를 한 목록으로 (11/26).
    두 출처의 관련도 점수는 기준이 달라 섞어 정렬하지 않고, 각자 관련도 순서를 지킨 채 1:1 로 번갈아 놓음 (한쪽이 끝나면 나머지 쪽만).
    반환: {items, total, total_pubmed, total_kci, query_used, mode}  (연도별 편수 by_year 는 11/26 제외)"""
    q = (q or "").strip()
    y, need = year_from(years), offset + limit
    pm_ok, kci_ok = has_pmd(conn), has_kci(conn)
    if not (pm_ok or kci_ok):
        return {"items": [], "total": 0, "total_pubmed": 0, "total_kci": 0, "query_used": q,
                "mode": "논문 DB 없음 (batch.papers 로 적재)"}
    qe, how = (english_terms(conn, q) if translate else (q, "원문")) if pm_ok else (q, "")
    tp, rp = _pubmed_search(conn, qe, y, need) if pm_ok else (0, [])
    tk, rk = _kci_search(conn, q, y, need) if kci_ok else (0, [])
    merged, i, j = [], 0, 0
    while len(merged) < need and (i < len(rp) or j < len(rk)):
        if i < len(rp):
            merged.append(rp[i]); i += 1
        if j < len(rk) and len(merged) < need:
            merged.append(rk[j]); j += 1
    src = " + ".join(x for x, ok in (("PubMed " + how, pm_ok), ("KCI 한국어 원문", kci_ok)) if ok)
    return {"items": decorate(conn, merged[offset:need]), "total": tp + tk, "total_pubmed": tp, "total_kci": tk, "query_used": qe,
            "mode": f"최근 {years or YEARS}년 · {src}"}


def _kci_detail(conn, art):
    """포털 게시 대상(rsch.document)에 아직 없는 KCI 논문 — KCI 원본(kci.kci_article)에서 바로 보여 줌"""
    a = conn.execute("""SELECT article_id pmid, 'KCI' source, title, title_en, abstract, journal_name journal, journal_name journal_iso,
                               pub_year, NULL pub_date, doi, NULL pmcid, ARRAY[]::text[] pub_types, volume, issue,
                               nullif(concat_ws('-', fpage, lpage), '') pages, url
                        FROM kci.kci_article WHERE article_id=%s""", (art,)).fetchone()
    if not a:
        return None
    a["authors"] = conn.execute("""SELECT seq, name, ARRAY[affiliation] affiliations, NULL orcid, NULL is_kr
                                   FROM kci.kci_author WHERE article_id=%s ORDER BY seq""", (art,)).fetchall()
    a["mesh"], a["keywords"] = [], []
    a["datasets"] = _linked(conn, [art]).get(art, [])
    return a


def detail(conn, pmid):
    """pmid = 문서 키 (PubMed PMID 또는 KCI 논문 ID 'ART…'). PubMed 원본이 없거나 KCI면 rsch.document 에서"""
    if not has_pmd(conn) or not str(pmid).isdigit():
        a = conn.execute("""SELECT src_idntf_no pmid, src_cd source, ttl title, eng_ttl title_en, abst_cn abstract, ispl_nm journal, ispl_nm journal_iso,
                                   (pblcn_yr)::int pub_year, to_date(pblcn_ymd, 'YYYYMMDD') pub_date, doi_no doi, NULL pmcid, pblsg_type_list pub_types FROM hdp.rsch_ltrt
                            WHERE src_idntf_no=%s ORDER BY (src_cd='PUBMED') DESC LIMIT 1""", (pmid,)).fetchone()
        if not a and str(pmid).startswith("ART") and has_kci(conn):
            return _kci_detail(conn, pmid)
        if not a:
            return None
        a["pub_types"] = a["pub_types"] or []
        a["authors"] = conn.execute("""SELECT a.aut_seq seq, a.whol_nm name, ARRAY[a.ogdp_cn] affiliations, a.orcid_no orcid, NULL is_kr
                                       FROM hdp.rsch_ltrt_aut a JOIN hdp.rsch_ltrt p USING (ltrt_sn)
                                       WHERE p.src_idntf_no=%s ORDER BY 1""", (pmid,)).fetchall()
        a["mesh"], a["keywords"] = [], []
        a["datasets"] = _linked(conn, [pmid]).get(pmid, [])
        return a
    a = conn.execute("""SELECT pmid, 'PUBMED' source, title, abstract, journal, journal_iso, pub_year, pub_date, doi, pmcid, pub_types, languages, volume,
                               issue, pages, coi, copyright FROM pmd.pmd_article WHERE pmid=%s""", (pmid,)).fetchone()
    if not a:
        return None
    a["authors"] = conn.execute("""SELECT seq, coalesce(fore_name||' '||last_name, collective) name, affiliations, orcid, is_kr, equal_contrib
                                   FROM pmd.pmd_author WHERE pmid=%s AND coalesce(role,'저자')='저자' ORDER BY seq""", (pmid,)).fetchall()
    # MeSH: 주제어 + 세부 주제(qualifier) + 핵심 주제(major) — PubMed 화면처럼 가나다(ABC)순 (11/26)
    a["mesh"] = conn.execute("""SELECT descriptor, coalesce(qualifiers, '{}') qualifiers, coalesce(major, false) major FROM pmd.pmd_mesh
                                WHERE pmid=%s AND mesh_type='주제어' ORDER BY lower(descriptor)""", (pmid,)).fetchall()
    a["keywords"] = [r["keyword"] for r in conn.execute("SELECT keyword FROM pmd.pmd_keyword WHERE pmid=%s ORDER BY seq", (pmid,))]
    a["datasets"] = _linked(conn, [pmid]).get(pmid, [])
    return a


def search_linked(conn, q, limit=20, offset=0, translate=True, similar=False):
    """연구정보 탭 · 대화형 AI 검색 (12/8 V0015): 이 포털 데이터로 연구했다고 판정된 공개 논문만 — PubMed · KCI 한 목록.
    찾기는 DB 함수 hdp.search_ltrt_full (데이터셋 검색과 같은 틀): 낱말이 모두 제목 · 사용 데이터 · 키워드 · 초록/요약 어딘가에 + 영어 번역어 전문검색.
    0건이면 일반어 빼고 한 번 더. 순서: 점수 → 최신. 검색어 없으면 최신순 전체.
    similar=True 이고 결과가 5건 미만이면 '유사한 논문'(의미검색)을 따로 붙임 — 논문 벡터(batch.papers.embed_ltrt)가 있어야 함"""
    q = " ".join((q or "").split())
    qe, how = (english_terms(conn, q) if (translate and q) else (q, "원문"))
    p = {"q": q, "en": qe if (qe and qe != q) else None, "lim": limit, "off": offset}
    if q:
        src = "hdp.search_ltrt_full(%(q)s, %(en)s) h JOIN hdp.rsch_ltrt p USING (ltrt_sn)"
        order = "h.score DESC, "
        extra = ", h.relax_cd, h.used_q"
    else:
        src = f"""(SELECT DISTINCT dp.ltrt_sn FROM hdp.rsch_datst_ltrt dp WHERE {PUBLIC}) h JOIN hdp.rsch_ltrt p USING (ltrt_sn)"""
        order = ""
        extra = ", NULL relax_cd, NULL used_q"
    rows = conn.execute(f"""SELECT {PUB_COLS}, p.url_addr, p.ltrt_sn{extra},
                                   count(*) OVER () n_all, count(*) FILTER (WHERE p.src_cd = 'KCI') OVER () n_kci
                            FROM {src} WHERE NOT (p.rcntt_yn = 'Y')
                            ORDER BY {order}to_date(p.pblcn_ymd, 'YYYYMMDD') DESC NULLS LAST, (p.pblcn_yr)::int DESC NULLS LAST, p.ltrt_sn DESC
                            LIMIT %(lim)s OFFSET %(off)s""", p).fetchall()
    if rows:
        n, k, step, used = rows[0]["n_all"], rows[0]["n_kci"], rows[0]["relax_cd"], rows[0]["used_q"]
    else:
        cnt = conn.execute(f"""SELECT count(*) n, count(*) FILTER (WHERE p.src_cd = 'KCI') k, min(h.relax_cd) step, min(h.used_q) used
                               FROM {src} WHERE NOT (p.rcntt_yn = 'Y')""" if q else "SELECT 0 n, 0 k, NULL step, NULL used", p).fetchone()
        n, k, step, used = cnt["n"], cnt["k"], cnt["step"], cnt["used"]
    for r in rows:
        for c in ("n_all", "n_kci", "relax_cd", "used_q"):
            r.pop(c, None)
    relax = None
    if step == "일반어제외":
        relax = {"step": step, "used_q": used, "notice": f"'{q}'와(과) 일치하는 논문이 없어, '{used}'(으)로 찾은 결과를 보여 드립니다."}
    sims = []
    if similar and q and n < 5:
        sims = similar_papers(conn, q, {r["ltrt_sn"] for r in rows})
    for r in rows:
        r.pop("ltrt_sn", None)
    return {"items": decorate(conn, rows, abstract_len=0), "total": n, "total_pubmed": n - k, "total_kci": k,
            "query_used": qe, "relax": relax, "similar": sims, "mode": "이 포털 데이터로 연구했다고 판정된 논문"}


def similar_papers(conn, q, exclude=(), n=50):
    """결과가 적을 때 따로 보여 줄 '유사한 논문' (12/8): 검색어 문장 임베딩 ↔ 공개 논문 벡터(hdp.rsch_ltrt.embd_vctr, 검색 문서와 같은 모델).
    유사도 기준값(검색 임베딩 설정 similar_min_sim) 이상, 가까운 순 최대 n건 — 화면은 5건 먼저, '더 보기'로 나머지. 벡터가 없거나 실패하면 []"""
    from backend.services import search as SR
    try:
        min_sim = SR.similar_min_sim(conn)
        qv, model_id = SR._query_vec(conn, q)
        vec = "[" + ",".join(f"{x:.7f}" for x in qv) + "]"
        with conn.transaction():        # 실패해도 바깥 조회가 깨지지 않게 (저장점)
            hits = conn.execute(f"""SELECT p.ltrt_sn, 1 - (p.embd_vctr::vector <=> %(v)s::vector) sim FROM hdp.rsch_ltrt p
                                WHERE p.embd_mdl_nm = %(m)s AND p.embd_vctr IS NOT NULL AND NOT (p.rcntt_yn = 'Y')
                                  AND p.ltrt_sn IN (SELECT dp.ltrt_sn FROM hdp.rsch_datst_ltrt dp WHERE {PUBLIC})
                                ORDER BY p.embd_vctr::vector <=> %(v)s::vector LIMIT %(n)s""", {"v": vec, "m": model_id, "n": n + len(exclude)}).fetchall()
    except Exception as e:  # noqa: BLE001 - 의미검색 실패 시 영역만 숨김
        log.warning("유사한 논문 생략: %s", str(e)[:120])
        return []
    keep = [h for h in hits if h["ltrt_sn"] not in set(exclude) and h["sim"] >= min_sim][:n]
    if not keep:
        return []
    sim = {h["ltrt_sn"]: round(float(h["sim"]), 3) for h in keep}
    rows = conn.execute(f"SELECT {PUB_COLS}, p.url_addr, p.ltrt_sn FROM hdp.rsch_ltrt p WHERE p.ltrt_sn = ANY(%s)", (list(sim),)).fetchall()
    for r in rows:
        r["similarity"] = sim[r.pop("ltrt_sn")]
    rows.sort(key=lambda r: -r["similarity"])
    return decorate(conn, rows, abstract_len=0)


# ------------------------------------------------------------------ 데이터셋 ↔ 논문 (rsch: 게시 대상만, 원본은 pmd) — DB 설계 v0.3
PUB_COLS = """p.src_idntf_no pmid, p.src_cd source, p.ttl title, p.eng_ttl title_en, p.ispl_nm journal, (p.pblcn_yr)::int pub_year, to_date(p.pblcn_ymd, 'YYYYMMDD') pub_date, p.doi_no doi, p.smry_cn ai_summary"""   # 12/4 한 줄 요약(Claude) — 예전 summary_ko 는 삭제


def dataset_papers(conn, dataset_id, limit=None, offset=0):
    """공개: 판정 '확인' (반려 제외). 검수 완료(사람 승인)를 먼저, 그다음 최신순"""
    rows = conn.execute(f"""SELECT {PUB_COLS}, coalesce(dp.bss_cn, dp.jgmt_rsn_cn) reason, dp.jgmt_mnbd_cd judged_by,
                                   coalesce(dp.aprv_cd='승인', false) checked FROM hdp.rsch_datst_ltrt dp
                            JOIN hdp.rsch_ltrt p USING (ltrt_sn)
                            WHERE dp.datst_sn=%s AND {PUBLIC} AND NOT (p.rcntt_yn = 'Y')
                            ORDER BY (dp.aprv_cd='승인') DESC NULLS LAST, to_date(p.pblcn_ymd, 'YYYYMMDD') DESC NULLS LAST, (p.pblcn_yr)::int DESC NULLS LAST, p.ltrt_sn DESC
                            LIMIT %s OFFSET %s""", (dataset_id, limit or 100000, offset)).fetchall()
    return decorate(conn, rows, abstract_len=0)


def dataset_paper_counts(conn, dataset_id):
    return conn.execute(f"""SELECT count(*) total, count(*) FILTER (WHERE dp.aprv_cd='승인') checked,
                                   count(*) FILTER (WHERE p.src_cd='KCI') kci
                            FROM hdp.rsch_datst_ltrt dp JOIN hdp.rsch_ltrt p USING (ltrt_sn)
                            WHERE dp.datst_sn=%s AND {PUBLIC} AND NOT (p.rcntt_yn = 'Y')""", (dataset_id,)).fetchone()


# ------------------------------------------------------------------ 연구자 (rsch.researcher — batch.papers.researchers 로 만듦)
def _has_researchers(conn):
    return bool(conn.execute("SELECT to_regclass('hdp.rsch_rscr') IS NOT NULL ok").fetchone()["ok"])


def dataset_researchers(conn, dataset_id, limit=10):
    """이 데이터로 연구한 연구자: 공개 연결 논문의 저자를 논문 수 많은 순"""
    if not _has_researchers(conn):
        return []
    return conn.execute(f"""SELECT r.rscr_sn researcher_id, r.indct_nm name, (r.main_inst_nm_list)[1] org, count(DISTINCT dp.ltrt_sn) n
                            FROM hdp.rsch_datst_ltrt dp JOIN hdp.rsch_ltrt p USING (ltrt_sn)
                            JOIN hdp.rsch_ltrt_aut a USING (ltrt_sn) JOIN hdp.rsch_rscr r ON r.rscr_sn = a.rscr_sn
                            WHERE dp.datst_sn=%s AND {PUBLIC} AND NOT (p.rcntt_yn = 'Y')
                            GROUP BY 1, 2, 3 ORDER BY n DESC, name LIMIT %s""", (dataset_id, limit)).fetchall()


def researcher_search(conn, q, limit=12):
    """이름 또는 소속으로 찾기. 이 데이터를 쓴 논문(공개 연결)이 있는 연구자만, 그 편수 많은 순"""
    if not _has_researchers(conn) or not (q or "").strip():
        return {"items": [], "total": 0}
    like = f"%{q.strip()}%"
    base = f"""FROM hdp.rsch_rscr r
               JOIN hdp.rsch_ltrt_aut a ON a.rscr_sn = r.rscr_sn
               JOIN hdp.rsch_datst_ltrt dp ON dp.ltrt_sn = a.ltrt_sn AND {PUBLIC}
               WHERE r.indct_nm ILIKE %(l)s OR array_to_string(r.main_inst_nm_list, ' ') ILIKE %(l)s"""
    total = conn.execute(f"SELECT count(DISTINCT r.rscr_sn) n {base}", {"l": like}).fetchone()["n"]
    rows = conn.execute(f"""SELECT r.rscr_sn researcher_id, r.indct_nm name, (r.main_inst_nm_list)[1] org, r.orcid_no orcid,
                                   count(DISTINCT a.ltrt_sn) n {base}
                            GROUP BY 1, 2, 3, 4 ORDER BY n DESC, name LIMIT %(n)s""", {"l": like, "n": limit}).fetchall()
    ids = [r["researcher_id"] for r in rows]
    ds = {}
    for x in conn.execute(f"""SELECT a.rscr_sn researcher_id, d.datst_sn dataset_id, coalesce(s.title, d.datst_cd) title, count(DISTINCT dp.ltrt_sn) n
                              FROM hdp.rsch_ltrt_aut a JOIN hdp.rsch_datst_ltrt dp ON dp.ltrt_sn = a.ltrt_sn AND {PUBLIC}
                              JOIN hdp.mtdt_datst d ON d.datst_sn = dp.datst_sn AND d.up_datst_sn IS NULL
                              LEFT JOIN LATERAL (SELECT ttl title FROM hdp.srch_doc x WHERE x.datst_sn=d.datst_sn LIMIT 1) s ON TRUE
                              WHERE a.rscr_sn = ANY(%s) GROUP BY 1, 2, 3 ORDER BY 1, 4 DESC""", (ids,)).fetchall():
        ds.setdefault(x["researcher_id"], []).append({"dataset_id": x["dataset_id"], "title": x["title"], "n": x["n"]})
    for r in rows:
        r["datasets"] = ds.get(r["researcher_id"], [])[:3]
    return {"items": rows, "total": total}


def researcher_detail(conn, researcher_id):
    if not _has_researchers(conn):
        return None
    r = conn.execute("""SELECT rscr_sn researcher_id, indct_nm name, orcid_no orcid, main_inst_nm_list orgs, thss_cnt paper_cnt, praut_thss_cnt first_cnt, craut_thss_cnt last_cnt
                        FROM hdp.rsch_rscr WHERE rscr_sn=%s""", (researcher_id,)).fetchone()
    if not r:
        return None
    rows = conn.execute(f"""SELECT DISTINCT ON (p.ltrt_sn) {PUB_COLS}, a.aut_seq author_no
                            FROM hdp.rsch_ltrt_aut a JOIN hdp.rsch_ltrt p USING (ltrt_sn)
                            JOIN hdp.rsch_datst_ltrt dp ON dp.ltrt_sn = p.ltrt_sn AND {PUBLIC}
                            WHERE a.rscr_sn=%s AND NOT (p.rcntt_yn = 'Y') ORDER BY p.ltrt_sn""", (researcher_id,)).fetchall()
    rows.sort(key=lambda x: (str(x.get("pub_date") or ""), x.get("pub_year") or 0), reverse=True)
    r["papers"] = decorate(conn, rows[:50], abstract_len=0)
    r["linked_cnt"] = len(rows)
    agg = {}
    for p in r["papers"]:
        for d in p["datasets"]:
            agg.setdefault(d["dataset_id"], {**d, "n": 0})["n"] += 1
    r["datasets"] = sorted(agg.values(), key=lambda x: -x["n"])[:8]
    return r


QUERY_YEARS = "coalesce((q.rul_inpt_cn->>'recent_yrs')::int, (q.clct_end_yr)::int - (q.clct_bgng_yr)::int + 1, %s)"


def rule_of(conn, dataset_id):
    """데이터셋의 대표 검색식 — 지금 쓰는 검색식 벌(is_active)에서 이 데이터셋을 대상으로 하는 것 (여러 개면 첫 번째를 고침)"""
    return conn.execute(f"""SELECT q.srch_cnd_sn query_id, q.srch_cnd_cn query, q.jgmt_crtr_cn criteria, {QUERY_YEARS} years, q.excn_dt last_run_at, q.srch_nocs hit_cnt,
                                   q.srch_cnd_bndl_cd query_set_cd, q.srch_cnd_cd query_cd,
                                   (SELECT count(*) FROM hdp.rsch_srch_cnd x WHERE %s = ANY(x.datst_sn_list) AND (x.use_yn = 'Y')) query_cnt
                            FROM hdp.rsch_srch_cnd q WHERE %s = ANY(q.datst_sn_list) AND (q.use_yn = 'Y')
                            ORDER BY q.srch_cnd_sn LIMIT 1""", (YEARS, dataset_id, dataset_id)).fetchone()


def _doc_id(conn, pmid):
    """PubMed 원본(pmd)에서 게시 대상 문서(rsch.document)로 올림 (이미 있으면 그대로 — 다른 출처 키도 확인)"""
    r = conn.execute("""SELECT ltrt_sn document_id FROM hdp.rsch_ltrt WHERE (src_cd='PUBMED' AND src_idntf_no=%s) OR %s = ANY(etc_src_idntf_no_list)""",
                     (pmid, f"PUBMED:{pmid}")).fetchone()
    if r:
        return r["document_id"]
    if not has_pmd(conn):
        return None
    a = conn.execute("""SELECT pmid, title, abstract, journal_iso, journal, pub_year, pub_date, doi, retracted, pub_types
                        FROM pmd.pmd_article WHERE pmid=%s""", (pmid,)).fetchone()
    if not a:
        return None
    if a["doi"]:      # 같은 DOI = 같은 문서 (11/17 #10)
        r = conn.execute("SELECT ltrt_sn document_id FROM hdp.rsch_ltrt WHERE lower(doi_no)=lower(%s)", (a["doi"],)).fetchone()
        if r:
            conn.execute("UPDATE hdp.rsch_ltrt SET etc_src_idntf_no_list = array_append(coalesce(etc_src_idntf_no_list,'{}'), %s) WHERE ltrt_sn=%s",
                         (f"PUBMED:{pmid}", r["document_id"]))
            return r["document_id"]
    did = conn.execute("""INSERT INTO hdp.rsch_ltrt (src_cd, src_idntf_no, doc_type_cd, ttl, abst_cn, ispl_nm, pblcn_yr, pblcn_ymd, doi_no,
                          pblsg_type_list, rcntt_yn, url_addr, aut_cnt)
                          VALUES ('PUBMED',%s,'논문',%s,%s,%s,(%s)::text,to_char((%s)::date, 'YYYYMMDD'),%s,%s,CASE (coalesce(%s,false))::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END,%s,
                          (SELECT count(*) FROM pmd.pmd_author WHERE pmid=%s AND coalesce(role,'저자')='저자')) RETURNING ltrt_sn document_id""",
                       (pmid, a["title"] or "(제목 없음)", a["abstract"], a["journal_iso"] or a["journal"], a["pub_year"], a["pub_date"],
                        a["doi"], a["pub_types"], a["retracted"], f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/", pmid)).fetchone()["document_id"]
    conn.execute("""INSERT INTO hdp.rsch_ltrt_aut (ltrt_sn, aut_seq, whol_nm, orcid_no, ogdp_cn)
                    SELECT %s, seq, coalesce(fore_name||' '||last_name, collective), orcid, affiliations[1] FROM pmd.pmd_author
                    WHERE pmid=%s AND coalesce(role,'저자')='저자' ON CONFLICT DO NOTHING""", (did, pmid))
    return did


def find_candidates(conn, dataset_id):
    """데이터셋의 검색식(지금 쓰는 벌, 여러 개)으로 PubMed 원본에서 후보를 찾아 '미검수'로 추가 (이미 있는 판정은 건드리지 않음)"""
    qs = conn.execute(f"""SELECT q.srch_cnd_sn query_id, q.srch_cnd_cd query_cd, q.srch_cnd_bndl_cd query_set_cd, q.src_cd source_cd, q.wrt_mnbd_cd author_cd, q.datst_sn_list dataset_ids, q.srch_cnd_cn query_txt, q.rul_inpt_cn spec_json, q.rul_jgmt_cn build_log, q.aprt_rul_cd alloc_rule_cd, q.jgmt_crtr_cn criteria_txt, (q.clct_bgng_yr)::int period_from_yr, (q.clct_end_yr)::int period_to_yr, q.srch_nocs hit_cnt, q.excn_dt run_at, (q.use_yn = 'Y') is_active, {QUERY_YEARS} yrs FROM hdp.rsch_srch_cnd q WHERE %s = ANY(q.datst_sn_list) AND (q.use_yn = 'Y')
                          AND q.src_cd='PUBMED' ORDER BY q.srch_cnd_sn""", (YEARS, dataset_id)).fetchall()
    if not qs or not any((q["query_txt"] or "").strip() for q in qs):
        raise ValueError("이 데이터셋의 후보 검색어가 없습니다")
    if not has_pmd(conn):
        raise ValueError("PubMed DB(pmd 스키마)가 없습니다")
    added = 0
    for q in qs:
        pm = [r["pmid"] for r in conn.execute("""SELECT a.pmid FROM pmd.pmd_article a WHERE a.pub_year >= %(y)s AND coalesce(a.retracted,false)=false
                AND to_tsvector('simple', coalesce(a.title,'') || ' ' || coalesce(a.abstract,'')) @@ websearch_to_tsquery('simple', %(q)s)""",
                                              {"y": year_from(q["yrs"]), "q": re.sub(r"\[[a-z:~0-9]+\]", "", q["query_txt"])}).fetchall()]
        for pmid in pm:
            did = _doc_id(conn, pmid)
            if did:
                added += conn.execute("""INSERT INTO hdp.rsch_datst_ltrt (datst_sn, ltrt_sn, srch_cnd_sn) VALUES (%s,%s,%s)
                                         ON CONFLICT DO NOTHING""", (dataset_id, did, q["query_id"])).rowcount
        conn.execute("UPDATE hdp.rsch_srch_cnd SET excn_dt=now(), srch_nocs=%s WHERE srch_cnd_sn=%s", (len(pm), q["query_id"]))
    return added


REVIEW_SYSTEM = """보건의료 논문 검수자. 질문은 하나: '이 논문이 해당 데이터셋을 분석 자료로 실제로 썼는가'.
초록에 근거가 있을 때만 '확인'. 통계를 인용만 했거나 다른 자료(단일 병원·외국 자료)만 썼으면 '제외'. 초록만으로 판단할 수 없으면 '보류'.
reason 에는 판단 근거가 된 초록 구절을 영어 원문 그대로 짧게 인용하고 한국어로 한 줄 설명.
JSON만 출력: {"verdict": "확인|제외|보류", "reason": "..."}"""


def ai_review(conn, dataset_id, limit=10):
    """'미검수' 후보를 AI가 판정 (승인 칸은 건드리지 않음). 반환: 판정 수"""
    rule = rule_of(conn, dataset_id)
    ds = conn.execute("""SELECT s.ttl title, s.inst_nm publisher, s.expln_cn description, d.datst_cd dataset_code FROM hdp.srch_doc s
                         JOIN hdp.mtdt_datst d USING (datst_sn) WHERE datst_sn=%s ORDER BY (s.pvsn_cd = d.datst_cd) DESC LIMIT 1""",
                      (dataset_id,)).fetchone() or {"title": "-", "publisher": "-", "description": ""}
    rows = conn.execute("""SELECT p.ltrt_sn document_id, p.src_idntf_no pmid, p.ttl title, p.abst_cn abstract FROM hdp.rsch_datst_ltrt dp
                           JOIN hdp.rsch_ltrt p USING (ltrt_sn)
                           WHERE dp.datst_sn=%s AND dp.jgmt_cd='미검수' ORDER BY to_date(p.pblcn_ymd, 'YYYYMMDD') DESC NULLS LAST LIMIT %s""",
                        (dataset_id, limit)).fetchall()
    done = 0
    for r in rows:
        if not (r["abstract"] or "").strip():
            conn.execute("""UPDATE hdp.rsch_datst_ltrt SET jgmt_cd='보류', jgmt_rsn_cn='초록 없음 - 원문 확인 필요', jgmt_mnbd_cd='규칙',
                            jgmt_dt=now() WHERE datst_sn=%s AND ltrt_sn=%s""", (dataset_id, r["document_id"]))
            done += 1
            continue
        user = (f"[데이터셋] {ds['title']} / 제공: {ds['publisher']}\n설명: {(ds['description'] or '')[:400]}\n"
                f"[검수 기준] {rule['criteria'] if rule else '-'}\n\n[논문] PMID {r['pmid']}\n제목: {r['title']}\n초록: {r['abstract'][:3500]}")
        try:
            j, meta = generate(conn, "paper-review", REVIEW_SYSTEM, user, want_json=True, ref_type="paper_review", ref_id=dataset_id)
        except AIError:
            raise
        v = str(j.get("verdict") or "").strip()
        v = v if v in ("확인", "제외", "보류") else "보류"
        conn.execute("""UPDATE hdp.rsch_datst_ltrt SET jgmt_cd=%s, jgmt_rsn_cn='AI 판정', bss_cn=%s, jgmt_mnbd_cd='AI',
                        jgmt_mdl_nm=%s, jgmt_dt=now() WHERE datst_sn=%s AND ltrt_sn=%s""",
                     (v, (j.get("reason") or "")[:800], meta["model_name"].split("/")[-1][:100], dataset_id, r["document_id"]))
        done += 1
    return done


def set_verdict(conn, dataset_id, pmids, verdict=None, approval=None, user="관리자", reason=None):
    ids = [r["document_id"] for r in conn.execute("SELECT ltrt_sn document_id FROM hdp.rsch_ltrt WHERE src_idntf_no = ANY(%s)",
                                                  (pmids,)).fetchall()]
    if verdict:
        conn.execute("""UPDATE hdp.rsch_datst_ltrt SET jgmt_cd=%s, jgmt_mnbd_cd='사람', jgmt_mdl_nm=NULL, jgmt_dt=now(),
                        jgmt_rsn_cn=coalesce(left(%s, 200), jgmt_rsn_cn), memo_cn=coalesce(memo_cn || ' / ', '') || %s
                        WHERE datst_sn=%s AND ltrt_sn = ANY(%s)""", (verdict, reason, f"{user} 판정", dataset_id, ids))
    if approval:
        if approval == "승인":
            bad = conn.execute("SELECT count(*) n FROM hdp.rsch_datst_ltrt WHERE datst_sn=%s AND ltrt_sn = ANY(%s) AND jgmt_cd<>'확인'",
                               (dataset_id, ids)).fetchone()["n"]
            if bad:
                raise ValueError(f"판정이 '확인'이 아닌 논문 {bad}편은 승인할 수 없습니다")
        conn.execute("""UPDATE hdp.rsch_datst_ltrt SET aprv_cd=%s, autzr_id=%s, aprv_dt=now()
                        WHERE datst_sn=%s AND ltrt_sn = ANY(%s)""", (None if approval == "대기" else approval, user, dataset_id, ids))
    # 공개 논문 수가 바뀌므로 그 데이터셋 검색 문서만 다시 셈 (시험 없이 — 논문 수는 검색 결과에 영향 없음)
    conn.execute(f"""UPDATE hdp.srch_doc s SET thss_cnt=(SELECT count(*) FROM hdp.rsch_datst_ltrt dp JOIN hdp.rsch_ltrt p USING (ltrt_sn)
                    WHERE dp.datst_sn=s.datst_sn AND {PUBLIC} AND NOT (p.rcntt_yn = 'Y')) WHERE s.datst_sn=%s""", (dataset_id,))


# ------------------------------------------------------------------ 연구계획서 인용
def to_kb(conn, pmids):
    """PubMed 논문을 인용 가능한 문서(rsch.document — 논문·지식베이스 한 표, v0.3)로 올리고 document_id 를 돌려줌"""
    return [d for d in (_doc_id(conn, pmid) for pmid in pmids) if d]

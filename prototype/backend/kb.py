"""지식베이스(문헌) 저장·검색 - RAG의 'R(Retrieval)' 부분.

검색 = 벡터 유사도(의미) + 키워드 일치 가산점 (하이브리드)
pgvector 가 있으면 DB 안에서 벡터 검색, 없으면 파이썬에서 코사인 계산.
임베딩 AI에 연결할 수 없으면 키워드 검색으로 낮춰서 동작하고, 그 사실을 결과에 표시한다.
"""
import re

from backend.services.ai_gateway import AIError, cosine, embed


def log_usage(conn, doc_ids, used_in, ref_id=None):
    """문서 활용 기록 → cmm.event_log ('문서활용', 대상 = 출처:키)"""
    if not doc_ids:
        return
    conn.execute("""INSERT INTO hdp.com_evt_log (evt_se_cd, evt_cd, trgt_cn, srwrd_cn)
                    SELECT '문서활용', %s, src_cd || ':' || src_idntf_no, %s FROM hdp.rsch_ltrt WHERE ltrt_sn = ANY(%s)""",
                 (used_in, f"ref {ref_id}" if ref_id is not None else None, list(doc_ids)))


def has_pgvector(conn) -> bool:
    """임베딩 칸이 pgvector 형식일 때만 DB 안 벡터 검색 (v0.3 기본은 REAL[] → 파이썬 코사인)"""
    r = conn.execute("""SELECT format_type(atttypid, atttypmod) t FROM pg_attribute
                        WHERE attrelid = 'hdp.rsch_ltrt'::regclass AND attname = 'embd_vctr'""").fetchone()
    return bool(r) and r["t"].startswith("vector")


def _vec_param(conn, v):
    return "[" + ",".join(str(x) for x in v) + "]" if has_pgvector(conn) else [float(x) for x in v]


def doc_text(d: dict) -> str:
    return " ".join(filter(None, [d.get("title"), d.get("abstract") or d.get("ai_summary"), " ".join(d.get("keywords") or []),
                                  " ".join(d.get("keywords_ko") or [])]))


def norm_title(t: str) -> str:
    return re.sub(r"[^0-9a-z가-힣]", "", (t or "").lower())


def quality_flags(d: dict) -> list[str]:
    """수집 메타데이터 품질 점검 (SFR-011 '메타데이터 품질 검증')"""
    f = []
    if len((d.get("title") or "").strip()) < 10:
        f.append("제목 짧음/없음")
    if not (d.get("abstract") or "").strip():
        f.append("요약 없음")
    elif len(d["abstract"]) < 100:
        f.append("요약 짧음")
    if d.get("doc_type") == "논문":
        if not d.get("pub_year"):
            f.append("연도 없음")
        elif not 1950 <= int(d["pub_year"]) <= 2100:
            f.append("연도 이상")
        if not d.get("authors"):
            f.append("저자 없음")
    return f


def upsert_docs(conn, docs: list[dict]):
    """문서 저장(rsch.document) → 중복제거(① 같은 출처·키 ② DOI ③ 영문 제목+연도) → 새 문서만 임베딩. 반환: (신규, 중복)"""
    new_ids = []
    dup = 0
    for d in docs:
        tn = norm_title(d.get("title"))
        if conn.execute("""SELECT 1 FROM hdp.rsch_ltrt WHERE (src_cd=%s AND src_idntf_no=%s)
                           OR (%s::text IS NOT NULL AND lower(doi_no)=lower(%s::text))
                           OR (%s <> '' AND regexp_replace(lower(ttl), '[^0-9a-z가-힣]', '', 'g') = %s AND (pblcn_yr)::int IS NOT DISTINCT FROM %s)""",
                        (d["source"].upper(), d["source_key"], d.get("doi"), d.get("doi"), tn, tn, d.get("pub_year"))).fetchone():
            dup += 1
            continue
        row = conn.execute(
            """INSERT INTO hdp.rsch_ltrt (src_cd, src_idntf_no, doc_type_cd, ttl, ispl_nm, pblcn_yr, abst_cn, kywd_list, url_addr, lang_cd, doi_no)
               VALUES (%(src)s,%(source_key)s,%(doc_type)s,%(title)s,%(journal)s,(%(pub_year)s)::text,%(abstract)s,%(keywords)s,%(url)s,%(lang)s,%(doi)s)
               ON CONFLICT DO NOTHING RETURNING ltrt_sn document_id""",
            {"journal": None, "pub_year": None, "abstract": None, "keywords": [], "url": None, "lang": "en", "doi": None,
             "doc_type": "논문", **d, "src": d["source"].upper()}).fetchone()
        if row:
            new_ids.append(row["document_id"])
        else:
            dup += 1
    if new_ids:
        try:
            embed_docs(conn, new_ids)
        except AIError as e:   # 저장은 하고, 임베딩은 나중에 '전체 재임베딩'으로
            print(f"  ! 임베딩 보류: {e}")
    return len(new_ids), dup


def embed_docs(conn, doc_ids=None, only_missing=False):
    """문서 임베딩 (doc_ids 없으면 전체 - 임베딩 모델을 바꿨을 때 사용)"""
    where = []
    if doc_ids:
        where.append("document_id = ANY(%(ids)s)")
    if only_missing:
        where.append("embd_vctr IS NULL")
    rows = conn.execute("SELECT ltrt_sn doc_id, ttl title, abst_cn abstract, smry_cn ai_summary, kywd_list keywords FROM hdp.rsch_ltrt"
                        + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY ltrt_sn",
                        {"ids": doc_ids}).fetchall()
    for i in range(0, len(rows), 32):
        batch = rows[i:i + 32]
        vecs, model_id = embed(conn, [doc_text(r) for r in batch], kind="passage", ref_type="kb")
        for r, v in zip(batch, vecs):
            conn.execute("UPDATE hdp.rsch_ltrt SET embd_vctr=%s, embd_mdl_nm=%s WHERE ltrt_sn=%s",
                         (_vec_param(conn, v), model_id, r["doc_id"]))
    return len(rows)


# v0.3: 지식베이스 = rsch.document (공개 문헌만). 포털 연구계획서는 신청 문서(aply.application_doc)에서 직접 찾는다
DOC_COLS = """d.ltrt_sn doc_id, d.src_cd source, d.src_idntf_no source_key, d.doc_type_cd doc_type, d.ttl title,
       (SELECT string_agg(coalesce(a.aut_abbr_nm, a.whol_nm), ', ' ORDER BY a.aut_seq) FROM hdp.rsch_ltrt_aut a
         WHERE a.ltrt_sn = d.ltrt_sn AND a.aut_seq <= 6) authors,
       NULL::text org, d.ispl_nm journal, (d.pblcn_yr)::int pub_year, to_date(d.pblcn_ymd, 'YYYYMMDD') pub_date, d.abst_cn abstract, d.url_addr url, d.doi_no doi,
       coalesce(d.kywd_list, '{}') keywords, '{}'::text[] keywords_ko, d.smry_cn ai_summary"""


def docs_by_ids(conn, ids):
    return conn.execute(f"SELECT {DOC_COLS} FROM hdp.rsch_ltrt d WHERE d.ltrt_sn = ANY(%s)", (list(ids or []),)).fetchall()


def search(conn, query: str, k: int = 5, keywords: list[str] | None = None, doc_types: list[str] | None = None,
           exclude_ids: list[int] | None = None, concepts: list[int] | None = None, public: bool = True):
    """문헌 검색 (의미검색 + 키워드 가산점). 반환: (결과 목록, 검색방식 문자열).
    doc_types=['포털 연구계획서'] 이면 제출된 신청 문서에서 키워드로 찾는다 (similar_plans)"""
    if doc_types and "포털 연구계획서" in doc_types:
        return similar_plans(conn, query, k, keywords)
    kws = list(dict.fromkeys(w.lower() for w in (keywords or []) if w and len(w) >= 2))
    params = {"types": doc_types, "k": k * 4, "ex": exclude_ids or []}
    type_sql = " AND d.doc_type_cd = ANY(%(types)s)" if doc_types else ""
    type_sql += " AND NOT (d.ltrt_sn = ANY(%(ex)s)) AND NOT (d.rcntt_yn = 'Y')"
    try:
        qv, model_id = embed(conn, [query], kind="query", ref_type="kb_search")
        qv = qv[0]
        params["m"] = model_id
        if has_pgvector(conn):
            params["q"] = _vec_param(conn, qv)
            rows = conn.execute(f"""SELECT {DOC_COLS}, 1 - (d.embd_vctr <=> %(q)s::vector) AS vec_score
                                    FROM hdp.rsch_ltrt d WHERE d.embd_mdl_nm = %(m)s {type_sql}
                                    ORDER BY d.embd_vctr <=> %(q)s::vector LIMIT %(k)s""", params).fetchall()
        else:
            rows = conn.execute(f"SELECT {DOC_COLS}, d.embd_vctr embedding FROM hdp.rsch_ltrt d WHERE d.embd_mdl_nm = %(m)s {type_sql}",
                                params).fetchall()
            for r in rows:
                r["vec_score"] = cosine(qv, r.pop("embedding") or [0])
            rows = sorted(rows, key=lambda r: (-r["vec_score"], r["doc_id"]))[: k * 4]
        mode = f"의미검색 ({model_id})"
    except AIError as e:
        # 임베딩 AI에 못 붙으면 키워드 검색으로 낮춤 (가짜 점수를 만들지 않음)
        terms = kws or [w.lower() for w in re.findall(r"[0-9A-Za-z가-힣]{2,}", query)][:12]
        params["pats"] = [f"%{t}%" for t in terms] or ["%"]
        rows = conn.execute(f"""SELECT {DOC_COLS}, 0.0 AS vec_score FROM hdp.rsch_ltrt d
                                WHERE (d.ttl ILIKE ANY(%(pats)s) OR d.abst_cn ILIKE ANY(%(pats)s) OR d.smry_cn ILIKE ANY(%(pats)s)) {type_sql}
                                ORDER BY (d.pblcn_yr)::int DESC NULLS LAST, d.ltrt_sn LIMIT 200""", params).fetchall()
        mode = f"키워드 검색 (임베딩 연결 실패: {str(e)[:80]})"
    return _score(rows, kws, k), mode


def _score(rows, kws, k):
    for r in rows:
        text = f'{r["title"]} {r["abstract"] or ""} {r.get("ai_summary") or ""} {" ".join((r.get("keywords") or []) + (r.get("keywords_ko") or []))}'.lower()
        hits = [w for w in kws if w in text]
        r["keyword_hits"] = hits
        r["score"] = round(float(r["vec_score"]) + 0.05 * len(hits), 4)
        r["vec_score"] = round(float(r["vec_score"]), 4)
        r["abstract"] = (r["abstract"] or "")[:400]
    rows = [r for r in rows if r["score"] > 0 or r["keyword_hits"]]
    return sorted(rows, key=lambda r: (-r["score"], r["doc_id"]))[:k]


def similar_plans(conn, query, k=4, keywords=None):
    """비슷한 포털 연구계획서 (SFR-013) — 제출된 신청의 연구계획서 현재본에서 키워드 일치로 찾음.
    v0.2는 제출 때 지식베이스에 복사해 임베딩했으나, v0.3은 신청 문서를 그대로 찾는다(같은 내용 이중 저장 없음)"""
    kws = list(dict.fromkeys(w.lower() for w in (keywords or []) if w and len(w) >= 2)) or \
        [w.lower() for w in re.findall(r"[0-9A-Za-z가-힣]{2,}", query or "")][:12]
    rows = conn.execute("""SELECT a.aply_sn application_id, a.ttl title, a.aplcnt_nm applicant_nm, a.sbmsn_dt submitted_at,
                                  (SELECT string_agg(coalesce(x->>'title','') || ': ' || coalesce(x->>'content',''), E'\n')
                                   FROM jsonb_array_elements(d.sect_cn) x) body
                           FROM hdp.aply_utztn_aply a JOIN hdp.aply_doc d ON d.aply_sn = a.aply_sn
                            AND (d.now_yn = 'Y') AND d.doc_type_cd = '연구계획서'
                           WHERE a.sbmsn_dt IS NOT NULL""").fetchall()
    out = []
    for r in rows:
        text = f'{r["title"]} {r["body"] or ""}'.lower()
        hits = [w for w in kws if w in text]
        if hits:
            out.append({"doc_id": None, "appl_id": r["application_id"], "source": "포털", "source_key": f'APPL-{r["application_id"]}',
                        "doc_type": "포털 연구계획서", "title": r["title"], "authors": "포털 신청자",
                        "pub_year": r["submitted_at"].year if r["submitted_at"] else None, "abstract": (r["body"] or "")[:400],
                        "keyword_hits": hits, "vec_score": 0.0, "score": round(0.05 * len(hits), 4)})
    return sorted(out, key=lambda r: (-r["score"], -r["appl_id"]))[:k], "키워드 일치 (포털 연구계획서)"

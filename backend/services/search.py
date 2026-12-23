"""검색 — 1차 오픈 검색 규칙(DB 함수 hdp.search_full) 호출 · 결과 카드 · 필터 건수 · 의미검색(대화형 AI 전용)

규칙: DB 함수 hdp.search_full (12/8 V0015: 모든 단어 포함 → 0건이면 일반어 빼고 모든 단어 포함, 기관 줄임말은 처음부터)
결과가 5건 미만이면 '유사한 데이터셋'(의미검색)을 따로 붙임 — similar=True 인 검색 화면 API 만
의미검색(임베딩)을 결과에 섞는 것은 대화형 AI(/api/v2/ask)에서만 — 일반 검색의 결과 건수 · 순서는 키워드 규칙만 (11/24)
"""
import logging
import re
import time

from backend.core import config
from backend.core.guard import Breaker
from backend.services.metadata import ACCESS_CD, ACCESS_KO, TOPICS  # noqa: F401


def embed_doc_text(r):
    """검색 문서 1건 → 임베딩할 글. 첫 줄 = 데이터명 (gemini-embedding-2 는 첫 줄을 title 로 씀).
    tools/embed_compare.py 와 같은 글이어야 비교 때 받아 둔 벡터를 그대로 쓸 수 있음 (11/23)"""
    kw = r["keywords"] if isinstance(r["keywords"], list) else [x.strip() for x in str(r["keywords"] or "").split(",") if x.strip()]
    parts = [r["title"] or "",
             f"기관: {r['org_nm'] or ''}",
             f"주제: {', '.join(r['themes'] or [])}",
             f"키워드: {', '.join(kw)}",
             f"기간: {r['period_txt'] or ''}",
             (r["description_txt"] or "")[:1500]]
    return "\n".join(x for x in parts if x.strip())


def embed_search_index(conn, only_missing=True, wait_on_limit=True):
    """검색 문서 임베딩 (관리자 '검색 색인 갱신' 버튼). 버전이 그대로인 문서는 갱신해도 임베딩 유지. 실패 시 AIError
    무료 등급 분당 한도(429)에 걸리면 기다렸다 이어서 (받은 것은 바로 저장)"""
    from backend.services.ai_gateway import AIUnavailable, embed
    rows = conn.execute(f"""SELECT pvsn_sn offering_id, ttl title, inst_nm org_nm, tpc_list themes, kywd_list keywords, clct_prd_cn period_txt, expln_cn description_txt
                            FROM hdp.srch_doc {"WHERE embd_vctr IS NULL" if only_missing else ""} ORDER BY pvsn_sn""").fetchall()
    i, tries = 0, 0
    while i < len(rows):
        b = rows[i:i + 20]
        try:
            vecs, model_id = embed(conn, [embed_doc_text(r) for r in b], kind="passage", ref_type="meta_search")
        except AIUnavailable as e:
            if wait_on_limit and "429" in str(e) and tries < 30:
                tries += 1
                time.sleep(62)
                continue
            raise
        for r, v in zip(b, vecs):
            conn.execute("UPDATE hdp.srch_doc SET embd_vctr=%s, embd_mdl_nm=%s WHERE pvsn_sn=%s", (v, model_id, r["offering_id"]))
        i += len(b)
    return len(rows)


log = logging.getLogger("hdp.search")
_QVEC = {}    # 검색어 벡터 재사용 (같은 검색어를 다시 찾으면 임베딩 호출 안 함 — 무료 한도 절약)
_AI = Breaker()       # 임베딩이 연달아 실패하면 1분 동안 부르지 않음 (검색 결과는 그대로, 유사한 데이터셋만 빠짐)
_VEC = {"key": None, "at": 0.0, "rows": None}


def data_version(conn):
    """데이터 판 — 검색 문서 건수 · 임베딩 건수 · 마지막 갱신 · 내용 요약값"""
    r = conn.execute("""SELECT count(*) n, count(embd_vctr) e, to_char(max(updt_dt), 'YYMMDDHH24MI') t,
                               md5(string_agg(pvsn_cd || ':' || coalesce(ttl, '') || ':' || coalesce(length(expln_cn), 0) || ':' || coalesce(embd_mdl_nm, ''),
                                              ',' ORDER BY pvsn_sn)) h FROM hdp.srch_doc""").fetchone()
    return f"{r['n']}:{r['e']}:{r['t'] or '-'}:{(r['h'] or '')[:10]}"[:40]


def doc_vectors(conn, model_id):
    """검색 문서 벡터 {제공 코드: 벡터} — 자료 판이 같으면 프로세스 안에 두고 다시 씀 (10분마다는 새로 읽음)"""
    key = (model_id, data_version(conn))
    if _VEC["key"] != key or time.time() - _VEC["at"] > 600:
        _VEC.update(rows={r["cd"]: r["v"] for r in conn.execute(
            "SELECT pvsn_cd cd, embd_vctr v FROM hdp.srch_doc WHERE embd_mdl_nm=%s AND embd_vctr IS NOT NULL", (model_id,))}, key=key, at=time.time())
    return _VEC["rows"]


def _query_vec(conn, text):
    """검색어 → 벡터 (같은 검색어는 다시 부르지 않음). 검색 문서를 만든 모델과 다르면(예비 모델로 넘어감) 쓰지 않음 → RuntimeError
    반환: (벡터, 모델) — 대화형 AI 검색의 의미검색 · 결과가 적을 때 '유사한 데이터셋/논문'이 같이 씀 (12/8)"""
    from backend.services.ai_gateway import AIError, embed, embed_endpoint
    doc_model = conn.execute("SELECT embd_mdl_nm m FROM hdp.srch_doc WHERE embd_vctr IS NOT NULL LIMIT 1").fetchone()
    if not doc_model:
        raise RuntimeError("검색 문서 임베딩 없음")
    sq = (text or "").strip()
    ck = (embed_endpoint(conn)["endpoint_id"], sq)
    if ck in _QVEC:
        qv, model_id = _QVEC[ck]
    else:
        if _AI.is_open():
            raise RuntimeError("임베딩 잠시 중지 (연속 실패)")
        try:
            qv, model_id = embed(conn, [sq], kind="query", ref_type="meta_search", timeout_s=config.SEARCH_AI_TIMEOUT)
        except AIError:
            _AI.fail()
            raise
        _AI.ok()
        if len(_QVEC) > 2000:
            _QVEC.clear()
        _QVEC[ck] = (qv, model_id)
    if model_id != doc_model["m"]:     # 주 모델이 아닌 예비 모델로 넘어갔으면 의미검색을 하지 않음 (결과가 날마다 달라지지 않게)
        raise RuntimeError(f"임베딩 모델이 검색 문서와 다름 ({model_id})")
    return qv[0], model_id


SIMILAR_UNDER = 5    # (논문만) 결과가 이보다 적으면 '유사한 논문'을 따로 보여 줌 (12/8). 데이터셋은 12/10부터 결과 수와 상관없이 항상
SIMILAR_MAX = 50     # 유사도 기준값 이상을 가까운 순으로 최대 이만큼 돌려줌 — 화면은 5건 먼저, '더 보기'로 나머지 (12/8)


def similar_min_sim(conn):
    """'유사한 데이터셋/논문' 기준값 — AI 모델 관리 > 검색 임베딩 호출 설정의 similar_min_sim (없으면 대화형 AI의 min_sim).
    값 정하는 근거: batch.search_sim_calib (검색어별 기준값마다 몇 건이 남는지 · 경계 근처 제목)"""
    p = (conn.execute("SELECT clot_stng_cn p FROM hdp.ai_task_mdl WHERE task_mdl_cd = 'embedding'").fetchone() or {}).get("p") or {}
    return float(p.get("similar_min_sim", p.get("min_sim", 0.35)))


def _embed_params(conn):
    """의미검색 기준값 — AI 모델 관리 > 검색 임베딩의 호출 설정(params_json)에서 (모델마다 유사도 눈금이 달라서)"""
    p = (conn.execute("SELECT clot_stng_cn p FROM hdp.ai_task_mdl WHERE task_mdl_cd = 'embedding'").fetchone() or {}).get("p") or {}
    return (float(p.get("min_sim", 0.35)), float(p.get("sim_floor", 0.2)), float(p.get("sim_weight", 6)),
            int(p.get("max_extra", 10)))


# ------------------------------------------------------------------ 검색 (카드 = 제공 단위)
CARD_SQL = """
  SELECT s.pvsn_sn offering_id, s.pvsn_cd offering_cd, s.datst_sn dataset_id, d.datst_cd dataset_cd, s.pvsn_cd dataset_code, s.datst_se_cd category,
         coalesce(s.datst_se_list, ARRAY[s.datst_se_cd]) categories,   -- 12/18 V0023: 데이터 유형 여러 개 (코드표 순)
         d.datst_type_cd dataset_type, d.datst_knd_cd dataset_kind, o.aply_mth_cd access_type_cd, o.acs_url_addr access_url, d.oper_stts_cd lifecycle,
         s.ttl title, s.inst_nm publisher, s.inst_nm org_name, array_to_string(s.kywd_list, ', ') keywords, s.expln_cn description,
         (s.clct_bgng_yr)::int temporal_start, (s.clct_end_yr)::int temporal_end, s.clct_prd_cn period_txt, s.trpr_cnt persons, s.nocs records,
         s.tpc_list themes, s.hlth_ctgry_list health_categories, s.hlth_tpc_list health_themes,   -- 12/15 V0021: 질환 · 데이터 범주 · 보건 주제
         s.cnter_cd channel, s.pvsn_type_cd provider_type, s.dpcn_pvsn_cnt same_data_cnt, s.ptn_cnt_cn patient_txt,
         (SELECT cc.cd_nm FROM hdp.com_cd cc JOIN hdp.com_cd_group cg USING (cd_group_sn) WHERE cg.cd_group_cd = 'APPLY_CHANNEL' AND cc.cd = s.cnter_cd) channel_nm,   -- 12/21 V0025 신청 창구 이름 (의정원 C-03)
         v.ver_seq version_seq, v.datst_ver_sn dataset_version_id, v.aplcn_bgng_dt valid_from, coalesce(v.mdfcn_dt, v.reg_dt) updated_at,
         s.inq_cnt view_cnt, s.aply_cnt apply_cnt, coalesce(s.tbl_cnt, (SELECT count(*) FROM hdp.mtdt_datst_tbl t WHERE t.datst_ver_sn=v.datst_ver_sn)) table_cnt,
         s.thss_cnt paper_cnt, c.ttl catalog_title, s.updt_tmng_nm updated_norm, s.updt_orgtxt_cn updated_raw, d.reg_dt issued_at,
         (SELECT count(DISTINCT dp.ltrt_sn) FROM hdp.rsch_datst_ltrt dp JOIN hdp.rsch_ltrt p USING (ltrt_sn)
           WHERE dp.datst_sn = s.datst_sn AND dp.jgmt_cd = '확인' AND coalesce(dp.aprv_cd, '') <> '반려' AND NOT (p.rcntt_yn = 'Y')
             AND (dp.aprv_cd = '승인' OR dp.jgmt_mnbd_cd = '의정원')) paper_reviewed_cnt   -- 검수된 논문 수 (12/3: 홈 숫자와 같은 기준)
  FROM hdp.srch_doc s JOIN hdp.mtdt_pvsn o USING (pvsn_sn) JOIN hdp.mtdt_datst d ON d.datst_sn = s.datst_sn
  JOIN hdp.mtdt_datst_ver v ON v.datst_ver_sn = s.datst_ver_sn
  LEFT JOIN hdp.mtdt_ctlg c ON c.ctlg_sn = o.ctlg_sn
  WHERE d.oper_stts_cd = '운영'"""


def terms_of(q):
    return [t for t in re.split(r"\s+", (q or "").lower().strip()) if t]


# 0건일 때 넓혀 찾기는 DB 함수 hdp.search_full — 12/8 V0015 부터 '일반어 빼고 다시'(hdp.drop_generic) 한 단계만.
#   예전 '하나라도 → 끝말 떼고 하나라도'(설명서 4쪽 ⑥)는 흔한 단어로 결과가 폭주해 폐지. 아래 strip_suffix 는 이제 쓰지 않음(기록용)
# 의정원 기준의 마지막 단계 '기관 줄임말'은 평소 검색에서 이미 표준명·별칭(hdp.com_inst_nm_list)으로 찾으므로 넓히기 단계로 두지 않음
# (의정원 기준 대비 차이 기록 D-03)
SUFFIX = re.compile(r"(에서|으로|에게|이며|이고|은|는|이|가|을|를|의|에|로|와|과|도|만)$")
SUFFIX_WORDS = ("데이터", "자료", "db", "정보", "현황")


def strip_suffix(q):
    out = []
    for t in terms_of(q):
        x = SUFFIX.sub("", t) if len(t) > 2 else t
        for w in SUFFIX_WORDS:
            if x.endswith(w) and len(x) > len(w) + 1:
                x = x[: -len(w)]
        out.append(x or t)
    return " ".join(out)


def code_names(conn, group, short=False):
    """코드표 이름 목록 (정렬 순서, 사용하는 것만) — 필터 값 목록 (12/15 V0021). short = 화면용 짧은 이름(질환)"""
    nm = "coalesce(v.indct_nm, v.cd_nm)" if short else "v.cd_nm"
    return [r["nm"] for r in conn.execute(f"""SELECT {nm} nm FROM hdp.com_cd v JOIN hdp.com_cd_group g USING (cd_group_sn)
                                              WHERE g.cd_group_cd = %s AND v.use_yn = 'Y' ORDER BY v.sort_seq, v.cd""", (group,))]


def code_map(conn, group, short=False):
    """코드표 이름 → 코드 (12/16: 질환 필터 옆에 KCD 범위를 작게 표시)"""
    nm = "coalesce(v.indct_nm, v.cd_nm)" if short else "v.cd_nm"
    return {r["nm"]: r["cd"] for r in conn.execute(f"""SELECT {nm} nm, v.cd FROM hdp.com_cd v JOIN hdp.com_cd_group g USING (cd_group_sn)
                                                     WHERE g.cd_group_cd = %s AND v.use_yn = 'Y'""", (group,))}


def join_org(org, names):
    """쉼표가 든 기관명이 쉼표로 쪼개져 온 것을 다시 붙임 — 예: '국립대병원 (부산대, 전남대, 경북대)' (12/23). 나머지 값은 그대로"""
    known = {"".join(n.split()): n for n in names if n and "," in n}
    if not org or not known:
        return org
    out, i = [], 0
    while i < len(org):
        for j in range(len(org), i + 1, -1):
            nm = known.get("".join(",".join(org[i:j]).split()))
            if nm:
                out.append(nm)
                i = j
                break
        else:
            out.append(org[i])
            i += 1
    return out


def search(conn, q="", category=None, topic=None, org=None, year_from=None, year_to=None, access=None, sort="relevance",
           limit=200, use_ai=False, channel=None, sem_q=None, similar=False, health_category=None, health_theme=None):
    """반환: {items, facets, mode, relax, total}. 키워드 검색·0건 넓혀 찾기는 DB 함수 hdp.search_full (검색 시험과 같은 함수)
    의미검색(임베딩)은 대화형 AI 검색에서만 씀 — use_ai=True 는 /ask 만 넘김, sem_q = 임베딩할 원래 질문 (11/24 결정)
    같은 조건이면 언제나 같은 결과(재현성): 결과에 들어갈지는 키워드 규칙 + 고정된 임베딩 모델로만 정하고,
    그날 살아 있는 AI 연결에 따라 달라질 수 있는 리랭킹은 쓰지 않음 (11/18, 의정원 기준 대비 차이 기록 D-04)"""
    rows = conn.execute(CARD_SQL + " ORDER BY s.pvsn_sn").fetchall()
    for r in rows:
        r["access_type"] = ACCESS_KO.get(r.pop("access_type_cd"), "링크연결")
    by_cd = {r["offering_cd"]: r for r in rows}
    all_rows = rows      # 필터 목록은 전체 카탈로그 기준으로 고정 (검색·선택에 따라 항목이 사라지지 않게, 11/16 — 차이 기록 D-05)
    org = join_org(org, {r["org_name"] for r in all_rows})
    mode, relax = "전체 목록", None
    if terms_of(q):
        hits = conn.execute("SELECT offering_cd, score, matched, relax_cd, used_q FROM hdp.search_full(%s)", (q,)).fetchall()
        step, used = (hits[0]["relax_cd"], hits[0]["used_q"]) if hits else (None, None)
        mode = {"일반어제외": f"키워드 (일반어를 빼고 '{used}'(으)로 찾음)"}.get(step, "키워드 (모든 단어 포함)")
        if step == "일반어제외":     # 12/8 V0015: 넓히기는 이 한 단계만 (하나라도 · 끝말 떼기 폐지)
            relax = {"step": step, "used_q": used,
                     "notice": f"'{q.strip()}'와(과) 일치하는 데이터가 없어, '{used}'(으)로 찾은 결과를 보여 드립니다."}
        found = []
        for h in hits:
            r = by_cd.get(h["offering_cd"])
            if r:
                r["score"], r["matched"] = float(h["score"] or 0), h["matched"]
                found.append(r)
        if use_ai:
            try:
                from backend.services.ai_gateway import cosine
                min_sim, floor, weight, max_extra = _embed_params(conn)
                qv, model_id = _query_vec(conn, sem_q or q)
                emb = doc_vectors(conn, model_id)
                extra = []
                for r in rows:
                    sim = cosine(qv, emb[r["offering_cd"]]) if r["offering_cd"] in emb else 0
                    r["sim"] = round(sim, 3)
                    if sim >= min_sim and r not in found:       # 키워드에 안 걸린 것 중 충분히 가까운 것만 더함
                        extra.append(r)
                for r in sorted(extra, key=lambda x: -x["sim"])[:max_extra]:   # 더하는 건 가까운 순 최대 N건
                    r["score"] = 0
                    found.append(r)
                for r in found:
                    r["score"] = round(r.get("score", 0) + weight * max(r.get("sim", 0) - floor, 0), 2)
                mode += f" + 의미검색({model_id})"
            except Exception as e:  # noqa: BLE001 - 임베딩 실패 시 키워드 결과 그대로
                mode += f" (의미검색 생략: {str(e)[:60]})"
        rows = found
    for r in rows:
        r.setdefault("score", 0)

    def keep(r, skip=None):
        if skip != "category" and category and not set(category) & set(r.get("categories") or []):   # 12/18: 유형 여러 개 — 하나라도 맞으면
            return False
        if skip != "topic" and topic and not set(topic) & set(r["themes"] or []):
            return False
        if skip != "hcat" and health_category and not set(health_category) & set(r.get("health_categories") or []):
            return False
        if skip != "htheme" and health_theme and not set(health_theme) & set(r.get("health_themes") or []):
            return False
        if skip != "org" and org and (r["org_name"] or "") not in org:
            return False
        if skip != "access" and access and r["access_type"] not in access:
            return False
        if skip != "channel" and channel and r["channel"] not in channel:
            return False
        if skip != "year" and (year_from or year_to):
            s, e = r["temporal_start"], r["temporal_end"]
            if not s and (r.get("period_txt") or "").strip() == "전체":   # 12/16: 기간이 '전체'(원천 표기)면 어떤 연도 조건에도 포함
                return True
            if not s:
                return False
            if year_from and e and e < int(year_from):
                return False
            if year_to and s > int(year_to):
                return False
        return True
    def facet(key, vals_of, limit=None, chosen=None, codes=None):
        """값 목록: 코드표가 있으면 코드표 전체 순서(12/15 — 데이터에 없는 값도 0건으로), 없으면 전체 카탈로그 건수 순 + 지금 조건의 건수"""
        order = list(codes) if codes else [v for v, _ in _count([v for r in all_rows for v in vals_of(r) if v])]
        if limit:
            order = order[:limit] + [v for v in (chosen or []) if v in order[limit:]]
        now = dict(_count([v for r in rows if keep(r, key) for v in vals_of(r) if v]))
        return sorted([(v, now.get(v, 0)) for v in order], key=lambda x: -x[1])   # 12/18: 건수 많은 순(같으면 코드표 순) — 0건은 맨 뒤
    facets = {
        "category": facet("category", lambda r: r.get("categories") or [], codes=code_names(conn, "CATEGORY")),   # 12/18: 유형마다 셈
        "topic": facet("topic", lambda r: r["themes"] or [], codes=code_names(conn, "KCD_CHAPTER", short=True)),
        "hcat": facet("hcat", lambda r: r.get("health_categories") or [], codes=code_names(conn, "HEALTH_CATEGORY")),
        "htheme": facet("htheme", lambda r: r.get("health_themes") or [], codes=code_names(conn, "HEALTH_THEME")),
        "org": facet("org", lambda r: [r["org_name"]]),
        "access": facet("access", lambda r: [r["access_type"]]),
        "channel": facet("channel", lambda r: [r["channel"]]),
    }
    items = [r for r in rows if keep(r)]
    # 최신 = 원천의 '최종 업데이트 일자'(정규화값), 동점은 최신 → 가나다 → ID (의정원 S-04 · R-05와 같음, 11/18)
    def newest(r):
        return "".join(ch for ch in (r.get("updated_norm") or "") if ch.isdigit()).ljust(8, "0")
    items.sort(key=lambda r: (r["title"] or "", r["offering_cd"]))
    items.sort(key=newest, reverse=True)
    # 최신 = 포털 등록일(카탈로그 레코드 최초 발행일, 신규 배지와 같은 기준 — 12/3). 같으면 위 순서(갱신일 → 가나다)
    items.sort(key={"latest": lambda r: -(r["issued_at"].timestamp() if r.get("issued_at") else 0),
                    "views": lambda r: -(r["view_cnt"] or 0)}.get(sort, lambda r: -r["score"]))
    sim_items = []
    # 12/10: 결과 수와 상관없이 항상 — 의학용어(예: 영문 병명 · 약어)는 메타데이터에 낱말이 없어 키워드 검색에 안 걸리는 경우가 많아
    #        의미가 가까운 데이터셋을 결과 아래 따로 보여 줌 (본 결과 건수 · 순서에는 섞지 않음)
    if similar and terms_of(q):
        sim_items = _similar(conn, q, all_rows, {r["offering_id"] for r in items}, keep)
    return {"items": items[:limit], "total": len(items), "facets": facets, "mode": mode, "relax": relax, "similar": sim_items}


def _similar(conn, q, cards, exclude, keep):
    """결과가 적을 때 따로 보여 줄 '유사한 데이터셋' (12/8): 검색어 문장을 임베딩 → 검색 문서와 유사도 기준값 이상, 결과에 이미 있는 것 · 필터에 안 맞는 것 제외,
    가까운 순 최대 SIMILAR_MAX건. 본 결과(건수 · 순서)에는 섞지 않음. 임베딩 실패 · 기준값 이상 없음 → [] (화면은 영역을 숨김)"""
    try:
        from backend.services.ai_gateway import cosine
        min_sim = similar_min_sim(conn)
        qv, model_id = _query_vec(conn, q)
        emb = doc_vectors(conn, model_id)
    except Exception as e:  # noqa: BLE001 - 의미검색 실패 시 영역만 숨김
        log.warning("유사한 데이터셋 생략: %s", str(e)[:120])
        return []
    out = []
    for r in cards:
        if r["offering_id"] in exclude or r["offering_cd"] not in emb or not keep(r):
            continue
        sim = cosine(qv, emb[r["offering_cd"]])
        if sim >= min_sim:
            out.append({**r, "sim": round(sim, 3), "score": r.get("score", 0)})
    out.sort(key=lambda x: -x["sim"])
    seen, res = set(), []
    for r in out:                      # 같은 데이터셋이 창구별로 여러 장이면 한 장만
        if r["dataset_id"] in seen:
            continue
        seen.add(r["dataset_id"])
        res.append(r)
        if len(res) >= SIMILAR_MAX:
            break
    return res


def _count(xs):
    c = {}
    for x in xs:
        c[x] = c.get(x, 0) + 1
    return sorted(c.items(), key=lambda kv: -kv[1])

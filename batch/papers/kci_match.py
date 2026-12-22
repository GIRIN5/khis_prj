"""KCI 검색식 초안(k1) 실행 — 데이터셋별로 KCI 논문 후보를 찾아 건수 · 샘플을 엑셀로 (11/19). DB는 kci 영역 작업표만 씀

실행:  .\\.venv\\Scripts\\python -m batch.papers.kci_match            (전체, 수십 분)
       .\\.venv\\Scripts\\python -m batch.papers.kci_match KNHANES TB  (일부 검색식만)
결과:  data\\papers_work\\kci_query\\KCI_검색식_초안_k1.xlsx  +  kci.kci_query_hit (검색식별로 걸린 논문 — 다음 단계 적재에서 씀)
검색식 고칠 곳: batch.papers.kci_query_rules (한글 검색어 · 병원 한글명 · 추가 조건 · 보건 학술지 한정)
일부만 다시:  .\\.venv\\Scripts\\python -m batch.papers.kci_match CODA MMA   (나머지 결과는 그대로 두고 엑셀은 전체로 다시 만듦)
※ 포털 연구정보(rsch)에는 아직 아무것도 쓰지 않음 (검토 후 적재 단계에서)
"""
import json
import random
import re
import sys
import time
from pathlib import Path

import psycopg

from backend.core import config
from batch.papers import kci_query_rules as SP
from batch.papers import kci_scope as S

OUT = config.ROOT / "data" / "papers_work" / "kci_query"

# ---------------------------------------------------------------- 검색식 문법
TOK = re.compile(r'\s*(?:(\()|(\))|(AND|OR|NOT)(?=[\s(]|$)|"([^"]*)"\[([\w:~]+)\]|([^\s()"\[]+)\[([\w:~]+)\]|([^\s()"]+))')


def tokens(s):
    out, pos = [], 0
    s = s.strip()
    while pos < len(s):
        m = TOK.match(s, pos)
        if not m or m.end() == pos:
            raise ValueError(f"검색식 해석 실패 위치 {pos}: {s[pos:pos + 40]}")
        pos = m.end()
        if m.group(1): out.append(("(",))
        elif m.group(2): out.append((")",))
        elif m.group(3): out.append(("OP", m.group(3)))
        elif m.group(4) is not None: out.append(("T", m.group(4), m.group(5).lower(), True))
        elif m.group(6): out.append(("T", m.group(6), m.group(7).lower(), False))
        else: out.append(("T", m.group(8), "tiab", False))   # 필드 없는 단어 = [tiab]
    return out


def parse(s):
    """우선순위: 괄호 > 왼쪽부터 AND/OR/NOT (PubMed 처럼 왼쪽부터 차례로 묶음)"""
    t = tokens(s)
    i = 0

    def atom():
        nonlocal i
        if t[i][0] == "(":
            i += 1
            n = expr()
            if t[i][0] != ")":
                raise ValueError("괄호 짝이 맞지 않음")
            i += 1
            return n
        x = t[i]; i += 1
        if x[0] != "T":
            raise ValueError(f"검색어 자리에 {x}")
        return ("T", x[1], x[2], x[3])

    def expr():
        nonlocal i
        n = atom()
        while i < len(t) and t[i][0] == "OP":
            op = t[i][1]; i += 1
            r = atom()
            n = ("NOT", n, r) if op == "NOT" else (op, [n, r])
            if op != "NOT" and n[1][0][0] == op:          # 같은 연산 평탄화
                n = (op, n[1][0][1] + [r])
        return n

    n = expr()
    if i != len(t):
        raise ValueError("검색식 끝에 남은 글자")
    return n


def show(n, top=True):
    if n is True: return "(조건 없음)"
    k = n[0]
    if k == "T":
        v, f, q = n[1], n[2], n[3]
        return (f'"{v}"' if q or " " in v else v) + f"[{f}]"
    if k == "NOT":
        return f"{show(n[1], False)} NOT {show(n[2], False)}"
    s = f" {k} ".join(show(c, False) for c in n[1])
    return s if top else f"({s})"


def is_korea(n):
    return n[0] == "T" and n[2] == "tiab" and n[1].lower() in ("korea*", "korea", "korean", "korean*")


def kci_from_pubmed(n):
    """v2c → KCI: Korea* 빼기 · [ad] 한글명 추가. 반환 None = 조건 없음(참)"""
    k = n[0]
    if k == "T":
        if is_korea(n):     # 'Korea' 조건 → 영문 Korea* 또는 국문 한국 · 국내 · 우리나라 (국문 논문은 영문 초록에 Korea가 없을 수 있음)
            return ("OR", [n] + [("T", x, "ko", True) for x in SP.KOREA_KO])
        if n[2] == "ad" and n[1] in SP.AD_DROP:
            return "DROP"
        if n[2] == "ad":
            ko = SP.AFF_KO.get(n[1])
            if ko is None and not n[1].isascii():
                ko = []
            if ko:
                return ("OR", [n] + [("T", x, "ad", True) for x in ko])
        return n
    if k == "NOT":
        return ("NOT", kci_from_pubmed(n[1]), kci_from_pubmed(n[2]))
    kids = [kci_from_pubmed(c) for c in n[1]]
    if k == "AND":
        kids = [c for c in kids if c != "DROP"]
        kids.sort(key=lambda c: 0 if only_field(c, "ad") else 1)     # 소속 조건 먼저 (짧아서 빠름)
        return kids[0] if len(kids) == 1 else ("AND", kids)
    kids = [c for c in kids if c != "DROP"]
    return kids[0] if len(kids) == 1 else ("OR", kids)


def only_field(n, f):
    if n[0] == "T": return n[2] == f
    if n[0] == "NOT": return only_field(n[1], f) and only_field(n[2], f)
    return all(only_field(c, f) for c in n[1])


def nospace(s):
    return re.sub(r"\s+", "", s.lower())


def _re_en(v, prox=None):
    """영문 단어 경계로 찾기. prox=N 이면 PubMed [tiab:~N] 처럼 단어 사이에 N단어까지 끼어도 됨"""
    w = v.lower().rstrip("*")
    gap = r"[^a-z0-9]+" if not prox else r"[^a-z0-9]+(?:[a-z0-9]+[^a-z0-9]+){0,%d}" % prox
    body = gap.join(re.escape(p) for p in re.split(r"[\s\-]+", w) if p)
    tail = "" if v.endswith("*") else r"(?![a-z0-9])"
    return r"(?<![a-z0-9])" + body + tail, max(re.split(r"[\s\-*]+", w), key=len)


def is_acronym(v):
    """CODA · AMI · OMOP 처럼 전부 대문자인 약어 → 대소문자 구분 (coda(음절 끝소리) 같은 일반 단어와 구분)"""
    w = v.rstrip("*")
    return len(re.sub(r"[^A-Z]", "", w)) >= 2 and not re.search(r"[a-z]", w) and " " not in w


def sql(n, P):
    """조각 SQL. 열: t.en(국·영문 제목·초록 소문자) t.ko(국문 제목·초록 띄어쓰기 없앰) t.ad(소속, 띄어쓰기 없앰)"""
    k = n[0]
    if k == "T":
        v, f = n[1], n[2]
        prox = None
        if f.startswith("tiab:~"):
            f, prox = "tiab", int(f.split("~")[1])
        if f == "tiab":
            if is_acronym(v) and not prox:
                body = re.escape(v.rstrip("*")).replace(r"\-", "[- ]?")
                rx = r"(?<![A-Za-z0-9])" + body + ("" if v.endswith("*") else r"(?![A-Za-z0-9])")
                P += [f"%{v.rstrip('*')}%", rx]
                return "(t.raw LIKE %s AND t.raw ~ %s)"
            rx, lit = _re_en(v, prox)
            P += [f"%{lit}%", rx]
            return "(t.en LIKE %s AND t.en ~ %s)"
        col = {"ko": "t.ko", "ad": "t.ad"}.get(f)
        if not col: raise ValueError(f"모르는 필드 [{f}]")
        if v.startswith("~"):
            P.append(nospace(v[1:]))
            return f"({col} ~ %s)"
        P.append(f"%{nospace(v)}%")
        return f"({col} LIKE %s)"
    if k == "NOT":
        return f"({sql(n[1], P)} AND NOT {sql(n[2], P)})"
    return "(" + f" {k} ".join(sql(c, P) for c in n[1]) + ")"


def build(code, pubmed_txt):
    en = kci_from_pubmed(parse(pubmed_txt)) if pubmed_txt else None
    ko = parse(SP.KO[code]) if code in SP.KO else None
    no = parse(SP.KO_NOT[code]) if code in SP.KO_NOT else None
    if en is None and ko is None: raise ValueError("검색식이 비어 있음")
    txt = " OR ".join(f"({show(x)})" for x in (en, ko) if x is not None)
    ex = parse(SP.AND_EXTRA[code]) if code in SP.AND_EXTRA else None
    if ex is not None: txt = f"({txt}) AND ({show(ex)})"
    if no is not None: txt = f"({txt}) NOT ({show(no)})"
    if code in SP.HEALTH_ONLY: txt += "  ※ 의약학 · 보건 관련 학술지만"
    return en, ko, no, txt, ex


# ---------------------------------------------------------------- 실행
def main(only=()):
    t0 = time.time()
    dsn = config.portal_dsn() if config else __import__("os").environ["KQ_DSN"]
    OUT.mkdir(parents=True, exist_ok=True)
    with psycopg.connect(dsn) as c:
        q = lambda s, a=None: c.execute(s, a).fetchall()  # noqa: E731
        base = q("SELECT srch_cnd_cd query_cd, srch_cnd_cn query_txt, rul_inpt_cn spec_json, srch_nocs hit_cnt FROM hdp.rsch_srch_cnd WHERE srch_cnd_bndl_cd = %s "
                 "AND src_cd = 'PUBMED' AND (use_yn = 'Y') ORDER BY srch_cnd_cd", (SP.BASE_SET,))
        codes = [b[0] for b in base] + [k for k in SP.KO if k not in {b[0] for b in base}]
        print(f"■ 검색식 {len(base)}개 (PubMed {SP.BASE_SET} 기준) — 해석 확인")
        Q = []
        for code, ptxt, spec, hit in base:
            try:
                Q.append((code, ptxt, spec or {}, hit) + build(code, ptxt))
            except Exception as e:
                print(f"  ! {code}: {e}")
        print(f"  해석 성공 {len(Q)}개 ({time.time() - t0:.0f}초)")

        print(f"■ 검색 대상 준비 — 발행연도 {SP.MIN_YEAR}년 이후 KCI 전체 (분야 제한 없음)")
        c.execute("DROP TABLE IF EXISTS kq_text")
        c.execute(r"""CREATE TEMP TABLE kq_text AS
            SELECT a.article_id,
                   lower(concat_ws(' ', a.title, a.title_en, a.abstract, a.abstract_en)) en,
                   regexp_replace(lower(concat_ws(' ', a.title, a.abstract)), '\s+', '', 'g') ko,
                   coalesce(au.ad, '') ad,
                   concat_ws(' ', a.title, a.title_en, a.abstract, a.abstract_en) raw,
                   coalesce(""" + S.where_sql("a", min_year=None) + r""", FALSE) health
            FROM kci.kci_article a
            LEFT JOIN (SELECT u.article_id, regexp_replace(lower(string_agg(u.affiliation, ' | ')), '\s+', '', 'g') ad
                       FROM kci.kci_author u JOIN kci.kci_article x ON x.article_id = u.article_id AND x.pub_year >= %s
                       GROUP BY u.article_id) au ON au.article_id = a.article_id
            WHERE a.pub_year >= %s""", (SP.MIN_YEAR, SP.MIN_YEAR))
        n_all = q("SELECT count(*) FROM kq_text")[0][0]
        print(f"  {n_all:,}편 ({time.time() - t0:.0f}초)")
        c.execute("""CREATE TABLE IF NOT EXISTS kci.kci_query_hit (set_cd VARCHAR(20), query_cd VARCHAR(40), article_id VARCHAR(20),
                     by_en BOOLEAN, by_ko BOOLEAN, run_at TIMESTAMPTZ DEFAULT now(), PRIMARY KEY (set_cd, query_cd, article_id))""")
        c.execute("DELETE FROM kci.kci_query_hit WHERE set_cd = %s" + (" AND query_cd = ANY(%s)" if only else ""),
                  (SP.SET_CD, list(only)) if only else (SP.SET_CD,))
        c.commit()

        print("■ 검색")
        R = {}
        run = [q_ for q_ in Q if not only or q_[0] in only]
        for i, (code, ptxt, spec, phit, en, ko, no, txt, ex) in enumerate(run, 1):
            t1 = time.time()
            P = []
            e = sql(en, P) if en is not None else "FALSE"
            k = sql(ko, P) if ko is not None else "FALSE"
            cond = []
            if ex is not None: cond.append(sql(ex, P))
            if code in SP.HEALTH_ONLY: cond.append("t.health")
            w = (" AND " + " AND ".join(cond)) if cond else ""
            c.execute(f"""INSERT INTO kci.kci_query_hit (set_cd, query_cd, article_id, by_en, by_ko)
                          SELECT %s, %s, article_id, m_en, m_ko FROM (SELECT t.article_id, {e} m_en, {k} m_ko FROM kq_text t
                          WHERE TRUE{w}) z WHERE m_en OR m_ko""", [SP.SET_CD, code] + P)
            if no is not None:   # NOT 은 따로 지움 (식 안의 열 이름을 그대로 쓰기 위해)
                P2 = []
                c.execute(f"""DELETE FROM kci.kci_query_hit h USING kq_text t WHERE h.set_cd = %s AND h.query_cd = %s
                              AND t.article_id = h.article_id AND {sql(no, P2)}""", [SP.SET_CD, code] + P2)
            c.commit()
            n, ne, nk = q("SELECT count(*), count(*) FILTER (WHERE by_en), count(*) FILTER (WHERE by_ko) FROM kci.kci_query_hit "
                          "WHERE set_cd = %s AND query_cd = %s", (SP.SET_CD, code))[0]
            print(f"  [{i:3}/{len(run)}] {code:14} {n:6,}건 (PubMed식 {ne:,} · 한글 추가식 {nk:,})  {time.time() - t1:4.0f}초")
        for code, n, ne, nk in q("SELECT query_cd, count(*), count(*) FILTER (WHERE by_en), count(*) FILTER (WHERE by_ko) "
                                 "FROM kci.kci_query_hit WHERE set_cd = %s GROUP BY 1", (SP.SET_CD,)):
            R[code] = (n, ne, nk)
        write_xlsx(c, Q, R, n_all)
    print(f"끝 ({(time.time() - t0) / 60:.1f}분)")


def write_xlsx(c, Q, R, n_all):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    q = lambda s, a=None: c.execute(s, a).fetchall()  # noqa: E731
    FN = "맑은 고딕"; thin = Side(style="thin", color="A6A6A6"); BOX = Border(left=thin, right=thin, top=thin, bottom=thin)
    GRAY = PatternFill("solid", fgColor="D9D9D9"); LT = PatternFill("solid", fgColor="F2F2F2")

    def put(ws, r, col, v, bold=False, fill=None, wrap=True, size=9, align="left"):
        x = ws.cell(r, col, v); x.font = Font(name=FN, size=size, bold=bold); x.border = BOX
        x.alignment = Alignment(horizontal=align, vertical="top", wrap_text=wrap)
        if fill: x.fill = fill

    titles = dict(q("""SELECT o, string_agg(DISTINCT s.ttl, ' | ') FROM hdp.srch_doc s, LATERAL (SELECT s.pvsn_cd o) z GROUP BY o"""))
    in_rsch = dict(q("""SELECT h.query_cd, count(DISTINCT h.article_id) FROM kci.kci_query_hit h JOIN kci.kci_article a USING (article_id)
                         JOIN hdp.rsch_ltrt d ON lower(d.doi_no) = lower(a.doi) WHERE h.set_cd = %s GROUP BY 1""", (SP.SET_CD,)))
    wb = Workbook()
    ws = wb.active; ws.title = "1. 검색식"
    H = ["No", "검색식 코드", "데이터", "제공 수", "KCI 검색식 (초안)", "결과", "PubMed식으로", "한글 추가식으로", "PubMed 결과(참고)", "이미 연구정보에 있음(DOI)", "검토 의견"]
    for j, h in enumerate(H, 1): put(ws, 1, j, h, True, GRAY, align="center")
    for i, (code, ptxt, spec, phit, en, ko, no, txt, ex) in enumerate(Q, 1):
        offs = spec.get("offerings") or []
        nm = " | ".join(dict.fromkeys(t for o in offs for t in (titles.get(o) or "").split(" | ") if t))
        n, ne, nk = R.get(code, (0, 0, 0))
        vals = [i, code, (spec.get("note") + "\n" if spec.get("note") else "") + nm[:300], len(offs), txt, n, ne, nk, phit, in_rsch.get(code, 0), ""]
        for j, v in enumerate(vals, 1): put(ws, i + 1, j, v, align="right" if j in (1, 4, 6, 7, 8, 9, 10) else "left")
    for col, w in zip("ABCDEFGHIJK", [5, 16, 36, 6, 90, 8, 8, 8, 10, 10, 30]): ws.column_dimensions[col].width = w
    ws.freeze_panes = "C2"; ws.auto_filter.ref = f"A1:K{len(Q) + 1}"

    ws = wb.create_sheet("2. 샘플")
    H = ["검색식 코드", "걸린 식", "발행연도", "학술지", "학술지 분야", "제목", "영문 제목", "저자 소속(앞 2명)", "KCI 주소", "맞음/아님"]
    for j, h in enumerate(H, 1): put(ws, 1, j, h, True, GRAY, align="center")
    r = 2
    random.seed(19)
    for code, *_ in Q:
        rows = q("""SELECT h.by_en, h.by_ko, a.pub_year, a.journal_name, coalesce(a.journal_field, a.category), a.title, a.title_en,
                           (SELECT string_agg(coalesce(u.affiliation, ''), '; ' ORDER BY u.seq) FROM kci.kci_author u
                            WHERE u.article_id = a.article_id AND u.seq <= 2), a.url
                    FROM kci.kci_query_hit h JOIN kci.kci_article a USING (article_id) WHERE h.set_cd = %s AND h.query_cd = %s""",
                 (SP.SET_CD, code))
        for x in random.sample(rows, min(10, len(rows))):
            by = "둘 다" if x[0] and x[1] else ("PubMed식" if x[0] else "한글 추가식")
            vals = [code, by] + list(x[2:]) + [""]
            for j, v in enumerate(vals, 1): put(ws, r, j, v, fill=LT if Q.index(next(z for z in Q if z[0] == code)) % 2 else None)
            r += 1
    for col, w in zip("ABCDEFGHIJ", [14, 8, 7, 22, 24, 50, 50, 34, 20, 9]): ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"; ws.auto_filter.ref = f"A1:J{max(r - 1, 1)}"

    ws = wb.create_sheet("3. 기준")
    notes = [
        ("검색 대상", f"KCI 논문 중 발행연도 {SP.MIN_YEAR}년 이후 {n_all:,}편. 학술지 분야로 거르지 않음"),
        ("검색식 구성", "PubMed 검색식(v2c)을 옮긴 영문식 OR 데이터별 한글식. 같은 데이터 · 같은 코드로 관리"),
        ("영문식", "PubMed 검색어를 KCI 제목 · 초록(국문 · 영문 모두)에서 찾음. 영문 약어가 국문 초록에 섞여 있어 국문도 함께 봄\n"
                 "'Korea' 조건은 영문 Korea 또는 국문 '한국 · 국내 · 우리나라'로 넓힘 (국문 논문은 영문 초록에 Korea가 없을 수 있음)"),
        ("소속 조건", "병원 단독 데이터는 저자 소속에 병원 이름이 있어야 함. 영문 이름 + 한글 이름(예: Seoul National University Hospital → 서울대학교병원)\n"
                   "이름이 겹치는 병원은 구분 (서울대학교병원 ≠ 분당서울대학교병원)"),
        ("대문자 약어", "CODA · AMI · OMOP처럼 전부 대문자인 약어는 대소문자를 구분 (언어학의 coda 같은 일반 단어 제외)"),
        ("보건 학술지 한정", "PubMed는 그 자체가 의학 DB라 검색어가 일반적이어도 의학 논문만 나오지만 KCI는 전 분야라서, "
                         "일반 단어가 많은 검색식(" + ", ".join(sorted(SP.HEALTH_ONLY)) + ")은 의약학 · 보건 관련 학술지로 한정"),
        ("한글식", "공공 데이터는 데이터의 한글 이름 · 줄임말 · 운영기관(예: 국민건강영양조사, 국건영). 띄어쓰기는 무시"),
        ("결과의 뜻", "'이 데이터를 썼을 수 있는 후보'. 데이터 이름이 그냥 언급된 논문도 섞여 있음 → 다음 단계에서 규칙 → AI → 담당자 판정"),
        ("검토 방법", "2번 시트 샘플에 맞음/아님 표시 · 1번 시트 검토 의견에 빠진 이름이나 빼야 할 단어를 적어 주면 검색식에 반영"),
    ]
    for i, (a, b) in enumerate(notes, 1):
        put(ws, i, 1, a, True, GRAY); put(ws, i, 2, b, size=10)
    ws.column_dimensions["A"].width = 14; ws.column_dimensions["B"].width = 120
    f = OUT / f"KCI_검색식_초안_{SP.SET_CD}.xlsx"
    wb.save(f)
    print(f"■ 엑셀: {f}")


if __name__ == "__main__":
    main(tuple(sys.argv[1:]))

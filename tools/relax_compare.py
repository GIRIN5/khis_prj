"""0건 넓혀 찾기 방식 비교 (11/24) — 읽기만 함, DB·검색 결과는 바꾸지 않음

준비:  .\\.venv\\Scripts\\pip install kiwipiepy openpyxl
실행:  .\\.venv\\Scripts\\python -m tools.relax_compare
결과:  data\\ai\\넓혀찾기_비교_261124.xlsx (+ 화면 요약)

비교하는 방식 (모두 1단계는 같음: 검색어 그대로 '모든 단어 포함' — 여기서 걸리면 넓히지 않음)
  A 현행      : 조사·끝말 정규식으로 떼고 다시 → 그래도 0건이면 단어 중 하나라도 (srch.search_full)
  B 형태소    : Kiwi 형태소 분석으로 검색어 정리(조사·어미 제거, 붙여 쓴 말 분리, '데이터·자료' 같은 일반어 제거)
                → '모든 단어 포함' → 0건이면 0건 그대로
  C 형태소+N-1: B 다음에도 0건이면 '단어 하나만 빠져도 되게'(최소 일치) — 많이 맞은 순, 점수 순
  D 형태소+흔한말 빼기: B 다음에도 0건이면 데이터에 가장 흔한 단어부터 하나씩 빼며 다시 (드문 단어는 끝까지 남김)
검색어 묶음 = 시험 케이스 + 문제가 된 검색어 + 예상 질의 + 실제 이용 기록 중 지금 0건이었던 검색어
"""
import itertools
import math
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from common import config

OUT = Path(__file__).resolve().parent.parent / "data" / "ai" / "넓혀찾기_비교_261124.xlsx"
GENERIC = {"데이터", "자료", "정보", "db", "데이터셋", "dataset", "현황자료"}
KEEP = ("NNG", "NNP", "NR", "SL", "SN", "SH", "XR")
FIXED = ["결핵", "국립암센터 암", "2007", "결핵 환자", "결핵환자", "당뇨 코호트",
         "상기도", "상기도 감염", "심정지 환자 데이터", "급성 심장정지", "코로나19 확진자", "응급실 손상 환자",
         "당뇨병 환자 데이터", "치매 코호트 자료", "암 환자의 사망 데이터", "소아 비만", "흡연과 폐암", "임산부 데이터를",
         "고혈압 약물 처방", "정신건강 실태조사", "건강검진 결과 데이터", "노인 낙상", "코로나 백신 부작용", "심근경색 레지스트리",
         "유방암 임상 데이터", "희귀질환", "질병청 감염병", "심평원 청구 자료", "산모 출산", "뇌졸중 환자 영상", "대장암 수술 후 생존",
         "청소년 건강행태", "만성콩팥병", "강도 높은 운동", "정도 관리", "농도 측정 환경", "서울대병원 폐암", "아산병원 데이터",
         "COPD 레지스트리", "MRI 영상 데이터", "유전체 데이터", "사망원인 통계", "의료급여 수급자", "장애인 건강", "자살 시도자"]


def strict(c, q, any_=False):
    if not q.strip():
        return []
    return c.execute("SELECT offering_cd, title, score FROM srch.search_lv1(%s, %s)", (q, any_)).fetchall()


def make_kiwi(c):
    from kiwipiepy import Kiwi
    k = Kiwi()
    for r in c.execute("SELECT DISTINCT name_nm n FROM cmm.org_name WHERE is_search UNION SELECT DISTINCT org_nm FROM srch.search_doc WHERE org_nm IS NOT NULL"):
        n = (r["n"] or "").strip()
        if 1 < len(n) <= 20 and " " not in n:
            k.add_user_word(n, "NNP", 0)       # 기관명·줄임말은 쪼개지 않게
    return k


def kiwi_terms(k, q):
    ts = [t.form.lower() for t in k.tokenize(q) if t.tag.startswith(KEEP)]
    if len(ts) > 1:
        ts = [t for t in ts if t not in GENERIC] or ts
    out = []
    for t in ts:
        if t not in out:
            out.append(t)
    return out


def run_A(c, q):
    rows = c.execute("SELECT offering_cd, title, score, relax_cd, used_q FROM srch.search_full(%s)", (q,)).fetchall()
    return rows, (rows[0]["relax_cd"] or "") if rows else "", rows[0]["used_q"] if rows else ""


def run_B(c, k, q):
    terms = kiwi_terms(k, q)
    return strict(c, " ".join(terms)), terms


def run_C(c, terms):
    if len(terms) < 2:
        return [], ""
    best = {}
    for sub in itertools.combinations(terms, len(terms) - 1):
        for r in strict(c, " ".join(sub)):
            b = best.setdefault(r["offering_cd"], {**r, "hit": 0})
            b["score"] = max(b["score"], r["score"])
    # 몇 단어가 맞았는지 다시 셈 (단어별 단독 검색)
    single = {t: {r["offering_cd"] for r in strict(c, t)} for t in terms}
    for cd, b in best.items():
        b["hit"] = sum(cd in s for s in single.values())
    rows = sorted(best.values(), key=lambda r: (-r["hit"], -float(r["score"]), r["title"]))
    return rows, f"{len(terms) - 1}/{len(terms)} 단어 이상"


def run_D(c, terms, df):
    t = list(terms)
    dropped = []
    while len(t) > 1:
        t.sort(key=lambda x: -df.get(x, 0))
        dropped.append(t.pop(0))
        rows = strict(c, " ".join(t))
        if rows:
            return rows, "뺀 단어: " + ", ".join(dropped)
    return [], "뺀 단어: " + ", ".join(dropped) if dropped else ""


def top(rows, n=5):
    return " / ".join(f"{r['title']}" for r in rows[:n])


def main():
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        k = make_kiwi(c)
        total = c.execute("SELECT count(*) n FROM srch.search_doc").fetchone()["n"]
        logq = [r["q"] for r in c.execute("""SELECT DISTINCT trim(query_txt) q FROM cmm.event_log
                                             WHERE event_cd='SEARCH' AND query_txt IS NOT NULL AND length(trim(query_txt)) BETWEEN 1 AND 100""")]
        qs = list(FIXED)
        zero_log = [q for q in logq if q not in qs and not strict(c, q)]
        qs += zero_log
        df_cache = {}

        def df(t):
            if t not in df_cache:
                df_cache[t] = len(strict(c, t))
            return df_cache[t]

        res = []
        for q in qs:
            s0 = strict(c, q)
            a_rows, a_step, a_used = run_A(c, q)
            b_rows, terms = run_B(c, k, q)
            if s0:                                         # 1단계에서 걸리면 넓히기 없음 — 방식 간 차이 없음
                c_rows, c_note, d_rows, d_note = s0, "", s0, ""
                b_rows = s0
            elif b_rows:
                c_rows, c_note, d_rows, d_note = b_rows, "", b_rows, ""
            else:
                c_rows, c_note = run_C(c, terms)
                d_rows, d_note = run_D(c, terms, {t: df(t) for t in terms})
            res.append({"q": q, "src": "이용 기록 0건" if q in zero_log else "고정 묶음", "strict": len(s0),
                        "kiwi": " · ".join(terms), "df": " · ".join(f"{t}({df(t)})" for t in terms),
                        "A": a_rows, "A_note": (a_step + (f" '{a_used}'" if a_step else "")) if not s0 else "넓히지 않음",
                        "B": b_rows, "C": c_rows, "C_note": c_note, "D": d_rows, "D_note": d_note})
        write(res, total)
        print(f"검색 문서 {total}건 · 검색어 {len(res)}개 (이용 기록 0건 {len(zero_log)}개 포함)")
        print(f"{'검색어':<16} {'1단계':>4} | {'A현행':>6} {'B형태소':>7} {'C N-1':>6} {'D흔한말':>7} | 형태소 정리")
        for r in res:
            if r["strict"]:
                continue
            print(f"{r['q'][:16]:<16} {r['strict']:>4} | {len(r['A']):>6} {len(r['B']):>7} {len(r['C']):>6} {len(r['D']):>7} | {r['kiwi']}")
        print(f"\n엑셀: {OUT}")


def write(res, total):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "요약"
    head = ["검색어", "출처", "1단계(그대로) 건수", "형태소 정리", "단어별 데이터 수",
            "A 현행 건수", "A 단계", "A 상위 5", "B 형태소 건수", "B 상위 5",
            "C 형태소+N-1 건수", "C 기준", "C 상위 5", "D 흔한말 빼기 건수", "D 뺀 단어", "D 상위 5", "검토 의견"]
    ws.append(head)
    for r in res:
        ws.append([r["q"], r["src"], r["strict"], r["kiwi"], r["df"],
                   len(r["A"]), r["A_note"], top(r["A"]), len(r["B"]), top(r["B"]),
                   len(r["C"]), r["C_note"], top(r["C"]), len(r["D"]), r["D_note"], top(r["D"]), ""])
    hdr = PatternFill("solid", fgColor="1F3864")
    for cell in ws[1]:
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), hdr
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    zero = PatternFill("solid", fgColor="FFF2CC")
    for row in ws.iter_rows(min_row=2):
        if row[2].value == 0:
            for cell in row:
                cell.fill = zero
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for col, w in zip("ABCDEFGHIJKLMNOPQ", [18, 12, 9, 18, 22, 8, 16, 45, 8, 45, 8, 12, 45, 8, 16, 45, 25]):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "B2"
    d = wb.create_sheet("상세 (0건만)")
    d.append(["검색어", "방식", "순위", "제공ID", "데이터명", "점수", "맞은 단어 수"])
    for r in res:
        if r["strict"]:
            continue
        for m in ("A", "B", "C", "D"):
            for i, x in enumerate(r[m][:15], 1):
                d.append([r["q"], m, i, x["offering_cd"], x["title"], float(x["score"] or 0), x.get("hit")])
    for cell in d[1]:
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), hdr
    for col, w in zip("ABCDEFG", [18, 6, 6, 10, 50, 8, 10]):
        d.column_dimensions[col].width = w
    g = wb.create_sheet("안내")
    for line in (__doc__ or "").strip().splitlines():
        g.append([line])
    g.append([f"검색 문서 {total}건 기준 · 노란 줄 = 검색어 그대로는 0건이라 넓혀 찾기가 일어나는 경우"])
    g.column_dimensions["A"].width = 120
    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)


if __name__ == "__main__":
    main()

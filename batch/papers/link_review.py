"""논문 연결 표본 검수 (11/19) — 자동 분류의 정확도를 재고, 보류 건을 사람이 판정

공개 기준: 판정 '확인'이면 화면에 공개 ('자동 분류' 표시). 사람은 전부가 아니라 표본만 봄.

실행 (hdp-proto 폴더):
  .\\.venv\\Scripts\\python -m batch.papers.link_review                       표본 엑셀 만들기 (DB 그대로)
  .\\.venv\\Scripts\\python -m batch.papers.link_review --import 파일.xlsx     채운 엑셀 읽어 정확도 계산 + 반영 미리보기
  .\\.venv\\Scripts\\python -m batch.papers.link_review --import 파일.xlsx --apply   DB 반영

엑셀
  시트 '표본 검수' : 자동 분류된 공개 연결에서 무작위 — 규칙·KCI 50, 규칙·PubMed 50, AI 50
                     '사람 판정' 칸에 맞음 / 틀림 / 모름
  시트 '보류'      : KCI 검색식 후보 중 '보류' 전부 — '사람 판정' 칸에 확인 / 제외 / 보류
반영 (--apply)
  맞음·확인 → 판정 '확인' + 담당자 승인 (화면 '검수 완료')
  틀림·제외 → 판정 '제외' (화면에서 빠짐), 판정자 '사람'
  모름·보류·빈칸 → 그대로
결과 정확도 = 맞음 / (맞음 + 틀림), 구분별. 의정원 보고용 숫자
"""
import argparse
import random
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from backend.core import config

OUT = config.ROOT / "data" / "papers_work" / "link_review"
KCI_URL = "https://www.kci.go.kr/kciportal/ci/sereArticleSearch/ciSereArtiView.kci?sereArticleSearchBean.artiId="
COLS = ["번호", "구분", "데이터", "논문 제목", "영문 제목", "연도", "학술지", "원문", "판정 근거", "초록 (앞부분)", "사람 판정", "메모", "dataset_id", "document_id"]
BASE = """SELECT dd.datst_sn dataset_id, dd.ltrt_sn document_id, dd.jgmt_mnbd_cd judged_by_cd, coalesce(dd.bss_cn, dd.jgmt_rsn_cn) reason,
                 d.src_cd source_cd, d.src_idntf_no source_key, d.ttl title, d.eng_ttl title_en, (d.pblcn_yr)::int pub_yr, d.ispl_nm venue_nm, d.abst_cn abstract_txt,
                 coalesce((SELECT ttl title FROM hdp.srch_doc s WHERE s.datst_sn = dd.datst_sn LIMIT 1), ds.datst_cd) ds_title
          FROM hdp.rsch_datst_ltrt dd JOIN hdp.rsch_ltrt d USING (ltrt_sn) JOIN hdp.mtdt_datst ds USING (datst_sn)"""
WHO = "연결 표본 검수"


def make(conn, n):
    rnd = random.Random(int(date.today().strftime("%y%m%d")))
    pub = conn.execute(BASE + " WHERE dd.jgmt_cd = '확인' AND dd.aprv_cd IS NULL AND NOT (d.rcntt_yn = 'Y') "
                              "AND dd.jgmt_mnbd_cd IN ('규칙', 'AI')").fetchall()
    grp = defaultdict(list)
    for r in pub:
        g = "AI" if r["judged_by_cd"] == "AI" else f"규칙·{'KCI' if r['source_cd'] == 'KCI' else 'PubMed'}"
        grp[g].append(r)
    sample = []
    for g in ("규칙·KCI", "규칙·PubMed", "AI"):
        for r in rnd.sample(grp[g], min(n, len(grp[g]))):
            sample.append((g, r))
    hold = conn.execute(BASE + " WHERE dd.jgmt_cd = '보류' AND dd.memo_cn LIKE 'KCI 검색식%%' ORDER BY ds_title, (d.pblcn_yr)::int DESC").fetchall()
    print("■ 자동 분류 공개 연결:", ", ".join(f"{g} {len(v):,}" for g, v in sorted(grp.items())))
    print(f"■ 표본 {len(sample)}건 · 보류 {len(hold)}건")

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = Workbook()

    def sheet(ws, rows, choices):
        ws.append(COLS)
        for i, (g, r) in enumerate(rows, 1):
            url = KCI_URL + r["source_key"] if r["source_cd"] == "KCI" else f"https://pubmed.ncbi.nlm.nih.gov/{r['source_key']}/"
            ws.append([i, g, r["ds_title"], r["title"], r["title_en"], r["pub_yr"], r["venue_nm"], url, r["reason"],
                       (r["abstract_txt"] or "")[:600], None, None, r["dataset_id"], r["document_id"]])
            c = ws.cell(ws.max_row, 8); c.hyperlink = url; c.value = "KCI" if r["source_cd"] == "KCI" else "PubMed"; c.font = Font(color="0563C1", underline="single")
        dv = DataValidation(type="list", formula1=f'"{choices}"', allow_blank=True); ws.add_data_validation(dv)
        dv.add(f"K2:K{max(ws.max_row, 2)}")
        for c in ws[1]:
            c.font = Font(bold=True); c.fill = PatternFill("solid", fgColor="D9D9D9")
        ws.cell(1, 11).fill = PatternFill("solid", fgColor="FFF2CC")
        for col, w in zip("ABCDEFGHIJKLMN", [6, 11, 24, 46, 30, 7, 18, 8, 40, 60, 10, 20, 8, 8]):
            ws.column_dimensions[col].width = w
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(vertical="top", wrap_text=c.column in (3, 4, 5, 9, 10))
        ws.column_dimensions["M"].hidden = ws.column_dimensions["N"].hidden = True
        ws.freeze_panes = "D2"

    ws = wb.active; ws.title = "표본 검수"; sheet(ws, sample, "맞음,틀림,모름")
    sheet(wb.create_sheet("보류"), [("보류", r) for r in hold], "확인,제외,보류")
    g = wb.create_sheet("안내")
    for line in ["표본 검수: 이 논문이 '데이터' 칸의 데이터를 실제 분석 자료로 썼는가?",
                 "  맞음 = 연결이 맞음 / 틀림 = 이 데이터를 안 씀(인용만, 다른 자료, 약어 다른 뜻 등) / 모름 = 초록만으로 판단 불가",
                 "보류: 확인 / 제외 / 보류(그대로 둠)",
                 "판정 근거는 자동 분류가 그렇게 본 이유. 초록이 잘려 있으면 '원문' 링크로 확인",
                 "빈칸은 반영하지 않음. 일부만 채워도 됨",
                 "다 채운 뒤: python -m batch.papers.link_review --import 이 파일"]:
        g.append([line])
    g.column_dimensions["A"].width = 110
    OUT.mkdir(parents=True, exist_ok=True)
    f = OUT / f"연결_표본검수_{date.today():%y%m%d}.xlsx"
    wb.save(f)
    print(f"■ 엑셀: {f}")


def load(conn, path, apply):
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    acc = defaultdict(Counter)
    todo = []
    for name in ("표본 검수", "보류"):
        if name not in wb.sheetnames:
            continue
        ws = wb[name]
        h = {c.value: i for i, c in enumerate(ws[1])}
        for row in ws.iter_rows(min_row=2, values_only=True):
            v = (row[h["사람 판정"]] or "").strip() if isinstance(row[h["사람 판정"]], str) else ""
            ds, doc = row[h["dataset_id"]], row[h["document_id"]]
            if not ds or not doc:
                continue
            g = row[h["구분"]]
            if name == "표본 검수":
                acc[g][v or "빈칸"] += 1
                if v == "맞음":
                    todo.append((ds, doc, "확인", "승인", row[h["메모"]]))
                elif v == "틀림":
                    todo.append((ds, doc, "제외", None, row[h["메모"]]))
            else:
                acc["보류"][v or "빈칸"] += 1
                if v in ("확인", "제외"):
                    todo.append((ds, doc, v, "승인" if v == "확인" else None, row[h["메모"]]))
    print("■ 정확도 (맞음 / (맞음+틀림))")
    for g in ("규칙·KCI", "규칙·PubMed", "AI"):
        c = acc.get(g)
        if not c:
            continue
        k = c["맞음"] + c["틀림"]
        print(f"  {g:10} {c['맞음'] / k * 100 if k else 0:5.1f}%  (맞음 {c['맞음']} · 틀림 {c['틀림']} · 모름 {c['모름']} · 빈칸 {c['빈칸']})")
    if "보류" in acc:
        c = acc["보류"]; print(f"  보류 판정   확인 {c['확인']} · 제외 {c['제외']} · 보류 {c['보류']} · 빈칸 {c['빈칸']}")
    print(f"■ 반영할 연결 {len(todo)}건: 검수 완료 {sum(1 for t in todo if t[3] == '승인')} · 제외 {sum(1 for t in todo if t[2] == '제외')}")
    if not apply:
        print("DB에 반영하려면 --apply 를 붙여 다시 실행"); return
    ds_ids = set()
    for ds, doc, verdict, appr, memo in todo:
        conn.execute("""UPDATE hdp.rsch_datst_ltrt SET jgmt_cd = %s, jgmt_mnbd_cd = '사람', jgmt_dt = now(),
                               jgmt_rsn_cn = left(coalesce(%s, jgmt_rsn_cn), 200),
                               aprv_cd = %s, autzr_id = CASE WHEN %s::text IS NULL THEN NULL ELSE %s END,
                               aprv_dt = CASE WHEN %s::text IS NULL THEN NULL ELSE now() END,
                               memo_cn = coalesce(memo_cn || ' / ', '') || %s
                        WHERE datst_sn = %s AND ltrt_sn = %s""",
                     (verdict, "표본 검수: 틀림" if verdict == "제외" else None, appr, appr, WHO, appr,
                      f"{date.today():%m/%d} 표본 검수 {verdict}" + (f" ({memo})" if memo else ""), int(ds), int(doc)))
        ds_ids.add(int(ds))
    if ds_ids:
        conn.execute("CALL hdp.refresh_search_safe(%s::bigint[], %s, %s, %s)", (sorted(ds_ids), "논문 연결 표본 검수", WHO, False))
    print(f"■ 반영 완료 ({len(ds_ids)}개 데이터셋 논문 수 다시 셈)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=50, help="구분별 표본 수")
    ap.add_argument("--import", dest="imp", default="")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    conn = psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True)
    if a.imp:
        load(conn, a.imp, a.apply)
    else:
        make(conn, a.n)
    return 0


if __name__ == "__main__":
    sys.exit(main())

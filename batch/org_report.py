"""기관명 현황표 뽑기 (읽기 전용 — DB 를 바꾸지 않음) — 11/25

  .\\.venv\\Scripts\\python -m batch.org_report

결과: data/org/기관명_현황_YYMMDD.xlsx
  1. 기관 현황   : 사용 중인 기관마다 데이터셋 수 · 다른 이름 · 상위 기관 · 전국 병원 인허가 대조 결과
  2. 중복 의심   : 띄어쓰기·괄호·'대학교→대' 등을 없애고 보면 같아지는 기관 묶음
  3. 기관 아님?  : 플랫폼·카탈로그·컨소시엄처럼 '기관'이 아닌 것으로 보이는 이름
  4. 분류 확인   : 설립 구분이 빈 기관(컨소시엄 제외) · 상위 기관과 설립 구분이 다른 기관 (12/3)
인허가 대조: data/org/전국_병원_인허가.xlsx (영업중·정상만) — 일치 / 비슷 / 없음
"""
import re
from collections import defaultdict
from datetime import datetime

import psycopg
from psycopg.rows import dict_row

from backend.core import config

ORG = config.ROOT / "data" / "org"
NOT_ORG = re.compile(r"플랫폼|카탈로그|컨소시엄|포털|센터\)|K-CURE|CODA|DataON|AI ?Hub|빅데이터|사업단", re.I)


def norm(s):
    s = re.sub(r"\(의법\)|\(재\)|\(사\)|재단법인|사단법인|학교법인|의료법인", "", s or "")
    s = re.sub(r"\([^)]*\)", "", s)
    s = s.replace("대학교", "대").replace("의과대학", "의대").replace("부속", "").replace("서울특별시", "서울")
    return re.sub(r"[\s·\-]", "", s)


def hosp_names():
    from openpyxl import load_workbook
    ws = load_workbook(ORG / "전국_병원_인허가.xlsx", read_only=True).active
    it = ws.iter_rows(values_only=True)
    head = next(it)
    i_nm, i_st, i_ty, i_ad = (head.index(k) for k in ("BPLC_NM", "DTL_SALS_STTS_NM", "BZSTAT_SE_NM", "LOTNO_ADDR"))
    out = {}
    for r in it:
        if r[i_nm] and r[i_st] in ("영업중", "정상"):
            out[r[i_nm].strip()] = (r[i_ty] or "", (r[i_ad] or "").split(" ")[0])
    return out


def main():
    hosp = hosp_names()
    hn = defaultdict(list)
    for k in hosp:
        hn[norm(k)].append(k)
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        orgs = c.execute("""
            SELECT o.inst_sn org_id, o.inst_cd org_cd, o.inst_nm org_nm, o.inst_type_cd org_type_cd, o.fndn_se_cd found_type_cd, p.inst_nm parent_nm, p.fndn_se_cd parent_found,
                   (SELECT count(DISTINCT v.datst_sn) FROM hdp.mtdt_datst_ver v JOIN hdp.mtdt_datst d USING (datst_sn)
                     WHERE v.pvsn_inst_sn = o.inst_sn AND d.now_ver_sn = v.datst_ver_sn) ds_cnt,
                   (SELECT count(*) FROM hdp.mtdt_ctlg k WHERE k.pblcn_inst_sn = o.inst_sn) cat_cnt,
                   (SELECT string_agg(n.inst_nm || '(' || n.nm_type_cd || ')', ', ' ORDER BY n.nm_type_cd, n.inst_nm)
                      FROM hdp.com_inst_nm_list n WHERE n.inst_sn = o.inst_sn AND n.inst_nm <> o.inst_nm) names
              FROM hdp.com_inst o LEFT JOIN hdp.com_inst p ON p.inst_sn = o.up_inst_sn
             WHERE (o.use_yn = 'Y') ORDER BY o.inst_cd""").fetchall()
    rows, groups = [], defaultdict(list)
    for o in orgs:
        nm = o["org_nm"]
        if nm in hosp:
            m, cand = "일치", nm
        elif hn.get(norm(nm)):
            m, cand = "비슷", ", ".join(hn[norm(nm)][:3])
        else:
            core = norm(nm)
            c2 = [k for k in hosp if len(core) >= 4 and (core in norm(k) or norm(k) in core) and len(norm(k)) >= 4][:3]
            m, cand = ("후보" if c2 else "없음"), ", ".join(c2)
        is_hosp = bool(re.search(r"병원|의료원|의원", nm))
        rows.append([o["org_cd"], nm, o["org_type_cd"] or "", o["found_type_cd"] or "", o["ds_cnt"], o["cat_cnt"], o["parent_nm"] or "", o["names"] or "",
                     m if is_hosp else "(병원 아님)", cand if is_hosp else "", "예" if NOT_ORG.search(nm) else ""])
        groups[norm(nm)].append(o)
    dup = [[k, o["org_cd"], o["org_nm"], o["ds_cnt"]] for k, g in groups.items() if len(g) > 1 for o in g]
    chk = [[o["org_cd"], o["org_nm"], o["org_type_cd"], o["found_type_cd"] or "", o["parent_nm"] or "",
            "설립 구분 비어 있음" if not o["found_type_cd"] else f"상위 기관({o['parent_found']})과 다름"]
           for o in orgs if (not o["found_type_cd"] and o["org_type_cd"] != "컨소시엄")
           or (o["parent_found"] and o["found_type_cd"] and o["found_type_cd"] != o["parent_found"])]

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active; ws.title = "1. 기관 현황"
    ws.append(["기관코드", "기관명(지금)", "기관 유형", "설립 구분", "데이터셋 수", "카탈로그 수", "상위 기관", "다른 이름(검색용)", "인허가 대조", "인허가 이름 후보", "기관 아님?"])
    for r in rows:
        ws.append(r)
    ws2 = wb.create_sheet("2. 중복 의심"); ws2.append(["비교 키", "기관코드", "기관명", "데이터셋 수"])
    for r in dup:
        ws2.append(r)
    ws3 = wb.create_sheet("3. 기관 아님"); ws3.append(["기관코드", "기관명", "데이터셋 수", "카탈로그 수"])
    for r in rows:
        if r[10]:
            ws3.append([r[0], r[1], r[4], r[5]])
    ws4 = wb.create_sheet("4. 분류 확인"); ws4.append(["기관코드", "기관명", "기관 유형", "설립 구분", "상위 기관", "확인할 점"])
    for r in chk:
        ws4.append(r)
    for s in wb:
        for cell in s[1]:
            cell.font = Font(bold=True, color="FFFFFF"); cell.fill = PatternFill("solid", fgColor="263D6B")
        for col in s.columns:
            s.column_dimensions[col[0].column_letter].width = min(48, max(10, max(len(str(x.value or "")) for x in col) * 1.6))
        s.freeze_panes = "A2"
    out = ORG / f"기관명_현황_{datetime.now():%y%m%d}.xlsx"
    wb.save(out)
    from collections import Counter
    cnt = Counter(r[8] for r in rows)
    print(f"사용 중 기관 {len(rows)}곳 · 데이터셋 가진 기관 {sum(1 for r in rows if r[4])}곳")
    print("인허가 대조: " + " · ".join(f"{k} {v}" for k, v in cnt.items()))
    print(f"중복 의심 {len({r[0] for r in dup})}묶음 · 기관 아님? {sum(1 for r in rows if r[10])}곳")
    print(f"분류 확인 {len(chk)}곳 (설립 구분 비어 있음 · 상위 기관과 다름)")
    print(f"저장: {out}")


if __name__ == "__main__":
    main()

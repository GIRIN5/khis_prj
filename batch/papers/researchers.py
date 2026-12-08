"""연구자 명단 만들기 — 의정원 R-10(동일인 판정) · R-11(동명이인 판정 규칙)을 그대로 (11/19)

실행 (hdp-proto 폴더):
  .\\.venv\\Scripts\\python -m batch.papers.researchers            미리보기 — 몇 명이 나오는지 · 확인할 사례 엑셀 (DB 그대로)
  .\\.venv\\Scripts\\python -m batch.papers.researchers --apply    rsch.researcher 를 다시 만들고 저자 행(document_author)에 연구자 연결
  옵션 --approved : 판정 '확인' + 승인된 논문만 (기본은 판정 '확인'인 논문 전체 — 승인 전이라도 명단은 만들어 둠)
  .\.venv\Scripts\python -m batch.papers.researchers --import data\\papers_work\\researcher\\연구자_확인목록_YYMMDD.xlsx
                    확인 목록의 '같은 사람 묶음' 번호를 사람 판정 규칙으로 넣기 → 그다음 --apply

순서
  0. 저자 채우기: PubMed 논문 중 저자 행이 없는 문서 → PubMed 원본(pmd.pmd_author)에서 복사 (이름 · 약칭 · ORCID · 첫 소속)
  1. 대상: 판정 '확인'인 (데이터셋, 논문) 연결이 하나라도 있는 논문의 저자. 연구단 · 컨소시엄 같은 단체 저자는 뺌
  2. 이름 표기(소문자 · 기호 제거, 국문은 띄어쓰기 제거)마다 따로 시작 (R-10)
  3. 근거가 있을 때만 같은 사람:
       같은 ORCID / 같은 표기면서 한쪽만 ORCID / 같은 기관 계열  (STRICT_FAMILY 참고)
     서로 다른 ORCID 는 합치지 않음 · ORCID 없이 기관 계열이 둘 이상이면 계열별로 나눔 (R-11 '기관여러곳')
     같은 ORCID 가 다른 이름에 붙으면 가장 많이 붙은 이름의 것으로 봄 (R-11 'ORCID오류')
  4. 사람 판정(rsch.researcher_rule, 의정원 연구자확인 시트)이 최우선: '같은 사람'이면 합치고 '보정'이면 그 연구자로
  5. 같은 이름이 둘 이상으로 나뉘면 연구자키에 '-ORCID끝4자리', ORCID 가 없으면 '-기관계열'
  KCI 저자는 국문 이름만 있어 PubMed 저자와 같은 사람으로 합치지 않음 (이름 표기가 달라 자연히 따로 잡힘)
결과: data/papers_work/researcher/연구자_확인목록_YYMMDD.xlsx — 같은 이름이 여러 연구자로 나뉜 사례 전체 (논문 수 많은 순 · 기존 사람 판정도 함께 보여 줌)
"""
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from backend.core import config

OUT = config.ROOT / "data" / "papers_work" / "researcher"
# 같은 표기 + ORCID 가 하나뿐일 때, ORCID 없는 행을 기관 계열이 달라도 합칠지.
#   False(기본) = 의정원 R-11 그대로 합침 — 여러 기관에 걸친 연구자(예: Kyungdo Han 숭실대 · 가톨릭대)가 둘로 갈라지지 않음
#   True        = 기관 계열이 다르면 나눔 — 이름만 같은 다른 사람(예: Hyung Woo Kim 호흡기 · 신장)은 가르지만 다기관 연구자가 갈라짐
STRICT_FAMILY = False
GROUP = re.compile(r"consortium|investigators|study group|working group|collaborat|committee|network|society|association|team\b|"
                   r"연구단|위원회|컨소시엄|연구회|학회|협의체", re.I)
# 기관 계열 (C-10): 병원 → 소속 대학 · 개편 기관 → 현재 이름 · 같은 기관 다른 표기 → 하나로
FAMILY = [
    (r"yonsei|severance|연세대|세브란스", "연세대학교"), (r"seoul national university|서울대", "서울대학교"),
    (r"korea university|고려대", "고려대학교"), (r"sungkyunkwan|samsung medical|kangbuk samsung|samsung changwon|성균관|삼성서울|강북삼성|삼성창원", "성균관대학교"),
    (r"university of ulsan|asan medical|gangneung asan|ulsan university|울산대|아산병원|아산의료원", "울산대학교"),
    (r"catholic university of korea|st\.? mary|가톨릭대|성모병원", "가톨릭대학교"), (r"kyung ?hee|경희대", "경희대학교"),
    (r"hanyang|한양대", "한양대학교"), (r"chung-?ang|중앙대", "중앙대학교"), (r"ewha|이화여|이대", "이화여자대학교"),
    (r"ajou|아주대", "아주대학교"), (r"inha|인하대", "인하대학교"), (r"hallym|sacred heart|한림대|성심병원", "한림대학교"),
    (r"konkuk|건국대", "건국대학교"), (r"kyungpook|경북대", "경북대학교"), (r"pusan national|부산대", "부산대학교"),
    (r"chonnam|전남대", "전남대학교"), (r"chungnam|충남대", "충남대학교"), (r"chungbuk|충북대", "충북대학교"),
    (r"jeonbuk|chonbuk|전북대", "전북대학교"), (r"kangwon|강원대", "강원대학교"), (r"gachon|gil medical|가천대|길병원", "가천대학교"),
    (r"soonchunhyang|순천향", "순천향대학교"), (r"inje|paik|인제대|백병원", "인제대학교"), (r"keimyung|dongsan|계명대|동산", "계명대학교"),
    (r"dong-?a university|동아대", "동아대학교"), (r"yeungnam|영남대", "영남대학교"), (r"wonkwang|원광대", "원광대학교"),
    (r"chosun|조선대", "조선대학교"), (r"eulji|을지대", "을지대학교"), (r"\bcha\b|cha university|cha bundang|차의과", "차의과학대학교"),
    (r"konyang|건양대", "건양대학교"), (r"dongguk|동국대", "동국대학교"), (r"soongsil|숭실대", "숭실대학교"), (r"korea advanced institute|kaist", "KAIST"),
    (r"disease control|kdca|질병관리|국립보건연구원|national institute of health", "질병관리청"), (r"national cancer center|국립암센터", "국립암센터"),
    (r"national health insurance service|국민건강보험|ilsan hospital|일산병원", "국민건강보험공단"),
    (r"health insurance review|hira|건강보험심사평가원", "건강보험심사평가원"), (r"national medical center|국립중앙의료원", "국립중앙의료원"),
    (r"korea institute for health and social|kihasa|한국보건사회연구원", "한국보건사회연구원"),
]
FAMILY = [(re.compile(p, re.I), f) for p, f in FAMILY]


ORCID_RE = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")


def norm_name(n):
    n = (n or "").strip()
    return re.sub(r"\s+", "", n) if re.search(r"[가-힣]", n) else re.sub(r"[^0-9a-z]", "", n.lower())


def family(aff):
    a = aff or ""
    for rx, f in FAMILY:
        if rx.search(a):
            return f
    m = re.search(r"([가-힣]{2,}(?:대학교|대학|병원|의료원|연구원|센터|공단|청|처|원))", a)
    if m:
        return m.group(1)
    for seg in re.split(r"[,;]", a):
        if re.search(r"universit|hospital|institute|center|centre|college|school|agency|service|ministry|corporation|company|inc\b", seg, re.I):
            return re.sub(r"[^0-9a-z]", "", seg.lower())[:40] or None
    return None


def build(rows, rules):
    """rows: dict(document_id, author_no, last_no, full_nm, orcid, aff). 반환: {행 키: 연구자키}, 연구자 정보, 확인 사례"""
    by_name = defaultdict(list)
    for r in rows:
        r["nk"] = norm_name(r["full_nm"])
        r["fam"] = family(r["aff"])
        o = (r["orcid"] or "").strip().upper()
        r["orcid"] = o if ORCID_RE.match(o) else None          # 형식이 깨진 ORCID(자리 빠짐 등)는 없는 것으로
        if r["nk"]:
            by_name[r["nk"]].append(r)
    # ORCID오류: 같은 ORCID 가 여러 이름에 붙으면 가장 많이 붙은 이름만 인정
    oc = defaultdict(Counter)
    for r in rows:
        if r["orcid"] and r["nk"]:
            oc[r["orcid"]][r["nk"]] += 1
    bad = {(o, nk) for o, c in oc.items() if len(c) > 1 for nk in c if nk != c.most_common(1)[0][0]}
    orcid_err = len(bad)
    for r in rows:
        if r["orcid"] and (r["orcid"], r["nk"]) in bad:
            r["orcid"] = None
    assign, cases = {}, []
    for nk, rs in by_name.items():
        orcids = sorted({r["orcid"] for r in rs if r["orcid"]})
        fam_of = defaultdict(set)
        for r in rs:
            if r["orcid"] and r["fam"]:
                fam_of[r["orcid"]].add(r["fam"])
        groups = defaultdict(list)                  # 내부 그룹 키 → 행
        for r in rs:
            if r["orcid"]:
                groups[("o", r["orcid"])].append(r)
        rest = [r for r in rs if not r["orcid"]]
        rest_fams = {r["fam"] for r in rest if r["fam"]}
        for r in rest:
            if len(orcids) == 1:
                o = orcids[0]
                # 같은 표기 + 한쪽만 ORCID → 같은 사람. 단 기관 계열이 분명히 다르면 나눔
                if not STRICT_FAMILY or not r["fam"] or not fam_of[o] or r["fam"] in fam_of[o]:
                    groups[("o", o)].append(r); continue
            elif len(orcids) > 1 and r["fam"]:
                hit = [o for o in orcids if r["fam"] in fam_of[o]]
                if len(hit) == 1:
                    groups[("o", hit[0])].append(r); continue
            if not orcids and len(rest_fams) <= 1:
                groups[("n", "")].append(r); continue
            groups[("f", r["fam"] or "기관미상")].append(r)
        # 연구자키
        keys = list(groups)
        for g in keys:
            if len(keys) == 1:
                k = nk
            elif g[0] == "o":
                k = f"{nk}-{g[1][-4:]}"
            else:
                k = f"{nk}-{re.sub(r'[^0-9a-z가-힣]', '', (g[1] or '').lower())}"
            for r in groups[g]:
                assign[(r["document_id"], r["author_no"])] = k
        if len(keys) > 1:
            why = "나뉨" if len(orcids) >= 2 or (orcids and len(keys) > 1) else "기관여러곳"
            info = {}
            for g in keys:
                k = assign[(groups[g][0]["document_id"], groups[g][0]["author_no"])]
                info[k] = (len({r["document_id"] for r in groups[g]}), next((r["orcid"] for r in groups[g] if r["orcid"]), ""),
                           ", ".join(f for f, _ in Counter(r["fam"] for r in groups[g] if r["fam"]).most_common(2)),
                           (Counter(r["aff"] for r in groups[g] if r["aff"]).most_common(1) or [("", 0)])[0][0][:150])
            cases.append((why, rs[0]["full_nm"], nk, info))
    # 사람 판정 (R-03): 보정 → 그 연구자로 · '같은 사람' → 대상 키를 그 키로 합침
    applied, missing = Counter(), 0
    keyset = set(assign.values())
    for u in rules:
        if u["rule_kind_cd"] == "보정" and u["researcher_tag"]:
            for (d, a), k in list(assign.items()):
                if (u["document_id"] is None or d == u["document_id"]) and norm_name(u["full_nm"]) == k.split("-")[0]:
                    assign[(d, a)] = u["researcher_tag"]; applied["보정"] += 1
        elif u["decision_cd"] == "같은 사람" and u["target_keys"]:
            tag = u["researcher_tag"]
            targets = [t for t in u["target_keys"] if t in keyset]
            if not targets:
                missing += 1; continue
            for (d, a), k in list(assign.items()):
                if k in targets:
                    assign[(d, a)] = tag
            applied["같은 사람"] += 1
        elif u["decision_cd"] == "다른 사람":
            applied["다른 사람(그대로 나눔)"] += 1
    return assign, cases, applied, missing, orcid_err


def main(apply=False, approved=False):
    dsn = config.portal_dsn() if config else __import__("os").environ["KQ_DSN"]
    with psycopg.connect(dsn, row_factory=dict_row) as c:
        q = lambda s, a=None: c.execute(s, a).fetchall()  # noqa: E731
        cond = "verdict_cd = '확인'" + (" AND aprv_cd = '승인'" if approved else "")
        # 0) 저자 채우기 (PubMed 원본)
        if q("SELECT to_regclass('pmd.pmd_author') IS NOT NULL ok")[0]["ok"]:
            k = c.execute(f"""INSERT INTO hdp.rsch_ltrt_aut (ltrt_sn, aut_seq, whol_nm, aut_abbr_nm, orcid_no, ogdp_cn)
                SELECT d.ltrt_sn, a.seq, coalesce(nullif(trim(coalesce(a.fore_name,'') || ' ' || coalesce(a.last_name,'')), ''), a.collective),
                       nullif(trim(coalesce(a.last_name,'') || ' ' || coalesce(a.initials,'')), ''), left(a.orcid, 19), a.affiliations[1]
                FROM hdp.rsch_ltrt d JOIN pmd.pmd_author a ON a.pmid = d.src_idntf_no AND coalesce(a.role, '저자') = '저자'
                WHERE d.src_cd = 'PUBMED' AND NOT EXISTS (SELECT 1 FROM hdp.rsch_ltrt_aut x WHERE x.ltrt_sn = d.ltrt_sn)
                  AND d.ltrt_sn IN (SELECT ltrt_sn document_id FROM hdp.rsch_datst_ltrt WHERE {cond})
                ON CONFLICT DO NOTHING""").rowcount
            print(f"■ 저자 채우기 (PubMed 원본 → rsch.document_author): {k:,}행")
        else:
            print("■ 저자 채우기: pmd 없음 — 건너뜀")
        rows = q(f"""SELECT a.ltrt_sn document_id, a.aut_seq author_no, a.whol_nm full_nm, a.orcid_no orcid, a.ogdp_cn aff,
                            max(a.aut_seq) OVER (PARTITION BY a.ltrt_sn) last_no
                     FROM hdp.rsch_ltrt_aut a WHERE a.ltrt_sn IN (SELECT ltrt_sn document_id FROM hdp.rsch_datst_ltrt WHERE {cond})""")
        ndoc = len({r["document_id"] for r in rows})
        rows = [r for r in rows if r["full_nm"] and not GROUP.search(r["full_nm"])]
        print(f"■ 대상: 판정 '확인'{' + 승인' if approved else ''} 논문 {ndoc:,}편 · 저자 기록 {len(rows):,}건 (단체 저자 제외)")
        rules = q("SELECT rul_se_cd rule_kind_cd, ltrt_sn document_id, whol_nm full_nm, rscr_tag_nm researcher_tag, rsn_cd reason_cd, trgt_rscr_idntf_no_list target_keys, jgmt_cd decision_cd FROM hdp.rsch_rscr_rul")
        assign, cases, applied, missing, orcid_err = build(rows, rules)
        per = defaultdict(list)
        for r in rows:
            k = assign.get((r["document_id"], r["author_no"]))
            if k:
                per[k].append(r)
        names = len({r["nk"] for r in rows})
        print(f"■ 이름 표기 {names:,}개 → 연구자 {len(per):,}명 · ORCID 있는 연구자 {sum(1 for v in per.values() if any(x['orcid'] for x in v)):,}명")
        print(f"  나뉜 이름 {len(cases):,}개 · ORCID오류 처리 {orcid_err:,} · 사람 판정 적용 {dict(applied)} · 대상 키를 못 찾은 판정 {missing:,}")
        known = defaultdict(list)                      # 이름 표기 키 → 기존 사람 판정 (의정원 연구자확인 시트 등)
        for u in rules:
            if u["researcher_tag"]:
                known[u["researcher_tag"].split("-")[0]].append(f"{u['decision_cd'] or u['rule_kind_cd']} ({u['reason_cd'] or ''})")
        new_cases = sorted(cases, key=lambda x: -sum(v[0] for v in x[3].values()))
        if apply:
            c.execute("UPDATE hdp.rsch_ltrt_aut SET rscr_sn = NULL WHERE rscr_sn IS NOT NULL")
            c.execute("DELETE FROM hdp.rsch_rscr")
            for k, rs in per.items():
                nm = Counter(r["full_nm"] for r in rs).most_common(1)[0][0]
                orc = Counter(r["orcid"] for r in rs if r["orcid"]).most_common(1)
                orgs = [f for f, _ in Counter(r["fam"] for r in rs if r["fam"]).most_common(3)]
                docs = {r["document_id"] for r in rs}
                rid = c.execute("""INSERT INTO hdp.rsch_rscr (rscr_idntf_no, indct_nm, orcid_no, main_inst_nm_list, thss_cnt, praut_thss_cnt, craut_thss_cnt)
                                   VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING rscr_sn researcher_id""",
                                (k[:100], nm[:300], orc[0][0] if orc else None, orgs or None, len(docs),
                                 len({r["document_id"] for r in rs if r["author_no"] == 1}),
                                 len({r["document_id"] for r in rs if r["author_no"] == r["last_no"] and r["last_no"] > 1}))).fetchone()["researcher_id"]
                c.execute("UPDATE hdp.rsch_ltrt_aut SET rscr_sn = %s WHERE (ltrt_sn, aut_seq) IN (SELECT * FROM unnest(%s::bigint[], %s::int[]))",
                          (rid, [r["document_id"] for r in rs], [r["author_no"] for r in rs]))
            c.commit()
            print(f"■ 반영 완료: rsch.researcher {len(per):,}명")
        else:
            c.commit()            # 저자 채우기(0번)는 그대로 둠 — 원본 복사라 미리보기에서도 안전
            print("■ 미리보기 (연구자 명단은 그대로 — 반영하려면 --apply)")
        top = sorted(per.items(), key=lambda x: -len({r['document_id'] for r in x[1]}))[:10]
        print("■ 논문 수 상위 10명: " + " · ".join(f"{Counter(r['full_nm'] for r in v).most_common(1)[0][0]}({len({r['document_id'] for r in v})})" for _, v in top))
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        OUT.mkdir(parents=True, exist_ok=True)
        wb = Workbook(); ws = wb.active; ws.title = "확인 목록"
        H = ["순위", "이름", "이름 표기 키", "이름 논문 수 합", "연구자키", "논문 수", "ORCID", "기관 계열", "대표 소속(원문)", "기존 사람 판정",
             "같은 사람 묶음", "판정자", "메모"]
        ws.append(H)
        for x in ws[1]:
            x.font = Font(bold=True); x.fill = PatternFill("solid", fgColor="D9D9D9")
        YEL = PatternFill("solid", fgColor="FFF2CC"); BAND = PatternFill("solid", fgColor="F2F2F2")
        for i, (why, nm, nk, info) in enumerate(new_cases, 1):
            items = sorted(info.items(), key=lambda x: -x[1][0])
            # 자동 제안: 같은 기관 계열 안에서 ORCID 없는 묶음 → 그 계열에서 논문이 가장 많은 ORCID 연구자에 붙임 (사람이 확인 · 수정)
            sug, lead = {}, {}
            for k, (n, o, f, _) in items:
                fam = (f or "").split(", ")[0]
                if o and fam and fam not in lead:
                    lead[fam] = k
            for k, (n, o, f, _) in items:
                fam = (f or "").split(", ")[0]
                if not o and fam in lead:
                    sug[k] = sug[lead[fam]] = sorted(lead).index(fam) + 1
            tot = sum(v[0] for v in info.values())
            for k, (n, o, f, aff) in items:
                ws.append([i, nm, nk, tot, k, n, o or "", f or "기관 미상", aff, " / ".join(known.get(nk, [])),
                           sug.get(k, ""), "자동 제안" if k in sug else "", ""])
                for x in ws[ws.max_row]:
                    x.alignment = Alignment(vertical="top", wrap_text=x.column == 9)
                    if i % 2 == 0: x.fill = BAND
                ws.cell(ws.max_row, 11).fill = YEL
        for col, w in zip("ABCDEFGHIJKLM", [6, 18, 16, 9, 30, 7, 21, 22, 60, 18, 10, 10, 30]): ws.column_dimensions[col].width = w
        ws.freeze_panes = "E2"; ws.auto_filter.ref = f"A1:M{ws.max_row}"
        g = wb.create_sheet("안내")
        for t in ["같은 이름이 여러 연구자로 나뉜 사례입니다. 이름별 논문 수가 많은 순 — 위쪽부터 보면 화면에서 눈에 띄는 중복이 먼저 정리됩니다.",
                  "같은 사람이라고 판단한 연구자키 줄에 '같은 사람 묶음' 칸에 같은 번호를 적습니다 (이름마다 1, 2 …). 번호가 없는 줄은 그대로 둡니다.",
                  "'자동 제안' = 같은 기관 계열에서 ORCID 없는 묶음을 그 계열의 대표 ORCID 연구자에 붙인 제안입니다. 맞으면 두고, 틀리면 지우거나 고칩니다.",
                  "다른 ORCID 끼리 같은 사람이면(예: 같은 학과 · 같은 연구 분야) 같은 번호를 적으면 됩니다. 판정자 칸에 이름을 적으면 기록에 남습니다.",
                  "가져오기:  .\\.venv\\Scripts\\python -m batch.papers.researchers --import data\\researcher\\(이 파일 이름)  →  그다음 --apply"]:
            g.append([t])
        g.column_dimensions["A"].width = 140
        f = OUT / f"연구자_확인목록_{date.today():%y%m%d}.xlsx"; wb.save(f)
        print(f"■ 나뉜 사례 {len(new_cases):,}건 (논문 수 많은 순 · 기존 사람 판정이 있는 것 {sum(1 for x in new_cases if x[2] in known):,}건 포함) → {f}")
    except Exception as e:  # noqa: BLE001
        print(f"  (확인 목록 엑셀 생략: {e})")


def import_rules(path, who="담당자"):
    """확인 목록 엑셀의 '같은 사람 묶음' 번호를 사람 판정 규칙(rsch.researcher_rule)으로 넣기 — 같은 이름 안에서 같은 번호 = 같은 사람"""
    from openpyxl import load_workbook
    ws = load_workbook(path, read_only=True, data_only=True)["확인 목록"]
    groups = defaultdict(list)                         # (이름 키, 번호) → [(연구자키, 논문 수, 판정자, 메모, 이름)]
    for r in list(ws.iter_rows(min_row=2, values_only=True)):
        r = list(r) + [None] * 13
        nk, key, n, num, by, memo, nm = r[2], r[4], r[5] or 0, r[10], r[11], r[12], r[1]
        if nk and key and num not in (None, ""):
            groups[(nk, str(num).strip())].append((key, n, by, memo, nm))
    dsn = config.portal_dsn() if config else __import__("os").environ["KQ_DSN"]
    n = Counter()
    with psycopg.connect(dsn, row_factory=dict_row) as c:
        for (nk, num), ks in groups.items():
            if len(ks) < 2:
                n["한 줄뿐인 묶음 (건너뜀)"] += 1; continue
            ks.sort(key=lambda x: -x[1])
            tag, targets = ks[0][0], sorted(k for k, *_ in ks)
            by = next((x[2] for x in ks if x[2]), who)
            memo = " / ".join(str(x[3]) for x in ks if x[3]) or None
            if c.execute("SELECT 1 FROM hdp.rsch_rscr_rul WHERE rscr_tag_nm = %s AND trgt_rscr_idntf_no_list = %s AND jgmt_cd = '같은 사람'",
                         (tag, targets)).fetchone():
                n["이미 있음"] += 1; continue
            c.execute("""INSERT INTO hdp.rsch_rscr_rul (rul_se_cd, whol_nm, rscr_tag_nm, rsn_cd, trgt_rscr_idntf_no_list, jgmt_cd, jdg_id, jgmt_ymd, memo_cn)
                         VALUES ('확인', %s, %s, '나뉨', %s, '같은 사람', %s, to_char((current_date)::date, 'YYYYMMDD'), %s)""", (ks[0][4], tag, targets, by, memo))
            n["같은 사람 묶음 추가"] += 1
        c.commit()
    print(f"■ 사람 판정 가져오기: {dict(n)} — 이어서 --apply 하면 명단에 반영")


if __name__ == "__main__":
    if "--import" in sys.argv:
        import_rules(sys.argv[sys.argv.index("--import") + 1])
    else:
        main(apply="--apply" in sys.argv, approved="--approved" in sys.argv)

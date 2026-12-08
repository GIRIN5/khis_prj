"""기관 표준명 · 별칭 사전 반영 — data/org/기관_표준명_별칭사전(안).xlsx 에서 '적용 = Y' 인 줄만 (11/19)

실행 (hdp-proto 폴더):
  .\\.venv\\Scripts\\python -m batch.org_dict_apply            미리보기 — 무엇이 몇 행 바뀌는지만 (DB 그대로)
  .\\.venv\\Scripts\\python -m batch.org_dict_apply --apply    반영 → 검색 문서 다시 만들기 + 인수 시험 (실패하면 검색 반영 보류)

  1. 표기 통합: 지금 기관을 가리키던 모든 칸(데이터셋 버전 제공기관 · 메타데이터 값 · 카탈로그 · 자료집 · 원천 문서 · 코드 그룹 · 저자 소속 …)을
               표준명 기관으로 바꾸고, 지금 이름은 표준명의 '표기변형' 이름으로 옮김. 지금 기관 행은 지우지 않고 사용 안 함 + 이어지는 기관(successor) 표시
  2. 상위 기관: parent_org_id 기록
  3. 별칭    : cmm.org_name 에 추가 (이미 있는 이름은 건너뜀)
  4. 대조표  : data/org/기관명_대조표_*.xlsx (최신) 의 '확정 = Y' 줄 (11/27) — 한꺼번에 처리할 때용. 한 건씩은 관리자 › 기관 관리 화면
               - 표준명 제안 칸 이름으로: 그 이름의 기관이 이미 있으면 1번처럼 합치고, 없으면 이름을 바꿈 (지금 이름은 '표기변형'으로 남김)
               - 기준 출처 · 출처 코드 · 근거 URL · 기준 파일 · 확인자 · 확인일 기록 (V0002 칸)
               - 상위 기관 제안 (괄호·'확인 필요'가 붙은 것은 건너뜀) · 별칭 (규칙) 추가
               - 표준명이 '(나누기)' '(컨소시엄)' 처럼 괄호로 시작하는 줄은 사람이 따로 처리 → 건너뜀
  모든 변경은 cmm.audit_log 에 남김
"""
import re
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from backend.core import config

XLSX = Path(__file__).resolve().parent.parent / "data" / "org" / "기관_표준명_별칭사전(안).xlsx"
WHO = "기관 사전 반영"
ORG_DIR = XLSX.parent
SRC_OK = {"사전", "행정", "심평원", "대학", "KCI", "사람 판단"}


def cmp_rows():
    """기관명 대조표 (최신 파일) '대조표' 시트 → 확정=Y 줄 [dict] (머리글 이름으로 읽음 — 칸 순서를 바꿔도 됨)"""
    from openpyxl import load_workbook
    fs = sorted(ORG_DIR.glob("기관명_대조표_*.xlsx"))
    if not fs:
        return None, []
    ws = load_workbook(fs[-1], read_only=True, data_only=True)["대조표"]
    it = ws.iter_rows(values_only=True)
    head = [str(h or "").strip() for h in next(it)]
    out = []
    for r in it:
        d = dict(zip(head, r))
        if str(d.get("확정 (Y/N)") or "").strip().upper() == "Y" and d.get("지금 기관명"):
            out.append(d)
    return fs[-1], out


def rows(ws, n):
    out = []
    for r in ws.iter_rows(min_row=3, values_only=True):
        if r and r[0]:
            out.append([("" if v is None else str(v).strip()) for v in r[:n]])
    return out


def main(apply=False):
    from openpyxl import load_workbook
    wb = load_workbook(XLSX, read_only=True, data_only=True)
    merge = [r for r in rows(wb["1. 표기 통합"], 7) if r[6].upper() == "Y"]
    parent = [r for r in rows(wb["2. 상위 기관"], 4) if r[3].upper() == "Y"]
    alias = [r for r in rows(wb["3. 별칭"], 5) if r[4].upper() == "Y"]
    print(f"■ 적용=Y : 표기 통합 {len(merge)}줄 · 상위 기관 {len(parent)}줄 · 별칭 {len(alias)}줄")
    dsn = config.portal_dsn() if config else __import__("os").environ["KQ_DSN"]
    n = Counter()
    with psycopg.connect(dsn, row_factory=dict_row) as c:
        q = lambda s, a=None: c.execute(s, a).fetchall()  # noqa: E731

        def org(name):
            r = q("SELECT inst_sn org_id FROM hdp.com_inst WHERE inst_nm = %s AND (use_yn = 'Y')", (name,)) or \
                q("SELECT n.inst_sn org_id FROM hdp.com_inst_nm_list n JOIN hdp.com_inst o USING (inst_sn) WHERE n.inst_nm = %s AND (o.use_yn = 'Y')", (name,))
            return r[0]["org_id"] if r else None

        fks = q("""SELECT conrelid::regclass::text t, a.attname col FROM pg_constraint k
                   JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = ANY(k.conkey)
                   WHERE k.contype = 'f' AND k.confrelid = 'hdp.com_inst'::regclass AND conrelid <> 'hdp.com_inst_nm_list'::regclass""")

        def merge_org(src, dst, cur, std, g, why):
            moved = []
            for f in fks:
                k = c.execute(f"UPDATE {f['t']} SET {f['col']} = %s WHERE {f['col']} = %s", (dst, src)).rowcount
                if k:
                    moved.append(f"{f['t']}.{f['col']} {k}")
                    n[f"통합: {f['t']}.{f['col']} 행"] += k
            c.execute("""UPDATE hdp.com_inst_nm_list SET inst_sn = %s, nm_type_cd = CASE WHEN nm_type_cd = '공식' THEN '표기변형' ELSE nm_type_cd END
                         WHERE inst_sn = %s""", (dst, src))
            c.execute("UPDATE hdp.com_inst SET use_yn = CASE (FALSE)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END, scsn_inst_sn = %s, mdfcn_dt = now(), mdfr_id = %s WHERE inst_sn = %s",
                      (dst, WHO, src))
            c.execute("""INSERT INTO hdp.com_chg_hstry (trgt_tbl_nm, trgt_sn, artcl_nm, chg_se_cd, chg_bfr_cn, chg_aftr_cn, chg_rsn_cn, chnrg_id)
                         VALUES ('cmm.organization', %s, 'successor_org_id', '상태변경', %s, %s, %s, %s)""",
                      (src, Jsonb({"org_nm": cur, "is_active": True}), Jsonb({"successor": std, "is_active": False, "moved": moved}),
                       f"기관 표기 통합 ({g}): {why}", WHO))
            print(f"  {g} '{cur}' → '{std}' · {', '.join(moved) or '가리키는 행 없음'}")
            n["기관 통합"] += 1

        # 1) 표기 통합
        for g, cur, _, std, _, why, _ in merge:
            src, dst = org(cur), org(std)
            if not src or not dst:
                print(f"  ! {g} '{cur}' → '{std}': 기관을 찾지 못함 (건너뜀)"); continue
            if src == dst:
                n["통합 이미 됨"] += 1; continue
            merge_org(src, dst, cur, std, g, why)
        # 2) 상위 기관
        for a, b, why, _ in parent:
            x, p = org(a), org(b)
            if not x or not p:
                print(f"  ! 상위 기관 '{a}' → '{b}': 기관을 찾지 못함 (건너뜀)"); continue
            old = q("SELECT up_inst_sn parent_org_id FROM hdp.com_inst WHERE inst_sn = %s", (x,))[0]["parent_org_id"]
            if old == p:
                n["상위 기관 이미 있음"] += 1; continue
            c.execute("UPDATE hdp.com_inst SET up_inst_sn = %s, mdfcn_dt = now(), mdfr_id = %s WHERE inst_sn = %s", (p, WHO, x))
            c.execute("""INSERT INTO hdp.com_chg_hstry (trgt_tbl_nm, trgt_sn, artcl_nm, chg_se_cd, chg_bfr_cn, chg_aftr_cn, chg_rsn_cn, chnrg_id)
                         VALUES ('cmm.organization', %s, 'parent_org_id', '수정', %s, %s, %s, %s)""",
                      (x, Jsonb({"parent_org_id": old}), Jsonb({"parent": b}), why, WHO))
            n["상위 기관 기록"] += 1
        # 3) 별칭
        for a, name, typ, why, _ in alias:
            x = org(a)
            if not x:
                print(f"  ! 별칭 '{name}': 기관 '{a}'을 찾지 못함 (건너뜀)"); continue
            have = q("SELECT inst_sn org_id FROM hdp.com_inst_nm_list WHERE inst_nm = %s", (name,))
            if have:
                n["별칭 이미 있음" if have[0]["org_id"] == x else "별칭 다른 기관이 사용 중 (건너뜀)"] += 1
                if have[0]["org_id"] != x:
                    print(f"  ! 별칭 '{name}' 은 이미 다른 기관 이름 (건너뜀)")
                continue
            r = c.execute("INSERT INTO hdp.com_inst_nm_list (inst_sn, inst_nm, nm_type_cd, srch_use_yn) VALUES (%s,%s,%s,CASE (TRUE)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END) RETURNING inst_nm_sn org_name_id",
                          (x, name, typ)).fetchone()
            c.execute("""INSERT INTO hdp.com_chg_hstry (trgt_tbl_nm, trgt_sn, chg_se_cd, chg_aftr_cn, chg_rsn_cn, chnrg_id)
                         VALUES ('cmm.org_name', %s, '등록', %s, %s, %s)""", (r["org_name_id"], Jsonb({"org": a, "name": name, "type": typ}), why, WHO))
            n["별칭 추가"] += 1
        # 4) 기관명 대조표 확정 줄
        from batch.org_std import alias_type
        cf, crs = cmp_rows()
        print(f"■ 대조표 확정=Y : {len(crs)}줄" + (f" ({cf.name})" if cf else " (대조표 파일 없음)"))
        if crs and not q("SELECT 1 FROM information_schema.columns WHERE table_schema='hdp' AND table_name='com_inst' AND column_name='ofcl_src_cd'"):
            print("  ! 공식 출처 칸(official_src_cd)이 아직 없음 → 먼저  .\\.venv\\Scripts\\python -m batch.db_migrate up  (V0005) — 대조표 반영 건너뜀")
            crs = []
        for d in crs:
            cur, std = str(d["지금 기관명"]).strip(), str(d.get("표준명 제안") or "").strip()
            if not std or std.startswith("("):
                print(f"  - '{cur}': 표준명 '{std}' — 사람이 따로 처리 (건너뜀)"); n["대조표 건너뜀"] += 1; continue
            x = org(cur)
            if not x:
                print(f"  ! '{cur}': 기관을 찾지 못함 (건너뜀)"); continue
            dst = org(std)
            if dst and dst != x:                                   # 표준명 기관이 따로 있음 → 합침
                merge_org(x, dst, cur, std, "대조표", "기관명 대조표 확정 — 같은 표준명")
                x = dst
            else:
                nm = q("SELECT inst_nm org_nm FROM hdp.com_inst WHERE inst_sn = %s", (x,))[0]["org_nm"]
                if nm != std:                                      # 이름 바꾸기 (지금 이름은 표기변형으로 남김)
                    c.execute("UPDATE hdp.com_inst_nm_list SET nm_type_cd = '표기변형' WHERE inst_sn = %s AND nm_type_cd IN ('공식', '표기')", (x,))
                    if q("SELECT 1 FROM hdp.com_inst_nm_list WHERE inst_sn = %s AND inst_nm = %s", (x, std)):
                        c.execute("UPDATE hdp.com_inst_nm_list SET nm_type_cd = '표기' WHERE inst_sn = %s AND inst_nm = %s", (x, std))
                    else:
                        c.execute("INSERT INTO hdp.com_inst_nm_list (inst_sn, inst_nm, nm_type_cd, srch_use_yn) VALUES (%s,%s,'표기',CASE (TRUE)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END)", (x, std))
                    if not q("SELECT 1 FROM hdp.com_inst_nm_list WHERE inst_sn = %s AND inst_nm = %s", (x, nm)):
                        c.execute("INSERT INTO hdp.com_inst_nm_list (inst_sn, inst_nm, nm_type_cd, srch_use_yn) VALUES (%s,%s,'표기변형',CASE (TRUE)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END)", (x, nm))
                    c.execute("UPDATE hdp.com_inst SET inst_nm = %s, mdfcn_dt = now(), mdfr_id = %s WHERE inst_sn = %s", (std, WHO, x))
                    c.execute("""INSERT INTO hdp.com_chg_hstry (trgt_tbl_nm, trgt_sn, artcl_nm, chg_se_cd, chg_bfr_cn, chg_aftr_cn, chg_rsn_cn, chnrg_id)
                                 VALUES ('cmm.organization', %s, 'org_nm', '수정', %s, %s, %s, %s)""",
                              (x, Jsonb({"org_nm": nm}), Jsonb({"org_nm": std}), f"기관명 대조표 확정 ({cf.name})", WHO))
                    print(f"  이름 '{nm}' → '{std}'"); n["표준명으로 이름 바꿈"] += 1
            src = str(d.get("기준 출처") or "").strip()
            when = d.get("확인일")
            when = when.date() if isinstance(when, datetime) else when if isinstance(when, date) else date.today()
            basis = dict(official_src_cd=src if src in SRC_OK else None, official_src_key=str(d.get("출처 코드") or "") or None,
                         basis_url=str(d.get("근거 URL") or "") or None, basis_file_nm=str(d.get("기준 파일") or "") or None,
                         confirmed_by=str(d.get("확인자") or "").strip() or WHO, confirmed_dt=when)
            old = q("SELECT ofcl_src_cd official_src_cd, ofcl_src_idntf_no official_src_key, bss_url_addr basis_url, crtr_file_nm basis_file_nm, idfr_id confirmed_by, to_date(idnty_ymd, 'YYYYMMDD') confirmed_dt FROM hdp.com_inst WHERE inst_sn = %s", (x,))[0]
            if {k: (str(v) if v is not None else None) for k, v in old.items()} != {k: (str(v) if v is not None else None) for k, v in basis.items()}:
                c.execute("""UPDATE hdp.com_inst SET ofcl_src_cd=%(official_src_cd)s, ofcl_src_idntf_no=%(official_src_key)s, bss_url_addr=%(basis_url)s,
                             crtr_file_nm=%(basis_file_nm)s, idfr_id=%(confirmed_by)s, idnty_ymd=to_char((%(confirmed_dt)s)::date, 'YYYYMMDD'),
                             mdfcn_dt=now(), mdfr_id=%(who)s WHERE inst_sn=%(x)s""", dict(basis, who=WHO, x=x))
                c.execute("""INSERT INTO hdp.com_chg_hstry (trgt_tbl_nm, trgt_sn, artcl_nm, chg_se_cd, chg_bfr_cn, chg_aftr_cn, chg_rsn_cn, chnrg_id)
                             VALUES ('cmm.organization', %s, 'official_src_cd', '수정', %s, %s, %s, %s)""",
                          (x, Jsonb({k: str(v) if v is not None else None for k, v in old.items()}),
                           Jsonb({k: str(v) if v is not None else None for k, v in basis.items()}), "기관 표준명 근거 기록", WHO))
                n["근거 기록"] += 1
            par = str(d.get("상위 기관 제안") or "").strip()
            if par and not par.startswith("(") and "확인" not in par:
                p = org(par)
                if not p:
                    print(f"  ! 상위 기관 '{par}' 을 찾지 못함 ('{std}')")
                else:
                    oldp = q("SELECT up_inst_sn parent_org_id FROM hdp.com_inst WHERE inst_sn = %s", (x,))[0]["parent_org_id"]
                    if oldp != p:
                        c.execute("UPDATE hdp.com_inst SET up_inst_sn = %s, mdfcn_dt = now(), mdfr_id = %s WHERE inst_sn = %s", (p, WHO, x))
                        c.execute("""INSERT INTO hdp.com_chg_hstry (trgt_tbl_nm, trgt_sn, artcl_nm, chg_se_cd, chg_bfr_cn, chg_aftr_cn, chg_rsn_cn, chnrg_id)
                                     VALUES ('cmm.organization', %s, 'parent_org_id', '수정', %s, %s, %s, %s)""",
                                  (x, Jsonb({"parent_org_id": oldp}), Jsonb({"parent": par}), "기관명 대조표 확정", WHO))
                        n["상위 기관 기록"] += 1
            for a in [a.strip() for a in re.split(r"\s*/\s*", str(d.get("별칭 (규칙)") or "")) if a.strip()]:
                have = q("SELECT inst_sn org_id FROM hdp.com_inst_nm_list WHERE inst_nm = %s", (a,))
                if have:
                    if have[0]["org_id"] != x:
                        print(f"  ! 별칭 '{a}' 은 이미 다른 기관 이름 (건너뜀)")
                    continue
                c.execute("INSERT INTO hdp.com_inst_nm_list (inst_sn, inst_nm, nm_type_cd, srch_use_yn) VALUES (%s,%s,%s,CASE (TRUE)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END)",
                          (x, a, alias_type(a, d.get("목록상 공식 이름") or "")))
                n["별칭 추가"] += 1
        if not apply:
            c.rollback()
            print("■ 미리보기 (DB 변경 없음 — 반영하려면 --apply)")
        else:
            c.commit()
            print("■ 반영 완료 → 검색 문서 다시 만들기 + 인수 시험")
            c.execute("CALL hdp.refresh_search_safe(NULL::bigint[], %s, %s, %s)", ("기관 표준명 · 별칭 사전 반영", WHO, False))
            c.commit()
            r = q("SELECT stts_cd status_cd, pass_case_cnt pass_cnt, fail_case_cnt fail_cnt, fail_cn fail_txt FROM hdp.srch_updt_hstry ORDER BY updt_sn DESC LIMIT 1")
            if r:
                print(f"  검색 갱신: {r[0]['status_cd']} · 시험 통과 {r[0]['pass_cnt']} · 실패 {r[0]['fail_cnt']}" + (f"\n  {r[0]['fail_txt']}" if r[0]["fail_txt"] else ""))
        for k, v in n.items():
            print(f"  {k}: {v:,}")


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)

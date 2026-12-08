"""공식 기관 목록 적재 — 공식 자료 4종 → cmm.org_registry (11/27)

  .\\.venv\\Scripts\\python -m batch.org_index            미리 보기 (무엇이 추가·변경·빠짐인지만 — DB 그대로)
  .\\.venv\\Scripts\\python -m batch.org_index --apply    반영

읽는 파일 (data/org, 같은 종류가 여러 개면 파일 이름 순 마지막 = 최신)
  행정표준코드_기관단위_*.xlsx       시트 '현존 기관' + '폐지 기관' — 대표기관 + 복지부·질병청·식약처 소속기관 (부서 제외)
  심평원_요양기관개설현황_*.xlsx                     — 병원급만 (의원·약국·치과의원·한의원·보건진료소·보건지소·조산원, '폐업' 표시 행 제외)
  대학알리미_학과정보_*.xlsx                          — 학교명 단위
  KCI_학술지정보_*.xlsx                               — 학술지 발행기관 (소속 대학 + 발행기관명)
반영 규칙
  - 새 기록 → 추가 · 이름 등이 바뀐 기록 → 고침 (공식 이름이 바뀌면 변경 이력에 남기고, 그 기록을 쓰는 기관의 이름 표도 맞춤:
    새 공식 이름 = '공식', 예전 공식 이름 = '옛이름' (화면 이름이던 줄은 '표기'로) — 화면 이름(표기명)은 바꾸지 않음
  - 이번 자료에 없는 기록 → 지우지 않고 is_current = FALSE (행정 폐지 기관은 폐지일과 함께)
  - 한 출처 파일만 바꿔 넣어도 됨 (출처별로 따로 비교)
"""
import re
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from backend.core import dbstd as std   # 12/7 DB 표준화: 동적 SET 절의 컬럼 이름 · 값 형식

ORG = Path(__file__).resolve().parent.parent / "data" / "org"
ORDER = ["행정", "심평원", "대학", "KCI"]          # R0 기준 출처 순서
URL = {"행정": "https://www.code.go.kr", "심평원": "https://opendata.hira.or.kr",
       "대학": "https://www.academyinfo.go.kr", "KCI": "https://www.kci.go.kr"}
FILES = {"행정": "행정표준코드_기관단위_*.xlsx", "심평원": "심평원_요양기관개설현황_*.xlsx",
         "대학": "대학알리미_학과정보_*.xlsx", "KCI": "KCI_학술지정보_*.xlsx"}
NOT_HOSP = {"약국", "의원", "치과의원", "한의원", "보건진료소", "보건지소", "조산원"}
SIDO = {"서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천", "광주광역시": "광주", "대전광역시": "대전",
        "울산광역시": "울산", "세종특별자치시": "세종", "경기도": "경기", "강원특별자치도": "강원", "강원도": "강원", "충청북도": "충북",
        "충청남도": "충남", "전북특별자치도": "전북", "전라북도": "전북", "전라남도": "전남", "경상북도": "경북", "경상남도": "경남",
        "제주특별자치도": "제주"}
COLS = ["official_nm", "full_nm", "parent_nm", "region_nm", "kind_nm", "open_dt", "close_dt", "prev_src_key", "basis_url", "basis_file_nm", "is_current"]


def latest(pat):
    fs = sorted(ORG.glob(pat))
    return fs[-1] if fs else None


def sheet(path, name=None):
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb[name] if name else wb.worksheets[0]
    it = ws.iter_rows(values_only=True)
    head = [str(h or "").strip() for h in next(it)]
    for r in it:
        yield {h: ("" if v is None else v if isinstance(v, (date, datetime)) else str(v).strip()) for h, v in zip(head, r)}


def _d(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    m = re.match(r"(\d{4})[-.](\d{1,2})[-.](\d{1,2})", str(v or ""))
    try:
        return date(*map(int, m.groups())) if m else None
    except ValueError:          # 원본에 없는 날짜(2월 30일 등)가 있으면 비워 둠
        return None


def _s(v):
    v = re.sub(r"\s+", " ", str(v or "")).strip()
    return v or None


def load():
    """공식 자료 파일 → {출처: [기록 dict]}  (파일이 없는 출처는 빠짐 — 그 출처는 이번에 건드리지 않음)"""
    out = {}
    f = latest(FILES["행정"])
    if f:
        rows = []
        for sh, cur in (("현존 기관", True), ("폐지 기관", False)):
            for r in sheet(f, sh):
                if r["기관명"] and r["기관코드"]:
                    rows.append(dict(src_key=r["기관코드"], official_nm=_s(r["기관명"]), full_nm=_s(r["전체기관명"]), parent_nm=_s(r["상위기관"]),
                                     region_nm=None, kind_nm=_s(r.get("유형(대·중·소)")), open_dt=_d(r.get("생성일자")), close_dt=_d(r.get("폐지일자")),
                                     prev_src_key=_s(r.get("이전기관코드")), is_current=cur))
        out["행정"] = (f, rows)
    f = latest(FILES["심평원"])
    if f:
        rows = []
        for r in sheet(f):
            code = r["암호화된요양기호"]
            if r["요양기관명"] and code and r["요양종별"] not in NOT_HOSP and not code.startswith("2026.1.1."):
                m = re.search(r"\(([^,()]*?(?:동|읍|면|가|리))(?:[,)])", r["도로명주소"])
                rows.append(dict(src_key=code, official_nm=_s(r["요양기관명"]), full_nm=None, parent_nm=None,
                                 region_nm=_s(f'{SIDO.get(r["시도명"], r["시도명"])} {r["시군구명"]}'), kind_nm=_s(r["요양종별"]),
                                 open_dt=_d(r.get("개설일자")), close_dt=None, prev_src_key=None, is_current=True,
                                 dong=m.group(1).strip() if m else ""))
        out["심평원"] = (f, rows)
    f = latest(FILES["대학"])
    if f:
        rows, seen = [], set()
        for r in sheet(f):
            n = _s(r["학교명"])
            if n and n not in seen:
                seen.add(n)
                rows.append(dict(src_key=n, official_nm=n, full_nm=None, parent_nm=None, region_nm=_s(r["지역"]), kind_nm=_s(r["학교구분"]),
                                 open_dt=None, close_dt=None, prev_src_key=None, is_current=True))
        out["대학"] = (f, rows)
    f = latest(FILES["KCI"])
    if f:
        rows, seen = [], set()
        for r in sheet(f):
            n, u = _s(r["발행기관명(국문)"]), _s(r["부설연구소 소속 대학"])
            if n and (n, u) not in seen:
                seen.add((n, u))
                rows.append(dict(src_key=f"{u or ''} {n}".strip(), official_nm=n, full_nm=None, parent_nm=u, region_nm=None,
                                 kind_nm=_s(r["기관 구분"]), open_dt=None, close_dt=None, prev_src_key=None, is_current=True))
        out["KCI"] = (f, rows)
    for src, (f, rows) in out.items():
        for r in rows:
            r.update(basis_url=URL[src], basis_file_nm=f.name)
    return out


# ------------------------------------------------------------------ 후보 찾기용 색인 (DB 의 공식 기록 → 규칙 표기 · 찾기 열쇠)
def build_index(records):
    """records: cmm.org_registry 행들 → {찾기 열쇠: [후보 dict …]} (R0 출처 순서). 규칙 표기 · 별칭은 저장하지 않고 여기서 계산"""
    from batch.org_std import norm, std_all
    idx = {}
    for src in ORDER:
        part = [r for r in records if r["src_cd"] == src]
        rows = [dict(src=src, id=r["src_key"], name=r["official_nm"], full=r.get("full_nm"), region=r.get("region_nm") or "",
                     univ=r.get("parent_nm") if src == "KCI" else None) for r in part]
        for r, (s, al) in zip(part, std_all(rows)):
            orig = r["official_nm"]
            full = r.get("full_nm") if src == "행정" and r.get("full_nm") not in (None, orig) else None   # 행정 전체기관명(질병관리청 국립보건연구원)도 찾기 열쇠로
            al = [a for a in dict.fromkeys(al + ([orig] if orig != s else []) + ([full] if full else [])) if a != s]
            c = {"출처": src, "코드": r["src_key"], "원래이름": orig, "표준명": s, "별칭": ";".join(al), "상위": r.get("parent_nm") or "",
                 "지역": r.get("region_nm") or "", "종별": r.get("kind_nm") or "", "근거URL": r.get("basis_url") or URL[src],
                 "기준파일": r.get("basis_file_nm") or "", "현재": r.get("is_current", True), "폐지일": r.get("close_dt")}
            for k in {norm(s), norm(orig), *(norm(a) for a in al)}:
                if k:
                    idx.setdefault(k, []).append(c)
    for v in idx.values():
        v.sort(key=lambda c: (not c["현재"], ORDER.index(c["출처"])))
    return idx


def candidates(idx, name):
    """이름 → (후보 목록, 맞은 방식). 1) 찾기 열쇠가 같음  2) 없으면 끝부분이 같은 이름 (세브란스병원 → 연세대학교 세브란스병원) — 사람이 확인
    현재 목록에 있는 기록이 앞, 폐지·빠진 기록은 뒤"""
    from batch.org_std import norm
    k = norm(name)
    if not k:
        return [], ""
    if idx.get(k):
        return idx[k], "같은 이름"
    if len(k) < 4:
        return [], ""
    seen, out = set(), []
    for key, rows in idx.items():
        if key.endswith(k) and key != k:
            for r in rows:
                if (r["출처"], r["코드"]) not in seen:
                    seen.add((r["출처"], r["코드"])); out.append(r)
    out.sort(key=lambda r: (not r["현재"], ORDER.index(r["출처"]), len(r["표준명"])))
    return out, "비슷한 이름" if out else ""


# ------------------------------------------------------------------ DB 반영
def sync(c, data, apply=False, who="공식 기관 목록 적재"):
    from psycopg.types.json import Jsonb
    today = date.today()
    n = Counter()
    renamed = []
    for src, (f, rows) in data.items():
        have = {r["src_key"]: r for r in c.execute("SELECT ofcl_inst_sn registry_id, src_cd, src_idntf_no src_key, ofcl_nm official_nm, whol_nm full_nm, up_inst_nm parent_nm, rgn_nm region_nm, knd_nm kind_nm, to_date(crt_ymd, 'YYYYMMDD') open_dt, to_date(abl_ymd, 'YYYYMMDD') close_dt, bfr_src_idntf_no prev_src_key, bss_url_addr basis_url, crtr_file_nm basis_file_nm, (now_yn = 'Y') is_current, to_date(frst_idnty_ymd, 'YYYYMMDD') first_seen_dt, to_date(last_idnty_ymd, 'YYYYMMDD') last_seen_dt, mdfcn_dt updated_at FROM hdp.com_ofcl_inst_list WHERE src_cd=%s", (src,)).fetchall()}
        seen = set()
        for r in rows:
            if r["src_key"] in seen:
                n[f"{src} 코드 중복(뒤 줄 건너뜀)"] += 1; continue
            seen.add(r["src_key"])
            old = have.get(r["src_key"])
            vals = {k: r.get(k) for k in COLS}
            if not old:
                c.execute(f"""INSERT INTO hdp.com_ofcl_inst_list (src_cd, src_idntf_no, {std.insert_sql('cmm.org_registry', COLS)[0]}, frst_idnty_ymd, last_idnty_ymd)
                              VALUES (%s,%s,{std.insert_sql('cmm.org_registry', COLS)[1]},to_char((%s)::date, 'YYYYMMDD'),to_char((%s)::date, 'YYYYMMDD'))""", (src, r["src_key"], *vals.values(), today, today))
                n[f"{src} 추가"] += 1; continue
            diff = {k: v for k, v in vals.items() if k not in ("basis_file_nm",) and (str(old[k]) if old[k] is not None else None) != (str(v) if v is not None else None)}
            c.execute(f"""UPDATE hdp.com_ofcl_inst_list SET {std.set_sql('cmm.org_registry', COLS)}, last_idnty_ymd=to_char((%s)::date, 'YYYYMMDD'),
                          mdfcn_dt = CASE WHEN %s THEN now() ELSE mdfcn_dt END WHERE ofcl_inst_sn=%s""",
                      (*vals.values(), today, bool(diff), old["registry_id"]))
            if diff:
                n[f"{src} 바뀜"] += 1
                c.execute("""INSERT INTO hdp.com_chg_hstry (trgt_tbl_nm, trgt_sn, artcl_nm, chg_se_cd, chg_bfr_cn, chg_aftr_cn, chg_rsn_cn, chnrg_id)
                             VALUES ('cmm.org_registry', %s, %s, '수정', %s, %s, %s, %s)""",
                          (old["registry_id"], ",".join(diff), Jsonb({k: str(old[k]) if old[k] is not None else None for k in diff}),
                           Jsonb({k: str(v) if v is not None else None for k, v in diff.items()}), f"공식 자료 갱신 ({f.name})", who))
                if "official_nm" in diff:
                    renamed.append((src, r["src_key"], old["official_nm"], r["official_nm"]))
            else:
                n[f"{src} 그대로"] += 1
        gone = [k for k, v in have.items() if k not in seen and v["is_current"]]
        if gone:
            c.execute("UPDATE hdp.com_ofcl_inst_list SET now_yn=CASE (FALSE)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END, mdfcn_dt=now() WHERE src_cd=%s AND src_idntf_no = ANY(%s)", (src, gone))
            n[f"{src} 이번 자료에 없음 → 현재 목록 아님"] += len(gone)
    # 공식 이름이 바뀐 기록을 쓰는 기관 → 이름 표 맞춤 (화면 이름은 그대로)
    for src, code, old_nm, new_nm in renamed:
        for o in c.execute("SELECT inst_sn org_id, inst_nm org_nm FROM hdp.com_inst WHERE ofcl_src_cd=%s AND ofcl_src_idntf_no=%s", (src, code)).fetchall():
            c.execute("UPDATE hdp.com_inst_nm_list SET nm_type_cd = CASE WHEN inst_nm = %s THEN '표기' ELSE '옛이름' END WHERE inst_sn=%s AND inst_nm=%s",
                      (o["org_nm"], o["org_id"], old_nm))
            other = c.execute("SELECT inst_sn org_id FROM hdp.com_inst_nm_list WHERE inst_nm=%s", (new_nm,)).fetchone()
            if not other:
                c.execute("INSERT INTO hdp.com_inst_nm_list (inst_sn, inst_nm, nm_type_cd, srch_use_yn) VALUES (%s,%s,'공식',CASE (TRUE)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END)", (o["org_id"], new_nm))
            elif other["org_id"] == o["org_id"]:
                c.execute("UPDATE hdp.com_inst_nm_list SET nm_type_cd='공식' WHERE inst_nm=%s", (new_nm,))
            else:
                print(f"  ! 새 공식 이름 '{new_nm}' 은 다른 기관(#{other['org_id']})이 쓰는 이름 — 기관 관리에서 확인")
            print(f"  공식 이름 바뀜: {o['org_nm']}(#{o['org_id']}) · '{old_nm}' → '{new_nm}'")
            n["기관 이름 표 맞춤"] += 1
    return n, renamed


def main(apply=False):
    import psycopg
    from psycopg.rows import dict_row
    from backend.core import config
    data = load()
    for src in ORDER:
        if src in data:
            f, rows = data[src]
            cur = sum(r["is_current"] for r in rows)
            print(f"■ {src:<4} {f.name} · {len(rows):,}건 (현재 {cur:,} · 폐지 {len(rows) - cur:,})")
        else:
            print(f"■ {src:<4} 파일 없음 — 이번에 건드리지 않음 ({FILES[src]})")
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        if not c.execute("SELECT to_regclass('hdp.com_ofcl_inst_list') t").fetchone()["t"]:
            print("! cmm.org_registry 가 없음 → 먼저  python -m batch.db_migrate up  (V0004)"); return
        n, _ = sync(c, data, apply)
        for k, v in n.items():
            print(f"  {k}: {v:,}")
        if not apply:
            c.rollback(); print("■ 미리 보기 (DB 변경 없음 — 반영하려면 --apply)")
        else:
            c.commit(); print("■ 반영 완료")
            bad = c.execute("""SELECT o.inst_sn org_id, o.inst_nm org_nm, o.ofcl_src_cd official_src_cd, o.ofcl_src_idntf_no official_src_key FROM hdp.com_inst o
                               WHERE o.ofcl_src_idntf_no IS NOT NULL AND NOT EXISTS (SELECT 1 FROM hdp.com_ofcl_inst_list g
                                     WHERE g.src_cd = o.ofcl_src_cd AND g.src_idntf_no = o.ofcl_src_idntf_no)""").fetchall()
            if bad:
                print(f"  ! 공식 목록에 없는 코드를 가리키는 기관 {len(bad)}곳 — 기관 관리에서 다시 확정 필요 (연결 검사 보류)")
                for b in bad:
                    print(f"    #{b['org_id']} {b['org_nm']} · {b['official_src_cd']} {b['official_src_key'][:30]}")
            else:
                c.execute("ALTER TABLE cmm.organization VALIDATE CONSTRAINT organization_registry_fkey"); c.commit()
                print("  기관 표 → 공식 목록 연결 검사 통과")


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)

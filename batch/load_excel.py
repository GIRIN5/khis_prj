"""의정원 메타데이터 엑셀 적재 (11/25) — 「261123_1차오픈_시스템구성_설명서_A4」 8~9쪽 '적재 6단계'

실행 (hdp-proto 폴더):
  .\\.venv\\Scripts\\python -m batch.load_excel 새엑셀.xlsx            미리 보기 — DB는 그대로, 적재 결과서만 만듦
  .\\.venv\\Scripts\\python -m batch.load_excel 새엑셀.xlsx --apply    반영 (결과서 + 원본 엑셀 보관 + 되돌리기 기록)
  .\\.venv\\Scripts\\python -m batch.load_excel --undo                 마지막 반영 되돌리기
  .\\.venv\\Scripts\\python -m batch.load_excel --history              적재 이력

결과물은 data/load/ 에
  YYMMDD_HHMM_적재결과서(.미리보기).xlsx · YYMMDD_HHMM_원본_<파일명> · YYMMDD_HHMM_되돌리기.json · 적재이력.json

A4 6단계
  ① 읽기     '데이터셋' · '데이터_테이블' 시트, 줄 수 기록
  ② 검증     V-01 데이터셋ID · 데이터명 · 기관명이 비어 있지 않을 것 / V-02 데이터셋ID 중복 없음 → 어긋나면 '보류'(사유 기록)
  ③ 정제     V-03 수집 연도는 4자리 숫자만(아니면 비우고 원문 보관) / V-04 업데이트 일자 'YYYY. M.'(안 되면 원문)
             V-05 기관명: 표준명·별칭(cmm.organization · cmm.org_name)에 있으면 표준명, 없으면 원문으로 기관을 만들고 결과서 '기관명 보강 목록'에
                          (공식 목록 색인에서 찾은 표준명 후보 · 출처 · 코드를 함께 적음 — 11/27)
  ④ 저장     데이터셋ID(= 제공 코드) 기준으로 갱신 또는 추가. 바뀐 데이터셋만 새 버전(이전 버전은 '종료'로 남김)
  ⑤ 검색     검색 문서를 '게시'만으로 다시 만들고 검색 시험 — 차단 케이스가 실패하면 적재 전체를 되돌림
  ⑥ 건수 대조 엑셀 ID 수 = 게시 + 보류, 제공유형별 건수, 검색 문서 수 = 게시 수 → 다르면 적재 전체를 되돌림

A4에 없어서 정한 규칙 (11/25)
  - 우리가 따로 채운 값 지키기: 직전에 적재한 엑셀(없으면 data/load/기준_260828_…xlsx)과 칸별로 비교해서
    '원천에서 바뀐 칸만' 고침. 원천이 그대로인 칸은 DB 값(신청 링크 · K-CURE 보고서 값 · 관리 화면 수정 등)을 건드리지 않음.
    원천이 바뀌어 우리가 고친 값을 덮게 되면 결과서 '바뀐 항목'에 '확인 필요'로 표시
  - 엑셀에서 빠진 데이터셋ID: 지우지 않고 제공 상태를 '종료'로 (직전 엑셀에 있던 것만)
  - 미리 보기 → 반영 두 단계. 미리 보기도 실제와 똑같이 처리한 뒤 마지막에 되돌림
  - 보강 목록은 따로 테이블을 만들지 않고 결과서 시트로만 냄
  - 저장할 수 없는 줄(데이터셋ID 없음 / 새 ID인데 기관명 없음 / 창구를 알 수 없음)은 결과서에만 남김
  - 주제(DS_THEME)는 다시 만들지 않음 — 주제 3단 구조 결정 후
"""
import hashlib
import json
import re
import shutil
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from backend.services import metadata as M
from backend.core import config
from backend.core import dbstd as std   # 12/7 DB 표준화: 동적 SET 절의 컬럼 이름 · 값 형식

LOAD_DIR = config.ROOT / "data" / "load"
BASELINE = LOAD_DIR / "기준_260828_중개포털_데이터_리스트.xlsx"
HISTORY = LOAD_DIR / "적재이력.json"
WHO = "적재"

COLS = ["데이터셋ID", "기관명", "데이터명", "제공유형", "수집 시작연도", "수집 종료연도", "데이터 수집기간", "데이터 항목정보(Item)",
        "데이터 소개", "환자 수", "테이블 수", "컬럼 수", "데이터 파일 수", "최종 업데이트 일자", "업데이트 주기", "주요 키워드",
        "데이터 샘플정보(Sample)", "데이터 신청절차", "비고", "자료집ID"]
TCOLS = ["데이터셋ID", "제공 데이터셋", "테이블명(영문)", "테이블명(국문)", "결합 제공", "단독 제공", "시작연도", "종료연도", "비고"]
REQUIRED = ["데이터셋ID", "데이터명", "기관명"]
# 엑셀 칸 → 메타데이터 속성 (값 하나짜리 글자 · 숫자)
SIMPLE = {"데이터명": "DS_TITLE", "데이터 소개": "DS_DESCRIPTION", "데이터 항목정보(Item)": "HDP_ITEM_INFO", "환자 수": "HDP_PATIENT_TXT",
          "테이블 수": "HDP_TABLE_CNT", "컬럼 수": "HDP_COLUMN_CNT", "데이터 파일 수": "HDP_FILE_CNT", "업데이트 주기": "HDP_UPDATE_CYCLE",
          "데이터 샘플정보(Sample)": "HDP_SAMPLE_INFO", "비고": "HDP_NOTE"}
NUMERIC = {"HDP_TABLE_CNT", "HDP_COLUMN_CNT", "HDP_FILE_CNT"}
TEMPORAL = ("수집 시작연도", "수집 종료연도", "데이터 수집기간")
APPLY_COLS = ("제공유형", "데이터 신청절차", "자료집ID")
CATALOG_OF = {"CD": "PUBLIC_DIRECT", "DS": "BOBIG", "KP": "KCURE_PUB", "KC": "KCURE_CLIN"}


# ------------------------------------------------------------------ 공통
def nz(v):
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, (datetime, date)):
        v = f"{v.year}. {v.month}."
    s = str(v).strip()
    return None if s in ("", "nan", "-", "None") else s


def year(v):
    s = nz(v)
    return int(s) if s and re.fullmatch(r"\d{4}", s) else None


def norm_update(v):
    m = re.match(r"(\d{4})(?:\s*[.\-년/]\s*(\d{1,2}))?", nz(v) or "")
    return (f"{m.group(1)}. {int(m.group(2))}." if m.group(2) else f"{m.group(1)}.") if m else None


def parse_apply(t):
    d = {}
    for part in (nz(t) or "").split("|"):
        if ":" in part:
            k, v = part.split(":", 1)
            d[k.strip()] = v.strip()
    return d


def url_of(t):
    ap = parse_apply(t)
    m = re.search(r"https?://\S+", ap.get("경로", "") or (nz(t) or ""))
    return m.group(0).rstrip(").,") if m else None


def classify(i):
    """데이터셋ID 모양 → (카탈로그 코드, 창구, 구분) — 초기 적재와 같은 규칙"""
    if i.startswith("CD"):
        return CATALOG_OF["CD"], "공공직접", "공공"
    if i.startswith("DS"):
        return CATALOG_OF["DS"], "보빅", "공공"
    m = re.match(r"k-(\d+)$", i)
    if m:
        return (CATALOG_OF["KP"], "K-CURE", "공공") if int(m.group(1)) <= 12 else (CATALOG_OF["KC"], "K-CURE", "임상")
    m = re.match(r"(\d+)-\d+$", i)
    if m:
        return f"MDH_{m.group(1)}", "의데중", "임상"
    return None, None, None


def dtype(name):
    for k, v in [("Baseline", "Baseline DB"), ("임상 라이브러리", "임상 라이브러리"), ("임상라이브러리", "임상 라이브러리"),
                 ("공공 라이브러리", "공공 라이브러리"), ("암등록", "암등록"), ("레지스트리", "레지스트리"), ("코호트", "코호트")]:
        if k in (name or ""):
            return v
    return None


# ------------------------------------------------------------------ ① 읽기
def read_xlsx(path):
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    if "데이터셋" not in wb.sheetnames:
        raise SystemExit(f"'데이터셋' 시트가 없습니다: {path}")
    ws = wb["데이터셋"]
    it = ws.iter_rows(values_only=True)
    head = [nz(h) for h in next(it)]
    miss = [c for c in COLS if c not in head]
    if miss:
        raise SystemExit("데이터셋 시트에 없는 칸: " + ", ".join(miss))
    rows = []
    for n, r in enumerate(it, 2):
        d = {c: nz(r[head.index(c)]) if head.index(c) < len(r) else None for c in COLS}
        if not any(d.values()):
            continue
        d["_row"] = n
        rows.append(d)
    tables = {}
    if "데이터_테이블" in wb.sheetnames:
        it = wb["데이터_테이블"].iter_rows(values_only=True)
        th = [nz(h) for h in next(it)]
        for r in it:
            d = {c: (nz(r[th.index(c)]) if c in th and th.index(c) < len(r) else None) for c in TCOLS}
            if d["데이터셋ID"]:
                tables.setdefault(d["데이터셋ID"], []).append(d)
    return rows, tables


def table_sig(ts):
    return [tuple(t[c] for c in TCOLS[2:]) for t in (ts or [])]


# ------------------------------------------------------------------ DB 도우미
def attr_map(c):
    return {r["attr_cd"]: r for r in c.execute("SELECT atrb_sn attribute_id, atrb_cd attr_cd, vl_type_cd value_type_cd, korn_nm label_ko FROM hdp.mtdt_atrb").fetchall()}


def db_display(c, vid, aid, off):
    r = c.execute("""SELECT string_agg(coalesce(m.vl_cn, m.vl_cnt::text, o.inst_nm,
                            CASE WHEN to_date(m.vl_ymd, 'YYYYMMDD') IS NOT NULL THEN to_date(m.vl_ymd, 'YYYYMMDD')::text || ' ~ ' || coalesce(to_date(m.vl_end_ymd, 'YYYYMMDD')::text,'') END,
                            m.vl_url_addr, m.orgtxt_cn), ', ' ORDER BY m.vl_seq) v
                     FROM hdp.mtdt_vl m LEFT JOIN hdp.com_inst o ON o.inst_sn = m.inst_sn
                     WHERE m.datst_ver_sn=%s AND m.atrb_sn=%s
                       AND m.pvsn_sn IS NOT DISTINCT FROM (
                           SELECT x.pvsn_sn offering_id FROM hdp.mtdt_vl x WHERE x.datst_ver_sn=%s AND x.atrb_sn=%s
                           AND (x.pvsn_sn=%s OR x.pvsn_sn IS NULL) ORDER BY x.pvsn_sn NULLS LAST LIMIT 1)""",
                  (vid, aid, vid, aid, off)).fetchone()
    return r["v"] if r else None


def values_for(col, row, ctx):
    """엑셀 칸 하나 → [(속성 코드, [값 dict])] — 정제 규칙 V-03 · V-04 · V-05 적용"""
    out = []
    if col in SIMPLE:
        cd, v = SIMPLE[col], row[col]
        if v is None:
            out.append((cd, []))
        elif cd in NUMERIC and re.fullmatch(r"[\d,]+", v):
            out.append((cd, [dict(value_num=int(v.replace(",", "")), raw_value=v, origin_cd="원문")]))
        else:
            out.append((cd, [dict(value_txt=v, origin_cd="원문")]))
    elif col == "주요 키워드":
        kws = [x.strip() for x in (row[col] or "").split(",") if x.strip()]
        out.append(("DS_KEYWORD", [dict(value_txt=k, origin_cd="원문") for k in kws]))
    elif col in TEMPORAL:
        s, e = year(row["수집 시작연도"]), year(row["수집 종료연도"])
        raw = row["데이터 수집기간"] or f"{row['수집 시작연도'] or ''} ~ {row['수집 종료연도'] or ''}".strip(" ~")
        for k in ("수집 시작연도", "수집 종료연도"):
            if row[k] and not year(row[k]):
                ctx["notes"].append((row["데이터셋ID"], "V-03", f"{k} '{row[k]}' — 4자리 숫자가 아니라 비우고 원문 보관"))
        if s or e:
            out.append(("DS_TEMPORAL", [dict(value_dt=date(s, 1, 1) if s else None, value_end_dt=date(e, 12, 31) if e else None,
                                             raw_value=raw or None, origin_cd="가공")]))
        else:
            out.append(("DS_TEMPORAL", [dict(value_txt=raw, raw_value=raw, origin_cd="원문")] if raw else []))
    elif col == "최종 업데이트 일자":
        v = row[col]
        if v is None:
            out.append(("HDP_LAST_UPDATE", []))
        else:
            n = norm_update(v)
            if not n:
                ctx["notes"].append((row["데이터셋ID"], "V-04", f"업데이트 일자 '{v}' — 'YYYY. M.'으로 바꾸지 못해 원문 표시"))
            out.append(("HDP_LAST_UPDATE", [dict(value_txt=n or v, raw_value=v, origin_cd="가공" if n else "원문")]))
    elif col == "기관명":
        oid = org_of(ctx, row["기관명"], row["데이터셋ID"])
        out.append(("DS_PUBLISHER_MANAGER", [dict(org_id=oid, raw_value=row["기관명"], origin_cd="원문")] if oid else []))
    return out


def org_of(ctx, name, ds):
    """V-05 — 표준명·별칭에 있으면 그 기관, 없으면 원문 이름으로 기관을 만들고 보강 목록에"""
    if not name:
        return None
    c = ctx["c"]
    oid = M.find_org(c, name)
    if oid:
        std = c.execute("SELECT inst_nm org_nm FROM hdp.com_inst WHERE inst_sn=%s", (oid,)).fetchone()["org_nm"]
        if std != name:
            ctx["org_std"][(name, std)].append(ds)
        return oid
    from backend.services import orgs
    near = orgs.find_key(c, name)                 # 띄어쓰기·법인 표기만 다른 이름 → 기존 기관 (표기는 별칭으로 남음)
    oid = M.ensure_org(c, name, user="엑셀 적재", source=f"의정원 엑셀 {ds}")
    if near:
        std = c.execute("SELECT inst_nm org_nm FROM hdp.com_inst WHERE inst_sn=%s", (oid,)).fetchone()["org_nm"]
        ctx["org_std"][(name, std)].append(ds)
        return oid
    ctx["org_new"][name].append(ds)               # 미확정 기관 — 관리자 › 기관 관리에서 확인
    if name not in ctx.setdefault("org_cand", {}):
        ctx["org_cand"][name] = org_candidate(ctx, name)
    return oid


def org_candidate(ctx, name):
    """처음 보는 기관명 → 공식 기관 목록(cmm.org_registry)에서 후보 (출처 순서: 행정 → 심평원 → 대학 → KCI).
    후보는 결과서에만 적음 — 확정은 관리자 › 기관 관리에서"""
    from backend.services import orgs
    hits = orgs.official_candidates(ctx["c"], name, 5)
    if not hits:
        return ("", "", "", "공식 기관 목록에 없음 — 사람 판단")
    h = hits[0]
    more = f" 외 {len(hits) - 1}곳 — 확인" if len(hits) > 1 else ""
    return (h["suggest_nm"], h["src"], h["code"], f"{h['how']}: {h['official_nm']}{more}" + ("" if h["current"] else " (현재 목록 아님)"))


def write_values(c, vid, attr, off, vals, ctx, row, pref):
    c.execute("DELETE FROM hdp.mtdt_vl WHERE datst_ver_sn=%s AND atrb_sn=%s AND pvsn_sn=%s",
              (vid, attr["attribute_id"], off))
    for i, v in enumerate(vals, 1):
        c.execute("""INSERT INTO hdp.mtdt_vl (datst_ver_sn, atrb_sn, pvsn_sn, vl_seq, vl_cn, vl_cnt, vl_ymd,
                     vl_end_ymd, vl_url_addr, cd_sn, inst_sn, orgtxt_cn, vl_src_cd, stsf_stts_cd, rprs_yn, bss_doc_sn,
                     bss_pstn_cn, bss_orgtxt_cn, rgtr_id)
                     VALUES (%s,%s,%s,%s,%s,%s,to_char((%s)::date, 'YYYYMMDD'),to_char((%s)::date, 'YYYYMMDD'),NULL,NULL,%s,%s,%s,'확보',CASE (%s)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END,%s,%s,%s,%s)""",
                  (vid, attr["attribute_id"], off, i, v.get("value_txt"), v.get("value_num"), v.get("value_dt"), v.get("value_end_dt"),
                   v.get("org_id"), v.get("raw_value"), v.get("origin_cd"), pref, ctx["doc"], f"데이터셋 시트 {row['_row']}행",
                   v.get("raw_value") or v.get("value_txt"), WHO))


def write_tables(c, vid, off, ts):
    c.execute("DELETE FROM hdp.mtdt_datst_tbl WHERE datst_ver_sn=%s AND pvsn_sn=%s AND dtl_level_cd='목록'", (vid, off))
    for i, t in enumerate(ts or [], 1):
        c.execute("""INSERT INTO hdp.mtdt_datst_tbl (datst_ver_sn, pvsn_sn, tbl_seq, tbl_eng_nm, tbl_korn_nm, dtl_level_cd,
                     cmbn_pvsn_yn, sngl_pvsn_yn, bgng_yr, end_yr, expln_cn)
                     VALUES (%s,%s,%s,%s,%s,'목록',CASE (%s)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END,CASE (%s)::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END,(%s)::text,(%s)::text,%s)
                     ON CONFLICT (datst_ver_sn, pvsn_sn, tbl_seq) DO UPDATE SET tbl_eng_nm=EXCLUDED.tbl_eng_nm,
                       tbl_korn_nm=EXCLUDED.tbl_korn_nm, cmbn_pvsn_yn=EXCLUDED.cmbn_pvsn_yn, sngl_pvsn_yn=EXCLUDED.sngl_pvsn_yn,
                       bgng_yr=EXCLUDED.bgng_yr, end_yr=EXCLUDED.end_yr, expln_cn=EXCLUDED.expln_cn""",
                  (vid, off, i, t["테이블명(영문)"], t["테이블명(국문)"] or "-", t["결합 제공"] == "O", t["단독 제공"] == "O",
                   year(t["시작연도"]), year(t["종료연도"]), t["비고"]))


def offering_fields(row, guides):
    ap = parse_apply(row["데이터 신청절차"])
    g = row["자료집ID"] if row["자료집ID"] in guides else None
    return dict(provider_type_cd=row["제공유형"], apply_txt=row["데이터 신청절차"],
                apply_channel_nm=((ap.get("신청", "") or "").split(">")[0].strip() or None),
                difficulty_cd=ap.get("난이도"), irb_txt=ap.get("IRB"), cost_txt=ap.get("비용"), restriction_txt=ap.get("제한정보"), guide_cd=g)


# ------------------------------------------------------------------ 이력
def history():
    return json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else []


def previous_file():
    for h in reversed(history()):
        if not h.get("undone") and (LOAD_DIR / h["original"]).exists():
            return LOAD_DIR / h["original"]
    return BASELINE


# ------------------------------------------------------------------ 본체
def run(c, path, apply_):
    stamp = datetime.now().strftime("%y%m%d_%H%M")
    prev_path = previous_file()
    rows, tables = read_xlsx(path)
    prev_rows, prev_tables = read_xlsx(prev_path) if prev_path.exists() else ([], {})
    prev = {r["데이터셋ID"]: r for r in prev_rows if r["데이터셋ID"]}
    A = attr_map(c)
    guides = {r["guide_cd"] for r in c.execute("SELECT dtbk_cd guide_cd FROM hdp.mtdt_dtbk").fetchall()}
    cats = {r["catalog_cd"]: r["catalog_id"] for r in c.execute("SELECT ctlg_cd catalog_cd, ctlg_sn catalog_id FROM hdp.mtdt_ctlg").fetchall()}
    missing_attr = sorted({cd for cd in list(SIMPLE.values()) + ["DS_KEYWORD", "DS_TEMPORAL", "HDP_LAST_UPDATE", "DS_PUBLISHER_MANAGER"]
                           if cd not in A})
    ctx = dict(c=c, notes=[], org_new=_dd(), org_std=_dd(), doc=None, unsaved_ids=set())
    rep = dict(status=[], changes=[], added=[], ended=[], unsaved=[], skipped=[])
    undo = dict(versions=[], offerings=[], new_offerings=[], new_datasets=[])

    # 적재 묶음 · 원천 문서
    raw = Path(path).read_bytes()
    batch = c.execute("""INSERT INTO hdp.mtdt_load_bndl (load_nm, load_type_cd, sou_shp_cd, sou_row_cnt, stts_cd, rgtr_id)
                         VALUES (%s,'갱신','목록',%s,'검증',%s) RETURNING load_sn batch_id""",
                      (f"의정원 목록 적재 {stamp} ({Path(path).name})", len(rows), WHO)).fetchone()["batch_id"]
    khis = M.find_org(c, "한국보건의료정보원")
    ctx["doc"] = c.execute("""INSERT INTO hdp.mtdt_sou_doc (load_sn, inst_sn, file_nm, file_hash_no, doc_frm_cd, doc_knd_cd, doc_yr, utlz_se_cd)
                              VALUES (%s,%s,%s,%s,'xlsx','목록',(%s)::text,'주원천')
                              ON CONFLICT (file_nm, file_hash_no) DO UPDATE SET load_sn=EXCLUDED.load_sn RETURNING sou_doc_sn source_doc_id""",
                           (batch, khis, Path(path).name, hashlib.sha256(raw).hexdigest(), date.today().year)).fetchone()["source_doc_id"]

    # ② 검증
    ids = Counter(r["데이터셋ID"] for r in rows if r["데이터셋ID"])
    for r in rows:
        why = []
        empty = [k for k in REQUIRED if not r[k]]
        if empty:
            why.append("V-01 필수 칸 비어 있음: " + ", ".join(empty))
        if r["데이터셋ID"] and ids[r["데이터셋ID"]] > 1:
            why.append("V-02 데이터셋ID 중복")
        r["_hold"] = " / ".join(why) or None
    seen_dup = set()

    # ③④ 정제 · 저장
    for r in rows:
        i = r["데이터셋ID"]
        if not i:
            rep["unsaved"].append((r["_row"], "-", r["데이터명"], "데이터셋ID가 없어 저장할 수 없음"))
            continue
        if ids[i] > 1:
            if i in seen_dup:
                rep["unsaved"].append((r["_row"], i, r["데이터명"], "V-02 중복 — 같은 ID의 첫 줄만 보류로 저장"))
                continue
            seen_dup.add(i)
        off = c.execute("""SELECT o.pvsn_sn offering_id, o.pvsn_cd offering_cd, o.datst_sn dataset_id, o.ctlg_sn catalog_id, o.pvsn_type_cd provider_type_cd, o.aply_mth_cd access_type_cd, o.acs_url_addr access_url, o.aply_cnter_nm apply_channel_nm, o.aply_prcdr_cn apply_txt, o.dfclt_cd difficulty_cd, o.dlbr_cn irb_txt, o.cst_cn cost_txt, o.lmt_cn restriction_txt, o.dtbk_cd guide_cd, o.stts_cd status_cd, o.hldof_rsn_cn hold_reason_txt, o.reg_dt created_at, o.rgtr_id created_by, o.mdfcn_dt updated_at, o.mdfr_id updated_by, d.now_ver_sn current_version_id, d.datst_cd dataset_cd FROM hdp.mtdt_pvsn o JOIN hdp.mtdt_datst d USING (datst_sn)
                           WHERE o.pvsn_cd=%s""", (i,)).fetchone()
        if off is None:
            new_row(c, r, tables.get(i), ctx, rep, undo, A, guides, cats, batch)
            continue
        old = prev.get(i)
        cols = COLS[1:] if old is None else [k for k in COLS[1:] if old.get(k) != r[k]]
        tchg = old is None or table_sig(prev_tables.get(i)) != table_sig(tables.get(i))
        want_status = "보류" if r["_hold"] else "게시"
        if off["status_cd"] == "종료" and not r["_hold"]:
            want_status = "게시"                       # 다시 들어온 ID
        # 제공(offering) 칸
        before = {k: off[k] for k in ("status_cd", "hold_reason_txt", "provider_type_cd", "apply_txt", "apply_channel_nm", "difficulty_cd",
                                       "irb_txt", "cost_txt", "restriction_txt", "guide_cd", "access_url")}
        after = dict(before, status_cd=want_status, hold_reason_txt=r["_hold"])
        if any(k in cols for k in APPLY_COLS) and not r["_hold"]:
            f = offering_fields(r, guides)
            if f["provider_type_cd"] not in ("결합", "단독", "공통"):
                ctx["notes"].append((i, "제공유형", f"'{f['provider_type_cd']}' — 허용값(결합·단독·공통)이 아니라 기존 값 유지"))
                f["provider_type_cd"] = off["provider_type_cd"]
            if r["자료집ID"] and r["자료집ID"] not in guides:
                ctx["notes"].append((i, "자료집ID", f"'{r['자료집ID']}' — 자료집에 없는 ID라 비움"))
            after.update(f)
            if "데이터 신청절차" in cols:
                u = url_of(r["데이터 신청절차"])
                if u and u != before["access_url"]:
                    after["access_url"] = u
                    rep["changes"].append((i, "신청 링크", before["access_url"], u, "확인 필요" if before["access_url"] else ""))
        if after != before:
            sets = {k: v for k, v in after.items() if v != before[k]}
            c.execute(f"UPDATE hdp.mtdt_pvsn SET {std.set_sql('meta.offering', sets)}, mdfcn_dt=now(), mdfr_id=%s WHERE pvsn_sn=%s",
                      [*sets.values(), WHO, off["offering_id"]])
            undo["offerings"].append(dict(offering_id=off["offering_id"], before={k: before[k] for k in sets}))
            M.audit(c, "offering", off["offering_id"], "상태변경" if set(sets) <= {"status_cd", "hold_reason_txt"} else "수정",
                    before={k: before[k] for k in sets}, after=sets, user=WHO, reason=f"의정원 목록 적재 {stamp}")
            for k in sets:
                if k in ("status_cd", "hold_reason_txt", "access_url"):
                    continue
                rep["changes"].append((i, k, before[k], sets[k], ""))
        rep["status"].append((i, r["데이터명"], want_status, r["_hold"] or ""))
        if r["_hold"]:
            continue                                     # 보류 줄은 값을 바꾸지 않음
        val_cols = [k for k in cols if k in SIMPLE or k in TEMPORAL or k in ("주요 키워드", "최종 업데이트 일자", "기관명")]
        if not val_cols and not tchg:
            continue
        # 바뀐 데이터셋만 새 버전
        dsid = off["dataset_id"]
        busy = c.execute("""SELECT ver_seq version_no, stts_cd status_cd FROM hdp.mtdt_datst_ver WHERE datst_sn=%s AND stts_cd IN ('작성','검증','승인','반려')""",
                         (dsid,)).fetchone()
        if busy:
            rep["skipped"].append((i, r["데이터명"], f"관리 화면에서 고치는 중인 버전(v{busy['version_no']} {busy['status_cd']})이 있어 값은 건너뜀"))
            continue
        vid = ctx.setdefault("newver", {}).get(dsid)
        if vid is None:
            prev_v = off["current_version_id"]
            vid = M.copy_version(c, dsid, WHO, f"의정원 목록 적재 {stamp}")
            ctx["newver"][dsid] = vid
            undo["versions"].append(dict(dataset_id=dsid, new=vid, prev=prev_v))
        pref = (c.execute("""SELECT bool_or((rprs_yn = 'Y')) p FROM hdp.mtdt_vl WHERE datst_ver_sn=%s AND pvsn_sn=%s""",
                          (vid, off["offering_id"])).fetchone()["p"])
        pref = (i == off["dataset_cd"]) if pref is None else pref
        done = set()
        for col in val_cols:
            for cd, vals in values_for(col, r, ctx):
                if cd in done or cd not in A:
                    continue
                done.add(cd)
                was = db_display(c, vid, A[cd]["attribute_id"], off["offering_id"])
                write_values(c, vid, A[cd], off["offering_id"], vals, ctx, r, pref)
                now = db_display(c, vid, A[cd]["attribute_id"], off["offering_id"])
                if (was or "") != (now or ""):
                    # 글자 그대로 들어가는 칸만: 직전 엑셀 값과 DB 값이 달랐다면 누군가 DB에서 고친 것 → 덮었다고 표시
                    flag = "확인 필요 — 원천이 바뀌어 DB에서 고친 값을 덮음" if (
                        old and was and col in SIMPLE and old.get(col) and was != old.get(col)) else ""
                    rep["changes"].append((i, A[cd]["label_ko"], was, now, flag))
                if cd == "DS_PUBLISHER_MANAGER" and vals and i == off["dataset_cd"]:
                    c.execute("UPDATE hdp.mtdt_datst_ver SET pvsn_inst_sn=%s WHERE datst_ver_sn=%s", (vals[0]["org_id"], vid))
        if tchg:
            write_tables(c, vid, off["offering_id"], tables.get(i))
            rep["changes"].append((i, "제공 테이블 목록", f"{len(prev_tables.get(i) or [])}개", f"{len(tables.get(i) or [])}개", ""))

    # 엑셀에서 빠진 ID → 종료 (직전 엑셀에 있던 것만)
    now_ids = set(ids)
    for i in sorted(set(prev) - now_ids):
        o = c.execute("SELECT pvsn_sn offering_id, stts_cd status_cd FROM hdp.mtdt_pvsn WHERE pvsn_cd=%s", (i,)).fetchone()
        if o and o["status_cd"] != "종료":
            c.execute("UPDATE hdp.mtdt_pvsn SET stts_cd='종료', mdfcn_dt=now(), mdfr_id=%s WHERE pvsn_sn=%s", (WHO, o["offering_id"]))
            undo["offerings"].append(dict(offering_id=o["offering_id"], before={"status_cd": o["status_cd"]}))
            M.audit(c, "offering", o["offering_id"], "상태변경", before={"status_cd": o["status_cd"]}, after={"status_cd": "종료"},
                    user=WHO, reason=f"의정원 목록 적재 {stamp} — 새 엑셀에 없음")
            rep["ended"].append((i, prev[i]["데이터명"], o["status_cd"]))

    # 새 버전 적용 (이전 적용본은 종료로 남김)
    for x in undo["versions"]:
        c.execute("""UPDATE hdp.mtdt_datst_ver SET stts_cd='종료', aplcn_end_dt=now() WHERE datst_sn=%s AND stts_cd='적용'""",
                  (x["dataset_id"],))
        c.execute("""UPDATE hdp.mtdt_datst_ver SET stts_cd='적용', aplcn_bgng_dt=now(), load_sn=%s, mdfcn_dt=now(), mdfr_id=%s
                     WHERE datst_ver_sn=%s""", (batch, WHO, x["new"]))
        c.execute("UPDATE hdp.mtdt_datst SET now_ver_sn=%s WHERE datst_sn=%s", (x["new"], x["dataset_id"]))

    # ⑥ 건수 대조 (검색 문서 만들기 전 원본 테이블)
    saved = sorted(now_ids - ctx["unsaved_ids"])
    db = c.execute("""SELECT stts_cd status_cd, pvsn_type_cd provider_type_cd, count(*) n FROM hdp.mtdt_pvsn WHERE pvsn_cd = ANY(%s) GROUP BY 1,2""",
                   (saved,)).fetchall()
    st, pt_db = Counter(), Counter()
    for x in db:
        st[x["status_cd"]] += x["n"]
        if x["status_cd"] == "게시":
            pt_db[x["provider_type_cd"]] += x["n"]
    pt_x = Counter(r["제공유형"] for r in rows if r["데이터셋ID"] in saved and not r["_hold"])   # 게시될 줄 (보류 줄은 DB 값 유지라 제외)
    checks = [("엑셀 데이터셋ID 수 = 게시 + 보류", len(saved), st["게시"] + st["보류"])]
    for k in sorted(set(pt_x) | set(pt_db), key=str):
        checks.append((f"게시 중 제공유형 '{k}' 건수 (엑셀 = DB)", pt_x[k], pt_db[k]))
    # ⑤ 검색 문서 다시 만들기 + 시험
    hold = None
    try:
        with c.transaction():
            run_ = M.refresh_search(c, None, f"의정원 목록 적재 {stamp}", WHO, raise_hold=True)
    except M.SearchHold as e:
        hold = e
        run_ = None
    pub = c.execute("SELECT count(*) n FROM hdp.mtdt_pvsn WHERE stts_cd='게시'").fetchone()["n"]
    sd = c.execute("SELECT count(*) n FROM hdp.srch_doc").fetchone()["n"]
    checks.append(("검색 문서 수 = 게시 수", pub, sd))
    ok = all(a == b for _, a, b in checks) and hold is None

    held = st["보류"]
    c.execute("UPDATE hdp.mtdt_load_bndl SET load_row_cnt=%s, hldof_row_cnt=%s, stts_cd=%s, rflt_dt=%s WHERE load_sn=%s",
              (st["게시"], held, "적용" if ok else "반려", datetime.now() if ok else None, batch))
    LOAD_DIR.mkdir(parents=True, exist_ok=True)
    out = LOAD_DIR / f"{stamp}_적재결과서{'' if apply_ and ok else '.미리보기' if ok else '.중단'}.xlsx"
    write_report(out, path, prev_path, rows, rep, ctx, checks, hold, run_, missing_attr, ok, apply_)
    return ok, out, stamp, batch, undo, hold, checks


def _dd():
    from collections import defaultdict
    return defaultdict(list)


def new_row(c, r, ts, ctx, rep, undo, A, guides, cats, batch):
    i = r["데이터셋ID"]
    cat_cd, ch, catg = classify(i)
    if not cat_cd or cat_cd not in cats:
        ctx["unsaved_ids"].add(i)
        rep["unsaved"].append((r["_row"], i, r["데이터명"], f"새 ID인데 창구·카탈로그를 정할 수 없음 ({cat_cd or 'ID 모양 모름'})"))
        return
    oid = org_of(ctx, r["기관명"], i)
    if not oid:
        ctx["unsaved_ids"].add(i)
        rep["unsaved"].append((r["_row"], i, r["데이터명"], "새 ID인데 기관명이 없어 저장할 수 없음 (V-01)"))
        return
    pt = r["제공유형"] if r["제공유형"] in ("결합", "단독", "공통") else None
    if not pt:
        ctx["unsaved_ids"].add(i)
        rep["unsaved"].append((r["_row"], i, r["데이터명"], f"새 ID인데 제공유형 '{r['제공유형']}'이 허용값이 아님"))
        return
    did = c.execute("""INSERT INTO hdp.mtdt_datst (datst_cd, datst_knd_cd, datst_se_cd, datst_type_cd, rgtr_id)
                       VALUES (%s,'단일',%s,%s,%s) RETURNING datst_sn dataset_id""", (i, catg, dtype(r["데이터명"]), WHO)).fetchone()["dataset_id"]
    vid = c.execute("""INSERT INTO hdp.mtdt_datst_ver (datst_sn, ver_seq, std_ver_sn, load_sn, pvsn_inst_sn, stts_cd, aplcn_bgng_dt,
                       chg_cn, rgtr_id, mdfr_id) VALUES (%s,1,%s,%s,%s,'적용',now(),'의정원 목록 적재 — 새 데이터셋',%s,%s)
                       RETURNING datst_ver_sn dataset_version_id""", (did, M.profile_id(c), batch, oid, WHO, WHO)).fetchone()["dataset_version_id"]
    c.execute("UPDATE hdp.mtdt_datst SET now_ver_sn=%s WHERE datst_sn=%s", (vid, did))
    f = offering_fields(r, guides)
    st = "보류" if r["_hold"] else "게시"
    off = c.execute("""INSERT INTO hdp.mtdt_pvsn (pvsn_cd, datst_sn, ctlg_sn, pvsn_type_cd, acs_url_addr, aply_cnter_nm, aply_prcdr_cn,
                       dfclt_cd, dlbr_cn, cst_cn, lmt_cn, dtbk_cd, stts_cd, hldof_rsn_cn, rgtr_id)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING pvsn_sn offering_id""",
                    (i, did, cats[cat_cd], pt, url_of(r["데이터 신청절차"]), f["apply_channel_nm"], f["apply_txt"], f["difficulty_cd"],
                     f["irb_txt"], f["cost_txt"], f["restriction_txt"], f["guide_cd"], st, r["_hold"], WHO)).fetchone()["offering_id"]
    done = set()
    for col in COLS[1:]:
        for cd, vals in values_for(col, r, ctx):
            if cd in done or cd not in A or not vals:
                continue
            done.add(cd)
            write_values(c, vid, A[cd], off, vals, ctx, r, True)
    write_tables(c, vid, off, ts)
    undo["new_offerings"].append(off)
    undo["new_datasets"].append(did)
    rep["added"].append((i, r["데이터명"], r["기관명"], ch, st))
    rep["status"].append((i, r["데이터명"], st, r["_hold"] or ""))


# ------------------------------------------------------------------ 적재 결과서
def write_report(out, path, prev_path, rows, rep, ctx, checks, hold, run_, missing_attr, ok, apply_):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    head_fill, bad = PatternFill("solid", fgColor="DCE6F1"), PatternFill("solid", fgColor="F8CBAD")

    def sheet(title, header, data, widths):
        ws = wb.create_sheet(title)
        ws.append(header)
        for cell in ws[1]:
            cell.font, cell.fill = Font(bold=True), head_fill
        for d in data:
            ws.append([("" if v is None else str(v)) for v in d])
        for k, w in enumerate(widths):
            ws.column_dimensions[chr(65 + k)].width = w
        ws.freeze_panes = "A2"
        return ws

    ws = wb.active
    ws.title = "요약"
    st = Counter(x[2] for x in rep["status"])
    lines = [("구분", "내용"),
             ("결과", ("반영함" if apply_ else "미리 보기 (DB 바뀌지 않음)") if ok else "중단 — 건수 대조 또는 검색 시험 실패, DB 바뀌지 않음"),
             ("새 엑셀", Path(path).name), ("비교 기준(직전 엑셀)", prev_path.name),
             ("엑셀 줄 수", len(rows)), ("게시", st["게시"]), ("보류", st["보류"]), ("저장 못 함", len(rep["unsaved"])),
             ("새로 추가", len(rep["added"])), ("엑셀에서 빠져 종료", len(rep["ended"])), ("바뀐 항목", len(rep["changes"])),
             ("관리 화면 작업 중이라 건너뜀", len(rep["skipped"])), ("기관명 보강 목록", len(ctx["org_new"])),
             ("검색 시험", "보류 — " + str(hold)
              if hold else (f"반영 (통과 {run_['pass_cnt']} · 실패 {run_['fail_cnt']}, 실패는 참고 케이스)" if run_ else "-"))]
    if missing_attr:
        lines.append(("DB에 없는 속성(건너뜀)", ", ".join(missing_attr)))
    for l in lines:
        ws.append(list(l))
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 30, 90
    for cell in ws[1]:
        cell.font, cell.fill = Font(bold=True), head_fill
    ws2 = sheet("건수 대조", ["대조 항목", "기준", "DB", "결과"],
                [(a, b, cnt, "일치" if b == cnt else "불일치") for a, b, cnt in checks], [40, 10, 10, 10])
    for row in ws2.iter_rows(min_row=2):
        if row[3].value == "불일치":
            for cell in row:
                cell.fill = bad
    sheet("게시·보류", ["데이터셋ID", "데이터명", "상태", "보류 사유"], rep["status"], [12, 50, 8, 50])
    ws3 = sheet("바뀐 항목", ["데이터셋ID", "항목", "지금 DB 값", "새 값", "비고"], rep["changes"], [12, 20, 50, 50, 40])
    for row in ws3.iter_rows(min_row=2):
        if row[4].value:
            row[4].fill = bad
        for cell in row[2:4]:
            cell.alignment = Alignment(wrap_text=False)
    sheet("새로 추가", ["데이터셋ID", "데이터명", "기관명", "창구", "상태"], rep["added"], [12, 50, 30, 10, 8])
    sheet("종료", ["데이터셋ID", "데이터명", "이전 상태"], rep["ended"], [12, 50, 10])
    sheet("저장 못 함", ["엑셀 행", "데이터셋ID", "데이터명", "사유"], rep["unsaved"], [8, 12, 50, 60])
    sheet("건너뜀", ["데이터셋ID", "데이터명", "사유"], rep["skipped"], [12, 50, 60])
    cand = ctx.get("org_cand", {})
    sheet("기관명 보강 목록", ["원문 기관명 (미확정 기관으로 등록 — 관리자 › 기관 관리에서 확인)", "데이터셋 수", "데이터셋ID", "규칙 표기 제안", "공식 출처", "출처 코드", "공식 이름 · 메모"],
          [(k, len(v), ", ".join(v), *cand.get(k, ("", "", "", ""))) for k, v in sorted(ctx["org_new"].items())], [40, 12, 40, 30, 10, 24, 40])
    sheet("기관명 표준화", ["엑셀 기관명", "표준명", "데이터셋 수"],
          [(k[0], k[1], len(v)) for k, v in sorted(ctx["org_std"].items())], [40, 40, 12])
    sheet("정제 메모", ["데이터셋ID", "규칙", "내용"], ctx["notes"], [12, 12, 80])
    wb.save(out)


# ------------------------------------------------------------------ 되돌리기
def undo_last(c):
    hs = history()
    h = next((x for x in reversed(hs) if not x.get("undone")), None)
    if not h:
        print("되돌릴 적재가 없습니다."); return
    u = json.loads((LOAD_DIR / h["undo"]).read_text(encoding="utf-8"))
    for x in u["versions"]:
        c.execute("UPDATE hdp.mtdt_datst_ver SET stts_cd='종료', aplcn_end_dt=now() WHERE datst_ver_sn=%s", (x["new"],))
        if x["prev"]:
            c.execute("UPDATE hdp.mtdt_datst_ver SET stts_cd='적용', aplcn_end_dt=NULL WHERE datst_ver_sn=%s", (x["prev"],))
        c.execute("UPDATE hdp.mtdt_datst SET now_ver_sn=%s WHERE datst_sn=%s", (x["prev"], x["dataset_id"]))
    for x in reversed(u["offerings"]):
        sets = x["before"]
        c.execute(f"UPDATE hdp.mtdt_pvsn SET {std.set_sql('meta.offering', sets)}, mdfcn_dt=now(), mdfr_id=%s WHERE pvsn_sn=%s",
                  [*sets.values(), WHO + " 되돌림", x["offering_id"]])
    if u["new_offerings"]:
        c.execute("UPDATE hdp.mtdt_pvsn SET stts_cd='종료' WHERE pvsn_sn = ANY(%s)", (u["new_offerings"],))
        c.execute("UPDATE hdp.mtdt_datst SET oper_stts_cd='비공개' WHERE datst_sn = ANY(%s)", (u["new_datasets"],))
    r = M.refresh_search(c, None, f"적재 되돌림 {h['stamp']}", WHO)
    c.execute("UPDATE hdp.mtdt_load_bndl SET stts_cd='반려' WHERE load_sn=%s", (h["batch_id"],))
    c.commit()
    h["undone"] = datetime.now().isoformat(timespec="seconds")
    HISTORY.write_text(json.dumps(hs, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"되돌림: {h['stamp']} ({h['file']}) — 버전 {len(u['versions'])} · 제공 {len(u['offerings'])} · 새 데이터셋 {len(u['new_datasets'])}"
          f" · 검색 문서 {r['status_cd']}")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        if "--history" in sys.argv:
            for h in history():
                print(f"{h['stamp']}  {h['file']}  게시 {h['published']} · 보류 {h['held']}  {'되돌림 ' + h['undone'] if h.get('undone') else ''}")
            return
        if "--undo" in sys.argv:
            return undo_last(c)
        if not args:
            print(__doc__); return
        path = Path(args[0])
        if not path.exists():
            raise SystemExit(f"파일이 없습니다: {path}")
        apply_ = "--apply" in sys.argv
        ok, out, stamp, batch, undo, hold, checks = run(c, path, apply_)
        for a, b, n in checks:
            print(f"  {'일치' if b == n else '불일치'}  {a}: 기준 {b} / DB {n}")
        if hold:
            print("  검색 시험 보류:", hold)
        if not ok or not apply_:
            c.rollback()
            print(("\n미리 보기 — DB는 바뀌지 않았습니다. 결과서를 확인하고 반영하려면 --apply" if ok else
                   "\n중단 — 건수가 맞지 않거나 검색 시험에 실패해 아무것도 바꾸지 않았습니다."), "\n결과서:", out)
            return
        orig = f"{stamp}_원본_{path.name}"
        shutil.copy2(path, LOAD_DIR / orig)
        (LOAD_DIR / f"{stamp}_되돌리기.json").write_text(json.dumps(undo, ensure_ascii=False, default=str, indent=1), encoding="utf-8")
        c.commit()
        st = c.execute("SELECT load_row_cnt loaded_cnt, hldof_row_cnt held_cnt FROM hdp.mtdt_load_bndl WHERE load_sn=%s", (batch,)).fetchone()
        hs = history()
        hs.append(dict(stamp=stamp, file=path.name, original=orig, undo=f"{stamp}_되돌리기.json", report=out.name, batch_id=batch,
                       published=st["loaded_cnt"], held=st["held_cnt"], applied=datetime.now().isoformat(timespec="seconds")))
        HISTORY.write_text(json.dumps(hs, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n반영했습니다. 결과서: {out}\n되돌리기: python -m batch.load_excel --undo")


if __name__ == "__main__":
    main()

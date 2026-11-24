"""K-CURE 카탈로그 레이아웃(항목정의서 xlsx) → Lv2(테이블·항목·코드값) 적재

실행 (hdp-proto 폴더에서):
  .\\.venv\\Scripts\\python -m tools.import_lv2 "C:\\...\\K-CURE\\임상"                 폴더 안 xlsx 전부
  .\\.venv\\Scripts\\python -m tools.import_lv2 "...\\국립암센터_위암_260715154115.xlsx"   파일 하나
  옵션  --dataset 7   데이터셋 직접 지정 (파일 하나일 때)
        --dry-run     읽기만 하고 DB에 넣지 않음

대상 데이터셋 찾는 법: 파일명 '기관_데이터명_날짜.xlsx' → dataset_code 'KCURE-기관_데이터명'
같은 데이터셋의 현재 적용 버전에 이미 Lv2가 있으면 지우고 다시 넣는다 (코드표는 'K-CURE 공통코드' 체계에 합쳐짐)
"""
import argparse
import re
import sys
from pathlib import Path

import openpyxl
import psycopg
from psycopg.rows import dict_row

from ai import meta_store as M
from common import config
from setup.setup_meta import dataset_for_key, load_lv2

S = "meta"

NUM = re.compile(r"^\s*\d+\s*$")


def _s(v):
    return None if v is None else str(v).strip()


def _sheet(wb, *words):
    return next((ws for ws in wb.worksheets if all(w in ws.title for w in words)), None)


def parse(path):
    """xlsx 한 개 → load_lv2 입력(dict)"""
    p = Path(path)
    m = re.match(r"(.+?)_(.+)_\d{12}$", p.stem)
    org, name = (m.group(1), m.group(2)) if m else (p.stem.split("_")[0], "_".join(p.stem.split("_")[1:]))
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    lst, var, code = _sheet(wb, "목록"), _sheet(wb, "변수"), _sheet(wb, "코드")
    if var is None:
        raise ValueError("'데이터셋변수(항목)정보' 시트가 없습니다")
    tables, elements, codes = [], [], []
    seen = set()
    for r in (lst.iter_rows(values_only=True) if lst else []):
        if r and NUM.match(_s(r[0]) or "") and _s(r[2]):
            tables.append({"seq": int(_s(r[0])), "name_ko": _s(r[1]), "name": _s(r[2]),
                           "n": int(_s(r[3])) if NUM.match(_s(r[3]) or "") else None})
            seen.add(_s(r[2]))
    for r in var.iter_rows(values_only=True):
        r = list(r) + [None] * 10
        if not (NUM.match(_s(r[0]) or "") and _s(r[2]) and _s(r[5])):
            continue
        if _s(r[2]) not in seen:            # 목록 시트에 없는 테이블도 받아 둔다
            seen.add(_s(r[2]))
            tables.append({"seq": int(_s(r[0])), "name_ko": _s(r[1]), "name": _s(r[2]), "n": None})
        elements.append({"table": _s(r[2]), "seq": int(_s(r[3])) if NUM.match(_s(r[3]) or "") else len(elements) + 1,
                         "name_ko": _s(r[4]), "name": _s(r[5]), "desc": _s(r[6]), "sample": _s(r[7]),
                         "dtype": _s(r[8]), "apply": _s(r[9]) or ""})
    for r in (code.iter_rows(values_only=True) if code else []):
        if r and NUM.match(_s(r[0]) or "") and _s(r[2]) is not None:
            codes.append({"set_id": _s(r[0]), "set_name": _s(r[1]), "code": _s(r[2]), "name": _s(r[3])})
    return {"file": p.name, "org": org, "key": f"{org}_{name}", "tables": tables, "elements": elements, "codes": codes}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--dataset", type=int)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    src = Path(a.path)
    files = sorted(src.glob("*.xlsx")) if src.is_dir() else [src]
    files = [f for f in files if not f.name.startswith("~$")]
    if not files:
        print("xlsx 파일이 없습니다"); return 1
    conn = psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True)
    ok = 0
    for f in files:
        try:
            lv2 = parse(f)
        except Exception as e:  # noqa: BLE001
            print(f"  ! {f.name}: 읽기 실패 - {e}"); continue
        did = a.dataset if (a.dataset and len(files) == 1) else None
        if not did:
            did, _ = dataset_for_key(conn, lv2["key"], lv2.get("org"))
        head = f"  {f.name}: 테이블 {len(lv2['tables'])} · 항목 {len(lv2['elements'])} · 코드값 {len(lv2['codes'])}"
        if not did:
            print(head + f"  → 대상 데이터셋 없음 ({lv2['key']}). --dataset 으로 지정하세요"); continue
        if a.dry_run:
            print(head + f"  → 데이터셋 #{did} (dry-run)"); continue
        with conn.transaction():
            vid = conn.execute(f"SELECT current_version_id v FROM {S}.dataset WHERE dataset_id=%s", (did,)).fetchone()["v"]
            msg = load_lv2(conn, lv2, did)
            M.refresh_search(conn, [did], f"항목정의서 적재 {f.name}")
        print(f"  + {f.name} → 데이터셋 #{did} 버전 #{vid}: {msg}")
        ok += 1
    print(f"완료: {ok}/{len(files)}개 파일")
    return 0


if __name__ == "__main__":
    sys.exit(main())

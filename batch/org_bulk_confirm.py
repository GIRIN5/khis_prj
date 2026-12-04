"""기관 표기명 일괄 확정 — data/org/기관_표기명_일괄확정안_*.xlsx (최신)의 '확정 = Y' 줄 (11/27)

  .\\.venv\\Scripts\\python -m batch.org_bulk_confirm            미리 보기 (DB 그대로 — 무엇이 바뀌는지만)
  .\\.venv\\Scripts\\python -m batch.org_bulk_confirm --apply    반영 → 바뀐 데이터셋 검색 문서 다시 만들기

하는 일 (관리자 › 기관 관리 화면의 '합치기' · '확정'을 여러 줄 한꺼번에 — 같은 함수 backend.services.orgs 사용)
  1. 조치 = 합치기 : '지금 기관'을 '합칠 기관'에 합침 (데이터셋·값은 옮겨지고 이름은 그 기관의 다른 이름으로 남음 · 지우지 않음)
  2. 조치 = 확정   : 표기명 · 공식 기록(기준 출처 + 출처 코드) · 근거 URL · 유형 · 설립 구분 · 상위 기관 · 다른 이름 기록, 확인자 · 확인일 남김
     공식 이름은 엑셀 칸이 아니라 공식 기관 목록(cmm.org_registry)에서 출처 코드로 가져옴
  보류 · 확정 칸이 Y 가 아닌 줄은 건너뜀. 한 줄이라도 오류면 전체를 되돌림 (반영 안 됨)
"""
import sys
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from backend.core import config
from backend.services import orgs as OG

ORG = Path(__file__).resolve().parent.parent / "data" / "org"


def rows():
    from openpyxl import load_workbook
    fs = sorted(ORG.glob("기관_표기명_일괄확정안_*.xlsx"))
    if not fs:
        raise SystemExit("data/org 에 기관_표기명_일괄확정안_*.xlsx 가 없음")
    ws = load_workbook(fs[-1], read_only=True, data_only=True)["일괄 확정안"]
    it = ws.iter_rows(values_only=True)
    head = [str(h or "").strip() for h in next(it)]
    out = []
    for r in it:
        d = {h: (None if v is None else str(v).strip() if not isinstance(v, (int, float)) else v) for h, v in zip(head, r)}
        if d.get("org_id") and str(d.get("확정 (Y/N)") or "").upper() == "Y":
            out.append(d)
    return fs[-1], out


def _i(v):
    try:
        return int(float(v)) if v not in (None, "") else None
    except ValueError:
        return None


def main(apply=False):
    f, rs = rows()
    print(f"■ {f.name} · 확정=Y {len(rs)}줄")
    ds = set()
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        try:
            for d in [x for x in rs if x.get("조치") == "합치기"]:
                src, dst = _i(d["org_id"]), _i(d.get("합칠 기관 org_id"))
                r = OG.merge(c, src, dst, user=d.get("확인자") or "기관 일괄 확정", reason=d.get("메모") or "같은 기관 — 일괄 확정안")
                ds.update(r["datasets"])
                print(f"  합치기 #{src} {d['지금 이름']} → #{dst} · 옮긴 행 {sum(r['moved'].values())}")
            for d in [x for x in rs if x.get("조치") == "확정"]:
                oid = _i(d["org_id"])
                al = [{"name": a.split(":", 1)[-1].strip(), "type": a.split(":", 1)[0].strip() if ":" in a else "표기변형"}
                      for a in str(d.get("다른 이름 추가") or "").split(";") if a.strip()]
                b = dict(display_nm=d["표기명 (화면 이름)"], official_src_cd=d.get("기준 출처") or "사람 판단", official_src_key=d.get("출처 코드"),
                         basis_url=d.get("근거 URL"), org_type_cd=d.get("유형"), found_type_cd=d.get("설립 구분"), parent_org_id=_i(d.get("상위 기관 org_id")), aliases=al)
                r = OG.confirm(c, oid, b, user=d.get("확인자") or "기관 일괄 확정")
                if r["renamed"]:
                    ds.update(OG.datasets_of(c, [oid]))
                print(f"  확정 #{oid} {d['지금 이름']} → '{d['표기명 (화면 이름)']}' · {b['official_src_cd']}" + (" · 이름 바뀜" if r["renamed"] else ""))
        except (OG.OrgError, psycopg.Error) as e:
            c.rollback()
            print(f"! 오류 — 전체 되돌림: {e}"); return
        if not apply:
            c.rollback(); print(f"■ 미리 보기 (DB 변경 없음 — 반영하려면 --apply) · 검색 문서를 다시 만들 데이터셋 {len(ds)}건"); return
        c.commit(); print("■ 반영 완료")
        if ds:
            from backend.services import metadata as M
            r = M.refresh_search(c, sorted(ds), "기관 표기명 일괄 확정", "관리자")
            c.commit()
            print(f"  검색 문서 다시 만들기 ({len(ds)}건): {r['status_cd']} (통과 {r.get('pass_cnt')} · 실패 {r.get('fail_cnt')})")


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)

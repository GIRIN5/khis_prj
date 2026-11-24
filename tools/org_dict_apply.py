"""기관 표준명 · 별칭 사전 반영 — data/org/기관_표준명_별칭사전(안).xlsx 에서 '적용 = Y' 인 줄만 (11/19)

실행 (hdp-proto 폴더):
  .\\.venv\\Scripts\\python -m tools.org_dict_apply            미리보기 — 무엇이 몇 행 바뀌는지만 (DB 그대로)
  .\\.venv\\Scripts\\python -m tools.org_dict_apply --apply    반영 → 검색 문서 다시 만들기 + 인수 시험 (실패하면 검색 반영 보류)

  1. 표기 통합: 지금 기관을 가리키던 모든 칸(데이터셋 버전 제공기관 · 메타데이터 값 · 카탈로그 · 자료집 · 원천 문서 · 코드 그룹 · 저자 소속 …)을
               표준명 기관으로 바꾸고, 지금 이름은 표준명의 '표기변형' 이름으로 옮김. 지금 기관 행은 지우지 않고 사용 안 함 + 이어지는 기관(successor) 표시
  2. 상위 기관: parent_org_id 기록
  3. 별칭    : cmm.org_name 에 추가 (이미 있는 이름은 건너뜀)
  모든 변경은 cmm.audit_log 에 남김
"""
import sys
from collections import Counter
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

try:
    from common import config
except ImportError:
    config = None

XLSX = Path(__file__).resolve().parent.parent / "data" / "org" / "기관_표준명_별칭사전(안).xlsx"
WHO = "기관 사전 반영"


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
            r = q("SELECT org_id FROM cmm.organization WHERE org_nm = %s AND is_active", (name,)) or \
                q("SELECT n.org_id FROM cmm.org_name n JOIN cmm.organization o USING (org_id) WHERE n.name_nm = %s AND o.is_active", (name,))
            return r[0]["org_id"] if r else None

        fks = q("""SELECT conrelid::regclass::text t, a.attname col FROM pg_constraint k
                   JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = ANY(k.conkey)
                   WHERE k.contype = 'f' AND k.confrelid = 'cmm.organization'::regclass AND conrelid <> 'cmm.org_name'::regclass""")
        # 1) 표기 통합
        for g, cur, _, std, _, why, _ in merge:
            src, dst = org(cur), org(std)
            if not src or not dst:
                print(f"  ! {g} '{cur}' → '{std}': 기관을 찾지 못함 (건너뜀)"); continue
            if src == dst:
                n["통합 이미 됨"] += 1; continue
            moved = []
            for f in fks:
                k = c.execute(f"UPDATE {f['t']} SET {f['col']} = %s WHERE {f['col']} = %s", (dst, src)).rowcount
                if k:
                    moved.append(f"{f['t']}.{f['col']} {k}")
                    n[f"통합: {f['t']}.{f['col']} 행"] += k
            c.execute("""UPDATE cmm.org_name SET org_id = %s, name_type_cd = CASE WHEN name_type_cd = '공식' THEN '표기변형' ELSE name_type_cd END
                         WHERE org_id = %s""", (dst, src))
            c.execute("UPDATE cmm.organization SET is_active = FALSE, successor_org_id = %s, updated_at = now(), updated_by = %s WHERE org_id = %s",
                      (dst, WHO, src))
            c.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_val, after_val, reason_txt, changed_by)
                         VALUES ('cmm.organization', %s, 'successor_org_id', '상태변경', %s, %s, %s, %s)""",
                      (src, Jsonb({"org_nm": cur, "is_active": True}), Jsonb({"successor": std, "is_active": False, "moved": moved}),
                       f"기관 표기 통합 ({g}): {why}", WHO))
            print(f"  {g} '{cur}' → '{std}' · {', '.join(moved) or '가리키는 행 없음'}")
            n["기관 통합"] += 1
        # 2) 상위 기관
        for a, b, why, _ in parent:
            x, p = org(a), org(b)
            if not x or not p:
                print(f"  ! 상위 기관 '{a}' → '{b}': 기관을 찾지 못함 (건너뜀)"); continue
            old = q("SELECT parent_org_id FROM cmm.organization WHERE org_id = %s", (x,))[0]["parent_org_id"]
            if old == p:
                n["상위 기관 이미 있음"] += 1; continue
            c.execute("UPDATE cmm.organization SET parent_org_id = %s, updated_at = now(), updated_by = %s WHERE org_id = %s", (p, WHO, x))
            c.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_val, after_val, reason_txt, changed_by)
                         VALUES ('cmm.organization', %s, 'parent_org_id', '수정', %s, %s, %s, %s)""",
                      (x, Jsonb({"parent_org_id": old}), Jsonb({"parent": b}), why, WHO))
            n["상위 기관 기록"] += 1
        # 3) 별칭
        for a, name, typ, why, _ in alias:
            x = org(a)
            if not x:
                print(f"  ! 별칭 '{name}': 기관 '{a}'을 찾지 못함 (건너뜀)"); continue
            have = q("SELECT org_id FROM cmm.org_name WHERE name_nm = %s", (name,))
            if have:
                n["별칭 이미 있음" if have[0]["org_id"] == x else "별칭 다른 기관이 사용 중 (건너뜀)"] += 1
                if have[0]["org_id"] != x:
                    print(f"  ! 별칭 '{name}' 은 이미 다른 기관 이름 (건너뜀)")
                continue
            r = c.execute("INSERT INTO cmm.org_name (org_id, name_nm, name_type_cd, is_search) VALUES (%s,%s,%s,TRUE) RETURNING org_name_id",
                          (x, name, typ)).fetchone()
            c.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, action_cd, after_val, reason_txt, changed_by)
                         VALUES ('cmm.org_name', %s, '등록', %s, %s, %s)""", (r["org_name_id"], Jsonb({"org": a, "name": name, "type": typ}), why, WHO))
            n["별칭 추가"] += 1
        if not apply:
            c.rollback()
            print("■ 미리보기 (DB 변경 없음 — 반영하려면 --apply)")
        else:
            c.commit()
            print("■ 반영 완료 → 검색 문서 다시 만들기 + 인수 시험")
            c.execute("CALL srch.refresh_search_safe(NULL::bigint[], %s, %s, %s)", ("기관 표준명 · 별칭 사전 반영", WHO, False))
            c.commit()
            r = q("SELECT status_cd, pass_cnt, fail_cnt, fail_txt FROM srch.refresh_run ORDER BY refresh_id DESC LIMIT 1")
            if r:
                print(f"  검색 갱신: {r[0]['status_cd']} · 시험 통과 {r[0]['pass_cnt']} · 실패 {r[0]['fail_cnt']}" + (f"\n  {r[0]['fail_txt']}" if r[0]["fail_txt"] else ""))
        for k, v in n.items():
            print(f"  {k}: {v:,}")


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)

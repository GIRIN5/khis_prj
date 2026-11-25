"""삼성 컨소시엄(의데중) 신청 링크 → K-CURE 포털 '임상 데이터 신청' (11/24 결정)

근거: 삼성 컨소시엄 포털(pdp.smcdata.net)의 '컨소시엄 데이터 신청' 메뉴가 K-CURE 포털로 연결되고,
      K-CURE 삼성 컨소시엄 화면(con3)도 신청은 포털 공통 '데이터 신청' 메뉴로 안내.
      pdp.smcdata.net 은 안내 · 공개 샘플 사이트 (삼성서울병원 특화데이터는 원내 연구자 IRB 사전협의 필요)

실행:  .\\.venv\\Scripts\\python -m batch.oneoff.samsung_apply_url           (미리 보기만)
       .\\.venv\\Scripts\\python -m batch.oneoff.samsung_apply_url --apply   (반영 — 바꾸기 전 주소는 data/undo/samsung_apply_url_261124.json)
       .\\.venv\\Scripts\\python -m batch.oneoff.samsung_apply_url --undo    (원래 주소로)
"""
import json
import sys
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from backend.services import metadata as M
from backend.core import config

KC_CLC = "https://k-cure.mohw.go.kr/portal/dac/clc/inf/viewClcInfSummary.do"
LOG = config.ROOT / "data" / "undo" / "samsung_apply_url_261124.json"
TARGET = """SELECT o.offering_id, o.offering_cd, o.access_url, s.org_nm, s.title
            FROM meta.offering o JOIN srch.search_doc s USING (offering_id)
            WHERE s.channel_cd = '의데중' AND s.org_nm LIKE '%삼성%' ORDER BY s.org_nm, o.offering_cd"""


def main():
    apply, undo = "--apply" in sys.argv, "--undo" in sys.argv
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        if undo:
            if not LOG.exists():
                print("되돌릴 기록이 없습니다:", LOG); return
            rows = json.loads(LOG.read_text(encoding="utf-8"))
            for x in rows:
                c.execute("UPDATE meta.offering SET access_url=%s WHERE offering_id=%s AND access_url=%s",
                          (x["access_url"], x["offering_id"], KC_CLC))
            M.refresh_search(c, None, "삼성 신청 링크 되돌림", "관리자"); c.commit()
            print(f"되돌림 {len(rows)}건"); return
        rows = c.execute(TARGET).fetchall()
        for x in rows:
            print(f"  {x['offering_cd']:<10} {x['org_nm'][:12]:<12} {x['title'][:24]:<24} {x['access_url'] or '(없음)'} → {KC_CLC}")
        if not apply:
            print(f"\n{len(rows)}건 미리 보기입니다. 반영하려면 --apply"); return
        LOG.parent.mkdir(parents=True, exist_ok=True)
        LOG.write_text(json.dumps(rows, ensure_ascii=False, default=str, indent=1), encoding="utf-8")
        c.execute("UPDATE meta.offering SET access_url=%s WHERE offering_id = ANY(%s)", (KC_CLC, [x["offering_id"] for x in rows]))
        r = M.refresh_search(c, None, "삼성 신청 링크 K-CURE", "관리자"); c.commit()
        print(f"반영 {len(rows)}건 · 검색 문서 {r['status_cd']} · 기록 {LOG}")


if __name__ == "__main__":
    main()

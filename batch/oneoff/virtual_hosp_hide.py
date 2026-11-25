"""가상병원(Agent 시연) 데이터 정리 (11/24) — 지우지 않고 '숨김'으로. 되돌리기 가능

실행:  .\\.venv\\Scripts\\python -m batch.oneoff.virtual_hosp_hide           (미리 보기만 — DB 안 바뀜)
       .\\.venv\\Scripts\\python -m batch.oneoff.virtual_hosp_hide --apply   (숨김 반영 + 검색 문서 다시 만들기)
       .\\.venv\\Scripts\\python -m batch.oneoff.virtual_hosp_hide --undo    (숨기기 전 상태로)

대상 (둘 중 하나라도 맞으면)
  - 제공 기관 이름에 '(가상)'이 들어간 데이터셋
  - 제공 코드(offering_cd)가 'AGENT-' 로 시작
하는 일
  - meta.offering.status_cd → '종료'   (검색 문서는 '게시'만 만듦 → 화면·API에서 빠짐. A4 건수대조 '원본 = 게시 + 보류'에도 안 잡힘)
  - meta.dataset.lifecycle_cd → '비공개' (상세 API가 '운영'만 보여 줌)
  - cmm.agent.status_cd → '중지'        ('(가상)' 기관의 Agent)
  - 바꾸기 전 값은 data/undo/virtual_hosp_hide_261124.json 에 남김 (--undo 용)
하지 않는 일
  - 행 삭제, 가상병원 DB(hdp_hosp_*) 삭제 — 지우는 것은 따로 확인을 받은 뒤
"""
import json
import sys
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from backend.services import metadata as M
from backend.core import config

LOG = config.ROOT / "data" / "undo" / "virtual_hosp_hide_261124.json"

TARGET = """SELECT o.offering_id, o.offering_cd, o.status_cd off_status, d.dataset_id, d.dataset_cd, d.lifecycle_cd,
                   coalesce(s.title, '') title, coalesce(g.org_nm, '') org
            FROM meta.offering o JOIN meta.dataset d USING (dataset_id)
            LEFT JOIN meta.dataset_version v ON v.dataset_version_id = d.current_version_id
            LEFT JOIN cmm.organization g ON g.org_id = v.provider_org_id
            LEFT JOIN srch.search_doc s ON s.offering_id = o.offering_id
            WHERE o.offering_cd LIKE 'AGENT-%%' OR g.org_nm LIKE '%%(가상)%%'
            ORDER BY o.offering_cd"""
AGENTS = """SELECT a.agent_id, a.agent_cd, a.status_cd, g.org_nm org FROM cmm.agent a JOIN cmm.organization g USING (org_id)
            WHERE g.org_nm LIKE '%%(가상)%%' ORDER BY a.agent_cd"""


def counts(c):
    return c.execute("""SELECT (SELECT count(*) FROM meta.offering WHERE status_cd='게시') 게시,
                               (SELECT count(*) FROM meta.offering WHERE status_cd='보류') 보류,
                               (SELECT count(*) FROM srch.search_doc) 검색문서""").fetchone()


def refresh(c):
    r = M.refresh_search(c, None, "가상병원 숨김", "관리자")
    print(f"검색 문서 다시 만들기: {r['status_cd']} (통과 {r.get('pass_cnt')} · 실패 {r.get('fail_cnt')})")
    if r["status_cd"] != "반영":
        print("  ※ 검색 시험 보류 — 바뀐 내용이 검색에 반영되지 않았습니다. 결과를 그대로 알려 주세요.")


def main():
    apply, undo = "--apply" in sys.argv, "--undo" in sys.argv
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        if undo:
            if not LOG.exists():
                print("되돌릴 기록이 없습니다:", LOG); return
            log = json.loads(LOG.read_text(encoding="utf-8"))
            for x in log["offerings"]:
                c.execute("UPDATE meta.offering SET status_cd=%s WHERE offering_id=%s", (x["off_status"], x["offering_id"]))
                c.execute("UPDATE meta.dataset SET lifecycle_cd=%s WHERE dataset_id=%s", (x["lifecycle_cd"], x["dataset_id"]))
            for x in log["agents"]:
                c.execute("UPDATE cmm.agent SET status_cd=%s WHERE agent_id=%s", (x["status_cd"], x["agent_id"]))
            refresh(c); c.commit()
            print(f"되돌림: 제공 {len(log['offerings'])}건 · Agent {len(log['agents'])}건 →", dict(counts(c))); return

        offs, ags = c.execute(TARGET).fetchall(), c.execute(AGENTS).fetchall()
        print("숨길 데이터셋")
        for x in offs:
            print(f"  {x['offering_cd']:<14} {x['org'][:24]:<24} {x['title'][:30]:<30} 제공:{x['off_status']} 데이터셋:{x['lifecycle_cd']}")
        print("멈출 Agent")
        for x in ags:
            print(f"  {x['agent_cd']:<8} {x['org'][:30]:<30} 상태:{x['status_cd']}")
        hosp = c.execute("SELECT datname FROM pg_database WHERE datname LIKE 'hdp_hosp%%' ORDER BY 1").fetchall()
        print("가상병원 DB (이번에는 건드리지 않음):", ", ".join(r["datname"] for r in hosp) or "없음")
        print("지금 건수:", dict(counts(c)))
        if not apply:
            print("\n미리 보기입니다. 반영하려면 --apply"); return
        if not offs and not ags:
            print("대상이 없습니다."); return
        LOG.parent.mkdir(parents=True, exist_ok=True)
        LOG.write_text(json.dumps({"offerings": offs, "agents": ags}, ensure_ascii=False, default=str, indent=1), encoding="utf-8")
        ids = [x["offering_id"] for x in offs]
        c.execute("UPDATE meta.offering SET status_cd='종료' WHERE offering_id = ANY(%s)", (ids,))
        c.execute("UPDATE meta.dataset SET lifecycle_cd='비공개' WHERE dataset_id = ANY(%s)", ([x["dataset_id"] for x in offs],))
        c.execute("UPDATE cmm.agent SET status_cd='중지' WHERE agent_id = ANY(%s)", ([x["agent_id"] for x in ags],))
        refresh(c); c.commit()
        print("반영 후 건수:", dict(counts(c)), "\n기록:", LOG)


if __name__ == "__main__":
    main()

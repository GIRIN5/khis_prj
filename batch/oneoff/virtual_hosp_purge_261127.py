"""가상병원(Agent 시연) 3곳 완전 삭제 (11/27) — 1차 개방(서버 이전) 전에 '진짜가 아닌' 기관·데이터를 DB 에서 없앰

실행:  .\\.venv\\Scripts\\python -m batch.oneoff.virtual_hosp_purge_261127                (미리 보기 — DB 안 바뀜)
       .\\.venv\\Scripts\\python -m batch.oneoff.virtual_hosp_purge_261127 --apply        (포털 DB 에서 삭제)
       .\\.venv\\Scripts\\python -m batch.oneoff.virtual_hosp_purge_261127 --apply --drop-db   (+ 가상병원 DB hdp_hosp_* 3개 DROP)

※ 되돌릴 수 없음. 반영 전에 반드시  python -m batch.db_dump  로 포털 DB 덤프를 떠 둘 것
※ pmd · kci 는 외부 DB — 이 스크립트는 건드리지 않음 (hdp_hosp_ 로 시작하는 DB 만 DROP)

대상
  기관   : 이름에 '(가상)'이 들어간 기관 (부산대·경북대·전남대학교병원(가상)) + 그 이름 표 줄
  Agent  : 그 기관의 cmm.agent (PNU · KNU · CNU) + 연계 기록(cmm.event_log '연계')
  데이터셋: 제공 코드 'AGENT-' 로 시작하거나 위 기관이 제공한 데이터셋 — 제공·버전·메타데이터 값·항목 정의·품질·검색 문서·논문 연결·판정 대기열
  원천 문서: 위 기관의 Agent 스캔 문서(meta.source_doc)와 그 적재 배치(다른 곳에서 안 쓰는 것만)
  신청   : 위 데이터셋을 담은 신청 항목(aply.application_item) — 신청서 자체는 남김
  코호트 : 위 Agent 로 보낸 코호트 질의(aply.cohort_query · cohort_dispatch). 신청서·연구설계의 연결은 비움
남기는 것
  Agent 수신 API · 코호트 화면 등 기능 틀(진짜 병원 연결용 — docs/가상병원_제거_기록_261127.md), Agent 카탈로그(AGENT-BASELINE), 변경 이력(audit_log)
"""
import json
import sys
from datetime import datetime

import psycopg
from psycopg.rows import dict_row

from backend.core import config

LOG = config.ROOT / "data" / "undo" / "virtual_hosp_purge_261127_삭제기록.json"


def ids(c, sql, args=None):
    return [r["id"] for r in c.execute(sql, args).fetchall()]


def main():
    apply, drop_db = "--apply" in sys.argv, "--drop-db" in sys.argv
    n = {}
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        orgs = c.execute("SELECT org_id, org_nm FROM cmm.organization WHERE org_nm LIKE '%%(가상)%%' ORDER BY org_id").fetchall()
        oids = [o["org_id"] for o in orgs]
        agents = c.execute("SELECT agent_id, agent_cd FROM cmm.agent WHERE org_id = ANY(%s)", (oids,)).fetchall()
        aids, acds = [a["agent_id"] for a in agents], [a["agent_cd"] for a in agents]
        ds = ids(c, """SELECT DISTINCT d.dataset_id id FROM meta.dataset d
                       LEFT JOIN meta.offering o USING (dataset_id) LEFT JOIN meta.dataset_version v USING (dataset_id)
                       WHERE o.offering_cd LIKE 'AGENT-%%' OR d.dataset_cd LIKE 'AGENT-%%' OR v.provider_org_id = ANY(%s)""", (oids,))
        vers = ids(c, "SELECT dataset_version_id id FROM meta.dataset_version WHERE dataset_id = ANY(%s)", (ds,))
        offs = ids(c, "SELECT offering_id id FROM meta.offering WHERE dataset_id = ANY(%s)", (ds,))
        tbls = ids(c, "SELECT table_id id FROM meta.data_table WHERE dataset_version_id = ANY(%s) OR offering_id = ANY(%s)", (vers, offs))
        docs = ids(c, "SELECT source_doc_id id FROM meta.source_doc WHERE org_id = ANY(%s)", (oids,))          # Agent 스캔 원천 문서
        batches = ids(c, "SELECT DISTINCT batch_id id FROM meta.source_doc WHERE source_doc_id = ANY(%s) AND batch_id IS NOT NULL", (docs,))
        cqs = ids(c, "SELECT DISTINCT cohort_query_id id FROM aply.cohort_dispatch WHERE agent_id = ANY(%s)", (aids,))
        apps = c.execute("""SELECT DISTINCT a.application_id, a.title FROM aply.application a JOIN aply.application_item i USING (application_id)
                            WHERE i.dataset_version_id = ANY(%s) OR i.offering_id = ANY(%s)""", (vers, offs)).fetchall()
        other = c.execute("""SELECT d.dataset_id, d.dataset_cd FROM meta.dataset d WHERE d.parent_dataset_id = ANY(%s) AND NOT d.dataset_id = ANY(%s)""",
                          (ds, ds)).fetchall()
        print("■ 대상")
        for o in orgs:
            print(f"  기관 #{o['org_id']} {o['org_nm']}")
        print(f"  Agent {len(agents)} ({', '.join(acds) or '-'}) · 데이터셋 {len(ds)} · 제공 {len(offs)} · 버전 {len(vers)} · 항목 테이블 {len(tbls)} · 코호트 질의 {len(cqs)}"
              f" · 원천 문서 {len(docs)} · 적재 배치 {len(batches)}")
        refs = []
        for t, col in (("meta.guide", "org_id"), ("cmm.code_set", "owner_org_id"), ("meta.catalog", "publisher_org_id"),
                       ("meta.profile", "owner_org_id"), ("rsch.document_author", "org_id")):
            k = c.execute(f"SELECT count(*) n FROM {t} WHERE {col} = ANY(%s)", (oids,)).fetchone()["n"]
            if k:
                refs.append(f"{t}.{col} {k}행")
        if refs:
            print("  ※ 위 기관을 가리키는 다른 행이 있어 그대로는 지울 수 없음: " + ", ".join(refs) + " — 알려 주세요 (반영 안 함)")
            return
        if apps:
            print(f"  ※ 이 데이터셋을 담은 신청서 {len(apps)}건 — 신청서는 남기고 담긴 항목만 지움: " +
                  ", ".join(f"#{a['application_id']} {a['title'] or ''}"[:40] for a in apps))
        if other:
            print(f"  ※ 이 데이터셋을 상위로 둔 다른 데이터셋 {len(other)}건 — 상위 연결만 비움")
        hosp = []
        with psycopg.connect(config.dsn("postgres"), autocommit=True, row_factory=dict_row) as pc:
            hosp = [r["datname"] for r in pc.execute("SELECT datname FROM pg_database WHERE datname LIKE 'hdp\\_hosp\\_%%' ORDER BY 1")]
        print(f"  가상병원 DB: {', '.join(hosp) or '없음'}" + ("  → --drop-db 로 DROP" if hosp and not drop_db else ""))
        if not apply:
            print("\n미리 보기입니다. 반영 전에 python -m batch.db_dump 로 덤프를 떠 두고, --apply (DB 3개까지 지우려면 --apply --drop-db)"); return

        steps = [
            ("aply.application_item", "DELETE FROM aply.application_item WHERE dataset_version_id = ANY(%s) OR offering_id = ANY(%s)", (vers, offs)),
            ("aply.application.cohort_query_id (비움)", "UPDATE aply.application SET cohort_query_id = NULL WHERE cohort_query_id = ANY(%s)", (cqs,)),
            ("aply.research_design.size_check_json (비움)",
             "UPDATE aply.research_design SET size_check_json = NULL WHERE size_check_json IS NOT NULL AND EXISTS "
             "(SELECT 1 FROM jsonb_each_text(size_check_json->'query_ids') q WHERE q.value::bigint = ANY(%s))", (cqs,)),
            ("aply.cohort_query (+dispatch)", "DELETE FROM aply.cohort_query WHERE cohort_query_id = ANY(%s)", (cqs,)),
            ("srch.search_doc", "DELETE FROM srch.search_doc WHERE dataset_id = ANY(%s) OR offering_id = ANY(%s)", (ds, offs)),
            ("rsch.dataset_document", "DELETE FROM rsch.dataset_document WHERE dataset_id = ANY(%s) OR offering_id = ANY(%s)", (ds, offs)),
            ("rsch.search_query (데이터셋 목록에서 뺌)",
             "UPDATE rsch.search_query SET dataset_ids = (SELECT coalesce(array_agg(x), '{}') FROM unnest(dataset_ids) x WHERE NOT x = ANY(%s)) "
             "WHERE dataset_ids && %s::bigint[]", (ds, ds)),
            ("meta.dataset_match", "DELETE FROM meta.dataset_match WHERE offering_id = ANY(%s) OR target_dataset_id = ANY(%s)", (offs, ds)),
            ("meta.feedback", "DELETE FROM meta.feedback WHERE offering_id = ANY(%s)", (offs,)),
            ("meta.quality_result", "DELETE FROM meta.quality_result WHERE dataset_version_id = ANY(%s) OR table_id = ANY(%s)", (vers, tbls)),
            ("meta.metadata_value", "DELETE FROM meta.metadata_value WHERE dataset_version_id = ANY(%s) OR offering_id = ANY(%s) OR org_id = ANY(%s)", (vers, offs, oids)),
            ("meta.data_table (+data_element)", "DELETE FROM meta.data_table WHERE table_id = ANY(%s)", (tbls,)),
            ("meta.metadata_value.evidence_doc_id (비움)", "UPDATE meta.metadata_value SET evidence_doc_id = NULL WHERE evidence_doc_id = ANY(%s)", (docs,)),
            ("meta.data_table.source_doc_id (비움)", "UPDATE meta.data_table SET source_doc_id = NULL WHERE source_doc_id = ANY(%s)", (docs,)),
            ("meta.source_doc (Agent 스캔)", "DELETE FROM meta.source_doc WHERE source_doc_id = ANY(%s)", (docs,)),
            ("meta.dataset.parent_dataset_id (비움)", "UPDATE meta.dataset SET parent_dataset_id = NULL WHERE parent_dataset_id = ANY(%s) AND NOT dataset_id = ANY(%s)", (ds, ds)),
            ("meta.dataset.current_version_id (비움)", "UPDATE meta.dataset SET current_version_id = NULL WHERE dataset_id = ANY(%s)", (ds,)),
            ("meta.dataset_version", "DELETE FROM meta.dataset_version WHERE dataset_id = ANY(%s)", (ds,)),
            ("meta.offering", "DELETE FROM meta.offering WHERE dataset_id = ANY(%s)", (ds,)),
            ("meta.dataset", "DELETE FROM meta.dataset WHERE dataset_id = ANY(%s)", (ds,)),
            ("meta.load_batch (Agent 스캔, 다른 곳에서 안 쓰는 것만)",
             "DELETE FROM meta.load_batch b WHERE b.batch_id = ANY(%s) AND NOT EXISTS (SELECT 1 FROM meta.source_doc d WHERE d.batch_id = b.batch_id) "
             "AND NOT EXISTS (SELECT 1 FROM meta.dataset_version v WHERE v.batch_id = b.batch_id)", (batches,)),
            ("cmm.event_log (연계)", "DELETE FROM cmm.event_log WHERE event_type_cd = '연계' AND target_txt = ANY(%s)", (acds,)),
            ("cmm.agent", "DELETE FROM cmm.agent WHERE agent_id = ANY(%s)", (aids,)),
            ("cmm.org_name", "DELETE FROM cmm.org_name WHERE org_id = ANY(%s)", (oids,)),
            ("cmm.organization", "DELETE FROM cmm.organization WHERE org_id = ANY(%s)", (oids,)),
        ]
        try:
            for name, sql, args in steps:
                n[name] = c.execute(sql, args).rowcount
            c.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_json, after_json, reason_txt, changed_by)
                         VALUES ('cmm.organization', 0, NULL, '삭제', %s, NULL, %s, %s)""",
                      (json.dumps({"orgs": orgs, "agents": acds, "datasets": ds}, ensure_ascii=False, default=str),
                       "가상병원(Agent 시연) 완전 삭제 — 1차 개방 전 정리", "가상병원 정리 261127"))
            c.commit()
        except psycopg.Error as e:
            c.rollback()
            print(f"! 오류 — 전체 되돌림 (DB 그대로): {e}"); return
        LOG.parent.mkdir(parents=True, exist_ok=True)
        LOG.write_text(json.dumps({"at": datetime.now().isoformat(), "orgs": orgs, "agents": agents, "datasets": ds, "versions": vers,
                                   "offerings": offs, "cohort_queries": cqs, "rows": n}, ensure_ascii=False, default=str, indent=1), encoding="utf-8")
        print("■ 포털 DB 삭제 완료")
        for k, v in n.items():
            if v:
                print(f"  {k}: {v:,}")
        print(f"  기록: {LOG}")
    if drop_db and hosp:
        with psycopg.connect(config.dsn("postgres"), autocommit=True) as pc:
            for d in hosp:
                if not d.startswith("hdp_hosp_"):
                    continue
                pc.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()", (d,))
                pc.execute(f'DROP DATABASE "{d}"')
                print(f"  DROP DATABASE {d}")
    print("다음: 관리자 › 처리할 일 › '검색 색인 갱신' (또는 python -m batch.nightly 의 검색 갱신)")


if __name__ == "__main__":
    main()

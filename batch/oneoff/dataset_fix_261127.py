"""데이터셋 원천 대조 반영 (11/27) — 의정원에 묻기 전에 우리 자료로 확인한 2가지

실행:  .\\.venv\\Scripts\\python -m batch.oneoff.dataset_fix_261127           (미리 보기만 — DB 안 바뀜)
       .\\.venv\\Scripts\\python -m batch.oneoff.dataset_fix_261127 --apply   (반영 + 검색 문서 다시 만들기)
       .\\.venv\\Scripts\\python -m batch.oneoff.dataset_fix_261127 --undo    (반영 전 값으로)

1. 세브란스 6-4 제목 정정
   - 의정원 355 리스트 6-4 데이터명이 'K-CURE 신장암 임상라이브러리'로 잘못 적혀 있음 (6-7 과 같은 이름)
   - 근거: 「의료데이터 중심병원 데이터 서비스(카탈로그) 소개_세브란스병원 컨소시엄」 목록표 6-4 = K-CURE(간암),
           355 리스트 같은 행의 소개 '…변환한 데이터셋(간암)' · 키워드 '임상라이브러리 간암'
   - 6-4 → K-CURE 간암(k-74) 연결은 맞음. 6-4 에서 들어온 제목 값만 'K-CURE 간암 임상라이브러리'로 고치고 원문은 raw_value 에 남김
2. Baseline DB 같은데이터 후보 3건 → 기각
   - 2-01↔k-46 (부산대) · 2-17↔k-93 (화순전남대) · 7-19↔k-88 (한림)
   - 의데중 Baseline = 병원 전체 환자 CDM (11개 테이블 · 115~124개 컬럼 · 49만~111만 명 · ~2024/2026)
     K-CURE Baseline = 암 환자 기본 데이터 (18개 기관 공통 10개 테이블 · 85개 컬럼 · 2.7만~9.3만 명 · ~2021/2022)
     대상 환자 · 기간 · 구조가 달라 같은 데이터가 아님 → 각각 따로 둠 (데이터셋 수 328 그대로)
하지 않는 일: 행 삭제, 다른 데이터셋 연결 변경
"""
import json
import sys

import psycopg
from psycopg.rows import dict_row

from backend.core import config
from backend.services import metadata as M

LOG = config.ROOT / "data" / "undo" / "dataset_fix_261127.json"
WHO = "원천 대조 261127"
OLD, NEW = "K-CURE 신장암 임상라이브러리", "K-CURE 간암 임상라이브러리"
DOC = "의료데이터 중심병원 데이터 서비스(카탈로그) 소개_세브란스병원 컨소시엄.pdf"
PAIRS = [("2-01", "k-46"), ("2-17", "k-93"), ("7-19", "k-88")]
WHY = ("원천 대조(2026-11-27): 의데중 Baseline 은 병원 전체 환자 CDM(11개 테이블), K-CURE Baseline 은 암 환자 기본 데이터"
       "(10개 테이블·85개 컬럼) — 대상 환자·기간·구조가 달라 같은 데이터 아님")


def targets(c):
    vals = c.execute("""SELECT mv.value_id, mv.value_txt, mv.raw_value, mv.origin_cd, mv.review_cd, mv.note_txt, mv.evidence_loc_txt,
                               v.dataset_id, o.offering_cd
                        FROM meta.metadata_value mv JOIN meta.offering o USING (offering_id)
                        JOIN meta.dataset_version v USING (dataset_version_id)
                        WHERE o.offering_cd = '6-4' AND mv.value_txt = %s""", (OLD,)).fetchall()
    ms = []
    for off, ds in PAIRS:
        ms += c.execute("""SELECT m.match_id, m.status_cd, m.basis_txt, m.decided_by, m.decided_at, o.offering_cd, d.dataset_cd
                           FROM meta.dataset_match m JOIN meta.offering o USING (offering_id)
                           JOIN meta.dataset d ON d.dataset_id = m.target_dataset_id
                           WHERE o.offering_cd = %s AND d.dataset_cd = %s AND m.match_type_cd = '같은데이터' AND m.status_cd = '후보'""", (off, ds)).fetchall()
    return vals, ms


def refresh(c, ids):
    r = M.refresh_search(c, ids or None, "원천 대조 261127", "관리자")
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
            for x in log["values"]:
                c.execute("""UPDATE meta.metadata_value SET value_txt=%s, raw_value=%s, origin_cd=%s, review_cd=%s, note_txt=%s, evidence_loc_txt=%s
                             WHERE value_id=%s""", (x["value_txt"], x["raw_value"], x["origin_cd"], x["review_cd"], x["note_txt"],
                                                     x["evidence_loc_txt"], x["value_id"]))
            for x in log["matches"]:
                c.execute("UPDATE meta.dataset_match SET status_cd=%s, basis_txt=%s, decided_by=%s, decided_at=%s WHERE match_id=%s",
                          (x["status_cd"], x["basis_txt"], x["decided_by"], x["decided_at"], x["match_id"]))
            refresh(c, sorted({x["dataset_id"] for x in log["values"]})); c.commit()
            print(f"되돌림: 값 {len(log['values'])}건 · 판정 {len(log['matches'])}건"); return

        vals, ms = targets(c)
        print("1. 제목 정정 (6-4)")
        for x in vals:
            print(f"  value_id {x['value_id']} · 데이터셋 {x['dataset_id']} : '{x['value_txt']}' → '{NEW}'")
        if not vals:
            print("  대상 없음 (이미 고쳤거나 값이 다름)")
        print("2. Baseline 같은데이터 후보 → 기각")
        for x in ms:
            print(f"  판정 {x['match_id']} · {x['offering_cd']} ↔ {x['dataset_cd']} : {x['status_cd']} → 기각")
        if len(ms) != len(PAIRS):
            print(f"  ※ 후보를 {len(ms)}건만 찾음 (예상 {len(PAIRS)}건)")
        if not apply:
            print("\n미리 보기입니다. 반영하려면 --apply"); return
        if not vals and not ms:
            print("대상이 없습니다."); return
        LOG.parent.mkdir(parents=True, exist_ok=True)
        LOG.write_text(json.dumps({"values": vals, "matches": ms}, ensure_ascii=False, default=str, indent=1), encoding="utf-8")
        for x in vals:
            c.execute("""UPDATE meta.metadata_value SET value_txt=%s, raw_value=coalesce(raw_value, %s), origin_cd='가공', review_cd='수정',
                                note_txt=%s, evidence_loc_txt=%s WHERE value_id=%s""",
                      (NEW, OLD, "의정원 리스트 데이터명 오기 정정 (6-4 = 간암)", f"{DOC} 목록표 6-4", x["value_id"]))
            c.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_json, after_json, reason_txt, changed_by)
                         VALUES ('meta.metadata_value', %s, 'value_txt', '수정', to_jsonb(%s::text), to_jsonb(%s::text), %s, %s)""",
                      (x["value_id"], OLD, NEW, f"6-4 데이터명 오기 — 근거: {DOC} 6-4 K-CURE(간암)", WHO))
        for x in ms:
            c.execute("UPDATE meta.dataset_match SET status_cd='기각', basis_txt=%s, decided_by=%s, decided_at=now() WHERE match_id=%s",
                      (WHY, WHO, x["match_id"]))
            c.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_json, after_json, reason_txt, changed_by)
                         VALUES ('meta.dataset_match', %s, 'status_cd', '상태변경', to_jsonb(%s::text), to_jsonb('기각'::text), %s, %s)""",
                      (x["match_id"], x["status_cd"], WHY, WHO))
        refresh(c, sorted({x["dataset_id"] for x in vals})); c.commit()
        print("반영 완료 · 기록:", LOG)


if __name__ == "__main__":
    main()

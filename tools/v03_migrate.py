"""v0.3 전환 2단계 — 옛 스키마를 옆으로 옮기고(이름 변경) v0.3 을 만들어 데이터를 옮김

실행 (hdp-proto 폴더에서, 포털 · Agent 를 끈 상태로):
  .\\.venv\\Scripts\\python -m tools.v03_migrate              전환 (옛 스키마는 v02_* 이름으로 남겨 둠 — 되돌리기 가능)
  .\\.venv\\Scripts\\python -m tools.v03_migrate --check      지금 상태만 보기 (변경 없음)
  .\\.venv\\Scripts\\python -m tools.v03_migrate --rollback   되돌리기: v0.3 을 지우고 v02_* 를 원래 이름으로
  .\\.venv\\Scripts\\python -m tools.v03_migrate --drop-old   확인이 끝난 뒤 옛 스키마(v02_*) 삭제 (= ALL DROP 마무리)

원칙
  - pmd(PubMed 대량) · kci(KCI) 스키마는 건드리지 않음 — 전후 건수를 찍어 그대로인지 확인
  - 데이터베이스를 통째로 지우지 않음 (DROP DATABASE 안 씀). 옛 스키마는 이름만 바꿔 두었다가 --drop-old 로 지움
  - 전환은 한 트랜잭션 — 중간에 오류가 나면 아무것도 바뀌지 않음
  - 전환 뒤 data/backup_20261118/inventory_v02.json 과 건수를 대조해 보여 줌
"""
import json
import sys
import time

import psycopg

from common import config

SETUP = config.ROOT / "setup"
OLD = ["cmm", "meta", "srch", "rsch", "hdp"]          # v0.2 + 옛 포털 스키마
NEW = ["cmm", "meta", "srch", "rsch", "aply", "ai"]  # v0.3
KEEP = ["pmd", "kci"]
INV = config.ROOT / "data" / "backup_20261118" / "inventory_v02.json"


def schemas(c):
    return {r[0] for r in c.execute("SELECT nspname FROM pg_namespace")}


def count_tables(c, s):
    rows = c.execute("""SELECT table_name FROM information_schema.tables WHERE table_schema=%s AND table_type='BASE TABLE' ORDER BY 1""", (s,)).fetchall()
    return {t: c.execute(f'SELECT count(*) FROM "{s}"."{t}"').fetchone()[0] for (t,) in rows}


def keep_counts(c):
    have = schemas(c)
    out = {}
    for s in KEEP:
        if s in have:
            # pmd 는 행이 많아 통계값(추정치)이 아니라 정확한 건수가 필요한 표만 셈
            out[s] = {t: n for t, n in count_tables(c, s).items()}
    return out


def state(c):
    have = schemas(c)
    if "v02_meta" in have and "meta" in have:
        return "전환됨 (옛 스키마 v02_* 보관 중)"
    if "v02_meta" not in have and "meta" in have and c.execute("SELECT to_regclass('aply.application') IS NOT NULL").fetchone()[0]:
        return "v0.3 (옛 스키마 삭제 완료)"
    if "meta" in have and "hdp" in have:
        return "v0.2 (전환 전)"
    return "알 수 없음"


def run_sql(c, path):
    c.execute(path.read_text(encoding="utf-8"))


def main():
    a = sys.argv[1:]
    with psycopg.connect(config.dsn(config.PORTAL_DB), autocommit=False) as c:
        st = state(c)
        print(f"[{time.strftime('%H:%M:%S')}] 포털 DB {config.PORTAL_DB} — 현재 상태: {st}")
        if "--check" in a:
            for s in sorted(schemas(c)):
                if s in OLD + NEW + KEEP or s.startswith("v02_"):
                    t = count_tables(c, s) if s not in ("pmd",) else {}
                    print(f"  {s:<9} 테이블 {len(t) if t else '-':>3} · 행 {sum(t.values()) if t else '-'}")
            print("  확장: " + ", ".join(f"{r[0]}({r[1]})" for r in c.execute(
                "SELECT extname, extnamespace::regnamespace::text FROM pg_extension WHERE extname <> 'plpgsql'")))
            return

        if "--rollback" in a:
            if not st.startswith("전환됨"):
                print("  ! 되돌릴 수 있는 상태가 아닙니다 (v02_* 스키마가 없음)")
                return
            for s in NEW:
                c.execute(f'DROP SCHEMA IF EXISTS "{s}" CASCADE')
            for s in OLD:
                c.execute(f'ALTER SCHEMA "v02_{s}" RENAME TO "{s}"')
            c.execute(f'ALTER DATABASE "{config.PORTAL_DB}" SET search_path TO "hdp", public')
            c.commit()
            print("  되돌리기 완료 — v0.2 상태로 돌아감")
            return

        if "--drop-old" in a:
            if not st.startswith("전환됨"):
                print("  ! 지울 옛 스키마가 없습니다")
                return
            before = keep_counts(c)
            for s in OLD:
                c.execute(f'DROP SCHEMA IF EXISTS "v02_{s}" CASCADE')
            c.commit()
            after = keep_counts(c)
            print("  옛 스키마(v02_*) 삭제 완료 — 되돌리기는 이제 백업(hdp_portal_v02.dump)으로만 가능")
            print(f"  보존 스키마 확인: {'그대로' if before == after else '!! 달라짐 — 바로 알려 주세요'} "
                  + ", ".join(f"{s} {sum(v.values()):,}행" for s, v in after.items()))
            return

        # ---------------- 전환
        if not st.startswith("v0.2"):
            print("  ! v0.2 상태가 아니라 전환하지 않습니다 (이미 전환했거나 상태 확인 필요 — --check)")
            return
        if not INV.exists():
            print("  ! 백업 현황 파일이 없습니다. 먼저 tools.v03_backup 을 실행하세요.")
            return
        before_keep = keep_counts(c)
        t0 = time.time()
        try:
            # 확장(pg_trgm·vector)이 옛 스키마 안에 있으면 이름 변경·삭제 때 함께 끌려가므로 public 으로 먼저 옮김
            for e in c.execute("SELECT extname, extnamespace::regnamespace::text sch FROM pg_extension "
                               "WHERE extname IN ('pg_trgm','vector') AND extnamespace::regnamespace::text <> 'public'").fetchall():
                c.execute(f'ALTER EXTENSION "{e[0]}" SET SCHEMA public')
                print(f"  0) 확장 {e[0]}: {e[1]} → public")
            for s in OLD:
                c.execute(f'ALTER SCHEMA "{s}" RENAME TO "v02_{s}"')
            print("  1) 옛 스키마 이름 변경: " + ", ".join(f"{s} → v02_{s}" for s in OLD))
            c.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
            run_sql(c, SETUP / "v03_ddl.sql")
            run_sql(c, SETUP / "v03_search.sql")
            run_sql(c, SETUP / "v03_search_full.sql")      # 검색 전체 흐름·시험 채점 (11/24)
            print("  2) v0.3 생성: 스키마 6개 · 테이블 " +
                  str(c.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema = ANY(%s) AND table_type='BASE TABLE'", (NEW,)).fetchone()[0]) + "개")
            run_sql(c, SETUP / "v03_migrate.sql")
            # v0.3 은 모든 테이블을 스키마 이름과 함께 쓰므로 기본 검색 경로는 public 만 (옛 hdp 기본값 해제)
            c.execute(f'ALTER DATABASE "{config.PORTAL_DB}" SET search_path TO public')
            print("  3) 데이터 이관 완료")
            c.commit()
        except Exception as e:  # noqa: BLE001
            c.rollback()
            print(f"  ! 오류로 전환 취소 — 아무것도 바뀌지 않았습니다: {e}")
            return

        inv = json.loads(INV.read_text(encoding="utf-8"))["portal"]
        print(f"\n■ 건수 대조 (전환 {time.time() - t0:.0f}초)")
        pairs = [("cmm.organization", "cmm.organization"), ("cmm.code_value", "cmm.code_value"), ("meta.dataset", "meta.dataset"),
                 ("meta.offering", "meta.offering"), ("meta.dataset_version", "meta.dataset_version"), ("meta.metadata_value", "meta.metadata_value"),
                 ("meta.value_evidence", "meta.metadata_value(근거 있는 값)"), ("meta.data_table", "meta.data_table"), ("meta.data_element", "meta.data_element"),
                 ("hdp.tb_dq_result", "meta.quality_result"), ("rsch.publication", "rsch.document(PubMed 의정원분)"),
                 ("rsch.dataset_publication", "rsch.dataset_document"), ("rsch.pub_query", "rsch.search_query"),
                 ("srch.search_doc", "srch.search_doc"), ("hdp.tb_ai_call_log", "ai.call_log"), ("hdp.tb_ai_model", "ai.model")]
        q = {"meta.metadata_value(근거 있는 값)": "SELECT count(*) FROM meta.metadata_value WHERE evidence_doc_id IS NOT NULL",
             "rsch.document(PubMed 의정원분)": "SELECT count(*) FROM rsch.document WHERE document_id <= (SELECT max(pub_id) FROM v02_rsch.publication)"}
        for o, nw in pairs:
            s, t = o.split(".")
            ov = inv.get(s, {}).get(t)
            nv = c.execute(q.get(nw) or f"SELECT count(*) FROM {nw}").fetchone()[0]
            mark = "같음" if ov == nv else f"차이 {nv - (ov or 0):+,}"
            print(f"  {o:<28} {ov if ov is not None else '-':>8} → {nw:<34} {nv:>8}  {mark}")
        print("  ※ 차이 설명: code_value +271 = 표준용어 49 · OMOP 개념 204 · 품질 규칙 · 문서 출처/유형 코드 추가(흡수)\n"
              "             dataset_document -4 = 같은 DOI 논문(PMID 2개) 1행으로 합침 · document(PubMed) -1 = 같은 이유")
        after_keep = keep_counts(c)
        print("\n■ 보존 스키마: " + ("그대로" if before_keep == after_keep else "!! 달라짐 — 바로 알려 주세요") + " — "
              + ", ".join(f"{s} {sum(v.values()):,}행" for s, v in after_keep.items()) + (" (kci 없음)" if "kci" not in after_keep else ""))
        print("\n다음: 논문 초기 적재 → .\\.venv\\Scripts\\python -m tools.v03_load_papers")


if __name__ == "__main__":
    main()

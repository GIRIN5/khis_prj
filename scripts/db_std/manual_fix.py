"""자동 변환(pyrw) 뒤에 손으로 고치는 곳 (12/7 DB 표준화) — 다시 돌려도 같은 결과가 나오게 스크립트로
사용: python manual_fix.py <repo>"""
import os, re, sys, shutil
R = sys.argv[1]


def rep(f, a, b, cnt=1):
    p = os.path.join(R, f)
    s = open(p, encoding='utf-8').read()
    n = s.count(a)
    if n != cnt:
        raise ValueError((f, n, a[:100]))
    open(p, 'w', encoding='utf-8').write(s.replace(a, b))


def rex(f, pat, b):
    p = os.path.join(R, f)
    s = open(p, encoding='utf-8').read()
    m = re.search(pat, s, re.S)
    if not m:
        raise ValueError((f, pat[:80]))
    open(p, 'w', encoding='utf-8').write(s[:m.start()] + b + s[m.end():])


def add_std_import(f):
    p = os.path.join(R, f)
    s = open(p, encoding='utf-8').read()
    line = 'from backend.core import dbstd as std   # 12/7 DB 표준화: 동적 SET 절의 컬럼 이름 · 값 형식'
    if line in s:
        return
    lines = s.split('\n')
    idx = max(i for i, l in enumerate(lines) if (l.startswith('import ') or l.startswith('from ')) and i < 60)
    lines.insert(idx + 1, line)
    open(p, 'w', encoding='utf-8').write('\n'.join(lines))


# 0) 이름 대응 모듈
shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dbstd_final.py'), os.path.join(R, 'backend/core/dbstd.py'))

# 1) 중첩 f-string 안쪽 조각
rep('backend/services/metadata.py', '{"AND pa.is_active" if active_only else ""}', '{"AND pa.use_yn = \'Y\'" if active_only else ""}')
rep('backend/services/orgs.py', "{'(confirmed_dt IS NOT NULL)' if ready(conn)[0] else 'FALSE'}", "{'(idnty_ymd IS NOT NULL)' if ready(conn)[0] else 'FALSE'}")
rep('backend/services/search.py', '{"WHERE embedding IS NULL" if only_missing else ""}', '{"WHERE embd_vctr IS NULL" if only_missing else ""}')

# 2) 함수 결과(예전 이름)와 테이블(표준 이름) 사이 USING → ON
rep('backend/services/metadata.py', 'FROM srch.eval_tests() e JOIN srch.srch_test_case c USING (test_case_cd)',
    'FROM srch.eval_tests() e JOIN srch.srch_test_case c ON c.test_case_cd = e.case_cd')
rep('prototype/backend/meta_routes.py', 'FROM srch.eval_tests() e JOIN srch.srch_test_case c USING (test_case_cd)',
    'FROM srch.eval_tests() e JOIN srch.srch_test_case c ON c.test_case_cd = e.case_cd')

# 3) 버전 복사: 표준 이름 그대로 복사 (별칭 없이)
f = 'backend/services/metadata.py'
rep(f, """table_schema='meta'
                    AND table_name='metadata_value' AND column_name NOT IN ('value_id','dataset_version_id','created_at','created_by')""",
    """table_schema='mtdt'
                    AND table_name='mtdt_vl' AND column_name NOT IN ('vl_sn','datst_ver_sn','reg_dt','rgtr_id')""")
rex(f, r'for r in conn\.execute\("SELECT vl_sn value_id, .*? FROM mtdt\.mtdt_vl WHERE datst_ver_sn=%s ORDER BY vl_sn", \(src,\)\)\.fetchall\(\):',
    'for r in conn.execute("SELECT * FROM mtdt.mtdt_vl WHERE datst_ver_sn=%s ORDER BY vl_sn", (src,)).fetchall():   # 표준 이름 그대로 복사')
rex(f, r'for t in conn\.execute\("SELECT datst_tbl_sn table_id, .*? FROM mtdt\.datst_tbl WHERE datst_ver_sn=%s", \(src,\)\)\.fetchall\(\):',
    'for t in conn.execute("SELECT * FROM mtdt.datst_tbl WHERE datst_ver_sn=%s", (src,)).fetchall():   # 표준 이름 그대로 복사')
rep(f, """table_schema='meta'
                    AND table_name='data_table' AND column_name NOT IN ('table_id','dataset_version_id')""",
    """table_schema='mtdt'
                    AND table_name='datst_tbl' AND column_name NOT IN ('datst_tbl_sn','datst_ver_sn')""")
rep(f, 'FROM mtdt.datst_artcl WHERE datst_tbl_sn=%s""", (nt, t["table_id"]))', 'FROM mtdt.datst_artcl WHERE datst_tbl_sn=%s""", (nt, t["datst_tbl_sn"]))')

# 4) 카탈로그(information_schema · pg_constraint · pg_attribute)에서 이름으로 찾는 곳
f = 'backend/services/orgs.py'
rep(f, """table_schema='cmm' AND table_name='organization'
                             AND column_name='official_src_cd'""", """table_schema='com' AND table_name='inst'
                             AND column_name='ofcl_src_cd'""")
rep(f, "conname='org_name_name_type_cd_check'", "conname='ck_inst_nm_list_nm_type_cd'")
rep(f, '''extra = " AND org_id <> %s" if f["t"] == "cmm.organization" else ""''', '''extra = " AND inst_sn <> %s" if f["t"] == "com.inst" else ""''')
rep('batch/org_dict_apply.py', "table_schema='cmm' AND table_name='organization' AND column_name='official_src_cd'",
    "table_schema='com' AND table_name='inst' AND column_name='ofcl_src_cd'")
rep('prototype/backend/kb.py', "attrelid = 'rsch.ltrt'::regclass AND attname = 'embedding'", "attrelid = 'rsch.ltrt'::regclass AND attname = 'embd_vctr'")

# 5) 사전(dict) 키로 만드는 SET · INSERT 절
f = 'prototype/backend/meta_routes.py'
rep(f, """conn.execute(f"UPDATE mtdt.datst SET {', '.join(f'{k}=%s' for k in sets)} WHERE datst_sn=%s", [*sets.values(), dataset_id])""",
    """conn.execute(f"UPDATE mtdt.datst SET {std.set_sql('meta.dataset', sets)} WHERE datst_sn=%s", [*sets.values(), dataset_id])""")
rep(f, """conn.execute(f"UPDATE mtdt.pvsn SET {', '.join(f'{k}=%s' for k in ocols)}, mdfcn_dt=now(), mdfr_id='관리자' WHERE pvsn_sn=%s",""",
    """conn.execute(f"UPDATE mtdt.pvsn SET {std.set_sql('meta.offering', ocols)}, mdfcn_dt=now(), mdfr_id='관리자' WHERE pvsn_sn=%s",""")
rep(f, """conn.execute(f"UPDATE srch.srch_test_case SET {', '.join(f'{k}=%s' for k in cols)} WHERE test_case_cd=%s", [*cols.values(), case_cd])""",
    """conn.execute(f"UPDATE srch.srch_test_case SET {std.set_sql('srch.test_case', cols)} WHERE test_case_cd=%s", [*cols.values(), case_cd])""")
rep(f, """conn.execute(f"UPDATE mtdt.atrb SET {', '.join(f'{k}=%s' for k in a_sets)} WHERE atrb_sn=%s", [*a_sets.values(), attribute_id])""",
    """conn.execute(f"UPDATE mtdt.atrb SET {std.set_sql('meta.attribute', a_sets)} WHERE atrb_sn=%s", [*a_sets.values(), attribute_id])""")
rep(f, """conn.execute(f"UPDATE mtdt.std_ver_atrb SET {', '.join(f'{k}=%s' for k in p_sets)} WHERE atrb_sn=%s AND std_ver_sn=%s",""",
    """conn.execute(f"UPDATE mtdt.std_ver_atrb SET {std.set_sql('meta.profile_attribute', p_sets)} WHERE atrb_sn=%s AND std_ver_sn=%s",""")
rep('prototype/backend/appl_store.py', """conn.execute(f"UPDATE aply.utztn_aply SET {', '.join(f'{k}=%s' for k in cols)}, mdfcn_dt=now() \"""",
    """conn.execute(f"UPDATE aply.utztn_aply SET {std.set_sql('aply.application', cols)}, mdfcn_dt=now() \"""")
rep('batch/load_excel.py', """c.execute(f"UPDATE mtdt.pvsn SET {', '.join(f'{k}=%s' for k in sets)}, mdfcn_dt=now(), mdfr_id=%s WHERE pvsn_sn=%s",""",
    """c.execute(f"UPDATE mtdt.pvsn SET {std.set_sql('meta.offering', sets)}, mdfcn_dt=now(), mdfr_id=%s WHERE pvsn_sn=%s",""", cnt=2)
f = 'batch/org_index.py'
rep(f, """{', '.join(COLS)}, frst_idnty_ymd, last_idnty_ymd)""", """{std.insert_sql('cmm.org_registry', COLS)[0]}, frst_idnty_ymd, last_idnty_ymd)""")
rep(f, """VALUES (%s,%s,{', '.join(['%s'] * len(COLS))},""", """VALUES (%s,%s,{std.insert_sql('cmm.org_registry', COLS)[1]},""")
rep(f, """UPDATE com.ofcl_inst_list SET {', '.join(f'{k}=%s' for k in COLS)}, last_idnty_ymd""",
    """UPDATE com.ofcl_inst_list SET {std.set_sql('cmm.org_registry', COLS)}, last_idnty_ymd""")
for f in ('prototype/backend/meta_routes.py', 'prototype/backend/appl_store.py', 'batch/load_excel.py', 'batch/org_index.py'):
    add_std_import(f)
print('manual fixes ok')

# 6) 스키마 목록 (도구)
rep('batch/db_col_stats.py', 'SCHEMAS = ("ai", "aply", "cmm", "meta", "rsch", "srch", "public")', 'SCHEMAS = ("ai", "aply", "com", "mtdt", "rsch", "srch", "public")   # 12/7 V0011: cmm→com, meta→mtdt')
rep('batch/db_migrate.py', 'SCHEMAS = ["cmm", "meta", "srch", "rsch", "aply", "ai"]', 'SCHEMAS = ["com", "mtdt", "srch", "rsch", "aply", "ai"]   # 12/7 V0011: cmm→com, meta→mtdt')
rep('backend/core/config.py', '"""포털 DB가 이미 DB 설계 v0.3(cmm·meta·srch·rsch·aply·ai)으로 전환됐는지.', '"""포털 DB가 이미 DB 설계 v0.3(com·mtdt·srch·rsch·aply·ai — 12/7 V0011 표준 이름)으로 전환됐는지.')
print('schema lists ok')

# 7) 예전 이름 기준 SQL 원본 파일 — 다시 실행하지 않게 머리말
note = ("-- ※ 2026-12-07 V0011(DB 표준화) 이후 이 파일은 예전 이름(cmm · meta · 예전 컬럼명) 기준이라 다시 실행하지 말 것.\n"
        "--   지금 함수 · 프로시저 정의는 db/migrations/V0011__DB표준화_공통표준.sql (7번) 과 DB 자체가 기준.\n")
for f in ('db/sql/v03_search.sql', 'db/sql/v03_search_full.sql'):
    p = os.path.join(R, f)
    s = open(p, encoding='utf-8').read()
    if not s.startswith('-- ※ 2026-12-07'):
        open(p, 'w', encoding='utf-8').write(note + s)
print('sql notes ok')

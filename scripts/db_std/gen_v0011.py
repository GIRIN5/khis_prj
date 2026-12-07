"""V0011 DB 표준화 마이그레이션 SQL 만들기 (12/7)
입력: map_v0011.json(대응표) · 시험 DB 'base'(사용자 PC 스키마 덤프를 복원한 것)의 카탈로그
출력: V0011__DB표준화_공통표준.sql
"""
import json, re, sys
import psycopg
from psycopg.rows import dict_row
import rw

M = rw.M
DSN = __import__('os').getenv('TEST_PG', 'host=/tmp port=5440 user=postgres') + ' dbname=' + (sys.argv[1] if len(sys.argv) > 1 else 'base')
OUT = sys.argv[2] if len(sys.argv) > 2 else 'V0011__DB표준화_공통표준.sql'
OURS = ('ai', 'aply', 'cmm', 'meta', 'rsch', 'srch')
c = psycopg.connect(DSN, row_factory=dict_row)
q = lambda sql, *a: c.execute(sql, a).fetchall()   # noqa: E731
L = []
w = L.append


def qi(s):
    return s


def lit(s):
    return "'" + (s or '').replace("'", "''") + "'"


def newt(key):
    s, t = rw.TABLE[key]
    return f'{s}.{t}'


TNEW = {k: v['name'] for k, v in M['tables'].items()}
COLS = M['columns']
KIND = {k: v['kind'] for k, v in M['tables'].items()}
TABLES = [k for k in M['tables'] if KIND[k] != 'VIEW' and not k.startswith('public.')]
VIEWS = [k for k in M['tables'] if KIND[k] == 'VIEW']

w("""-- V0011 DB 표준화 (2026-12-07): 행정안전부 공공데이터 공통표준 8차(단어 · 용어 · 도메인) 적용
--   근거: 「공공기관의 데이터베이스 표준화 지침」(행정안전부 고시), 제안요청서 DAR-001 · DAR-003
--   대응표: data/db/DB표준화_매핑표_261204.xlsx (스키마 2 · 테이블 53 · 컬럼 662)
--   하는 일 (한 트랜잭션 — 하나라도 실패하면 전부 되돌아감)
--     0) 사전 점검: 길이가 줄어드는 컬럼에 넘치는 값이 없는지, 연도 값이 4자리인지
--     1) 뷰 5개를 잠시 지움 (마지막에 새 이름으로 다시 만듦)
--     2) 스키마 이름: cmm → com, meta → mtdt
--     3) 테이블 · 컬럼 이름
--     4) 타입: 참거짓 → Y/N(여부C1), 날짜 → YYYYMMDD(연월일C8), 연도 → 글자 4자리(연도C4), 길이 · 정밀도 조정
--     5) 컬럼 삭제: mtdt.dtbk.bfr_ttl_list (자료집 옛 제목 — 값 없음 · 쓰는 곳 없음)
--     6) 제약 · 인덱스 · 시퀀스 이름: pk_ · fk_ · uk_ · ck_ · ix_ · ux_ · sq_ + 테이블(+컬럼)
--     7) 함수 · 프로시저 본문을 새 이름으로 다시 만듦 (함수 이름 · 결과 칸 이름은 그대로)
--     8) 뷰 다시 만들기 (v_ + 표준 약어)
--     9) 코멘트: 테이블 · 컬럼 한글명
--    10) 데이터 안의 이름: 속성 저장 위치(mtdt.atrb.strg_col_nm). 변경이력의 대상 · 항목 글은 기록 당시 이름표라 그대로
--   제외: kci · pmd(원천 항목명 그대로) · v02_*(V0012에서 백업 후 삭제) · public.schema_migration(도구)
""")

# ---------------------------------------------------------------- 0) 사전 점검
checks = []
for k, v in COLS.items():
    s, t, col = k.split('.')
    tk = f'{s}.{t}'
    if KIND[tk] == 'VIEW' or s == 'public' or k in rw.DROPPED:
        continue
    o, n = v['type'], v['newtype']
    m_new = re.match(r'(varchar|char)\((\d+)\)', n)
    if m_new and (o == 'text' or o.startswith('character')):
        newlen = int(m_new.group(2))
        m_old = re.search(r'\((\d+)\)', o)
        oldlen = int(m_old.group(1)) if m_old else None
        if oldlen is None or newlen < oldlen:
            checks.append(f"  IF EXISTS (SELECT 1 FROM {tk} WHERE char_length({col}) > {newlen}) THEN e := e || '{tk}.{col} > {newlen}자; '; END IF;")
    if rw._conv(v) == 'yr':
        checks.append(f"  IF EXISTS (SELECT 1 FROM {tk} WHERE {col} IS NOT NULL AND {col} NOT BETWEEN 1000 AND 9999) THEN e := e || '{tk}.{col} 4자리 아님; '; END IF;")
    if o == 'numeric' and n == 'bigint':
        checks.append(f"  IF EXISTS (SELECT 1 FROM {tk} WHERE {col} <> trunc({col})) THEN e := e || '{tk}.{col} 소수 있음; '; END IF;")
w("-- 0) 사전 점검 ------------------------------------------------------------")
w("DO $chk$\nDECLARE e text := '';\nBEGIN")
w("  IF to_regnamespace('cmm') IS NULL OR to_regclass('meta.dataset') IS NULL THEN RAISE EXCEPTION 'V0011: 예전 이름(cmm · meta)이 없음 — 이미 적용했거나 DB가 다름'; END IF;")
w("  IF to_regnamespace('com') IS NOT NULL OR to_regnamespace('mtdt') IS NOT NULL THEN RAISE EXCEPTION 'V0011: 새 스키마(com · mtdt)가 이미 있음'; END IF;")
L.extend(checks)
w("  IF e <> '' THEN RAISE EXCEPTION 'V0011 사전 점검 실패 (아무것도 바뀌지 않음): %', e; END IF;\nEND $chk$;\n")

# ---------------------------------------------------------------- 1) 뷰 지우기
views = q("""SELECT n.nspname s, v.relname t, pg_get_viewdef(v.oid, true) def, obj_description(v.oid,'pg_class') cmt
             FROM pg_class v JOIN pg_namespace n ON n.oid=v.relnamespace WHERE v.relkind='v' AND n.nspname = ANY(%s) ORDER BY 1,2""", list(OURS))
w("-- 1) 뷰 잠시 지움 (권한은 기억했다가 다시 줌) ------------------------------------")
vnew = {f"{v['s']}.{v['t']}": '.'.join(rw.TABLE[f"{v['s']}.{v['t']}"]) for v in views}
w("CREATE TEMP TABLE _v0011_grant ON COMMIT DROP AS SELECT table_schema || '.' || table_name obj, grantee, privilege_type\n"
  "  FROM information_schema.role_table_grants WHERE grantee <> current_user AND grantee <> 'PUBLIC' AND (table_schema || '.' || table_name) IN ("
  + ', '.join(lit(k) for k in vnew) + ");")
for v in views:
    w(f"DROP VIEW {v['s']}.{v['t']};")
w('')

# ---------------------------------------------------------------- 2) 스키마
w("-- 2) 스키마 ---------------------------------------------------------------")
for o, v in M['schemas'].items():
    if v['new'] != o:
        w(f"ALTER SCHEMA {o} RENAME TO {v['new']};")
w('')
SNEW = lambda s: M['schemas'][s]['new']   # noqa: E731

# ---------------------------------------------------------------- 3) 테이블 · 컬럼
w("-- 3) 테이블 · 컬럼 이름 -------------------------------------------------------")
for tk in TABLES:
    s, t = tk.split('.')
    ns, nt = rw.TABLE[tk]
    if nt != t:
        w(f"ALTER TABLE {ns}.{t} RENAME TO {nt};")
w('')
for tk in TABLES:
    s, t = tk.split('.')
    ns, nt = rw.TABLE[tk]
    for col in rw.ORDER[tk]:
        new = rw.TCOLS[tk][col]
        if new != col and f'{tk}.{col}' not in rw.DROPPED:
            w(f"ALTER TABLE {ns}.{nt} RENAME COLUMN {col} TO {new};")
w('')

# ---------------------------------------------------------------- 4) 타입
w("-- 4) 타입 (도메인) ------------------------------------------------------------")
defaults = {(r['s'], r['t'], r['c']): r['d'] for r in q("""SELECT table_schema s, table_name t, column_name c, column_default d FROM information_schema.columns
                                                           WHERE table_schema = ANY(%s) AND column_default IS NOT NULL""", list(OURS))}
ck_added = []
for tk in TABLES:
    s, t = tk.split('.')
    ns, nt = rw.TABLE[tk]
    for col in rw.ORDER[tk]:
        k = f'{tk}.{col}'
        if k in rw.DROPPED:
            continue
        v = COLS[k]
        if v['chg'] != '바뀜':
            continue
        new = v['new']; o = v['type']; n = v['newtype']; conv = rw._conv(v)
        d = defaults.get((s, t, col))
        if conv:
            if d:
                w(f"ALTER TABLE {ns}.{nt} ALTER COLUMN {new} DROP DEFAULT;")
            if conv == 'yn':
                w(f"ALTER TABLE {ns}.{nt} ALTER COLUMN {new} TYPE char(1) USING CASE WHEN {new} THEN 'Y' WHEN NOT {new} THEN 'N' END;")
                if d:
                    w(f"ALTER TABLE {ns}.{nt} ALTER COLUMN {new} SET DEFAULT '{'Y' if d == 'true' else 'N'}';")
                ck_added.append((ns, nt, new))
            elif conv == 'ymd':
                w(f"ALTER TABLE {ns}.{nt} ALTER COLUMN {new} TYPE char(8) USING to_char({new}, 'YYYYMMDD');")
                if d:
                    w(f"ALTER TABLE {ns}.{nt} ALTER COLUMN {new} SET DEFAULT to_char(CURRENT_DATE, 'YYYYMMDD');")
            elif conv == 'yr':
                w(f"ALTER TABLE {ns}.{nt} ALTER COLUMN {new} TYPE char(4) USING {new}::text;")
                if d:
                    raise SystemExit(f'연도 기본값 처리 필요: {k} {d}')
        else:
            w(f"ALTER TABLE {ns}.{nt} ALTER COLUMN {new} TYPE {n};")
for ns, nt, col in ck_added:
    w(f"ALTER TABLE {ns}.{nt} ADD CONSTRAINT ck_{nt}_{col} CHECK ({col} IN ('Y', 'N'));")
w('')

# ---------------------------------------------------------------- 5) 컬럼 삭제
w("-- 5) 컬럼 삭제 -----------------------------------------------------------------")
w("ALTER TABLE mtdt.dtbk DROP COLUMN old_titles;")
w('')

# ---------------------------------------------------------------- 6) 제약 · 인덱스 · 시퀀스
w("-- 6) 제약 · 인덱스 · 시퀀스 이름 ------------------------------------------------")
cons = q("""SELECT n.nspname s, t.relname t, c.conname, c.contype, c.conkey, c.confrelid::regclass::text ref,
                   (SELECT array_agg(a.attname ORDER BY x.o) FROM unnest(c.conkey) WITH ORDINALITY x(k, o) JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=x.k) cols
            FROM pg_constraint c JOIN pg_class t ON t.oid=c.conrelid JOIN pg_namespace n ON n.oid=t.relnamespace
            WHERE n.nspname = ANY(%s) AND c.contype IN ('p','f','u','c') ORDER BY 1,2,c.contype,c.conname""", list(OURS))
used = set()


def uniq(name):
    name = name[:63]
    base, i = name, 2
    while name in used:
        sfx = f'_{i}'; name = base[:63 - len(sfx)] + sfx; i += 1
    used.add(name)
    return name


for ns, nt, col in ck_added:
    used.add(f'ck_{nt}_{col}')
ren = []
for r in cons:
    tk = f"{r['s']}.{r['t']}"
    if tk not in rw.TABLE:
        continue
    ns, nt = rw.TABLE[tk]
    cols = [rw.TCOLS[tk].get(x, x) for x in (r['cols'] or [])]
    if r['contype'] == 'p':
        nm = uniq(f'pk_{nt}')
    elif r['contype'] == 'f':
        nm = uniq(f'fk_{nt}_{"_".join(cols)}')
    elif r['contype'] == 'u':
        nm = uniq(f'uk_{nt}_{"_".join(cols)}')
    else:
        nm = uniq(f'ck_{nt}_{"_".join(cols) if cols else "x"}')
    if nm != r['conname']:
        ren.append(f"ALTER TABLE {ns}.{nt} RENAME CONSTRAINT {r['conname']} TO {nm};")
idx = q("""SELECT n.nspname s, t.relname t, i.relname iname, x.indisunique u,
                  (SELECT array_agg(coalesce(a.attname, 'expr') ORDER BY k.o) FROM unnest(x.indkey) WITH ORDINALITY k(k, o)
                     LEFT JOIN pg_attribute a ON a.attrelid=x.indrelid AND a.attnum=k.k) cols
           FROM pg_index x JOIN pg_class i ON i.oid=x.indexrelid JOIN pg_class t ON t.oid=x.indrelid JOIN pg_namespace n ON n.oid=t.relnamespace
           WHERE n.nspname = ANY(%s) AND NOT EXISTS (SELECT 1 FROM pg_constraint c WHERE c.conindid=x.indexrelid) ORDER BY 1,2,3""", list(OURS))
for r in idx:
    tk = f"{r['s']}.{r['t']}"
    if tk not in rw.TABLE:
        continue
    ns, nt = rw.TABLE[tk]
    cols = [rw.TCOLS[tk].get(x, x) for x in (r['cols'] or [])]
    nm = uniq(f"{'ux' if r['u'] else 'ix'}_{nt}_{'_'.join(cols)}")
    ren.append(f"ALTER INDEX {ns}.{r['iname']} RENAME TO {nm};")
seqs = q("""SELECT n.nspname s, t.relname t, a.attname col, pg_get_serial_sequence(n.nspname||'.'||t.relname, a.attname) seq
            FROM pg_attribute a JOIN pg_class t ON t.oid=a.attrelid JOIN pg_namespace n ON n.oid=t.relnamespace
            WHERE n.nspname = ANY(%s) AND t.relkind='r' AND a.attnum>0 AND NOT a.attisdropped
              AND pg_get_serial_sequence(n.nspname||'.'||t.relname, a.attname) IS NOT NULL""", list(OURS))
for r in seqs:
    tk = f"{r['s']}.{r['t']}"
    ns, nt = rw.TABLE[tk]
    col = rw.TCOLS[tk][r['col']]
    seqname = r['seq'].split('.')[1]
    nm = uniq(f'sq_{nt}_{col}')
    ren.append(f"ALTER SEQUENCE {ns}.{seqname} RENAME TO {nm};")
L.extend(ren)
w('')

# ---------------------------------------------------------------- 7) 함수 · 프로시저
w("-- 7) 함수 · 프로시저 본문 --------------------------------------------------------")
fns = q("""SELECT n.nspname s, p.proname, pg_get_functiondef(p.oid) def, obj_description(p.oid,'pg_proc') cmt,
                  pg_get_function_identity_arguments(p.oid) args, p.prokind
           FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname = ANY(%s) ORDER BY 1,2""", list(OURS))
fwarn = []
for f in fns:
    d = f['def']
    head, sep, rest = d.partition(' AS ')
    # 머리(이름 · 인자 · 결과)는 스키마 이름만, 본문(달러 인용)은 이름 전부
    m = re.search(r'(\$[A-Za-z_]*\$)(.*)\1', d, re.S)
    body = m.group(2)
    ctx = rw.Ctx()
    nb = rw.rewrite(body, ctx, body=True)
    fwarn += [f"{f['s']}.{f['proname']}: {x}" for x in ctx.warn]
    nd = d[:m.start(2)] + nb + d[m.end(2):]
    nd = re.sub(r'\b(cmm|meta)\.', lambda x: SNEW(x.group(1)) + '.', nd[:m.start(2)]) + nd[m.start(2):]
    nd = nd.replace('CREATE OR REPLACE', 'CREATE OR REPLACE', 1)
    w(nd.rstrip() + ';')
w('')

# ---------------------------------------------------------------- 8) 뷰
w("-- 8) 뷰 다시 만들기 ------------------------------------------------------------")
vdefs = {}
for v in views:
    tk = f"{v['s']}.{v['t']}"
    ns, nt = rw.TABLE[tk]
    ctx = rw.Ctx()
    nd = rw.rewrite(v['def'], ctx, body=False, raw_items=True)
    fwarn += [f'{tk}: {x}' for x in ctx.warn]
    cols = [rw.TCOLS[tk][x] for x in rw.ORDER[tk]]
    w(f"CREATE VIEW {ns}.{nt} ({', '.join(cols)}) AS\n{nd.rstrip().rstrip(';')};")
w("DO $g$ DECLARE r record; BEGIN\n  FOR r IN SELECT g.*, x.n FROM _v0011_grant g JOIN (VALUES " + ', '.join(f"({lit(k)}, {lit(v)})" for k, v in vnew.items())
  + ") x(o, n) ON x.o = g.obj LOOP\n    EXECUTE format('GRANT %s ON %s TO %I', r.privilege_type, r.n, r.grantee);\n  END LOOP;\nEND $g$;")
w('')

# ---------------------------------------------------------------- 9) 코멘트
w("-- 9) 코멘트 (한글명 — 기존 설명) -----------------------------------------------")
for o, v in M['schemas'].items():
    if o != 'public':
        w(f"COMMENT ON SCHEMA {v['new']} IS {lit(v['ko'])};")
tcm = {f"{r['s']}.{r['t']}": r['c'] for r in q("""SELECT n.nspname s, c.relname t, obj_description(c.oid,'pg_class') c FROM pg_class c
                                                  JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname = ANY(%s) AND c.relkind IN ('r','v')""", list(OURS))}
ccm = {(r['s'], r['t'], r['c']): r['d'] for r in q("""SELECT table_schema s, table_name t, column_name c,
                                                         col_description((table_schema||'.'||table_name)::regclass, ordinal_position) d
                                                      FROM information_schema.columns WHERE table_schema = ANY(%s)""", list(OURS))}
for v in views:
    tk = f"{v['s']}.{v['t']}"
    tcm[tk] = v['cmt']


def fixtxt(x):
    """설명 글 안의 예전 이름(스키마.테이블, 밑줄 있는 컬럼명)을 새 이름으로"""
    def t(m):
        key = f'{m.group(1)}.{m.group(2)}'
        if key in rw.TABLE:
            return '.'.join(rw.TABLE[key]) + (m.group(3) or '')
        return SNEW(m.group(1)) + '.' + m.group(2) + (m.group(3) or '') if m.group(1) in ('cmm', 'meta') else m.group(0)
    x = re.sub(r'\b(cmm|meta|rsch|srch|aply|ai)\.(\w+)(\.\w+)?', t, x)
    return re.sub(r'\b([a-z]+_[a-z_]+)\b', lambda m: rw.GCOL1.get(m.group(1), m.group(1)), x)


def cm(ko, old):
    """한글명(표준 용어) + 기존 설명. 기존 코멘트 앞의 짧은 이름표는 빼고 설명만 이어 붙임"""
    ko = re.sub(r'\s+', ' ', ko or '').strip()
    old = fixtxt((old or '').strip())
    if not old:
        return ko
    m = re.match(r'^(.*?)(\s+—\s+|\s+\(|$)', old, re.S)
    label, sep = m.group(1), m.group(2)
    if len(label) <= 20 and '.' not in label:
        rest = old[len(label):].strip()
        if rest.startswith('—'):
            rest = rest[1:].strip()
        if not rest:
            return ko
        return f'{ko} {rest}' if rest.startswith('(') else f'{ko} — {rest}'
    return f'{ko} — {old}'


for tk in TABLES + VIEWS:
    if tk.startswith('public.'):
        continue
    s, t = tk.split('.')
    ns, nt = rw.TABLE[tk]
    kind = 'VIEW' if KIND[tk] == 'VIEW' else 'TABLE'
    w(f"COMMENT ON {kind} {ns}.{nt} IS {lit(cm(M['tables'][tk]['ko'], tcm.get(tk)))};")
    for col in rw.ORDER[tk]:
        k = f'{tk}.{col}'
        if k in rw.DROPPED:
            continue
        v = COLS[k]
        w(f"COMMENT ON COLUMN {ns}.{nt}.{v['new']} IS {lit(cm(v['ko'], ccm.get((s, t, col))))};")
w('')

# ---------------------------------------------------------------- 10) 데이터 안의 이름
w("-- 10) 데이터 안에 적힌 테이블 · 컬럼 이름 ----------------------------------------")
# 변경이력(com.chg_hstry)의 대상 · 항목 글은 기록 당시의 이름표라 그대로 둠 (값을 바꾸면 기록이 달라짐)
# 속성 저장 위치 글 (store_column_txt): 'offering.title' · 'dataset.dataset_cd' 같은 모양
pairs = [(f'{tk}.{c}', f'{rw.TABLE[tk][0]}.{rw.TABLE[tk][1]}.{rw.TCOLS[tk][c]}') for tk in TABLES for c in rw.ORDER[tk] if f'{tk}.{c}' not in rw.DROPPED]
pairs += [(tk, '.'.join(rw.TABLE[tk])) for tk in TABLES + VIEWS if not tk.startswith('public.')]
w("-- 글 안의 'schema.table.column' · 'schema.table' 을 긴 것부터 바꿈 (설명 글이 붙어 있어도 됨)")
w("DO $s$ DECLARE r record; k int; BEGIN\n  FOR r IN SELECT * FROM (VALUES " + ', '.join(f"({lit(a)}, {lit(b)})" for a, b in pairs)
  + ") x(o, n) ORDER BY length(o) DESC LOOP\n"
  "    UPDATE mtdt.atrb SET strg_col_nm = regexp_replace(strg_col_nm, '\\m' || replace(r.o, '.', '\\.') || '\\M', r.n, 'g')\n"
  "     WHERE strg_col_nm ~ ('\\m' || replace(r.o, '.', '\\.') || '\\M');\n  END LOOP;\n"
  "  SELECT count(*) INTO k FROM mtdt.atrb WHERE strg_col_nm ~ '\\m(cmm|meta)\\.';\n"
  "  IF k > 0 THEN RAISE NOTICE 'V0011: 속성 저장 위치 글에 예전 스키마 이름이 % 건 남음 (설명 글 — 동작에는 영향 없음)', k; END IF;\nEND $s$;")
w('')
w("-- 끝 점검")
w("""DO $end$ BEGIN
  IF to_regnamespace('cmm') IS NOT NULL OR to_regnamespace('meta') IS NOT NULL THEN RAISE EXCEPTION 'V0011: 예전 스키마가 남음'; END IF;
  IF (SELECT count(*) FROM information_schema.tables WHERE table_schema IN ('ai','aply','com','mtdt','rsch','srch')) <> 52 THEN
    RAISE EXCEPTION 'V0011: 테이블 · 뷰 수가 52가 아님'; END IF;
END $end$;""")
open(OUT, 'w', encoding='utf-8').write('\n'.join(L) + '\n')
print(OUT, len(L), '줄')
for x in fwarn:
    print('WARN', x)

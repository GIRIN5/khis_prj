"""시험 DB(예전 이름)에 테이블마다 몇 행씩 가짜 데이터 넣기 — V0011 · 코드 시험용 (12/7)"""
import re, sys, os, datetime as dt, json
import psycopg
from psycopg.rows import dict_row
DB = sys.argv[1]
c = psycopg.connect(os.getenv('TEST_PG', 'host=/tmp port=5440 user=postgres') + f' dbname={DB}', row_factory=dict_row, autocommit=True)
OURS = ['ai', 'aply', 'cmm', 'meta', 'rsch', 'srch']
cols = c.execute("""SELECT table_schema s, table_name t, column_name col, data_type typ, udt_name udt, is_nullable n, column_default d,
                           is_identity ident, character_maximum_length len, ordinal_position o
                    FROM information_schema.columns WHERE table_schema = ANY(%s) AND table_name IN
                      (SELECT table_name FROM information_schema.tables WHERE table_type='BASE TABLE' AND table_schema = ANY(%s))
                    ORDER BY 1,2,o""", (OURS, OURS)).fetchall()
T = {}
for r in cols:
    T.setdefault(f"{r['s']}.{r['t']}", []).append(r)
fks = c.execute("""SELECT n.nspname||'.'||t.relname tb, a.attname col, f.relnamespace::regnamespace||'.'||f.relname ref,
                          (SELECT attname FROM pg_attribute WHERE attrelid=f.oid AND attnum=k.confkey[1]) refcol
                   FROM pg_constraint k JOIN pg_class t ON t.oid=k.conrelid JOIN pg_namespace n ON n.oid=t.relnamespace
                   JOIN pg_class f ON f.oid=k.confrelid JOIN pg_attribute a ON a.attrelid=t.oid AND a.attnum=k.conkey[1]
                   WHERE k.contype='f' AND n.nspname = ANY(%s)""", (OURS,)).fetchall()
FK = {}
for r in fks:
    FK[(r['tb'], r['col'])] = (r['ref'], r['refcol'])
chk = c.execute("""SELECT n.nspname||'.'||t.relname tb, pg_get_constraintdef(k.oid) d FROM pg_constraint k JOIN pg_class t ON t.oid=k.conrelid
                   JOIN pg_namespace n ON n.oid=t.relnamespace WHERE k.contype='c' AND n.nspname = ANY(%s)""", (OURS,)).fetchall()
ALLOW = {}
for r in chk:
    m = re.match(r"CHECK \(\(\(\((\w+)\)::text = ANY \(ARRAY\[(.*)\]\)\)\)\)", r['d']) or re.search(r"\(\((\w+)\)::text = ANY \(ARRAY\[(.*?)\]\)\)", r['d'])
    if m:
        ALLOW[(r['tb'], m.group(1))] = re.findall(r"'([^']*)'::", m.group(2))
# 기관 트리거용 공통코드
order, done = [], set()


def visit(tb, stack=()):
    if tb in done or tb in stack:
        return
    for (t, col), (ref, _) in FK.items():
        if t == tb and ref != tb and ref in T:
            visit(ref, stack + (tb,))
    done.add(tb); order.append(tb)


for tb in T:
    visit(tb)
IDS = {}


def val(tb, r, i):
    k = (tb, r['col'])
    if k in (('cmm.organization', 'official_src_cd'), ('cmm.organization', 'official_src_key')):
        return None
    if k in FK:
        ref, rc = FK[k]
        if ref == tb:
            return None
        v = c.execute(f"SELECT {rc} FROM {ref} ORDER BY 1 LIMIT 1 OFFSET %s", (i % 2,)).fetchone() or c.execute(f"SELECT {rc} FROM {ref} LIMIT 1").fetchone()
        return v[rc] if v else None
    if k in ALLOW:
        return ALLOW[k][i % len(ALLOW[k])]
    t, u = r['typ'], r['udt']
    name = r['col']
    if t in ('integer', 'bigint', 'smallint'):
        if name.endswith('_yr') or name in ('pub_yr',):
            return 2015 + i
        return i + 1
    if t == 'numeric' or t == 'real' or t == 'double precision':
        return i + 1
    if t == 'boolean':
        return i % 2 == 0
    if t == 'date':
        return dt.date(2020, 1, 1 + i)
    if t.startswith('timestamp'):
        return dt.datetime(2026, 1, 1 + i)
    if t in ('jsonb', 'json'):
        return json.dumps({'k': i})
    if t == 'ARRAY':
        if u == '_int8' or u == '_int4':
            return [1]
        if u == '_float4':
            return [0.1, 0.2]
        return ['가', '나']
    if t == 'USER-DEFINED':
        return None
    s = f'{name[:6]}{i}'
    if r['len']:
        s = s[:r['len']]
    return s


# 공통코드: 트리거가 ORG_TYPE · ORG_FOUND 값을 확인
for tb in order:
    rows = T[tb]
    for i in range(3):
        names, vals = [], []
        for r in rows:
            if r['ident'] == 'YES':
                continue
            v = val(tb, r, i)
            if v is None and r['n'] == 'YES':
                continue
            if v is None and r['d'] is not None:
                continue
            names.append(r['col']); vals.append(v)
        try:
            c.execute(f"INSERT INTO {tb} ({', '.join(names)}) VALUES ({', '.join(['%s'] * len(vals))})", vals)
        except Exception as e:
            print('SKIP', tb, i, str(e).split('\n')[0][:150])
print({tb: c.execute(f'SELECT count(*) n FROM {tb}').fetchone()['n'] for tb in order})

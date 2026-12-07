"""코드 안의 SQL 문자열을 시험 DB에서 EXPLAIN 으로 점검 (V0011 전 · 후 비교, 12/7)
사용: python static_check.py <repo> <DB> <출력.json>
- 완전한 문장(SELECT/WITH/INSERT/UPDATE/DELETE 로 시작)만. f-string 의 {이름} 은 같은 파일의 최상위 문자열 상수로 채워 봄
- %s · %(x)s 는 NULL 로
"""
import ast, os, re, sys, json
import psycopg
repo, db, out = sys.argv[1], sys.argv[2], sys.argv[3]
c = psycopg.connect(os.getenv('TEST_PG', 'host=/tmp port=5440 user=postgres') + f' dbname={db}', autocommit=False)
START = re.compile(r'^\s*(SELECT|WITH|INSERT|UPDATE|DELETE)\b', re.I)
res = {}
for d, _, fs in os.walk(repo):
    for f in sorted(fs):
        if not f.endswith('.py') or '/oneoff' in d or '/prototype/setup' in d or '/prototype/scripts' in d:
            continue
        p = os.path.join(d, f); rel = p[len(repo) + 1:]
        try:
            tree = ast.parse(open(p, encoding='utf-8').read())
        except SyntaxError as e:
            res[rel + ':SYNTAX'] = str(e); continue
        consts = {}
        for n in tree.body:
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
                consts[n.targets[0].id] = n.value.value
        idx = 0
        for n in ast.walk(tree):
            txt = None
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                txt = n.value
            elif isinstance(n, ast.JoinedStr):
                parts = []
                ok = True
                for v in n.values:
                    if isinstance(v, ast.Constant):
                        parts.append(v.value)
                    elif isinstance(v, ast.FormattedValue) and isinstance(v.value, ast.Name) and v.value.id in consts:
                        parts.append(consts[v.value.id])
                    else:
                        ok = False; break
                if ok:
                    txt = ''.join(parts)
            if not txt or not START.match(txt):
                continue
            idx += 1
            sql = re.sub(r'%\([A-Za-z_]\w*\)s', 'NULL', txt).replace('%s', 'NULL').replace('%%', '%')
            sql = re.sub(r'\bLIMIT\s+NULL\b', 'LIMIT 1', sql)
            key = f'{rel}#{idx}'
            try:
                c.execute('EXPLAIN ' + sql)
                res[key] = 'ok'
            except Exception as e:
                res[key] = 'ERR ' + str(e).split('\n')[0][:200] + ' || ' + ' '.join(txt.split())[:300]
            c.rollback()
json.dump(res, open(out, 'w'), ensure_ascii=False, indent=0)
print(len(res), 'stmts', sum(1 for v in res.values() if v != 'ok'), 'errors')

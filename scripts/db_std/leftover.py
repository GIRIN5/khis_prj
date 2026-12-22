"""바뀐 코드에서 아직 예전 컬럼 이름이 남은 SQL 조각 찾기"""
import ast, sys, os, re
import rw
root = sys.argv[1]
OLD = set(rw.GCOL1) | set(rw.AMBIG)
EXT_COLS = set()   # pmd · kci 컬럼은 제외하기 어렵기 때문에 표시만
for d, _, fs in os.walk(root):
    for f in fs:
        if not f.endswith('.py') or '/oneoff' in d or '/prototype/setup' in d or '/prototype/scripts' in d:
            continue
        p = os.path.join(d, f); src = open(p, encoding='utf-8').read()
        try:
            tree = ast.parse(src)
        except Exception as e:  # 구문 분석이 안 되는 파일은 건너뜀
            print(f"건너뜀(구문 분석 실패): {p} — {e}", file=sys.stderr)
            continue
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                s = n.value
            else:
                continue
            if not re.search(r"\b(SELECT|WHERE|AND|OR|SET|ORDER BY|JOIN|FROM|=|ILIKE|IS NULL|NOT)\b", s) and not re.search(r"\w\.\w", s):
                continue
            toks = rw.lex(s)
            hits = []
            for i, t in enumerate(toks):
                if t.k == 'id' and t.v in OLD:
                    prev = toks[i - 1].v if i else ''
                    prev2 = toks[i - 2].v if i > 1 else ''
                    nxt = toks[i + 1].v if i + 1 < len(toks) else ''
                    if nxt == '(':
                        continue
                    # 별칭 자리(AS x, 식 뒤) 는 제외
                    j = i - 1
                    while j >= 0 and toks[j].k == 'ws':
                        j -= 1
                    pk = toks[j] if j >= 0 else None
                    if pk and (pk.v.lower() == 'as' or (pk.k in ('id', 'num', 'str') and pk.v.lower() not in rw.KW) or pk.v in (')',)):
                        if prev != '.':
                            continue
                    hits.append((prev2 + '.' if prev == '.' else '') + t.v)
            if hits:
                print(f'{p[len(root):]}:{n.lineno}: {sorted(set(hits))[:8]} :: {" ".join(s.split())[:150]}')

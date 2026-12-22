"""파이썬 파일 안의 SQL 문자열을 새 이름으로 바꾸기 (12/7 DB 표준화)
- ast 로 문자열 상수 · f-string 위치를 찾아, SQL로 보이는 것만 rw.rewrite(alias_back=True) 적용
- 이어 붙인 문자열("..." "...")은 한 덩어리로 바꾼 뒤 다시 나눔
"""
import ast, io, re, sys, tokenize, json, os
import rw
ROOT = '.'

SQLISH = re.compile(r"\b(SELECT|INSERT\s+INTO|UPDATE\s+\w|DELETE\s+FROM|WITH\s+\w+\s+AS|CALL\s+\w|RETURNING|ON\s+CONFLICT)\b", re.I)
SCHEMA_REF = re.compile(r"\b(cmm|meta|rsch|srch|aply|ai)\.[a-z_]+\b")
ALIASCOL = re.compile(r"\b[a-z][a-z0-9_]{0,3}\.([a-z_]+)\b")
SPLIT = '/*@@S@@*/'
D, DD, Q, R, AU = 'rsch.document', 'rsch.dataset_document', 'rsch.search_query', 'rsch.researcher', 'rsch.document_author'
# 파일별 별칭 힌트 (문자열 조각에 FROM 이 없을 때). 같은 문자열 안의 FROM 이 있으면 그것이 우선
HINTS = {
    'backend/services/papers.py': {'p': D, 'dp': DD, 'q': Q, 'r': R},
    'backend/services/metadata.py': {'pa': 'meta.profile_attribute'},
    'backend/services/search.py': {'s': 'srch.search_doc'},
    'backend/api/v1.py': {'s': 'srch.search_doc'},
    'batch/papers/link_review.py': {'d': D, 'dd': DD},
    'batch/papers/paper_oneline.py': {'d': D},
    'batch/papers/paper_oneline_claude.py': {'d': D},
    'prototype/backend/kb.py': {'d': D},
    'prototype/backend/paper_routes.py': {'dp': DD},
    'prototype/backend/criteria.py': {},
    'prototype/backend/appl_store.py': {'a': 'aply.application', 'd': 'aply.application_doc'},
    'prototype/backend/docs.py': {'r': 'aply.research_design'},
    'prototype/backend/proto_routes.py': {'a': 'cmm.agent'},
    'backend/services/ai_gateway.py': {},
    'prototype/backend/admin_ai_routes.py': {},
}
LINE_HINTS = {
    ('backend/services/papers.py', 300): {'r': R, 'a': AU},
    ('prototype/backend/criteria.py', 50): {'c': 'cmm.code_value'},
    ('prototype/backend/kb.py', 96): {'': D}, ('prototype/backend/kb.py', 98): {'': D},
    ('prototype/backend/docs.py', 40): {'': 'aply.doc_template'},
    ('backend/services/search.py', 30): {'': 'srch.search_doc'},
    ('backend/services/orgs.py', 187): {'': 'cmm.organization'},
    ('backend/services/ai_gateway.py', 233): {'': 'ai.model'},
    ('backend/services/ai_gateway.py', 241): {'': 'ai.endpoint'},
    ('backend/services/ai_gateway.py', 483): {'': 'ai.endpoint'},
    ('prototype/backend/admin_ai_routes.py', 42): {'': 'ai.model'},
    ('prototype/backend/admin_ai_routes.py', 63): {'': 'ai.model'},
    ('prototype/backend/admin_ai_routes.py', 99): {'': 'ai.endpoint'},
    ('prototype/backend/admin_ai_routes.py', 104): {'c': 'ai.call_log'},
    ('batch/papers/researchers.py', 178): {'': DD},
}
SELECT_FRAGS = {('backend/services/papers.py', 'PUB_COLS'), ('prototype/backend/kb.py', 'DOC_COLS')}


def is_sql(body, hints=None):
    if hints and '' in hints and re.search(r'\b(WHERE|AND|ORDER BY|IS NULL|IS NOT NULL)\b', body):
        return True
    if hints and any(m.group(0).split('.')[0] in hints and (m.group(1) in rw.GCOL1 or m.group(1) in rw.GCONV)
                     for m in ALIASCOL.finditer(body)):
        return True
    if SCHEMA_REF.search(body) and (SQLISH.search(body) or re.search(r'\b(FROM|JOIN|WHERE)\b', body, re.I)):
        return True
    if SQLISH.search(body) and re.search(r'\b(FROM|SET|VALUES|WHERE|JOIN)\b', body, re.I):
        return True
    # SELECT 목록 조각 (예: PUB_COLS = "p.source_key pmid, p.title, ...")
    hits = [m.group(1) for m in ALIASCOL.finditer(body) if m.group(1) in rw.GCOL1]
    if len(hits) >= 2 and ',' in body:
        return True
    return False


def parts_of(src_seg):
    """문자열 표현(이어 붙임 포함)을 (접두어, 따옴표, 본문) 조각 목록으로"""
    out = []
    toks = list(tokenize.generate_tokens(io.StringIO(src_seg).readline))
    i = 0
    # 3.12+ f-string 토큰: FSTRING_START / MIDDLE / END
    while i < len(toks):
        t = toks[i]
        if t.type == tokenize.STRING:
            out.append(_split_lit(t.string))
        elif t.type == getattr(tokenize, 'FSTRING_START', -1):
            depth = 1; j = i + 1
            while j < len(toks) and depth:
                if toks[j].type == tokenize.FSTRING_START:
                    depth += 1
                elif toks[j].type == tokenize.FSTRING_END:
                    depth -= 1
                j += 1
            s_line, s_col = t.start; e_line, e_col = toks[j - 1].end
            lines = src_seg.splitlines(True)
            text = ''.join(lines[s_line - 1:e_line])
            off_s = s_col; off_e = len(''.join(lines[s_line - 1:e_line - 1])) + e_col
            out.append(_split_lit(text[off_s:off_e]))
            i = j; continue
        i += 1
    return out


def _split_lit(s):
    m = re.match(r'([rRbBuUfF]*)("""|\'\'\'|"|\')', s)
    pre, q = m.group(1), m.group(2)
    return [pre, q, s[len(pre) + len(q):-len(q)]]


def rewrite_file(path, report):
    src = open(path, encoding='utf-8').read()
    tree = ast.parse(src)
    lines = src.splitlines(True)
    offs = [0]
    for ln in lines:
        offs.append(offs[-1] + len(ln))
    pos = lambda l, c: offs[l - 1] + len(lines[l - 1][:c].encode('utf-8').decode('utf-8'))  # noqa: E731
    nodes = []
    seen = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.JoinedStr):
            nodes.append(n)
            for v in n.values:
                seen.add(id(v))
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            nodes.append(n)
    nodes = [n for n in nodes if id(n) not in seen]
    rel = os.path.relpath(path, ROOT).replace(os.sep, '/')
    sel_lines = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and (rel, n.targets[0].id) in SELECT_FRAGS:
            sel_lines.add((n.value.lineno, n.value.col_offset))
    edits = []
    for n in nodes:
        if not hasattr(n, 'end_lineno'):
            continue
        a = _bytepos(lines, offs, n.lineno, n.col_offset)
        b = _bytepos(lines, offs, n.end_lineno, n.end_col_offset)
        seg = src[a:b]
        try:
            ps = parts_of(seg)
        except Exception as e:  # 조각으로 나눌 수 없는 문자열은 건너뜀
            print(f"건너뜀(조각 분석 실패): 줄 {n.lineno} — {e}", file=sys.stderr)
            continue
        if not ps:
            continue
        body = SPLIT.join(p[2] for p in ps)
        hints = dict(HINTS.get(rel, {}))
        hints.update(LINE_HINTS.get((rel, n.lineno), {}))
        if not is_sql(body, hints):
            continue
        # 중괄호 이스케이프: f-string 이 아닌 조각의 { } 는 그대로 글자
        ctx = rw.Ctx()
        new = rw.rewrite(body, ctx, alias_back=True, extra_alias=hints or None,
                         frag_select=(n.lineno, n.col_offset) in sel_lines)
        if new == body:
            for w in ctx.warn:
                report.append((path, n.lineno, w))
            continue
        newparts = new.split(SPLIT)
        if len(newparts) != len(ps):
            report.append((path, n.lineno, 'SPLIT 오류'))
            continue
        # 원래 조각 사이 공백 · 줄바꿈을 지키며 다시 조립
        rebuilt = seg
        for p, np_ in zip(reversed(ps), reversed(newparts)):
            lit = p[0] + p[1] + p[2] + p[1]
            k = rebuilt.rfind(lit)
            if k < 0:
                report.append((path, n.lineno, '조각 찾기 실패')); rebuilt = None; break
            rebuilt = rebuilt[:k] + p[0] + p[1] + np_ + p[1] + rebuilt[k + len(lit):]
        if rebuilt is None:
            continue
        edits.append((a, b, rebuilt))
        for w in ctx.warn:
            report.append((path, n.lineno, w))
    keep = []
    for e in sorted(edits):
        if any(o[0] <= e[0] and e[1] <= o[1] and o is not e for o in edits if (o[0], o[1]) != (e[0], e[1])):
            report.append((path, src[:e[0]].count('\n') + 1, '중첩 문자열 — 안쪽은 직접 고칠 것'))
            continue
        keep.append(e)
    for a, b, t in sorted(keep, reverse=True):
        src = src[:a] + t + src[b:]
    return src, len(edits)


def _bytepos(lines, offs, l, c):
    # ast col_offset 는 UTF-8 바이트 기준
    line = lines[l - 1]
    return offs[l - 1] + len(line.encode('utf-8')[:c].decode('utf-8', errors='ignore'))


if __name__ == '__main__':
    root = sys.argv[1]
    ROOT = root
    files = [os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs if f.endswith('.py')]
    rep = []; tot = 0
    for f in sorted(files):
        if any(x in f.replace(os.sep, '/') for x in ('/batch/oneoff/', '/prototype/setup/', '/prototype/scripts/', '/scripts/db_std/')):
            continue
        new, n = rewrite_file(f, rep)
        if n:
            open(f, 'w', encoding='utf-8').write(new)
            print(f'{n:4d} {f[len(root):]}')
            tot += n
    print('합계', tot)
    json.dump(rep, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pyrw_report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('경고', len(rep))

"""SQL 이름 바꾸기 도구 (12/7 DB 표준화 V0011)

map_v0011.json(스키마 · 테이블 · 컬럼 대응)으로 SQL 글의 이름을 새 이름으로 바꿈.
- 문자열 '...' · 주석 · 파이썬 자리표시(%s, %(x)s, {x})는 건드리지 않음
- 별칭은 쿼리 블록(서브쿼리)마다 따로 풀어 봄 (같은 별칭을 서브쿼리마다 다른 테이블에 써도 됨)
- 타입이 바뀐 컬럼(참거짓 → Y/N, 날짜 → YYYYMMDD 글자, 연도 숫자 → 글자 4자리)은
  읽을 때 예전 타입으로 되돌리는 식으로 감싸고(조건 · 정렬 · 계산이 그대로 동작), 쓸 때는 새 타입으로 바꿔 넣음
- alias_back=True: SELECT · RETURNING 목록의 '컬럼 하나' 항목에 예전 이름 별칭 → 파이썬 결과 키 · API 응답 키 유지
  (서브쿼리 · CTE 도 예전 이름으로 내보내므로 바깥에서 그 이름을 그대로 씀). x.* · * 는 컬럼 목록으로 풀어서
- body=True(함수 · 프로시저 본문): 별칭을 되붙이지 않고 출처를 모르는 컬럼도 전역 대응으로 바꿈
"""
import json, re, os
HERE = os.path.dirname(os.path.abspath(__file__))
M = json.load(open(os.path.join(HERE, 'map_v0011.json'), encoding='utf-8'))
ORDER = json.load(open(os.path.join(HERE, 'col_order.json'), encoding='utf-8'))
SCHEMA = {k: v['new'] for k, v in M['schemas'].items()}
OURS = set(SCHEMA) - {'public'}
TABLE, TCOLS, KIND = {}, {}, {}
for k, v in M['tables'].items():
    TABLE[k] = (v['schema'], v['name']); TCOLS[k] = {}; KIND[k] = v['kind']


def _conv(v):
    t, nt = v['type'], v['newtype']
    if t == 'boolean' and nt.startswith('char(1'):
        return 'yn'
    if t == 'date' and nt == 'char(8)':
        return 'ymd'
    if t == 'integer' and nt == 'char(4)':
        return 'yr'
    return ''


GCONV = {}
for k, v in M['columns'].items():
    s, t, c = k.split('.')
    TCOLS[f'{s}.{t}'][c] = v['new']
    if KIND[f'{s}.{t}'] != 'VIEW' and _conv(v):
        GCONV[c] = _conv(v)
DROPPED = {'meta.guide.old_titles'}
_g = {}
for tk, cols in TCOLS.items():
    if tk.startswith('public.'):
        continue
    for o, n in cols.items():
        _g.setdefault(o, set()).add(n)
GCOL1 = {o: next(iter(n)) for o, n in _g.items() if len(n) == 1 and next(iter(n)) != o}
AMBIG = {o: n for o, n in _g.items() if len(n) > 1}

KW = set("""select from where and or not by on as set distinct case when then else end is null in like ilike between exists join left right
full inner outer cross natural lateral using conflict do nothing update delete insert into values returning with recursive union all except intersect
desc asc nulls first last limit offset group order having filter over partition window rows range any some array row cast true false interval
table only return query perform if elsif loop for foreach declare begin exception raise notice warning info strict execute while exit continue
similar to escape at time zone default primary key references create alter drop add column constraint index unique check foreign view function
procedure language plpgsql sql returns trigger before after each statement new old call sqlstate found get diagnostics row_count materialized refresh
concurrently grant revoke comment schema rename type collate fetch next prior absolute open close cursor of share lock nowait skip locked analyze
explain verbose tablesample within ordinality excluded""".split())
TYPES = set("""text varchar character varying char int integer bigint smallint numeric real double precision boolean bool date timestamp jsonb json
regclass regconfig tsvector tsquery vector halfvec uuid bytea oid name record void serial bigserial int4 int8 float8""".split())

TOK = re.compile(r"""
 (?P<cmt>--[^\n]*|/\*.*?\*/)
|(?P<dq>\$(?P<tag>[A-Za-z_]*)\$.*?\$(?P=tag)\$)
|(?P<str>[Ee]?'(?:[^']|'')*')
|(?P<qid>"(?:[^"]|"")*")
|(?P<ph>%\([A-Za-z_][A-Za-z0-9_]*\)s|%s|%%|\{\{|\}\}|\{[^{}\n]*\})
|(?P<id>[A-Za-z_가-힣][A-Za-z0-9_가-힣]*)
|(?P<num>\d+(?:\.\d+)?)
|(?P<op>::|<>|!=|<=|>=|\|\||->>|->|\#>>|\#>|@>|<@|&&|[(),.;=<>+\-*/\[\]:~!@\#^&|?])
|(?P<ws>\s+)
|(?P<other>.)
""", re.S | re.X)

RD = {'yn': ('(', " = 'Y')"), 'ymd': ('to_date(', ", 'YYYYMMDD')"), 'yr': ('(', ')::int')}
WR = {'yn': ('CASE (', ")::boolean WHEN true THEN 'Y' WHEN false THEN 'N' END"), 'ymd': ('to_char((', ")::date, 'YYYYMMDD')"), 'yr': ('(', ')::text')}
LIST_END = ('from', 'into', 'where', 'group', 'order', 'limit', 'union', 'except', 'intersect', 'having', 'window', 'offset', 'on', 'loop')
SUBQ = 'SUB'


class Ctx:
    def __init__(self):
        self.warn = []


class T:
    __slots__ = ('k', 'v', 'pre', 'suf', 'skip', 'blk')

    def __init__(self, k, v):
        self.k, self.v, self.pre, self.suf, self.skip, self.blk = k, v, [], [], False, 0


def lex(s):
    out = []
    for m in TOK.finditer(s):
        k = m.lastgroup
        out.append(T('dq' if k == 'tag' else k, m.group(0)))
    return out


def _match(sig, j):
    d = 0
    for k in range(j, len(sig)):
        if sig[k].v == '(':
            d += 1
        elif sig[k].v == ')':
            d -= 1
            if d == 0:
                return k
    return len(sig) - 1


def _split(sig, a, b):
    out, d, s0 = [], 0, a
    for k in range(a, b):
        v = sig[k].v
        if v in ('(', '['):
            d += 1
        elif v in (')', ']'):
            d -= 1
        elif v == ',' and d == 0:
            out.append((s0, k)); s0 = k + 1
    if s0 < b:
        out.append((s0, b))
    return out


def _list_span(sig, s):
    """sig[s] = SELECT 또는 RETURNING → 목록 (a, b)"""
    N = len(sig)
    j = s + 1
    if j < N and sig[j].v.lower() == 'distinct':
        j += 1
        if j < N and sig[j].v.lower() == 'on' and j + 1 < N and sig[j + 1].v == '(':
            j = _match(sig, j + 1) + 1
    elif j < N and sig[j].v.lower() == 'all':
        j += 1
    a = j; d = 0
    while j < N:
        v = sig[j].v.lower()
        if v in ('(', '['):
            d += 1
        elif v in (')', ']'):
            if d == 0:
                break
            d -= 1
        elif d == 0 and (v == ';' or (sig[j].k == 'id' and v in LIST_END)):
            break
        j += 1
    return a, j


class Scope:
    """쿼리 블록 트리와 블록별 별칭"""

    def __init__(self, sig):
        self.sig = sig
        self.parent = {0: None}
        self.alias = {0: {}}           # 블록 -> {별칭: 테이블키 | 'SUB' | 'FUNC:..' | 'EXT:..'}
        self.tables = {0: []}          # 블록 -> FROM 의 원천 [(키 또는 SUB)]
        self.implicit = {0: set()}
        self.instgt = {}
        self._blocks()
        self._bind()

    def _blocks(self):
        stack = [0]; nb = 0; pst = []
        for j, t in enumerate(self.sig):
            if t.v == '(':
                nxt = self.sig[j + 1].v.lower() if j + 1 < len(self.sig) else ''
                t.blk = stack[-1]
                if nxt in ('select', 'with', 'values'):
                    nb += 1; self.parent[nb] = stack[-1]; self.alias[nb] = {}; self.tables[nb] = []; self.implicit[nb] = set()
                    stack.append(nb); pst.append(True)
                else:
                    pst.append(False)
                continue
            if t.v == ')':
                if pst and pst.pop():
                    stack.pop()
                t.blk = stack[-1]
                continue
            t.blk = stack[-1]

    def _bind(self):
        sig = self.sig; N = len(sig)
        for j in range(N):
            t = sig[j]; b = t.blk
            prev = sig[j - 1].v.lower() if j else ''
            # schema.func(...) alias
            if t.k == 'id' and j + 3 < N and sig[j + 1].v == '.' and sig[j + 2].k == 'id' and sig[j + 3].v == '(' and prev != 'into':
                e = _match(sig, j + 3); k = e + 1
                if k < N and sig[k].v.lower() == 'as':
                    k += 1
                if k < N and sig[k].k == 'id' and sig[k].v.lower() not in KW:
                    self.alias[b][sig[k].v] = 'FUNC:' + t.v.lower() + '.' + sig[j + 2].v.lower()
                continue
            # schema.table [AS] alias
            if t.k == 'id' and j + 2 < N and sig[j + 1].v == '.' and sig[j + 2].k == 'id' and prev in ('from', 'join', 'update', 'into', ',', 'only', 'table', 'exists'):
                if prev == ',' and not self._in_from(j):
                    continue
                key = f'{t.v.lower()}.{sig[j + 2].v.lower()}'
                k = j + 3
                if k < N and sig[k].v.lower() == 'as':
                    k += 1
                tag = key if key.split('.')[0] in OURS | {'public'} else 'EXT:' + key
                if prev == 'into':
                    self.instgt[b] = tag          # INSERT 대상은 FROM 원천이 아님 (대상 컬럼은 따로 처리)
                else:
                    self.tables[b].append(tag)
                if k < N and sig[k].k == 'id' and sig[k].v.lower() not in KW and sig[k].v != '(':
                    self.alias[b][sig[k].v] = tag
                else:
                    self.alias[b].setdefault(sig[j + 2].v, tag); self.implicit[b].add(sig[j + 2].v)
                continue
            # 이름만 있는 테이블(임시 테이블 · CTE 이름): FROM x [alias]
            if t.k == 'id' and prev in ('from', 'join') and (j + 1 >= N or sig[j + 1].v not in ('.', '(')) and t.v.lower() not in KW:
                k = j + 1
                if k < N and sig[k].v.lower() == 'as':
                    k += 1
                al = sig[k].v if k < N and sig[k].k == 'id' and sig[k].v.lower() not in KW else t.v
                self.tables[b].append(SUBQ)
                self.alias[b][al] = SUBQ
                self.alias[b].setdefault(t.v, SUBQ)
                continue
            # 서브쿼리 별칭: ( SELECT ... ) [AS] alias
            if t.v == ')' and j + 1 < N:
                o = self._open_of(j)
                if o is not None and o + 1 < N and sig[o + 1].v.lower() in ('select', 'with', 'values'):
                    k = j + 1
                    if sig[k].v.lower() == 'as':
                        k += 1
                    if k < N and sig[k].k == 'id' and sig[k].v.lower() not in KW:
                        self.alias[b][sig[k].v] = SUBQ
                        if self._from_context(o):
                            self.tables[b].append(SUBQ)
            # CTE:  name AS (
            if t.k == 'id' and j + 2 < N and sig[j + 1].v.lower() == 'as' and sig[j + 2].v == '(' and prev in ('with', ',', 'recursive'):
                self.alias[b][t.v] = SUBQ

    def _open_of(self, j):
        d = 0
        for k in range(j, -1, -1):
            if self.sig[k].v == ')':
                d += 1
            elif self.sig[k].v == '(':
                d -= 1
                if d == 0:
                    return k
        return None

    def _from_context(self, o):
        p = self.sig[o - 1].v.lower() if o else ''
        return p in ('from', 'join', ',', 'lateral')

    def _in_from(self, j):
        """j 앞쪽(같은 블록)에 FROM 이 있고 그 사이에 WHERE 등이 없으면 FROM 목록 안"""
        b = self.sig[j].blk; d = 0
        for k in range(j - 1, -1, -1):
            t = self.sig[k]
            if t.v == ')':
                d += 1
            elif t.v == '(':
                if d == 0:
                    return False
                d -= 1
            if d == 0 and t.blk == b and t.k == 'id':
                w = t.v.lower()
                if w in ('from', 'join', 'update'):
                    return True
                if w in ('where', 'select', 'set', 'on', 'group', 'order', 'returning', 'values'):
                    return False
        return False

    def chain(self, b):
        while b is not None:
            yield b
            b = self.parent[b]

    def resolve(self, q, b):
        for x in self.chain(b):
            if q in self.alias[x]:
                return self.alias[x][q], x
        return None, None

    def sources(self, b):
        return self.tables.get(b, [])


def rewrite(sql, ctx=None, alias_back=False, body=False, extra_alias=None, raw_items=False, frag_select=False):
    ctx = ctx or Ctx()
    toks = lex(sql)
    for t in toks:
        if t.k == 'dq':
            m = re.match(r'(\$[A-Za-z_]*\$)(.*)(\1)$', t.v, re.S)
            if m:
                t.v = m.group(1) + rewrite(m.group(2), ctx, alias_back=False, body=True) + m.group(3)
    sig = [t for t in toks if t.k not in ('ws', 'cmt')]
    N = len(sig)
    sc = Scope(sig)
    hints = extra_alias or {}
    has_ours = any(k.split('.')[0] in OURS for b in sc.tables for k in sc.tables[b] if k not in (SUBQ,) and not k.startswith(('EXT:', 'FUNC:'))) \
        or any(k in TCOLS for k in sc.instgt.values()) or body or bool(hints)

    def V(j):
        return sig[j].v if 0 <= j < N else ''

    def Vl(j):
        return V(j).lower()

    def resolve(q, b):
        r, _ = sc.resolve(q, b)
        if r is None and q in hints:
            return hints[q]
        return r

    # ---- 1) 문맥: 대상 컬럼(이름만) · 값 구간(쓸 때 변환) · 끼워 넣는 SELECT ----
    target, wspans, ins_select = set(), [], set()
    tgt = {}
    ins_key = [None]
    j = 0
    while j < N:
        w = Vl(j)
        if w == 'insert' and Vl(j + 1) == 'into':
            k = j + 2; key = None
            if k < N and sig[k].k == 'id' and V(k + 1) == '.':
                key = f'{Vl(k)}.{Vl(k + 2)}'; k += 3
            ins_key[0] = key
            if key:
                sc.alias[sig[j].blk].setdefault('excluded', key); sc.alias[sig[j].blk].setdefault('EXCLUDED', key)
            if Vl(k) == 'as':
                k += 2
            elif k < N and sig[k].k == 'id' and Vl(k) not in KW:
                k += 1
            cols = []
            if V(k) == '(' and Vl(k + 1) != 'select':
                e = _match(sig, k)
                for a, b in _split(sig, k + 1, e):
                    if b - a == 1:
                        target.add(a); tgt[a] = key; cols.append(V(a))
                    else:
                        cols.append(None)
                k = e + 1
            if Vl(k) == 'values':
                k += 1
                while V(k) == '(':
                    e = _match(sig, k)
                    for n_, (a, b) in enumerate(_split(sig, k + 1, e)):
                        c = cols[n_] if n_ < len(cols) else None
                        if c and c in GCONV and key in TCOLS and c in TCOLS[key]:
                            wspans.append((a, b, GCONV[c]))
                    k = e + 1
                    if V(k) == ',':
                        k += 1
                    else:
                        break
            else:
                s = k if Vl(k) == 'select' else (k + 1 if V(k) == '(' and Vl(k + 1) == 'select' else None)
                if s is not None:
                    ins_select.add(s)
                    a, b = _list_span(sig, s)
                    for n_, (x, y) in enumerate(_split(sig, a, b)):
                        c = cols[n_] if n_ < len(cols) else None
                        if c and c in GCONV and key in TCOLS:
                            wspans.append((x, y, GCONV[c]))
            j = k; continue
        if w == 'update' and j + 1 < N and sig[j + 1].k == 'id' and Vl(j + 1) not in KW:
            k = j + 1; key = None
            if V(k + 1) == '.':
                key = f'{Vl(k)}.{Vl(k + 2)}'; k += 3
            else:
                k += 1
            while k < N and Vl(k) != 'set':
                k += 1
            j = _set_clause(sig, k, key, target, tgt, wspans); continue
        if w == 'conflict' and V(j + 1) == '(':
            e = _match(sig, j + 1)
            for a, b in _split(sig, j + 2, e):
                if b - a == 1:
                    target.add(a); tgt[a] = ins_key[0]
            j = e + 1; continue
        if w == 'set' and Vl(j - 1) == 'update' and Vl(j - 2) == 'do':
            j = _set_clause(sig, j, ins_key[0], target, tgt, wspans); continue
        j += 1

    # ---- 2-0) 객체 이름 글자: to_regclass('meta.offering') · 'cmm.organization'::regclass ----
    for n in range(N):
        t = sig[n]
        if t.k == 'str':
            m = re.fullmatch(r"'([a-z]+)\.([a-z_]+)'", t.v)
            if m and m.group(1) in OURS and ((V(n + 1) == '::' and Vl(n + 2) == 'regclass') or (V(n - 1) == '(' and Vl(n - 2) == 'to_regclass')):
                key = f'{m.group(1)}.{m.group(2)}'
                t.v = "'" + ('.'.join(TABLE[key]) if key in TABLE else SCHEMA[m.group(1)] + '.' + m.group(2)) + "'"

    # ---- 2) 이름 바꾸기 ----
    refs = {}             # 마지막 토큰 위치 -> (첫 토큰 위치, 예전 이름, 새 이름, 변환종류)
    for n in range(N):
        t = sig[n]
        if t.k != 'id':
            continue
        w = t.v; lw = w.lower()
        if lw in OURS and V(n + 1) == '.' and n + 2 < N and sig[n + 2].k == 'id':
            key = f'{lw}.{Vl(n + 2)}'
            if key in TABLE:
                t.v, sig[n + 2].v = TABLE[key]
            else:
                t.v = SCHEMA[lw]
            sig[n + 2].skip = True
            continue
        if t.skip or V(n - 1) == '::':
            continue
        if V(n - 1) == '.' and n >= 2 and sig[n - 2].k == 'id':
            q = V(n - 2)
            if q.lower() in OURS:
                continue
            key = resolve(q, t.blk)
            new = None; conv = ''
            if key in TCOLS:
                new = TCOLS[key].get(w) or TCOLS[key].get(lw)
                if not new and lw in GCOL1:
                    ctx.warn.append(f'{q}.{w}: {key} 에 없는 컬럼')
                conv = GCONV.get(lw, '') if new else ''
                if new and q in sc.implicit.get(sc.resolve(q, t.blk)[1] or 0, set()):
                    sig[n - 2].v = TABLE[key][1]      # 테이블 이름으로 한정한 경우 그 이름도 새 이름으로
            elif key and (key.startswith('EXT:') or key.startswith('FUNC:')):
                continue
            elif key == SUBQ:
                if alias_back:
                    continue                      # 서브쿼리 · CTE 는 예전 이름으로 내보냄
                new = GCOL1.get(lw); conv = GCONV.get(lw, '') if new else ''
            elif body or q.lower() in ('new', 'old'):
                new = GCOL1.get(lw); conv = GCONV.get(lw, '') if new else ''
                if lw in AMBIG:
                    ctx.warn.append(f'{q}.{w}: 뜻이 둘 — 직접 확인')
            else:
                if lw in GCOL1 or lw in AMBIG:
                    ctx.warn.append(f'{q}.{w}: 별칭 {q} 출처 모름 → 그대로 둠')
                continue
            if new:
                refs[n] = (n - 2, w, new, conv); t.v = new
            continue
        if V(n + 1) in ('(', '.') or lw in KW or lw in TYPES:
            continue
        if n not in target:
            if Vl(n - 1) == 'as':
                continue
            if n and sig[n - 1].k in ('id', 'num', 'str', 'qid') and Vl(n - 1) not in KW:
                continue
            if V(n - 1) in (')', ']'):
                continue
            if Vl(n - 1) == 'end' and not body:
                continue
            if not has_ours:
                continue
        if n in target:
            key = tgt.get(n)
            if key in TCOLS:
                new = TCOLS[key].get(w) or TCOLS[key].get(lw)
            elif key is None and body:
                new = GCOL1.get(lw)
            else:
                new = None
        else:
            new = _unqualified(sc, t.blk, lw, body, alias_back, ctx, w, hints.get(''))
        if new:
            refs[n] = (n, w, new, '' if n in target else GCONV.get(lw, '')); t.v = new

    # ---- 3) 변환 감싸기 ----
    plain = set()
    if raw_items:          # 뷰: 목록 항목 자체가 컬럼 하나면 새 타입 그대로 내보냄
        for s_ in range(N):
            if sig[s_].k == 'id' and Vl(s_) == 'select':
                a_, b_ = _list_span(sig, s_)
                for x, y in _split(sig, a_, b_):
                    if (y - 1) in refs and refs[y - 1][0] == x:
                        plain.add(y - 1)
    for a, b, kind in wspans:
        if (b - 1) in refs and refs[b - 1][0] == a and refs[b - 1][3] == kind:
            plain.add(b - 1); continue
        sig[a].pre.insert(0, WR[kind][0]); sig[b - 1].suf.append(WR[kind][1])
    for n, (a, old, new, conv) in refs.items():
        if conv and n not in plain:
            sig[a].pre.append(RD[conv][0]); sig[n].suf.insert(0, RD[conv][1])

    # ---- 4) 결과 키 되붙이기 ----
    if alias_back and frag_select:
        for x, y in _split(sig, 0, N):
            _back_item(sig, x, y, refs, sc, hints, ctx)
    if alias_back:
        for s in range(N):
            if sig[s].k == 'id' and Vl(s) in ('select', 'returning') and s not in ins_select:
                a, b = _list_span(sig, s)
                for x, y in _split(sig, a, b):
                    _back_item(sig, x, y, refs, sc, hints, ctx)
    return ''.join((''.join(t.pre) + t.v + ''.join(t.suf)) if t.k not in ('ws', 'cmt') else t.v for t in toks)


def _unqualified(sc, b, lw, body, alias_back, ctx, w, default=None):
    """이름만 쓴 컬럼: 그 블록 FROM 의 우리 테이블에 있으면 그 대응. 서브쿼리 · CTE 출처뿐이면 그대로"""
    for x in sc.chain(b):
        srcs = sc.sources(x)
        if not srcs:
            continue
        cands = {TCOLS[k][lw] for k in srcs if k in TCOLS and lw in TCOLS[k]}
        if len(cands) == 1:
            return cands.pop()
        if len(cands) > 1:
            ctx.warn.append(f'{w}: 테이블 여럿에서 뜻이 다름 {cands}'); return None
        if SUBQ in srcs:
            return GCOL1.get(lw) if (body or not alias_back) else None
        if all(k.startswith(('EXT:', 'FUNC:')) for k in srcs):
            return None
        break
    for x in sc.chain(b):                 # FROM 이 없는 INSERT ... ON CONFLICT DO UPDATE SET 의 대상 테이블 컬럼
        if not sc.sources(x) and sc.instgt.get(x) in TCOLS and lw in TCOLS[sc.instgt[x]]:
            return TCOLS[sc.instgt[x]][lw]
    if body:
        if lw in AMBIG:
            ctx.warn.append(f'{w}: 뜻이 둘 — 직접 확인')
        return GCOL1.get(lw)
    if default in TCOLS and not any(sc.sources(x) for x in sc.chain(b)):
        return TCOLS[default].get(lw)
    if lw in GCOL1:
        ctx.warn.append(f'{w}: 출처 테이블을 못 찾아 그대로 둠')
    return None


def _set_clause(sig, k, key, target, tgt, wspans):
    N = len(sig); e = k + 1; d = 0
    while e < N:
        v = sig[e].v.lower()
        if v in ('(', '['):
            d += 1
        elif v in (')', ']'):
            if d == 0:
                break
            d -= 1
        elif d == 0 and (v == ';' or (sig[e].k == 'id' and v in ('from', 'where', 'returning', 'on', 'insert', 'update', 'delete', 'select'))):
            break
        e += 1
    for a, b in _split(sig, k + 1, e):
        if b - a >= 3 and sig[a].k == 'id' and sig[a + 1].v == '=':
            target.add(a); tgt[a] = key
            c = sig[a].v
            if c in GCONV and key in TCOLS:
                wspans.append((a + 2, b, GCONV[c]))
    return e


def _back_item(sig, x, y, refs, sc, hints, ctx):
    n = y - x
    b = sig[x].blk
    if n == 1 and sig[x].v == '*':
        srcs = [t for t in sc.sources(b)]
        if len(srcs) == 1 and srcs[0] in TCOLS:
            sig[x].v = _expand(None, srcs[0])
        elif any(s in TCOLS for s in srcs):
            ctx.warn.append('SELECT * 펼치기 실패 (테이블 여럿)')
        return
    if n == 3 and sig[x + 1].v == '.' and sig[x + 2].v == '*':
        key, _ = sc.resolve(sig[x].v, b)
        if key is None:
            key = hints.get(sig[x].v)
        if key in TCOLS:
            sig[x].v = _expand(sig[x].v, key); sig[x + 1].v = ''; sig[x + 2].v = ''
        elif key is None:
            ctx.warn.append(f'{sig[x].v}.* 펼치기 실패 (출처 모름)')
        return
    last = y - 1
    if last in refs and refs[last][0] == x:
        old, new, conv = refs[last][1], refs[last][2], refs[last][3]
        if old != new or conv:
            sig[last].suf.append(' ' + old)


def _expand(q, key):
    cols = ORDER.get(key) or list(TCOLS[key])
    p = (q + '.') if q else ''
    out = []
    for o in cols:
        if f'{key}.{o}' in DROPPED:
            continue
        n = TCOLS[key].get(o, o)
        conv = GCONV.get(o, '')
        expr = f'{p}{n}'
        if conv:
            expr = RD[conv][0] + expr + RD[conv][1]
        out.append(expr + (f' {o}' if (n != o or conv) else ''))
    return ', '.join(out)


if __name__ == '__main__':
    import sys
    c = Ctx()
    print(rewrite(sys.stdin.read(), c, alias_back='--back' in sys.argv, body='--body' in sys.argv))
    for w in c.warn:
        print('WARN', w, file=sys.stderr)

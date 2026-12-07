import csv,re,json,sys,collections
from gen import parse, WORD, ORG, TERM, abbr_of
COLS={ (r['schema_nm'],r['table_nm'],r['column_nm']):r for r in csv.DictReader(open(__import__('os').environ.get('COLS_CSV','/mnt/user-data/uploads/hdp-proto/data/db/컬럼목록_261203.csv'),encoding='utf-8-sig'))}
STATS={}
if __import__('os').environ.get('STATS_CSV'):
    for r in csv.DictReader(open(__import__('os').environ['STATS_CSV'],encoding='utf-8-sig')): STATS[(r['schema_nm'],r['table_nm'],r['column_nm'])]=r
REFS=json.load(open('refs.json')) if __import__('os').path.exists('refs.json') else {}
NM=[5,20,40,80,100,200,256,300]
def vlen(t):
    m=re.search(r'\((\d+)',t); return int(m.group(1)) if m else None
def domain(words, typ, std_dom, maxlen):
    last=words[-1]
    """반환: (도메인명, 물리 타입, 기관도메인 여부, 메모)"""
    if typ.startswith('jsonb') or typ=='json': return ('JSON내용','jsonb',True,'')
    if typ.endswith('[]') and last=='벡터': return ('벡터','real[]',True,'')
    if typ.endswith('[]') or last=='목록': return ('목록',typ,True,'')
    if std_dom:
        if std_dom.startswith('일련번호'): return (std_dom,'bigint',False,'')
        if std_dom=='내용V4000' and typ=='text' and maxlen and int(maxlen)>4000: return ('내용T','text',True,f'최대 {maxlen}자 — 4000 초과')
        return (std_dom, phys(std_dom), False, '')
    L=vlen(typ)
    if last=='일련번호': return ('일련번호N10','bigint',False,'')
    if last=='일시': return ('연월일시분초D','timestamp',False,'')
    if last=='일자': return ('연월일C8','char(8)',False,'date → 문자 8자리(YYYYMMDD)')
    if last=='연도': return ('연도C4','char(4)',False,'' if typ.startswith('char') else '정수 → 문자 4자리(YYYY)')
    if last=='여부': return ('여부C1','char(1)',False,'' if typ.startswith('char') else 'boolean → Y/N')
    if last=='코드' or last.endswith('코드'):
        n=L or 20
        return (f'코드V{n}',f'varchar({n})',True,'')
    if last in ('명','제목') or last.endswith('명'):
        need=max(L or 0, maxlen or 0) or 200
        pick=next((x for x in NM if x>=need),None)
        if pick: return (f'명V{pick}',f'varchar({pick})',False,'')
        return ('내용V1000','varchar(1000)',False,f'명V300 초과(현재 {need}) → 내용으로')
    if last=='내용' or last.endswith('내용') or WORD.get(last,{}).get('공통표준도메인분류명')=='내용':
        if typ=='text':
            if maxlen is not None and int(maxlen)>4000: return ('내용T','text',True,f'최대 {maxlen}자 — 4000 초과')
            return ('내용V4000','varchar(4000)',False,'' if maxlen is not None else 'text → 4000자 (통계로 최대 길이 확인)')
        n=L or 4000; pick=next((x for x in (1000,2000,4000) if x>=n),4000)
        return (f'내용V{pick}',f'varchar({pick})',False,'')
    if last=='번호':
        need=max(L or 0, maxlen or 0) or 50
        pick=next((x for x in (3,4,5,6,8,10,14,15,17,20,25,50,64,88,100) if x>=need),None)
        return (f'번호V{pick or 100}',f'varchar({pick or 100})',False,'' if pick else f'100자 초과({need})')
    if last=='순서': return ('순서N10','integer',False,'')
    if last in ('수','건수','조회수','점수','용량') or WORD.get(last,{}).get('공통표준도메인분류명')=='수':
        if typ.startswith('numeric(') : 
            p,s_=re.findall(r'\d+',typ)[:2]; return (f'수N{p},{s_}',typ,False,'')
        if typ=='bigint' or typ=='numeric': return ('수N14','bigint',False,'' if typ=='bigint' else 'numeric → 정수')
        return ('수N7','integer',False,'')
    if last=='비율': return ('비율N12,9','numeric(12,9)',False,'')
    if last=='주소': return ('주소V2000','varchar(2000)',False,'')
    if last=='아이디': return ('명V20','varchar(20)',False,'아이디(ID) — 20자 넘는 값 있는지 확인')
    if last=='밀리초': return ('수N10','integer',True,'밀리초 수 (기관: 시분초 대신)')
    return ('?','?',False,'분류어 확인 필요')
def phys(d):
    m=re.match(r'(.+?)([CVND])(\d+)?(?:,(\d+))?$',d)
    if d=='연월일시분초D': return 'timestamp'
    if not m: return '?'
    k,n,s_=m.group(2),m.group(3),m.group(4)
    if k=='C': return f'char({n})'
    if k=='V': return f'varchar({n})'
    if k=='N':
        n=int(n)
        if s_: return f'numeric({n},{s_})'
        return 'integer' if n<=9 else ('bigint' if n<=18 else f'numeric({n})')
    return '?'
def cand(dele,empty,refs,rows,kind):
    """삭제 후보 단계: 1 강함(값 없음 + 코드에서 안 씀) / 2 검토(값만 없음 · 값은 있는데 코드에서 안 씀 · 설계상 의문) / 빈칸"""
    if kind=='VIEW': return ''
    if rows=='0': return ''            # 빈 테이블은 테이블 시트에서 판단
    if empty and refs==0: return '1 강함'
    if empty or refs==0 or dele: return '2 검토'
    return ''
NMV=[5,20,40,80,100,200,256,300]
def fixlen(x):
    """실제 최대 길이가 새 길이보다 길면 같은 분류에서 한 단계 큰 도메인으로. 값이 없으면 '통계로 확인' 메모를 정리"""
    dom,pt,ml=x[8],x[9],(int(x[14]) if str(x[14]).isdigit() else None)
    memo=[p for p in x[17].split('; ') if p]
    if x[12]=='0' or x[11]=='0':
        memo=[('값 없음 — 길이 줄여도 영향 없음' if '통계로 확인' in p else p) for p in memo if not p.startswith('text → 4000자')]
    nl=vlen(pt)
    if ml and nl and ml>nl and pt.startswith('varchar'):
        if dom.startswith('명V'):
            k=next((n for n in NMV if n>=ml),None)
            dom,pt=(f'명V{k}',f'varchar({k})') if k else ('내용V1000','varchar(1000)')
        elif dom.startswith('내용V'):
            k=next((n for n in (1000,2000,4000) if n>=ml),None)
            dom,pt=(f'내용V{k}',f'varchar({k})') if k else ('내용T','text')
        memo=[p for p in memo if not p.startswith('실제 최대')]+[f'실제 최대 {ml}자 → {dom}']
        x[8],x[9]=dom,pt
        typ=x[3]; x[10]='' if (vlen(typ)==vlen(pt) and typ.startswith('character varying') and pt.startswith('varchar')) or typ==pt else '바뀜'
    x[17]='; '.join(memo)
def run():
    sch,tabs=parse()
    smap={a:(b,c) for a,b,c in sch}
    out_t,out_c=[],[]
    for t in tabs:
        s=t['s']; ns=smap[s][0]
        if t['ko'].startswith('('):
            tnew=t['t']
        else:
            w=[x for x in t['ko'].split() if x!='뷰']
            tnew,_=abbr_of(w); tnew=tnew.lower()
            if t['ko'].endswith('뷰'): tnew='v_'+tnew
        kind=COLS.get((s,t['t'],t['cols'][0]['c']),{}).get('kind','TABLE')
        out_t.append([s,t['t'],kind,ns,tnew,t['ko'], (COLS.get((s,t['t'],t['cols'][0]['c']),{}).get('table_comment') or '')[:120]])
        names=collections.Counter()
        for c in t['cols']:
            r=COLS.get((s,t['t'],c['c']))
            typ=(r or {}).get('data_type','(목록에 없음)')
            st=STATS.get((s,t['t'],c['c']),{})
            if c['ko'].startswith('('):
                new,dom,ptyp,org,memo,stdflag=c['c'],'(그대로)',typ,False,'',''
            else:
                words=c['ko'].split(); joined=''.join(words)
                if joined in TERM:
                    tt=TERM[joined]; new=tt['공통표준용어영문약어명']; stdflag='표준용어'
                    dom,ptyp,org,memo=domain(words,typ,tt['공통표준도메인명'] if not (typ.startswith('json') or typ.endswith('[]')) else None,(int(st['max_len']) if st.get('max_len') not in (None,'') else None))
                else:
                    new,unk=abbr_of(words); stdflag='단어 조합' if not any(w in ORG for w in words) else '기관 단어 포함'
                    dom,ptyp,org,memo=domain(words,typ,None,(int(st['max_len']) if st.get('max_len') not in (None,'') else None))
                new=new.lower()
            names[new]+=1
            chg='' if ptyp in (typ,'(그대로)') else ('바뀜' if ptyp!='?' else '?')
            if typ.startswith('character varying') and ptyp.startswith('varchar') and vlen(typ)==vlen(ptyp): chg=''
            if typ=='timestamp without time zone' and ptyp=='timestamp': chg=''
            ol,nl=vlen(typ),vlen(ptyp)
            ml=int(st['max_len']) if st.get('max_len') not in (None,'') else None
            if (typ=='text' or (ol and nl and nl<ol)) and ptyp.startswith(('varchar','char')):
                if ml is not None and nl and ml>nl: memo=(memo+'; ' if memo else '')+f'실제 최대 {ml}자 > {nl}자 — 길이 늘리거나 내용 도메인으로'
                elif ml is None: memo=(memo+'; ' if memo else '')+f'길이 줄어듦({ol or "text"}→{nl}) — 통계로 확인'
            rows=st.get('rows',''); nn=st.get('non_null','')
            empty = (rows not in ('','0') and nn=='0')
            refs=REFS.get(f"{s}.{t['t']}.{c['c']}")
            out_c.append([s,t['t'],c['c'],typ,(r or {}).get('column_comment','') or '',c['ko'],new,stdflag,dom,ptyp,chg,
                          rows,nn,st.get('distinct',''),st.get('max_len',''),refs if refs is not None else '',
                          cand(c['del'],empty,refs,rows,kind), '; '.join(x for x in [c['note'],memo,'값 모두 비어 있음' if empty else '','코드에서 안 씀' if refs==0 else '', (f'설계상 삭제 검토 — 코드 {refs}곳에서 씀' if c['del'] and refs else '')] if x)])
            if kind=='VIEW':
                x=out_c[-1]; x[8]='(원본 따라감)'; x[9]='(원본 따라감)'; x[10]=''; x[17]='; '.join(p for p in x[17].split('; ') if '길이' not in p and '최대' not in p and '확인' not in p)
            else: fixlen(out_c[-1])
        dup=[k for k,v in names.items() if v>1]
        if dup: print('중복 이름',s,t['t'],dup)
    return sch,out_t,out_c
if __name__=='__main__':
    sch,ot,oc=run()
    print(len(ot),len(oc))
    print(collections.Counter(r[7] for r in oc)); print(collections.Counter(r[8] for r in oc).most_common(40))
    for r in oc:
        if r[8]=='?' or '?' in r[6]: print('??',r[:10])

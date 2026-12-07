import json,re,csv,collections
S=json.load(open('std.json',encoding='utf-8'))
TERM={t['공통표준용어명']:t for t in S['T']}
WORD={w['공통표준단어명']:w for w in S['W'] if '폐기' not in w['개정구분명(폐기 또는 변경)']}
ORG={}  # 기관 표준 단어 (공통표준에 없음): 한글 -> (약어, 영문, 설명)
for ln in open('org_words.txt',encoding='utf-8'):
    ln=ln.strip()
    if not ln or ln.startswith('#'): continue
    k,ab,en,desc=[x.strip() for x in ln.split('|')]
    ORG[k]=(ab,en,desc)
def parse():
    sch,tabs=[],[]; cur=None
    for ln in open('spec.txt',encoding='utf-8'):
        ln=ln.rstrip('\n')
        if not ln.strip() or ln.startswith('#   ') or ln.startswith('# DB') or ln.startswith('#   '): continue
        if ln.startswith('@ '):
            a,b=ln[2:].split('=',1); new,ko=[x.strip() for x in b.split('|')]; sch.append((a.strip(),new,ko)); continue
        if ln.startswith('# '):
            a,b=ln[2:].split('=',1); s,t=a.strip().split('.'); cur={'s':s,'t':t,'ko':b.strip(),'cols':[]}; tabs.append(cur); continue
        if '=' in ln and cur:
            a,b=ln.split('=',1); note=''
            if '~' in b: b,note=b.split('~',1)
            dele=b.strip().endswith('!'); b=b.replace('!','').strip()
            cur['cols'].append({'c':a.strip(),'ko':b,'note':note.strip(),'del':dele})
    return sch,tabs
def abbr_of(words):
    out,unk=[],[]
    for w in words:
        if w in WORD: out.append(WORD[w]['공통표준단어영문약어명'])
        elif w in ORG: out.append(ORG[w][0])
        else: out.append('?'+w); unk.append(w)
    return '_'.join(out),unk
if __name__=='__main__':
    sch,tabs=parse()
    unk=collections.Counter()
    for t in tabs:
        for w in t['ko'].split(): 
            if w not in WORD and w not in ORG and not w.startswith('('): unk[w]+=1
        for c in t['cols']:
            if c['ko'].startswith('('): continue
            if c['ko'].replace(' ','') in TERM: continue
            for w in c['ko'].split():
                if w not in WORD and w not in ORG: unk[w]+=1
    print(len(tabs),'tables', sum(len(t['cols']) for t in tabs),'cols')
    print(unk.most_common())

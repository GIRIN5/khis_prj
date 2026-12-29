"""연구자 명단 만들기 — 의정원 R-10(동일인 판정) · R-11(동명이인 판정 규칙)을 그대로 (11/19)

실행 (hdp-proto 폴더):
  .\\.venv\\Scripts\\python -m batch.papers.researchers            미리보기 — 몇 명이 나오는지 · 확인할 사례 엑셀 (DB 그대로)
  .\\.venv\\Scripts\\python -m batch.papers.researchers --apply    rsch.researcher 를 다시 만들고 저자 행(document_author)에 연구자 연결
  옵션 --approved : 판정 '확인' + 승인된 논문만 (기본은 판정 '확인'인 논문 전체 — 승인 전이라도 명단은 만들어 둠)
  .\.venv\Scripts\python -m batch.papers.researchers --import data\\papers_work\\researcher\\연구자_확인목록_YYMMDD.xlsx
                    확인 목록의 '같은 사람 묶음' 번호를 사람 판정 규칙으로 넣기 → 그다음 --apply

순서
  0. 저자 채우기: PubMed 논문 중 저자 행이 없는 문서 → PubMed 원본(pmd.pmd_author)에서 복사 (이름 · 약칭 · ORCID · 첫 소속)
  1. 대상: 판정 '확인'인 (데이터셋, 논문) 연결이 하나라도 있는 논문의 저자. 연구단 · 컨소시엄 같은 단체 저자는 뺌
  2. 같은 사람 판정 (12/29 개편 — 위에서부터 차례로, 정해지면 끝)
       ① 이름이 다르면 다른 사람. ORCID 가 같을 때는 표기 차이(국문 · 영문, 순서, 이니셜, 철자)까지 같은 이름으로 봄
       ② 둘 다 ORCID 가 있으면 번호가 같을 때만 같은 사람. 한 번호가 전혀 다른 이름에 붙으면 가장 많이 쓴 이름의 것으로 보고 나머지는 무시
       ③ 소속이 같으면 같은 사람 (병원은 소속 대학으로). 소속을 모르면 그 이름의 소속이 하나뿐일 때만
       ④ 공저자가 1명이라도 겹치면 같은 사람 (겹치는 수가 많은 쪽부터). 번호가 서로 다르면 합치지 않음
       ⑤ 번호가 달라도 이름 · 소속이 같고, 이메일이 같거나 학과가 같으면서 공저자가 3명 이상(20% 이상) 겹치면 같은 사람 (한 사람이 번호를 둘 이상 쓴 경우)
     검증(ORCID 절반을 가리고 비교): 다른 사람이 섞인 묶음 180 → 75, 쪼개진 사람 100 → 48
  3. 사람이 직접 한 판정(hdp.rsch_rscr_rul)이 최우선. 프로그램이 넣은 판정(MACHINE)은 쓰지 않음
  4. 같은 이름이 둘 이상으로 나뉘면 연구자키에 '-ORCID끝4자리', ORCID 가 없으면 '-소속'
결과: data/papers_work/researcher/연구자_확인목록_YYMMDD.xlsx — 같은 이름이 여러 연구자로 나뉜 사례 전체 (논문 수 많은 순 · 기존 사람 판정도 함께 보여 줌)
"""
import difflib
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from backend.core import config

OUT = config.ROOT / "data" / "papers_work" / "researcher"
GROUP = re.compile(r"consortium|investigators|study group|working group|collaborat|committee|network|society|association|team\b|"
                   r"연구단|위원회|컨소시엄|연구회|학회|협의체", re.I)
# 기관 계열 (C-10): 병원 → 소속 대학 · 개편 기관 → 현재 이름 · 같은 기관 다른 표기 → 하나로
FAMILY = [
    (r"yonsei|severance|연세대|세브란스", "연세대학교"), (r"seoul national university|서울대", "서울대학교"),
    (r"korea university|고려대", "고려대학교"), (r"sungkyunkwan|samsung medical|kangbuk samsung|samsung changwon|성균관|삼성서울|강북삼성|삼성창원", "성균관대학교"),
    (r"university of ulsan|asan medical|gangneung asan|ulsan university|울산대|아산병원|아산의료원", "울산대학교"),
    (r"catholic university of korea|st\.? mary|가톨릭대|성모병원", "가톨릭대학교"), (r"kyung ?hee|경희대", "경희대학교"),
    (r"hanyang|한양대", "한양대학교"), (r"chung-?ang|중앙대", "중앙대학교"), (r"ewha|이화여|이대", "이화여자대학교"),
    (r"ajou|아주대", "아주대학교"), (r"inha|인하대", "인하대학교"), (r"hallym|sacred heart|한림대|성심병원", "한림대학교"),
    (r"konkuk|건국대", "건국대학교"), (r"kyungpook|경북대", "경북대학교"), (r"pusan national|부산대", "부산대학교"),
    (r"chonnam|전남대", "전남대학교"), (r"chungnam|충남대", "충남대학교"), (r"chungbuk|충북대", "충북대학교"),
    (r"jeonbuk|chonbuk|전북대", "전북대학교"), (r"kangwon|강원대", "강원대학교"), (r"gachon|gil medical|가천대|길병원", "가천대학교"),
    (r"soonchunhyang|순천향", "순천향대학교"), (r"inje|paik|인제대|백병원", "인제대학교"), (r"keimyung|dongsan|계명대|동산", "계명대학교"),
    (r"dong-?a university|동아대", "동아대학교"), (r"yeungnam|영남대", "영남대학교"), (r"wonkwang|원광대", "원광대학교"),
    (r"chosun|조선대", "조선대학교"), (r"eulji|을지대", "을지대학교"), (r"\bcha\b|cha university|cha bundang|차의과", "차의과학대학교"),
    (r"konyang|건양대", "건양대학교"), (r"dongguk|동국대", "동국대학교"), (r"soongsil|숭실대", "숭실대학교"), (r"korea advanced institute|kaist", "KAIST"),
    (r"disease control|kdca|질병관리|국립보건연구원|national institute of health", "질병관리청"), (r"national cancer center|국립암센터", "국립암센터"),
    (r"national health insurance service|국민건강보험|ilsan hospital|일산병원", "국민건강보험공단"),
    (r"health insurance review|hira|건강보험심사평가원", "건강보험심사평가원"), (r"national medical center|국립중앙의료원", "국립중앙의료원"),
    (r"korea institute for health and social|kihasa|한국보건사회연구원", "한국보건사회연구원"),
]
FAMILY = [(re.compile(p, re.I), f) for p, f in FAMILY]


GENERIC = re.compile(r"^(the)?(graduate|college|school|department|faculty|division|institute|research|center|centre|medical|hospital|public|health|of|and|for|medicine|nursing|"
                     r"pharmacy|dentistry|sciences?|korean|oriental|clinical|biomedical|preventive|university|the|in|dental|data|statistics)+$")
ORCID_RE = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")


def norm_name(n):
    n = (n or "").strip()
    return re.sub(r"\s+", "", n) if re.search(r"[가-힣]", n) else re.sub(r"[^0-9a-z]", "", n.lower())


def family(aff):
    """소속 → 비교용 키"""
    return org(aff)[0]


def org(aff):
    """소속 → (비교용 키, 화면에 보일 이름). 국문 기관은 둘이 같고, 영문은 원문 표기 그대로 보여 줌 (12/29)"""
    a = aff or ""
    for rx, f in FAMILY:
        if rx.search(a):
            return f, f
    m = re.search(r"([가-힣]{2,}(?:대학교|대학|병원|의료원|연구원|센터|공단|청|처|원))", a)
    if m:
        return m.group(1), m.group(1)
    segs = [x.strip() for x in re.split(r"[,;]", a)]           # 대학 → 병원 → 그 밖 순. '간호대학'처럼 어디인지 알 수 없는 이름은 건너뜀 (12/29)
    for rx in ("universit", "hospital|medical center", r"institute|center|centre|agency|service|ministry|corporation|company|association|foundation|inc\b|college|school"):
        for seg in segs:
            k = re.sub(r"[^0-9a-z]", "", seg.lower())[:40]
            if re.search(rx, seg, re.I) and len(k) > 3 and not GENERIC.match(k):
                return k, re.sub(r"^(from |and |\d+ ?)+", "", re.sub(r"\S+@\S+", "", seg), flags=re.I).strip(" .")[:100]
    return None, None


KO = re.compile(r"[가-힣]")
# 사람이 아니라 프로그램이 넣은 판정 — 쓰지 않음 (12/29 개편)
MACHINE = {"규칙 적용(Claude)", "자동", "자동 제안", "Claude 1차 (검토 필요)"}


def _tok(s): return [x for x in (re.sub(r"[^a-z]","",t.lower()) for t in re.split(r"[\s\-‐‑–,.]+",s or "")) if x]
def same_person_name(a,b):
    """ORCID 가 같을 때만 쓰는 느슨한 비교 — 순서 · 이니셜 · 철자 차이까지 같은 이름으로 봄 (영문)"""
    A,B=_tok(a),_tok(b)
    if not A or not B: return False
    if sorted("".join(A))==sorted("".join(B)): return True
    for sx in (A[-1],A[0]):
        for sy in (B[-1],B[0]):
            if sx!=sy: continue
            r=A[:-1] if sx==A[-1] else A[1:]; q=B[:-1] if sy==B[-1] else B[1:]
            rr,qq="".join(r),"".join(q); i,j="".join(t[0] for t in r),"".join(t[0] for t in q)
            if rr==i or qq==j:                       # 한쪽이 이니셜: 앞 글자가 맞아야 함
                if i[:1]==j[:1]: return True
                continue
            if difflib.SequenceMatcher(None,rr,qq).ratio()>=.7: return True
    return difflib.SequenceMatcher(None,"".join(sorted(A)),"".join(sorted(B))).ratio()>=.85
def trace(aff):
    """소속 글에서 (이메일, 학과) — ORCID 가 달라도 같은 사람인지 볼 때만 씀"""
    a = aff or ""
    mail = {m.lower().rstrip(".") for m in re.findall(r"[\w.\-]+@[\w\-]+(?:\.[\w\-]+)+", a)}
    dept = {re.sub(r"[^a-z가-힣]", "", x.lower()) for x in re.split(r"[,;]", a) if re.search(r"department|division|학과|교실", x, re.I)} - {""}
    return mail, dept


def group(rows,use_co=True,hub=0,min_co=1):
    """rows: k(이름 표기) n(이름) e(영문명) o(ORCID) f(소속) d(논문). 반환: 행 번호 목록들, 무시한 ORCID 행 수"""
    co=defaultdict(set); cnt=Counter()
    for r in rows: co[r["d"]].add(r["k"])
    for v in co.values(): cnt.update(v)
    if hub: co={d:{x for x in v if cnt[x]<=hub} for d,v in co.items()}
    byo=defaultdict(lambda:defaultdict(list))
    for i,r in enumerate(rows):
        if r["o"] and ORCID_RE.match(r["o"]): byo[r["o"]][r["k"]].append(i)
    G=[]; done=set(); bad=0
    def new(ix,o):
        G.append({"i":list(ix),"o":o,"d":{rows[i]["d"] for i in ix},"f":{rows[i]["f"] for i in ix}-{None},"k":{rows[i]["k"] for i in ix}}); return len(G)-1
    for o,v in sorted(byo.items()):
        forms={k:{x for i in ix for x in (rows[i]["n"],rows[i]["e"]) if x and not KO.search(x)} for k,ix in v.items()}
        left=sorted(v,key=lambda k:(-len(v[k]),k)); cl=[]
        while left:
            c=[left.pop(0)]
            for k in list(left):
                if any(same_person_name(a,b) for q in c for a in forms[q] for b in forms[k]): c.append(k); left.remove(k)
            cl.append(c)
        cl.sort(key=lambda c:-sum(len(v[k]) for k in c)); n=[sum(len(v[k]) for k in c) for c in cl]
        if len(cl)>1 and n[0]==n[1]: bad+=sum(n); continue              # 누구 번호인지 알 수 없음 → 아무에게도 안 씀
        ix=[i for k in cl[0] for i in v[k]]; bad+=sum(n[1:]); new(ix,o); done.update(ix)
    names=defaultdict(set)
    for g,x in enumerate(G):
        for k in x["k"]: names[k].add(g)
    rest=defaultdict(list)
    for i,r in enumerate(rows):
        if i not in done: rest[r["k"]].append(i)
    alive=[True]*len(G)
    def merge(a,b):                                                       # b 를 a 로
        x,y=G[a],G[b]; x["i"]+=y["i"]; x["o"]=x["o"] or y["o"]
        for k in "dfk": x[k]|=y[k]
        for k in y["k"]: names[k].discard(b); names[k].add(a)
        alive[b]=False
    def shared(a,b):
        x,y=G[a],G[b]; me=x["k"]|y["k"]
        A=set().union(*(co[d] for d in x["d"])); B=set().union(*(co[d] for d in y["d"])); return len((A&B)-me)
    for k,ix in sorted(rest.items()):
        og=sorted(names[k]); fams=set().union(*(G[g]["f"] for g in og)) if og else set(); fams|={rows[i]["f"] for i in ix}-{None}
        sub=defaultdict(list); lone=len(fams)<=1 and len(og)<=1; anyf=next(iter(fams),None)
        for i in ix:
            f=rows[i]["f"] or (anyf if lone else None); sub[f if f or lone else ("?",i)].append(i)
        for f,jx in sorted(sub.items(),key=lambda x:str(x[0])):
            b=new(jx,None); alive.append(True)
            hit=[g for g in og if lone or (f in G[g]["f"])] if not isinstance(f,tuple) else []
            if len(hit)>1:
                s=sorted(((shared(g,b),g) for g in hit),reverse=True); hit=[s[0][1]] if s[0][0]>s[1][0] else []
            for q in G[b]["k"]: names[q].add(b)
            if hit: merge(hit[0],b)
    if use_co:
        for k in sorted(names):
            while True:
                L=sorted(g for g in names[k] if alive[g]); best=(0,0,0)
                if len(L)<2: break
                C={g:set().union(*(co[d] for d in G[g]["d"])) for g in L}
                for x in range(len(L)):
                    for y in range(x+1,len(L)):
                        a,b=L[x],L[y]
                        if G[a]["o"] and G[b]["o"] or G[a]["d"]&G[b]["d"]: continue
                        n=len((C[a]&C[b])-G[a]["k"]-G[b]["k"])
                        if n>=min_co and n>best[0]: best=(n,a,b)
                if not best[0]: break
                _,a,b=best
                if G[b]["o"] and not G[a]["o"]: a,b=b,a
                merge(a,b)
    # 번호가 달라도 같은 사람: 이름 · 소속이 같고, 이메일이 같거나 (학과가 같고 공저자가 3명 이상 · 20% 이상 겹침). 한 논문에 같이 나오면 다른 사람
    tr = {}
    for k in sorted(names):
        while True:
            L = sorted((g for g in names[k] if alive[g] and G[g]["o"]), key=lambda g: (-len(G[g]["d"]), g)); hit = None
            for x in range(len(L)):
                for y in range(x + 1, len(L)):
                    a, b = L[x], L[y]
                    if hit or not G[a]["f"] & G[b]["f"] or G[a]["d"] & G[b]["d"]:
                        continue
                    for g in (a, b):
                        t = [trace(rows[i].get("a")) for i in G[g]["i"]]
                        tr[g] = (set().union(*(m for m, _ in t)), set().union(*(p for _, p in t)))
                    n = shared(a, b); small = len(set().union(*(co[d] for d in G[b]["d"])) - G[b]["k"]) or 1
                    if tr[a][0] & tr[b][0] or (tr[a][1] & tr[b][1] and n >= 3 and n / small >= .2):
                        hit = (a, b)
            if not hit:
                break
            merge(*hit)
    return [G[g]["i"] for g in range(len(G)) if alive[g]],[G[g]["o"] for g in range(len(G)) if alive[g]],bad


def build(rows, rules):
    """rows: dict(document_id, author_no, last_no, full_nm, eng_nm, orcid, aff). 반환: {행 키: 연구자키}, 여러 명으로 나뉜 이름, 적용한 사람 판정, 대상 못 찾은 판정, 무시한 ORCID 행"""
    for r in rows:
        r["nk"], r["fam"] = norm_name(r["full_nm"]), family(r["aff"])
        o = (r["orcid"] or "").strip().upper()
        r["orcid"] = o if ORCID_RE.match(o) else None          # 형식이 깨진 ORCID(자리 빠짐 등)는 없는 것으로
    use = [r for r in rows if r["nk"]]
    gs, orc, bad = group([{"k": r["nk"], "n": r["full_nm"], "e": r.get("eng_nm"), "o": r["orcid"], "f": r["fam"], "d": r["document_id"], "a": r["aff"]} for r in use])
    main_nk = [Counter(use[i]["nk"] for i in g).most_common(1)[0][0] for g in gs]
    many, seen, key = Counter(main_nk), set(), []
    for g, o, nk in zip(gs, orc, main_nk):
        fam = Counter(use[i]["fam"] for i in g if use[i]["fam"]).most_common(1)
        k = nk if many[nk] == 1 else f"{nk}-{o[-4:]}" if o else f"{nk}-{re.sub(r'[^0-9a-z가-힣]', '', (fam[0][0] if fam else '기관미상').lower())}"
        k, n = k[:90], 1
        while (k if n == 1 else f"{k}-{n}") in seen:
            n += 1
        k = k if n == 1 else f"{k}-{n}"
        seen.add(k); key.append(k)
        for i in g:                                            # 묶음과 다른 번호는 잘못 붙은 것 → 연구자 ORCID 로 쓰지 않음
            use[i]["orcid"] = o if use[i]["orcid"] == o else None
    assign = {(use[i]["document_id"], use[i]["author_no"]): k for g, k in zip(gs, key) for i in g}
    applied, missing = Counter(), 0
    for u in rules:                                            # 사람 판정이 최우선
        if u.get("judge") in MACHINE:
            continue
        t = [x for x in (u["target_keys"] or []) if x in seen] or [x for x in [u["researcher_tag"]] if x in seen]
        if not t or u["decision_cd"] == "다른 사람":
            missing += u["decision_cd"] != "다른 사람"; continue
        if u["rule_kind_cd"] == "보정":
            for (d, a) in [(r["document_id"], r["author_no"]) for r in use if r["nk"] == norm_name(u["full_nm"])
                           and (u["document_id"] is None or r["document_id"] == u["document_id"])]:
                assign[(d, a)] = t[0]; applied["보정"] += 1
        else:
            for x, k in list(assign.items()):
                if k in t:
                    assign[x] = t[0]
            applied["같은 사람"] += 1
    by, cases = defaultdict(lambda: defaultdict(list)), []
    for r in use:
        by[r["nk"]][assign[(r["document_id"], r["author_no"])]].append(r)
    for nk, ks in by.items():
        if len(ks) > 1:
            cases.append(("나뉨", next(iter(ks.values()))[0]["full_nm"], nk, {
                k: (len({r["document_id"] for r in rs}), next((r["orcid"] for r in rs if r["orcid"]), "") or "",
                    ", ".join(f for f, _ in Counter(r["fam"] for r in rs if r["fam"]).most_common(2)),
                    (Counter(r["aff"] for r in rs if r["aff"]).most_common(1) or [("", 0)])[0][0][:150]) for k, rs in ks.items()}))
    return assign, cases, applied, missing, bad


def keep_ids(per):
    """새 묶음 → 지금 연구자 번호(rscr_sn). 겹치는 저자 행이 많은 순으로 하나씩 — 주소 · 저장된 대화에 든 번호가 바뀌지 않게 (12/29)"""
    ov = sorted(((n, -p, k) for k, rs in per.items() for p, n in Counter(r["prev"] for r in rs if r.get("prev")).items()), reverse=True)
    used, out = set(), {}
    for _, p, k in ov:
        if k not in out and -p not in used:
            out[k] = -p; used.add(-p)
    return out


def person(k, rs):
    """묶음 하나 → 연구자 행 값"""
    orc = Counter(r["orcid"] for r in rs if r["orcid"]).most_common(1)
    ko = [r["full_nm"] for r in rs if KO.search(r["full_nm"])]                 # 국문 이름이 있으면 국문으로 보여 줌
    lab = defaultdict(Counter)
    for r in rs:
        if r["fam"]:
            lab[r["fam"]][org(r["aff"])[1]] += 1
    orgs = [lab[f].most_common(1)[0][0] for f, _ in Counter(r["fam"] for r in rs if r["fam"]).most_common(3)]
    orgs = list(dict.fromkeys(orgs))
    return {"rscr_idntf_no": k[:100], "indct_nm": Counter(ko or [r["full_nm"] for r in rs]).most_common(1)[0][0][:300], "orcid_no": orc[0][0] if orc else None,
            "main_inst_nm_list": orgs or None,
            "thss_cnt": len({r["document_id"] for r in rs}), "praut_thss_cnt": len({r["document_id"] for r in rs if r["author_no"] == 1}),
            "craut_thss_cnt": len({r["document_id"] for r in rs if r["author_no"] == r["last_no"] and r["last_no"] > 1})}


def main(apply=False, approved=False):
    dsn = config.portal_dsn() if config else __import__("os").environ["KQ_DSN"]
    with psycopg.connect(dsn, row_factory=dict_row) as c:
        q = lambda s, a=None: c.execute(s, a).fetchall()  # noqa: E731
        cond = "jgmt_cd = '확인'" + (" AND aprv_cd = '승인'" if approved else "")
        # 0) 저자 채우기 (PubMed 원본)
        if q("SELECT to_regclass('pmd.pmd_author') IS NOT NULL ok")[0]["ok"]:
            k = c.execute(f"""INSERT INTO hdp.rsch_ltrt_aut (ltrt_sn, aut_seq, whol_nm, aut_abbr_nm, orcid_no, ogdp_cn)
                SELECT d.ltrt_sn, a.seq, coalesce(nullif(trim(coalesce(a.fore_name,'') || ' ' || coalesce(a.last_name,'')), ''), a.collective),
                       nullif(trim(coalesce(a.last_name,'') || ' ' || coalesce(a.initials,'')), ''), left(a.orcid, 19), a.affiliations[1]
                FROM hdp.rsch_ltrt d JOIN pmd.pmd_author a ON a.pmid = d.src_idntf_no AND coalesce(a.role, '저자') = '저자'
                WHERE d.src_cd = 'PUBMED' AND NOT EXISTS (SELECT 1 FROM hdp.rsch_ltrt_aut x WHERE x.ltrt_sn = d.ltrt_sn)
                  AND d.ltrt_sn IN (SELECT ltrt_sn document_id FROM hdp.rsch_datst_ltrt WHERE {cond})
                ON CONFLICT DO NOTHING""").rowcount
            print(f"■ 저자 채우기 (PubMed 원본 → rsch.document_author): {k:,}행")
        else:
            print("■ 저자 채우기: pmd 없음 — 건너뜀")
        rows = q(f"""SELECT a.ltrt_sn document_id, a.aut_seq author_no, a.whol_nm full_nm, a.orcid_no orcid, a.ogdp_cn aff, a.aut_eng_nm eng_nm,
                            max(a.aut_seq) OVER (PARTITION BY a.ltrt_sn) last_no, a.rscr_sn prev, x.orcid_no prev_orcid
                     FROM hdp.rsch_ltrt_aut a LEFT JOIN hdp.rsch_rscr x USING (rscr_sn) WHERE a.ltrt_sn IN (SELECT ltrt_sn document_id FROM hdp.rsch_datst_ltrt WHERE {cond})""")
        ndoc = len({r["document_id"] for r in rows})
        rows = [r for r in rows if r["full_nm"] and not GROUP.search(r["full_nm"])]
        print(f"■ 대상: 판정 '확인'{' + 승인' if approved else ''} 논문 {ndoc:,}편 · 저자 기록 {len(rows):,}건 (단체 저자 제외)")
        rules = q("SELECT rul_se_cd rule_kind_cd, ltrt_sn document_id, whol_nm full_nm, rscr_tag_nm researcher_tag, rsn_cd reason_cd, trgt_rscr_idntf_no_list target_keys, jgmt_cd decision_cd, jdg_id judge FROM hdp.rsch_rscr_rul")
        assign, cases, applied, missing, orcid_err = build(rows, rules)
        per = defaultdict(list)
        for r in rows:
            k = assign.get((r["document_id"], r["author_no"]))
            if k:
                per[k].append(r)
        names = len({r["nk"] for r in rows})
        print(f"■ 이름 표기 {names:,}개 → 연구자 {len(per):,}명 · ORCID 있는 연구자 {sum(1 for v in per.values() if any(x['orcid'] for x in v)):,}명")
        print(f"  나뉜 이름 {len(cases):,}개 · 이름과 맞지 않아 무시한 ORCID {orcid_err:,}건 · 사람 판정 적용 {dict(applied)} · 대상 키를 못 찾은 판정 {missing:,}")
        known = defaultdict(list)                      # 이름 표기 키 → 기존 사람 판정 (의정원 연구자확인 시트 등)
        for u in rules:
            if u["researcher_tag"]:
                known[u["researcher_tag"].split("-")[0]].append(f"{u['decision_cd'] or u['rule_kind_cd']} ({u['reason_cd'] or ''})")
        new_cases = sorted(cases, key=lambda x: -sum(v[0] for v in x[3].values()))
        if apply:
            c.execute("UPDATE hdp.rsch_ltrt_aut SET rscr_sn = NULL WHERE rscr_sn IS NOT NULL")
            c.execute("DELETE FROM hdp.rsch_rscr")
            ids = keep_ids(per)
            for k, rs in sorted(per.items(), key=lambda x: x[0] not in ids):          # 쓰던 번호부터 넣고 새 연구자는 다음 번호로
                v = person(k, rs)
                col, ph = ", ".join(v), ", ".join(f"%({x})s" for x in v)
                rid = c.execute(f"INSERT INTO hdp.rsch_rscr ({col}) VALUES ({ph}) RETURNING rscr_sn" if k not in ids else
                                f"INSERT INTO hdp.rsch_rscr (rscr_sn, {col}) OVERRIDING SYSTEM VALUE VALUES (%(id)s, {ph}) RETURNING rscr_sn",
                                v | {"id": ids.get(k)}).fetchone()["rscr_sn"]
                c.execute("UPDATE hdp.rsch_ltrt_aut SET rscr_sn = %s WHERE (ltrt_sn, aut_seq) IN (SELECT * FROM unnest(%s::bigint[], %s::int[]))",
                          (rid, [r["document_id"] for r in rs], [r["author_no"] for r in rs]))
            c.commit()
            print(f"■ 반영 완료: rsch.researcher {len(per):,}명")
        else:
            c.commit()            # 저자 채우기(0번)는 그대로 둠 — 원본 복사라 미리보기에서도 안전
            print("■ 미리보기 (연구자 명단은 그대로 — 반영하려면 --apply)")
        top = sorted(per.items(), key=lambda x: -len({r['document_id'] for r in x[1]}))[:10]
        print("■ 논문 수 상위 10명: " + " · ".join(f"{Counter(r['full_nm'] for r in v).most_common(1)[0][0]}({len({r['document_id'] for r in v})})" for _, v in top))
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        OUT.mkdir(parents=True, exist_ok=True)
        wb = Workbook(); ws = wb.active; ws.title = "확인 목록"
        H = ["순위", "이름", "이름 표기 키", "이름 논문 수 합", "연구자키", "논문 수", "ORCID", "기관 계열", "대표 소속(원문)", "기존 사람 판정",
             "같은 사람 묶음", "판정자", "메모"]
        ws.append(H)
        for x in ws[1]:
            x.font = Font(bold=True); x.fill = PatternFill("solid", fgColor="D9D9D9")
        YEL = PatternFill("solid", fgColor="FFF2CC"); BAND = PatternFill("solid", fgColor="F2F2F2")
        for i, (why, nm, nk, info) in enumerate(new_cases, 1):
            items = sorted(info.items(), key=lambda x: -x[1][0])
            # 자동 제안: 같은 기관 계열 안에서 ORCID 없는 묶음 → 그 계열에서 논문이 가장 많은 ORCID 연구자에 붙임 (사람이 확인 · 수정)
            sug, lead = {}, {}
            for k, (n, o, f, _) in items:
                fam = (f or "").split(", ")[0]
                if o and fam and fam not in lead:
                    lead[fam] = k
            for k, (n, o, f, _) in items:
                fam = (f or "").split(", ")[0]
                if not o and fam in lead:
                    sug[k] = sug[lead[fam]] = sorted(lead).index(fam) + 1
            tot = sum(v[0] for v in info.values())
            for k, (n, o, f, aff) in items:
                ws.append([i, nm, nk, tot, k, n, o or "", f or "기관 미상", aff, " / ".join(known.get(nk, [])),
                           sug.get(k, ""), "자동 제안" if k in sug else "", ""])
                for x in ws[ws.max_row]:
                    x.alignment = Alignment(vertical="top", wrap_text=x.column == 9)
                    if i % 2 == 0: x.fill = BAND
                ws.cell(ws.max_row, 11).fill = YEL
        for col, w in zip("ABCDEFGHIJKLM", [6, 18, 16, 9, 30, 7, 21, 22, 60, 18, 10, 10, 30]): ws.column_dimensions[col].width = w
        ws.freeze_panes = "E2"; ws.auto_filter.ref = f"A1:M{ws.max_row}"
        g = wb.create_sheet("안내")
        for t in ["같은 이름이 여러 연구자로 나뉜 사례입니다. 이름별 논문 수가 많은 순 — 위쪽부터 보면 화면에서 눈에 띄는 중복이 먼저 정리됩니다.",
                  "같은 사람이라고 판단한 연구자키 줄에 '같은 사람 묶음' 칸에 같은 번호를 적습니다 (이름마다 1, 2 …). 번호가 없는 줄은 그대로 둡니다.",
                  "'자동 제안' = 같은 기관 계열에서 ORCID 없는 묶음을 그 계열의 대표 ORCID 연구자에 붙인 제안입니다. 맞으면 두고, 틀리면 지우거나 고칩니다.",
                  "다른 ORCID 끼리 같은 사람이면(예: 같은 학과 · 같은 연구 분야) 같은 번호를 적으면 됩니다. 판정자 칸에 이름을 적으면 기록에 남습니다.",
                  "가져오기:  .\\.venv\\Scripts\\python -m batch.papers.researchers --import data\\researcher\\(이 파일 이름)  →  그다음 --apply"]:
            g.append([t])
        g.column_dimensions["A"].width = 140
        f = OUT / f"연구자_확인목록_{date.today():%y%m%d}.xlsx"; wb.save(f)
        print(f"■ 나뉜 사례 {len(new_cases):,}건 (논문 수 많은 순 · 기존 사람 판정이 있는 것 {sum(1 for x in new_cases if x[2] in known):,}건 포함) → {f}")
    except Exception as e:  # noqa: BLE001
        print(f"  (확인 목록 엑셀 생략: {e})")


def import_rules(path, who="담당자"):
    """확인 목록 엑셀의 '같은 사람 묶음' 번호를 사람 판정 규칙(rsch.researcher_rule)으로 넣기 — 같은 이름 안에서 같은 번호 = 같은 사람"""
    from openpyxl import load_workbook
    ws = load_workbook(path, read_only=True, data_only=True)["확인 목록"]
    groups = defaultdict(list)                         # (이름 키, 번호) → [(연구자키, 논문 수, 판정자, 메모, 이름)]
    for r in list(ws.iter_rows(min_row=2, values_only=True)):
        r = list(r) + [None] * 13
        nk, key, n, num, by, memo, nm = r[2], r[4], r[5] or 0, r[10], r[11], r[12], r[1]
        if nk and key and num not in (None, ""):
            groups[(nk, str(num).strip())].append((key, n, by, memo, nm))
    dsn = config.portal_dsn() if config else __import__("os").environ["KQ_DSN"]
    n = Counter()
    with psycopg.connect(dsn, row_factory=dict_row) as c:
        for (nk, num), ks in groups.items():
            if len(ks) < 2:
                n["한 줄뿐인 묶음 (건너뜀)"] += 1; continue
            ks.sort(key=lambda x: -x[1])
            tag, targets = ks[0][0], sorted(k for k, *_ in ks)
            by = next((x[2] for x in ks if x[2]), who)
            memo = " / ".join(str(x[3]) for x in ks if x[3]) or None
            if c.execute("SELECT 1 FROM hdp.rsch_rscr_rul WHERE rscr_tag_nm = %s AND trgt_rscr_idntf_no_list = %s AND jgmt_cd = '같은 사람'",
                         (tag, targets)).fetchone():
                n["이미 있음"] += 1; continue
            c.execute("""INSERT INTO hdp.rsch_rscr_rul (rul_se_cd, whol_nm, rscr_tag_nm, rsn_cd, trgt_rscr_idntf_no_list, jgmt_cd, jdg_id, jgmt_ymd, memo_cn)
                         VALUES ('확인', %s, %s, '나뉨', %s, '같은 사람', %s, to_char((current_date)::date, 'YYYYMMDD'), %s)""", (ks[0][4], tag, targets, by, memo))
            n["같은 사람 묶음 추가"] += 1
        c.commit()
    print(f"■ 사람 판정 가져오기: {dict(n)} — 이어서 --apply 하면 명단에 반영")


if __name__ == "__main__":
    if "--import" in sys.argv:
        import_rules(sys.argv[sys.argv.index("--import") + 1])
    else:
        main(apply="--apply" in sys.argv, approved="--approved" in sys.argv)

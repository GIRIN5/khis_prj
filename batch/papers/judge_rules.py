"""논문 × 데이터 '실제 사용' 자동 판정 — 규칙안 r2 (2026-11-17)

판정 질문은 의정원 검수와 같다: '이 논문이 이 데이터를 분석 자료로 썼는가'. 제목·초록만 본다.
데이터 이름(검색식 v2c 의 공식 이름·표기 변형·약어)이 '어떤 문장에서 어떻게' 나오는지로 판정하며, 규칙은 모든 데이터에 똑같이 적용한다.

  확인 : 제목에 데이터 이름 / 또는 이름이 '사용 문장'(data from·using·analyzed·participants …)에 나옴
  제외 : 분석 연구가 아닌 문서 유형 (문헌고찰·메타분석·프로토콜·정정·논평 등)
  검토 : 그 밖 — 사유를 남겨 사람·AI 가 봄

  보조 규칙 (모두 일반 규칙)
   a. 흔한 이름: 검색식 규칙 ②에서 '한국 조건 필요' 판정을 받은 이름은 제목·초록에 한국이 있을 때만 이름으로 인정
   b. 약어 충돌: 초록에서 그 약어가 다른 이름의 약자로 정의되면 "… (약어)" 약어 근거를 쓰지 않음
   c. 단일기관 신호: 제목·초록에 single-center · our hospital 등이 있으면 확인 대신 검토 (병원 자료를 쓰며 이름만 언급하는 경우)
   d. 배경 단락: BACKGROUND · INTRODUCTION 단락의 문장은 사용 근거로 쓰지 않음
   f. 집계 통계: aggregate statistics · publicly available statistics · statistical yearbook 등 공개 집계표만 쓴 신호가 있으면
      확인 대신 검토 (원자료가 아니라 공표 통계를 본 연구 — 의정원도 제외)
   e. 소개·설계 문서: 데이터 소개(profile)·조사 설계·운영 계획·이용 안내 논문은 제외가 아니라 검토 (의정원도 사례별로 판정이 갈림)
"""
import re

from batch.papers.pubmed_query_rules import S, variants

USE = re.compile(r"\b(us(?:e|es|ed|ing)|utili[sz]\w*|analy[sz]\w*|obtain\w*|deriv\w*|extract\w*|drawn|retriev\w*|link\w*|based on|"
                 r"data (?:from|of|on)|database|dataset|data ?set|participants?|respondents?|subjects|individuals|adults|children|adolescents|"
                 r"women|men|patients|enrolled|included|identified|recruited|conducted|population-based|nationwide|nationally representative|"
                 r"cross-sectional|cohort|survey (?:data|participants)|wave|waves)\b", re.I)
NONUSE = re.compile(r"\b(previous(?:ly)?|prior stud\w*|has been reported|have been reported|according to|compared (?:with|to) (?:the )?(?:data|results|estimates) (?:from|of)|"
                    r"consistent with|in line with|literature|reported by|published|since the establishment)\b", re.I)
DOC_X = re.compile(r"\b((?:systematic|scoping|narrative|literature|umbrella|critical|comprehensive|integrative) review|review of (?:the )?literature|: an? (?:\w+ )?review$|case reports?|a case of|meta-analys\w+|meta analys\w+|systematic|scoping|umbrella|protocol|correction|erratum|corrigendum|retraction|retracted|"
                   r"editorial|commentary|comment on|letter to|reply to|response to|viewpoint|guideline|consensus|position statement)\b", re.I)
DOC_R = re.compile(r"\b(data resource profile|cohort profile|data profiles?|profile update|rationale and design|study design and|plan and operation\w*|implementation plan|survey items|"
                   r"guide for|guide to|introduction (?:of|to)|incorporation of|official \w+ report|data system)\b", re.I)
SINGLE = re.compile(r"\b(single[- ]cent(?:er|re)|single[- ]institution\w*|our (?:hospital|institution|center|centre|department)|"
                    r"a (?:single )?tertiary (?:hospital|care center|referral)|at (?:a|one) (?:university )?hospital)\b", re.I)
AGG = re.compile(r"\b(aggregate[d]? (?:statistics|data)|publicly (?:available|released|published) (?:statistics|data|reports?)|"
                 r"public (?:\w+ )?(?:aggregate )?statistics|statistical yearbook|annual (?:statistical )?reports?|published statistics|open data portal)\b", re.I)
KOREA = re.compile(r"\bKorea", re.I)
LABEL = re.compile(r"^(BACKGROUND|INTRODUCTION|OBJECTIVES?|AIMS?|PURPOSE|METHODS?|MATERIALS AND METHODS|DESIGN|STUDY DESIGN\S*|SETTING|PARTICIPANTS|"
                   r"RESULTS?|FINDINGS|CONCLUSIONS?|INTERPRETATION)\s*:", re.I)
SENT = re.compile(r"(?<=[.;?!])\s+(?=[A-Z(\[])|\s+(?=(?:BACKGROUND|OBJECTIVES?|AIMS?|PURPOSE|INTRODUCTION|METHODS?|DESIGN|SETTING|PARTICIPANTS|RESULTS?|"
                  r"CONCLUSIONS?|FINDINGS|INTERPRETATION|MATERIALS AND METHODS|STUDY DESIGN)\s*:)")


def _pat(v):
    toks = [w for w in re.split(r"[\s\-]+", v) if w]
    return r"\b" + r"[\s\-]+".join("(?:and|&)" if w.lower() in ("and", "&") else re.escape(w) for w in toks) + r"\b"


_CACHE = {}


def anchors(code, generic=frozenset()):
    """검색식 코드 → (고유 이름 정규식, 흔한 이름 정규식, 약어 목록, 주제어 전용 여부). generic: 규칙 ②에서 '한국 조건 필요' 판정을 받은 표기"""
    key = (code, generic)
    if key in _CACHE:
        return _CACHE[key]
    d = next((x for x in S if x["code"] == code), None)
    if not d:
        return None
    uniq, gen = [], []
    for n in d["names"]:
        for v in variants(n):
            if len(v.split()) >= 2 or len(v) >= 6:
                (gen if v.lower() in generic else uniq).append(_pat(v))
    r = (re.compile("|".join(uniq), re.I) if uniq else None, re.compile("|".join(gen), re.I) if gen else None,
         list(d["acr"]), bool(d["extra"]) and not d["names"] and not d["acr"])
    _CACHE[key] = r
    return r


def judge(code, title, abstract, generic=frozenset()):
    """반환 (판정, 사유, 근거 문장)"""
    a = anchors(code, generic)
    if a is None:
        return "검토", "판정 규칙 대상 아님 (소속 기반 검색식)", ""
    uniq_re, gen_re, acrs, topic_only = a
    text = f"{title} {abstract}"
    korea = bool(KOREA.search(text))
    # b. 약어 충돌: "Kids Cohort for … (K-CURE)" 처럼 다른 이름의 약자로 정의되면 그 약어는 근거에서 뺌
    ok_acr = []
    for ac in acrs:
        defs = [m.group(1) for m in re.finditer(r"([A-Za-z][\w'’,\- ]{4,140}?)\s*\(\s*" + re.escape(ac) + r"\s*[),;]", text)]
        if defs and not any((uniq_re and uniq_re.search(x)) or (gen_re and gen_re.search(x)) for x in defs):
            continue
        ok_acr.append(ac)
    acr_re = re.compile(r"\b(" + "|".join(re.escape(x) for x in ok_acr) + r")\b") if ok_acr else None

    def hit(s):
        return bool((uniq_re and uniq_re.search(s)) or (acr_re and acr_re.search(s)) or (korea and gen_re and gen_re.search(s)))

    t_clean = title
    for r in (uniq_re, gen_re, acr_re):
        if r:
            t_clean = r.sub(" ", t_clean)
    m = DOC_X.search(t_clean)
    if m:
        return "제외", f"문서 유형: 제목에 '{m.group(0)}'", title
    m = DOC_R.search(t_clean)
    if m:
        return "검토", f"소개·설계 문서 가능: 제목에 '{m.group(0)}'", title
    if not abstract.strip():
        return ("확인", "제목에 데이터 이름 (초록 없음)", title) if hit(title) else ("검토", "초록 없음", title)
    if topic_only:
        return "검토", "이름 없이 주제어로 찾는 데이터", ""
    single = SINGLE.search(text) or AGG.search(text)
    if hit(title):
        return ("검토", f"제목에 이름이 있으나 단일기관·집계통계 신호 '{single.group(0)}'", title) if single else ("확인", "제목에 데이터 이름", title)
    sec, named, used = "", [], None
    for x in (y.strip() for y in SENT.split(abstract) if y.strip()):
        lm = LABEL.match(x)
        if lm:
            sec = lm.group(1).upper()
        if not hit(x):
            continue
        named.append(x)
        if used is None and sec not in ("BACKGROUND", "INTRODUCTION") and USE.search(x) and not NONUSE.search(x):
            used = x
    if used:
        return ("검토", f"사용 문장이 있으나 단일기관·집계통계 신호 '{single.group(0)}'", used) if single else ("확인", "사용 문장에 데이터 이름", used)
    if not named:
        return "검토", "초록에 데이터 이름 없음 (검색은 다른 표기로 걸림)", ""
    return "검토", "이름이 배경·비교 문장에만 나옴", named[0]

"""기관 표준명 규칙 (R0~R6) — 11/27

목록(행정표준코드 · 심평원 요양기관 · 대학알리미 · KCI 발행기관)에 적힌 공식 이름 → 화면·검색에 쓸 표준명 + 별칭.
사람 손을 타지 않고 같은 입력이면 늘 같은 결과가 나오게 하는 것이 목적 (특정 이름만 고치는 예외 없음).

  R0 기준 출처 순서 : 사전(사람 확정) → 행정표준코드 → 심평원 → 대학알리미 → KCI   (batch.org_index · org_dict_apply 에서 사용)
  R0-a 행정 이름    : 행정표준코드 기관명이 종류 말뿐(의료원·연구소·센터 …)이면 전체기관명을 씀 (예: 의료원 → 대구가톨릭대학교 의료원)
  R1 법인 표기 제거 : (재)(사)(의)·학교법인·의료법인 ○○재단 … 단, '학교법인○○대학교'(학교를 세운 법인 자체)는 그대로
  R2 끝 괄호        : 영문 약칭(NIA) → 별칭 · '구.○○' → 옛이름 별칭 · 병원 뒤 (○○병원) → 별칭 · 나머지(캠퍼스·지역)는 그대로
  R3 병원 군더더기  : 병원 이름 안의 의과대학·치과대학·한의과대학·부속·부설·의대 제거
  R4 병원 띄어쓰기  : ○○대학교병원(붙임) / ○○대학교 구로병원(한 칸)
  R5 원래 이름      : 원래 이름은 별칭으로 남김 (std_all 쓰는 쪽에서)
  R6 겹침           : 같은 목록 안 서로 다른 기관이 같은 표준명이 되면 → 병원 (시도 시군구[ 읍·면·동]) / 행정 전체기관명 / 그 밖 원래 이름
"""
import collections
import re

# 법인 종류 표기 (앞에 붙거나, 괄호로 붙음)
TYPE = r'학교법인|재단법인|사단법인|의료법인|사회복지법인|주식회사|의법|의|재|사|학|주|복지'
LEAD_TAG = rf'^\s*(?:\((?:{TYPE})\)|(?:의|의법)\)|(?:학교법인|재단법인|사단법인|의료법인|사회복지법인|주식회사))\s*'
TAIL_TAG = rf'\s*\((?:{TYPE})\)\s*$'
CORP_NAME = r'(?:(?!대학교)[^\s()])*?(?:학원|재단|조합|대학(?!교))'        # 법인 이름: …학원 / …재단 / …대학 (대학교 제외)
KIND_ONLY = r'(?:부속|부설)?(?:의료원|병원|치과병원|한방병원|연구소|연구원|연구센터|센터|본부|사무국|사무처|위원회|학교|대학원|도서관|박물관|기념관|교육원|연수원|지원단|사업단|협의회)'
HOSP_KIND = r'(?:병원|의료원|치과병원|한방병원|요양병원|재활병원|정신병원)'

def std(name):
    """목록상 공식 이름 → (표준명, 별칭 후보 목록). 규칙 순서: N1 법인표기 → N2 괄호 → N3 병원 군더더기 → N4 병원 띄어쓰기 → N5 정리"""
    s, alias = re.sub(r'\s+', ' ', name).strip(), []
    hosp = bool(re.search(r'(병원|의료원)(\(.*\))?$', s))
    # N1 법인 표기: 앞·뒤 괄호 표기 (주)(의)(재)… 와 '…(의료법인 ○○재단)' 같은 뒤 괄호를 지움 → 법인 종류 다음 법인 이름까지 지움
    s = re.sub(rf'\s*\((?:{TYPE})[^)]*\)\s*$', '', s) if re.search(rf'\((?:{TYPE})\b', s) and re.search(r'\)\s*$', s) else s
    s = re.sub(TAIL_TAG, '', s)
    had = re.match(LEAD_TAG, s) is not None
    if re.match(r'^학교법인\s*\S*(대학교|대학|학교)$', s):   # '학교법인○○대학교' 는 학교가 아니라 학교를 세운 법인 자체 → 법인 표기를 지우지 않음 (학교와 합쳐지지 않게)
        return s.replace('학교법인 ', '학교법인'), alias
    s = re.sub(LEAD_TAG, '', s)
    m = re.match(rf'^({CORP_NAME})(\s*)(?=\S)', s)
    if m and m.group(1).endswith('대학') and not had:    # '…대학' 을 법인 이름으로 보는 건 '학교법인○○대학' 처럼 법인 종류가 있을 때만
        m = None
    rest = s[m.end():] if m else ''
    # 법인 이름은 '법인 종류가 있었거나 띄어 쓴 경우' + '남는 말이 병원·학교 이름일 때'만 뗌 (협의회·연구원 같은 단체 이름은 그대로)
    if m and (had or m.group(2)) and re.search(r'(병원|의료원|대학교|학교|대학원)(\([^()]*\))?$', rest):
        s = rest
    elif had and ' ' in s:                   # '사회복지법인한마음 한마음정신병원' 처럼 법인 이름이 …재단·…학원으로 안 끝나도 띄어 썼으면 첫 덩어리를 법인 이름으로 봄
        first, rest2 = s.split(' ', 1)
        if re.search(r'(병원|의료원)(\([^()]*\))?$', rest2) and not re.search(r'(병원|의료원|대학교)$', first):
            s = rest2
    mm = re.fullmatch(r'\((.+)\)', s)          # 법인 이름을 떼고 괄호만 남으면: 괄호 속이 병원·의료원 이름일 때만 벗기고, 아니면 법인 이름을 되살림
    if mm:
        s = mm.group(1) if re.search(r'(병원|의료원)$', mm.group(1)) else (m.group(1) + s if m else s)
    # N2 괄호: 끝에 붙은 괄호만. 영문 약칭이면 별칭으로, '구.' '구 ' 로 시작하면 옛이름 별칭으로 떼고, 나머지(캠퍼스·지역 등)는 그대로 둠
    t = re.search(r'\s*\(([^()]*)\)$', s)
    if t:
        inner = t.group(1).strip()
        if re.fullmatch(r'[A-Za-z0-9&.\- ]+', inner) and not re.fullmatch(r'\d+', inner):
            if re.fullmatch(r'[A-Z][A-Z0-9&.\-]{1,9}', inner):   # 대문자 약칭(NIA·KISTI)만 별칭으로 남김
                alias.append(inner)
            s = s[:t.start()]
        elif hosp and re.search(r'병원$', inner):            # 병원 이름 뒤 (○○병원) = 실제로 부르는 이름 → 별칭
            alias.append(inner); s = s[:t.start()]
        elif re.match(r'^구\s*\.?\s*', inner):
            alias.append(re.sub(r'^구\s*\.?\s*', '', inner)); s = s[:t.start()]
    if hosp:
        # N3 병원 이름의 군더더기: 의과대학·치과대학·한의과대학·부속·(병원 앞) 의대
        s = re.sub(r'\s*(?:한의과대학|의과대학|치과대학|부속|부설)\s*', ' ', s)
        s = re.sub(r'의대(?=병원)', '', s)
        # N4 띄어쓰기: '○○대학교' 뒤에 병원 종류 말만 오면 붙이고(부산대학교병원·부산대학교치과병원), 다른 이름이 오면 한 칸(고려대학교 구로병원)
        s = re.sub(r'\s+', ' ', s).strip()
        s = re.sub(rf'대학교\s+(?={HOSP_KIND}$)', '대학교', s)
        s = re.sub(rf'대학교(?!{HOSP_KIND}$)(?=\S)', '대학교 ', s)
    # N5 정리: 공백 하나로, 앞뒤 공백·문장부호 정리. 비면 원래 이름
    s = re.sub(r'\s+', ' ', s).strip(' ·,')
    return (s or name.strip()), alias



def std_all(rows):
    """R6 겹침 처리까지 한 번에. rows: [{"src": 행정|심평원|대학|KCI, "name": 원래 이름, "id": 목록의 식별값(코드),
                                      "full": 행정 전체기관명, "region": 병원 '시도 시군구', "dong": 병원 읍·면·동, "univ": KCI 부설연구소 소속 대학}]
    반환: [(표준명, 별칭 목록)] — 같은 문서 안에서 서로 다른 기관(id 다름)이 같은 표준명이 되지 않게 함"""

    out = []
    for r in rows:
        name = r["name"]
        if r["src"] == "행정" and r.get("full") and re.fullmatch(KIND_ONLY, name.strip()):   # R0-a 행정 기관명이 종류 말뿐(의료원·연구소…)이면 전체기관명
            name = r["full"]
        s, al = std(name)
        if r["src"] == "KCI" and r.get("univ") and not s.startswith(r["univ"]):   # KCI 대학부설연구소는 소속 대학 이름을 앞에 (원래 목록에서도 '인문학연구소' 7곳 등 같은 이름이 많음)
            s = f'{r["univ"]} {s}'
        out.append([s, al])
    def dups():
        ids = collections.defaultdict(set)
        for r, o in zip(rows, out):
            ids[(r["src"], o[0])].add(r["id"])
        return {k for k, v in ids.items() if len(v) > 1}
    d = dups()
    for r, o in zip(rows, out):
        if (r["src"], o[0]) in d:
            if r["src"] == "심평원" and r.get("region"):
                o[0] = f'{o[0]} ({r["region"]})'                  # 병원: 지역
            elif r["src"] == "행정" and r.get("full"):
                o[0] = r["full"]                                  # 행정: 상위 기관이 붙은 전체기관명 (강서구 → 서울특별시 강서구)
            else:
                o[0], o[1] = re.sub(r"\s+", " ", r["name"]).strip(), []   # 그 밖: 규칙을 되돌려 원래 이름
    d = dups()
    for r, o in zip(rows, out):
        if (r["src"], o[0]) in d and r["src"] == "심평원" and r.get("dong"):
            o[0] = o[0][:-1] + f' {r["dong"]})'                  # 병원: 지역까지 같으면 읍·면·동까지
    return [tuple(o) for o in out]


def alias_type(a, original):
    """별칭 유형 (cmm.org_name.name_type_cd)"""
    if re.fullmatch(r"[A-Za-z0-9&.\- ]+", a):
        return "영문"
    if re.search(r"\(\s*구\s*\.?\s*" + re.escape(a), original or ""):
        return "옛이름"
    return "표기변형"


def norm(s):
    """찾기 열쇠 — 표준명끼리 비교할 때만 씀 (띄어쓰기·가운뎃점·괄호 표기 차이 무시)"""
    s, _ = std(s or "")
    return re.sub(r"[\s·\-().,]", "", s).lower()


def match_key(s):
    """자동 연결용 열쇠 — 아주 보수적: 띄어쓰기 · 가운뎃점 · 대소문자 · 법인 종류 표기((재)(의)·재단법인 …)만 무시.
    법인 이름(길의료재단)·괄호 속 캠퍼스(ERICA)·의과대학 같은 말은 그대로 두어 다른 기관이 잘못 붙지 않게 함"""
    s = re.sub(r"\s+", " ", s or "").strip()
    s = re.sub(TAIL_TAG, "", s)
    s = re.sub(LEAD_TAG, "", s)
    return re.sub(r"[\s·ㆍ\-.,]", "", s).lower()

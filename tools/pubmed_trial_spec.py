"""PubMed 검색식 v2 — 일반 규칙으로 자동 생성 (2026-11-17)

v1(pubmed_trial_queries.py)은 사람이 검색식 문장을 직접 썼다. v2는 데이터마다 '공식 이름·약어'만 적고,
아래 세 규칙을 모든 데이터에 똑같이 적용해 검색식을 만든다. 규칙의 판단은 정답지(의정원 논문)가 아니라
PubMed 건수로만 한다. 의정원 결과는 마지막에 성능을 재는 데만 쓴다.

  규칙 ① 표기 변형 — 공통 변형 사전으로 이름을 펼친다 (데이터별로 따로 추가하지 않음)
         · 나라 수식어: 맨 앞 Korea / Korean / (없음)
         · 기관어: Service ↔ System
         · 자료 꼬리말: 끝 단어 Study / Survey / Data / Database 서로 바꿈 + 꼬리말을 뗀 형태
         · 원래 이름보다 20배 넘게(최소 300건) 많이 걸리는 파생 형태는 '너무 넓음'으로 버림
  규칙 ② 한국 조건은 필요한 이름에만 — 이름이 걸린 논문 중 '제목·초록에도 한국이 없고 저자 소속에도 한국이 없는'
         논문 비율(외국 비율)을 재서, 10% 이하이면 이름만으로 인정(고유), 넘으면 이름 AND 한국 조건
  규칙 ③ 약어 모호성 — 약어 단독 결과 중 정식 이름이나 한국이 함께 나오는 비율이 50% 이상이면 단독 허용,
         미만이면 약어 AND 한국 조건

  규칙 ①-b 가운데 단어 변형 (v2b, 11/17 추가) — 이름에서 나라·흔한 말(National·Study·Survey·Data·Database·Service·System)과
         불용어를 뺀 '핵심 단어'가 3개 이상이면, 핵심 단어 묶음(3개 이상, 전체-2개 이상)을 PubMed 근접 검색
         "단어 단어 단어"[tiab:~3] 으로 추가 (단어 사이에 3단어까지 끼거나 순서가 바뀌어도 일치).
         각 묶음은 규칙 ①의 '너무 넓음' 기준과 규칙 ②의 한국 조건 판정을 똑같이 거친다
         (v2c) 근접 검색은 원래 구절보다 느슨한 일치이므로, 규칙 ②에서 '고유'(외국 비율 10% 이하) 판정을 받은 묶음만 쓴다.
               '한국 조건 필요' 판정이 나온 묶음은 버린다 (v2b 결과: 이런 묶음에서 다른 감시체계 논문 등 잡음이 들어옴)

  * 건수는 모두 비교 기간(최근 5년) 안에서 잰다. PubMed 구절 색인에 없는 이름은 0건으로 보고 쓰지 않는다
  * 주제어로 찾는 데이터(결핵 신고·예방접종·급성심장정지·치매관리 등)의 주제 구절(extra)은 v1 그대로 두고 한국 조건만 새 형식
  * 병원 단독(H_*)·일산병원·보빅 CDM 은 소속 기반이라 규칙 대상이 아님 → v1 그대로
"""
import re

KR = "Korea*[tiab]"                       # 제목·초록의 Korea / Korean / Koreans …
COUNTRY = ("Korea", "Korean", "Korea's")
TAILS = ("Study", "Survey", "Data", "Database")
SWAP = {"Service": "System", "System": "Service"}
FOREIGN_MAX = 0.10
ACR_MIN = 0.50
WIDE_X, WIDE_MIN = 20, 300
GENERIC = {"korea", "korean", "korea's", "national", "study", "survey", "data", "database", "service", "system"}
STOP = {"and", "of", "the", "for", "in", "on", "to", "based", "a", "an", "&"}
PROX = 3


def t(term):
    """검색어 하나 → [tiab] (공백·기호가 있으면 따옴표)"""
    return f'"{term}"[tiab]' if re.search(r"[\s\-&'/]", term) else f"{term}[tiab]"


def variants(name):
    """규칙 ① — 원래 이름 + 파생 형태 (순서 유지, 중복 제거)"""
    w = name.split()
    cores = [w]
    if w[0] in COUNTRY:
        rest = w[1:]
        cores = [w] + [[c] + rest for c in COUNTRY if c != w[0] and c != "Korea's"] + ([rest] if len(rest) >= 2 else [])
    out = []
    for c in cores:
        forms = [c]
        forms += [[SWAP.get(x, x) for x in c]] if any(x in SWAP for x in c) else []
        for f in list(forms):
            if f[-1] in TAILS:
                forms += [f[:-1] + [x] for x in TAILS if x != f[-1]]
                if len(f) >= 3:
                    forms.append(f[:-1])
        out += [" ".join(f) for f in forms]
    seen, res = set(), []
    for v in out:
        if v.lower() not in seen:
            seen.add(v.lower())
            res.append(v)
    return res


def proximity(name):
    """규칙 ①-b — 핵심 단어 묶음의 근접 검색어 목록"""
    from itertools import combinations
    words = [w for w in re.split(r"[\s\-]+", name) if w]
    core = []
    for w in words:
        lw = w.lower()
        if lw in GENERIC or lw in STOP or lw in [c.lower() for c in core]:
            continue
        core.append(w)
    if len(core) < 3:
        return []
    out = []
    for k in range(len(core), max(3, len(core) - 2) - 1, -1):
        for c in combinations(core, k):
            out.append(f'"{" ".join(c)}"[tiab:~{PROX}]')
    return out


S = []


def s(code, offs, names=(), acr=(), ctx="", extra="", exclude="", rule="", note=""):
    S.append(dict(code=code, offs=list(offs), names=list(names), acr=list(acr), ctx=ctx, extra=extra, exclude=exclude, rule=rule, note=note))


def tiab(*terms):
    return "(" + " OR ".join(t(x) for x in terms) + ")"


# ------------------------------------------------------------ 데이터별 공식 이름·약어 (포털 메타데이터의 영문명 기준)
KNH = ["CD001"] + [f"DS-{i:03d}" for i in range(1, 19)]
s("KNHANES", KNH, ["Korea National Health and Nutrition Examination Survey"], ["KNHANES"], rule="knhanes", note="국건영 — 연도판은 초록의 조사연도로 배분")
s("KNHANES_AIR", ["CD007", "DS-019", "DS-020", "DS-021", "DS-022", "DS-023"], ["Korea National Health and Nutrition Examination Survey"], ["KNHANES"],
  ctx=tiab("air pollution", "air pollutant", "air pollutants", "particulate matter", "PM2.5", "PM10", "ozone", "nitrogen dioxide", "NO2", "sulfur dioxide"),
  rule="knhanes_air", note="국건영 + 대기오염 연계")
s("TB", ["CD003", "DS-026"], extra="tuberculosis[tiab] AND " + KR + " AND " + tiab("notification", "notified", "surveillance", "national tuberculosis",
  "tuberculosis registry", "Korea Disease Control and Prevention Agency", "KDCA", "reported cases"), note="결핵 신고 (주제어 검색)")
s("KCHS", ["CD017"], ["Korea Community Health Survey"], ["KCHS"])
s("KNHDS", ["CD019"], ["Korea National Hospital Discharge In-depth Injury Survey"], ["KNHDS", "KNHDIS"])
s("EDIIS", ["CD015"], ["Emergency Department-based Injury In-depth Surveillance"], ["EDIIS"])
s("TRAUMA", ["CD018"], ["Community-based Severe Trauma Survey"],
  extra="(" + tiab("severe trauma", "major trauma") + " AND " + KR + " AND " + tiab("nationwide", "national", "community-based") + ")", note="중증외상 (이름 + 주제어)")
s("OHCA", ["CD008"], extra="(" + tiab("out-of-hospital cardiac arrest", "OHCA") + " AND " + KR + " AND " +
  tiab("nationwide", "national", "Korea Disease Control and Prevention Agency", "KDCA", "community-based", "population-based") + ")",
  exclude='(KoCARC[tiab] OR "Korean Cardiac Arrest Research Consortium"[tiab])', note="급성심장정지 (주제어, 병원 컨소시엄 KoCARC 제외)")
s("VACC", ["CD014", "DS-025"], extra="(vaccin*[tiab] OR immuniz*[tiab]) AND " + KR + " AND " + tiab("immunization registry", "Korea Immunization Registry",
  "national immunization", "vaccination registry", "registry", "Korea Disease Control and Prevention Agency", "KDCA", "nationwide"), note="예방접종 (주제어)")
s("KOGES", ["CD034", "DS-024"], ["Korean Genome and Epidemiology Study", "Health Examinees Study", "Ansan-Ansung"], ["KoGES", "HEXA"])
s("CODA", ["CD035"], ["Clinical and Omics Data Archive", "Clinical & Omics Data Archive"], ["CODA"])
s("NHIS", ["CD029", "CD024", "CD025", "CD026", "CD027", "CD028", "CD006", "CD022", "CD023",
           "DS-049", "DS-050", "DS-051", "DS-052", "DS-053", "DS-054", "DS-055", "DS-056", "DS-057", "DS-058", "DS-059"],
  ["National Health Insurance Service", "Korean National Health Insurance", "National Health Insurance database", "National Health Insurance Corporation"],
  ["NHIS"], exclude='"National Health Interview Survey"[tiab]', rule="nhis", note="건보공단 — 코호트 이름·검진·암검진·요양 단어로 배분")
s("HIRA", ["CD011", "DS-032", "DS-033", "DS-034", "DS-035"], ["Health Insurance Review and Assessment", "national patient sample"], ["HIRA", "HIRA-NPS", "HIRA-NIS"])
s("DEATH", ["CD002", "DS-027"], ["Statistics Korea", "cause of death statistics", "causes of death statistics", "death certificate", "Microdata Integrated Service"], ["KOSTAT"])
s("KCCR", ["CD013", "DS-036", "k-24"], ["Korea Central Cancer Registry", "Korea National Cancer Incidence Database", "national cancer registry"], ["KCCR", "KNCIDB"])
s("NEDIS", ["CD004"], ["National Emergency Department Information System"], ["NEDIS"])
s("MMA", ["CD010", "DS-069", "DS-070"], ["Military Manpower Administration", "military service examination", "conscription examination", "draft examination",
                                        "conscripts", "conscription"])
s("NRC", ["CD016", "DS-030", "DS-031"], ["National Rehabilitation Center"],
  extra="(" + tiab("persons with disabilities", "people with disabilities", "disability") + " AND " + tiab("health statistics") + " AND " + KR + ")")
s("ORGAN", ["DS-028", "DS-029"], ["Korea Organ Donation Agency", "Korean Network for Organ Sharing", "National Organ and Tissue"], ["KODA", "KONOS"])
s("KOTRY", ["CD033"], ["Korean Organ Transplantation Registry"], ["KOTRY"])
s("DEMENTIA_NMC", [f"DS-{i:03d}" for i in range(37, 49)], extra="dementia[tiab] AND " + KR + " AND " + tiab("dementia management", "dementia center",
  "dementia centers", "National Institute of Dementia", "dementia relief", "community dementia", "dementia safety center", "public health center"), note="치매관리 (주제어)")
s("KDRC", ["CD039"], ["Korea Dementia Research Center", "Korea-Registries to Overcome dementia", "Korean Brain Aging Study"], ["KDRC", "K-ROAD", "KBASE"])
s("MENTAL_SURVEY", ["CD036"], ["National Mental Health Survey", "Korean Epidemiologic Catchment Area"])
s("KSR", ["CD032"], ["Korean Stroke Registry"], ["KSR"])
s("KOWEPS", ["CD040"], ["Korea Welfare Panel Study"], ["KOWEPS"])
s("AIHUB", ["CD037"], ["AI Hub", "AI-Hub"], ["AIHub"])
s("DATAON", ["CD038"], acr=["DataON"])
s("MDH", ["CD005"], ["medical data-driven hospital", "data-driven hospital", "medical data-centered hospital"])
s("KCURE", ["CD030", "CD031", "k-1"], ["Korea Clinical Data Utilization Network for Research Excellence", "Clinical Data Utilization Network",
                                     "cancer public library", "cancer clinical library", "clinical library", "public library"], ["K-CURE", "KCURE"],
  ctx="(cancer[tiab] OR neoplasm*[tiab] OR tumor[tiab])", rule="kcure", note="K-CURE — 공공/임상 라이브러리 배분 규칙은 v1과 같음")


# ------------------------------------------------------------ 규칙 적용
def build(count, keep_codes=(), prox=False, prox_strict=False):
    """count(term) -> (건수, 구절없음 여부). 반환: (검색식 목록 [(code, offs, query, rule, note)], 판정 로그)"""
    queries, log = [], []
    for d in S:
        parts = []
        full_terms = []
        for name in d["names"]:
            base_n, base_missing = count(t(name))
            for v in variants(name):
                n, missing = (base_n, base_missing) if v == name else count(t(v))
                row = dict(code=d["code"], kind="이름" if v == name else "이름(파생)", term=v, total=n)
                if missing or n == 0:
                    log.append({**row, "foreign": None, "decision": "사용 안 함 (PubMed에 없음)"})
                    continue
                if v != name and n > max(WIDE_X * base_n, WIDE_MIN):
                    log.append({**row, "foreign": None, "decision": f"사용 안 함 (너무 넓음: 원래 이름 {base_n:,}건의 {n / max(base_n, 1):.0f}배)"})
                    continue
                f, _ = count(f"{t(v)} NOT {KR} NOT Korea*[ad]")
                share = f / n
                full_terms.append(t(v))
                if share <= FOREIGN_MAX:
                    parts.append(t(v))
                    dec = "이름만으로 인정 (고유)"
                else:
                    parts.append(f"({t(v)} AND {KR})")
                    dec = "이름 AND 한국 조건"
                log.append({**row, "foreign": share, "decision": dec})
            for v in (proximity(name) if prox else []):
                n, _ = count(v)
                row = dict(code=d["code"], kind="근접(①-b)", term=v, total=n)
                if n == 0:
                    log.append({**row, "foreign": None, "decision": "사용 안 함 (0건)"})
                    continue
                if n > max(WIDE_X * base_n, WIDE_MIN):
                    log.append({**row, "foreign": None, "decision": f"사용 안 함 (너무 넓음: 원래 이름 {base_n:,}건의 {n / max(base_n, 1):.0f}배)"})
                    continue
                f, _ = count(f"{v} NOT {KR} NOT Korea*[ad]")
                share = f / n
                if prox_strict and share > FOREIGN_MAX:
                    log.append({**row, "foreign": share, "decision": "사용 안 함 (근접 검색은 고유할 때만)"})
                    continue
                full_terms.append(v)
                if share <= FOREIGN_MAX:
                    parts.append(v)
                    dec = "근접 검색만으로 인정 (고유)"
                else:
                    parts.append(f"({v} AND {KR})")
                    dec = "근접 검색 AND 한국 조건"
                log.append({**row, "foreign": share, "decision": dec})
        for a in d["acr"]:
            n, missing = count(t(a))
            row = dict(code=d["code"], kind="약어", term=a, total=n)
            if missing or n == 0:
                log.append({**row, "foreign": None, "decision": "사용 안 함 (PubMed에 없음)"})
                continue
            ctx = " OR ".join(full_terms + [KR])
            p, _ = count(f"{t(a)} AND ({ctx})")
            share = p / n
            if share >= ACR_MIN:
                parts.append(t(a))
                dec = "약어 단독 허용"
            else:
                parts.append(f"({t(a)} AND {KR})")
                dec = "약어 AND 한국 조건 (모호)"
            log.append({**row, "foreign": share, "decision": dec, "note": "값 = 정식 이름·한국이 함께 나오는 비율"})
        q = " OR ".join(parts)
        if q and d["ctx"]:
            q = f"({q}) AND {d['ctx']}"
        if d["extra"]:
            q = f"({q}) OR {d['extra']}" if q else d["extra"]
        if d["exclude"] and q:
            q = f"({q}) NOT {d['exclude']}"
        queries.append((d["code"], d["offs"], q, d["rule"], (d["note"] + (" · v2c 규칙 생성" if prox_strict else " · v2b 규칙 생성" if prox else " · v2 규칙 생성")).strip(" ·")))
    return queries, log

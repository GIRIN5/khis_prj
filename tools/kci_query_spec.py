"""KCI 검색식 초안 k1 — PubMed 검색식(v2c)을 KCI에 맞게 옮기는 규칙과 한글 검색어 (11/19)

KCI 검색식 = [v2c 영문 검색식 변환] OR [한글 검색식]   (NOT 은 둘 다에 적용)
  · v2c 변환: [tiab] → KCI 제목 · 초록 전체(국문 + 영문, 영문 약어가 국문 초록에 섞여 있어서)
               Korea*[tiab] 조건 → Korea* 또는 국문 '한국 · 국내 · 우리나라' (KCI에는 외국 대상 연구도 있어 조건은 유지)
               [ad] 소속은 영문 그대로 + 아래 AFF_KO 한글 병원명을 함께 찾음
  · 한글 검색식: KO[검색식 코드]. 같은 문법, 필드는 [ko] (국문 제목 · 초록, 띄어쓰기 무시)
문법: "구절"[필드] / 단어[필드] / 단어*[tiab](앞부분 일치) / AND · OR · NOT · ( )
      필드: [tiab] 국 · 영문 제목 · 초록(영문은 단어 경계) · [ko] 국문 제목 · 초록(띄어쓰기 무시 포함) · [ad] 저자 소속(띄어쓰기 무시)
      [ad]/[ko]의 '~'로 시작하는 값은 정규식 (예: "~(?<!분당)서울대학교병원"[ad])
범위: 발행연도 2022년 이후, 분야 제한 없음 (11/19 — 분야는 판정 참고 정보로만)
"""

SET_CD = "k1"           # 검색식 벌 이름 (rsch.search_query.query_set_cd)
BASE_SET = "v2c"        # 옮겨 올 PubMed 검색식 벌
MIN_YEAR = 2022

KOREA_KO = ["한국", "국내", "우리나라"]
AD_DROP = {"Ilsan Hospital"}   # 영문 'Ilsan Hospital'은 동국대 일산병원까지 걸려서 KCI에서는 뺌 (건보 일산병원 이름은 남김)

# 영문 소속 → 한글 소속 (KCI 소속은 대부분 국문). 이름이 다른 병원 이름에 포함되면 정규식으로 앞 글자 제외
AFF_KO = {
    "Seoul St. Mary's Hospital": ["서울성모병원"],
    "Seoul St Mary's Hospital": ["서울성모병원"],
    "Seoul National University Hospital": ["~(?<!분당)서울대학교병원", "~(?<!분당)서울대병원"],
    "Seoul National University Bundang": ["분당서울대학교병원", "분당서울대병원"],
    "Keimyung University School of Medicine": ["계명대학교의과대학", "계명대학교의학과"],
    "Keimyung University Dongsan": ["계명대학교동산", "계명대동산", "동산의료원", "동산병원"],
    "Chonnam National University Hospital": ["~(?<!화순)전남대학교병원", "~(?<!화순)전남대병원"],
    "Chonnam National University Hwasun": ["화순전남대학교병원", "화순전남대병원"],
    "Samsung Medical Center": ["삼성서울병원"],
    "Samsung Changwon": ["삼성창원병원"],
    "Kangbuk Samsung": ["강북삼성병원"],
    "Chungnam National University Hospital": ["충남대학교병원", "충남대병원"],
    "Chungbuk National University Hospital": ["충북대학교병원", "충북대병원"],
    "Yonsei University College of Medicine": ["연세대학교의과대학"],
    "Severance Hospital": ["세브란스병원"],
    "Yonsei University Wonju": ["연세대학교원주의과대학", "연세대학교원주세브란스"],
    "Wonju Severance": ["원주세브란스"],
    "Kyungpook National University Hospital": ["~(?<!칠곡)경북대학교병원", "~(?<!칠곡)경북대병원"],
    "Kyungpook National University Chilgok": ["칠곡경북대학교병원", "칠곡경북대병원"],
    "Ewha Womans University Seoul Hospital": ["이화여자대학교서울병원", "이화여대서울병원", "이대서울병원", "이화의대부속서울병원"],
    "Ewha Womans University Mokdong": ["이화여자대학교목동병원", "이화여대목동병원", "이대목동병원"],
    "Asan Medical Center": ["서울아산병원"],
    "Gangneung Asan": ["강릉아산병원"],
    "Ulsan University Hospital": ["울산대학교병원", "울산대병원"],
    "Pusan National University Hospital": ["~(?<!양산)부산대학교병원", "~(?<!양산)부산대병원"],
    "Pusan National University Yangsan": ["양산부산대학교병원", "양산부산대병원"],
    "Konkuk University School of Medicine": ["건국대학교의과대학", "건국대학교의학전문대학원"],
    "Konkuk University Medical Center": ["건국대학교병원", "건국대병원"],
    "Konkuk University Hospital": ["건국대학교병원", "건국대병원"],
    "Kangwon National University Hospital": ["강원대학교병원", "강원대병원"],
    "Chung-Ang University Hospital": ["중앙대학교병원", "중앙대병원"],
    "Chung-Ang University College of Medicine": ["중앙대학교의과대학"],
    "Kyung Hee University Hospital at Gangdong": ["강동경희대학교병원", "강동경희대병원"],
    "Kyung Hee University Gangdong": ["강동경희대학교병원", "강동경희대병원"],
    "Kim's Eye Hospital": ["김안과병원"],
    "HanGil Eye Hospital": ["한길안과병원"],
    "Hallym University Sacred Heart": ["한림대학교성심병원", "한림대성심병원"],
    "Chuncheon Sacred Heart": ["춘천성심병원"],
    "Kangnam Sacred Heart": ["강남성심병원"],
    "CHA Bundang": ["분당차병원", "차의과학대학교분당차"],
    "National Health Insurance Service Ilsan Hospital": ["국민건강보험일산병원", "국민건강보험공단일산병원", "건강보험일산병원"],
    "NHIS Ilsan Hospital": ["국민건강보험일산병원", "국민건강보험공단일산병원"],
    "Korea University Guro": ["고려대학교구로병원", "고려대구로병원"],
    "Korea University Anam": ["고려대학교안암병원", "고려대안암병원"],
    "Korea University Ansan": ["고려대학교안산병원", "고려대안산병원"],
    "Korea University College of Medicine": ["고려대학교의과대학"],
    "Konyang University": ["건양대학교"],
    "Jeonbuk National University": ["전북대학교"],
    "Chonbuk National University": ["전북대학교"],
    "Hanyang University": ["한양대학교"],
    "Gil Medical Center": ["길병원"],
    "Gachon University Gil": ["가천대학교길병원", "가천대길병원"],
    "Dongguk University Ilsan": ["동국대학교일산병원", "동국대일산병원"],
}

# 공공 데이터 한글 검색식 (v2c 영문 변환과 OR). 병원 단독 데이터(H_…)는 영문 주제어가 영문 초록에 있으므로 소속만 한글로 늘림
_CDM = '("공통데이터모델"[ko] OR "공통 데이터 모델"[ko] OR CDM[tiab] OR OMOP[tiab] OR "임상데이터웨어하우스"[ko] OR "임상 데이터 웨어하우스"[ko] OR CDW[tiab])'
KO = {
    "AIHUB": '"AI허브"[ko] OR "AI 허브"[ko]',
    "CODA": '"임상오믹스데이터아카이브"[ko] OR "임상·오믹스 데이터 아카이브"[ko]',
    "DATAON": '"데이터온"[ko]',
    "DEATH": '"사망원인통계"[ko] OR "사망원인자료"[ko] OR "사망원인 자료"[ko] OR "사망원인DB"[ko] OR "사망원인정보"[ko] OR "사망신고자료"[ko] OR "마이크로데이터통합서비스"[ko]',
    "DEMENTIA_NMC": '치매[ko] AND ("치매안심센터"[ko] OR "치매관리사업"[ko] OR "중앙치매센터"[ko] OR "치매상담센터"[ko] OR "치매조기검진"[ko] OR "치매선별검사"[ko])',
    "EDIIS": '"응급실손상환자심층조사"[ko]',
    "HIRA": '"건강보험심사평가원"[ko] OR "심평원"[ko] OR "환자표본자료"[ko]',
    "KCCR": '"중앙암등록본부"[ko] OR "국가암등록"[ko] OR "암등록통계"[ko] OR "암등록자료"[ko]',
    "KCHS": '"지역사회건강조사"[ko]',
    "KCURE": '"K-CURE"[tiab] OR "케이큐어"[ko] OR "암공공라이브러리"[ko] OR "암임상라이브러리"[ko] OR "국가암데이터센터"[ko]',
    "KDRC": '"치매극복연구개발사업단"[ko] OR "표준치매코호트"[ko]',
    "KNHANES": '"국민건강영양조사"[ko] OR "국건영"[ko]',
    "KNHANES_AIR": '("국민건강영양조사"[ko] OR "국건영"[ko]) AND ("대기오염"[ko] OR "미세먼지"[ko] OR "초미세먼지"[ko] OR "오존"[ko] OR "이산화질소"[ko] OR "아황산가스"[ko])',
    "KNHDS": '"퇴원손상심층조사"[ko]',
    "KOGES": '"한국인유전체역학조사"[ko] OR "유전체역학조사"[ko] OR "안산안성코호트"[ko] OR "도시기반코호트"[ko] OR "농촌기반코호트"[ko]',
    "KOTRY": '"한국장기이식연구단"[ko]',
    "KOWEPS": '"한국복지패널"[ko]',
    "KSR": '"뇌졸중등록사업"[ko] OR "한국뇌졸중등록"[ko]',
    "MDH": '"의료데이터중심병원"[ko]',
    "MENTAL_SURVEY": '"정신건강실태조사"[ko] OR "정신질환실태조사"[ko]',
    "MMA": '"병무청"[ko] OR "병역판정검사"[ko] OR "징병검사"[ko] OR "징병신체검사"[ko]',
    "NEDIS": '"국가응급진료정보망"[ko] OR "국가응급의료자료"[ko]',
    "NHIS": ('"국민건강보험공단"[ko] OR "건강보험공단"[ko] OR "건보공단"[ko] OR "국민건강정보데이터"[ko] OR "국민건강정보DB"[ko] '
             'OR "표본코호트"[ko] OR "건강검진코호트"[ko] OR "노인코호트"[ko] OR "맞춤형연구DB"[ko] OR "맞춤형DB"[ko] OR "건강보험빅데이터"[ko] OR "건강보험자료"[ko]'),
    "NRC": '"국립재활원"[ko]',
    "OHCA": '"급성심장정지조사"[ko] OR (("병원밖심정지"[ko] OR "병원외심정지"[ko] OR "원외심정지"[ko] OR "병원전심정지"[ko]) AND ("전국"[ko] OR "질병관리청"[ko] OR "지역사회기반"[ko] OR "인구기반"[ko]))',
    "ORGAN": '"국립장기조직혈액관리원"[ko] OR "장기조직혈액관리원"[ko] OR "한국장기조직기증원"[ko]',
    "TB": '결핵[ko] AND ("결핵환자신고"[ko] OR "결핵신고"[ko] OR "신고된결핵"[ko] OR "결핵감시"[ko] OR "결핵통합관리시스템"[ko] OR "결핵환자신고현황"[ko])',
    "TRAUMA": '"중증외상조사"[ko] OR ("중증외상"[ko] AND ("전국"[ko] OR "지역사회기반"[ko]))',
    "VACC": '("예방접종"[ko] OR "백신"[ko]) AND ("예방접종등록"[ko] OR "국가예방접종"[ko] OR "예방접종통합관리시스템"[ko] OR "예방접종관리시스템"[ko] OR "질병관리청"[ko])',
    "BOBIG_CDM": '("~(?<!양산)부산대학교병원"[ad] OR "~(?<!화순)전남대학교병원"[ad] OR "~(?<!칠곡)경북대학교병원"[ad]) AND ' + _CDM,
}
# PubMed는 의학 DB라 일반 단어도 의학 논문만 걸리지만 KCI는 전 분야 → 일반 단어가 많은 검색식은 의약학 · 보건 관련 학술지로 한정
# (11/19 첫 실행: CODA가 언어학 '음절 끝소리(coda)', MMA가 군사 · 역사 논문, AIHUB가 공학 논문으로 대부분 걸림)
HEALTH_ONLY = {"AIHUB", "CODA", "DATAON", "MMA", "DEATH"}

# 검색식 전체에 AND 로 붙일 조건
AND_EXTRA = {
    # 'Statistics Korea' 만으로는 출산율 · 경제 통계 논문까지 걸림 → 사망 관련일 때만
    "DEATH": '(death*[tiab] OR mortality[tiab] OR "사망"[ko])',
    # 다른 병원 단독 데이터처럼 '자료 · 후향 연구' 단어를 요구 (소속만으로는 그 병원 의료진 논문 전부가 걸림)
    "NHIS_ILSAN": ('(registry[tiab] OR database[tiab] OR "data warehouse"[tiab] OR "electronic medical record"[tiab] '
                   'OR "electronic health record"[tiab] OR "medical records"[tiab] OR retrospective[tiab] OR cohort[tiab] '
                   'OR "후향적"[ko] OR "의무기록"[ko])'),
}

# 한글로 걸러 낼 것 (v2c 의 NOT 과 함께)
KO_NOT = {
    "OHCA": '"한국심정지연구컨소시엄"[ko]',
}

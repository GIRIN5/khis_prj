"""우리 쪽 PubMed 검색식 (2026-11-17, 미소정보기술 작성)

원칙
  * 의정원 논문DB의 검색식·논문 목록은 보지 않고, 포털 메타데이터(데이터명·기관·설명)만 보고 작성
  * 데이터를 '썼다'고 볼 만한 이름(공식 영문명·약어)을 우선, 병원 단독 데이터는 병원 소속(affiliation) + 주제어
  * 한 검색식이 여러 제공(데이터셋 ID)에 대응할 수 있음. 세부 배분 규칙(rule)이 있으면 논문 내용으로 나눔
      knhanes  : 초록에 나온 조사연도로 국건영 연도판에 배분
      kcure    : 저자 소속 병원 + 암종으로 K-CURE 임상 라이브러리에 배분
      nhis     : 코호트 이름(표본·검진·노인 등)으로 건보공단 DB에 배분

형식: (검색식 코드, 대상 제공 코드 목록, PubMed 검색식, 배분 규칙, 메모)
"""

# 한국 조건: 제목·초록에 Korea/Korean (11/17 수정 — 저자 소속 Korea[ad] 는 뺌: 한국 저자의 외국 데이터 논문이 섞이는 문제)
KR = '(Korea[tiab] OR Korean[tiab])'


def ad(*names):
    return "(" + " OR ".join(f'"{n}"[ad]' for n in names) + ")"


def tiab(*terms):
    return "(" + " OR ".join(f'"{t}"[tiab]' if " " in t or "-" in t else f"{t}[tiab]" for t in terms) + ")"


DBWORDS = tiab("registry", "database", "data warehouse", "electronic medical record", "electronic health record", "medical records",
               "retrospective", "cohort")

Q = []


def q(code, offerings, query, rule="", note=""):
    Q.append((code, offerings, query, rule, note))


# ============================================================ 공공 — 질병관리청
q("KNHANES", ["CD001"] + [f"DS-{i:03d}" for i in range(1, 19)],
  tiab("Korea National Health and Nutrition Examination Survey", "Korean National Health and Nutrition Examination Survey", "KNHANES"),
  "knhanes", "국건영 — 연도판은 초록의 조사연도로 배분")
q("KNHANES_AIR", ["CD007", "DS-019", "DS-020", "DS-021", "DS-022", "DS-023"],
  tiab("KNHANES", "Korea National Health and Nutrition Examination Survey") + " AND " +
  tiab("air pollution", "air pollutant", "air pollutants", "particulate matter", "PM2.5", "PM10", "ozone", "nitrogen dioxide", "NO2", "sulfur dioxide"),
  "knhanes_air", "국건영 + 대기오염 연계")
q("TB", ["CD003", "DS-026"],
  "tuberculosis[tiab] AND " + KR + " AND " + tiab("notification", "notified", "surveillance", "national tuberculosis", "tuberculosis registry",
                                                    "Korea Disease Control and Prevention Agency", "KDCA", "reported cases"),
  note="결핵 신고 현황")
q("KCHS", ["CD017"], tiab("Korea Community Health Survey", "Korean Community Health Survey", "KCHS"))
q("KNHDS", ["CD019"], tiab("Korea National Hospital Discharge In-depth Injury Survey", "Korean National Hospital Discharge In-depth Injury Survey",
                          "KNHDIS", "hospital discharge injury survey") + " OR (" + tiab("hospital discharge") + " AND " +
  tiab("in-depth injury") + ")")
q("EDIIS", ["CD015"], tiab("Emergency Department-based Injury In-depth Surveillance", "EDIIS", "injury in-depth surveillance"))
q("TRAUMA", ["CD018"], tiab("community-based severe trauma survey", "severe trauma survey") + " OR (" + tiab("severe trauma", "major trauma") +
  " AND " + KR + " AND " + tiab("nationwide", "national", "community-based") + ")")
q("OHCA", ["CD008"], tiab("out-of-hospital cardiac arrest", "OHCA") + " AND " + KR + " AND " +
  tiab("nationwide", "national", "Korea Disease Control and Prevention Agency", "KDCA", "community-based", "population-based") +
  ' NOT (KoCARC[tiab] OR "Korean Cardiac Arrest Research Consortium"[tiab])',
  note="급성심장정지조사 (병원 연구 컨소시엄 KoCARC 제외)")
q("VACC", ["CD014", "DS-025"], "(vaccin*[tiab] OR immuniz*[tiab]) AND " + KR + " AND " +
  tiab("immunization registry", "Korea Immunization Registry", "national immunization", "vaccination registry", "registry",
       "Korea Disease Control and Prevention Agency", "KDCA", "nationwide"))
q("KOGES", ["CD034", "DS-024"], tiab("Korean Genome and Epidemiology Study", "KoGES", "Ansan-Ansung", "Health Examinees", "HEXA"))
q("CODA", ["CD035"], tiab("Clinical and Omics Data Archive", "Clinical & Omics Data Archive") + " OR (CODA[tiab] AND " + KR + ")")

# ============================================================ 공공 — 건강보험·심평원·통계·암등록
q("NHIS", ["CD029", "CD024", "CD025", "CD026", "CD027", "CD028", "CD006", "CD022", "CD023",
           "DS-049", "DS-050", "DS-051", "DS-052", "DS-053", "DS-054", "DS-055", "DS-056", "DS-057", "DS-058", "DS-059"],
  tiab("National Health Insurance Service", "NHIS", "Korean National Health Insurance", "National Health Insurance database",
       "National Health Insurance Corporation") + " AND " + KR + ' NOT "National Health Interview Survey"[tiab]',
  "nhis", "건보공단 — 코호트 이름·검진·암검진·요양 단어로 배분, 없으면 맞춤형·자격·진료")
q("NHIS_ILSAN", ["DS-060", "DS-061", "DS-062", "DS-063", "DS-064", "DS-065", "DS-066", "DS-067", "DS-068"],
  ad("National Health Insurance Service Ilsan Hospital", "NHIS Ilsan Hospital", "Ilsan Hospital"),
  note="일산병원 EMR 데이터")
q("HIRA", ["CD011", "DS-032", "DS-033", "DS-034", "DS-035"],
  tiab("Health Insurance Review and Assessment", "HIRA", "HIRA-NPS", "HIRA-NIS", "national patient sample") + " AND " + KR)
q("DEATH", ["CD002", "DS-027"], tiab("Statistics Korea", "cause of death statistics", "cause-of-death statistics", "causes of death statistics",
                                    "death certificate", "death certificates", "KOSTAT", "Microdata Integrated Service") + " AND " + KR)
q("KCCR", ["CD013", "DS-036", "k-24"],
  tiab("Korea Central Cancer Registry", "Korean Central Cancer Registry", "KCCR", "Korea National Cancer Incidence Database",
       "national cancer registry", "Korean National Cancer Registry") + " AND " + KR)
q("NEDIS", ["CD004"], tiab("National Emergency Department Information System", "NEDIS"))
q("MMA", ["CD010", "DS-069", "DS-070"], tiab("Military Manpower Administration", "conscription examination", "military conscription",
                                             "conscripts", "military service examination", "draft examination", "conscription") + " AND " + KR)
q("NRC", ["CD016", "DS-030", "DS-031"], tiab("National Rehabilitation Center") + " AND " + KR + " OR (" +
  tiab("persons with disabilities", "people with disabilities", "disability") + " AND " + tiab("health statistics") + " AND " + KR + ")")
q("ORGAN", ["DS-028", "DS-029"], tiab("Korea Organ Donation Agency", "KODA", "Korean Network for Organ Sharing", "KONOS",
                                      "National Organ and Tissue", "Korean Network for Organ"))
q("KOTRY", ["CD033"], tiab("Korean Organ Transplantation Registry", "KOTRY"))
q("DEMENTIA_NMC", ["DS-037", "DS-038", "DS-039", "DS-040", "DS-041", "DS-042", "DS-043", "DS-044", "DS-045", "DS-046", "DS-047", "DS-048"],
  "dementia[tiab] AND " + KR + " AND " + tiab("dementia management", "dementia center", "dementia centers", "National Institute of Dementia",
                                              "dementia relief", "community dementia", "dementia safety center", "public health center"))
q("KDRC", ["CD039"], tiab("Korea Dementia Research Center", "KDRC", "Korea-Registries to Overcome dementia", "K-ROAD",
                         "Korean Brain Aging Study", "KBASE"))
q("MENTAL_SURVEY", ["CD036"], tiab("National Mental Health Survey", "Korean Epidemiologic Catchment Area", "mental health survey of Korea",
                                  "National Mental Health Survey of Korea") + " AND " + KR)
q("KSR", ["CD032"], tiab("Korean Stroke Registry", "KSR") + " AND stroke[tiab]")
q("KOWEPS", ["CD040"], tiab("Korea Welfare Panel Study", "Korean Welfare Panel Study", "KOWEPS"))
q("AIHUB", ["CD037"], tiab("AI Hub", "AI-Hub", "AIHub") + " AND " + KR)
q("DATAON", ["CD038"], tiab("DataON"))
q("MDH", ["CD005"], tiab("medical data-driven hospital", "data-driven hospital", "medical data-centered hospital"))

# ============================================================ K-CURE (공공 라이브러리 · 임상 라이브러리)
q("KCURE", ["CD030", "CD031", "k-1"],
  tiab("K-CURE", "KCURE", "Korea Clinical Data Utilization Network for Research Excellence", "Clinical Data Utilization Network",
       "cancer public library", "cancer clinical library", "clinical library", "public library") + " AND (cancer[tiab] OR neoplasm*[tiab] OR tumor[tiab])",
  "kcure", "공공 라이브러리 → k-1(맞춤형) 또는 암종별 표본·병기, 임상 라이브러리 → 저자 소속 병원 × 암종")

# ============================================================ 의료데이터 중심병원 · 병원 단독 데이터 (소속 + 주제)
H = {  # 병원 소속 표현
    "김안과": ad("Kim's Eye Hospital"), "길": ad("Gachon University Gil", "Gil Medical Center"), "강남성심": ad("Kangnam Sacred Heart"),
    "강동경희": ad("Kyung Hee University Hospital at Gangdong", "Kyung Hee University Gangdong"), "강릉아산": ad("Gangneung Asan"),
    "강북삼성": ad("Kangbuk Samsung"), "강원대": ad("Kangwon National University Hospital"), "건국대": ad("Konkuk University Medical Center", "Konkuk University Hospital", "Konkuk University School of Medicine"),
    "건양대": ad("Konyang University"), "경북대": ad("Kyungpook National University Hospital"), "칠곡경북대": ad("Kyungpook National University Chilgok"),
    "계명대": ad("Keimyung University Dongsan", "Keimyung University School of Medicine"), "고려대": ad("Korea University Anam", "Korea University Guro", "Korea University Ansan", "Korea University College of Medicine"),
    "국립암센터": ad("National Cancer Center, Goyang", "National Cancer Center Korea", "National Cancer Center, Korea"),
    "동국대일산": ad("Dongguk University Ilsan"), "부산대": ad("Pusan National University Hospital"), "양산부산대": ad("Pusan National University Yangsan"),
    "분당서울대": ad("Seoul National University Bundang"), "삼성서울": ad("Samsung Medical Center"), "삼성창원": ad("Samsung Changwon"),
    "서울대": ad("Seoul National University Hospital"), "서울성모": ad("Seoul St. Mary's Hospital", "Seoul St Mary's Hospital"),
    "서울아산": ad("Asan Medical Center"), "세브란스": ad("Severance Hospital", "Yonsei University College of Medicine"),
    "원주세브란스": ad("Wonju Severance", "Yonsei University Wonju"), "아주대": ad("Ajou University"), "울산대": ad("Ulsan University Hospital"),
    "이화": ad("Ewha Womans University Seoul Hospital", "Ewha Womans University Mokdong"), "전남대": ad("Chonnam National University Hospital"),
    "화순전남대": ad("Chonnam National University Hwasun"), "전북대": ad("Jeonbuk National University", "Chonbuk National University"),
    "중앙대": ad("Chung-Ang University Hospital", "Chung-Ang University College of Medicine"), "분당차": ad("CHA Bundang"),
    "춘천성심": ad("Chuncheon Sacred Heart"), "충남대": ad("Chungnam National University Hospital"), "충북대": ad("Chungbuk National University Hospital"),
    "한길안과": ad("HanGil Eye Hospital"), "한림대성심": ad("Hallym University Sacred Heart"), "한양대": ad("Hanyang University"),
}
CDM = tiab("common data model", "OMOP", "OMOP-CDM", "OHDSI", "clinical data warehouse", "CDW")

D = [  # (제공 코드, 병원, 주제 검색어, 데이터 성격 단어 필요 여부)
    ("1-4", "김안과", tiab("optic neuropathy", "optic neuritis", "ischemic optic neuropathy"), False),
    ("1-5", "김안과", tiab("optic neuropathy", "optic neuritis") + " AND " + tiab("image", "images", "photograph", "fundus", "OCT", "deep learning"), False),
    ("1-3", "길", tiab("colonoscopy", "colonoscopic"), False),
    ("7-17", "강남성심", tiab("specular microscopy", "corneal endothelium", "endothelial cell density"), False),
    ("7-1", "강동경희", "asthma[tiab]", False), ("7-2", "강동경희", "pneumonia[tiab]", False),
    ("7-3", "강릉아산", tiab("colorectal cancer", "colon cancer", "rectal cancer"), True), ("7-4", "강릉아산", tiab("breast cancer"), True),
    ("3-1", "강북삼성", tiab("hepatitis", "HBV", "HCV"), True),
    ("7-5", "강원대", tiab("COPD", "chronic obstructive pulmonary disease"), False), ("7-6", "강원대", tiab("prostate cancer"), False),
    ("7-7", "강원대", tiab("respiratory failure"), False),
    ("5-32", "건국대", tiab("thyroid cancer") + " AND " + tiab("osteoporosis", "bone mineral density"), False),
    ("5-34", "건국대", tiab("ovarian cancer") + " AND " + tiab("erythropoiesis-stimulating", "erythropoietin", "ESA"), False),
    ("5-33", "건국대", tiab("small cell lung cancer", "SCLC") + " AND " + tiab("elderly", "octogenarian", "older"), False),
    ("1-1", "건양대", "pneumonia[tiab]", True),
    ("2-18", "경북대", CDM, False), ("2-20", "경북대", tiab("COVID-19", "SARS-CoV-2"), True), ("2-19", "경북대", "stroke[tiab]", True),
    ("4-1", "계명대", tiab("infectious disease", "infection", "bacteremia", "sepsis"), True),
    ("4-8", "계명대", tiab("abdominal radiograph", "abdominal X-ray", "abdominal radiography") + " AND " + tiab("pediatric", "children"), False),
    ("4-9", "계명대", tiab("chest radiograph", "chest X-ray") + " AND " + tiab("neonate", "neonatal", "preterm", "premature"), False),
    ("4-2", "계명대", tiab("colorectal cancer", "colon cancer") + " AND " + tiab("surgery", "resection", "colectomy"), False),
    ("4-3", "계명대", tiab("neurological", "neurology", "epilepsy", "Parkinson", "dementia", "stroke"), True),
    ("4-4", "계명대", tiab("rotator cuff") + " AND " + tiab("massive", "arthropathy", "arthritis"), False),
    ("4-6", "계명대", tiab("dizziness", "vertigo") + " AND " + tiab("autonomic"), False),
    ("4-5", "계명대", tiab("preeclampsia", "pregnancy-induced hypertension", "gestational hypertension") + " AND " + tiab("retina", "ocular", "eye", "choroid"), False),
    ("4-7", "계명대", tiab("respiratory disease", "asthma", "COPD", "pneumonia"), True),
    ("1-2", "고려대", tiab("thyroid cancer"), True),
    ("4-10", "동국대일산", tiab("diabetes", "diabetic"), True),
    ("2-01", "부산대", CDM, False), ("2-06", "부산대", tiab("myocardial infarction", "AMI"), True),
    ("4-11", "분당서울대", tiab("waveform", "biosignal", "vital sign", "physiological signal"), False),
    ("4-12", "분당서울대", tiab("vital sign", "HL7", "biosignal", "monitoring data"), False),
    ("3-2", "삼성서울", tiab("COPD", "chronic obstructive pulmonary disease"), True),
    ("3-4", "삼성서울", tiab("nursing") + " AND " + tiab("voice", "speech", "audio"), False),
    ("3-6", "삼성서울", tiab("hospital guideline", "operating guideline", "large language model", "LLM") , False),
    ("3-3", "삼성서울", tiab("knee") + " AND " + tiab("arthroplasty", "registry", "osteoarthritis"), False),
    ("3-5", "삼성서울", tiab("voice of customer", "patient complaint", "patient complaints", "patient feedback"), False),
    ("3-7", "삼성창원", tiab("health screening", "health check-up", "health checkup", "health examination"), False),
    ("4-27", "서울대", tiab("electrocardiogram", "ECG") + " AND " + CDM, False),
    ("4-28", "서울대", tiab("health screening", "health check-up", "health checkup", "health examination"), False),
    ("4-30", "서울대", tiab("digital pathology", "whole slide image", "whole-slide image", "pathology image"), False),
    ("4-22", "서울대", CDM, False),
    ("4-29", "서울대", tiab("PACS", "medical imaging archive") + " AND " + tiab("deep learning", "artificial intelligence", "dataset"), False),
    ("4-23", "서울대", tiab("VitalDB", "Vital DB", "vital recorder"), False),
    ("4-24", "서울대", tiab("Healthcare System Gangnam Center", "health promotion center", "Gangnam Center"), False),
    ("4-25", "서울대", tiab("biobank", "Korea Biobank Network", "KBN", "human biospecimen"), False),
    ("4-26", "서울대", tiab("transplantation", "transplant") + " AND " + tiab("registry", "cohort"), False),
    ("5-10", "서울성모", tiab("chronic kidney disease", "CKD") + " AND " + tiab("hyperkalemia", "potassium"), False),
    ("5-14", "서울성모", tiab("KTAS", "Korean Triage and Acuity Scale") + " AND " + tiab("pediatric", "children"), False),
    ("5-7", "서울성모", tiab("PCR", "polymerase chain reaction") + " AND " + tiab("COVID-19", "SARS-CoV-2", "respiratory virus"), False),
    ("5-1", "서울성모", tiab("hepatocellular carcinoma", "liver cancer", "HCC"), True),
    ("5-8", "서울성모", tiab("prostate biopsy", "transperineal", "transrectal"), False),
    ("5-6", "서울성모", tiab("endoscopic sinus surgery", "sinus surgery", "chronic rhinosinusitis"), False),
    ("5-13", "서울성모", tiab("digital pathology", "whole slide image", "whole-slide image"), False),
    ("5-5", "서울성모", tiab("stress hyperglycemia") + " OR (" + tiab("hyperglycemia") + " AND " + tiab("pediatric emergency", "children") + ")", False),
    ("5-12", "서울성모", tiab("orbital", "orbit") + " AND " + tiab("imaging", "computed tomography", "MRI"), False),
    ("5-4", "서울성모", tiab("RNFL", "retinal nerve fiber layer", "ETDRS", "cup-to-disc"), False),
    ("5-2", "서울성모", tiab("hematopoietic stem cell transplantation", "HSCT", "allogeneic") + " AND " + tiab("cause of death", "mortality", "non-relapse"), False),
    ("5-11", "서울성모", tiab("vaginal bleeding") + " AND " + tiab("pregnancy", "preterm"), False),
    ("5-3", "서울성모", tiab("asthma-COPD overlap", "asthma and COPD", "asthma COPD"), False),
    ("5-9", "서울성모", tiab("COVID-19", "SARS-CoV-2") + " AND " + tiab("influenza"), False),
    ("5-16", "서울아산", tiab("medical intensive care unit", "MICU", "intensive care unit"), True),
    ("5-15", "서울아산", tiab("cardiovascular disease", "coronary artery disease", "heart failure"), True),
    ("5-17", "서울아산", "asthma[tiab]", True),
    ("5-18", "서울아산", tiab("valvular heart disease", "valve") + " AND " + tiab("chest radiograph", "chest X-ray"), False),
    ("6-1", "세브란스", tiab("electrocardiogram", "ECG", "12-lead") + " AND " + tiab("deep learning", "artificial intelligence", "rest"), False),
    ("6-3", "세브란스", CDM + " OR " + tiab("Severance Clinical Research Analysis Portal", "SCRAP"), False),
    ("6-2", "세브란스", tiab("Yonsei Cancer Data Library", "YCDL", "cancer data library"), False),
    ("6-8", "세브란스", tiab("SEBICS", "Severance biosignal", "intensive care unit") + " AND " + tiab("biosignal", "vital sign", "waveform"), False),
    ("7-10", "울산대", tiab("health screening", "health check-up", "health examination"), False),
    ("7-8", "울산대", tiab("COVID-19", "SARS-CoV-2"), True), ("7-9", "울산대", tiab("cardiovascular risk", "cerebrovascular", "cardio-cerebrovascular"), True),
    ("6-17", "원주세브란스", tiab("diabetes") + " AND " + tiab("lifelog", "wearable", "mobile health", "mHealth"), False),
    ("6-18", "원주세브란스", tiab("metabolic syndrome") + " AND " + tiab("lifelog", "wearable", "mobile health", "mHealth"), False),
    ("6-19", "원주세브란스", tiab("cohort", "KoGES", "ARIRANG"), False),
    ("4-37", "이화", CDM, False), ("4-38", "이화", tiab("INFINITT", "imaging platform", "PACS"), False),
    ("4-36", "이화", tiab("percutaneous coronary intervention", "PCI", "coronary intervention"), True),
    ("4-35", "이화", tiab("ischemic stroke"), True),
    ("2-10", "전남대", CDM, False), ("2-11", "전남대", tiab("coronary artery disease", "acute myocardial infarction", "coronary"), True),
    ("2-13", "전남대", tiab("bacteremia", "bloodstream infection"), False), ("2-16", "전남대", tiab("gastrointestinal bleeding", "GI bleeding"), False),
    ("2-14", "전남대", tiab("chronic low back pain", "low back pain"), False), ("2-12", "전남대", tiab("arrhythmia", "atrial fibrillation"), True),
    ("2-15", "전남대", tiab("severe trauma", "major trauma", "trauma center"), False),
    ("2-17", "화순전남대", CDM, False),
    ("1-6", "전북대", tiab("cardiovascular disease", "coronary artery disease", "heart failure", "myocardial infarction"), True),
    ("5-31", "중앙대", tiab("potentially inappropriate medication", "potentially inappropriate medications", "PIM") + " AND " + tiab("renal function", "kidney function", "eGFR"), False),
    ("5-29", "중앙대", tiab("meniscus", "meniscal tear") + " AND " + tiab("MRI", "magnetic resonance") + " AND " + tiab("deep learning", "artificial intelligence"), False),
    ("5-30", "중앙대", tiab("anterior cruciate ligament", "ACL") + " AND " + tiab("stress radiograph", "stress test", "laxity"), False),
    ("3-10", "분당차", tiab("infertility", "in vitro fertilization", "IVF", "assisted reproductive"), True),
    ("3-9", "분당차", tiab("obstetric", "gynecologic", "pregnancy"), True),
    ("7-13", "춘천성심", "tuberculosis[tiab]", True), ("7-14", "춘천성심", tiab("carotid ultrasound", "carotid intima-media", "carotid plaque"), False),
    ("4-39", "충남대", tiab("colorectal cancer", "colon cancer"), True), ("4-40", "충남대", tiab("gastric cancer", "stomach cancer"), True),
    ("4-41", "충남대", "asthma[tiab]", True), ("4-42", "충남대", "pneumonia[tiab]", True), ("4-43", "충남대", tiab("lung cancer"), True),
    ("4-57", "충북대", tiab("thyroid cancer") + " AND " + tiab("recurrence", "recurrent"), False),
    ("4-59", "충북대", "sepsis[tiab] AND " + tiab("intensive care unit", "ICU"), False),
    ("2-21", "칠곡경북대", CDM, False), ("2-22", "칠곡경북대", tiab("COVID-19", "SARS-CoV-2"), True),
    ("7-15", "한길안과", tiab("diabetic retinopathy"), False), ("7-16", "한길안과", tiab("age-related macular degeneration", "AMD"), False),
    ("7-19", "한림대성심", CDM, False), ("7-18", "한림대성심", tiab("eye movement", "nystagmus", "video-oculography", "oculomotor"), False),
    ("3-8", "한양대", tiab("hip fracture", "femoral neck fracture", "intertrochanteric fracture", "periprosthetic fracture"), False),
    ("2-07", "양산부산대", CDM, False), ("2-09", "양산부산대", tiab("respiratory failure") + " AND " + tiab("pediatric", "children", "infant"), False),
    ("2-08", "양산부산대", tiab("breast cancer"), True),
]
for code, hosp, topic, need_db in D:
    q(f"H_{code}", [code], f"{H[hosp]} AND ({topic})" + (f" AND {DBWORDS}" if need_db else ""), note=f"{hosp} 단독 데이터")

# 보빅 국립대병원 CDM (부산대·전남대·경북대 공동)
q("BOBIG_CDM", ["DS-071", "DS-072", "DS-073", "DS-074", "DS-075", "DS-076", "DS-077", "DS-078"],
  f"({H['부산대']} OR {H['전남대']} OR {H['경북대']}) AND {CDM}", note="국립대병원 3곳 CDM")

# K-CURE 임상 라이브러리 배분용: 병원 × 암종 (kcure 규칙에서 씀)
KCURE_HOSP = {
    "건양대": ["Konyang University"], "고려대": ["Korea University"], "국립암센터": ["National Cancer Center"],
    "길": ["Gachon University", "Gil Medical Center"], "대구가톨릭": ["Daegu Catholic University"], "동국대일산": ["Dongguk University Ilsan"],
    "보라매": ["Boramae"], "부산대": ["Pusan National University"], "분당서울대": ["Seoul National University Bundang"],
    "삼성서울": ["Samsung Medical Center"], "서울대": ["Seoul National University Hospital", "Seoul National University College of Medicine"],
    "서울아산": ["Asan Medical Center"], "세브란스": ["Severance", "Yonsei University"], "아주대": ["Ajou University"],
    "울산대": ["Ulsan University Hospital"], "전북대": ["Jeonbuk National University", "Chonbuk National University"],
    "한림대": ["Hallym University"], "화순전남대": ["Chonnam National University Hwasun", "Chonnam National University"],
}
CANCER = {"간암": ["hepatocellular", "liver cancer", "HCC"], "대장암": ["colorectal", "colon cancer", "rectal cancer"],
          "위암": ["gastric cancer", "stomach cancer"], "유방암": ["breast cancer"], "폐암": ["lung cancer", "NSCLC"],
          "췌장암": ["pancreatic cancer", "pancreatic ductal"], "신장암": ["renal cell carcinoma", "kidney cancer", "RCC"],
          "전립선암": ["prostate cancer"]}

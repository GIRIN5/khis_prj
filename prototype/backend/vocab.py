"""프로토타입 표준 어휘 (OMOP 구조).

* 진단·검사·약품·처치·방문 개념과 '계열(상위 개념)' → 하위 개념 관계를 담는다.
* concept_id
    - 처음부터 있던 15개(제2형 당뇨병 201826, 메트포르민 1503297 등)와 성별·방문 유형은 OHDSI 표준 ID
    - 나머지는 OMOP 규칙상 '기관 자체 개념' 대역(2,000,000,000 이상)의 프로토타입 ID
  → 원천 코드(진단 KCD-8, 검사 LOINC, 약품 ATC)는 실제 코드를 넣었지만,
    실제 사업에서는 Athena(https://athena.ohdsi.org) 공식 어휘로 ID를 교체·검증해야 한다.
"""

LOCAL = 2_000_000_000          # OMOP 로컬 개념 대역 시작
_seq = {"n": 0}


def _id():
    _seq["n"] += 1
    return LOCAL + _seq["n"]


CONCEPTS = []        # (concept_id, concept_name, 한글명, domain, vocabulary, concept_code, 동의어, 단위)
CLASS = {}           # concept_id → '계열' | '개별'
PARENTS = []         # (하위 concept_id, 상위 concept_id)
SRC = {}             # concept_id → 원천코드 목록 (검색용)
KEY = {}             # 내부 키 → concept_id (합성데이터 생성기에서 사용)


def _add(key, cid, eng, kor, domain, vocab, code, syn=(), unit=None, cls="개별", parent=None, src=()):
    cid = cid or _id()
    CONCEPTS.append((cid, eng, kor, domain, vocab, code, list(syn), unit))
    CLASS[cid] = cls
    SRC[cid] = [s for s in ([code] + list(src)) if s]
    if parent:
        PARENTS.append((cid, KEY[parent]))
    KEY[key] = cid
    return cid


def _group(key, eng, kor, domain, vocab, code, syn=(), parent=None):
    return _add(key, None, eng, kor, domain, vocab, code, syn, cls="계열", parent=parent)


# ===================================================================== 공통 (OHDSI 표준 ID)
for c in [(8507, "MALE", "남성", "Gender", "Gender", "M", ["남", "남자", "남성"]),
          (8532, "FEMALE", "여성", "Gender", "Gender", "F", ["여", "여자", "여성"]),
          (32817, "EHR", "전자의무기록", "Type Concept", "Type Concept", "OMOP4976890", []),
          (8554, "percent", "%", "Unit", "UCUM", "%", []),
          (8840, "milligram per deciliter", "mg/dL", "Unit", "UCUM", "mg/dL", [])]:
    CONCEPTS.append((*c, None)); CLASS[c[0]] = "개별"; SRC[c[0]] = []

# ===================================================================== 방문 (Visit)
_add("v_ip", 9201, "Inpatient Visit", "입원", "Visit", "Visit", "IP", ["입원", "입원환자"])
_add("v_op", 9202, "Outpatient Visit", "외래", "Visit", "Visit", "OP", ["외래", "외래방문"])
_add("v_er", 9203, "Emergency Room Visit", "응급실 방문", "Visit", "Visit", "ER", ["응급", "응급실", "ER"])

# ===================================================================== 진단 (Condition) - 원천코드 KCD-8
C = "Condition"
_group("g_dm", "Diabetes mellitus", "당뇨병(계열)", C, "KCD8", "E10-E14", ["당뇨병 전체", "당뇨 전체"])
_add("t1dm", None, "Type 1 diabetes mellitus", "제1형 당뇨병", C, "KCD8", "E10", ["1형당뇨", "제1형당뇨", "T1DM", "소아당뇨"], parent="g_dm")
_add("t2dm", 201826, "Type 2 diabetes mellitus", "제2형 당뇨병", C, "SNOMED", "44054006",
     ["당뇨", "당뇨병", "제2형당뇨", "2형당뇨", "DM", "T2DM"], parent="g_dm", src=["E11"])
_add("dm_neph", None, "Diabetic nephropathy", "당뇨병성 신증", C, "KCD8", "E11.2", ["당뇨신증", "당뇨병신증"], parent="t2dm")
_add("dm_retino", None, "Diabetic retinopathy", "당뇨병성 망막병증", C, "KCD8", "E11.3", ["당뇨망막병증"], parent="t2dm")

_group("g_htn", "Hypertensive diseases", "고혈압성 질환(계열)", C, "KCD8", "I10-I15", ["고혈압 전체"])
_add("htn", 320128, "Essential hypertension", "본태성 고혈압", C, "SNOMED", "59621000", ["고혈압", "HTN"], parent="g_htn", src=["I10"])
_add("htn_heart", None, "Hypertensive heart disease", "고혈압성 심장병", C, "KCD8", "I11", ["고혈압성심질환"], parent="g_htn")

_group("g_ihd", "Ischemic heart disease", "허혈성 심장질환(계열)", C, "KCD8", "I20-I25", ["허혈성심질환", "관상동맥질환", "CAD"])
_add("angina", None, "Angina pectoris", "협심증", C, "KCD8", "I20", ["협심증"], parent="g_ihd")
_add("mi", 4329847, "Myocardial infarction", "심근경색", C, "SNOMED", "22298006",
     ["심근경색", "심근경색증", "MI", "심장마비", "급성심근경색", "AMI"], parent="g_ihd", src=["I21"])
_add("cihd", None, "Chronic ischemic heart disease", "만성 허혈성 심장병", C, "KCD8", "I25", [], parent="g_ihd")

_group("g_heart", "Other heart diseases", "기타 심장질환(계열)", C, "KCD8", "I30-I52", [])
_add("hf", None, "Heart failure", "심부전", C, "KCD8", "I50", ["심부전", "심장기능상실", "HF"], parent="g_heart")
_add("af", None, "Atrial fibrillation", "심방세동", C, "KCD8", "I48", ["심방세동", "AF", "Afib", "부정맥"], parent="g_heart")

_group("g_cvd", "Cerebrovascular diseases", "뇌혈관질환(계열)", C, "KCD8", "I60-I69", ["뇌졸중 전체", "뇌혈관질환"])
_add("stroke", 381316, "Cerebrovascular accident", "뇌경색(뇌졸중)", C, "SNOMED", "230690007",
     ["뇌졸중", "중풍", "뇌경색", "허혈성뇌졸중"], parent="g_cvd", src=["I63"])
_add("ich", None, "Intracerebral hemorrhage", "뇌내출혈", C, "KCD8", "I61", ["뇌출혈", "출혈성뇌졸중"], parent="g_cvd")
_add("tia", None, "Transient ischemic attack", "일과성 허혈발작", C, "KCD8", "G45", ["TIA", "일과성뇌허혈"], parent="g_cvd")

_group("g_vasc", "Vascular diseases", "혈관·혈전 질환(계열)", C, "KCD8", "I26,I70-I80", [])
_add("dvt", None, "Deep vein thrombosis", "심부정맥혈전증", C, "KCD8", "I80", ["DVT", "정맥혈전"], parent="g_vasc")
_add("pe", None, "Pulmonary embolism", "폐색전증", C, "KCD8", "I26", ["PE", "폐동맥색전증"], parent="g_vasc")
_add("pad", None, "Peripheral arterial disease", "말초동맥질환", C, "KCD8", "I73.9", ["PAD", "말초혈관질환"], parent="g_vasc")

_group("g_endo", "Endocrine and metabolic diseases", "내분비·대사 질환(계열)", C, "KCD8", "E00-E90", [])
_add("lipid", 432867, "Hyperlipidemia", "고지혈증", C, "SNOMED", "55822004", ["고지혈증", "이상지질혈증", "고콜레스테롤"], parent="g_endo", src=["E78"])
_add("obesity", None, "Obesity", "비만", C, "KCD8", "E66", ["비만", "비만증"], parent="g_endo")
_add("hypothy", None, "Hypothyroidism", "갑상선기능저하증", C, "KCD8", "E03", ["갑상선저하증", "갑상샘기능저하"], parent="g_endo")
_add("hyperthy", None, "Hyperthyroidism", "갑상선기능항진증", C, "KCD8", "E05", ["갑상선항진증", "그레이브스병"], parent="g_endo")

_group("g_kidney", "Renal failure", "신장질환(계열)", C, "KCD8", "N17-N19", ["신부전 전체", "콩팥병"])
_add("ckd", 46271022, "Chronic kidney disease", "만성 콩팥병", C, "SNOMED", "709044004",
     ["만성콩팥병", "만성신장병", "만성신부전", "CKD", "신장병"], parent="g_kidney", src=["N18"])
_add("aki", None, "Acute kidney injury", "급성 신손상", C, "KCD8", "N17", ["급성신부전", "AKI", "급성신손상"], parent="g_kidney")

_group("g_resp", "Respiratory diseases", "호흡기질환(계열)", C, "KCD8", "J00-J99", [])
_add("asthma", 317009, "Asthma", "천식", C, "SNOMED", "195967001", ["천식"], parent="g_resp", src=["J45"])
_add("copd", 255573, "Chronic obstructive lung disease", "만성 폐쇄성 폐질환", C, "SNOMED", "13645005",
     ["COPD", "만성폐쇄성폐질환", "폐쇄성폐질환", "폐기종"], parent="g_resp", src=["J44"])
_add("pneumonia", None, "Pneumonia", "폐렴", C, "KCD8", "J18", ["폐렴"], parent="g_resp")

_group("g_liver", "Liver diseases", "간질환(계열)", C, "KCD8", "K70-K77,B18", ["간질환"])
_add("nafld", None, "Nonalcoholic fatty liver disease", "비알코올성 지방간", C, "KCD8", "K76.0", ["지방간", "NAFLD", "MASLD"], parent="g_liver")
_add("cirrhosis", None, "Liver cirrhosis", "간경변증", C, "KCD8", "K74", ["간경화", "간경변"], parent="g_liver")
_add("hbv", None, "Chronic viral hepatitis B", "만성 B형간염", C, "KCD8", "B18.1", ["B형간염", "HBV"], parent="g_liver")

_add("gerd", None, "Gastro-esophageal reflux disease", "위식도역류병", C, "KCD8", "K21", ["역류성식도염", "GERD"])

_group("g_cancer", "Malignant neoplasms", "악성 신생물(암, 계열)", C, "KCD8", "C00-C97", ["암", "암 전체", "악성종양", "신생물"])
_add("ca_stomach", None, "Malignant neoplasm of stomach", "위암", C, "KCD8", "C16", ["위암"], parent="g_cancer")
_add("ca_colon", None, "Malignant neoplasm of colon", "대장암", C, "KCD8", "C18", ["대장암", "결장암"], parent="g_cancer")
_add("ca_lung", None, "Malignant neoplasm of bronchus and lung", "폐암", C, "KCD8", "C34", ["폐암"], parent="g_cancer")
_add("ca_breast", None, "Malignant neoplasm of breast", "유방암", C, "KCD8", "C50", ["유방암"], parent="g_cancer")
_add("ca_liver", None, "Malignant neoplasm of liver", "간암", C, "KCD8", "C22", ["간암", "간세포암", "HCC"], parent="g_cancer")
_add("ca_thyroid", None, "Malignant neoplasm of thyroid gland", "갑상선암", C, "KCD8", "C73", ["갑상선암", "갑상샘암"], parent="g_cancer")
_add("ca_prostate", None, "Malignant neoplasm of prostate", "전립선암", C, "KCD8", "C61", ["전립선암"], parent="g_cancer")

_group("g_neuro", "Neurological and mental disorders", "신경·정신 질환(계열)", C, "KCD8", "F00-F99,G00-G99", [])
_add("dementia", None, "Dementia", "치매", C, "KCD8", "F03", ["치매", "인지장애"], parent="g_neuro")
_add("alzheimer", None, "Alzheimer disease", "알츠하이머병", C, "KCD8", "G30", ["알츠하이머"], parent="dementia")
_add("parkinson", None, "Parkinson disease", "파킨슨병", C, "KCD8", "G20", ["파킨슨"], parent="g_neuro")
_add("depression", None, "Depressive episode", "우울증", C, "KCD8", "F32", ["우울증", "우울장애"], parent="g_neuro")

_group("g_msk", "Musculoskeletal diseases", "근골격 질환(계열)", C, "KCD8", "M00-M99", [])
_add("osteopor", None, "Osteoporosis", "골다공증", C, "KCD8", "M81", ["골다공증"], parent="g_msk")
_add("ra", None, "Rheumatoid arthritis", "류마티스관절염", C, "KCD8", "M06", ["류마티스", "RA"], parent="g_msk")
_add("knee_oa", None, "Osteoarthritis of knee", "무릎 골관절염", C, "KCD8", "M17", ["퇴행성관절염", "무릎관절염", "골관절염"], parent="g_msk")
_add("gout", None, "Gout", "통풍", C, "KCD8", "M10", ["통풍"], parent="g_msk")

_group("g_inf", "Infectious diseases", "감염질환(계열)", C, "KCD8", "A00-B99,U07", [])
_add("sepsis", None, "Sepsis", "패혈증", C, "KCD8", "A41", ["패혈증", "sepsis"], parent="g_inf")
_add("covid", None, "COVID-19", "코로나19", C, "KCD8", "U07.1", ["코로나", "COVID", "코로나바이러스감염증"], parent="g_inf")

# ===================================================================== 검사 (Measurement) - 원천코드 LOINC
M = "Measurement"
# key: (단위 concept, 단위, 정상 하한, 정상 상한, 원내코드 약어)
LAB = {}


def _lab(key, cid, eng, kor, loinc, syn, unit, unit_cid, lo, hi, abbr, parent):
    i = _add(key, cid, eng, kor, M, "LOINC", loinc, syn, unit=unit, parent=parent)
    LAB[i] = {"unit_cid": unit_cid, "unit": unit, "lo": lo, "hi": hi, "abbr": abbr}
    return i


_group("g_lab_dm", "Glycemic tests", "혈당 검사(계열)", M, "LOINC", "panel-glu", ["혈당검사"])
_lab("hba1c", 3004410, "Hemoglobin A1c/Hemoglobin.total in Blood", "당화혈색소(HbA1c)", "4548-4", ["HbA1c", "당화혈색소", "A1c"], "%", 8554, 4.0, 5.6, "HBA1C", "g_lab_dm")
_lab("glu", 3004501, "Glucose [Mass/volume] in Serum or Plasma", "혈당", "2345-7", ["혈당", "공복혈당", "glucose", "FBS"], "mg/dL", 8840, 70, 99, "GLU", "g_lab_dm")
_group("g_lab_lipid", "Lipid panel", "지질 검사(계열)", M, "LOINC", "panel-lipid", ["지질검사", "콜레스테롤검사"])
_lab("tchol", None, "Cholesterol [Mass/volume] in Serum or Plasma", "총콜레스테롤", "2093-3", ["총콜레스테롤", "TC"], "mg/dL", 8840, 0, 199, "TCHOL", "g_lab_lipid")
_lab("ldl", 3028437, "Cholesterol in LDL [Mass/volume] in Serum or Plasma by calculation", "LDL 콜레스테롤", "13457-7", ["LDL", "엘디엘", "나쁜콜레스테롤"], "mg/dL", 8840, 0, 129, "LDL", "g_lab_lipid")
_lab("hdl", None, "Cholesterol in HDL [Mass/volume] in Serum or Plasma", "HDL 콜레스테롤", "2085-9", ["HDL", "좋은콜레스테롤"], "mg/dL", 8840, 40, 999, "HDL", "g_lab_lipid")
_lab("tg", None, "Triglyceride [Mass/volume] in Serum or Plasma", "중성지방", "2571-8", ["중성지방", "TG", "트리글리세리드"], "mg/dL", 8840, 0, 149, "TG", "g_lab_lipid")
_group("g_lab_renal", "Renal function tests", "신기능 검사(계열)", M, "LOINC", "panel-renal", ["신장기능검사", "신기능"])
_lab("cr", 3016723, "Creatinine [Mass/volume] in Serum or Plasma", "크레아티닌", "2160-0", ["크레아티닌", "creatinine", "Cr"], "mg/dL", 8840, 0.6, 1.2, "CREA", "g_lab_renal")
_lab("egfr", None, "Glomerular filtration rate/1.73 sq M.predicted", "사구체여과율(eGFR)", "62238-1", ["eGFR", "사구체여과율", "GFR"], "mL/min/1.73m2", None, 90, 120, "EGFR", "g_lab_renal")
_lab("bun", None, "Urea nitrogen [Mass/volume] in Serum or Plasma", "요소질소(BUN)", "3094-0", ["BUN", "요소질소"], "mg/dL", 8840, 7, 20, "BUN", "g_lab_renal")
_lab("uacr", None, "Albumin/Creatinine [Mass Ratio] in Urine", "소변 알부민/크레아티닌비", "9318-7", ["UACR", "미세알부민뇨", "알부민뇨"], "mg/g", None, 0, 29, "UACR", "g_lab_renal")
_group("g_lab_liver", "Liver function tests", "간기능 검사(계열)", M, "LOINC", "panel-liver", ["간기능검사", "간수치"])
_lab("ast", None, "Aspartate aminotransferase [Enzymatic activity/volume] in Serum or Plasma", "AST", "1920-8", ["AST", "GOT"], "U/L", None, 0, 40, "AST", "g_lab_liver")
_lab("alt", None, "Alanine aminotransferase [Enzymatic activity/volume] in Serum or Plasma", "ALT", "1742-6", ["ALT", "GPT"], "U/L", None, 0, 40, "ALT", "g_lab_liver")
_lab("tbil", None, "Bilirubin.total [Mass/volume] in Serum or Plasma", "총빌리루빈", "1975-2", ["빌리루빈", "T-bil"], "mg/dL", 8840, 0.2, 1.2, "TBIL", "g_lab_liver")
_lab("alb", None, "Albumin [Mass/volume] in Serum or Plasma", "알부민", "1751-7", ["알부민"], "g/dL", None, 3.5, 5.2, "ALB", "g_lab_liver")
_group("g_lab_cbc", "Complete blood count", "일반혈액 검사(계열)", M, "LOINC", "panel-cbc", ["CBC", "혈구검사"])
_lab("hb", None, "Hemoglobin [Mass/volume] in Blood", "혈색소(Hb)", "718-7", ["혈색소", "헤모글로빈", "Hb"], "g/dL", None, 12, 17, "HB", "g_lab_cbc")
_lab("wbc", None, "Leukocytes [#/volume] in Blood", "백혈구", "6690-2", ["백혈구", "WBC"], "10^3/uL", None, 4, 10, "WBC", "g_lab_cbc")
_lab("plt", None, "Platelets [#/volume] in Blood", "혈소판", "777-3", ["혈소판", "PLT"], "10^3/uL", None, 150, 400, "PLT", "g_lab_cbc")
_group("g_lab_etc", "Chemistry and cardiac markers", "전해질·염증·심장표지자(계열)", M, "LOINC", "panel-etc", [])
_lab("na", None, "Sodium [Moles/volume] in Serum or Plasma", "나트륨", "2951-2", ["나트륨", "Na"], "mmol/L", None, 135, 145, "NA", "g_lab_etc")
_lab("k", None, "Potassium [Moles/volume] in Serum or Plasma", "칼륨", "2823-3", ["칼륨", "포타슘", "K"], "mmol/L", None, 3.5, 5.1, "K", "g_lab_etc")
_lab("crp", None, "C reactive protein [Mass/volume] in Serum or Plasma", "C반응단백(CRP)", "1988-5", ["CRP", "염증수치"], "mg/dL", 8840, 0, 0.5, "CRP", "g_lab_etc")
_lab("ntprobnp", None, "Natriuretic peptide.B prohormone N-Terminal [Mass/volume] in Serum or Plasma", "NT-proBNP", "33762-6", ["NT-proBNP", "BNP"], "pg/mL", None, 0, 125, "NTBNP", "g_lab_etc")
_lab("trop", None, "Troponin I.cardiac [Mass/volume] in Serum or Plasma", "트로포닌 I", "10839-9", ["트로포닌", "TnI"], "ng/mL", None, 0, 0.04, "TNI", "g_lab_etc")
_lab("tsh", None, "Thyrotropin [Units/volume] in Serum or Plasma", "갑상선자극호르몬(TSH)", "3016-3", ["TSH", "갑상선자극호르몬"], "mIU/L", None, 0.4, 4.0, "TSH", "g_lab_etc")
_lab("ua", None, "Urate [Mass/volume] in Serum or Plasma", "요산", "3084-1", ["요산", "uric acid"], "mg/dL", 8840, 3.5, 7.2, "UA", "g_lab_etc")
_group("g_vital", "Vital signs and body measures", "활력징후·신체계측(계열)", M, "LOINC", "panel-vital", ["활력징후", "바이탈"])
_lab("sbp", None, "Systolic blood pressure", "수축기 혈압", "8480-6", ["수축기혈압", "SBP", "혈압"], "mmHg", None, 90, 119, "SBP", "g_vital")
_lab("dbp", None, "Diastolic blood pressure", "이완기 혈압", "8462-4", ["이완기혈압", "DBP"], "mmHg", None, 60, 79, "DBP", "g_vital")
_lab("bmi", None, "Body mass index (BMI) [Ratio]", "체질량지수(BMI)", "39156-5", ["BMI", "체질량지수"], "kg/m2", None, 18.5, 22.9, "BMI", "g_vital")

# 단위 개념: 검사마다 단위 concept 을 붙인다 (없으면 '단위 누락' 품질오류로 잡히므로)
_UNIT_IDS = {"%": 8554, "mg/dL": 8840}
for _i, _l in LAB.items():
    if _l["unit_cid"] is None:
        if _l["unit"] not in _UNIT_IDS:
            _UNIT_IDS[_l["unit"]] = _add(f"unit_{_l['unit']}", None, _l["unit"], _l["unit"], "Unit", "UCUM", _l["unit"])
        _l["unit_cid"] = _UNIT_IDS[_l["unit"]]

# ===================================================================== 약품 (Drug) - 원천코드 ATC
D = "Drug"
DRUG = {}   # concept_id → 원내코드 약어


def _drug(key, cid, eng, kor, atc, syn, parent, abbr):
    i = _add(key, cid, eng, kor, D, "ATC", atc, syn, parent=parent)
    DRUG[i] = abbr
    return i


_group("d_dm", "Drugs used in diabetes", "당뇨병 치료제(계열)", D, "ATC", "A10", ["당뇨약", "혈당강하제"])
_group("d_biguanide", "Biguanides", "비구아나이드계", D, "ATC", "A10BA", [], parent="d_dm")
_drug("metformin", 1503297, "metformin", "메트포르민", "A10BA02", ["메트포르민", "metformin", "다이아벡스"], "d_biguanide", "MET")
_group("d_su", "Sulfonylureas", "설포닐우레아계", D, "ATC", "A10BB", ["SU"], parent="d_dm")
_drug("glimepiride", None, "glimepiride", "글리메피리드", "A10BB12", ["글리메피리드", "아마릴"], "d_su", "GLIM")
_drug("gliclazide", None, "gliclazide", "글리클라지드", "A10BB09", ["글리클라지드"], "d_su", "GLIC")
_group("d_dpp4", "DPP-4 inhibitors", "DPP-4 억제제", D, "ATC", "A10BH", ["DPP4", "글립틴"], parent="d_dm")
_drug("sitagliptin", None, "sitagliptin", "시타글립틴", "A10BH01", ["시타글립틴", "자누비아"], "d_dpp4", "SITA")
_drug("linagliptin", None, "linagliptin", "리나글립틴", "A10BH05", ["리나글립틴", "트라젠타"], "d_dpp4", "LINA")
_group("d_sglt2", "SGLT2 inhibitors", "SGLT2 억제제", D, "ATC", "A10BK", ["SGLT2", "글리플로진"], parent="d_dm")
_drug("dapagliflozin", None, "dapagliflozin", "다파글리플로진", "A10BK01", ["다파글리플로진", "포시가"], "d_sglt2", "DAPA")
_drug("empagliflozin", None, "empagliflozin", "엠파글리플로진", "A10BK03", ["엠파글리플로진", "자디앙"], "d_sglt2", "EMPA")
_group("d_glp1", "GLP-1 receptor agonists", "GLP-1 수용체 작용제", D, "ATC", "A10BJ", ["GLP-1", "GLP1"], parent="d_dm")
_drug("semaglutide", None, "semaglutide", "세마글루타이드", "A10BJ06", ["세마글루타이드", "오젬픽", "위고비"], "d_glp1", "SEMA")
_drug("dulaglutide", None, "dulaglutide", "둘라글루타이드", "A10BJ05", ["둘라글루타이드", "트루리시티"], "d_glp1", "DULA")
_group("d_tzd", "Thiazolidinediones", "티아졸리딘디온계", D, "ATC", "A10BG", ["TZD"], parent="d_dm")
_drug("pioglitazone", None, "pioglitazone", "피오글리타존", "A10BG03", ["피오글리타존", "액토스"], "d_tzd", "PIO")
_group("d_insulin", "Insulins and analogues", "인슐린", D, "ATC", "A10A", ["인슐린"], parent="d_dm")
_drug("ins_glargine", None, "insulin glargine", "인슐린 글라진", "A10AE04", ["글라진", "란투스"], "d_insulin", "INSG")
_drug("ins_aspart", None, "insulin aspart", "인슐린 아스파트", "A10AB05", ["아스파트", "노보래피드"], "d_insulin", "INSA")

_group("d_lipid", "Lipid modifying agents", "지질 치료제(계열)", D, "ATC", "C10", ["고지혈증약", "콜레스테롤약"])
_group("d_statin", "HMG CoA reductase inhibitors", "스타틴", D, "ATC", "C10AA", ["스타틴", "statin"], parent="d_lipid")
_drug("atorvastatin", 1545958, "atorvastatin", "아토르바스타틴", "C10AA05", ["아토르바스타틴", "리피토"], "d_statin", "ATV")
_drug("rosuvastatin", None, "rosuvastatin", "로수바스타틴", "C10AA07", ["로수바스타틴", "크레스토"], "d_statin", "ROS")
_drug("simvastatin", None, "simvastatin", "심바스타틴", "C10AA01", ["심바스타틴"], "d_statin", "SIM")
_drug("pravastatin", None, "pravastatin", "프라바스타틴", "C10AA03", ["프라바스타틴"], "d_statin", "PRA")
_drug("ezetimibe", None, "ezetimibe", "에제티미브", "C10AX09", ["에제티미브", "이지트롤"], "d_lipid", "EZE")

_group("d_htn", "Antihypertensives", "고혈압 치료제(계열)", D, "ATC", "C02-C09", ["혈압약", "항고혈압제"])
_group("d_ccb", "Dihydropyridine calcium channel blockers", "칼슘채널차단제(CCB)", D, "ATC", "C08CA", ["CCB", "칼슘차단제"], parent="d_htn")
_drug("amlodipine", 1332418, "amlodipine", "암로디핀", "C08CA01", ["암로디핀", "노바스크"], "d_ccb", "AML")
_drug("nifedipine", None, "nifedipine", "니페디핀", "C08CA05", ["니페디핀"], "d_ccb", "NIF")
_group("d_arb", "Angiotensin II receptor blockers", "안지오텐신수용체차단제(ARB)", D, "ATC", "C09CA", ["ARB", "사르탄"], parent="d_htn")
_drug("losartan", None, "losartan", "로사르탄", "C09CA01", ["로사르탄", "코자"], "d_arb", "LOS")
_drug("valsartan", None, "valsartan", "발사르탄", "C09CA03", ["발사르탄", "디오반"], "d_arb", "VAL")
_drug("telmisartan", None, "telmisartan", "텔미사르탄", "C09CA07", ["텔미사르탄", "미카르디스"], "d_arb", "TEL")
_group("d_acei", "ACE inhibitors", "ACE 억제제", D, "ATC", "C09AA", ["ACE억제제", "프릴"], parent="d_htn")
_drug("ramipril", None, "ramipril", "라미프릴", "C09AA05", ["라미프릴"], "d_acei", "RAM")
_drug("perindopril", None, "perindopril", "페린도프릴", "C09AA04", ["페린도프릴"], "d_acei", "PER")
_group("d_bb", "Beta blocking agents", "베타차단제", D, "ATC", "C07", ["베타차단제", "베타블로커"], parent="d_htn")
_drug("bisoprolol", None, "bisoprolol", "비소프롤롤", "C07AB07", ["비소프롤롤", "콩코르"], "d_bb", "BIS")
_drug("carvedilol", None, "carvedilol", "카르베딜롤", "C07AG02", ["카르베딜롤", "딜라트렌"], "d_bb", "CAR")
_group("d_diuretic", "Diuretics", "이뇨제", D, "ATC", "C03", ["이뇨제"], parent="d_htn")
_drug("hctz", None, "hydrochlorothiazide", "히드로클로로티아지드", "C03AA03", ["HCTZ", "히드로클로로티아지드"], "d_diuretic", "HCT")
_drug("furosemide", None, "furosemide", "푸로세미드", "C03CA01", ["푸로세미드", "라식스"], "d_diuretic", "FUR")
_drug("spironolactone", None, "spironolactone", "스피로노락톤", "C03DA01", ["스피로노락톤", "알닥톤"], "d_diuretic", "SPI")

_group("d_antithromb", "Antithrombotic agents", "항혈전제(계열)", D, "ATC", "B01", ["항혈전제"])
_group("d_antiplt", "Platelet aggregation inhibitors", "항혈소판제", D, "ATC", "B01AC", ["항혈소판제"], parent="d_antithromb")
_drug("aspirin", None, "aspirin", "아스피린", "B01AC06", ["아스피린", "아스트릭스"], "d_antiplt", "ASA")
_drug("clopidogrel", None, "clopidogrel", "클로피도그렐", "B01AC04", ["클로피도그렐", "플라빅스"], "d_antiplt", "CLO")
_drug("ticagrelor", None, "ticagrelor", "티카그렐러", "B01AC24", ["티카그렐러", "브릴린타"], "d_antiplt", "TIC")
_group("d_anticoag", "Anticoagulants", "항응고제", D, "ATC", "B01AA,B01AF", ["항응고제", "NOAC", "DOAC"], parent="d_antithromb")
_drug("warfarin", None, "warfarin", "와파린", "B01AA03", ["와파린", "쿠마딘"], "d_anticoag", "WAR")
_drug("apixaban", None, "apixaban", "아픽사반", "B01AF02", ["아픽사반", "엘리퀴스"], "d_anticoag", "APX")
_drug("rivaroxaban", None, "rivaroxaban", "리바록사반", "B01AF01", ["리바록사반", "자렐토"], "d_anticoag", "RIV")

_group("d_ppi", "Proton pump inhibitors", "양성자펌프억제제(PPI)", D, "ATC", "A02BC", ["PPI", "위산억제제"])
_drug("omeprazole", None, "omeprazole", "오메프라졸", "A02BC01", ["오메프라졸"], "d_ppi", "OME")
_drug("esomeprazole", None, "esomeprazole", "에소메프라졸", "A02BC05", ["에소메프라졸", "넥시움"], "d_ppi", "ESO")

_group("d_resp", "Drugs for obstructive airway diseases", "호흡기 흡입제(계열)", D, "ATC", "R03", ["흡입제"])
_drug("salbutamol", None, "salbutamol", "살부타몰", "R03AC02", ["살부타몰", "벤토린"], "d_resp", "SAL")
_drug("budesonide_form", None, "budesonide and formoterol", "부데소니드/포르모테롤", "R03AK07", ["심비코트"], "d_resp", "BUD")
_drug("tiotropium", None, "tiotropium bromide", "티오트로피움", "R03BB04", ["티오트로피움", "스피리바"], "d_resp", "TIO")

_drug("levothyroxine", None, "levothyroxine", "레보티록신", "H03AA01", ["레보티록신", "씬지로이드", "갑상선호르몬"], None, "LEV")
_drug("allopurinol", None, "allopurinol", "알로푸리놀", "M04AA01", ["알로푸리놀", "자이로릭"], None, "ALP")
_drug("febuxostat", None, "febuxostat", "페북소스타트", "M04AA03", ["페북소스타트", "페브릭"], None, "FEB")
_drug("alendronate", None, "alendronic acid", "알렌드로네이트", "M05BA04", ["알렌드로네이트", "포사맥스"], None, "ALE")
_drug("methotrexate", None, "methotrexate", "메토트렉세이트", "L04AX03", ["메토트렉세이트", "MTX"], None, "MTX")
_drug("prednisolone", None, "prednisolone", "프레드니솔론", "H02AB06", ["프레드니솔론", "스테로이드"], None, "PRED")
_drug("donepezil", None, "donepezil", "도네페질", "N06DA02", ["도네페질", "아리셉트"], None, "DON")
_drug("levodopa", None, "levodopa and decarboxylase inhibitor", "레보도파", "N04BA02", ["레보도파", "시네메트"], None, "LDO")
_drug("escitalopram", None, "escitalopram", "에스시탈로프람", "N06AB10", ["에스시탈로프람", "렉사프로", "항우울제"], None, "ESC")
_drug("entecavir", None, "entecavir", "엔테카비르", "J05AF10", ["엔테카비르", "바라크루드"], None, "ENT")

# ===================================================================== 처치·시술 (Procedure) - 프로토타입 로컬코드
P = "Procedure"
PROC = {}


def _proc(key, eng, kor, code, syn, parent):
    i = _add(key, None, eng, kor, P, "HDP-LOCAL", code, syn, parent=parent)
    PROC[i] = code
    return i


_group("p_cardiac", "Cardiac procedures", "심혈관 시술(계열)", P, "HDP-LOCAL", "PX-CV", ["심장시술"])
_proc("pci", "Percutaneous coronary intervention", "관상동맥중재술(PCI)", "PX-CV-01", ["PCI", "스텐트", "관상동맥스텐트"], "p_cardiac")
_proc("cabg", "Coronary artery bypass graft", "관상동맥우회술(CABG)", "PX-CV-02", ["CABG", "심장우회술"], "p_cardiac")
_proc("echo", "Echocardiography", "심장초음파", "PX-CV-03", ["심초음파", "에코"], "p_cardiac")
_group("p_renal", "Renal replacement therapy", "투석·신대체요법(계열)", P, "HDP-LOCAL", "PX-RR", ["투석"])
_proc("hd", "Hemodialysis", "혈액투석", "PX-RR-01", ["혈액투석", "HD"], "p_renal")
_proc("pd", "Peritoneal dialysis", "복막투석", "PX-RR-02", ["복막투석", "PD"], "p_renal")
_proc("ktx", "Kidney transplantation", "신장이식", "PX-RR-03", ["신장이식", "콩팥이식"], "p_renal")
_group("p_endo", "Endoscopy", "내시경(계열)", P, "HDP-LOCAL", "PX-EN", ["내시경"])
_proc("egd", "Esophagogastroduodenoscopy", "위내시경", "PX-EN-01", ["위내시경", "EGD"], "p_endo")
_proc("colono", "Colonoscopy", "대장내시경", "PX-EN-02", ["대장내시경"], "p_endo")
_group("p_img", "Diagnostic imaging", "영상검사(계열)", P, "HDP-LOCAL", "PX-IM", ["영상검사"])
_proc("chest_ct", "CT of chest", "흉부 CT", "PX-IM-01", ["흉부CT", "폐CT"], "p_img")
_proc("brain_mri", "MRI of brain", "뇌 MRI", "PX-IM-02", ["뇌MRI", "뇌자기공명"], "p_img")
_group("p_surg", "Surgical operations", "수술(계열)", P, "HDP-LOCAL", "PX-OP", ["수술"])
_proc("tkr", "Total knee replacement", "무릎 인공관절 전치환술", "PX-OP-01", ["인공관절", "슬관절치환술", "TKR"], "p_surg")
_proc("cataract", "Cataract extraction", "백내장 수술", "PX-OP-02", ["백내장수술"], "p_surg")
_proc("gastrectomy", "Gastrectomy", "위절제술", "PX-OP-03", ["위절제"], "p_surg")
_proc("mv", "Mechanical ventilation", "인공호흡(기계환기)", "PX-CC-01", ["인공호흡기", "기계환기", "벤틸레이터"], None)

# ===================================================================== 원천 코드표 (병원 DB의 *_source_value)
KCD = {cid: (code if vocab == "KCD8" else (SRC[cid][1] if len(SRC[cid]) > 1 else code))
       for cid, _, _, dom, vocab, code, _, _ in CONCEPTS if dom == "Condition" and CLASS[cid] == "개별"}

# OMOP 테이블 한글명/설명
TABLE_KOR = {
    "person": ("환자", "환자 인구학 정보"),
    "observation_period": ("관찰기간", "환자별 데이터 관찰 기간"),
    "visit_occurrence": ("방문", "외래/입원/응급 내원 기록"),
    "condition_occurrence": ("진단", "진단(상병) 기록"),
    "measurement": ("검사", "진단검사·활력징후 결과"),
    "drug_exposure": ("투약", "처방/투약 기록"),
    "procedure_occurrence": ("처치·시술", "수술·시술·처치·영상검사 기록"),
}


def ancestors():
    """(상위, 하위, 단계) 전체 목록 - 자기 자신(0단계) 포함"""
    parent_of = {}
    for ch, pa in PARENTS:
        parent_of.setdefault(ch, []).append(pa)
    out = []
    for cid, *_ in CONCEPTS:
        out.append((cid, cid, 0))
        frontier, lvl, seen = [cid], 0, {cid}
        while frontier:
            lvl += 1
            nxt = []
            for x in frontier:
                for pa in parent_of.get(x, []):
                    if pa not in seen:
                        seen.add(pa); nxt.append(pa); out.append((pa, cid, lvl))
            frontier = nxt
    return out

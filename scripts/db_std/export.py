import sys,csv,collections
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from build import run, ORG
import build
sch,ot,oc=run()
wb=Workbook()
H=Font(bold=True,color='FFFFFF'); HF=PatternFill('solid',fgColor='263D6B'); TOP=Alignment(vertical='top',wrap_text=True)
def sheet(title,head,rows,widths,freeze='A2'):
    ws=wb.create_sheet(title); ws.append(head)
    for c in ws[1]: c.font=H; c.fill=HF; c.alignment=Alignment(vertical='center',wrap_text=True)
    for r in rows: ws.append(r)
    for i,w in enumerate(widths): ws.column_dimensions[chr(65+i) if i<26 else 'A'+chr(65+i-26)].width=w
    for row in ws.iter_rows(min_row=2):
        for c in row: c.alignment=TOP
    ws.freeze_panes=freeze; return ws
wb.remove(wb.active)
base=[
 ['적용 기준','공공기관의 데이터베이스 표준화 지침(고시 제2025-19호) · 공통표준 8차(2025-11) 단어 · 용어 · 도메인'],
 ['대상','우리 스키마 ai · aply · cmm · meta · rsch · srch (+ public 도구 테이블 1개는 그대로)'],
 ['제외','kci · pmd — 원천(KCI OAI-PMH · NLM PubMed) 항목명 그대로 두는 예외'],
 ['삭제','v02_* 스키마 5개 — 백업(덤프) 후 삭제'],
 ['스키마명','표준 단어 약어 (공통 com · 메타데이터 mtdt · 신청 aply · 연구 rsch · 검색 srch). ai 는 기관 단어 AI'],
 ['테이블명','표준 단어 약어 조합, 접두어 없음. 뷰만 v_ 로 시작 (테이블과 구분)'],
 ['컬럼명','공통표준 용어가 있으면 그 약어, 없으면 표준 단어 약어 조합 (끝은 분류어: 명 · 코드 · 일시 · 일자 · 여부 · 수 · 내용 · 번호 · 일련번호 …)'],
 ['도메인','공통표준 도메인. 없는 것만 기관 도메인(아래 시트) — 가변 길이 코드 · JSON · 목록(배열) · 벡터 · 4000자 넘는 글'],
 ['물리 타입','NUMERIC(p,0)는 p≤9 integer, p≤18 bigint / 일련번호는 bigint(자동 증가) / 연월일시분초D = timestamp / 여부C1 = char(1) Y·N'],
 ['삭제 후보','1 강함: 행은 있는데 값이 하나도 없고, 코드(백엔드 · 배치 · 화면 · SQL)에서도 안 씀\n2 검토: 값만 없음(아직 안 쓰는 기능일 수 있음) · 값은 있는데 코드에서 안 씀 · 설계상 의문\n빈 테이블(행 0)은 컬럼이 아니라 테이블 시트에서 판단. 확정은 사람이'],
 ['길이','통계의 실제 최대 글자 수가 새 길이보다 길면 같은 분류의 한 단계 큰 도메인으로 올림(메모에 표시). 값이 없는 컬럼은 줄여도 영향 없음'],
 ['뷰','뷰 컬럼은 이름만 바꾸고 타입은 원본 테이블을 따라감'],
 ['API','DB 이름만 바꾸고 API 응답 필드명은 SQL 별칭으로 지금 그대로 유지 (화면 · 전달한 API 정의서 영향 없음)'],
 ['검토 방법','컬럼 시트 마지막 칸 "판단"에 ○(그대로) / 수정(새 이름 · 용어 적기) / 삭제 표시'],
]
sheet('기준',['항목','내용'],base,[16,110])
smap={a:(b,c) for a,b,c in sch}
sheet('스키마',['지금','새 이름','한글','비고'],[[a,b,c,'바뀜' if a!=b else '그대로'] for a,b,c in sch],[12,12,20,10])
ROWS={}
for r in oc:
    if r[11]!='': ROWS[(r[0],r[1])]=r[11]
trows=[]
for r in ot:
    n=ROWS.get((r[0],r[1]),'') if r[2]!='VIEW' else ''
    trows.append(r[:6]+[int(n) if n!='' else '', '빈 테이블' if n=='0' else '', r[6], ''])
sheet('테이블',['스키마','테이블(지금)','종류','새 스키마','새 테이블','한글 이름','행 수','비고','설명(지금 코멘트)','판단'],trows,[8,20,8,9,22,20,9,10,60,10])
head=['스키마','테이블','컬럼(지금)','타입(지금)','코멘트','표준 용어(안)','새 컬럼명','근거','도메인','새 타입','타입','행 수','값 있음','서로 다른 값','최대 글자','코드 사용','삭제 후보','메모','판단']
ws=sheet('컬럼',head,oc,[7,16,18,16,30,20,20,10,12,13,6,8,8,8,7,7,7,34,8],freeze='D2')
ws.auto_filter.ref=ws.dimensions
import collections as _c
IMP={('boolean','char(1)'):'true/false → Y/N. 코드에서 비교 · 조건문 수정 필요',
     ('date','char(8)'):'날짜 → YYYYMMDD 글자. 날짜 계산 · 정렬 코드 수정 필요',
     ('integer','char(4)'):'연도 숫자 → 글자 4자리. 숫자 비교 코드 수정 필요',
     ('text','varchar(4000)'):'길이 제한만 생김 — 통계상 4000자 넘는 값 없음',
     ('integer','bigint'):'일련번호 — 영향 없음',('numeric','bigint'):'소수 없는 수 — 영향 없음'}
cc=_c.Counter((r[3],r[9]) for r in oc if r[10]=='바뀜')
sheet('타입 변경 요약',['타입(지금)','새 타입','컬럼 수','영향'],[[a,b,n,IMP.get((a,b),'길이 조정' if a.startswith('character varying') else '')] for (a,b),n in cc.most_common()],[26,16,9,60])
sheet('기관 단어',['단어','약어','영문','설명'],[[k,*v] for k,v in ORG.items()],[12,10,30,50])
dom=[['코드V(n)','varchar(n)','공통표준 코드는 CHAR 고정 길이뿐 — 값 길이가 다른 코드(한글 코드값 등)용. CHAR로 두면 뒤에 공백이 붙어 비교 · 표시가 틀어짐'],
     ['내용T','text','4000자를 넘는 글 (논문 초록 · 설명 원문 등 — 통계로 확인된 것만)'],
     ['JSON내용','jsonb','구조가 있는 값 (설정 · 판정 기록 · 조건)'],
     ['목록','배열 (text[] · bigint[])','값 여러 개 (키워드 · 주제 · 데이터셋 목록)'],
     ['벡터','real[]','임베딩 수치 배열'],
     ['수N10 (밀리초)','integer','응답 · 소요 시간 — 공통표준 시분초C6 는 1초 미만을 못 담음']]
sheet('기관 도메인',['도메인','물리 타입','쓰는 곳 · 이유'],dom,[16,22,80])
out=sys.argv[1] if len(sys.argv)>1 else 'DB표준화_매핑표_초안_261204.xlsx'
wb.save(out); print(out, len(oc), sum(1 for r in oc if r[16]=='후보'))

"""v0.3 설계 #18 반영 (11/18) — 이미 v0.3으로 전환한 포털 DB에 바로 적용. 여러 번 실행해도 안전, 데이터 손실 없음

실행:  .\\.venv\\Scripts\\python -m tools.v03_patch_18

바꾸는 것 (연구정보 — KCI 논문을 PubMed와 같은 표에 담기 위한 정리)
  1) rsch.document.title_en 칸 추가 (영문 제목 — 원문 제목이 영문이 아닐 때만. 같은 논문 판정 · 화면 병기)
  2) rsch.document.source_cd · rsch.search_query.source_cd 의 기본값 'PUBMED' 제거 (출처를 빠뜨리면 PubMed로 잘못 들어가지 않게)
  3) 설명(주석) 정리: 제목 · 영문 제목 · 출판 유형(출처 원문 값) · 언어(ISO 639-1)
  4) 언어 값 통일: eng/영어 → en, kor/한국어 → ko
새로 설치할 때는 setup/v03_ddl.sql 에 이미 들어 있음
"""
import psycopg

from common import config

SQL = [
    "ALTER TABLE rsch.document ADD COLUMN IF NOT EXISTS title_en TEXT",
    "ALTER TABLE rsch.document ALTER COLUMN source_cd DROP DEFAULT",
    "ALTER TABLE rsch.search_query ALTER COLUMN source_cd DROP DEFAULT",
    "COMMENT ON COLUMN rsch.document.title IS '제목 (원문 그대로 — PubMed 영문, KCI 대부분 국문)'",
    "COMMENT ON COLUMN rsch.document.title_en IS '영문 제목 — 원문 제목이 영문이 아닐 때만 (KCI 등). 같은 논문 판정(DOI 없을 때 영문 제목+연도)과 화면 병기에 사용 (11/18 #18)'",
    "COMMENT ON COLUMN rsch.document.lang_cd IS '언어 (ISO 639-1: en · ko …, 출처 값은 적재 때 변환)'",
    "COMMENT ON COLUMN rsch.document.pub_types IS '출판 유형 (출처 원문 값 — PubMed PublicationType 등. 없는 출처(KCI)는 비움. 종설·사례보고 거르기 규칙에 사용)'",
    "COMMENT ON COLUMN rsch.document.source_cd IS '출처 — 코드 그룹 DOC_SOURCE (PUBMED / KCI / NTIS / DOI / URL / 파일 …). 새 출처는 코드 한 줄 추가 (11/17 #8). 기본값 없음 — 적재 때 반드시 지정 (11/18 #18)'",
    "COMMENT ON COLUMN rsch.search_query.source_cd IS '검색하는 출처 (코드 그룹 DOC_SOURCE) — 소스마다 검색 문법이 달라 같은 데이터라도 검색식이 따로 (11/17 #9). 기본값 없음 (11/18 #18)'",
]
LANG = "UPDATE rsch.document SET lang_cd = CASE lower(lang_cd) WHEN 'eng' THEN 'en' WHEN '영어' THEN 'en' WHEN 'kor' THEN 'ko' WHEN '한국어' THEN 'ko' END " \
       "WHERE lower(lang_cd) IN ('eng','영어','kor','한국어')"


def main():
    with psycopg.connect(config.portal_dsn()) as c:
        if not c.execute("SELECT to_regclass('rsch.document') IS NOT NULL").fetchone()[0]:
            print("v0.3 DB가 아닙니다 (rsch.document 없음) — 먼저 tools.v03_migrate"); return
        had = c.execute("SELECT 1 FROM information_schema.columns WHERE table_schema='rsch' AND table_name='document' "
                        "AND column_name='title_en'").fetchone()
        for s in SQL:
            c.execute(s)
        n = c.execute(LANG).rowcount
        c.commit()
        d = c.execute("SELECT column_default FROM information_schema.columns WHERE table_schema='rsch' AND table_name='document' "
                      "AND column_name='source_cd'").fetchone()[0]
    print(f"  1) 영문 제목 칸: {'이미 있음' if had else '추가'}")
    print(f"  2) 출처 기본값: {'없음 (정상)' if d is None else d}")
    print("  3) 설명 정리: 5칸")
    print(f"  4) 언어 값 통일: {n}건")
    print("완료 — 포털 재시작 필요 없음")


if __name__ == "__main__":
    main()

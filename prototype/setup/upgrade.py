"""기존 설치본을 데이터 유지한 채 최신 구조로 올린다 (2026-11-06 개편 · 2026-11-16 DB 설계 v0.2).

  1) AI 영역: Nemotron 3.5 계열 연결로 교체, 업무 모델 정리(대화형 검색·논문 검수·검색어 변환·리랭커 추가,
     연구 주제 추천·공개정보 정제 제외), 신청서 컬럼 보강
  2) ScienceON · NTIS · DataON · 공공데이터포털 에서 받은 자료·수집 설정 삭제
  3) 메타데이터 영역을 DB 설계 v0.2(cmm·meta·srch·rsch 스키마)로 교체 + 초기 적재(의정원 355 리스트 + K-CURE 보고서) + 검색 시험
     ※ 옛 meta 스키마(ERD v2)는 지워짐 — 신청서에 고정된 옛 메타데이터 버전 번호는 더 이상 열리지 않음
  PubMed 적재분(pmd 스키마), 신청·설계·코호트 기록, 병원 합성 DB 는 그대로 둔다.

실행: upgrade.bat  (또는 python -m prototype.setup.upgrade)
"""
import sys

from backend.core import config
from prototype.setup.setup_ai import setup_ai
from prototype.setup.setup_meta import main as setup_meta


def main():
    if config.v03_installed():
        print(config.V03_STOP)
        return 1
    print("[1/2] AI 영역 보강 · 사용 중단 출처 자료 삭제")
    setup_ai()
    print("[2/2] 메타데이터 영역 (HealthDCAT-KR)")
    setup_meta()
    print("\n완료. start_all.bat 으로 켜세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

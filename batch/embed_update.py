"""의미검색(대화형 AI)용 벡터 채우기 — 벡터가 없는 검색 문서만 (11/25)

언제: 엑셀 적재(batch.load_excel --apply)로 새 데이터셋이 생기거나 내용이 바뀐 뒤.
      검색 문서를 다시 만들 때 내용이 그대로인 문서는 벡터가 유지되고, 새로 생긴·바뀐 문서만 비어 있음
실행 (hdp-proto 폴더, 인터넷 필요):
  .\\.venv\\Scripts\\python -m batch.embed_update            비어 있는 것만 채움
  .\\.venv\\Scripts\\python -m batch.embed_update --all      전부 다시 (모델을 바꿨을 때)
모델·기준 점수는 AI 모델 관리(ai.model 'embedding')의 설정을 따름 — 처음 정한 근거: 11/23 임베딩 비교 시험 (git before-cleanup: tools/embed_compare.py)
"""
import sys

import psycopg
from psycopg.rows import dict_row

from backend.core import config
from backend.services import search as SR


def main():
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        miss = c.execute("SELECT count(*) n FROM srch.search_doc WHERE embedding IS NULL").fetchone()["n"]
        print(f"벡터 없는 검색 문서: {miss}건")
        n = SR.embed_search_index(c, only_missing="--all" not in sys.argv)
        c.commit()
        print(f"채움: {n}건")


if __name__ == "__main__":
    main()

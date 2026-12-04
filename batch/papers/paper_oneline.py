"""논문 한 줄 요약(한국어) 일괄 생성 — 연구정보 · 상세 논문 목록의 P-09 용 (12/1)

기존 summary_ko 는 AI 판정 때 덤으로 나온 글(데이터셋 쪽으로 치우침)이라 쓰지 않고, 새 칸 oneline_ko 에 따로 담음.
화면 표시는 의정원 법무 검토 후 — 조건: 사실 1문장 · 초록 번역 아님 · 'AI 요약' 표시 · 원문 링크 · NLM 출처 표기.

먼저 할 일 (한 번만): python -m batch.db_migrate up  (V0009 — 칸 3개 추가)
순서: 검수된 연결 논문(의정원 판정 · 담당자 승인) → 나머지 연결 논문 → (--all 일 때) 연결 안 된 논문, 같은 묶음 안에서는 최신 논문부터 (12/3)

실행 (hdp-proto 폴더, 인터넷 필요):
  .\\.venv\\Scripts\\python -m batch.papers.paper_oneline --dry --limit 20     미리보기: 20건 만들어 화면에만 출력(DB 안 씀)
  .\\.venv\\Scripts\\python -m batch.papers.paper_oneline --limit 200          연결 논문 200건만 저장
  .\\.venv\\Scripts\\python -m batch.papers.paper_oneline                      연결 논문(판정 '확인') 중 아직 없는 것 전부
  .\\.venv\\Scripts\\python -m batch.papers.paper_oneline --all                연결 안 된 논문까지 전부
  옵션: --workers 4 (동시 호출 수, 기본 4) · --redo (이미 있는 것도 다시)
중간에 끊어도 됨 — 다시 돌리면 비어 있는 것부터 이어서 함. 초록 없는 논문은 건너뜀(제목만으로 요약하면 추측이 섞여서).
AI 모델은 관리자 > AI 모델 관리의 'paper-review'(논문 검수 모델)를 같이 씀.
"""
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import psycopg
from psycopg.rows import dict_row

from backend.core import config
from backend.services.ai_gateway import AIError, generate

MODEL = "paper-review"
SYSTEM = """보건의료 논문 목록에 붙일 한국어 한 줄 요약을 쓴다.
규칙:
- 한 문장, 40~90자. 개조식 명사형으로 끝낸다 — 마지막은 '분석', '비교', '확인', '개발', '검증', '추정', '평가', '파악' 같은 명사 하나.
  끝 단어는 내용에 맞게 고른다. '~함', '~임', '~했다', '~다'로 끝내지 않는다. 마침표를 붙이지 않는다.
  예: '국민건강영양조사 자료로 중년 여성의 좌식 시간과 이명의 연관성 분석'
      '50세 미만 한국인에서 생물학적 노화 가속과 조기 발병 대장암 위험 증가 확인'
- 무엇을(대상 · 자료) 어떻게 분석해 무엇을 확인했는지 핵심만.
- 두 동작이 이어지면 '개발하고 검증'이 아니라 '개발 및 검증'처럼 명사로 잇는다.
- 영문 약어는 우리말로 풀어 쓴다(예: MASLD → 대사이상 지방간질환, NHIS → 국민건강보험공단). 자료 이름은 공식 한글 이름으로.
- 초록 문장을 그대로 옮기거나 번역하지 말고 새로 짧게 요약한다.
- 초록에 없는 수치 · 결론 · 평가('획기적', '중요한')는 쓰지 않는다. 수치는 꼭 필요할 때 1개까지, 초록 값 그대로.
- 문장만 출력. 따옴표 · 머리말 · 줄바꿈 없이."""

ARGS = sys.argv[1:]
def opt(name, default=None):
    return ARGS[ARGS.index(name) + 1] if name in ARGS and ARGS.index(name) + 1 < len(ARGS) else default

DRY, ALL, REDO = "--dry" in ARGS, "--all" in ARGS, "--redo" in ARGS
LIMIT, WORKERS = int(opt("--limit", 0) or 0), int(opt("--workers", 4))

def targets(c):
    linked = """EXISTS (SELECT 1 FROM rsch.dataset_document dp WHERE dp.document_id = d.document_id
                AND dp.verdict_cd = '확인' AND coalesce(dp.approval_cd,'') <> '반려')"""
    where = ["NOT d.is_retracted", "coalesce(d.abstract_txt,'') <> ''"]
    if not ALL:
        where.append(linked)
    if not REDO and not DRY:
        where.append("d.oneline_ko IS NULL")
    sql = f"""SELECT d.document_id, d.source_cd, d.title, d.abstract_txt FROM rsch.document d WHERE {' AND '.join(where)}
              ORDER BY (EXISTS (SELECT 1 FROM rsch.dataset_document dp WHERE dp.document_id = d.document_id AND dp.verdict_cd = '확인'
                                AND (dp.approval_cd = '승인' OR dp.judged_by_cd = '의정원'))) DESC,
                       ({linked}) DESC, d.pub_dt DESC NULLS LAST, d.document_id DESC""" + (f" LIMIT {LIMIT}" if LIMIT else "")
    return c.execute(sql).fetchall()

def clean(t):
    t = " ".join(str(t or "").split()).strip().strip('"\'“”').rstrip(".。")
    return t[:200] if t else None


def bad(line):
    """규칙 어긋남: 띄어쓰기 없음 · 너무 김 · 서술형 끝맺음('~함' '~임' '~다') — 한 번 더 요청, 그래도 어긋나면 저장 안 함 (12/3)
    길이는 띄어쓰기를 뺀 글자 수로 셈 — 길이로 세면 AI가 띄어쓰기를 지워 맞추는 경우가 있어서"""
    body = line.replace(" ", "")
    if len(body) > 20 and line.count(" ") < len(body) / 12:
        return "띄어쓰기가 빠졌습니다. 한국어 맞춤법대로 띄어 쓰세요."
    if len(body) > 75:
        return "깁니다. 내용을 덜어 더 짧게 쓰세요. 띄어쓰기는 지우지 마세요."
    if line.endswith(("함", "임", "다", "음")):
        return "끝을 명사형(분석 · 비교 · 확인 · 개발 등)으로 바꿔 다시 쓰세요. '~함' '~임' '~다'로 끝내지 마세요."
    # 12/4 추가 — Claude 배치 결과에서 나온 것: 한자 · 일본어가 섞인 오타(감音, 건강보険), 혼잣말 · 고쳐 쓰기 과정, 태그
    if _ODD_CHAR.search(line):
        return "한자나 일본어 글자가 섞였습니다. 한글로만 쓰세요."
    if "<" in line or ">" in line or _SELF_TALK.search(line) or _EN_SENT.search(line) or _MID_SENT.search(line):
        return "요약 문장 한 줄만 쓰세요. 점검 과정 · 설명 · 태그는 쓰지 마세요."
    return None


_ODD_CHAR = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")                     # 일본어 가나 · 한자
_SELF_TALK = re.compile(r"글자 ?수|다시 ?쓰|다시 ?점검|오타(?:가|를|이므로|입니다| 수정)|최종본|규칙을|고쳐 ?쓰|정정(?:하|한|합|했)|초록 ?없이|제목만으로|확인 ?불가|\b(?:Wait|Let me|Need|think|thinking|Before|Of course|Here)\b", re.I)
_EN_SENT = re.compile(r"[A-Za-z]+(?:[\s,']+[A-Za-z]+){4,}")                    # 영어 단어 5개 이상 이어짐 = 영어 문장
_MID_SENT = re.compile(r"[가-힣][.!?:]\s")                                       # 문장이 중간에 끝나고 또 이어짐

_local = threading.local()
_cool = {"until": 0.0}          # 호출 한도(429)에 걸리면 모든 작업자가 함께 쉼 (12/4 — 한꺼번에 계속 두드리면 한도가 안 풀림)
_cool_lock = threading.Lock()


def _wait_cool():
    while True:
        left = _cool["until"] - time.time()
        if left <= 0:
            return
        time.sleep(min(left, 5))


def _hit_limit(sec):
    with _cool_lock:
        _cool["until"] = max(_cool["until"], time.time() + sec)
def conn():
    if not hasattr(_local, "c"):
        _local.c = psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True)
    return _local.c

def work(r):
    user = f"[출처] {r['source_cd']}\n[제목] {r['title']}\n[초록] {(r['abstract_txt'] or '')[:3500]}"
    err = None
    for i in range(6):
        _wait_cool()
        try:
            out, meta = generate(conn(), MODEL, SYSTEM, user, ref_type="paper_oneline", ref_id=r["document_id"])
            line = clean(out if isinstance(out, str) else out.get("text") if isinstance(out, dict) else out)
            if not line:
                return r, None, "빈 응답"
            why = bad(line)
            if why:                                    # 규칙에 안 맞으면 한 번만 고쳐 쓰게 함
                out2, meta2 = generate(conn(), MODEL, SYSTEM, user + f"\n\n[먼저 쓴 요약] {line}\n[고칠 점] {why}",
                                       ref_type="paper_oneline", ref_id=r["document_id"])
                line2 = clean(out2 if isinstance(out2, str) else out2.get("text") if isinstance(out2, dict) else out2)
                if not line2 or bad(line2):
                    return r, None, f"규칙 어긋남 — 저장 안 함 ({why})"
                line, meta = line2, meta2
            if not DRY:
                conn().execute("UPDATE rsch.document SET oneline_ko=%s, oneline_model_nm=%s, oneline_at=now() WHERE document_id=%s",
                               (line, (meta.get("model_name") or "").split("/")[-1][:100], r["document_id"]))
            return r, line, None
        except AIError as e:
            err = str(e)[:120]
            if "429" in str(e):
                _hit_limit(30 * (i + 1))       # 30초 → 60초 → … 한도가 풀릴 때까지 다 같이 쉼
            else:
                time.sleep(3 * (i + 1))
    return r, None, err

def main():
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        rows = targets(c)
    print(f"대상 {len(rows)}건 ({'전체' if ALL else '연결 논문'}{' · 미리보기, DB 안 씀' if DRY else ''}) · 동시 {WORKERS}")
    ok = fail = 0; t0 = time.time()
    with ThreadPoolExecutor(WORKERS) as ex:
        for k, f in enumerate(as_completed([ex.submit(work, r) for r in rows]), 1):
            r, line, err = f.result()
            if line:
                ok += 1
                if DRY or k <= 5:
                    print(f"- [{r['source_cd']}] {r['title'][:70]}\n    → {line}")
            else:
                fail += 1
                print(f"  실패 {r['document_id']}: {err}")
            if k % 100 == 0:
                el = time.time() - t0
                print(f"  {k}/{len(rows)} · 성공 {ok} · 실패 {fail} · 남은 시간 약 {int(el / k * (len(rows) - k) / 60)}분")
    print(f"끝: 성공 {ok} · 실패 {fail} · {int(time.time() - t0)}초")

if __name__ == "__main__":
    main()

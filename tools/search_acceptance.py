"""배포 전 확인 — 의정원 검색 예시 12건(정의서 E 시트) + 1차 오픈 설명서 예시를 실행 중인 포털 API로 돌려 봄 (11/24)

실행 (포털 API가 떠 있어야 함):  .\\.venv\\Scripts\\python -m tools.search_acceptance [--base http://127.0.0.1:8000]

판정
  통과 / 불일치  : 같은 입력 → 같은 결과여야 하는 항목 (불일치가 하나라도 있으면 종료 코드 1 → 배포 중단)
  참고          : 기대값이 다른 기준(논문 1,701편 시절 등)에서 나와 지금 결과를 기록만 함
  미구현        : 아직 없는 기능 — 보완목록에서 관리
※ 검색용 테이블 교체 때의 자동 시험은 DB 쪽(srch.eval_tests, 키워드 케이스)이 맡고, 이 도구는 대화형 AI까지 포함한 화면 기준 확인
"""
import argparse
import json
import sys
import time
import urllib.parse
import urllib.error
import urllib.request

E1 = {"CD003", "CD010", "DS-026", "1-1", "3-2", "7-13"}     # E 시트 No.1 결핵 6건


def get(base, path, **q):
    url = base + path + ("?" + urllib.parse.urlencode(q) if q else "")
    t = time.time()
    with urllib.request.urlopen(url, timeout=120) as r:
        return json.loads(r.read().decode("utf-8")), time.time() - t


def post(base, path, body):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"})
    t = time.time()
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read().decode("utf-8")), time.time() - t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    a = ap.parse_args()
    B, out = a.base.rstrip("/"), []

    def ds(no, q, n, cds=None, kind="일치", note=""):
        r, sec = get(B, "/api/v2/datasets", q=q, limit=500)
        got = {i["offering_cd"] for i in r["items"]}
        ok = r["total"] == n and (cds is None or got == cds)
        out.append((no, q, f"{n}건", f"{r['total']}건 · {sec:.1f}초" + (f" · {r['relax']['step']}" if r.get("relax") else ""),
                    ("통과" if ok else "불일치") if kind == "일치" else "참고", note))

    ds("E1", "결핵", 6, E1)
    ds("E2", "국립암센터 암", 2, {"DS-036", "k-24"}, kind="참고", note="S-01 규칙으로 재현하면 2건이 아님 — 의정원 확인 중 (TC-E02)")
    ds("E3", "2007", 64)
    ds("R1", "결핵 환자", 5, note="설명서 4쪽 ③")
    ds("R2", "결핵환자", 5, kind="참고", note="설명서 4쪽 ③ — 복합어 사전 필요")
    ds("R3", "당뇨 코호트", 19, note="설명서 4쪽 ⑥ 0건 완화")

    if not opened(B, "/api/v2/ask", post=True):
        out.append(("E4~E9", "대화형 AI · 연구정보", "-", "-", "미개방", "운영 기능 스위치로 꺼져 있음 (1차 오픈 범위 밖)"))
        return finish(out)
    r, sec = post(B, "/api/v2/ask", {"q": "결핵 데이터 알려줘"})
    got = {d["offering_cd"] for d in r.get("datasets", [])}
    out.append(("E4", "결핵 데이터 알려줘", "데이터셋 6건(E1과 같음) + AI 답변", f"데이터셋 {len(got)}건 · 답변 {'있음' if r.get('answer') else '없음'} · {sec:.1f}초",
                "통과" if got == E1 and r.get("answer") else "불일치", "" if got == E1 else f"차이: 빠짐 {sorted(E1 - got)} · 추가 {sorted(got - E1)}"))
    for no, q, exp in (("E5", "결핵 신고자료로 연구한 논문", "논문 57편"), ("E6", "암 등록 자료로 연구한 논문", "논문 66편")):
        r, sec = post(B, "/api/v2/ask", {"q": q})
        n = len(r.get("linked_papers", [])) + len(r.get("papers", []))
        out.append((no, q, exp, f"의도 {r.get('intent')} · 근거 논문 {n}편(화면 표시분) · 전체 {r.get('paper_total')} · {sec:.1f}초", "참고",
                    "기대값은 논문 1,701편 기준 — 지금은 자동 분류 연결 포함"))
    for no, q, exp in (("E7", "결핵", "연구자 280명"), ("E8", "암", "연구자 293명"), ("E9", "Young Ae Kang", "연구자 1명 · 15편")):
        r, sec = get(B, "/api/v2/researchers", q=q, limit=5)
        top = ", ".join(f"{x.get('name') or x.get('display_nm') or '?'} {x.get('n', x.get('paper_cnt', ''))}편" for x in r.get("items", [])[:3])
        out.append((no, q, exp, f"{r.get('total')}명 — {top} · {sec:.1f}초", "참고", "자연어 질문 대신 연구자 검색 API로 확인"))
    return finish(out)


def opened(B, path, post=False):
    """기능 스위치로 꺼진 기능(503 '준비 중')인지 확인"""
    try:
        req = urllib.request.Request(B + path, data=b'{"q":"x"}' if post else None, headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=60).read()
        return True
    except urllib.error.HTTPError as e:
        return e.code != 503


def finish(out):
    out.append(("E10", "이 데이터로 연구한 논문과 연구자 알려줘", "직전 결과 이어 쓰기", "-", "미구현", "대화형 AI 대화 맥락 이어 쓰기 없음"))
    out.append(("E11", "(관리자) 최근 7일 통계", "방문자·클릭·검색어 등", "-", "미구현", "이용 통계 화면 없음"))
    out.append(("E12", "localhost 에서 검색", "이용 기록 안 쌓임", "-", "미구현", "지금은 모든 검색을 기록함 (cmm.event_log)"))

    w = max(len(x[1]) for x in out)
    for no, q, exp, got, res, note in out:
        print(f"{no:4} {res:4} {q:<{w}}  기대 {exp}  →  {got}" + (f"   ※ {note}" if note else ""))
    bad = [x for x in out if x[4] == "불일치"]
    print(f"\n통과 {sum(x[4] == '통과' for x in out)} · 불일치 {len(bad)} · 참고 {sum(x[4] == '참고' for x in out)} · 미구현 {sum(x[4] == '미구현' for x in out)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

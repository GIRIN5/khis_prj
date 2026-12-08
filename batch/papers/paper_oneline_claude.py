"""논문 한 줄 요약 — Claude API (12/4)

무료 연결(네모트론)은 호출 한도에 계속 막혀, 팀 플랜 월간 API 크레딧으로 Claude 를 씀.
지시문 · 점검 규칙은 paper_oneline.py 와 같음 (명사형 끝맺음 · 띄어쓰기 · 길이 · 약어 풀기).
키: .env 의 ANTHROPIC_API_KEY  ·  모델: CLAUDE_ONELINE_MODEL (기본 claude-sonnet-5-5)

  python -m batch.papers.paper_oneline_claude test --limit 20      바로 호출해 화면에만 출력 (DB 안 씀)
  python -m batch.papers.paper_oneline_claude submit                배치로 보냄 — 연결 논문 중 요약 없는 것
  python -m batch.papers.paper_oneline_claude submit --redo         배치로 보냄 — 이미 있는 것까지 전부 새로
  python -m batch.papers.paper_oneline_claude status                보낸 배치 진행 상황
  python -m batch.papers.paper_oneline_claude fetch                 끝난 배치 결과를 받아 DB 에 저장
  python -m batch.papers.paper_oneline_claude retry                 fetch 에서 규칙에 어긋났거나 실패한 것만 다시 배치로

배치(Message Batches API): 50% 할인, 보통 몇 시간 · 늦어도 24시간 안에 끝남. 보낸 배치 번호는 data/papers/claude_batches.json 에 기록
"""
import json
import os
import sys
import time
from datetime import datetime

import httpx
import psycopg
from psycopg.rows import dict_row

from backend.core import config
from batch.papers.paper_oneline import SYSTEM, _ODD_CHAR as _ODD, bad, clean

API = "https://api.anthropic.com/v1"
MODEL = os.getenv("CLAUDE_ONELINE_MODEL", "claude-sonnet-5-5")
KEY = os.getenv("ANTHROPIC_API_KEY", "")
LOG = config.ROOT / "data" / "papers" / "claude_batches.json"
RETRY = config.ROOT / "data" / "papers" / "claude_retry.json"

ARGS = sys.argv[1:]
CMD = ARGS[0] if ARGS else "test"
REDO = "--redo" in ARGS
LIMIT = int(ARGS[ARGS.index("--limit") + 1]) if "--limit" in ARGS else 0


def headers():
    if not KEY:
        sys.exit(".env 에 ANTHROPIC_API_KEY 가 없습니다")
    return {"x-api-key": KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"}


def targets(c, ids=None):
    if ids:
        return c.execute("SELECT ltrt_sn document_id, src_cd source_cd, ttl title, abst_cn abstract_txt FROM hdp.rsch_ltrt WHERE ltrt_sn = ANY(%s)",
                         (ids,)).fetchall()
    linked = """EXISTS (SELECT 1 FROM hdp.rsch_datst_ltrt dp WHERE dp.ltrt_sn = d.ltrt_sn
                AND dp.jgmt_cd = '확인' AND coalesce(dp.aprv_cd,'') <> '반려')"""
    where = ["NOT (d.rcntt_yn = 'Y')", "coalesce(d.abst_cn,'') <> ''", linked]
    if not REDO and CMD != "test":
        where.append("d.smry_cn IS NULL")
    sql = f"""SELECT d.ltrt_sn document_id, d.src_cd source_cd, d.ttl title, d.abst_cn abstract_txt FROM hdp.rsch_ltrt d WHERE {' AND '.join(where)}
              ORDER BY (EXISTS (SELECT 1 FROM hdp.rsch_datst_ltrt dp WHERE dp.ltrt_sn = d.ltrt_sn AND dp.jgmt_cd = '확인'
                                AND (dp.aprv_cd = '승인' OR dp.jgmt_mnbd_cd = '의정원'))) DESC,
                       to_date(d.pblcn_ymd, 'YYYYMMDD') DESC NULLS LAST, d.ltrt_sn DESC""" + (f" LIMIT {LIMIT}" if LIMIT else "")
    return c.execute(sql).fetchall()


def user_msg(r):
    return f"[출처] {r['source_cd']}\n[제목] {r['title']}\n[초록] {(r['abstract_txt'] or '')[:3500]}"


def params(r, extra=None):
    msgs = [{"role": "user", "content": user_msg(r)}]
    if extra:      # 규칙에 어긋난 첫 결과를 보여 주고 고쳐 쓰게 함
        msgs = [{"role": "user", "content": user_msg(r) + f"\n\n[먼저 쓴 요약] {extra[0]}\n[고칠 점] {extra[1]}"}]
    # 12/4 — Sonnet 5.5 는 thinking 을 빼면 '스스로 판단해 생각(adaptive)'이 기본이라, 생각에 max_tokens 300 을 다 써서
    #        빈 응답 1,038건이 나옴 → 미리 생각하지 않는 between_tools 로 끄고 여유 있게 1000.
    #        temperature 는 이 모델에서 기본값 외에는 400 오류라 넣지 않음 (platform.claude.com/docs/en/build-with-claude/thinking)
    return {"model": MODEL, "max_tokens": 1000, "thinking": {"type": "between_tools"}, "system": SYSTEM, "messages": msgs}


def text_of(msg):
    return clean("".join(b.get("text", "") for b in msg.get("content", []) if b.get("type") == "text"))


def log_load():
    return json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else []


def log_save(rows):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


def save(c, doc_id, line):
    c.execute("UPDATE hdp.rsch_ltrt SET smry_cn=%s, smry_mdl_nm=%s, smry_dt=now() WHERE ltrt_sn=%s",
              (line, MODEL, doc_id))


# ------------------------------------------------------------------ test: 바로 호출
def test():
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        rows = targets(c)
    print(f"대상 {len(rows)}건 · 모델 {MODEL} · 미리보기(DB 안 씀)")
    tin = tout = 0
    with httpx.Client(timeout=120) as h:
        for r in rows:
            res = h.post(f"{API}/messages", headers=headers(), json=params(r))
            if res.status_code != 200:
                print(f"  실패 {r['document_id']}: HTTP {res.status_code} {res.text[:200]}")
                continue
            m = res.json()
            tin += m["usage"]["input_tokens"]; tout += m["usage"]["output_tokens"]
            line = text_of(m)
            why = bad(line or "")
            print(f"- [{r['source_cd']}] {r['title'][:70]}\n    → {line}" + (f"   ※ {why}" if why else ""))
    print(f"토큰: 입력 {tin:,} · 출력 {tout:,} (1편 평균 입력 {tin // max(len(rows), 1):,})")


# ------------------------------------------------------------------ submit / retry: 배치로 보냄
def submit(rows, extra=None, label="submit"):
    if not rows:
        print("보낼 대상 없음"); return
    reqs = [{"custom_id": f"doc-{r['document_id']}", "params": params(r, (extra or {}).get(r["document_id"]))} for r in rows]
    log = log_load()
    with httpx.Client(timeout=300) as h:
        for i in range(0, len(reqs), 10000):                 # 한 배치 10만 건까지 되지만 1만 건씩 나눠 보냄(요청 크기 · 재시도 편의)
            part = reqs[i:i + 10000]
            res = h.post(f"{API}/messages/batches", headers=headers(), json={"requests": part})
            if res.status_code != 200:
                sys.exit(f"배치 보내기 실패: HTTP {res.status_code} {res.text[:300]}")
            b = res.json()
            log.append({"id": b["id"], "count": len(part), "kind": label, "model": MODEL, "sent_at": datetime.now().isoformat(timespec="seconds"),
                        "fetched": False})
            log_save(log)
            print(f"보냄: {b['id']} · {len(part)}건")
    print("진행 확인: python -m batch.papers.paper_oneline_claude status")


def status():
    log = log_load()
    if not log:
        print("보낸 배치 없음"); return
    with httpx.Client(timeout=60) as h:
        for b in log:
            r = h.get(f"{API}/messages/batches/{b['id']}", headers=headers()).json()
            n = r.get("request_counts", {})
            print(f"{b['id']} · {b['kind']} · {b['count']}건 · {r.get('processing_status')} · 성공 {n.get('succeeded', 0)} · 처리 중 {n.get('processing', 0)}"
                  f" · 오류 {n.get('errored', 0)} · 만료 {n.get('expired', 0)}" + (" · 받음" if b.get("fetched") else ""))


def fetch():
    log = log_load()
    todo = [b for b in log if not b.get("fetched")]
    if not todo:
        print("받을 배치 없음"); return
    retry = json.loads(RETRY.read_text(encoding="utf-8")) if RETRY.exists() else {}
    ok = rule = err = 0
    with httpx.Client(timeout=300) as h, psycopg.connect(config.portal_dsn(), autocommit=True) as c:
        for b in todo:
            info = h.get(f"{API}/messages/batches/{b['id']}", headers=headers()).json()
            if info.get("processing_status") != "ended":
                print(f"{b['id']}: 아직 처리 중 ({info.get('processing_status')})"); continue
            res = h.get(info["results_url"], headers=headers())
            for ln in res.text.splitlines():
                if not ln.strip():
                    continue
                x = json.loads(ln)
                doc = int(x["custom_id"].split("-", 1)[1])
                if x["result"]["type"] != "succeeded":
                    retry[str(doc)] = None; err += 1; continue
                line = text_of(x["result"]["message"])
                why = bad(line or "") if line else "빈 응답"
                if line and not why and x["result"]["message"].get("stop_reason") != "end_turn":
                    why, line = "끝까지 쓰지 못하고 잘림", None      # 12/4 — '…스트레'처럼 잘린 채 저장된 것이 표본에서 나옴
                if why:
                    if b["kind"] == "retry":           # 고쳐 쓰라고 한 번 더 했는데도 어긋나면 저장 안 함
                        rule += 1; retry.pop(str(doc), None); continue
                    retry[str(doc)] = [line, why] if line else None; rule += 1; continue
                save(c, doc, line); retry.pop(str(doc), None); ok += 1
            b["fetched"] = True
            log_save(log)
    RETRY.write_text(json.dumps(retry, ensure_ascii=False), encoding="utf-8")
    print(f"저장 {ok} · 규칙 어긋남 {rule} · 오류 {err} · 다시 보낼 것 {len(retry)}건 (python -m batch.papers.paper_oneline_claude retry)")


def retry():
    if not RETRY.exists():
        print("다시 보낼 것 없음"); return
    data = json.loads(RETRY.read_text(encoding="utf-8"))
    if not data:
        print("다시 보낼 것 없음"); return
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        rows = targets(c, [int(k) for k in data])
    extra = {int(k): v for k, v in data.items() if v}
    submit(rows, extra, label="retry")
    RETRY.write_text("{}", encoding="utf-8")


def cut_docs():
    """받아 온 배치 결과 중 끝까지 못 쓰고 멈춘(stop_reason 이 end_turn 이 아닌) 문서 번호 — 결과는 29일간 다시 받을 수 있음"""
    last = {}                                   # 문서마다 가장 나중 배치 결과만 봄 (다시 보내 고쳐진 것은 빼려고)
    with httpx.Client(timeout=300) as h:
        for b in log_load():
            if b.get("model") not in (None, MODEL):
                continue
            info = h.get(f"{API}/messages/batches/{b['id']}", headers=headers()).json()
            if not info.get("results_url"):
                continue
            for ln in h.get(info["results_url"], headers=headers()).text.splitlines():
                if not ln.strip():
                    continue
                x = json.loads(ln)
                m = x["result"].get("message") or {}
                last[int(x["custom_id"].split("-", 1)[1])] = x["result"]["type"] == "succeeded" and m.get("stop_reason") != "end_turn"
    return {d for d, c in last.items() if c}


def audit():
    """12/4 — 이미 저장된 Claude 요약을 강화된 규칙(bad)으로 다시 검사
    audit          건수와 예시만 보여 줌 (DB 안 바꿈)
    audit --apply  어긋난 것은 요약을 비우고 다시 보낼 목록에 넣음 → 이어서 retry"""
    apply = "--apply" in sys.argv
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True) as c:
        rows = c.execute("SELECT ltrt_sn document_id, smry_cn oneline_ko FROM hdp.rsch_ltrt WHERE smry_mdl_nm = %s", (MODEL,)).fetchall()
        cut = cut_docs()
        hit = [(r["document_id"], r["oneline_ko"], bad(r["oneline_ko"] or "") or ("끝까지 쓰지 못하고 잘림" if r["document_id"] in cut else None))
               for r in rows]
        hit = [h for h in hit if h[2]]
        why = {}
        for _, _, w in hit:
            why[w[:20]] = why.get(w[:20], 0) + 1
        print(f"저장된 {MODEL} 요약 {len(rows)}건 중 규칙 어긋남 {len(hit)}건 · " + ", ".join(f"{k}… {v}" for k, v in why.items()))
        for d, line, _ in hit[:12]:
            print(f"  {d}: {line[:120]}")
        if apply and hit:
            retry = json.loads(RETRY.read_text(encoding="utf-8")) if RETRY.exists() else {}
            for d, line, w in hit:
                c.execute("UPDATE hdp.rsch_ltrt SET smry_cn=NULL, smry_mdl_nm=NULL, smry_dt=NULL WHERE ltrt_sn=%s", (d,))
                retry[str(d)] = None                    # 엉뚱한 글을 보여 주며 고치라고 하면 오히려 따라 함 — 처음부터 다시
            RETRY.write_text(json.dumps(retry, ensure_ascii=False), encoding="utf-8")
            print(f"비움 {len(hit)}건 · 다시 보낼 것 {len(retry)}건 (python -m batch.papers.paper_oneline_claude retry)")


def sample():
    """12/4 — 저장된 Claude 요약 무작위 N건(기본 100)을 엑셀로 뽑아 사람이 내용 확인, 읽기 전용
    sample [N]   같은 N이면 매번 같은 표본(문서 번호로 섞음)"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    n = int(ARGS[1]) if len(ARGS) > 1 and ARGS[1].isdigit() else 100
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        rows = c.execute("""SELECT ltrt_sn document_id, src_cd source_cd, ttl title, smry_cn oneline_ko, abst_cn abstract_txt FROM hdp.rsch_ltrt
                             WHERE smry_mdl_nm = %s ORDER BY md5(ltrt_sn::text || 'oneline-sample') LIMIT %s""",
                         (MODEL, n)).fetchall()
    wb = Workbook()
    ws = wb.active
    ws.title = "표본"
    ws.append(["문서 번호", "출처", "논문 제목", "한 줄 요약", "초록 (앞부분)", "판정 (○ 맞음 / △ 애매 / × 틀림)", "메모"])
    for r in rows:
        ws.append([r["document_id"], r["source_cd"], r["title"], r["oneline_ko"], (r["abstract_txt"] or "")[:800], "", ""])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF"); cell.fill = PatternFill("solid", fgColor="263D6B")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for col, w in zip("ABCDEFG", [10, 8, 45, 50, 70, 12, 24]):
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    ws.freeze_panes = "D2"
    out = config.ROOT / "data" / "papers" / f"한줄요약_표본{len(rows)}_{datetime.now():%y%m%d}.xlsx"
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    print(f"표본 {len(rows)}건 · 저장: {out}")


def fix():
    """12/4 — 배치로 두 번 해도 안 된 것 · 다른 모델(네모트론) 요약이 남은 것을 바로 호출로 정리
    fix          결과만 보여 줌 (DB 안 바꿈)
    fix --apply  규칙을 통과하면 저장, 끝내 안 되면 비움(다른 모델 요약도 지움 — 모델을 하나로 맞춤)
    대상: 연결 논문(판정 '확인') 중 초록이 있고, 요약이 비었거나 다른 모델이 쓴 것"""
    apply = "--apply" in ARGS
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row, autocommit=True) as c:
        rows = c.execute("""
            SELECT d.ltrt_sn document_id, d.src_cd source_cd, d.ttl title, d.abst_cn abstract_txt, d.smry_mdl_nm oneline_model_nm
              FROM hdp.rsch_ltrt d
             WHERE NOT (d.rcntt_yn = 'Y') AND coalesce(d.abst_cn,'') <> ''
               AND (d.smry_cn IS NULL OR d.smry_mdl_nm IS DISTINCT FROM %s)
               AND EXISTS (SELECT 1 FROM hdp.rsch_datst_ltrt dp WHERE dp.ltrt_sn = d.ltrt_sn
                           AND dp.jgmt_cd = '확인' AND coalesce(dp.aprv_cd,'') <> '반려')
             ORDER BY d.ltrt_sn""", (MODEL,)).fetchall()
        print(f"대상 {len(rows)}건{' · 저장함' if apply else ' · 미리보기(DB 안 씀)'}")
        ok = empty = 0
        with httpx.Client(timeout=120) as h:
            for r in rows:
                line, why, extra = None, None, None
                for _ in range(3):                      # 처음 + 고쳐 쓰기 두 번
                    res = h.post(f"{API}/messages", headers=headers(), json=params(r, extra))
                    if res.status_code != 200:
                        why = f"HTTP {res.status_code}"; break
                    m = res.json()
                    line = text_of(m)
                    if m.get("stop_reason") == "refusal":
                        why = "모델이 요약을 거부"; line = None; break
                    why = (bad(line) if line else "빈 응답") or (None if m.get("stop_reason") == "end_turn" else "끝까지 쓰지 못하고 잘림")
                    if not why:
                        break
                    # 한자가 섞이면 그 글자를 □ 로 가려 보여 주고 한글로 바꾸게 함 (그대로 보여 주면 따라 씀)
                    extra = [_ODD.sub("□", line), why + " □ 자리를 알맞은 한글 낱말로 쓰세요."] if line else None
                print(f"- {r['document_id']} [{r['source_cd']}] {r['title'][:60]}" + (f"  (기존: {r['oneline_model_nm']})" if r["oneline_model_nm"] else ""))
                print(f"    → {line if not why else '(저장 안 함) ' + why + (' : ' + line if line else '')}")
                if apply:
                    if why:
                        c.execute("UPDATE hdp.rsch_ltrt SET smry_cn=NULL, smry_mdl_nm=NULL, smry_dt=NULL WHERE ltrt_sn=%s",
                                  (r["document_id"],))
                        empty += 1
                    else:
                        save(c, r["document_id"], line); ok += 1
        if apply:
            print(f"저장 {ok} · 비움 {empty}")


def main():
    if CMD == "fix":
        return fix()
    if CMD == "sample":
        return sample()
    if CMD == "audit":
        return audit()
    if CMD == "test":
        test()
    elif CMD == "submit":
        with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
            rows = targets(c)
        print(f"대상 {len(rows)}건 · 모델 {MODEL}{' · 이미 있는 것도 새로' if REDO else ''}")
        submit(rows)
    elif CMD == "status":
        status()
    elif CMD == "fetch":
        fetch()
    elif CMD == "retry":
        retry()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()

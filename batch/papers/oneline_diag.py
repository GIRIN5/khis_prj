"""한줄요약 Claude 배치 — 저장 안 된(빈 응답) 건이 왜 비었는지 보기, 읽기 전용 (12/4)
  python -m batch.papers.oneline_diag
"""
import collections
import json

import httpx

from batch.papers import paper_oneline_claude as P


def main():
    retry = json.loads(P.RETRY.read_text(encoding="utf-8")) if P.RETRY.exists() else {}
    stops, samples = collections.Counter(), []
    with httpx.Client(timeout=300) as h:
        for b in P.log_load():
            info = h.get(f"{P.API}/messages/batches/{b['id']}", headers=P.headers()).json()
            res = h.get(info["results_url"], headers=P.headers())
            for ln in res.text.splitlines():
                if not ln.strip():
                    continue
                x = json.loads(ln)
                doc = x["custom_id"].split("-", 1)[1]
                if doc not in retry:
                    continue
                m = x["result"].get("message", {})
                types = tuple(c.get("type") for c in m.get("content", []))
                raw = "".join(c.get("text", "") for c in m.get("content", []) if c.get("type") == "text")
                stops[(m.get("stop_reason"), types, "글 있음" if raw.strip() else "글 없음")] += 1
                if len(samples) < 6:
                    samples.append((doc, m.get("stop_reason"), types, m.get("usage", {}).get("output_tokens"), raw[:150]))
    print("(중단 이유, 응답 블록, 글) → 건수")
    for k, v in stops.most_common():
        print(f"  {k} → {v}")
    print("예시:")
    for s in samples:
        print(" ", s)


if __name__ == "__main__":
    main()

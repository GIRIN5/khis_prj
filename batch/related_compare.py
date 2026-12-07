"""관련 데이터셋 기준 비교표 (12/4) — 읽기 전용, DB 를 바꾸지 않음

  python -m batch.related_compare                 대표 데이터셋 20개 자동 선택 (기관마다 1개, 논문 많은 순)
  python -m batch.related_compare CD003 DS-026    지정한 데이터셋(데이터셋 ID)만

세 방식의 상위 3건을 나란히 뽑아 data/related/관련데이터셋_비교_YYMMDD.xlsx 로 저장
  (가) 같은 기관   — 의정원 데모 방식: 같은 기관의 다른 데이터, 논문 많은 순
  (나) 텍스트      — 12/3 구현(backend.services.related.related_text): 데이터명 · 키워드 · 설명 글자 유사도 + 주제 · 질환 가산
  (다) 혼합        — 임베딩(의미) 유사도 + 주제 · 질환 보정, 이유 문구 생성
  (라) 혼합+글자   — (다) + 글자 유사도 0.5배 + 최소 기준(약한 후보는 빼고 3건을 억지로 채우지 않음)
  (마) 2차 보완    — 글자 0.2배, 흔한 주제 보정 축소, 1위 대비 상대 기준(0.08 이내 · 0.80 이상)
  (바) 3차 보완    — (마) + 일반 데이터 → 특정 질환 데이터 0.05 감점, 0.90 이상은 1위와 차이가 커도 남김
  (사) 4차 보완    — (바)에서 '무조건 남김' 기준만 0.90 → 0.85 (0.85 이상 남김, 0.80~0.85는 1위와 0.08 이내만)
  (아) 최종안      — (사) + 0.85 미만이면서 겹치는 주제 · 질환 · 키워드가 없으면 뺌 → backend.services.related 에 반영 (12/4)
  python -m batch.related_compare --check [N] [--seed S]   처음 보는 N개로 검증 + 서비스와 결과 일치 확인
세 방식 모두 같은 다양성 규칙: 같은 묶음(연도판) 제외 · 같은 이름 1건 · 한 기관 최대 2건 ((가)는 같은 기관이라 이 규칙 없음)
"""
import sys
from collections import Counter
from datetime import datetime

import psycopg
from psycopg.rows import dict_row

from backend.core import config
from backend.services import related as RL
from backend.services.ai_gateway import cosine

OUT = config.ROOT / "data" / "related"


def load(c):
    docs = RL._load(c)
    emb = {r["offering_id"]: r["embedding"] for r in c.execute(
        "SELECT pvsn_sn offering_id, embd_vctr embedding FROM hdp.srch_doc WHERE embd_vctr IS NOT NULL")}
    code = {r["offering_id"]: r["offering_cd"] for r in c.execute("SELECT pvsn_sn offering_id, pvsn_cd offering_cd FROM hdp.srch_doc")}
    kw = {r["offering_id"]: set(k.strip().lower() for k in (r["keywords"] or []) if k and len(k.strip()) >= 2) for r in c.execute(
        "SELECT pvsn_sn offering_id, kywd_list keywords FROM hdp.srch_doc")}
    for r in docs:
        r["emb"] = emb.get(r["offering_id"])
        r["code"] = code.get(r["offering_id"])
        r["kw"] = kw.get(r["offering_id"], set())
    return docs


def pick(scored, limit=3, org_cap=2):
    out, names, series, orgs = [], set(), set(), Counter()
    for s, r in scored:
        if r["name_key"] in names or r["series_id"] in series or (org_cap and orgs[r["org_id"]] >= org_cap):
            continue
        names.add(r["name_key"]); series.add(r["series_id"]); orgs[r["org_id"]] += 1
        out.append((s, r))
        if len(out) == limit:
            break
    return out


def same_org(me, docs):
    sc = [((r["paper_cnt"] or 0), r) for r in docs
          if r["org_id"] == me["org_id"] and r["offering_id"] != me["offering_id"] and r["series_id"] != me["series_id"]]
    sc.sort(key=lambda x: (-x[0], x[1]["title"] or ""))
    return pick(sc, org_cap=0)


def text_way(c, me):
    return [(None, r) for r in RL.related_text(c, me["offering_id"])]


def reason(me, r):
    parts = []
    th = me["theme_set"] & r["theme_set"]
    if th:
        parts.append("같은 주제: " + ", ".join(sorted(th)))
    dz = me["disease"] & r["disease"]
    if dz:
        parts.append("같은 질환: " + ", ".join(sorted(dz)))
    kw = sorted(me["kw"] & r["kw"])
    if kw:
        parts.append("공통 키워드: " + ", ".join(kw[:3]))
    return " · ".join(parts) or "설명 내용이 비슷함"


def hybrid(me, docs):
    if not me["emb"]:
        return []
    sc = []
    for r in docs:
        if r["offering_id"] == me["offering_id"] or r["series_id"] == me["series_id"] or not r["emb"]:
            continue
        s = cosine(me["emb"], r["emb"])
        s += 0.03 * min(2, len(me["theme_set"] & r["theme_set"]))      # 주제가 겹치면 조금 올림
        if me["disease"] and r["disease"]:
            s += 0.08 if me["disease"] & r["disease"] else -0.08       # 질환이 같으면 올리고, 다르면 내림
        sc.append((s, r))
    sc.sort(key=lambda x: (-x[0], -(x[1]["paper_cnt"] or 0), x[1]["title"] or ""))
    return pick(sc)


def blend(me, docs, w_text=0.5, floor=0.85):
    """(라) 혼합 + 글자 유사도 일부 + 최소 기준 — 1차 비교에서 (다)가 약했던 점 보완 (12/4)
    점수 = 임베딩 유사도 + 0.5 × 글자 유사도 + 주제 · 질환 보정
    보여 줄 최소 기준: 임베딩 0.85 이상이거나, 질환 · 키워드가 겹치거나, 글자 유사도 0.15 이상 — 못 넘으면 3건을 억지로 채우지 않음"""
    if not me["emb"]:
        return []
    sc = []
    for r in docs:
        if r["offering_id"] == me["offering_id"] or r["series_id"] == me["series_id"] or not r["emb"]:
            continue
        e = cosine(me["emb"], r["emb"])
        t = RL._cos(me["vec"], r["vec"])
        s = e + w_text * t + 0.03 * min(2, len(me["theme_set"] & r["theme_set"]))
        same_dz = bool(me["disease"] & r["disease"])
        if me["disease"] and r["disease"]:
            s += 0.08 if same_dz else -0.08
        if not (e >= floor or same_dz or (me["kw"] & r["kw"]) or t >= 0.15):
            continue
        sc.append((s, r))
    sc.sort(key=lambda x: (-x[0], -(x[1]["paper_cnt"] or 0), x[1]["title"] or ""))
    return pick(sc)


GENERIC_THEME = {"건강검진·조사", "청구·보험·사망"}   # 너무 많은 데이터셋에 붙는 주제 — 보정을 작게


def blend2(me, docs, w_text=0.2, floor=0.80, gap=0.08):
    """(마) (라) 2차 보완 (12/4)
    - 글자 유사도 0.5배 → 0.2배: 공단 설명 양식이 같아 위암 · 간암이 올라오던 문제
    - 흔한 주제(건강검진·조사, 청구·보험·사망)는 보정 0.03 → 0.01
    - 키워드 겹침은 통과 조건에서 뺌: '검사결과' · '장애' 같은 흔한 단어로 엉뚱한 것이 붙던 문제
    - 최소 기준을 절대값(임베딩 0.85) 대신 상대값으로: 점수 0.80 이상이면서 1위보다 0.08 이내
      → NEDIS · 복지패널처럼 전체 점수대가 낮은 데이터셋이 0건이 되지 않고, 1위와 차이 큰 꼬리만 잘림"""
    if not me["emb"]:
        return []
    sc = []
    for r in docs:
        if r["offering_id"] == me["offering_id"] or r["series_id"] == me["series_id"] or not r["emb"]:
            continue
        e = cosine(me["emb"], r["emb"])
        t = RL._cos(me["vec"], r["vec"])
        th = me["theme_set"] & r["theme_set"]
        s = e + w_text * t + sum(0.01 if x in GENERIC_THEME else 0.03 for x in sorted(th)[:2])
        if me["disease"] and r["disease"]:
            s += 0.08 if me["disease"] & r["disease"] else -0.08
        sc.append((s, r))
    if not sc:
        return []
    best = max(x[0] for x in sc)
    sc = [x for x in sc if x[0] >= floor and x[0] >= best - gap]
    sc.sort(key=lambda x: (-x[0], -(x[1]["paper_cnt"] or 0), x[1]["title"] or ""))
    return pick(sc)


def blend3(me, docs, w_text=0.2, floor=0.80, gap=0.08, sure=0.90, narrow=0.05, need_reason=False):
    """(바) (마) 3차 보완 (12/4)
    - 질환 없는 일반 데이터(자격 · 조사 등) → 특정 질환 데이터는 0.05 내림: 자격 및 보험료 → 간암 · 대장암 문제
    - 1위 대비 0.08 기준은 유지하되, 점수 0.90 이상이면 1위와 차이가 커도 남김
      → 1위가 거의 같은 데이터(이식자정보, 다른 병원 Baseline)일 때 2~3위의 좋은 후보가 잘리던 문제"""
    if not me["emb"]:
        return []
    sc = []
    for r in docs:
        if r["offering_id"] == me["offering_id"] or r["series_id"] == me["series_id"] or not r["emb"]:
            continue
        e = cosine(me["emb"], r["emb"])
        t = RL._cos(me["vec"], r["vec"])
        th = me["theme_set"] & r["theme_set"]
        s = e + w_text * t + sum(0.01 if x in GENERIC_THEME else 0.03 for x in sorted(th)[:2])
        if me["disease"] and r["disease"]:
            s += 0.08 if me["disease"] & r["disease"] else -0.08
        elif r["disease"] and not me["disease"]:
            s -= narrow
        if need_reason and s < sure and not (th or (me["disease"] & r["disease"]) or (me["kw"] & r["kw"])):
            continue                            # (아) 점수도 약하고 겹치는 주제 · 질환 · 키워드도 없으면 뺌
        sc.append((s, r))
    if not sc:
        return []
    best = max(x[0] for x in sc)
    sc = [x for x in sc if x[0] >= floor and (x[0] >= best - gap or x[0] >= sure)]
    sc.sort(key=lambda x: (-x[0], -(x[1]["paper_cnt"] or 0), x[1]["title"] or ""))
    return pick(sc)


def tuning_set(docs):
    """1~4차 보완 때 눈으로 보며 맞춘 20개 — 기관마다 1개(논문 많은 것), 그중 논문 많은 순"""
    best = {}
    for r in sorted(docs, key=lambda r: -(r["paper_cnt"] or 0)):
        best.setdefault(r["org_id"], r)
    return sorted(best.values(), key=lambda r: -(r["paper_cnt"] or 0))[:20]


def check(n=30, seed=1204):
    """(아) = (사) + 근거 없는 약한 연결 제외: 점수 0.85 미만이면서 겹치는 주제 · 질환 · 키워드가 없으면 뺌"""
    """검증: 규칙을 맞출 때 안 본 데이터셋 n개를 무작위로 뽑아 (다) · (사)만 보여 줌 + 전체 데이터셋 분포
    — 이 결과를 보고 개별 데이터셋에 맞춰 다시 숫자를 고치지 않음 (그러면 검증이 의미 없어짐)"""
    import random
    from collections import Counter
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        docs = load(c)
    seen = {r["offering_id"] for r in tuning_set(docs)}
    pool = sorted([r for r in docs if r["offering_id"] not in seen and r["emb"]], key=lambda r: r["code"] or "")
    if seed != 1204:                            # 1차 검증(seed 1204)에서 본 30개도 뺌 — 그걸 보고 (아)를 만들었으므로
        first = {r["offering_id"] for r in random.Random(1204).sample(pool, min(30, len(pool)))}
        pool = [r for r in pool if r["offering_id"] not in first]
    base = random.Random(seed).sample(pool, min(n, len(pool)))
    rows = []
    for me in base:
        h, g = hybrid(me, docs), blend3(me, docs, sure=0.85, need_reason=True)
        for i in range(3):
            def cell(lst):
                return f"{lst[i][1]['title']} ({lst[i][1]['org_nm']})" if i < len(lst) else ""
            rows.append([me["code"] if i == 0 else "", me["title"] if i == 0 else "", me["org_nm"] if i == 0 else "", i + 1,
                         cell(h), cell(g), reason(me, g[i][1]) if i < len(g) else "",
                         round(g[i][0], 3) if i < len(g) else "", ""])
    cnt, weak, total, diff = Counter(), 0, 0, 0
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c2:
        for me in docs:
            if not me["emb"]:
                continue
            g = blend3(me, docs, sure=0.85, need_reason=True)
            diff += [r["offering_id"] for _, r in g] != [r["offering_id"] for r in RL.related(c2, me["offering_id"])]
            cnt[len(g)] += 1
            for _, r in g:
                total += 1
                weak += reason(me, r) == "설명 내용이 비슷함"
    wb = Workbook()
    ws = wb.active
    ws.title = "검증"
    ws.append(["데이터셋 ID", "기준 데이터셋", "기관", "순위", "(다) 혼합", "(아) 최종안", "(아) 이유", "(아) 점수", "판정 (○ 맞음 / △ 애매 / × 틀림)"])
    for r in rows:
        ws.append(r)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF"); cell.fill = PatternFill("solid", fgColor="263D6B")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for col, w in zip("ABCDEFGHI", [11, 30, 16, 6, 34, 34, 30, 8, 14]):
        ws.column_dimensions[col].width = w
    thin = Side(style="thin", color="BFBFBF")
    for i, row in enumerate(ws.iter_rows(min_row=2), start=0):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if i % 3 == 0:
                cell.border = Border(top=thin)
    ws.freeze_panes = "E2"
    s = wb.create_sheet("전체 분포")
    all_n = sum(cnt.values())
    s.append(["(아) 규칙을 전체 데이터셋에 적용한 결과", "데이터셋 수", "비율"])
    for k in (0, 1, 2, 3):
        s.append([f"관련 데이터셋 {k}건", cnt[k], f"{cnt[k] / all_n:.0%}" if all_n else ""])
    s.append([])
    s.append(["이유가 '설명 내용이 비슷함'뿐인 연결", weak, f"{weak / total:.0%}" if total else ""])
    s.append([f"검증 표본: 이미 본 데이터셋을 뺀 {len(pool)}개 중 무작위 {len(base)}개 (seed {seed})"])
    s.column_dimensions["A"].width = 48
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"관련데이터셋_검증_{datetime.now():%y%m%d}_seed{seed}.xlsx"
    wb.save(out)
    print(f"서비스(backend.services.related)와 결과가 다른 데이터셋: {diff}개" + ("" if diff else " — 일치"))
    print(f"검증 {len(base)}개 · 전체 {all_n}개 분포: " + ", ".join(f"{k}건 {cnt[k]}" for k in (0, 1, 2, 3)) + f" · 저장: {out}")


def main():
    if sys.argv[1:2] == ["--check"]:
        args = sys.argv[2:]
        seed = int(args[args.index("--seed") + 1]) if "--seed" in args else 1204
        nums = [x for i, x in enumerate(args) if x.isdigit() and (i == 0 or args[i - 1] != "--seed")]
        return check(int(nums[0]) if nums else 30, seed)
    with psycopg.connect(config.portal_dsn(), row_factory=dict_row) as c:
        docs = load(c)
        want = sys.argv[1:]
        if want:
            base = [r for r in docs if r["code"] in want]
        else:
            base = tuning_set(docs)
        rows = []
        for me in base:
            a, b, h, d, m, f, g = same_org(me, docs), text_way(c, me), hybrid(me, docs), blend(me, docs), blend2(me, docs), blend3(me, docs), blend3(me, docs, sure=0.85)
            for i in range(3):
                def cell(lst):
                    return f"{lst[i][1]['title']} ({lst[i][1]['org_nm']})" if i < len(lst) else ""
                rows.append([me["code"] if i == 0 else "", me["title"] if i == 0 else "", me["org_nm"] if i == 0 else "",
                             ", ".join(sorted(me["theme_set"])) if i == 0 else "", i + 1,
                             cell(a), cell(b), cell(h), cell(d), cell(m), cell(f), cell(g), reason(me, g[i][1]) if i < len(g) else "",
                             round(g[i][0], 3) if i < len(g) else "", ""])
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    wb = Workbook()
    ws = wb.active
    ws.title = "비교"
    ws.append(["데이터셋 ID", "기준 데이터셋", "기관", "주제", "순위", "(가) 같은 기관", "(나) 텍스트", "(다) 혼합", "(라) 혼합+글자+최소기준", "(마) 2차 보완", "(바) 3차 보완", "(사) 4차 보완", "(사) 이유", "(사) 점수", "고른 방식 (가~사)"])
    for r in rows:
        ws.append(r)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF"); cell.fill = PatternFill("solid", fgColor="263D6B")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for col, w in zip("ABCDEFGHIJKLMNO", [11, 30, 16, 14, 6, 26, 26, 26, 26, 26, 26, 34, 30, 8, 12]):
        ws.column_dimensions[col].width = w
    thin = Side(style="thin", color="BFBFBF")
    for i, row in enumerate(ws.iter_rows(min_row=2), start=0):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if i % 3 == 0:
                cell.border = Border(top=thin)
    ws.freeze_panes = "F2"
    s = wb.create_sheet("방식 설명")
    for line in __doc__.strip().splitlines():
        s.append([line])
    s.column_dimensions["A"].width = 110
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"관련데이터셋_비교_{datetime.now():%y%m%d}.xlsx"
    wb.save(out)
    print(f"기준 데이터셋 {len(base)}개 · 저장: {out}")
    no_emb = sum(1 for r in docs if not r["emb"])
    if no_emb:
        print(f"※ 임베딩 없는 데이터셋 {no_emb}개 — (다)에서 빠짐 (관리자 › 검색 색인 갱신으로 채울 수 있음)")


if __name__ == "__main__":
    main()

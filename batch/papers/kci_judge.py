"""KCI 후보 연결(미검수)의 규칙 판정 — PubMed 규칙(r2)을 영문 제목 · 초록에, 같은 원칙의 국문 규칙을 국문 제목 · 초록에 (11/19)

실행 (hdp-proto 폴더, batch.papers.kci_load_rsch --apply 뒤):
  .\\.venv\\Scripts\\python -m batch.papers.kci_judge            미리보기 — 판정 건수 · 샘플 엑셀만 (DB 그대로)
  .\\.venv\\Scripts\\python -m batch.papers.kci_judge --apply    판정 결과를 rsch.dataset_document 에 기록

대상: rsch.dataset_document 중 메모 'KCI 검색식 k1 후보' · 판정 '미검수' · 판정 주체 비어 있음 (PubMed로 판정된 연결은 건드리지 않음)
판정 질문은 PubMed와 같다: '이 논문이 이 데이터를 분석 자료로 썼는가'
  영문 : batch.papers.judge_rules.judge (PubMed 규칙 그대로) — 영문 제목 · 영문 초록
  국문 : 데이터 이름(한글 검색식의 이름 · 약어)이
         · 제목에 있으면 확인
         · 초록의 '사용 문장'(자료를 이용 · 활용 · 분석 · 대상으로 · 제n기 · 연도 자료 …)에 있으면 확인
         · 배경 · 선행연구 문장에만 있으면 검토
       문서 유형(문헌고찰 · 메타분석 · 증례 · 프로토콜 …)은 제외, 단일기관 · 공표 통계 신호는 확인 대신 검토
  합치기: 제외(문서 유형)가 하나라도 있으면 제외 → 확인이 하나라도 있으면 확인 → 나머지는 검토
  기록  : 확인 · 제외 → 판정 주체 '규칙' · 사유 · 근거 문장
          검토 → 판정은 '미검수' 그대로, 사유에 '규칙 검토: …' (다음 단계 AI 판정 대상)
  병원 단독 데이터(소속 기반 검색식)는 규칙 대상이 아님 → 그대로 미검수
"""
import random
import re
import sys
from collections import Counter
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from backend.core import config
from batch.papers import kci_match as K
from batch.papers import kci_query_rules as SP
from batch.papers.judge_rules import judge as judge_en
from batch.papers.pubmed_query_rules import S

MEMO = f"KCI 검색식 {SP.SET_CD} 후보"
OUT = config.ROOT / "data" / "papers_work" / "kci_query"

USE_KO = re.compile(r"(자료|데이터|원시\s*자료|DB|데이터베이스|조사\s*결과|패널)\s*(를|을|의|에서|로|으로|와|과)?\s*(이용|활용|사용|분석|바탕|토대|기반|근거|연계)"
                    r"|(이용|활용|사용|분석)\s*하(여|였|고|였다|였으며)|(이용|활용|사용)한|대상으로|참여자|응답자|조사\s*대상|분석\s*대상"
                    r"|제\s*\d+\s*(기|차)|\d{4}\s*년\s*(자료|데이터)|\d{4}\s*[~\-–]\s*\d{4}\s*년|원자료|마이크로\s*데이터")
# 선행연구 · 배경 표현이 있어도 '제n차 · 제n기 자료 · 자료를 이용/활용 · 연계' 처럼 분명한 사용 표현이 있으면 사용 문장으로 봄
STRONG_KO = re.compile(r"제?\s*\d+\s*(차|기)\s*(\(\d{4}\s*년?\))?\s*(년도)?\s*(자료|데이터|조사)|(자료|데이터)\s*(를|을)\s*(이용|활용|사용|분석|연계)|연계하여")
NONUSE_KO = re.compile(r"선행\s*연구|이전\s*연구|기존\s*연구|보고된\s*바|보고되었|에\s*따르면|와\s*일치|과\s*일치|와\s*비교하여|문헌")
DOCX_KO = re.compile(r"문헌\s*고찰|체계적\s*문헌|메타\s*분석|주제\s*범위\s*(문헌)?\s*고찰|증례|사례\s*보고|프로토콜|종설|논평|정정\s*(공고|문)|철회")
DOCR_KO = re.compile(r"고찰|소개|현황과\s*과제|운영\s*(방안|계획|현황)|설계와\s*(현황|방법)|개선\s*방안|활용\s*방안|이용\s*안내|구축\s*(방안|사례)|법적")
SINGLE_KO = re.compile(r"본원|일개\s*(대학)?\s*(병원|기관|의료기관)|단일\s*기관|일\s*대학\s*병원|한\s*대학\s*병원|일\s*상급\s*종합병원")
AGG_KO = re.compile(r"통계\s*연보|공표\s*(된)?\s*통계|국가\s*통계\s*포털|KOSIS|집계\s*(자료|통계)|공개\s*통계")
BG_KO = re.compile(r"^\s*(배경|서론|연구\s*배경|Background|Introduction)\s*[:：]", re.I)
LAB_KO = re.compile(r"^\s*(배경|서론|연구\s*배경|목적|연구\s*목적|방법|연구\s*방법|결과|연구\s*결과|결론|고찰)\s*[:：]")
SENT_KO = re.compile(r"(?<=[.!?。])\s+|(?<=다\.)|\s+(?=(?:배경|목적|방법|결과|결론)\s*[:：])")


def ko_names(code):
    """한글 검색식에서 데이터 이름(이름으로 찾는 식만). 주제어 조합 식(결핵 AND 신고 …)이면 None"""
    names = []
    if code in SP.KO:
        n = K.parse(SP.KO[code])
        kids = n[1] if n[0] == "OR" else [n]
        if not all(x[0] == "T" for x in kids):
            return None
        names = [x[1] for x in kids if x[2] in ("ko", "tiab")]
    d = next((x for x in S if x["code"] == code), None)
    acr = list(d["acr"]) if d else []
    return names, acr


def judge_ko(code, title, abstract):
    nm = ko_names(code)
    if nm is None:
        return "검토", "국문: 주제어로 찾는 데이터", ""
    names, acr = nm
    if not names and not acr:
        return "검토", "국문: 한글 이름 없음", ""
    pats = [r"\s*".join(map(re.escape, re.sub(r"\s+", "", x))) for x in names]      # 띄어쓰기 무시
    pats += [r"(?<![A-Za-z0-9])" + re.escape(a) + r"(?![A-Za-z0-9])" for a in acr]
    rx = re.compile("|".join(pats))
    title, abstract = title or "", abstract or ""
    m = DOCX_KO.search(title)
    if m:
        return "제외", f"국문: 문서 유형 '{m.group(0)}'", title
    flag = SINGLE_KO.search(f"{title} {abstract}") or AGG_KO.search(f"{title} {abstract}")
    if rx.search(title):
        r = DOCR_KO.search(rx.sub(" ", title))
        if r:
            return "검토", f"국문: 제목에 이름이 있으나 소개 · 정책 문서 가능 '{r.group(0)}'", title
        return ("검토", f"국문: 제목에 이름이 있으나 단일기관 · 공표통계 신호 '{flag.group(0)}'", title) if flag else ("확인", "국문: 제목에 데이터 이름", title)
    sec, named = "", []
    for s in (x.strip() for x in SENT_KO.split(abstract) if x and x.strip()):
        lm = LAB_KO.match(s)
        if lm:
            sec = re.sub(r"\s+", "", lm.group(1))
        if not rx.search(s):
            continue
        named.append(s)
        if sec not in ("배경", "서론", "연구배경") and not BG_KO.match(s) and USE_KO.search(s) and (STRONG_KO.search(s) or not NONUSE_KO.search(s)):
            return ("검토", f"국문: 사용 문장이 있으나 단일기관 · 공표통계 신호 '{flag.group(0)}'", s) if flag else ("확인", "국문: 사용 문장에 데이터 이름", s)
    if not named:
        return "검토", "국문: 초록에 데이터 이름 없음", ""
    return "검토", "국문: 이름이 배경 · 비교 문장에만 나옴", named[0]


def combine(en, ko):
    for v in (en, ko):
        if v[0] == "제외":
            return v
    for v in (ko, en):
        if v[0] == "확인":
            return v
    return ("검토", f"{en[1]} / {ko[1]}", ko[2] or en[2])


def main(apply=False):
    dsn = config.portal_dsn() if config else __import__("os").environ["KQ_DSN"]
    n = Counter(); why = Counter(); rows_out = []
    with psycopg.connect(dsn, row_factory=dict_row) as c:
        q = lambda s, a=None: c.execute(s, a).fetchall()  # noqa: E731
        generic = set()
        for r in q("SELECT rul_jgmt_cn build_log FROM hdp.rsch_srch_cnd WHERE srch_cnd_bndl_cd = %s AND rul_jgmt_cn IS NOT NULL", (SP.BASE_SET,)):
            for x in r["build_log"] or []:
                if x.get("kind") in ("이름", "이름(파생)") and "한국 조건" in (x.get("decision") or ""):
                    generic.add((x.get("term") or "").lower())
        generic = frozenset(generic)
        todo = q("""SELECT dd.datst_sn dataset_id, dd.ltrt_sn document_id, sq.srch_cnd_cd query_cd, d.ttl title, d.eng_ttl title_en, d.abst_cn abstract_txt, a.abstract_en, a.title atitle, a.abstract aabs,
                           o.pvsn_cd offering_cd, d.src_idntf_no source_key
                    FROM hdp.rsch_datst_ltrt dd JOIN hdp.rsch_srch_cnd sq USING (srch_cnd_sn) JOIN hdp.rsch_ltrt d USING (ltrt_sn)
                    LEFT JOIN kci.kci_article a ON a.article_id = coalesce(CASE WHEN d.src_cd = 'KCI' THEN d.src_idntf_no END,
                         (SELECT substr(k, 5) FROM unnest(d.etc_src_idntf_no_list) k WHERE k LIKE 'KCI:%%' LIMIT 1))
                    LEFT JOIN hdp.mtdt_pvsn o ON o.pvsn_sn = dd.pvsn_sn
                    WHERE dd.memo_cn = %s AND dd.jgmt_cd = '미검수' AND dd.jgmt_mnbd_cd IS NULL""", (MEMO,))
        print(f"■ 대상 {len(todo):,}건 (KCI 후보 · 미검수)")
        for r in todo:
            t_en = r["title_en"] or r["atitle"] or ""
            ab_en = (r["abstract_en"] or r["aabs"] or "") + " Korea."      # KCI 는 국내 학술지 — '한국 조건' 은 충족으로 봄
            en = judge_en(r["query_cd"], t_en, ab_en, generic)
            if en[1].startswith("판정 규칙 대상 아님"):
                v = ("대상 아님", en[1], "")
            else:
                ko = judge_ko(r["query_cd"], r["atitle"] or r["title"], r["aabs"] or "")
                v = combine(en, ko)
            n[v[0]] += 1; why[(v[0], v[1][:60])] += 1
            rows_out.append((r["query_cd"], r["offering_cd"] or "", v[0], v[1], (v[2] or "")[:400], r["atitle"] or r["title"], r["source_key"]))
            if apply and v[0] in ("확인", "제외"):
                c.execute("""UPDATE hdp.rsch_datst_ltrt SET jgmt_cd = %s, jgmt_mnbd_cd = '규칙', jgmt_rsn_cn = %s, bss_cn = %s, jgmt_dt = now()
                             WHERE datst_sn = %s AND ltrt_sn = %s AND jgmt_cd = '미검수' AND jgmt_mnbd_cd IS NULL""",
                          (v[0], v[1][:200], v[2] or None, r["dataset_id"], r["document_id"]))
            elif apply and v[0] == "검토":
                c.execute("""UPDATE hdp.rsch_datst_ltrt SET jgmt_rsn_cn = %s, bss_cn = %s
                             WHERE datst_sn = %s AND ltrt_sn = %s AND jgmt_cd = '미검수' AND jgmt_mnbd_cd IS NULL""",
                          (("규칙 검토: " + v[1])[:200], v[2] or None, r["dataset_id"], r["document_id"]))
        if apply:
            c.commit()
    print("■ " + ("판정 기록 완료" if apply else "미리보기 (DB 변경 없음 — 기록하려면 --apply)"))
    for k in ("확인", "제외", "검토", "대상 아님"):
        print(f"  {k}: {n.get(k, 0):,}")
    print("■ 사유 (많은 순 20)")
    for (v, w), k in why.most_common(20):
        print(f"  {v} · {w}: {k:,}")
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        OUT.mkdir(parents=True, exist_ok=True)
        wb = Workbook(); ws = wb.active; ws.title = "규칙 판정 샘플"
        H = ["검색식", "제공", "판정", "사유", "근거 문장", "제목", "KCI 논문ID", "맞음/아님"]
        ws.append(H)
        for x in ws[1]: x.font = Font(name="맑은 고딕", bold=True); x.fill = PatternFill("solid", fgColor="D9D9D9")
        random.seed(19)
        for v in ("확인", "제외", "검토"):
            pool = [x for x in rows_out if x[2] == v]
            for x in random.sample(pool, min(40, len(pool))):
                ws.append(list(x) + [""])
        for col, w in zip("ABCDEFGH", [14, 9, 7, 40, 70, 60, 14, 9]): ws.column_dimensions[col].width = w
        f = OUT / f"KCI_규칙판정_샘플_{SP.SET_CD}.xlsx"; wb.save(f); print(f"■ 샘플 엑셀: {f}")
    except Exception as e:  # noqa: BLE001
        print(f"  (샘플 엑셀 생략: {e})")


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)

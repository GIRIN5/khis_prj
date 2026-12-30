// 검색 결과 - 데이터셋 · 항목 · 연구정보(논문·연구자) · 대화형 AI
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api, askStream, errText } from "../api";
import { go } from "../router";

const kept = { get: (k) => { try { return JSON.parse(sessionStorage.getItem(k)); } catch { return null; } },
  set: (k, v) => { try { sessionStorage.setItem(k, JSON.stringify(v)); } catch { /* 저장 불가 환경 무시 */ } },
  del: (k) => { try { sessionStorage.removeItem(k); } catch { /* 무시 */ } } };
import { Badge, Btn, Empty, Icon, Pager, Spinner } from "../components/ui";
import { AuthorLine, DatasetCard, DatasetPapersPop, DatasetTable, fromV1, isKci, Linkified, PaperCard, ResearcherCard, ResearcherDrawer, openPaperUrl } from "../components/Catalog";
import { SearchBox } from "./Home";
import { on, TAB_FEATURE } from "../features";
import { SoonPage } from "../components/Soon";

const SORTS = [["relevance", "정확도순"], ["views", "조회수순"], ["latest", "최신순"]];
const ACCESS_KO = { 포털신청: "이 포털에서 신청", 링크연결: "제공기관에서 신청" };

const MAX_Q = 100;   // 검색어 최대 글자 수 — 공식 API(q 1~100자)와 같게 (12/23)
const YEARS = Array.from({ length: new Date().getFullYear() - 1979 }, (_, i) => String(new Date().getFullYear() - i));   // 12/16 수집 기간 선택 (자료 범위 1986~)

export default function Search({ route }) {
  const tab = route.query.tab === "paper" ? "research" : route.query.tab || "dataset";
  const [q, setQ] = useState(route.query.q || "");
  const [t, setT] = useState(tab);
  useEffect(() => { setQ(route.query.q || ""); setT(tab); }, [route.query.q, tab]);
  const tooLong = (tab === "dataset" || tab === "research") && (route.query.q || "").trim().replace(/\s+/g, " ").length > MAX_Q;
  if (!on(TAB_FEATURE[tab])) return <SoonPage title={{ ai: "대화형 AI 검색", element: "항목 검색", research: "연구정보", cohort: "코호트" }[tab]} />;
  return (
    <>
      <div className="sbar"><div className="sbar-in" style={{ display: "block" }}><SearchBox tab={t} setTab={(k) => { setT(k); if (k !== "cohort") go(`/search?tab=${k}&q=${encodeURIComponent(q)}`); else go("/cohort"); }} q={q} setQ={setQ} big={false} /></div></div>
      <div className="content">
        <div className="crumbs"><a onClick={() => go("/home")}>홈</a> › 검색 결과</div>
        {tooLong && <Empty title={`검색어는 ${MAX_Q}자까지 입력할 수 있습니다`}>검색어를 줄여서 다시 검색해 주세요.</Empty>}
        {!tooLong && tab === "dataset" && <DatasetResults key={JSON.stringify(route.query)} q={route.query.q || ""} query={route.query} />}
        {tab === "element" && <ElementResults q={route.query.q || ""} />}
        {!tooLong && tab === "research" && <ResearchResults q={route.query.q || ""} />}
        {tab === "ai" && <AiResults q={route.query.q || ""} />}
      </div>
    </>
  );
}

// 12/21: 필터 · 정렬은 주소(URL)가 기준 — 새로고침 · 주소 공유 · 상세에서 돌아오기 모두 같은 화면
// 필터를 바꿀 땐 주소만 바꾸고 방문 기록은 쌓지 않음(replaceState) → 뒤로 가기 한 번이면 검색 전 화면으로
const LIST_KEYS = ["category", "health_theme", "health_category", "topic", "org", "apply_type"];
const fromQuery = (query) => {
  const o = { yf: query.year_from || "", yt: query.year_to || "" };
  ["yf", "yt"].forEach((k) => { if (!/^\d{4}$/.test(o[k])) o[k] = ""; });
  if (o.yf && o.yt && o.yf > o.yt) [o.yf, o.yt] = [o.yt, o.yf];     // 예전 주소에 거꾸로 든 기간은 바로잡음 (12/23)
  LIST_KEYS.forEach((k) => { o[k] = query[k] ? String(query[k]).split(/,(?![^(]*\))/).filter(Boolean) : []; });
  return o;
};
const toHash = (q, f, sort) => {
  const p = new URLSearchParams({ tab: "dataset" });
  if (q) p.set("q", q);
  LIST_KEYS.forEach((k) => f[k]?.length && p.set(k, f[k].join(",")));
  if (f.yf) p.set("year_from", f.yf);
  if (f.yt) p.set("year_to", f.yt);
  if (sort && sort !== "relevance") p.set("sort", sort);
  return "#/search?" + p.toString();
};

function DatasetResults({ q, query }) {
  // 검색 API v1 (API-01 검색 · API-03 주제 바로가기) — 정렬·필터·페이지는 API가 계산, 화면은 받은 대로 보여 줌 (11/24)
  const K = "ds:" + location.hash;                  // 상세에 갔다가 뒤로 오면 불러 둔 목록 · 쪽 · 보기 방식 그대로 (필터 · 정렬은 주소에서)
  const saved = useMemo(() => kept.get(K), [K]);
  const [f, setF] = useState(() => fromQuery(query));     // 12/15: 데이터 범주 · 보건 주제 필터
  const [g, setG] = useState(f);                    // 12/30: 고르는 중인 조건 — '필터 적용'을 눌러야 f로 넘어가 조회됨
  const both = (u) => { setF(u); setG(u); };        // 적용 필터의 X · 전체 초기화는 바로 반영
  const [sort, setSort] = useState({ recent: "latest", name: "relevance", papers: "relevance" }[query.sort] || query.sort || "relevance");
  const [view, setView] = useState(saved?.view || "list");
  const [r, setR] = useState(null);
  const [rp, setRp] = useState("");                 // 지금 보이는 목록이 어떤 조건(params)의 결과인지
  const [items, setItems] = useState([]);
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState(false);          // 12/21: 새 결과를 받는 중 — 이전 결과는 그대로 두고 흐리게
  const seq = useRef(0);
  const first = useRef(true);
  const SIZE = 10;                                   // 12/10: 번호형 페이지 · 10건씩 (더 보기 대신)
  const params = useMemo(() => {
    const p = new URLSearchParams({ q, sort, size: SIZE });
    ["category", "topic", "org", "apply_type", "health_category", "health_theme"].forEach((k) => f[k]?.length && p.set(k, f[k].join(",")));
    if (f.yf.length === 4) p.set("year_from", f.yf);
    if (f.yt.length === 4) p.set("year_to", f.yt);
    return p.toString();
  }, [q, sort, f]);
  const [retry, setRetry] = useState(0);
  useEffect(() => {                 // 필터 · 정렬이 바뀌면 주소만 바꿈 (방문 기록은 그대로)
    const h = toHash(q, f, sort);
    if (location.hash !== h) history.replaceState(history.state, "", h);
  }, [q, f, sort]);
  const top = useRef(null);
  // 12/21: 목록을 비우지 않고 새 결과가 오면 바꿔 끼움 (깜빡임 없음). 늦게 온 이전 응답은 버림
  const load = (n, after) => {
    const id = ++seq.current; setBusy(true);
    api(`/api/web/datasets/search?${params}&page=${n}`, { quiet: true })
      .then((x) => { if (id !== seq.current) return; setR(x); setRp(params); setItems(x.items.map(fromV1)); setPage(n); setBusy(false); after?.(); })
      .catch(() => { if (id !== seq.current) return; setR({ total: 0, items: [], facets: {}, error: true }); setBusy(false); });   // 요청 실패 = 오류 화면(E-04). 정상 응답 0건과 구분 (12/1)
  };
  useEffect(() => {
    if (first.current && saved?.params === params && saved.r && !saved.r.error) {
      first.current = false; setR(saved.r); setRp(params); setItems(saved.items); setPage(saved.page); return;
    }
    first.current = false;
    load(1, jump.current ? toList : undefined);
    jump.current = false;
  }, [params, retry]);
  const jump = useRef(false);
  const main = useRef(null);
  const side = useRef(null);
  // 필터를 적용하면 결과 맨 위로. 한 줄로 쌓이는 좁은 화면에서는 필터 아래의 목록으로
  const toList = () => { const m = main.current, a = side.current; const stacked = m && a && m.getBoundingClientRect().top >= a.getBoundingClientRect().bottom;
    (stacked ? m : top.current)?.scrollIntoView({ block: "start", behavior: "smooth" }); };
  const pend = LIST_KEYS.reduce((n, k) => { const a = f[k] || [], b = g[k] || []; return n + a.filter((x) => !b.includes(x)).length + b.filter((x) => !a.includes(x)).length; }, 0)
    + (f.yf !== g.yf ? 1 : 0) + (f.yt !== g.yt ? 1 : 0);   // 아직 적용하지 않은 변경 수
  const applyF = () => { if (!pend) return; jump.current = true; setF(g); };
  const goPage = (n) => load(n, () => top.current?.scrollIntoView({ block: "start", behavior: "smooth" }));   // 쪽 번호 → 그 쪽만 다시 받아 바꿈. 목록 맨 위로
  useEffect(() => { if (r && !r.error && rp) kept.set(K, { view, params: rp, r, items, page }); }, [K, view, rp, r, items, page]);
  const tog = (k, v) => setG((x) => { const a = x[k] || []; return { ...x, [k]: a.includes(v) ? a.filter((y) => y !== v) : [...a, v] }; });
  // 값이 하나뿐이고 그게 전체 건수와 같으면(예: '제공기관에서 신청 355') 고를 의미가 없으므로 숨김 (11/30)
  const useless = (fk, k) => { const a = r?.facets?.[fk] || []; return a.length === 1 && a[0].count === r.total && !(g[k] || []).length; };
  const [fopen, setFopen] = useState({});   // 12/16: 묶음의 펼침 상태 — 누르기 전에는 fold=true 묶음만 접혀 있음 (12/23: 모든 묶음에 접기)
  const isOpen = (k, fold) => fopen[k] ?? !fold;
  // top: 앞에서부터 이만큼만 보이고 나머지는 '기타'로 묶음(누르면 펼침). 고른 값은 항상 보임 (12/23 제공 기관 9곳 + 기타)
  const shown = (k, fk, fold, top) => r.facets[fk].filter(({ value: v }, i) => (g[k] || []).includes(v) || (isOpen(k, fold) && (!top || i < top || fopen[k + ":etc"])));
  const group = (k, title, label = (v) => v, fk = k, fold = false, top = 0) => (r?.facets?.[fk]?.length && !useless(fk, k) ? (
    <div className="fgroup fold">
      <button type="button" className="ft fold-h" aria-expanded={isOpen(k, fold)} onClick={() => setFopen((o) => ({ ...o, [k]: !(o[k] ?? !fold) }))}>
        {title}<span className="fold-m">{isOpen(k, fold) ? "접기" : "펼치기"}<i className={isOpen(k, fold) ? "up" : ""} /></span></button>
      {shown(k, fk, fold, top).map(({ value: v, count: n, code }) => (
        <label key={v} className={n === 0 && !(g[k] || []).includes(v) ? "fopt zero" : "fopt"}>   {/* 12/15: 0건은 숨기지 않고 흐리게 + 선택 막음 (이미 고른 값은 해제 가능) */}
          <input type="checkbox" checked={(g[k] || []).includes(v)} disabled={n === 0 && !(g[k] || []).includes(v)} onChange={() => tog(k, v)} /><span className="ftx" title={label(v)}>{label(v)}</span>{code && <small className="fcode">{code}</small>}<span className="n">{n}</span></label>
      ))}
      {top > 0 && isOpen(k, fold) && r.facets[fk].length > top && (() => {
        const rest = r.facets[fk].slice(top).filter(({ value: v }) => !(g[k] || []).includes(v));
        return rest.length > 0 && <button type="button" className="fopt etc" aria-expanded={!!fopen[k + ":etc"]} onClick={() => setFopen((o) => ({ ...o, [k + ":etc"]: !o[k + ":etc"] }))}>
          <span className="ftx">{fopen[k + ":etc"] ? "기타 접기" : `기타 ${rest.length}곳`}</span><i className={fopen[k + ":etc"] ? "up" : ""} />{!fopen[k + ":etc"] && <span className="n">{rest.reduce((a, x) => a + x.count, 0)}</span>}</button>;
      })()}
    </div>) : null);
  return (
    <>
      <div className="res-head" ref={top}>
        <h2>{q ? <><em>"{q}"</em> 데이터셋</> : "전체 데이터셋"}</h2>
        <span className="cnt">총 <b>{r ? r.total : "…"}</b>건</span>
        <span className="spacer" />
        <select value={sort} onChange={(e) => setSort(e.target.value)}>{SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <Btn size="sm" kind={view === "list" ? "navy" : ""} icon="list" title="카드형" onClick={() => setView("list")} />
        <Btn size="sm" kind={view === "table" ? "navy" : ""} icon="table" title="표형" onClick={() => setView("table")} />
      </div>
      <FilterChips f={f} setF={both} labelOf={{ apply_type: (v) => ACCESS_KO[v] || v }} />   {/* 12/21 적용 필터 — 하나씩 빼기 · 전체 초기화 */}
      {/* 0건 넓혀 찾기(일반어 빼고 다시) 안내는 띄우지 않음 — 있으나 없으나 한 말만 빼므로 (12/9) */}
      <div className="res-layout">
        <aside className="facets" aria-label="필터" ref={side}>
          {/* 12/30: '필터' 제목 · 초기화 대신 적용 버튼 — 고른 조건은 이 버튼을 눌러야 목록에 반영. 전체 초기화는 '적용 필터' 줄에 있음 */}
          <div className="fh fapply"><button type="button" disabled={!pend} onClick={applyF}>필터 적용{pend > 0 && <span className="fcnt">{pend}</span>}</button></div>
          <div className="ftop">{group("category", "데이터 유형")}</div>   {/* 12/16 B안: 데이터 유형(큰 분류)만 연한 바탕 — 아래 조건과 단계 차이. 구체 UI는 DKI */}
          {group("health_theme", "보건 주제")}
          {group("topic", "질병분류(KCD)", undefined, "topic", true)}   {/* 12/16: 이름 '질환' → '질병분류(KCD)', 기본은 접힘 · 데이터 범주 필터는 뺌(상세 화면 · HealthDCAT-KR 항목에는 그대로) */}
          {group("org", "데이터 제공 기관", undefined, "organization", true, 9)}   {/* 12/18: 데이터 유형 · 보건 주제만 펼침, 나머지는 접힘 */}
          <div className="fgroup fold"><button type="button" className="ft fold-h" aria-expanded={!!(fopen.year || g.yf || g.yt)} onClick={() => setFopen((o) => ({ ...o, year: !o.year }))}>
              수집 기간<span className="fold-m">{fopen.year || g.yf || g.yt ? "접기" : "연도 선택"}<i className={fopen.year || g.yf || g.yt ? "up" : ""} /></span></button>
            {(fopen.year || g.yf || g.yt) && <div className="fyears">   {/* 12/16: 직접 입력 → 연도 선택 */}
              {/* 12/23: 시작은 종료 이전, 종료는 시작 이후 연도만 목록에 나옴 — 거꾸로 된 기간은 고를 수 없음 */}
              <select aria-label="수집 기간 시작 연도" className={g.yf ? "on" : ""} value={g.yf} onChange={(e) => setG((x) => ({ ...x, yf: e.target.value }))}>
                <option value="">시작 연도</option>{YEARS.filter((y) => !g.yt || y <= g.yt).map((y) => <option key={y} value={y}>{y}년</option>)}</select>
              <span aria-hidden="true">~</span>
              <select aria-label="수집 기간 종료 연도" className={g.yt ? "on" : ""} value={g.yt} onChange={(e) => setG((x) => ({ ...x, yt: e.target.value }))}>
                <option value="">종료 연도</option>{YEARS.filter((y) => !g.yf || y >= g.yf).map((y) => <option key={y} value={y}>{y}년</option>)}</select></div>}
          </div>
        </aside>
        <div ref={main} className={`res-main${busy && r && !r.error ? " busy" : ""}`} aria-busy={busy}>
          <div className="res-bar" aria-hidden="true" />
          {!r ? <Empty><Spinner /> 검색 중…</Empty> : r.error ? (
            <Empty title="검색 결과를 불러오지 못했습니다">일시적인 문제일 수 있습니다. 잠시 후 다시 시도해 주세요.
              <div className="row center mt"><Btn size="sm" icon="refresh" onClick={() => { setR(null); setRetry((n) => n + 1); }}>다시 시도</Btn></div></Empty>
          ) : items.length ? (<>
            {view === "table" ? <DatasetTable items={items} />
              : <div className="ds-list">{items.map((d) => <DatasetCard key={d.offering_id || d.dataset_id} d={d} />)}</div>}
            <Pager page={page} total={r.total} size={SIZE} onGo={goPage} />
            {r.similar?.length > 0 && <SimilarDatasets title="유사한 데이터셋" items={r.similar} view={view} />}
          </>) : (<>
            <Empty title={q ? `'${q}'와(과) 일치하는 데이터셋이 없습니다` : "조건에 맞는 데이터셋이 없습니다"}>{q ? "검색어를 줄이거나 대화형 AI 검색을 이용해 보세요." : "필터를 해제해 보세요."}
              {q && on("ai_search") && <div className="row center mt"><Btn size="sm" kind="navy" icon="sparkle" onClick={() => go(`/search?tab=ai&q=${encodeURIComponent(q)}`)}>대화형 AI로 검색하기</Btn></div>}</Empty>
            {r.similar?.length > 0 && <SimilarDatasets title="유사한 데이터셋" items={r.similar} view={view} />}
          </>)}
        </div>
      </div>
    </>
  );
}

const CHIP_GROUPS = [["category", "데이터 유형"], ["health_theme", "보건 주제"], ["health_category", "데이터 범주"], ["topic", "질병분류"],
  ["org", "제공 기관"], ["apply_type", "신청 방식"]];
const yearLabel = ({ yf, yt }) => (yf && yt ? (yf === yt ? `${yf}년` : `${yf}~${yt}년`) : yf ? `${yf}년 이후` : `${yt}년 이전`);
const EMPTY_F = { category: [], topic: [], org: [], apply_type: [], yf: "", yt: "", health_category: [], health_theme: [] };
function FilterChips({ f, setF, labelOf = {} }) {
  const chips = [];
  CHIP_GROUPS.forEach(([k, g]) => (f[k] || []).forEach((v) => chips.push({ key: `${k}:${v}`, g, label: (labelOf[k] || ((x) => x))(v),
    off: () => setF((x) => ({ ...x, [k]: (x[k] || []).filter((y) => y !== v) })) })));
  if (f.yf || f.yt) chips.push({ key: "year", g: "수집 기간", label: yearLabel(f), off: () => setF((x) => ({ ...x, yf: "", yt: "" })) });
  if (!chips.length) return null;
  return (
    <div className="fchips" role="group" aria-label="적용 필터">
      <span className="lb">적용 필터</span>
      {chips.map((c) => (
        <span key={c.key} className="fchip"><em>{c.g}</em><b>{c.label}</b>
          <button type="button" aria-label={`${c.g} ${c.label} 해제`} title="해제" onClick={c.off}>
            <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M3 3l6 6M9 3l-6 6" /></svg></button></span>))}
      {chips.length > 1 && <button type="button" className="fchip-reset" onClick={() => setF(EMPTY_F)}>
        <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M13 8a5 5 0 1 1-1.5-3.6M13 2.5V5h-2.5" /></svg>전체 초기화</button>}
    </div>
  );
}

// 결과가 5건 미만일 때 백엔드가 붙여 주는 유사한 데이터셋 (의미검색, 유사도 기준값 이상) — 5건 먼저, 더 보기로 나머지. 본 결과와 따로 (12/8)
function SimilarDatasets({ title, items, view }) {   // 12/22: 카드형 · 테이블형 선택을 따름
  const [all, setAll] = useState(false);
  const shown = all ? items : items.slice(0, 5);
  return (
    <section className="sim-sec"><h3 className="sim-h">{title}<span className="sim-d">검색어와 정확히 일치하지는 않지만, 내용이 비슷한 데이터셋입니다.</span></h3>
      {view === "table" ? <DatasetTable items={shown.map(fromV1)} />
        : <div className="ds-list">{shown.map((x) => { const d = fromV1(x); return <DatasetCard key={d.offering_id || d.dataset_id} d={d} />; })}</div>}
      {!all && items.length > 5 && <div className="row center mt"><Btn onClick={() => setAll(true)}>유사한 데이터 더 보기 ({items.length - 5})</Btn></div>}
    </section>
  );
}

// PubMed 검색식('"Health Screening"[MeSH] OR …')을 그대로 보이지 않고 낱말만 '·'로 (12/10)
const engTerms = (x) => { const t = [...String(x).matchAll(/"([^"]+)"/g)].map((m) => m[1]); return t.length ? [...new Set(t)].join(" · ") : `"${x}"`; };

function SimilarPapers({ title, items, onAuthor }) {
  const [all, setAll] = useState(false);
  const shown = all ? items : items.slice(0, 5);
  return (
    <section className="sim-sec"><h3 className="sim-h">{title}<span className="sim-d">검색어와 정확히 일치하지는 않지만, 내용이 비슷한 논문입니다.</span></h3>
      <div className="plist2">{shown.map((p) => <PaperCard key={p.pmid} p={p} onAuthor={onAuthor} />)}</div>
      {!all && items.length > 5 && <div className="row center mt"><Btn onClick={() => setAll(true)}>유사한 논문 더 보기 ({items.length - 5})</Btn></div>}
    </section>
  );
}

function ElementResults({ q }) {
  const [rows, setRows] = useState(null);
  useEffect(() => { setRows(null); if (q) api(`/api/v2/elements?q=${encodeURIComponent(q)}`).then(setRows); else setRows([]); }, [q]);
  const by = {};
  (rows || []).forEach((r) => (by[r.dataset_id] ??= { ...r, items: [] }).items.push(r));
  return (
    <>
      <div className="res-head"><h2><em>"{q}"</em> 항목</h2><span className="cnt">항목 <b>{rows ? rows.length : "…"}</b>개 · 데이터셋 {Object.keys(by).length}개</span></div>
      <div className="callout mb">항목정의서(테이블·컬럼·코드값)가 등록된 데이터셋에서 항목 이름·설명으로 찾습니다. 항목정의서가 없는 데이터셋은 나오지 않습니다.</div>
      {!rows ? <Empty><Spinner /> 검색 중…</Empty> : !rows.length ? <Empty title="일치하는 항목이 없습니다" /> : Object.values(by).map((d) => (
        <div key={d.dataset_id} className="card">
          <h3><a onClick={() => go(`/dataset/${d.dataset_id}`)}>{d.title}</a><span className="card-sub">{d.org_name} · {d.items.length}개 항목</span></h3>
          <div className="table-wrap"><table>
            <thead><tr><th>테이블</th><th>항목(한글)</th><th>컬럼</th><th>설명</th><th>형식</th><th>코드</th><th>제공</th></tr></thead>
            <tbody>{d.items.slice(0, 30).map((e, i) => (
              <tr key={i}><td>{e.table_name_ko || e.table_name}</td><td><b>{e.column_name_ko}</b></td><td><code>{e.column_name}</code></td>
                <td>{e.description}</td><td className="nowrap">{e.data_type}</td><td>{e.code_set_name || e.system_name || "-"}</td>
                <td>{e.provide_yn === "제공불가" ? <Badge tone="bad">제공불가</Badge> : "제공"}</td></tr>))}
            </tbody></table></div>
          {d.items.length > 30 && <div className="muted mt">외 {d.items.length - 30}개 - 상세 화면에서 전체 보기</div>}
        </div>
      ))}
    </>
  );
}

function ResearchResults({ q }) {
  const [r, setR] = useState(null);
  const [rs, setRs] = useState(null);
  const [rsMore, setRsMore] = useState(6);
  const [page, setPage] = useState(1);                 // 12/10: 번호형 페이지 · 10편씩 (1부터)
  const [who, setWho] = useState(null);
  useEffect(() => { setPage(1); }, [q]);   // 연구자 목록은 뺌 (11/30) — 화면의 주인공은 데이터셋, 논문은 그 근거
  // 12/1: 이 포털 데이터로 연구했다고 판정된 논문만(linked=1)
  useEffect(() => { setR(null); api(`/api/v2/papers?linked=1&q=${encodeURIComponent(q)}&limit=10&offset=${(page - 1) * 10}`).then(setR); }, [q, page]);
  return (
    <>
      {/* 12/21: '최근 논문' → 데이터 활용 논문(판정 기준을 이용자가 알게) · 출처별 건수 */}
      <div className="res-head rs-head"><h2>{q ? <><em>"{q}"</em> 데이터 활용 논문</> : "데이터 활용 논문"}</h2>
        <span className="cnt">총 <b>{r ? r.total.toLocaleString() : "…"}</b>편{r && r.total > 0 && <span className="src-n"><i>PubMed {r.total_pubmed.toLocaleString()}</i><i>KCI {r.total_kci.toLocaleString()}</i></span>}</span>
        <div className="rs-def">이 포털에 등록된 데이터셋을 실제 연구에 활용한 것으로 판정된 논문입니다{q ? "" : " · 최신순"}</div>
        {r?.query_used && r.query_used !== q && <span className="mode">영문 검색어 {engTerms(r.query_used)}</span>}</div>
      <div className="dlayout">
        <div className="card">
          <h3>논문</h3>
          {!r ? <Empty><Spinner /> 검색 중…</Empty> : r.items.length ? <div className="plist2">{r.items.map((p) => <PaperCard key={p.pmid} p={p} onAuthor={setWho} />)}</div>
            : <Empty title="검색 결과가 없습니다">이 포털 데이터로 연구했다고 판정된 논문 중에서 찾습니다. 검색어를 줄이거나 대화형 AI 검색을 이용해 보세요.
                {q && on("ai_search") && <div className="row center mt"><Btn size="sm" kind="navy" icon="sparkle" onClick={() => go(`/search?tab=ai&q=${encodeURIComponent(q)}`)}>대화형 AI로 검색하기</Btn></div>}</Empty>}
          {r?.similar?.length > 0 && <SimilarPapers title="유사한 논문" items={r.similar} onAuthor={setWho} />}
          {r && <Pager page={page} total={r.total} size={10} onGo={(n) => { setPage(n); window.scrollTo({ top: 0, behavior: "smooth" }); }} />}
        </div>
        <div>
          <div className="side-card"><h4>연구정보 범위</h4><div className="muted" style={{ fontSize: 12.5 }}>
            이 포털 데이터셋을 실제 분석에 쓴 것으로 판정된 논문(PubMed · KCI)만 보여 줍니다. 제목을 누르면 원문, 저자 이름을 누르면 그 연구자의 논문을 볼 수 있습니다.</div></div>
        </div>
      </div>
      {who && <ResearcherDrawer id={who} onClose={() => setWho(null)} />}
    </>
  );
}

/** 대화형 AI 검색 — 채팅 모양 (11/26). 위 검색창으로 첫 질문 → 아래 입력창으로 이어서 질문.
 *  대화는 이 화면에만 있고 저장하지 않음 (새로고침·새 검색이면 처음부터). 이어서 묻을 때 직전 3번까지의 문답을 서버에 함께 보냄 */
function AiResults({ q }) {
  const [turns, setTurns] = useState([]);    // [{q, r: 근거 목록, a: 답변, st: streaming|done|error, err, ai}]
  const [input, setInput] = useState("");
  const stops = useRef([]);
  const endRef = useRef(null);
  const busy = turns.some((t) => t.st === "streaming" || t.st === "wait");
  const ask = (text, prev) => {
    const idx = prev.length;
    const upd = (f) => setTurns((ts) => ts.map((t, i) => (i === idx ? f(t) : t)));
    setTurns([...prev, { q: text, r: null, a: "", st: "wait" }]);
    const named = (t) => (t.a || "").replace(/\[\s*D(\d+)\s*\]/gi, (m, n) => { const d = t.r?.datasets?.[Number(n) - 1]; return d ? `${d.title} (${d.org_name})` : m; });
    const history = prev.filter((t) => t.st === "done").slice(-10).map((t) => ({ q: t.q, a: named(t).slice(0, 800), terms: t.r?.terms }));   // 최대 10개 · 답변 앞 800자 (12/1)
    stops.current.push(askStream(text, {
      meta: (m) => upd((t) => ({ ...t, r: m, st: "streaming" })),
      delta: (d) => upd((t) => ({ ...t, a: t.a + d })),
      done: (ai) => upd((t) => ({ ...t, ai, st: "done" })),
      error: (e) => upd((t) => ({ ...t, err: e, st: "error" })),
    }, history));
    setTimeout(() => endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }), 60);
  };
  const K = "ai:" + q;                              // 데이터셋을 보고 뒤로 와도 대화 그대로 (탭을 닫으면 사라짐)
  useEffect(() => {
    stops.current.forEach((f) => f()); stops.current = [];
    setInput("");
    const saved = (q && kept.get(K)) || [];
    const done = saved.filter((t) => t.st === "done" || t.st === "error");
    if (done.length === saved.length && saved.length) setTurns(saved);
    else if (saved.length) ask(saved[saved.length - 1].q, done);   // 답변 도중에 떠났던 질문은 다시 물음
    else { setTurns([]); if (q) ask(q, []); }
    return () => stops.current.forEach((f) => f());
  }, [q]);
  useEffect(() => { if (q && turns.length) kept.set(K, turns); }, [K, q, turns]);
  const send = () => { const t = input.trim(); if (!t || busy) return; setInput(""); ask(t, turns); };
  if (!q) return <Empty title="무엇이든 물어보세요">예: 간암 임상 데이터 알려줘 · 대장암 관련 논문</Empty>;
  return (
    <div className="ai-chat">
      {/* 새 대화 (12/1) — 저장 없이 지금 대화를 비우고 처음부터. 서버 호출 없음 */}
      <div className="ai-chat-head"><button className="btn sm newchat" type="button" disabled={busy}
        onClick={() => { stops.current.forEach((f) => f()); stops.current = []; kept.del(K); go("/search?tab=ai"); }}><Icon n="refresh" />새 대화</button></div>
      {turns.map((t, i) => <AiTurn key={i} t={t} />)}
      <div ref={endRef} />
      <div className="ai-chat-input">
        <input value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => e.key === "Enter" && !e.nativeEvent.isComposing && send()}
          placeholder={busy ? "답변을 쓰는 중입니다…" : "이어서 질문하기 (예: 그중 2020년 이후 자료만 알려줘)"} disabled={busy} />
        <button className="go" type="button" onClick={send} disabled={busy || !input.trim()} aria-label="보내기"><Icon n="send" /></button>
      </div>
    </div>
  );
}

/** AI 답변을 화면용으로 나눔 (11/30): [요약] 한 문장 / '- 데이터셋명 (기관)' + 설명 줄 / 관련 연구.
 *  데이터셋명은 근거 목록과 이름·기관이 맞을 때만 링크. 형식이 안 맞으면 items 가 비고 원문 그대로 보여 줌 */
const cut = (x, n) => { const t = String(x).replace(/\s+/g, " ").trim(); return t.length > n ? t.slice(0, n).replace(/\s\S*$/, "") + "…" : t; };
function parseAnswer(text, datasets, raw = datasets) {
  const summary = [], items = [], pts = [];   // 12/18 pts: 요약 아래 '· 소제목: 내용' 줄
  let mode = "sum", cur = null;
  for (const raw of (text || "").replace(/\r/g, "").split("\n")) {
    const l = raw.trim();
    if (!l) continue;
    if (/^\[?(관련\s*)?(연구|논문)\]?\s*:?/.test(l)) { mode = "rel"; continue; }
    if (mode === "rel") continue;                                  // 관련 논문은 아래 '관련 논문' 목록(링크)으로 보여 줌
    if ((mode === "sum" || mode === "pt") && /^[·ㆍ]\s*/.test(l)) { pts.push(l.replace(/^[·ㆍ]\s*/, "")); mode = "pt"; continue; }
    if (/^[-•]\s+/.test(l)) { cur = { head: l.replace(/^[-•]\s+/, "").replace(/^데이터셋\s*:\s*/, ""), desc: [] }; items.push(cur); mode = "item"; continue; }
    if (mode === "item") cur.desc.push(l.replace(/^<|>$/g, ""));
    else summary.push(l.replace(/^\[(한\s*문장\s*)?요약\]\s*/, ""));
  }
  const used = new Set();
  items.forEach((it) => {
    const num = it.head.match(/^\[?\s*D(\d+)\s*\]?/i);      // '- [D2]' = 근거 목록 2번 (11/30) — 이름은 근거 목록에서 그대로 가져옴
    if (num && raw[Number(num[1]) - 1]) {
      const d = raw[Number(num[1]) - 1];
      it.name = d.title; it.org = d.org_name;
      // 번호 뒤에 같은 줄로 쓴 설명도 살림 — 이름 · '제공기관:' 같은 칸은 버림
      const rest = it.head.slice(num[0].length).split("|").map((x) => x.trim())
        .filter((x) => x && x !== d.title && !/^(데이터셋|제공기관|수집기간|대상자|키워드)\s*:/.test(x));
      if (!it.desc.length && rest.length) it.desc = [rest.join(" · ")];
      if (used.has(d.dataset_id)) { it.dup = true; return; }       // 같은 번호를 두 번 쓴 경우 뒤의 것은 버림 (12/1)
      it.ds = d; used.add(d.dataset_id);
      if (!it.desc.length && d.description) it.desc = [cut(d.description, 180)]; // AI가 번호만 쓰고 설명을 빼먹으면 데이터셋 개요 앞부분으로 (12/1)
      return;
    }
    let name = it.head.replace(/[<>]|\*\*/g, ""), org = "";
    const pipe = name.split("|").map((x) => x.trim());
    if (pipe.length > 1) { name = pipe[0]; org = (pipe.find((x) => /^제공기관\s*:/.test(x)) || "").replace(/^제공기관\s*:\s*/, ""); }
    const m = name.match(/^(.*?)\s*\(([^)]*)\)\s*$/);
    if (m) { name = m[1]; org = org || m[2].split(",")[0].trim(); }
    const pick = (nm, og) => {
      const ok = (d) => !used.has(d.dataset_id) && d.title === nm;
      if (og) return datasets.find((d) => ok(d) && ((d.org_name || "").includes(og) || og.includes(d.org_name || "@")));   // 기관이 적혀 있으면 기관까지 맞아야 링크
      return datasets.find(ok);
    };
    it.name = name.trim(); it.org = org;
    it.ds = pick(it.name, org);
    if (!it.ds && org && datasets.some((d) => d.title === org)) { [it.name, it.org] = [org, it.name]; it.ds = pick(it.name, it.org); }   // '기관 (데이터셋명)'으로 뒤집어 쓴 경우
    if (!it.ds && it.org) {                             // AI가 이름을 살짝 바꿔 쓴 경우('암등록' → '암등록 데이터') — 기관이 같고 이름이 거의 같으면 같은 데이터로 봄
      const norm = (x) => (x || "").replace(/\s|데이터셋|데이터|DB|\(|\)/g, "").toLowerCase();
      const sameOrg = (d) => !used.has(d.dataset_id) && d.org_name && ((d.org_name).includes(it.org) || it.org.includes(d.org_name));
      const n = norm(it.name);
      const cand = datasets.filter((d) => sameOrg(d) && n && (norm(d.title).includes(n) || n.includes(norm(d.title))));
      if (cand.length === 1) { it.ds = cand[0]; it.name = cand[0].title; }
    }
    if (!it.ds) {                                       // 이름이 같은 데이터셋이 여럿이면 AI가 기관명만 쓰는 경우가 있음 → 기관명으로 찾음
      const d = datasets.find((x) => !used.has(x.dataset_id) && x.org_name && x.org_name === it.name);
      if (d) { it.ds = d; it.name = d.title; it.org = d.org_name; }
    }
    if (it.ds) used.add(it.ds.dataset_id);
  });
  const sum = summary.filter(Boolean).join(" ").replace(/\[?\bD(\d+)\b\]?/g, (m, n) => (raw[Number(n) - 1] ? `'${raw[Number(n) - 1].title}'` : m));
  return { summary: sum, pts, items: items.filter((it) => !it.dup).slice(0, 5), used };   // 최대 5개 (12/1)
}

/** 12/29 의정원 요청: 답변이 써지는 동안 아래 데이터셋이 밀려 내려가지 않게 — 자리를 처음부터 같은 높이로 두고, 넘치는 글은 '더보기'로 펼침 */
function Fold({ className = "", children, ready = true }) {
  const box = useRef(null);
  const [open, setOpen] = useState(false);
  const [over, setOver] = useState(false);
  useLayoutEffect(() => {
    const el = box.current;
    const check = () => { if (el && !open) setOver(el.scrollHeight > el.clientHeight + 2); };
    check();
    window.addEventListener("resize", check);
    return () => window.removeEventListener("resize", check);
  }, [children, open]);
  return (
    <div className={`ai-fold ${className}${open ? " open" : ""}${over && !open ? " over" : ""}`}>
      <div className="ai-fold-in" ref={box}>{children}</div>
      <div className="ai-fold-b">{ready && over && <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}>{open ? "접기" : "더보기"}
        <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 6L8 10.5 12.5 6" /></svg></button>}</div>
    </div>
  );
}

function AiTurn({ t }) {
  const [who, setWho] = useState(null);       // 12/21 주요 연구자 · 저자 → 연구자 팝업
  const [dsPop, setDsPop] = useState(null);   // 12/21 관련 연구 n편 → 데이터셋 기준 논문 팝업
  const r = t.r;
  const papers = r ? [...r.linked_papers, ...r.papers].filter((p, i, a) => a.findIndex((x) => x.pmid === p.pmid) === i) : [];   // 같은 논문 한 번만
  const datasets = r ? r.datasets.filter((d, i, a) => a.findIndex((x) => x.dataset_id === d.dataset_id) === i) : [];        // 같은 데이터셋 한 번만
  const openPaper = (id) => openPaperUrl(id);   // 12/1: 논문 상세 화면 대신 원문(PubMed · KCI) 새 창
  const ans = parseAnswer(t.a, datasets, r ? r.datasets : []);
  const matched = ans.items.some((it) => it.ds);             // 근거 목록과 하나도 안 맞으면(형식이 어긋난 답) 원문 그대로
  const structured = matched || (!ans.items.length && !!ans.summary);
  // 12/18: 데이터셋 카드는 근거가 정해지는 즉시(AI 답보다 먼저) 서버 순서로 그림 — AI 설명은 같은 카드에 이어 붙음
  const descOf = {};
  ans.items.forEach((it) => { if (it.ds && it.desc.length) descOf[it.ds.dataset_id] = it.desc.join(" "); });
  const cards = datasets.slice(0, 5);
  const end = t.st === "done" || t.st === "error";
  // 12/29: 데이터셋이 있으면 답변 칸 높이를 고정(Fold). 없으면 아래로 밀릴 것이 없으므로 그대로 다 보여 줌
  const wrap = (cls, body) => (cards.length ? <Fold className={cls}>{body}</Fold> : <div className={cls}>{body}</div>);
  const caret = t.st === "streaming" && <span className="type-caret" />;
  return (
    <>
      <div className="ai-q"><div className="bubble">{t.q}</div></div>
      <div className="ai-a">
        <div className="who"><Icon n="sparkle" />AI 검색 도우미</div>
        <div className="bubble">
          {!r ? (t.st === "error"      // 근거를 고르기 전에 실패하면(서버 오류 등) 계속 '고르는 중'으로 남지 않게 (12/8)
              ? <div className="muted">{t.err || "지금은 답변을 준비하지 못했습니다. 잠시 후 다시 질문해 주세요."}</div>
              : <div className="ai-wait"><div className="ai-stage"><Spinner ai /> 질문에 맞는 근거 데이터셋을 고르는 중…</div>
                  {[0, 1, 2].map((i) => <div key={i} className="ai-skel" style={{ animationDelay: `${i * 120}ms` }}><span className="sk w40" /><span className="sk w25" /><span className="sk w90" /><span className="sk w70" /></div>)}</div>)
            : <>
              {t.a ? (structured
                  ? (ans.summary && wrap("ai-sum", <><div>{ans.summary}</div>
                      {ans.pts.length > 0 && <ul className="ai-pts">{ans.pts.map((x, i) => { const m = x.match(/^([^:：]{1,14})[:：]\s*(.*)$/);
                        return <li key={i} className="ai-fade">{m ? <><b>{m[1]}</b>{m[2]}</> : x}</li>; })}</ul>}{!ans.items.length && caret}</>))
                  : wrap("body", <><Linkified text={(t.a || "").replace(/\[\s*D(\d+)\s*\]/gi, (m, n) => r?.datasets?.[Number(n) - 1]?.title || m)} datasets={datasets} papers={papers} onPaper={openPaper} />{caret}</>))
                : t.st === "error" ? <div className="muted">{cards.length ? "지금은 AI 답변을 만들 수 없어, 질문과 관련된 데이터셋을 먼저 보여 드립니다." : "지금은 AI 답변을 만들 수 없습니다. 잠시 후 다시 질문해 주세요."}</div>
                : wrap("ai-sum ai-sum-skel", <><div className="ai-stage"><Spinner ai /> 근거 {cards.length}건을 읽고 답변을 정리하는 중…</div><span className="sk w90" /><span className="sk w70" /><span className="sk w50" /></>)}
              {cards.map((d, i) => (
                <div key={d.dataset_id} className="ai-item ai-in" style={{ animationDelay: `${120 + i * 90}ms` }}>
                  <div className="t">{(d.categories?.length ? d.categories : [d.category]).filter(Boolean).map((c) => <Badge key={c} tone={`cat-${c}`}>{c}</Badge>)}
                    <a onClick={() => go(`/dataset/${d.dataset_id}`)}>{d.title}</a></div>
                  <div className="m">{[d.org_name, d.temporal_start && `${d.temporal_start}~${d.temporal_end || ""}`,
                    d.persons && `대상자 ${Number(d.persons).toLocaleString()}명`].filter(Boolean).join(" · ")}</div>
                  {/* 12/29: 설명 자리(3줄)를 먼저 잡아 두고 채움. AI 설명이 없는 데이터셋은 답변이 끝나면 데이터셋 개요로 */}
                  {(() => { const x = descOf[d.dataset_id] || (end && d.description ? cut(d.description, 180) : "");
                    return x || !end ? <Fold className="d" ready={end}>{x ? <span className="ai-fade">{x}</span> : <><span className="sk w90" /><span className="sk w90" /><span className="sk w70" /></>}</Fold> : null; })()}
                  {d.papers?.length > 0 && <div className="ai-rp ai-fade" style={{ animationDelay: `${300 + i * 90}ms` }}>   {/* 12/21 관련 연구: 주요 연구자 · 편수(전체 보기) 한 줄 + 논문 3편 */}
                    <div className="ai-rp-h">
                      {/* 12/22: 논문 n편 전체 보기를 앞(왼쪽)에, 주요 연구자는 뒤(오른쪽)에 */}
                      <button type="button" className="ai-rp-all" onClick={() => setDsPop(d)}><span>논문 <b>{Number(d.paper_total).toLocaleString()}</b>편 전체 보기</span>
                        <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M6 3.5L10.5 8 6 12.5" /></svg></button>
                      {d.researchers?.length > 0 && <div className="who-row"><span className="lb" title="관련 연구 전체에서 논문이 많은 연구자">주요 연구자</span>
                        {d.researchers.map((x) => <button type="button" key={x.researcher_id} className="who" title={`${x.org ? x.org + " · " : ""}이 연구자의 논문 보기`}
                          onClick={() => setWho(x.researcher_id)}>{x.name}<em>{x.n}편</em></button>)}</div>}</div>
                    <ul>{d.papers.map((p) => <li key={p.pmid}>
                      <a className="rt" onClick={() => openPaper(p.pmid)}>{p.title}</a>
                      {p.title_en && p.title_en !== p.title && <div className="rt2">{p.title_en}</div>}   {/* 12/21 영문 제목 */}
                      {p.ai_summary && <div className="rs"><span className="ai-tag">AI 요약</span>{p.ai_summary}</div>}
                      <div className="rm"><AuthorLine p={p} onAuthor={setWho} />{(p.authors || []).length > 0 && <i>·</i>}{[p.journal, p.pub_year].filter(Boolean).join(" · ")}
                        <span className="src">{isKci(p) ? "KCI" : "PubMed"}</span></div></li>)}</ul>
                  </div>}
                </div>))}
              {structured && ans.items.length > 0 && caret}
            </>}
          {t.st === "error" && t.a && <div className="muted small">답변이 중간에 끊겼습니다. 잠시 후 다시 질문해 주세요.</div>}
          {t.st === "done" && <div className="foot ai-fade">시스템이 먼저 고른 데이터셋·논문만 근거로 답합니다. AI는 실수할 수 있으니 상세 화면에서 확인해 주시기 바랍니다.</div>}
          {dsPop && <DatasetPapersPop d={dsPop} onClose={() => setDsPop(null)} onWho={setWho} />}
          {who && <ResearcherDrawer id={who} onClose={() => setWho(null)} />}
        </div>
      </div>
    </>
  );
}

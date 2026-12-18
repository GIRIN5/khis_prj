// 검색 결과 - 데이터셋 · 항목 · 연구정보(논문·연구자) · 대화형 AI
import { useEffect, useMemo, useRef, useState } from "react";
import { api, askStream, errText } from "../api";
import { go } from "../router";

const kept = { get: (k) => { try { return JSON.parse(sessionStorage.getItem(k)); } catch { return null; } },
  set: (k, v) => { try { sessionStorage.setItem(k, JSON.stringify(v)); } catch { /* 저장 불가 환경 무시 */ } },
  del: (k) => { try { sessionStorage.removeItem(k); } catch { /* 무시 */ } } };
import { Badge, Btn, Empty, Icon, Pager, Spinner } from "../components/ui";
import { DatasetCard, DatasetTable, fromV1, Linkified, PaperCard, ResearcherCard, ResearcherDrawer, openPaperUrl } from "../components/Catalog";
import { SearchBox } from "./Home";
import { on, TAB_FEATURE } from "../features";
import { SoonPage } from "../components/Soon";

const SORTS = [["relevance", "정확도순"], ["views", "조회수순"], ["latest", "최신순"]];
const ACCESS_KO = { 포털신청: "이 포털에서 신청", 링크연결: "제공기관에서 신청" };

const YEARS = Array.from({ length: new Date().getFullYear() - 1979 }, (_, i) => String(new Date().getFullYear() - i));   // 12/16 수집 기간 선택 (자료 범위 1986~)

export default function Search({ route }) {
  const tab = route.query.tab === "paper" ? "research" : route.query.tab || "dataset";
  const [q, setQ] = useState(route.query.q || "");
  const [t, setT] = useState(tab);
  useEffect(() => { setQ(route.query.q || ""); setT(tab); }, [route.query.q, tab]);
  if (!on(TAB_FEATURE[tab])) return <SoonPage title={{ ai: "대화형 AI 검색", element: "항목 검색", research: "연구정보", cohort: "코호트" }[tab]} />;
  return (
    <>
      <div className="sbar"><div className="sbar-in" style={{ display: "block" }}><SearchBox tab={t} setTab={(k) => { setT(k); if (k !== "cohort") go(`/search?tab=${k}&q=${encodeURIComponent(q)}`); else go("/cohort"); }} q={q} setQ={setQ} big={false} /></div></div>
      <div className="content">
        <div className="crumbs"><a onClick={() => go("/home")}>홈</a> › 검색 결과</div>
        {tab === "dataset" && <DatasetResults key={`${route.query.category}|${route.query.topic}|${route.query.org}|${route.query.sort}`} q={route.query.q || ""} query={route.query} />}
        {tab === "element" && <ElementResults q={route.query.q || ""} />}
        {tab === "research" && <ResearchResults q={route.query.q || ""} />}
        {tab === "ai" && <AiResults q={route.query.q || ""} />}
      </div>
    </>
  );
}

function DatasetResults({ q, query }) {
  // 검색 API v1 (API-01 검색 · API-03 주제 바로가기) — 정렬·필터·페이지는 API가 계산, 화면은 받은 대로 보여 줌 (11/24)
  const init = (k) => (query[k] ? [query[k]] : []);
  const K = "ds:" + location.hash;                  // 상세에 갔다가 뒤로 오면 필터 · 정렬 · 불러온 목록 그대로
  const saved = useMemo(() => kept.get(K), [K]);
  const [f, setF] = useState(saved?.f || { category: init("category"), topic: init("topic"), org: init("org"), apply_type: [], yf: "", yt: "",
    health_category: init("health_category"), health_theme: init("health_theme") });     // 12/15: 데이터 범주 · 보건 주제 필터
  const [sort, setSort] = useState(saved?.sort || ({ recent: "latest", name: "relevance", papers: "relevance" }[query.sort] || query.sort || "relevance"));
  const [view, setView] = useState(saved?.view || "list");
  const [r, setR] = useState(null);
  const [items, setItems] = useState([]);
  const [page, setPage] = useState(1);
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
  useEffect(() => {
    if (first.current && saved?.params === params && saved.r && !saved.r.error) {
      first.current = false; setR(saved.r); setItems(saved.items); setPage(saved.page); return;
    }
    first.current = false;
    setR(null); setItems([]); setPage(1);
    api(`/api/web/datasets/search?${params}&page=1`, { quiet: true }).then((x) => { setR(x); setItems(x.items.map(fromV1)); })
      .catch(() => setR({ total: 0, items: [], facets: {}, error: true }));   // 요청 실패 = 오류 화면(E-04). 정상 응답 0건과 구분 (12/1)
  }, [params, retry]);
  const top = useRef(null);
  const goPage = (n) => {           // 쪽 번호 → 그 쪽만 다시 받아 바꿈. 목록 맨 위로
    api(`/api/web/datasets/search?${params}&page=${n}`, { quiet: true }).then((x) => { setR(x); setItems(x.items.map(fromV1)); setPage(n);
      top.current?.scrollIntoView({ block: "start", behavior: "smooth" }); })
      .catch(() => setR({ total: 0, items: [], facets: {}, error: true }));
  };
  useEffect(() => { if (r && !r.error) kept.set(K, { f, sort, view, params, r, items, page }); }, [K, f, sort, view, params, r, items, page]);
  const tog = (k, v) => setF((x) => { const a = x[k] || []; return { ...x, [k]: a.includes(v) ? a.filter((y) => y !== v) : [...a, v] }; });
  // 값이 하나뿐이고 그게 전체 건수와 같으면(예: '제공기관에서 신청 355') 고를 의미가 없으므로 숨김 (11/30)
  const useless = (fk, k) => { const a = r?.facets?.[fk] || []; return a.length === 1 && a[0].count === r.total && !(f[k] || []).length; };
  const [fopen, setFopen] = useState({});   // 12/16: 접어 두는 묶음의 펼침 상태 (12/18: 질병분류 · 기관 · 신청 방식 · 수집 기간)
  const group = (k, title, label = (v) => v, fk = k, fold = false) => (r?.facets?.[fk]?.length && !useless(fk, k) ? (
    <div className={`fgroup${fold ? " fold" : ""}`}>
      {fold ? <button type="button" className="ft fold-h" aria-expanded={!!fopen[k]} onClick={() => setFopen((o) => ({ ...o, [k]: !o[k] }))}>
          {title}<span className="fold-m">{fopen[k] ? "접기" : `${r.facets[fk].length}개 보기`}<i className={fopen[k] ? "up" : ""} /></span></button>
        : <div className="ft">{title}</div>}
      {r.facets[fk].filter(({ value: v }) => !fold || fopen[k] || (f[k] || []).includes(v)).map(({ value: v, count: n, code }) => (
        <label key={v} className={n === 0 && !(f[k] || []).includes(v) ? "fopt zero" : "fopt"}>   {/* 12/15: 0건은 숨기지 않고 흐리게 + 선택 막음 (이미 고른 값은 해제 가능) */}
          <input type="checkbox" checked={(f[k] || []).includes(v)} disabled={n === 0 && !(f[k] || []).includes(v)} onChange={() => tog(k, v)} /><span className="ftx" title={label(v)}>{label(v)}</span>{code && <small className="fcode">{code}</small>}<span className="n">{n}</span></label>
      ))}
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
      {/* 0건 넓혀 찾기(일반어 빼고 다시) 안내는 띄우지 않음 — 있으나 없으나 한 말만 빼므로 (12/9) */}
      <div className="res-layout">
        <aside className="facets">
          <div className="fh">필터<a onClick={() => setF({ category: [], topic: [], org: [], apply_type: [], yf: "", yt: "", health_category: [], health_theme: [] })}>초기화</a></div>
          <div className="ftop">{group("category", "데이터 유형")}</div>   {/* 12/16 B안: 데이터 유형(큰 분류)만 연한 바탕 — 아래 조건과 단계 차이. 구체 UI는 DKI */}
          {group("health_theme", "보건 주제")}
          {group("topic", "질병분류(KCD)", undefined, "topic", true)}   {/* 12/16: 이름 '질환' → '질병분류(KCD)', 기본은 접힘 · 데이터 범주 필터는 뺌(상세 화면 · HealthDCAT-KR 항목에는 그대로) */}
          {group("org", "데이터 제공 기관", undefined, "organization", true)}   {/* 12/18: 데이터 유형 · 보건 주제만 펼침, 나머지는 접힘 */}
          {group("apply_type", "신청 방식", (v) => ACCESS_KO[v] || v, "apply_type", true)}
          <div className="fgroup fold"><button type="button" className="ft fold-h" aria-expanded={!!(fopen.year || f.yf || f.yt)} onClick={() => setFopen((o) => ({ ...o, year: !o.year }))}>
              수집 기간<span className="fold-m">{fopen.year || f.yf || f.yt ? "접기" : "연도 선택"}<i className={fopen.year || f.yf || f.yt ? "up" : ""} /></span></button>
            {(fopen.year || f.yf || f.yt) && <div className="fyears">   {/* 12/16: 직접 입력 → 연도 선택 */}
              <select value={f.yf} onChange={(e) => setF({ ...f, yf: e.target.value })}><option value="">시작</option>{YEARS.map((y) => <option key={y} value={y}>{y}</option>)}</select>~
              <select value={f.yt} onChange={(e) => setF({ ...f, yt: e.target.value })}><option value="">종료</option>{YEARS.map((y) => <option key={y} value={y}>{y}</option>)}</select></div>}
          </div>
        </aside>
        <div>
          {!r ? <Empty><Spinner /> 검색 중…</Empty> : r.error ? (
            <Empty title="검색 결과를 불러오지 못했습니다">일시적인 문제일 수 있습니다. 잠시 후 다시 시도해 주세요.
              <div className="row center mt"><Btn size="sm" icon="refresh" onClick={() => setRetry((n) => n + 1)}>다시 시도</Btn></div></Empty>
          ) : items.length ? (<>
            {view === "table" ? <DatasetTable items={items} />
              : <div className="ds-list">{items.map((d) => <DatasetCard key={d.offering_id || d.dataset_id} d={d} />)}</div>}
            <Pager page={page} total={r.total} size={SIZE} onGo={goPage} />
            {r.similar?.length > 0 && <SimilarDatasets title="유사한 데이터셋" items={r.similar} />}
          </>) : (<>
            <Empty title={q ? `'${q}'와(과) 일치하는 데이터셋이 없습니다` : "조건에 맞는 데이터셋이 없습니다"}>{q ? "검색어를 줄이거나 대화형 AI 검색을 이용해 보세요." : "필터를 해제해 보세요."}
              {q && on("ai_search") && <div className="row center mt"><Btn size="sm" kind="navy" icon="sparkle" onClick={() => go(`/search?tab=ai&q=${encodeURIComponent(q)}`)}>대화형 AI로 검색하기</Btn></div>}</Empty>
            {r.similar?.length > 0 && <SimilarDatasets title="유사한 데이터셋" items={r.similar} />}
          </>)}
        </div>
      </div>
    </>
  );
}

// 결과가 5건 미만일 때 백엔드가 붙여 주는 유사한 데이터셋 (의미검색, 유사도 기준값 이상) — 5건 먼저, 더 보기로 나머지. 본 결과와 따로 (12/8)
function SimilarDatasets({ title, items }) {
  const [all, setAll] = useState(false);
  const shown = all ? items : items.slice(0, 5);
  return (
    <section className="sim-sec"><h3 className="sim-h">{title}<span className="sim-d">검색어와 정확히 일치하지는 않지만, 내용이 비슷한 데이터셋입니다.</span></h3>
      <div className="ds-list">{shown.map((x) => { const d = fromV1(x); return <DatasetCard key={d.offering_id || d.dataset_id} d={d} />; })}</div>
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
      <div className="res-head"><h2>{q ? <><em>"{q}"</em> 연구정보</> : "최근 논문"}</h2>
        <span className="cnt">논문 <b>{r ? r.total.toLocaleString() : "…"}</b>편{r && r.total_kci > 0 && <span className="muted"> (PubMed {r.total_pubmed.toLocaleString()} · KCI {r.total_kci.toLocaleString()})</span>}<span className="muted"> · 이 포털 데이터로 연구했다고 판정된 논문</span></span>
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
  const summary = [], items = [];
  let mode = "sum", cur = null;
  for (const raw of (text || "").replace(/\r/g, "").split("\n")) {
    const l = raw.trim();
    if (!l) continue;
    if (/^\[?(관련\s*)?(연구|논문)\]?\s*:?/.test(l)) { mode = "rel"; continue; }
    if (mode === "rel") continue;                                  // 관련 논문은 아래 '관련 논문' 목록(링크)으로 보여 줌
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
  return { summary: sum, items: items.filter((it) => !it.dup).slice(0, 5), used };   // 최대 5개 (12/1)
}

function AiTurn({ t }) {
  const r = t.r;
  const papers = r ? [...r.linked_papers, ...r.papers].filter((p, i, a) => a.findIndex((x) => x.pmid === p.pmid) === i) : [];   // 같은 논문 한 번만
  const datasets = r ? r.datasets.filter((d, i, a) => a.findIndex((x) => x.dataset_id === d.dataset_id) === i) : [];        // 같은 데이터셋 한 번만
  const openPaper = (id) => openPaperUrl(id);   // 12/1: 논문 상세 화면 대신 원문(PubMed · KCI) 새 창
  const ans = parseAnswer(t.a, datasets, r ? r.datasets : []);
  const matched = ans.items.some((it) => it.ds);             // 근거 목록과 하나도 안 맞으면(형식이 어긋난 답) 원문 그대로
  // 맞는 데이터셋이 없어 AI가 [요약]만 쓴 답(논문만 찾은 경우)도 요약으로 보여 줌 — 원문으로 두면 '[요약]' 표시와 '관련 연구:' 줄이 그대로 나와 아래 '관련 논문'과 겹침 (12/8)
  const structured = matched || (!ans.items.length && !!ans.summary);
  const rest = matched ? datasets.filter((d) => !ans.used.has(d.dataset_id)) : datasets;
  const caret = t.st === "streaming" && <span className="type-caret" />;
  return (
    <>
      <div className="ai-q"><div className="bubble">{t.q}</div></div>
      <div className="ai-a">
        <div className="who"><Icon n="sparkle" />AI 검색 도우미</div>
        <div className="bubble">
          {!r ? (t.st === "error"      // 근거를 고르기 전에 실패하면(서버 오류 등) 계속 '고르는 중'으로 남지 않게 (12/8)
              ? <div className="muted">검색을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요. ({(t.err || "").slice(0, 120)})</div>
              : <div className="muted"><Spinner ai /> 근거 데이터셋을 고르는 중…</div>)
            : t.a ? (structured ? <>
                {ans.summary && <div className="ai-sum">{ans.summary}</div>}
                {ans.items.map((it, i) => (
                  <div key={i} className="ai-item">
                    <div className="t">{it.ds && (it.ds.categories?.length ? it.ds.categories : [it.ds.category]).filter(Boolean).map((c) => <Badge key={c} tone={`cat-${c}`}>{c}</Badge>)}
                      {it.ds ? <a onClick={() => go(`/dataset/${it.ds.dataset_id}`)}>{it.name}</a> : <b>{it.name}</b>}</div>
                    <div className="m">{[it.ds?.org_name || it.org, it.ds?.temporal_start && `${it.ds.temporal_start}~${it.ds.temporal_end || ""}`,
                      it.ds?.persons && `대상자 ${Number(it.ds.persons).toLocaleString()}명`].filter(Boolean).join(" · ")}</div>
                    {it.desc.length > 0 && <div className="d">{it.desc.join(" ")}</div>}
                  </div>))}
                {caret}
              </> : <div className="body"><Linkified text={(t.a || "").replace(/\[\s*D(\d+)\s*\]/gi, (m, n) => r?.datasets?.[Number(n) - 1]?.title || m)} datasets={datasets} papers={papers} onPaper={openPaper} />{caret}</div>)
            : t.st === "error" ? <div className="muted">AI 연결 실패 - 아래 근거 목록만 보여 드립니다. ({(t.err || "").slice(0, 120)})</div>
            : <div className="muted"><Spinner ai /> 답변을 쓰는 중…</div>}
          {t.st === "error" && t.a && <div className="muted small">{t.err}</div>}
          {r && rest.length > 0 && !matched && t.st !== "streaming" && <div className="ai-refs"><div className="rh">{`찾은 데이터셋 ${rest.length}건`}</div>
            <div className="ref-grid">{rest.map((d) => (
              <a key={d.dataset_id} className="ref-card" onClick={() => go(`/dataset/${d.dataset_id}`)}>
                <b>{d.title}</b><span>{d.org_name}{d.temporal_start ? ` · ${d.temporal_start}~${d.temporal_end || ""}` : ""}</span></a>))}</div></div>}
          {r && papers.length > 0 && <div className="ai-refs"><div className="rh">관련 논문</div>
            <ul className="ref-papers">{papers.slice(0, 5).map((p) => <li key={p.pmid + (p.dataset_title || "")}><a onClick={() => openPaper(p.pmid)}>{p.title}</a><span className="muted small"> · {p.journal} {p.pub_year}</span></li>)}</ul>
            <a className="small" onClick={() => go(`/search?tab=research&q=${encodeURIComponent(r.terms)}`)}>연구정보에서 더 찾기 →</a></div>}
          {t.st === "done" && <div className="foot">시스템이 먼저 고른 데이터셋·논문만 근거로 답합니다. AI가 쓴 설명은 틀릴 수 있으니 상세 화면에서 확인해 주세요.</div>}
        </div>
      </div>
    </>
  );
}

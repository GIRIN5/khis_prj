// 검색 결과 - 데이터셋 · 항목 · 연구정보(논문·연구자) · 대화형 AI
import { useEffect, useMemo, useRef, useState } from "react";
import { api, askStream, errText } from "../api";
import { go } from "../router";
import { Badge, Btn, Empty, Icon, Spinner } from "../components/ui";
import { DatasetCard, fromV1, Linkified, PaperCard, ResearcherCard, ResearcherDrawer, CHANNEL_KO } from "../components/Catalog";
import { SearchBox } from "./Home";
import { on, TAB_FEATURE } from "../features";
import { SoonPage } from "../components/Soon";

const SORTS = [["relevance", "관련도순"], ["recent", "최신 업데이트순"], ["views", "조회수순"], ["papers", "활용 논문순"], ["name", "이름순"]];
const ACCESS_KO = { 포털신청: "이 포털에서 신청", 링크연결: "제공기관에서 신청" };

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
  const [f, setF] = useState({ category: init("category"), topic: init("topic"), org: init("org"), apply_type: [], channel: [], yf: "", yt: "" });
  const [sort, setSort] = useState(query.sort || "relevance");
  const [view, setView] = useState("list");
  const [r, setR] = useState(null);
  const [items, setItems] = useState([]);
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState(false);
  const params = useMemo(() => {
    const p = new URLSearchParams({ q, sort, size: 20 });
    ["category", "topic", "org", "apply_type", "channel"].forEach((k) => f[k].length && p.set(k, f[k].join(",")));
    if (f.yf.length === 4) p.set("year_from", f.yf);
    if (f.yt.length === 4) p.set("year_to", f.yt);
    return p.toString();
  }, [q, sort, f]);
  useEffect(() => {
    setR(null); setItems([]); setPage(1);
    api(`/api/v1/datasets/search?${params}&page=1`).then((x) => { setR(x); setItems(x.items.map(fromV1)); }).catch(() => setR({ total: 0, items: [], facets: {} }));
  }, [params]);
  const more = () => {
    setBusy(true);
    api(`/api/v1/datasets/search?${params}&page=${page + 1}`).then((x) => { setItems([...items, ...x.items.map(fromV1)]); setPage(page + 1); }).finally(() => setBusy(false));
  };
  const tog = (k, v) => setF((x) => ({ ...x, [k]: x[k].includes(v) ? x[k].filter((y) => y !== v) : [...x[k], v] }));
  const group = (k, title, label = (v) => v, fk = k) => (r?.facets?.[fk]?.length ? (
    <div className="fgroup"><div className="ft">{title}</div>
      {r.facets[fk].map(({ value: v, count: n }) => (
        <label key={v} className="fopt" style={n === 0 && !f[k].includes(v) ? { opacity: 0.45 } : undefined}><input type="checkbox" checked={f[k].includes(v)} onChange={() => tog(k, v)} />{label(v)}<span className="n">{n}</span></label>
      ))}
    </div>) : null);
  return (
    <>
      <div className="res-head">
        <h2>{q ? <><em>"{q}"</em> 데이터셋</> : "전체 데이터셋"}</h2>
        <span className="cnt">총 <b>{r ? r.total : "…"}</b>건</span>
        <span className="spacer" />
        <select value={sort} onChange={(e) => setSort(e.target.value)}>{SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <Btn size="sm" kind={view === "list" ? "navy" : ""} icon="list" onClick={() => setView("list")} />
        <Btn size="sm" kind={view === "grid" ? "navy" : ""} icon="grid" onClick={() => setView("grid")} />
      </div>
      {r?.relaxed && <div className="relax-note">{r.relaxed.message}</div>}
      <div className="res-layout">
        <aside className="facets">
          <div className="fh">필터<a onClick={() => setF({ category: [], topic: [], org: [], apply_type: [], channel: [], yf: "", yt: "" })}>초기화</a></div>
          {group("category", "구분 (상위 분류)")}
          {group("apply_type", "신청 방식", (v) => ACCESS_KO[v] || v)}
          {group("channel", "제공 창구", (v) => CHANNEL_KO[v] || v)}
          {group("topic", "주제")}
          {group("org", "데이터 제공 기관", undefined, "organization")}
          <div className="fgroup"><div className="ft">수집 기간</div>
            <div className="fyears"><input placeholder="시작" value={f.yf} onChange={(e) => setF({ ...f, yf: e.target.value.replace(/\D/g, "").slice(0, 4) })} />~
              <input placeholder="종료" value={f.yt} onChange={(e) => setF({ ...f, yt: e.target.value.replace(/\D/g, "").slice(0, 4) })} /></div>
          </div>
        </aside>
        <div>
          {!r ? <Empty><Spinner /> 검색 중…</Empty> : items.length ? (<>
            <div className={`ds-list ${view === "grid" ? "grid" : ""}`}>{items.map((d) => <DatasetCard key={d.offering_id || d.dataset_id} d={d} />)}</div>
            {r.total > items.length && <div className="row center mt"><Btn disabled={busy} onClick={more}>{busy ? "불러오는 중…" : `더 보기 (${items.length} / ${r.total})`}</Btn></div>}
          </>) : <Empty title="조건에 맞는 데이터셋이 없습니다">검색어를 줄이거나 필터를 해제해 보세요. 항목(컬럼) 이름이라면 '항목 검색' 탭을, 논문·연구자라면 '연구정보' 탭을 써 보세요.</Empty>}
        </div>
      </div>
    </>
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
  const [page, setPage] = useState(0);
  const [who, setWho] = useState(null);
  useEffect(() => { setPage(0); setRsMore(6); setRs(null); if (q) api(`/api/v2/researchers?q=${encodeURIComponent(q)}&limit=30`, { quiet: true }).then(setRs).catch(() => setRs({ items: [], total: 0 })); }, [q]);
  useEffect(() => { setR(null); api(`/api/v2/papers?q=${encodeURIComponent(q)}&limit=20&offset=${page * 20}`).then(setR); }, [q, page]);
  return (
    <>
      <div className="res-head"><h2>{q ? <><em>"{q}"</em> 연구정보</> : "최근 논문"}</h2>
        <span className="cnt">논문 <b>{r ? r.total.toLocaleString() : "…"}</b>편{r && r.total_kci > 0 && <span className="muted"> (PubMed {r.total_pubmed.toLocaleString()} · KCI {r.total_kci.toLocaleString()})</span>}{rs && rs.total > 0 && <> · 연구자 <b>{rs.total.toLocaleString()}</b>명</>}</span>
        {r?.query_used && r.query_used !== q && <span className="mode">영문 검색어 "{r.query_used}"</span>}</div>
      {rs?.items?.length > 0 && (
        <div className="mb2">
          <h3 className="sub-h"><Icon n="users" />연구자 <span className="muted">이름·소속이 검색어와 맞고, 포털 데이터를 쓴 논문이 있는 연구자</span></h3>
          <div className="rs-grid">{rs.items.slice(0, rsMore).map((x) => <ResearcherCard key={x.researcher_id} r={x} onOpen={setWho} />)}</div>
          {rs.items.length > rsMore && <div className="row center mt"><Btn size="sm" onClick={() => setRsMore(rsMore + 12)}>연구자 더 보기</Btn></div>}
        </div>
      )}
      <div className="dlayout">
        <div className="card">
          <h3>논문</h3>
          {!r ? <Empty><Spinner /> 검색 중…</Empty> : r.items.length ? r.items.map((p) => <PaperCard key={p.pmid} p={p} onOpen={(id) => go(`/paper/${encodeURIComponent(id)}`)} />)
            : <Empty title="검색 결과가 없습니다">PubMed는 한국어 검색어를 AI가 영어로 바꿔 찾고, KCI는 한국어 그대로 찾습니다. 낱말을 줄이거나 바꿔 검색해 보세요.</Empty>}
          {r && r.total > 20 && (
            <div className="row end mt"><Btn size="sm" disabled={!page} onClick={() => setPage(page - 1)}>이전</Btn>
              <span className="muted">{page + 1} / {Math.ceil(r.total / 20)}</span>
              <Btn size="sm" disabled={(page + 1) * 20 >= r.total} onClick={() => setPage(page + 1)}>다음</Btn></div>
          )}
        </div>
        <div>
          <div className="side-card"><h4>연구정보 범위</h4><div className="muted" style={{ fontSize: 12.5 }}>
            논문 검색은 최근 5년 PubMed 논문과 KCI 의약학 논문이 대상이며, 두 출처를 번갈아 한 목록으로 보여 줍니다. '사용 데이터'가 붙은 논문은 포털 데이터셋을 실제 분석에 쓴 것으로 분류된 논문이며(PubMed·KCI), 데이터셋 상세에서도 볼 수 있습니다.</div></div>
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
    const history = prev.filter((t) => t.st === "done").slice(-3).map((t) => ({ q: t.q, a: t.a, terms: t.r?.terms }));
    stops.current.push(askStream(text, {
      meta: (m) => upd((t) => ({ ...t, r: m, st: "streaming" })),
      delta: (d) => upd((t) => ({ ...t, a: t.a + d })),
      done: (ai) => upd((t) => ({ ...t, ai, st: "done" })),
      error: (e) => upd((t) => ({ ...t, err: e, st: "error" })),
    }, history));
    setTimeout(() => endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }), 60);
  };
  useEffect(() => {
    stops.current.forEach((f) => f()); stops.current = [];
    setTurns([]); setInput("");
    if (q) ask(q, []);
    return () => stops.current.forEach((f) => f());
  }, [q]);
  const send = () => { const t = input.trim(); if (!t || busy) return; setInput(""); ask(t, turns); };
  if (!q) return <Empty title="무엇이든 물어보세요">예: 간암 임상 데이터 알려줘 · 대장암 관련 논문</Empty>;
  return (
    <div className="ai-chat">
      {turns.map((t, i) => <AiTurn key={i} t={t} />)}
      <div ref={endRef} />
      <div className="ai-chat-input">
        <input value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => e.key === "Enter" && !e.nativeEvent.isComposing && send()}
          placeholder={busy ? "답변을 쓰는 중입니다…" : "이어서 질문하기 (예: 그중 2020년 이후 자료만 알려줘)"} disabled={busy} />
        <button className="go" type="button" onClick={send} disabled={busy || !input.trim()} aria-label="보내기"><Icon n="send" /></button>
      </div>
      <div className="muted small center">대화는 이 화면에만 남고 저장되지 않습니다. 위 검색창에 새로 검색하면 새 대화가 시작됩니다.</div>
    </div>
  );
}

function AiTurn({ t }) {
  const r = t.r;
  const papers = r ? [...r.linked_papers, ...r.papers].filter((p, i, a) => a.findIndex((x) => x.pmid === p.pmid) === i) : [];   // 같은 논문 한 번만
  const openPaper = (id) => go(`/paper/${encodeURIComponent(id)}`);
  return (
    <>
      <div className="ai-q"><div className="bubble">{t.q}</div></div>
      <div className="ai-a">
        <div className="who"><Icon n="sparkle" />AI 검색 도우미{r && <span className="muted small"> · {r.intent === "paper" ? "논문 질문" : "데이터셋 질문"} · 주제어: {r.terms}</span>}</div>
        <div className="bubble">
          {!r ? <div className="muted"><Spinner ai /> 근거 데이터셋을 고르는 중…</div>
            : t.a ? <div className="body"><Linkified text={t.a} datasets={r.datasets} papers={papers} onPaper={openPaper} />{t.st === "streaming" && <span className="type-caret" />}</div>
            : t.st === "error" ? <div className="muted">AI 연결 실패 - 아래 근거 목록만 보여 드립니다. ({(t.err || "").slice(0, 120)})</div>
            : <div className="muted"><Spinner ai /> 답변을 쓰는 중…</div>}
          {t.st === "error" && t.a && <div className="muted small">{t.err}</div>}
          {r && r.datasets.length > 0 && <div className="ai-refs"><div className="rh">근거 데이터셋 {r.datasets.length}건</div>
            <div className="ref-grid">{r.datasets.map((d) => (
              <a key={d.dataset_id} className="ref-card" onClick={() => go(`/dataset/${d.dataset_id}`)}>
                <b>{d.title}</b><span>{d.org_name}{d.temporal_start ? ` · ${d.temporal_start}~${d.temporal_end || ""}` : ""}</span></a>))}</div></div>}
          {r && papers.length > 0 && <div className="ai-refs"><div className="rh">관련 논문</div>
            <ul className="ref-papers">{papers.slice(0, 5).map((p) => <li key={p.pmid + (p.dataset_title || "")}><a onClick={() => openPaper(p.pmid)}>{p.title}</a><span className="muted small"> · {p.journal} {p.pub_year}</span></li>)}</ul>
            <a className="small" onClick={() => go(`/search?tab=research&q=${encodeURIComponent(r.terms)}`)}>연구정보에서 더 찾기 →</a></div>}
          {t.st === "done" && <div className="foot">시스템이 먼저 고른 데이터셋·논문만 근거로 답합니다. 밑줄 링크는 등록된 이름과 글자가 같을 때만 붙습니다.</div>}
        </div>
      </div>
    </>
  );
}

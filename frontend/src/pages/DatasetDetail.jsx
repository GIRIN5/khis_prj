// 데이터셋 상세 (검색 API v1 API-02, 11/24) - 개요 · 상세 정보(HealthDCAT-KR 55개 전체를 기본으로, 빈 값도 칸 표시 11/26) · 항목정의서 · 이 데이터로 연구된 논문·연구자 · 관련 데이터셋 / 오른쪽 이용 신청 (11/19 개편)
import { useEffect, useState } from "react";
import { api } from "../api";
import { go } from "../router";
import { useCart } from "../store";
import { Badge, Btn, Empty, Icon, Overlay, Spinner } from "../components/ui";
import { on, SOON } from "../features";
import { CHANNEL_KO, PaperCard, ResearcherChips, ResearcherDrawer, fmtN } from "../components/Catalog";

const val = (items, code) => (items.find((i) => i.code === code)?.values || []).filter((v) => v.value).map((v) => v.value);

export default function DatasetDetail({ route }) {
  const id = Number(route.parts[1]);
  const vid = route.query.v;
  const oid = route.query.o;
  const [d, setD] = useState(null);
  const [who, setWho] = useState(null);
  const [papers, setPapers] = useState([]);
  const [busy, setBusy] = useState(false);
  const [codeSet, setCodeSet] = useState(null);
  const { has, toggle } = useCart();
  useEffect(() => {
    const p = new URLSearchParams();
    if (vid) p.set("version_id", vid);
    if (oid) p.set("offering_id", oid);
    setD(null);
    api(`/api/v1/datasets/${id}?${p}`).then((x) => { setD(x); setPapers(x.papers?.items || []); }).catch(() => setD({ error: true }));
  }, [id, vid, oid]);
  if (!d) return <div className="content"><Empty><Spinner /> 불러오는 중…</Empty></div>;
  if (d.error) return <div className="content"><Empty title="데이터셋을 찾을 수 없습니다" /></div>;
  const items = d.metadata.flatMap((g) => g.items);
  const ac = d.access || {};
  const tables = d.structure?.tables || [];
  const v1 = (code) => val(items, code)[0];
  const title = v1("DS_TITLE") || d.title;
  const desc = v1("DS_DESCRIPTION");
  const kws = val(items, "DS_KEYWORD");
  const period = v1("DS_TEMPORAL");
  const cycle = v1("HDP_UPDATE_CYCLE");
  const pc = { total: d.papers?.total || 0, checked: d.papers?.reviewed || 0 };
  const inCart = has(id);
  const portal = ac.apply_type === "포털신청";
  const applyOff = portal && !on("apply");          // 포털 신청은 활용 신청 기능이 켜져야 함 (외부 기관 사이트 링크는 항상 가능)
  const nElem = tables.reduce((a, t) => a + t.elements.length, 0);
  const yr = period ? period.replace(/-\d\d-\d\d/g, "") : "-";
  // 신청 버튼 이름: 창구 이름이 짧으면 그대로, 안내 문장처럼 길면 창구·기관 이름으로 (긴 문장은 상세 표 '신청 창구'에 있음) 11/26
  const chName = d.channel && d.channel !== "공공직접" ? CHANNEL_KO[d.channel] || d.channel : d.organization;
  const applyName = ac.apply_channel && ac.apply_channel.length <= 16 ? ac.apply_channel : chName;
  const apply = () => {
    api(`/api/v2/datasets/${id}/apply-click${d.offering_id ? `?offering_id=${d.offering_id}` : ""}`, { method: "POST", quiet: true }).catch(() => {});
    if (portal) { if (!inCart) toggle({ dataset_id: id, title, org_nm: d.organization }); go("/apply"); }
    else if (ac.url) window.open(ac.url, "_blank");
  };
  const more = () => {
    setBusy(true);
    api(`/api/v2/datasets/${id}/papers?offset=${papers.length}&limit=20`).then((r) => setPapers([...papers, ...r.items])).finally(() => setBusy(false));
  };
  return (
    <>
      <section className="dhero"><div className="dhero-in">
        <div className="crumbs"><a onClick={() => go("/home")}>홈</a> › <a onClick={() => history.back()}>검색</a> › 데이터셋 상세</div>
        <div className="row">
          <Badge tone={`cat-${d.category}`}>{d.category}</Badge>
          {d.channel && <Badge tone="info"><Icon n="link" style={{ width: 12, height: 12 }} />{CHANNEL_KO[d.channel] || d.channel}</Badge>}
          {d.offerings.length > 1 && <Badge tone="warn">같은 데이터 · 제공 창구 {d.offerings.length}곳</Badge>}
        </div>
        <h1>{title}</h1>
        <div className="org"><Icon n="hub" />{d.organization}</div>
        <div className="dfacts">
          <div><div className="v">{yr}</div><div className="k">수집 기간</div></div>
          <div><div className="v">{cycle || "-"}</div><div className="k">갱신 주기</div></div>
        </div>
      </div></section>

      <div className="content">
        {!d.version.is_current && <div className="vbanner"><b>이전 버전(v{d.version.seq}, {d.version.status})</b>을 보고 있습니다. 이 버전으로 신청된 건은 이 내용을 기준으로 처리됩니다(신청 시점 기준).
          {" "}<a onClick={() => go(`/dataset/${id}`)}>현재 버전 보기 →</a></div>}
        <div className="dlayout d2">
          <div>
            <div className="card"><h3>데이터셋 개요</h3>
              <div style={{ lineHeight: 1.8, whiteSpace: "pre-wrap" }}>{desc || <span className="muted">설명이 없습니다</span>}</div>
              {kws.length > 0 && <div className="mt">{kws.map((k) => <span key={k} className="tagchip">#{k}</span>)}</div>}
            </div>

            <div className="card"><h3>데이터셋 상세 정보</h3>
              <FullMeta d={d} />
            </div>

            {nElem > 0 && <div className="card"><h3>항목정의서 <span className="card-sub">테이블 {tables.length}개 · 항목 {nElem}개</span></h3>
              {tables.filter((t) => t.elements.length).map((t) => <TableBlock key={t.table_id} t={t} onCode={setCodeSet} />)}
            </div>}

            <div className="card" id="papers"><h3>이 데이터로 연구된 논문<span className="card-sub">{pc.total ? `검수 완료 ${fmtN(pc.checked)} · 자동 분류 ${fmtN(pc.total - pc.checked)} · 검수 완료 먼저, 최신순` : ""}</span></h3>
              {papers.length ? papers.map((p) => <PaperCard key={`${p.source}-${p.pmid}`} p={{ ...p, datasets: p.datasets?.filter((x) => x.dataset_id !== id) }} onOpen={on("research") ? (id) => go(`/paper/${encodeURIComponent(id)}`) : undefined} />)
                : <div className="muted">아직 연결된 논문이 없습니다.</div>}
              {pc.total > papers.length && <div className="row center mt"><Btn size="sm" disabled={busy} onClick={more}>{busy ? "불러오는 중…" : `더 보기 (${fmtN(pc.total - papers.length)}편 남음)`}</Btn></div>}
              <div className="muted small mt">PubMed·KCI에서 모은 논문 중 이 데이터를 분석에 실제로 쓴 것으로 분류한 논문입니다. 담당자가 확인한 것은 '검수 완료', 검색식·규칙·AI로 분류한 것은 '자동 분류'로 표시합니다.</div>
              {d.researchers?.length > 0 && <><h4>이 데이터로 연구한 연구자</h4><ResearcherChips rows={d.researchers} onOpen={on("research") ? setWho : undefined} /></>}
            </div>

            {d.related?.length > 0 && <>
              <div className="sec-title" style={{ marginTop: 10 }}><h2>관련 데이터셋</h2><span className="d">{d.organization}의 다른 데이터셋</span></div>
              <div className="rel-grid">{d.related.map((r) => (
                <a key={r.dataset_id} className="rel-card" onClick={() => go(`/dataset/${r.dataset_id}${r.offering_id ? `?o=${r.offering_id}` : ""}`)}>
                  <div className="t">{r.title}</div>
                  <div className="muted small">{r.organization}{r.paper_count ? ` · 논문 ${fmtN(r.paper_count)}편` : ""}</div></a>))}</div>
            </>}
          </div>

          <div className="sticky-side">
            <div className="side-card apply-card">
              <div className="ac-t">{portal ? "포털에서 신청" : `${CHANNEL_KO[d.channel] || "제공기관"}에서 신청`}</div>
              <Btn kind="primary" icon={portal ? "doc" : "ext"} className={`w100 ${applyOff || (!portal && !ac.url) ? "soon" : ""}`}
                disabled={applyOff || (!portal && !ac.url)} title={applyOff ? SOON : !portal && !ac.url ? "신청 주소 확인 중" : undefined} onClick={apply}>{portal ? "이 데이터로 활용 신청" : `${applyName}에서 신청하기`}</Btn>
              {on("apply") && <Btn icon={inCart ? "check" : "cart"} className="w100" onClick={() => toggle({ dataset_id: id, title, org_nm: d.organization })}>{inCart ? "담음 · 연구계획서 근거" : "담기 (연구계획서 근거로)"}</Btn>}
              <dl className="ac-dl">
                {(ac.irb || ac.cost) && <><dt>IRB · 비용</dt><dd>{[ac.irb && `IRB ${ac.irb}`, ac.cost].filter(Boolean).join(" · ")}</dd></>}
                {ac.restriction && <><dt>제한 정보</dt><dd>{ac.restriction}</dd></>}
                {ac.guide_title && <><dt>자료집</dt><dd>{ac.guide_title}</dd></>}
                <dt>이용 절차</dt><dd>{portal ? "① 활용 신청서·연구계획서 작성 → ② 심의(DRB/IRB) → ③ 승인 후 데이터 제공" : `① 제공기관에 신청 → ② 기관 검토·심의 → ③ 승인 후 데이터 제공.${on("apply") ? " 담기를 하면 이 포털에서 연구계획서 근거로 쓸 수 있습니다." : ""}${ac.url_source === "창구 기본" ? " 신청 버튼은 제공 창구의 안내 화면으로 연결됩니다." : ""}`}</dd>
              </dl>
            </div>
            {d.offerings.length > 1 && <div className="side-card"><h4>제공 창구 <Badge tone="info">{d.offerings.length}</Badge></h4>
              <div className="muted small mb">같은 데이터를 내놓는 창구입니다. 창구마다 설명·신청 절차가 다를 수 있습니다.</div>
              {d.offerings.map((x) => (
                <div key={x.offering_id} className="vi" style={x.offering_id === d.offering_id ? { background: "var(--surface-2)", borderRadius: 6 } : {}}>
                  <b>{CHANNEL_KO[x.channel] || x.channel}</b><span className="spacer" />
                  {x.offering_id !== d.offering_id ? <a onClick={() => go(`/dataset/${id}?o=${x.offering_id}`)}>이 창구로 보기</a> : <span className="muted small">보는 중</span>}
                </div>))}
            </div>}
            {(d.structure.parent || d.structure.children.length > 0) && <div className="side-card"><h4>묶음 구성</h4>
              {d.structure.parent && <div className="small">상위: <a onClick={() => go(`/dataset/${d.structure.parent.dataset_id}`)}>{d.structure.parent.title}</a></div>}
              {d.structure.children.length > 0 && <div style={{ fontSize: 13 }}><div className="muted small">하위 {d.structure.children.length}개</div>
                <div className="kids">{d.structure.children.map((c) => <a key={c.dataset_id} onClick={() => go(`/dataset/${c.dataset_id}`)}>{(c.title || "").match(/\((\d{4})\)$/)?.[1] || c.title}</a>)}</div></div>}
            </div>}
          </div>
        </div>
      </div>
      {who && <ResearcherDrawer id={who} onClose={() => setWho(null)} />}
      {codeSet && <CodeModal id={codeSet} onClose={() => setCodeSet(null)} />}
    </>
  );
}

/** HealthDCAT-KR 전체 — 값이 없어도 칸은 둠 (11/26) */
function FullMeta({ d }) {
  return (
    <>
      {d.metadata.map((g) => {
        const shown = g.items;                     // 값이 없어도 칸은 항상 둠 (11/26) — 빈 값은 API 의 empty_text 로 표시
        return (
          <div key={g.class} className="mb">
            <h4>{g.label}</h4>
            <table className="info-tbl"><tbody>{shown.map((i) => (
              <tr key={i.attribute_id}>
                <th>{i.label}{i.requirement === "필수" && <span style={{ color: "var(--bad)" }}> *</span>}</th>
                <td>
                  {i.values.filter((v) => v.value).map((v) => (
                    <div key={v.seq} className="v">{i.code_set_id && v.code ? `${v.value} (${v.code})` : v.value}</div>))}
                  {!i.values.some((v) => v.value) && <span className="miss">{i.empty_text || "-"}</span>}
                </td>
              </tr>))}
            </tbody></table>
          </div>
        );
      })}
      <h4>신청 정보 <span className="rdf">포털 운영 항목 (HealthDCAT-KR 밖)</span></h4>
      <table className="info-tbl"><tbody>
        <tr><th>신청 창구</th><td>{d.access?.apply_channel || "-"}</td></tr>
        <tr><th>데이터 신청절차</th><td style={{ whiteSpace: "pre-wrap" }}>{d.access?.apply_guide || "-"}</td></tr>
        <tr><th>신청 클릭 수</th><td>{fmtN(d.stats?.apply_count || 0)}</td></tr>
      </tbody></table>
    </>
  );
}

function TableBlock({ t, onCode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="lv2-t">
      <div className="h" onClick={() => setOpen(!open)}><Icon n="table" /><b>{t.name_ko || t.name}</b><code>{t.name}</code>
        <span className="n">{t.elements.length}개 항목{t.row_count ? ` · ${fmtN(t.row_count)}행` : ""} {open ? "▲" : "▼"}</span></div>
      {open && (
        <div className="table-wrap"><table>
          <thead><tr><th>#</th><th>항목</th><th>컬럼</th><th>설명</th><th>형식</th><th>값 예시</th><th>코드</th><th>제공</th></tr></thead>
          <tbody>{t.elements.map((e) => (
            <tr key={e.element_id}><td>{e.seq}</td><td><b>{e.name_ko}</b></td><td><code>{e.name}</code></td><td>{e.description}</td>
              <td className="nowrap">{e.data_type}</td><td>{(e.sample_value || "").slice(0, 40)}</td>
              <td>{e.code_set_id ? <a onClick={() => onCode(e.code_set_id)} title={`연결: ${e.code_link_method || "-"}`}>{e.code_set}</a> : e.code_system || "-"}</td>
              <td>{!e.provided ? <Badge tone="bad">불가</Badge> : "제공"}</td></tr>))}
          </tbody></table></div>
      )}
    </div>
  );
}

function CodeModal({ id, onClose }) {
  const [c, setC] = useState(null);
  useEffect(() => { api(`/api/v2/code-sets/${id}`).then(setC); }, [id]);
  return (
    <Overlay onClose={onClose} center>
      <div className="modal" style={{ width: 520 }}>
        <button className="x-btn" onClick={onClose}>✕</button>
        {!c ? <Empty>불러오는 중…</Empty> : <>
          <h3>{c.code_set_name} <span className="muted" style={{ fontSize: 13 }}>코드ID {c.src_code_id || "-"} · {c.system_name}</span></h3>
          <div className="table-wrap mt" style={{ maxHeight: 420, overflow: "auto" }}><table>
            <thead><tr><th>코드</th><th>코드명</th></tr></thead>
            <tbody>{c.values.map((v) => <tr key={v.code}><td><code>{v.code}</code></td><td>{v.code_name}</td></tr>)}</tbody></table></div>
        </>}
      </div>
    </Overlay>
  );
}
